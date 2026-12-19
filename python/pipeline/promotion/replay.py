"""Promote: replay a verified CERT ingestion on PROD (ADR-108 §6, build step 12).

Promote copies nothing from CERT. For one exact event code it:

1. takes the latest CERT run of the event (tbl_ingest_run). The fencer sends of
   that run must be done (ADR-129, plan promote-waits-for-fencer-sends, D3 A):
   no new fencer of the event waits in "Nowo zaczytani", no send of a fencer of
   the run is SENDING, and no fencer of the run went to PROD after the run
   started. Else the promote refuses at once, with one sentence (kind
   `fencer_sends`). The commit of the run must be the one checked out:
   `promote.yml` checks out the commit the run recorded;
2. runs the gate again, reading CERT and PROD only;
3. checks what PROD holds for the event: nothing, an earlier FINISHED CERT run's
   result (day 2 of a multi-day event, or a correction), what CERT held when
   this run began (the run's prior, ADR-119 G17: after a recompute moved both
   sides), or this run's result, in which case the apply skips its writes.
   Anything else refuses;
4. plans the same ingestion against PROD (`plan_event`, reads only) and compares
   the plan with the run: every listing's hash, the created fencers and the
   birth-year moves, id for id;
5. applies the plan through `fn_promote_event_apply`, one call of the target's
   service-role API each (decision B, 3 Oct 2026): a dry run, which must report
   the run's result fingerprint, then the apply in one transaction. The API's
   time limit is the `authenticator` role's (8 s statement and lock timeouts on
   LOCAL and PROD); a call cut off by it is rolled back and refused;
6. after the commit sends the PROD staging report and the joining check, drains
   PROD's recompute queue to empty (promote holds `prod-write`, so it drains the
   queue itself rather than wait for the drain workflow queued behind it), and
   compares every drained event and the promoted one with CERT. A difference
   there cannot be rolled back, so it is reported loudly.

Every refusal before step 5's apply writes nothing. A call that ends without an
answer (the network, not the database) is not called a refusal: promote reads
PROD again and says what it holds.

Every attempt on PROD that reached a CERT run is recorded on that run's row,
the promote ledger (ADR-119 §3, D10): applied, skipped or refused, the reason
and the fingerprint, through a writable Management-API transport used for this
one write (`CertLedger`). A ledger that cannot be written never fails a
promote. A dry run and the LOCAL rehearsal record nothing (B8).

    python -m python.pipeline.promotion.replay --resolve --event PPW1-2026-2027
    python -m python.pipeline.promotion.replay --event PPW1-2026-2027 [--dry-run]
    python -m python.pipeline.promotion.replay --event PPW1-2026-2027 --prod-target local

`--prod-target local` is the rehearsal: CERT is the source and LOCAL stands in for
PROD. `--resolve` prints the commit of the latest CERT run, for `promote.yml`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

from python.supabase_token import supabase_access_token
from python.tools._backends import CERT_REF, PROD_REF

_CODE = re.compile(r"^[A-Za-z0-9_-]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_WEAPONS = ("EPEE", "FOIL", "SABRE")
_GENDERS = ("M", "F")
_SHA = re.compile(r"^[0-9a-f]{40}$")
PROMOTABLE = ("PLANNED", "IN_PROGRESS", "COMPLETED")
DRY_RUN_OK = "PROMOTE_DRY_RUN_OK "
MAX_DRAIN_ROUNDS = 20
TIME_LIMIT = re.compile(r"(statement|lock) timeout", re.I)
LOCAL_HOSTS = ("127.0.0.1", "localhost")


class PromoteRefused(Exception):
    """Promote stops; nothing has been written. `lines` lists the details.
    `kind` names the check that refused (ADR-124, D11 A): the ledger keeps it,
    and the results sync reads `source_changed`, a source that changed after the
    CERT run, as no error of the data the first time."""

    def __init__(self, message: str, lines: Sequence[str] = (), *, kind: str = "refused"):
        super().__init__(message)
        self.lines = list(lines)
        self.kind = kind


SOURCE_CHANGED = "source_changed"


def planned(call: Any) -> Any:
    """The plan of the promote, or the refusal of the promote. The plan reads
    the source again, so the content validation runs again (ADR-130 §8): a
    finding there stops the promote before a write on PROD."""
    from python.pipeline.content_validation import ContentFindings
    from python.pipeline.promotion.plan import PlanRefused

    try:
        return call()
    except (PlanRefused, ContentFindings) as e:
        raise PromoteRefused(f"[{e.kind}] {e}", kind="plan") from e


class ApplyError(Exception):
    """fn_promote_event_apply raised, and PostgreSQL rolled its transaction back; or,
    with `uncertain`, the call ended without an answer, so nobody knows yet."""

    def __init__(self, message: str, detail: str | None = None, *, uncertain: bool = False):
        super().__init__(message)
        self.detail = detail
        self.uncertain = uncertain


class Transport(Protocol):
    read_only: bool

    def fetch_json(self, sql: str) -> Any: ...


class Side(Protocol):
    name: str
    transport: Any

    def codes(self, text: str) -> tuple[bool, list[str]]: ...

    def latest_run(self, code: str) -> dict | None: ...

    def earlier_fingerprints(self, code: str, before: int) -> list[str]: ...

    def old_codes(self, code: str) -> list[str]: ...

    def event_state(self, code: str) -> dict | None: ...

    def open_fencer_sends(self, code: str, run_id: int) -> dict[str, list[str]]: ...

    def codes_of(self, ids: list[int]) -> list[str]: ...

    def fingerprints(self, codes: list[str]) -> dict[str, str]: ...

    def start_list(self, pzsz_event: int, weapon: str, gender: str, sha256: str) -> dict | None: ...


class Applier(Protocol):
    def apply(self, params: dict) -> dict: ...


class After(Protocol):
    def report(self, plan: Any, code: str) -> None: ...

    def drain(self) -> list[int]: ...


class Ledger(Protocol):
    def record(self, run_id: int, entry: dict) -> None: ...


def linked_text(n: int) -> str:
    """FR-198: the count of entries that the apply linked, for the job log and Telegram."""
    return "1 entry linked to its fencer" if n == 1 else f"{n} entries linked to their fencer"


@dataclass
class Outcome:
    event_code: str
    run_id: int
    fingerprint: str
    status: str
    applied: bool = False
    skipped: bool = False
    writes: int = 0
    linked: int = 0
    drained: list[str] = field(default_factory=list)
    differences: list[str] = field(default_factory=list)


# --------------------------------------------------------------------- rules


def resolve_code(text: str, exact: bool, matches: Sequence[str]) -> str:
    """The exact event code, or a refusal that lists the codes `text` starts."""
    if exact:
        return text
    if matches:
        raise PromoteRefused(
            f"{text} is not an exact event code. Promote one of: {', '.join(matches)}."
        )
    raise PromoteRefused(f"There is no event {text} on CERT.")


def prior_fingerprint(
    code: str,
    *,
    run_fp: str,
    state: Mapping[str, Any] | None,
    earlier: Sequence[str],
    run_prior: str | None = None,
) -> str | None:
    """What PROD must hold for the apply to replace it: None for nothing (or for
    this run's own result, which the apply skips), an earlier FINISHED CERT
    run's result fingerprint, or `run_prior`, what CERT held when this run
    began (ADR-119 G17: a recompute can move both sides away from every
    earlier run's fingerprint; from the same start the apply makes the same
    change). Anything else refuses."""
    if state is None:
        raise PromoteRefused(
            f"{code} does not exist on PROD. Promote the calendar first (promote.py --mode calendar)."
        )
    status = state.get("status")
    if status not in PROMOTABLE:
        raise PromoteRefused(f"{code} is {status} on PROD; promote writes {', '.join(PROMOTABLE)}.")
    held = state.get("fingerprint")
    if held == run_fp or not state.get("has_results"):
        return None
    if held in earlier or (run_prior is not None and held == run_prior):
        return held
    raise PromoteRefused(
        f"PROD holds results for {code} that no FINISHED CERT run produced "
        f"(fingerprint {str(held)[:12]}). Promote never overwrites them: find where they came "
        "from, then decide on PROD."
    )


def _round_key(r: Mapping[str, Any]) -> str:
    return str(r.get("uuid") or r.get("name"))


def source_differences(run: Mapping[str, Any], plan: Mapping[str, Any]) -> list[str]:
    """Each listing whose hash differs from the CERT run's, was added or is gone,
    and a schedule that changed."""
    out: list[str] = []
    before = (run.get("schedule") or {}).get("sha256")
    now = (plan.get("schedule") or {}).get("sha256")
    if before != now:
        out.append(
            "The event's schedule changed since the CERT run (listings added, removed, renamed or finished)."
        )
    cert = {_round_key(r): r for r in run.get("rounds") or []}
    prod = {_round_key(r): r for r in plan.get("rounds") or []}
    for key in sorted(set(cert) | set(prod)):
        a, b = cert.get(key), prod.get(key)
        if b is None:
            out.append(f"{(a or {}).get('name')}: read by the CERT run, not found now.")
        elif a is None:
            out.append(f"{b.get('name')}: found now, not read by the CERT run.")
        elif a.get("sha256") != b.get("sha256"):
            out.append(f"{a.get('name')}: the listing changed since the CERT run.")
        elif a.get("start_list_sha256") != b.get("start_list_sha256"):
            # ADR-111 §6: a PZSz listing's birth years come from its start list.
            out.append(f"{a.get('name')}: the PZSz start list changed since the CERT run.")
    return out


def stored_start_lists(cert: Side, code: str, listings: Mapping[str, Any]) -> dict | None:
    """The PZSz start lists the CERT run used, read back from CERT by its PZSz
    event and each round's weapon, gender and hash (ADR-112 §4). None for a
    run that read no start list. Promote never fetches pzszerm.pl: a version
    that is not stored, or no longer matches its hash, refuses."""
    from python.scrapers.pzsz_start_list_store import StoredStartListError, from_row

    pzsz_event = listings.get("pzsz_event")
    if pzsz_event is None:
        return None
    lists: dict[tuple[str, str], Any] = {}
    for r in listings.get("rounds") or []:
        sha = r.get("start_list_sha256")
        if not sha:
            continue
        key = (str(r.get("weapon")), str(r.get("gender")))
        row = cert.start_list(int(pzsz_event), key[0], key[1], str(sha))
        if row is None:
            raise PromoteRefused(
                f"The PZSz start list the CERT run of {code} used for {r.get('name')} "
                f"({key[0]}/{key[1]}, {str(sha)[:12]}) is not stored on CERT. Re-ingest CERT "
                "and promote again."
            )
        try:
            lists[key] = from_row(row)
        except StoredStartListError as e:
            raise PromoteRefused(f"{e} Re-ingest CERT and promote again.") from e
    return lists


def _text(v: Any) -> str:
    return "" if v is None else str(v)


def master_differences(
    master: Mapping[str, Any], plan: Any, before: Mapping[int, Mapping[str, Any]]
) -> list[str]:
    """The plan's created fencers and birth-year moves against the CERT run's,
    id for id. `before` is PROD's row of each fencer whose birth year the plan
    writes; a write that leaves PROD's value is not a move."""
    out: list[str] = []
    cert_new = {
        int(c["id_fencer"]): (_text(c.get("surname")), _text(c.get("first_name")))
        for c in master.get("created") or []
    }
    plan_new = {
        int(c["id_fencer"]): (_text(c.get("surname")), _text(c.get("first_name")))
        for c in plan.created
    }
    for i in sorted(set(cert_new) | set(plan_new)):
        if cert_new.get(i) != plan_new.get(i):
            out.append(
                f"Fencer #{i}: the CERT run created {' '.join(cert_new.get(i, ('nobody',)))}, "
                f"the plan creates {' '.join(plan_new.get(i, ('nobody',)))}."
            )
    last: dict[int, tuple[Any, bool]] = {}
    for op in plan.ops:
        if op.get("op") == "update_fencer_birth_year" and int(op["id_fencer"]) not in plan_new:
            last[int(op["id_fencer"])] = (op["birth_year"], bool(op.get("estimated")))
    plan_moved = {
        i: v
        for i, v in last.items()
        if (
            (before.get(i) or {}).get("int_birth_year"),
            bool((before.get(i) or {}).get("bool_birth_year_estimated")),
        )
        != v
    }
    cert_moved = {
        int(m["id_fencer"]): (m.get("to"), bool(m.get("estimated_to")))
        for m in master.get("birth_year_moved") or []
    }
    for i in sorted(set(cert_moved) | set(plan_moved)):
        if cert_moved.get(i) != plan_moved.get(i):
            out.append(
                f"Fencer #{i}: the CERT run moved the birth year to {cert_moved.get(i, 'nothing')}, "
                f"the plan to {plan_moved.get(i, 'nothing')} (year, estimated)."
            )
    return out


def check_target(target: str, url: str) -> None:
    """The API the apply calls is the target's."""
    api = urlparse(url or "").hostname or ""
    if target == "local":
        ok = api in LOCAL_HOSTS
    elif target == "prod":
        ok = api.startswith(f"{PROD_REF}.") and CERT_REF not in api
    else:
        ok = False
    if not ok:
        raise PromoteRefused(f"SUPABASE_URL is not {target}'s API (host {api or 'unset'}).")


# --------------------------------------------------------------------- the run


def replay(
    event_code: str,
    *,
    cert: Side,
    prod: Side,
    prod_db: Any,
    applier: Applier,
    commit: str,
    after: After | None = None,
    write: bool = True,
    gate_fn: Callable[..., Any] | None = None,
    plan_fn: Callable[..., Any] | None = None,
    log: Callable[[str], None] = print,
    ledger: Ledger | None = None,
) -> Outcome:
    """Replay the latest CERT run of `event_code` on PROD. `write=False` stops
    after the dry apply. `ledger` records the outcome on the run (D10)."""
    code = resolve_code(event_code, *cert.codes(event_code))
    run = cert.latest_run(code)
    if run is None:
        raise PromoteRefused(
            f"No recorded CERT run of {code}. Run ingest-event.yml with target cert first."
        )
    run_id = int(run["id_ingest_run"])
    try:
        outcome = _replay_run(
            code,
            run,
            prod_code=prod_code_of(code, cert, prod),
            cert=cert,
            prod=prod,
            prod_db=prod_db,
            applier=applier,
            commit=commit,
            after=after,
            write=write,
            gate_fn=gate_fn,
            plan_fn=plan_fn,
            log=log,
        )
    except PromoteRefused as e:
        if write:
            # D5 A: the row keeps the lines of the refusal (the gate's findings).
            entry = {
                "outcome": "refused",
                "fingerprint": None,
                "reason": str(e),
                "kind": e.kind,
                "lines": list(e.lines),
            }
            _record(ledger, run_id, entry, log)
        raise
    if write and outcome.applied:
        # `skipped` means that PROD already held the run's result (ADR-108 §6);
        # the apply can still write the event's record and set its status, so
        # the entry names both (I144, Q9 A, 30 Nov 2026).
        entry = {
            "outcome": "skipped" if outcome.skipped else "applied",
            "fingerprint": outcome.fingerprint,
            "reason": "; ".join(outcome.differences) or None,
            "status": outcome.status,
            "writes": outcome.writes,
            "linked": outcome.linked,
        }
        _record(ledger, run_id, entry, log)
    return outcome


FENCER_SENDS = "fencer_sends"


def _fencers(n: int) -> str:
    return f"{n} new fencer" + ("" if n == 1 else "s")


def _fencer_sends_done(code: str, run_id: int, sends: Mapping[str, Sequence[str]]) -> None:
    """D3 A (ADR-129 R24): the promote of a run waits for the fencer sends of the
    run. On 18 Dec 2026 a promote replayed a run made before its seven new
    fencers went to PROD; the gate then found the roster changed and the ids
    taken. This check says the cause in one sentence, before the gate."""
    waiting = list(sends.get("waiting") or [])
    sending = list(sends.get("sending") or [])
    after = list(sends.get("after") or [])
    if waiting:
        raise PromoteRefused(
            f"{_fencers(len(waiting))} of {code} still {'waits' if len(waiting) == 1 else 'wait'} "
            "in Nowo zaczytani: "
            f"{', '.join(waiting)}. Save, merge or delete each one. The last send starts "
            "the CERT ingest again, and the promote follows when its gate passes.",
            waiting,
            kind=FENCER_SENDS,
        )
    if sending:
        raise PromoteRefused(
            f"The send to PROD of {_fencers(len(sending))} of {code} is not finished: "
            f"{', '.join(sending)}. The last send starts the CERT ingest again, and the "
            "promote follows when its gate passes.",
            sending,
            kind=FENCER_SENDS,
        )
    if after:
        raise PromoteRefused(
            f"CERT run {run_id} of {code} started before {_fencers(len(after))} of the run "
            f"went to PROD: {', '.join(after)}. The CERT ingest must run again after the "
            "sends; the promote follows when its gate passes.",
            after,
            kind=FENCER_SENDS,
        )


def _record(ledger: Ledger | None, run_id: int, entry: dict, log: Callable[[str], None]) -> None:
    """The ledger write; a failure is logged, never a promote failure (D10)."""
    if ledger is None:
        return
    try:
        ledger.record(run_id, entry)
    except Exception as e:  # the promote's outcome stands whatever the ledger does
        log(f"(promote ledger not written: {type(e).__name__}: {e})")


def expected_inputs(run: Mapping[str, Any], on_prod: str) -> dict[str, Any]:
    """The input parts that the apply on PROD compares (I132, plan
    renamed-event-gate-mirror-dry-run-and-report rev 4, Q4 A): the parts of
    the CERT run, and the key `as_code` when the run hashed a code that differs
    from the code on PROD. The apply then hashes PROD's part event as that
    code, as the gate does. An apply before migration 20261129000002 ignores
    the key."""
    from python.pipeline.promotion.run_record import input_event_code

    inputs = dict(run.get("jsonb_input_parts") or {})
    hashed = input_event_code(run)
    if hashed and hashed != on_prod:
        inputs["as_code"] = hashed
    return inputs


def prod_code_of(code: str, cert: Side, prod: Side) -> str:
    """The code of the event on PROD (Q22 A, plan ftl-results-api-reader rev 11,
    03.13; I110): `code` when PROD holds it, else the latest old code that a
    CERT run of the event keeps (`run_record.old_codes_sql`) and PROD holds.
    The replay then gives PROD the new code. Else `code`, and the check of
    PROD's event refuses as before."""
    olds = [c for c in cert.old_codes(code) if c and c != code]
    if not olds or prod.event_state(code) is not None:
        return code  # an event that was never renamed reads PROD as before
    return next((c for c in olds if prod.event_state(c) is not None), code)


def _replay_run(
    code: str,
    run: Mapping[str, Any],
    *,
    prod_code: str | None = None,
    cert: Side,
    prod: Side,
    prod_db: Any,
    applier: Applier,
    commit: str,
    after: After | None,
    write: bool,
    gate_fn: Callable[..., Any] | None,
    plan_fn: Callable[..., Any] | None,
    log: Callable[[str], None],
) -> Outcome:
    """`replay` once the run is known: steps 1–6 of the module's description."""
    from python.pipeline.promotion.gate import run_gate
    from python.pipeline.promotion.plan import plan_event

    gate_call = gate_fn or run_gate
    plan_call = plan_fn or plan_event
    run_id = int(run["id_ingest_run"])
    # Q22 A: PROD's code of the event, the old one until the replay renames it.
    on_prod = prod_code or code
    other = {"prod_code": on_prod} if on_prod != code else {}
    _fencer_sends_done(code, run_id, cert.open_fencer_sends(code, run_id))
    if run.get("txt_git_commit") != commit:
        raise PromoteRefused(
            f"The CERT run {run_id} used commit {run.get('txt_git_commit')}, but {commit} is checked "
            "out. Promote runs the code the CERT run ran: promote.yml checks that commit out.",
            kind="commit",
        )
    gate = gate_call(
        code, cert.transport, prod.transport, main_commit=commit, environment="cert", **other
    )
    if not gate.passed:
        raise PromoteRefused(
            f"The gate blocks promote of {code} (CERT run {run_id}).", gate.lines(), kind="gate"
        )
    log(f"gate: passed for CERT run {run_id}")
    fingerprint = run.get("txt_result_fingerprint")
    if not fingerprint:
        raise PromoteRefused(
            f"The CERT run {run_id} recorded no result fingerprint; re-ingest CERT.",
            kind="fingerprint",
        )
    prior = prior_fingerprint(
        code,
        run_fp=fingerprint,
        state=prod.event_state(on_prod),
        earlier=cert.earlier_fingerprints(code, run_id),
        run_prior=run.get("txt_prior_fingerprint"),
    )

    master = run.get("jsonb_master_data") or {}
    listings = run.get("jsonb_listings") or {}
    pzsz_lists = stored_start_lists(cert, code, listings)
    # ADR-113: an international run's result slots and URLs, which the plan
    # reads exactly; a domestic run records none.
    extra = {"sources": listings["sources"]} if listings.get("sources") is not None else {}
    plan = planned(
        lambda: plan_call(
            on_prod,
            int(run["int_season_end_year"]),
            prod_db,
            url_event=run["url_event"],
            created=master.get("created") or [],
            pzsz_event=listings.get("pzsz_event"),
            pzsz_start_lists=pzsz_lists,
            taken=listings.get("rounds") or [],
            **extra,
        )
    )
    diffs = source_differences(run.get("jsonb_listings") or {}, plan.listings)
    if diffs:
        raise PromoteRefused(
            f"The source of {code} changed since the CERT run: re-ingest CERT and promote again.",
            diffs,
            kind=SOURCE_CHANGED,
        )
    created = {int(c["id_fencer"]) for c in plan.created}
    moved = sorted(
        {
            int(op["id_fencer"])
            for op in plan.ops
            if op.get("op") == "update_fencer_birth_year" and int(op["id_fencer"]) not in created
        }
    )
    before = prod_db.fetch_fencer_basics_batch(moved) if moved else {}
    diffs = master_differences(master, plan, before)
    if diffs:
        raise PromoteRefused(
            f"The plan of {code} differs from the CERT run's master data.",
            diffs,
            kind="master_data",
        )
    if plan.status is None:
        raise PromoteRefused(
            f"The plan of {code} commits nothing; there is nothing to promote.", kind="nothing"
        )
    log(f"plan: {len(plan.ops)} operation(s), status {plan.status}, prior {prior or 'none'}")

    params = {
        "p_event_code": on_prod,
        "p_plan": json.loads(json.dumps(plan.to_json(), default=str)),
        "p_expected_fingerprint": fingerprint,
        "p_expected_inputs": expected_inputs(run, on_prod),
        "p_prior_fingerprint": prior,
        "p_status": plan.status,
        "p_dry_run": True,
    }
    try:
        applier.apply(params)
    except ApplyError as e:
        message = str(e)
        if message != DRY_RUN_OK + fingerprint:
            raise PromoteRefused(
                f"The dry run of {code} did not end on the CERT run's fingerprint: {message}",
                [e.detail] if e.detail else [],
                kind="dry_run",
            ) from e
    else:
        raise PromoteRefused(
            f"The dry run of {code} returned instead of raising {DRY_RUN_OK.strip()}.",
            kind="dry_run",
        )
    log(f"dry run: {fingerprint[:12]}")
    outcome = Outcome(code, run_id, fingerprint, plan.status)
    if not write:
        return outcome

    try:
        result = applier.apply({**params, "p_dry_run": False}) or {}
    except ApplyError as e:
        if e.uncertain:
            # A committed apply gave PROD the new code; else PROD keeps the old one.
            now = prod.event_state(code)
            if now is None and on_prod != code:
                now = prod.event_state(on_prod)
            held = (now or {}).get("fingerprint")
            if held != fingerprint:
                raise PromoteRefused(
                    f"The apply of {code} ended without an answer ({e}). PROD's event now holds "
                    f"{str(held)[:12]}, not the CERT run's {fingerprint[:12]}. Run promote again: "
                    "it skips what PROD already holds and refuses anything else.",
                    kind="apply",
                ) from e
            log(f"the apply's call ended without an answer ({e}); PROD holds the CERT run's result")
            result = {"skipped": False, "writes": 0}
        else:
            lines = (
                [
                    "The API's time limit cut the call off (the authenticator role's statement "
                    "and lock timeouts) and PostgreSQL rolled it back. Retry when PROD is quiet; "
                    "an event too large for the limit needs a direct database connection "
                    "(ADR-108 §6, option A)."
                ]
                if TIME_LIMIT.search(str(e))
                else []
            )
            raise PromoteRefused(
                f"The apply of {code} refused, and nothing was written: {e}", lines, kind="apply"
            ) from e
    outcome.applied = True
    outcome.skipped = bool(result.get("skipped"))
    outcome.writes = int(result.get("writes") or 0)
    outcome.linked = int(result.get("linked") or 0)
    log(
        f"applied: {outcome.writes} write(s){' (PROD already held the run)' if outcome.skipped else ''}, "
        f"{linked_text(outcome.linked)}"
    )

    if after is not None:
        try:
            after.report(plan, code)
        except Exception as e:  # the apply has committed; a report never undoes it
            log(f"(PROD staging report skipped: {e})")
        ids: list[int] = []
        for _ in range(MAX_DRAIN_ROUNDS):
            batch = after.drain()
            if not batch:
                break
            ids += batch
        else:
            outcome.differences.append(
                f"PROD's recompute queue was not empty after {MAX_DRAIN_ROUNDS} drains."
            )
        outcome.drained = prod.codes_of(sorted(set(ids)))
    codes = sorted({code, *outcome.drained})
    a, b = cert.fingerprints(codes), prod.fingerprints(codes)
    for c in codes:
        if a.get(c) != b.get(c):
            outcome.differences.append(
                f"{c}: CERT holds {str(a.get(c))[:12]}, PROD holds {str(b.get(c))[:12]} after the drain."
            )
    return outcome


# --------------------------------------------------------------------- I/O


class SqlSide:
    """One database, read only, through a transport (Management API or LOCAL psql)."""

    def __init__(self, name: str, transport: Transport):
        if not getattr(transport, "read_only", False):
            raise PromoteRefused(f"{name} is read through a read-only transport only.")
        self.name = name
        self.transport = transport

    @staticmethod
    def _code(code: str) -> str:
        if not _CODE.match(code or ""):
            raise PromoteRefused(f"not an event code: {code!r}")
        return code

    def codes(self, text: str) -> tuple[bool, list[str]]:
        t = self._code(text)
        got = (
            self.transport.fetch_json(
                "SELECT jsonb_build_object("
                f"'exact', EXISTS (SELECT 1 FROM tbl_event WHERE txt_code = '{t}'), "
                "'matches', coalesce((SELECT jsonb_agg(e.txt_code ORDER BY e.txt_code) FROM tbl_event e "
                "JOIN tbl_season s ON s.id_season = e.id_season "
                f"WHERE s.bool_active AND starts_with(e.txt_code, '{t}')), '[]'::jsonb)) AS j"
            )
            or {}
        )
        return bool(got.get("exact")), list(got.get("matches") or [])

    def latest_run(self, code: str) -> dict | None:
        return self.transport.fetch_json(
            "SELECT to_jsonb(r) AS j FROM tbl_ingest_run r "
            f"WHERE r.txt_event_code = '{self._code(code)}' AND r.txt_environment = 'cert' "
            "ORDER BY r.id_ingest_run DESC LIMIT 1"
        )

    def start_list(self, pzsz_event: int, weapon: str, gender: str, sha256: str) -> dict | None:
        if weapon not in _WEAPONS or gender not in _GENDERS or not _SHA256.match(sha256 or ""):
            raise PromoteRefused(
                f"not a start-list key: {weapon!r}/{gender!r}/{str(sha256)[:16]!r}"
            )
        return self.transport.fetch_json(
            "SELECT to_jsonb(l) AS j FROM tbl_pzsz_start_list l "
            f"WHERE l.id_pzsz_event = {int(pzsz_event)} AND l.enum_weapon = '{weapon}' "
            f"AND l.enum_gender = '{gender}' AND l.txt_sha256 = '{sha256}' "
            "ORDER BY l.id_pzsz_start_list DESC LIMIT 1"
        )

    def open_fencer_sends(self, code: str, run_id: int) -> dict[str, list[str]]:
        """D3 A: the fencer sends of run `run_id` that are not done. `waiting`:
        the new fencers of the event that wait in Nowo zaczytani
        (fn_fencers_made_by_ingest); `sending`: a send of a fencer that the run
        made has the state SENDING; `after`: a fencer that the run made went to
        PROD after the run started. A send names its fencer in the row (a
        save), in the payload (a delete) or as the duplicate (a merge)."""
        c = self._code(code)
        made = (
            "SELECT (e ->> 'id_fencer')::INT AS id, "
            "concat_ws(' ', e ->> 'surname', e ->> 'first_name') AS name "
            "FROM tbl_ingest_run r, jsonb_array_elements(coalesce(r.jsonb_master_data -> 'created', "
            f"'[]'::jsonb)) e WHERE r.id_ingest_run = {int(run_id)}"
        )
        sends = (
            "SELECT DISTINCT m.name, s.txt_state, s.ts_updated FROM made m JOIN tbl_fencer_send s "
            "ON m.id IN (s.id_fencer, (s.jsonb_payload ->> 'id_fencer')::INT, "
            "(s.jsonb_payload -> 'duplicate' ->> 'id_fencer')::INT)"
        )
        answer = self.transport.fetch_json(
            f"WITH made AS ({made}), sends AS ({sends}) SELECT jsonb_build_object("
            "'waiting', (SELECT coalesce(jsonb_agg(concat_ws(' ', f.txt_surname, f.txt_first_name) "
            "ORDER BY f.txt_surname, f.txt_first_name), '[]'::jsonb) "
            "FROM fn_fencers_made_by_ingest() w JOIN tbl_fencer f ON f.id_fencer = w.id_fencer "
            f"WHERE w.bool_waits AND w.txt_event_code = '{c}'), "
            "'sending', (SELECT coalesce(jsonb_agg(DISTINCT x.name), '[]'::jsonb) FROM sends x "
            "WHERE x.txt_state = 'SENDING'), "
            "'after', (SELECT coalesce(jsonb_agg(DISTINCT x.name), '[]'::jsonb) FROM sends x "
            "WHERE x.txt_state = 'WRITTEN' AND x.ts_updated > (SELECT r.ts_started "
            f"FROM tbl_ingest_run r WHERE r.id_ingest_run = {int(run_id)}))) AS j"
        )
        answer = answer or {}
        return {k: [str(n) for n in answer.get(k) or []] for k in ("waiting", "sending", "after")}

    def earlier_fingerprints(self, code: str, before: int) -> list[str]:
        return list(
            self.transport.fetch_json(
                "SELECT coalesce(jsonb_agg(r.txt_result_fingerprint ORDER BY r.id_ingest_run DESC), "
                "'[]'::jsonb) AS j FROM tbl_ingest_run r "
                f"WHERE r.txt_event_code = '{self._code(code)}' AND r.txt_environment = 'cert' "
                f"AND r.txt_status = 'FINISHED' AND r.id_ingest_run < {int(before)} "
                "AND r.txt_result_fingerprint IS NOT NULL"
            )
            or []
        )

    def old_codes(self, code: str) -> list[str]:
        from python.pipeline.promotion.run_record import old_codes_sql

        got = self.transport.fetch_json(old_codes_sql(self._code(code), "cert"))
        return [str(c) for c in (got if isinstance(got, list) else []) if _CODE.match(str(c))]

    def event_state(self, code: str) -> dict | None:
        return self.transport.fetch_json(
            "SELECT jsonb_build_object('status', e.enum_status, "
            "'fingerprint', fn_event_result_fingerprint(e.txt_code), "
            "'has_results', EXISTS (SELECT 1 FROM tbl_result r JOIN tbl_tournament t "
            "ON t.id_tournament = r.id_tournament WHERE t.id_event = e.id_event)) AS j "
            f"FROM tbl_event e WHERE e.txt_code = '{self._code(code)}'"
        )

    def codes_of(self, ids: list[int]) -> list[str]:
        if not ids:
            return []
        array = "ARRAY[" + ", ".join(str(int(i)) for i in ids) + "]::INT[]"
        return list(
            self.transport.fetch_json(
                "SELECT coalesce(jsonb_agg(txt_code ORDER BY txt_code), '[]'::jsonb) AS j "
                f"FROM tbl_event WHERE id_event = ANY ({array})"
            )
            or []
        )

    def fingerprints(self, codes: list[str]) -> dict[str, str]:
        if not codes:
            return {}
        array = "ARRAY[" + ", ".join(f"'{self._code(c)}'" for c in codes) + "]"
        return dict(
            self.transport.fetch_json(
                "SELECT coalesce(jsonb_object_agg(e.txt_code, fn_event_result_fingerprint(e.txt_code)), "
                f"'{{}}'::jsonb) AS j FROM tbl_event e WHERE e.txt_code = ANY ({array})"
            )
            or {}
        )


class ApiApplier:
    """fn_promote_event_apply as one call of the target's service-role API (PostgREST).
    The function is one transaction: a raise rolls everything back. A database error
    is certain; a call that ends without an answer is `uncertain`."""

    def __init__(self, db: Any):
        self._sb = db._sb

    def apply(self, params: dict) -> dict:
        from postgrest.exceptions import APIError

        try:
            return self._sb.rpc("fn_promote_event_apply", params).execute().data or {}
        except APIError as e:
            raise ApplyError(e.message or str(e), e.details) from e
        except Exception as e:  # the network, not the database: nobody knows yet
            raise ApplyError(f"{type(e).__name__}: {e}", uncertain=True) from e


class ProdAfter:
    """After the commit, on the target: the staging report and joining check, and
    one round of PROD's recompute drain."""

    def __init__(self, db: Any, notifier: Any, *, md_target: str, label: str):
        self.db = db
        self.notifier = notifier
        self.md_target = md_target
        self.label = label

    def report(self, plan: Any, code: str) -> None:
        from python.pipeline import ingest_cli

        event = self.db.find_event_by_code(code)
        sources = next(
            (op["sources"] for op in plan.ops if op.get("op") == "set_event_ingest_sources"), None
        )
        post = ingest_cli._fire_staging_report(
            event, plan.contexts, self.db, source_decisions=sources, md_target=self.md_target
        )
        ingest_cli._send_staging_via_telegram(
            self.notifier,
            code,
            post,
            n_tournaments=len(plan.contexts),
            reason=f"promoted to {self.label}",
            hint=None,
        )
        ingest_cli._after_event_run(event, self.db, self.notifier)

    def drain(self) -> list[int]:
        from python.pipeline.recompute.worker import drain_recompute_queue

        return drain_recompute_queue(self.db, debounce_window=0)


class CertLedger:
    """The promote ledger on the CERT run row (ADR-119 §3, D10): one call of
    fn_ingest_run_promote through a writable transport used for nothing else.
    The Actions run is added here; the database sets the time."""

    def __init__(self, transport: Transport):
        if getattr(transport, "read_only", True):
            raise PromoteRefused(
                "The promote ledger writes CERT's run row: it needs a writable transport."
            )
        self.transport = transport

    def record(self, run_id: int, entry: dict) -> None:
        from python.pipeline.promotion.refresh import _literal as literal
        from python.pipeline.promotion.run_record import run_url

        payload = {**entry, "run_url": run_url()}
        self.transport.fetch_json(
            "SELECT jsonb_build_object('recorded', TRUE) AS j FROM "
            f"(SELECT fn_ingest_run_promote({int(run_id)}, {literal(payload)})) x"
        )


def ledger_for(prod_target: str, *, dry_run: bool, token: str) -> CertLedger | None:
    """The ledger of a promote to PROD; a dry run and the LOCAL rehearsal keep
    none, since the daily close reads it as PROD's (B8)."""
    if prod_target != "prod" or dry_run:
        return None
    from python.pipeline.promotion.refresh import ManagementTransport

    return CertLedger(ManagementTransport(CERT_REF, token, read_only=False))


def _head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()


def _output(**values: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def main(argv: Iterable[str] | None = None) -> int:
    from python.pipeline.notifications import TelegramNotifier
    from python.pipeline.promotion.refresh import LocalTransport, ManagementTransport

    ap = argparse.ArgumentParser(description="Promote: replay a verified CERT run (ADR-108 §6).")
    ap.add_argument("--event", required=True, help="exact event code")
    ap.add_argument("--prod-target", choices=("prod", "local"), default="prod")
    ap.add_argument("--dry-run", action="store_true", help="plan, compare and dry-apply only")
    ap.add_argument("--resolve", action="store_true", help="print the latest CERT run's commit")
    ap.add_argument(
        "--quiet",
        action="store_true",
        help="send nothing to Telegram: the results sync reports the cycle in one line "
        "(ADR-119 §4, R3.2 A); the ledger still records the outcome",
    )
    args = ap.parse_args(list(argv) if argv is not None else None)

    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required to read CERT", file=sys.stderr)
        return 1
    notifier = (
        None
        if args.quiet
        else TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        )
    )
    label = "PROD" if args.prod_target == "prod" else "LOCAL (rehearsal)"
    try:
        cert = SqlSide("cert", ManagementTransport(CERT_REF, token, read_only=True))
        if args.resolve:
            code = resolve_code(args.event, *cert.codes(args.event))
            run = cert.latest_run(code)
            commit = str((run or {}).get("txt_git_commit") or "")
            if run is None or not _SHA.match(commit):
                raise PromoteRefused(
                    f"No recorded CERT run of {code}. Run ingest-event.yml with target cert first."
                )
            print(f"{code}: CERT run {run['id_ingest_run']} ({run['txt_status']}), commit {commit}")
            _output(commit=commit, event=code)
            return 0
        prod_transport: Transport = (
            ManagementTransport(PROD_REF, token, read_only=True)
            if args.prod_target == "prod"
            else LocalTransport(read_only=True)
        )
        check_target(args.prod_target, os.environ.get("SUPABASE_URL", ""))
        prod = SqlSide(args.prod_target, prod_transport)
        from python.pipeline.db_connector import create_db_connector

        prod_db = create_db_connector()
        outcome = replay(
            args.event,
            cert=cert,
            prod=prod,
            prod_db=prod_db,
            applier=ApiApplier(prod_db),
            commit=_head(),
            after=ProdAfter(
                prod_db,
                notifier,
                md_target="storage" if args.prod_target == "prod" else "local",
                label=label,
            ),
            write=not args.dry_run,
            ledger=ledger_for(args.prod_target, dry_run=args.dry_run, token=token),
        )
    except PromoteRefused as e:
        # D12 (G33): a refusal can name a fencer; Telegram and the ledger get
        # it whole, the public log only that it was refused.
        print(
            f"Promote of {args.event} to {label} refused "
            "(the reason is in Telegram and on the CERT run's row)",
            file=sys.stderr,
        )
        if notifier is not None:
            notifier.error(
                "\n".join([f"Promote of {args.event} to {label} refused: {e}", *e.lines])
            )
        _output(applied="false")
        return 1
    _output(
        applied="true" if outcome.applied else "false",
        event=outcome.event_code,
        writes=str(outcome.writes),
    )
    if not outcome.applied:
        print(
            f"Dry run of {outcome.event_code} on {label}: would end on {outcome.fingerprint[:12]}"
        )
        return 0
    summary = (
        f"Promoted {outcome.event_code} to {label}: CERT run {outcome.run_id}, "
        f"{outcome.writes} write(s){', PROD already held it' if outcome.skipped else ''}, "
        f"{linked_text(outcome.linked)}, "
        f"status {outcome.status}; drained {len(outcome.drained)} event(s)."
    )
    print(summary)
    if outcome.differences:
        text = "\n".join(
            [f"{summary}\nAFTER THE DRAIN {label} DIFFERS FROM CERT:", *outcome.differences]
        )
        print(text, file=sys.stderr)
        if notifier is not None:
            notifier.error(text)
        return 2
    if notifier is not None:
        notifier.success(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
