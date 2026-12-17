"""The CERT gate: may promote replay this CERT run on PROD? (ADR-108 §5)

The gate reads three things and writes one:

  - the latest run record of the event on the target (tbl_ingest_run);
  - the target's committed state, through fn_promote_gate_checks;
  - PROD, read-only: its input fingerprint and which fencer ids it holds.

It writes only its outcome, on the run row (fn_ingest_run_gate).

Four kinds of issue block, each fixed at its source, after which CERT is
re-ingested and the gate runs again: identity, scoring, joined bracket and
content (ADR-130 §8: an open finding of the content validation, and a write
that differs from the read).
Preconditions are always required. Information never blocks. There is no
acknowledge step. ADR-074 is unchanged: CERT commits automatically, and the
gate blocks only the PROD write.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from python.pipeline.name_classify import classify_alias_pair
from python.pipeline.promotion.run_record import input_event_code, old_codes_sql
from python.supabase_token import supabase_access_token

# The input-fingerprint parts compared value by value, in reporting order. The
# lock has its own rule (G1 A).
INPUT_PARTS = ("schema", "roster", "registrations", "season", "event")
DECLARED = "declared at registration"
_EVENT_CODE = re.compile(r"^[A-Za-z0-9_-]+$")

IDENTITY = "identity"
SCORING = "scoring"
JOINED = "joined_bracket"
CONTENT = "content"
PRECONDITION = "precondition"
INFORMATION = "information"


class GateError(Exception):
    """The gate cannot run as asked."""


class Transport(Protocol):
    read_only: bool

    def fetch_json(self, sql: str) -> Any: ...


@dataclass(frozen=True)
class Finding:
    check: str
    kind: str
    message: str

    @property
    def blocking(self) -> bool:
        return self.kind != INFORMATION


@dataclass(frozen=True)
class ProdState:
    parts: Mapping[str, Any]
    taken_ids: frozenset[int]
    #: PROD's fields of the part "event" (fn_event_input_fields), read only
    #: when that part differs (ADR-129 release 3, R13).
    event_fields: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class GateResult:
    findings: list[Finding]

    @property
    def passed(self) -> bool:
        return not any(f.blocking for f in self.findings)

    def to_json(self) -> dict[str, Any]:
        return {"passed": self.passed, "findings": [asdict(f) for f in self.findings]}

    def lines(self) -> list[str]:
        if not self.findings:
            return ["No finding: promote may replay this run."]
        return [f"[{f.kind}] {f.check}: {f.message}" for f in self.findings]


def _who(row: Mapping[str, Any]) -> str:
    name = " ".join(str(row.get(k) or "").strip() for k in ("surname", "first_name")).strip()
    name = name or str(row.get("scraped_name") or "?")
    return f"{name} (#{row['id_fencer']})" if row.get("id_fencer") is not None else name


#: The fields of the part "event" of the input fingerprint, without the code.
EVENT_FIELDS = ("dt_start", "dt_end", "season", "prior_event", "source_overrides")


def event_difference(
    here: Mapping[str, Any] | None, prod: Mapping[str, Any] | None, env: _Env
) -> str:
    """The text of the check input.event (ADR-129 release 3, R13): each field
    of the event that differs, with the two values. The refresh fills only an
    empty prior event, so only that case tells the reader to refresh."""
    if here is None or prod is None:
        return env.reingest(
            f"PROD's event changed since the {env.name} run. "
            f"Make the event equal on {env.name} and PROD"
        )
    diffs = [k for k in EVENT_FIELDS if here.get(k) != prod.get(k)]
    if not diffs:
        return (
            f"The event differed when the {env.name} run started, and it is equal on {env.name} "
            f"and PROD now. Re-ingest {env.name} and run the gate again."
        )

    def shown(v: Any) -> str:
        return "nothing" if v is None else str(v)

    named = "; ".join(
        f"{k}: {env.name} has {shown(here.get(k))}, PROD has {shown(prod.get(k))}" for k in diffs
    )
    head = f"The event differs on {env.name} and PROD ({named})."
    if diffs == ["prior_event"] and here.get("prior_event") is None:
        return env.reingest(f"{head} {env.refresh}: it fills an empty prior event")
    return env.reingest(f"{head} Make each field equal on {env.name} and PROD")


@dataclass(frozen=True)
class _Env:
    """The environment of the run in the texts of the gate (I116, plan
    ftl-results-api-reader rev 14, Q24 A): LOCAL or CERT, and how that environment
    gets PROD's data again."""

    name: str
    refresh: str
    refresh_step: str
    record_first: str

    def reingest(self, fix: str) -> str:
        return f"{fix}, then re-ingest {self.name} and run the gate again."


_ENVS = {
    "cert": _Env(
        "CERT",
        "Refresh CERT from PROD",
        "refresh CERT",
        "Run ingest-event.yml with target cert first.",
    ),
    "local": _Env(
        "LOCAL",
        "Reset LOCAL from PROD (./scripts/reset-dev.sh)",
        "reset LOCAL (./scripts/reset-dev.sh)",
        "Record a run on LOCAL first: ingest_cli --flow ingest_domestic --from-url --record-run local.",
    ),
}


def evaluate(
    run: Mapping[str, Any] | None,
    checks: Mapping[str, Any],
    prod: ProdState,
    *,
    main_commit: str,
    roster: Sequence[Mapping[str, Any]],
    environment: str = "cert",
    event_fields: Mapping[str, Any] | None = None,
) -> GateResult:
    """Every finding for one run; pure, so each check is tested on its own.
    `environment` is the environment of the run, which its texts name (I116).
    `event_fields` are the fields of the event on the run's side now (R13)."""
    env = _ENVS[environment]
    if run is None:
        return GateResult(
            [
                Finding(
                    "run.missing",
                    PRECONDITION,
                    f"No recorded {env.name} run of {checks.get('event')}. {env.record_first}",
                )
            ]
        )
    out: list[Finding] = []
    listings = run.get("jsonb_listings") or {}
    rounds = [r for r in listings.get("rounds") or [] if isinstance(r, Mapping)]
    master = run.get("jsonb_master_data") or {}

    _preconditions(out, run, listings, rounds, master, checks, prod, main_commit, env, event_fields)
    _identity(out, rounds, master, checks, roster, env)
    _scoring(out, checks, env)
    _joined(out, rounds, checks, env)
    _content(out, run, listings, rounds, checks, env)
    for j in checks.get("joining") or []:
        out.append(
            Finding(
                "info.joining",
                INFORMATION,
                f"{j.get('weapon')} {j.get('gender')}: the organiser joined {j.get('fenced')}, "
                f"the scoring table's § 2 says {j.get('rule')}. Scored as fenced (ADR-104 §7).",
            )
        )
    return GateResult(out)


def _preconditions(
    out, run, listings, rounds, master, checks, prod, main_commit, env, event_fields=None
) -> None:
    status = run.get("txt_status")
    if status != "FINISHED":
        refusal = listings.get("refusal") or {}
        where = refusal.get("listing") or "a listing"
        if refusal.get("kind") == IDENTITY:
            out.append(
                Finding(
                    "identity.listing_refused",
                    IDENTITY,
                    env.reingest(
                        f"{where} was not written: {refusal.get('message')}. Resolve the identity"
                    ),
                )
            )
        elif refusal.get("kind") == CONTENT:
            pass  # the check content.finding names each finding (_content)
        elif refusal.get("kind") == JOINED:
            out.append(
                Finding(
                    "joined.listing_refused",
                    JOINED,
                    env.reingest(
                        f"{where} was not written: {refusal.get('message')}. "
                        "Get the fenced order from the organiser"
                    ),
                )
            )
        else:
            out.append(
                Finding(
                    "run.finished",
                    PRECONDITION,
                    env.reingest(
                        f"The {env.name} run {run.get('id_ingest_run')} is {status}: "
                        f"{run.get('txt_error') or 'no error recorded'}. Fix the cause"
                    ),
                )
            )
    for r in rounds:
        if r.get("status") != "committed":
            continue
        outcome = r.get("outcome")
        if not outcome or outcome.get("skipped"):
            out.append(
                Finding(
                    "run.listing_not_committed",
                    PRECONDITION,
                    env.reingest(f"{r.get('name')} was kept but not committed"),
                )
            )
        elif "rows" not in r:
            out.append(
                Finding(
                    "run.listing_without_rows",
                    PRECONDITION,
                    env.reingest(f"The run record holds no source rows for {r.get('name')}"),
                )
            )
    queue = checks.get("queue") or []
    if queue:
        events = ", ".join(f"{q.get('event')} ({q.get('status')})" for q in queue)
        out.append(
            Finding(
                "queue.drained",
                PRECONDITION,
                f"{env.name}'s recompute queue is not drained for {events}. Let the drain finish, "
                "then run the gate again.",
            )
        )
    recorded = run.get("jsonb_input_parts") or {}
    for part in INPUT_PARTS:
        if recorded.get(part) != prod.parts.get(part):
            if part == "schema":
                message = f"The schemas of {env.name}'s run and PROD differ. Release the same migrations to both."
            elif part == "event":
                message = event_difference(event_fields, prod.event_fields, env)
            elif part == "season":
                # R13: the refresh does not copy the season.
                message = env.reingest(
                    f"PROD's season changed since the {env.name} run. "
                    f"Make the season equal on {env.name} and PROD"
                )
            else:
                message = env.reingest(
                    f"PROD's {part} changed since the {env.name} run. {env.refresh}"
                )
            out.append(Finding(f"input.{part}", PRECONDITION, message))
    if prod.parts.get("lock") == "locked" and recorded.get("lock") != "locked":
        out.append(
            Finding(
                "input.lock",
                PRECONDITION,
                env.reingest(
                    f"PROD's season is locked and {env.name}'s was not when it ran: PROD holds scored "
                    f"results {env.name} never had. {env.refresh}"
                ),
            )
        )
    if main_commit != run.get("txt_git_commit"):
        out.append(
            Finding(
                "code.commit",
                PRECONDITION,
                env.reingest(
                    f"main is at {main_commit}, but the {env.name} run used "
                    f"{run.get('txt_git_commit')}. {env.name} must run the code promote runs"
                ),
            )
        )
    for c in master.get("created") or []:
        if c.get("id_fencer") in prod.taken_ids:
            out.append(
                Finding(
                    "fencer.id_taken",
                    PRECONDITION,
                    env.reingest(
                        f"The {env.name} run created {_who(c)}, but PROD already uses id {c['id_fencer']}. "
                        f"{env.refresh}"
                    ),
                )
            )


def _identity(out, rounds, master, checks, roster, env) -> None:
    fitting = checks.get("fitting_years") or {}
    for r in rounds:
        ident = r.get("identity") or {}
        for p in ident.get("pending") or []:
            out.append(
                Finding(
                    "identity.pending",
                    IDENTITY,
                    env.reingest(
                        f"{p.get('scraped_name')} (place {p.get('place')}) in {r.get('name')} is PENDING: "
                        f"{p.get('notes') or 'unresolved identity'}. Resolve it on the roster or in the override file"
                    ),
                )
            )
        for c in ident.get("conflicts") or []:
            if c.get("reason") == "declared_vs_bracket":
                out.append(
                    Finding(
                        "identity.declared_vs_bracket",
                        IDENTITY,
                        env.reingest(
                            f"{_who(c)} declared {c.get('declared_birth_year')} ({c.get('first_vcat')}) "
                            f"but fenced {c.get('second_vcat')} in {r.get('name')}. Decide the year"
                        ),
                    )
                )
        for m in ident.get("reconciled") or []:
            _reconciled(out, m, fitting, env, international=_international(checks))
        for c in ident.get("created") or []:
            near = c.get("near_miss") or {}
            if near.get("name"):
                out.append(
                    Finding(
                        "info.near_miss",
                        INFORMATION,
                        f"New fencer {c.get('scraped_name')} resembles {near.get('name')} "
                        f"(#{near.get('id_fencer')}, similarity {near.get('confidence')}).",
                    )
                )
    for p in checks.get("pending_candidates") or []:
        out.append(
            Finding(
                "identity.pending",
                IDENTITY,
                env.reingest(
                    f"{p.get('scraped_name')} in {p.get('tournament')} has a PENDING match candidate. "
                    "Decide it"
                ),
            )
        )
    made_here = _created_at_international_event(master, checks)
    no_data = _new_fencers_with_no_birth_year(out, rounds, env)
    for f in checks.get("estimated_years") or []:
        if f.get("id_fencer") in no_data:
            continue
        if f.get("id_fencer") in made_here:
            # ADR-129 §3 (D2 A, D3 A): a fencer that this international run
            # created is public at once; the admin confirms his year on PROD.
            out.append(
                Finding(
                    "info.new_fencer_estimated_year",
                    INFORMATION,
                    f"New fencer {_who(f)} has birth year {f.get('birth_year') or 'unknown'}, "
                    "an estimate. Confirm the year on PROD in the Birth-year review tab.",
                )
            )
            continue
        out.append(
            Finding(
                "identity.estimated_year",
                IDENTITY,
                env.reingest(
                    f"{_who(f)} has birth year {f.get('birth_year') or 'unknown'}, an estimate. "
                    f"Confirm the year on PROD in the Birth-year review tab, {env.refresh_step}"
                ),
            )
        )
    _duplicates(out, master, roster, env)


def _new_fencers_with_no_birth_year(out, rounds, env) -> frozenset[int]:
    """ADR-129 R18, source 5 (D2 A): a new fencer whose birth year no data gives
    waits in the view Fencers under "Nowo zaczytani" for the year from the
    administrator. A fencer that waits is on CERT only (R9), so the finding
    holds the promote. The run itself stored each result. Returns the ids, so
    the line of an estimated year does not name the same fencer again."""
    from python.pipeline.international_admission import no_data_fencers

    ids: set[int] = set()
    for made, entry in no_data_fencers({"rounds": rounds}):
        who = f"{made.get('txt_surname')} {made.get('txt_first_name')} (#{made.get('id_fencer')})"
        out.append(
            Finding(
                "identity.new_fencer_no_birth_year",
                IDENTITY,
                f"New fencer {who} of {entry.get('name')} has no birth year: no data gives one. "
                f"Give the year in the view Fencers on {env.name} (Nowo zaczytani). "
                "The save sends the fencer to PROD and starts the ingest again.",
            )
        )
        if made.get("id_fencer") is not None:
            ids.add(int(made["id_fencer"]))
    return frozenset(ids)


def _created_at_international_event(
    master: Mapping[str, Any], checks: Mapping[str, Any]
) -> frozenset[int]:
    """The ids of the fencers that the run created, when the event is on the
    international route (ADR-129 §2); none for any other route (§5)."""
    from python.pipeline.organizers import INTERNATIONAL, route_of

    if route_of(checks.get("event")) != INTERNATIONAL:
        return frozenset()
    return frozenset(
        int(c["id_fencer"]) for c in master.get("created") or [] if c.get("id_fencer") is not None
    )


def _international(checks: Mapping[str, Any]) -> bool:
    """The event of the run is on the international route (ADR-129 §2)."""
    from python.pipeline.organizers import INTERNATIONAL, route_of

    return route_of(checks.get("event")) == INTERNATIONAL


def _reconciled(out, m, fitting, env, *, international: bool = False) -> None:
    """G2 A (decided 3 Oct): a declaration overwrites a confirmed year only when
    the fencer's results leave no other year; any other overwrite blocks.
    D14 (15 Dec 2026): at an international event a declared year in the
    bracket's category replaces a confirmed year, so the move is information."""
    move = f"{_who(m)} moved from {m.get('old_birth_year')} to {m.get('new_birth_year')}"
    if not m.get("was_confirmed"):
        if m.get("anchor") == DECLARED:
            out.append(
                Finding("info.declared_move", INFORMATION, f"{move}, as declared at registration.")
            )
        return
    if m.get("anchor") != DECLARED:
        out.append(
            Finding(
                "identity.confirmed_moved_by_bracket",
                IDENTITY,
                env.reingest(
                    f"{move}: a confirmed year moved by the bracket alone ({m.get('anchor')}). "
                    "Decide the year on PROD"
                ),
            )
        )
        return
    if international:
        out.append(
            Finding(
                "info.declaration_over_confirmed",
                INFORMATION,
                f"{move}: the year declared at registration, in the category of the bracket, "
                "replaced a confirmed year (D14).",
            )
        )
        return
    years = fitting.get(str(m.get("id_fencer"))) or []
    if list(years) == [m.get("new_birth_year")]:
        out.append(
            Finding(
                "info.declaration_forced",
                INFORMATION,
                f"{move}, as declared: their results allow no other year.",
            )
        )
    else:
        span = f"{min(years)}–{max(years)}" if years else "none"
        out.append(
            Finding(
                "identity.declaration_over_confirmed",
                IDENTITY,
                env.reingest(
                    f"{move}: a declaration overwrote a confirmed year, and their results allow {span}. "
                    "Decide the year by name on PROD"
                ),
            )
        )


def _told_apart(c: Mapping[str, Any], r: Mapping[str, Any]) -> bool:
    """Two different confirmed birth years are two people (identity always
    checks the birth year); an unknown or estimated year separates nobody."""
    a, b = c.get("birth_year"), r.get("int_birth_year")
    confirmed = c.get("estimated") is False and r.get("bool_birth_year_estimated") is False
    return a is not None and b is not None and confirmed and a != b


def _duplicates(out, master, roster, env) -> None:
    created = [c for c in master.get("created") or [] if c.get("id_fencer") is not None]
    new_ids = {c["id_fencer"] for c in created}
    for c in created:
        name = f"{c.get('surname') or ''} {c.get('first_name') or ''}".strip()
        similar = [
            r
            for r in roster
            if r.get("id_fencer") not in new_ids
            and (
                not c.get("gender")
                or not r.get("enum_gender")
                or r.get("enum_gender") == c.get("gender")
            )
            and classify_alias_pair(
                name, f"{r.get('txt_surname') or ''} {r.get('txt_first_name') or ''}".strip()
            )[0]
            == "✓"
        ]
        same = [r for r in similar if not _told_apart(c, r)]
        for r in similar:
            if r not in same:
                out.append(
                    Finding(
                        "info.typo_told_apart",
                        INFORMATION,
                        f"New fencer {_who(c)} ({c.get('birth_year')}) resembles {r.get('txt_surname')} "
                        f"{r.get('txt_first_name')} (#{r.get('id_fencer')}, {r.get('int_birth_year')}); "
                        "their confirmed birth years tell them apart.",
                    )
                )
        if same:
            existing = ", ".join(
                f"{r.get('txt_surname')} {r.get('txt_first_name')} (#{r.get('id_fencer')})"
                for r in same
            )
            out.append(
                Finding(
                    "identity.possible_duplicate",
                    IDENTITY,
                    env.reingest(
                        f"The {env.name} run created {_who(c)}, whom the alias checker calls the same person as "
                        f"{existing}. Link the name in the override file or on the roster"
                    ),
                )
            )


def _scoring(out, checks, env) -> None:
    def rows(check: str, key: str, what: str) -> None:
        for x in checks.get(key) or []:
            out.append(
                Finding(
                    check,
                    SCORING,
                    env.reingest(
                        f"Result of fencer #{x.get('id_fencer')} at place {x.get('place')} in "
                        f"{x.get('tournament')} {what}. Find the cause"
                    ),
                )
            )

    rows("scoring.unscored", "unscored", "has no score or misses a component")
    if checks.get("active_revisions") != 1:
        out.append(
            Finding(
                "scoring.revisions",
                SCORING,
                f"The season has {checks.get('active_revisions')} active scoring revisions; exactly one is required.",
            )
        )
    rows("scoring.unstamped", "unstamped", "is not stamped with the season's active revision")
    for x in checks.get("parity") or []:
        out.append(
            Finding(
                "scoring.parity",
                SCORING,
                env.reingest(
                    f"Result of fencer #{x.get('id_fencer')} at place {x.get('place')} in {x.get('tournament')}: "
                    f"stored {json.dumps(x.get('stored'))}, the engine's preview gives {json.dumps(x.get('preview'))}. "
                    "Find the cause"
                ),
            )
        )
    for x in checks.get("type_code") or []:
        out.append(
            Finding(
                "scoring.type_code",
                SCORING,
                env.reingest(
                    f"{x.get('tournament')} is typed {x.get('type')}, its code says {x.get('expected')}. Correct it"
                ),
            )
        )


def _joined(out, rounds, checks, env) -> None:
    stored = checks.get("stored") or []
    for r in rounds:
        if r.get("status") != "committed" or "rows" not in r or not r.get("url"):
            continue
        source = r["rows"]
        places: dict[str, set[int]] = {}
        for place, name in source:
            places.setdefault(name, set()).add(place)
        for t in (s for s in stored if s.get("url") == r["url"]):
            if t.get("n") != len(source):
                out.append(
                    Finding(
                        "joined.source_n",
                        JOINED,
                        env.reingest(
                            f"{t.get('tournament')} stores N = {t.get('n')}, but the source listing "
                            f"{r.get('name')} has {len(source)} fencers. Find the cause"
                        ),
                    )
                )
            for res in t.get("results") or []:
                name, place = res.get("scraped_name"), res.get("place")
                if place not in places.get(name, set()):
                    seen = sorted(places.get(name, set()))
                    out.append(
                        Finding(
                            "joined.source_place",
                            JOINED,
                            env.reingest(
                                f"{name} stands at place {place} in {t.get('tournament')}, but at "
                                f"{seen or 'no place'} in the source listing {r.get('name')}. Find the cause"
                            ),
                        )
                    )
    for x in checks.get("joined") or []:
        out.append(
            Finding(
                "joined.order",
                JOINED,
                env.reingest(f"{x.get('tournament')}: {x.get('problem')}. Find the cause"),
            )
        )


def _content(out, run, listings, rounds, checks, env) -> None:
    """ADR-130 §8. The report of the content validation is on the run row.

    An open finding blocks: the run stopped at it before a write, and the
    administrator answers it in the event form of Admin. For a finished run,
    check C10 compares the write with the read: each kept entry has its
    tournament, N equals the placed fencers of the entry, and each row printed
    POL has a result (ADR-129 gives each such row a fencer). A domestic listing
    gives a tournament for each age category, so only the first part holds for
    it. A run of before ADR-130 has no report, and no check."""
    from python.pipeline.content_validation import ANSWER, KEPT, fold

    report = listings.get("content_validation")
    if not isinstance(report, Mapping):
        return
    findings = [f for f in report.get("findings") or [] if isinstance(f, Mapping)]
    if findings:
        said = " ".join(f"[{f.get('check')}] {f.get('text')}" for f in findings)
        if ANSWER not in said:
            said = f"{said} {ANSWER}"
        out.append(
            Finding(
                "content.finding",
                CONTENT,
                f"The content validation of the {env.name} run has {len(findings)} open "
                f"finding(s), and nothing was written. {said}",
            )
        )
    if run.get("txt_status") != "FINISHED":
        return
    stored = checks.get("stored") or []
    international = _international(checks)
    committed = {
        r.get("uuid")
        for r in rounds
        if r.get("status") == "committed" and (r.get("outcome") or {}).get("tournaments")
    }
    for e in report.get("entries") or []:
        if not isinstance(e, Mapping) or e.get("state") != KEPT:
            continue
        name = e.get("name")
        held = [t for t in stored if t.get("url") == e.get("url")]
        expected = bool(e.get("pol")) if international else e.get("uuid") in committed
        if not held:
            if expected:
                out.append(
                    Finding(
                        "content.entry_without_tournament",
                        CONTENT,
                        env.reingest(
                            f"The run kept the entry {name}, and {env.name} holds no "
                            "tournament for it. Find the cause"
                        ),
                    )
                )
            continue
        if not international:
            continue
        if len(held) > 1:
            out.append(
                Finding(
                    "content.entry_with_two_tournaments",
                    CONTENT,
                    env.reingest(
                        f"{env.name} holds {len(held)} tournaments for the one entry {name} "
                        f"({', '.join(str(t.get('tournament')) for t in held)}). Find the cause"
                    ),
                )
            )
            continue
        tournament = held[0]
        if tournament.get("n") != e.get("placed"):
            out.append(
                Finding(
                    "content.n",
                    CONTENT,
                    env.reingest(
                        f"{tournament.get('tournament')} stores N = {tournament.get('n')}, and "
                        f"the entry {name} has {e.get('placed')} fencers with a place. "
                        "Find the cause"
                    ),
                )
            )
        results = {fold(r.get("scraped_name")) for r in tournament.get("results") or []}
        polish = [str(n) for n in e.get("pol") or []]
        missing = [n for n in polish if fold(n) not in results]
        if missing:
            out.append(
                Finding(
                    "content.pol_row_without_result",
                    CONTENT,
                    env.reingest(
                        f"{len(missing)} of {len(polish)} rows printed POL of the entry {name} "
                        f"have no result in {tournament.get('tournament')}: "
                        f"{', '.join(missing)}. Find the cause"
                    ),
                )
            )


# --------------------------------------------------------------------- I/O


def _int_array(ids: Sequence[int]) -> str:
    return "ARRAY[" + ", ".join(str(int(i)) for i in ids) + "]::INT[]"


def _literal(payload: Any) -> str:
    from python.pipeline.promotion.refresh import _literal as literal

    return literal(payload)


def run_gate(
    event_code: str,
    target: Transport,
    prod: Transport,
    *,
    main_commit: str,
    environment: str,
    prod_code: str | None = None,
) -> GateResult:
    """Run the gate on the latest recorded run of the event and record its
    outcome. `prod_code` is the code that PROD holds when the run gave the event
    a new code and PROD has the old one still (Q22 A, plan
    ftl-results-api-reader rev 11, 03.13). With no `prod_code`, the gate finds
    it (`code_on_prod`, I110)."""
    if not getattr(prod, "read_only", False):
        raise GateError("PROD is read through a read-only transport only")
    if (
        not _EVENT_CODE.match(event_code or "")
        or not _EVENT_CODE.match(prod_code or event_code or "")
        or environment not in ("local", "cert")
    ):
        raise GateError(f"not an exact event code and environment: {event_code!r}, {environment!r}")
    on_prod = prod_code or code_on_prod(event_code, target, prod, environment=environment)
    run = target.fetch_json(
        "SELECT to_jsonb(r) AS j FROM tbl_ingest_run r "
        f"WHERE r.txt_event_code = '{event_code}' AND r.txt_environment = '{environment}' "
        "ORDER BY r.id_ingest_run DESC LIMIT 1"
    )
    master = (run or {}).get("jsonb_master_data") or {}
    touched = sorted(
        {
            int(x["id_fencer"])
            for k in ("created", "birth_year_moved", "aliases_added", "other")
            for x in master.get(k) or []
            if x.get("id_fencer") is not None
        }
    )
    checks = target.fetch_json(
        f"SELECT fn_promote_gate_checks('{event_code}', {_int_array(touched)}) AS j"
    )
    roster = target.fetch_json("SELECT fn_roster_snapshot() AS j") or []
    fingerprint = prod.fetch_json(prod_input_sql(on_prod, run)) or {}
    created = [
        int(c["id_fencer"]) for c in master.get("created") or [] if c.get("id_fencer") is not None
    ]
    taken = prod.fetch_json(
        "SELECT coalesce(jsonb_agg(id_fencer), '[]'::jsonb) AS j FROM tbl_fencer "
        f"WHERE id_fencer = ANY ({_int_array(created)})"
    )
    parts = fingerprint.get("parts") or {}
    here_fields = prod_fields = None
    if run and ((run.get("jsonb_input_parts") or {}).get("event") != parts.get("event")):
        # R13: the event part differs, so read the fields to name the one that does.
        here_fields = target.fetch_json(f"SELECT fn_event_input_fields('{event_code}') AS j")
        prod_fields = prod.fetch_json(f"SELECT fn_event_input_fields('{on_prod}') AS j")
    result = evaluate(
        run,
        checks or {"event": event_code},
        ProdState(parts=parts, taken_ids=frozenset(taken or []), event_fields=prod_fields),
        main_commit=main_commit,
        roster=roster,
        environment=environment,
        event_fields=here_fields,
    )
    if run and not target.read_only:
        target.fetch_json(
            "SELECT jsonb_build_object('recorded', TRUE) AS j FROM "
            f"(SELECT fn_ingest_run_gate({int(run['id_ingest_run'])}, {_literal(result.to_json())})) x"
        )
    return result


def prod_input_sql(on_prod: str, run: Mapping[str, Any] | None) -> str:
    """The read of PROD's input fingerprint (I129, plan
    renamed-event-gate-mirror-dry-run-and-report rev 3, Q1 A). The part event
    hashes the code. When the run hashed a code that differs from PROD's, a
    rename alone made the difference: PROD's part event then hashes the code
    of the run, and each other field of the event still counts. With no such
    difference, the read is the same as before."""
    hashed = input_event_code(run or {})
    if not hashed or hashed == on_prod:
        return f"SELECT fn_event_input_fingerprint('{on_prod}') AS j"
    if not _EVENT_CODE.match(hashed):
        raise GateError(f"the run hashed a code that is not an exact event code: {hashed!r}")
    return f"SELECT fn_event_input_fingerprint('{on_prod}', '{hashed}') AS j"


def code_on_prod(event_code: str, target: Transport, prod: Transport, *, environment: str) -> str:
    """The code of the event on PROD (Q22 A; I110): `event_code` when the run
    records of the event keep no old code or PROD holds `event_code`, else the
    latest old code that PROD holds. A later CERT run before promote is such a
    case: it gave the event no new code, but an earlier run did. With no old
    code, the gate sends no extra read to PROD."""
    got = target.fetch_json(old_codes_sql(event_code, environment))
    olds = [
        str(c)
        for c in (got if isinstance(got, list) else [])
        if c and c != event_code and _EVENT_CODE.match(str(c))
    ]
    if not olds:
        return event_code
    listed = ", ".join(f"'{c}'" for c in [event_code, *olds])
    held = set(
        prod.fetch_json(
            "SELECT coalesce(jsonb_agg(txt_code), '[]'::jsonb) AS j FROM tbl_event "
            f"WHERE txt_code IN ({listed})"
        )
        or []
    )
    if event_code in held:
        return event_code
    return next((c for c in olds if c in held), event_code)


def _main_commit() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    return subprocess.run(
        ["git", "rev-parse", "origin/main"], check=True, capture_output=True, text=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    from python.pipeline.promotion.refresh import (
        CERT_REF,
        PROD_REF,
        LocalTransport,
        ManagementTransport,
    )

    parser = argparse.ArgumentParser(description="The CERT gate for one event (ADR-108 §5).")
    parser.add_argument("--event", required=True, help="exact event code")
    parser.add_argument("--target", default="cert", choices=("cert", "local"))
    parser.add_argument(
        "--main-commit", default=None, help="the commit on main (default: origin/main)"
    )
    parser.add_argument(
        "--no-record", action="store_true", help="read only: do not record the outcome"
    )
    args = parser.parse_args(argv)

    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required to read PROD", file=sys.stderr)
        return 1
    prod = ManagementTransport(PROD_REF, token, read_only=True)
    # `--no-record` is the read-only switch of the target, LOCAL included: a
    # read-only target makes `run_gate` write no gate record (GATE.LOCAL.01).
    target: Transport = (
        LocalTransport(read_only=args.no_record)
        if args.target == "local"
        else ManagementTransport(CERT_REF, token, read_only=args.no_record)
    )
    try:
        result = run_gate(
            args.event,
            target,
            prod,
            main_commit=args.main_commit or _main_commit(),
            environment=args.target,
        )
    except GateError as e:
        print(f"GATE STOPPED: {e}", file=sys.stderr)
        return 1
    print(f"Gate for {args.event} on {args.target}: {'PASSED' if result.passed else 'BLOCKED'}")
    for line in result.lines():
        print(f"  {line}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
