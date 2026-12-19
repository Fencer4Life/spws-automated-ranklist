"""The record of one CERT ingestion, which promote replays (ADR-108 §4).

`ingest-event.yml` with target cert opens a tbl_ingest_run row before the
ingestion writes anything and closes it when the run ends. The database
computes the input fingerprint and the master-data changes
(fn_ingest_run_open, fn_ingest_run_finish), so CERT and PROD compute them the
same way. This module adds what only the run knows: the commit that ran, the
URL it ingested, and a hash of the schedule and of every source listing as
parsed. Promote recomputes those hashes with the functions below before it
replays, so a listing the organiser changed after the CERT run is refused.

The two hashes have one form for each reader of one source: FencingTimeLive has
two readers (python/scrapers/ftl_source.py), and one listing must give one hash
through each of them. `canonical_name` is the one owner of that form of a name.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from python.pipeline.ir import ParsedResult

ENVIRONMENTS = ("local", "cert")
ROOT = Path(__file__).resolve().parents[3]


def _sha256(obj: Any) -> str:
    """A hash of canonical JSON: sorted keys, no spacing, dates as ISO text."""
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# The marks that one reader writes in a name and the other does not: "Men's"
# and "Mens" are one listing (an FIE event of the API test of 28 Nov 2026).
_APOSTROPHES = str.maketrans("", "", "'\u2019\u2018`\u00b4")


def canonical_name(text: object) -> str:
    """A name as the hashes compare it: the case folded, one space between two
    words, no apostrophe. A letter with a diacritic stays, so a changed letter
    is a change. The old reader of FencingTimeLive gives a surname in capital
    letters and the FTL_API reader gives title case: one source, one name."""
    return " ".join(str(text or "").translate(_APOSTROPHES).casefold().split())


def _hashed_row(result: ParsedResult) -> dict:
    """One parsed row as the hash holds it: each fact of the row, the name in
    its canonical form, and no row ID. The row ID is the reader's own (the ID of
    a page, the ID of the API, or a number of the sequence)."""
    row = dataclasses.asdict(result)
    del row["source_row_id"]
    row["fencer_name"] = canonical_name(result.fencer_name)
    return row


def old_codes_sql(event_code: str, environment: str) -> str:
    """The SQL of the old codes of an event, the latest first (Q22 A, plan
    ftl-results-api-reader rev 11, 03.13; I110). A run that gave the event a new
    code moved each run record of the event to it, and it keeps the code that it
    opened with (`jsonb_listings.event_weapons`). PROD holds one of these codes
    until promote or the event mirror gives it the new one. The caller checks
    both values against its exact-code pattern first."""
    return (
        "SELECT coalesce(jsonb_agg(x.old ORDER BY x.id DESC), '[]'::jsonb) AS j FROM ("
        "SELECT r.id_ingest_run AS id, r.jsonb_listings->'event_weapons'->>'old_code' AS old "
        "FROM tbl_ingest_run r "
        f"WHERE r.txt_event_code = '{event_code}' AND r.txt_environment = '{environment}' "
        "AND r.jsonb_listings ? 'event_weapons') x WHERE x.old IS NOT NULL"
    )


def input_event_code(run: Mapping[str, Any]) -> str | None:
    """The code that the input parts of a run hashed (I129, plan
    renamed-event-gate-mirror-dry-run-and-report rev 3, Q1 A). The run keeps
    it in `txt_input_event_code` at the open; `txt_event_code` follows a later
    rename. A run recorded before that column hashed the code that it opened
    with: the old code of its own rename (`jsonb_listings.event_weapons`),
    else its event code. None for no run."""
    if run.get("txt_input_event_code"):
        return str(run["txt_input_event_code"])
    change = (run.get("jsonb_listings") or {}).get("event_weapons") or {}
    code = change.get("old_code") or run.get("txt_event_code")
    return str(code) if code else None


def listing_sha256(name: str, uuid: str, has_de: bool, results: Sequence[ParsedResult]) -> str:
    """One source listing as parsed: its ID, its canonical name, whether it has
    a direct-elimination tableau (the keep-rule reads it), and every parsed row.

    The form is equal for each reader of one source (plan
    ftl-results-api-reader-2026-11-27 rev 8, 03.6; issues I62, I88): the rows
    are in the sequence of place, then name, and a row has no row ID. A place,
    a letter of a name, a country, the excluded flag, the age mark, a birth
    year, a new row and a removed row each change it."""
    rows = sorted(
        (_hashed_row(r) for r in results),
        key=lambda row: (
            row["place"],
            row["fencer_name"],
            json.dumps(row, sort_keys=True, default=str),
        ),
    )
    return _sha256({"name": canonical_name(name), "uuid": uuid, "has_de": has_de, "results": rows})


def start_list_sha256(starters: Iterable[Any]) -> str:
    """A PZSz start list in its stored form: each starter's printed name and
    birth year, in page order (ADR-111 §6, ADR-112 §1). It identifies the
    stored version the CERT run used, which promote reads back and checks."""
    return _sha256([[s.name, s.birth_year] for s in starters])


def _hashed_entries(entries: Iterable[Mapping], *, state: bool) -> list[dict]:
    from python.pipeline.promotion.lifecycle import is_not_final

    rows = []
    for e in entries:
        row = {"uuid": e.get("uuid"), "name": canonical_name(e.get("name"))}
        if state:
            row["not_final"] = is_not_final(e.get("reason"))
        rows.append(row)
    return sorted(rows, key=lambda row: (str(row["uuid"]), row["name"]))


def schedule_sha256(kept: Iterable[Mapping], skipped: Iterable[Mapping]) -> str:
    """The Tournament Events List as parsed: the ID and the canonical name of
    each entry kept and of each entry skipped.

    The form is equal for each reader of one source (plan
    ftl-results-api-reader-2026-11-27 rev 8, 03.6; issues I62, I70): each group
    is in the sequence of the ID, and the words of a skip reason are not in it.
    One state of a skipped entry is: it waits for a final listing, which holds
    its event open (ADR-119 G44 A). Thus an entry added, removed, renamed or
    finished changes the hash."""
    return _sha256(
        {
            "kept": _hashed_entries(kept, state=False),
            "skipped": _hashed_entries(skipped, state=True),
        }
    )


def git_commit(env: Mapping[str, str] = os.environ) -> str:
    """The commit that runs: GitHub's for a workflow run, else the checkout's HEAD."""
    sha = env.get("GITHUB_SHA")
    if sha:
        return sha
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def run_url(env: Mapping[str, str] = os.environ) -> str | None:
    """The GitHub Actions run, or None outside one."""
    parts = [env.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    if not all(parts):
        return None
    server, repo, run_id = parts
    return f"{server}/{repo}/actions/runs/{run_id}"


def override_sha256(event_code: str, overrides_dir: Path | None = None) -> str | None:
    """The event's override file (doc/overrides/<event>.yaml), or None when it has none."""
    path = (overrides_dir or ROOT / "doc" / "overrides") / f"{event_code}.yaml"
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _identity(ctx: Any) -> dict:
    """What the identity step reported for the listing (its IDENTITY fragment):
    fencers created with their nearest existing name, birth years reconciled,
    conflicts, and the rows left PENDING. The gate reads it (ADR-108 §5)."""
    payload: dict = {}
    for fragment in getattr(ctx, "report", None) or []:
        if getattr(fragment, "section", None) == "IDENTITY":
            payload = dict(fragment.payload or {})
    clean = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    return {
        "created": clean.get("created") or [],
        "reconciled": clean.get("reconciled") or [],
        "conflicts": clean.get("conflicts") or [],
        "pending": [
            {
                "scraped_name": m.get("scraped_name"),
                "place": m.get("place"),
                "notes": m.get("notes"),
                "entered_for": m.get("entered_for"),
            }
            for m in clean.get("matches") or []
            if m.get("method") == "PENDING"
        ],
        # ADR-129 §1 step 4: the printed names a fuzzy link wrote as aliases.
        "aliases": [
            {"scraped": a.get("scraped"), "id_fencer": a.get("id_fencer")}
            for a in clean.get("alias_writebacks") or []
        ],
    }


def _outcome(ctx: Any) -> dict:
    """What the listing's commit did: categories and N, or skipped, and its faults.
    Tournament ids differ between environments, so they are not recorded."""
    committed = ctx.get("committed") or {}
    return {
        "skipped": bool(committed.get("skipped")),
        "tournaments": [
            {"category": t.get("vcat"), "n": t.get("n")} for t in committed.get("tournaments") or []
        ],
        "faults": [{"kind": f.kind.value, "detail": f.detail} for f in ctx.faults],
    }


class ListingLog:
    """The schedule and every listing a run read, with their hashes. The
    ingestion adds them as it reads them. Plan mode keeps one without a
    database (ADR-108 §6); RunRecord stores it on the run row."""

    def __init__(self) -> None:
        self.schedule: dict | None = None
        self.rounds: list[dict] = []
        self.current: str | None = None
        self.refusal: dict | None = None
        self.pzsz_event: int | None = None
        self.sources: list[dict] | None = None
        # S2 A: why an event of an ended season would have stayed open; it is
        # COMPLETED. Not hashed, and compared by nothing.
        self.lifecycle_warnings: list[str] = []
        # Q22 A (plan ftl-results-api-reader rev 11, 03.13): the change of the
        # event header that the run made (old code, new code, weapons, added).
        # The run then holds the new code; promote finds the PROD event by the
        # old code until PROD has the new one. Not hashed, and compared by nothing.
        self.event_weapons: dict | None = None
        # ADR-130 §8: the report of the content validation: each entry, its
        # facts, its kind, each finding and each warning. Not hashed, and
        # compared by nothing; the gate reads its findings.
        self.content_validation: dict | None = None
        # FR-196: the counts of the participation list of each weapon, or the
        # line that the registration is off on PROD. No name. Not hashed, and
        # compared by nothing.
        self.participation: dict | None = None
        # Each listing's entry, by the record it was read from, so the commit
        # adds its outcome to the entry the read made (ADR-119 §3, B9).
        self._entries: dict[int, dict] = {}

    def add_read(self, read: Any) -> None:
        """Everything a route's reader read (ingest_cli.EventRead), before the
        commit starts: a run that fails part-way still lists every listing."""
        if read.pzsz_event is not None:
            self.add_pzsz_event(int(read.pzsz_event))
        if read.sources is not None:
            self.add_sources(read.sources)
        if getattr(read, "validation", None) is not None:
            self.content_validation = read.validation.to_record()
        self.add_schedule(read.kept, read.skipped)
        for u in read.unparseable:
            self.add_unparseable(u["name"], u["uuid"])
        for rec, decision in zip(read.listings, read.decisions, strict=True):
            self.add_round(rec, decision)

    def add_outcome(self, rec: Mapping, decision: Mapping, ctx: Any) -> None:
        """What the commit of a listing already read did, and the keep-rule's
        final verdict on it (an international bracket with no fencer of ours
        is dropped after its commit)."""
        entry = self._entries.get(id(rec))
        if entry is None:
            self.add_round(rec, decision, ctx)
            return
        entry.update(
            status=decision["status"],
            reason=decision.get("reason", ""),
            committed_categories=list(decision.get("commit_cats") or []),
            outcome=_outcome(ctx),
            identity=_identity(ctx),
        )
        self.current = None

    def add_pzsz_event(self, id_pzsz_event: int) -> None:
        """The PZSz event whose start lists a PZSz run read (ADR-111 §6).
        Promote reads the same ones, whether or not PROD's row names it."""
        self.pzsz_event = id_pzsz_event

    def add_sources(self, sources: Sequence[Mapping]) -> None:
        """The result slots and URLs an international run read (ADR-113).
        Promote's plan reads exactly these on PROD and fills a blank slot."""
        self.sources = [{"slot": s["slot"], "url": s["url"]} for s in sources]

    def add_schedule(self, kept: Sequence[Mapping], skipped: Sequence[Mapping]) -> None:
        from python.pipeline.promotion.lifecycle import is_not_final, last_day

        self.schedule = {
            "sha256": schedule_sha256(kept, skipped),
            "kept": len(kept),
            "skipped": [{"name": s.get("name"), "reason": s.get("reason")} for s in skipped],
            # ADR-108 §7: the latest day an individual listing is scheduled on.
            "last_day": last_day([*kept, *(s for s in skipped if is_not_final(s.get("reason")))]),
        }

    def add_unparseable(self, name: str, uuid: str) -> None:
        self.rounds.append({"name": name, "uuid": uuid, "status": "unparseable"})

    def begin(self, rec: Mapping) -> None:
        """The listing about to be committed, so a refusal can name it."""
        self.current = rec["name"]

    def add_round(self, rec: Mapping, decision: Mapping, ctx: Any = None) -> None:
        """One listing the run read: its hash and its rows as parsed, the
        keep-rule's verdict, and, when it was committed, what the commit did and
        what the identity step reported."""
        entry = {
            "name": rec["name"],
            "uuid": rec["uuid"],
            "url": rec["url"],
            "sha256": listing_sha256(rec["name"], rec["uuid"], rec["has_de"], rec["_base"].results),
            "count": rec["count"],
            "has_de": rec["has_de"],
            "weapon": rec["weapon"],
            "gender": rec["gender"],
            "categories": list(rec["cats"]),
            "status": decision["status"],
            "reason": decision.get("reason", ""),
            "committed_categories": list(decision.get("commit_cats") or []),
            "rows": [[r.place, r.fencer_name] for r in rec["_base"].results],
        }
        if rec.get("start_list_sha256"):
            entry["start_list_sha256"] = rec["start_list_sha256"]
        if rec.get("source"):
            # A listing from a local file (local_listings): its source and file name.
            entry["source"] = rec["source"]
            entry["file"] = rec.get("file")
        if weapon_note := getattr(rec["_base"], "weapon_note", None):
            entry["weapon_note"] = weapon_note  # WPN.TITLE: the title's weapon won
        if exceptions := getattr(rec["_base"], "source_exceptions", None):
            entry["source_exceptions"] = list(exceptions)  # NAME.CELLS (G41 A)
        from python.pipeline import source_consistency

        if disagreements := source_consistency.recorded(rec["_base"]):
            entry["source_disagreements"] = disagreements  # SRC.CONS (G42 A); not hashed
        if ctx is not None:
            entry["outcome"] = _outcome(ctx)
            entry["identity"] = _identity(ctx)
        self.rounds.append(entry)
        self._entries[id(rec)] = entry
        self.current = None

    def listings(self) -> dict:
        out: dict = {"schedule": self.schedule, "rounds": self.rounds}
        if self.pzsz_event is not None:
            out["pzsz_event"] = self.pzsz_event
        if self.sources is not None:
            out["sources"] = self.sources
        if self.refusal:
            out["refusal"] = self.refusal
        if self.lifecycle_warnings:
            out["lifecycle_warnings"] = list(self.lifecycle_warnings)
        if self.event_weapons:
            out["event_weapons"] = dict(self.event_weapons)
        if self.content_validation is not None:
            out["content_validation"] = self.content_validation
        if self.participation is not None:
            out["participation"] = self.participation
        return out


class RunRecord(ListingLog):
    """One open run. `finish` or `fail` closes the row with its listings."""

    def __init__(self, db: Any, run_id: int):
        super().__init__()
        self.db = db
        self.run_id = run_id

    @classmethod
    def open(
        cls,
        db: Any,
        *,
        event_code: str,
        environment: str,
        season_end_year: int,
        url_event: str,
        prior_fingerprint: str | None = None,
    ) -> RunRecord:
        """Open the row. `prior_fingerprint` is what the event held when the
        run began (ADR-119 G17), None when it held no results."""
        if environment not in ENVIRONMENTS:
            raise ValueError(
                f"A run is recorded on {' or '.join(ENVIRONMENTS)}, not {environment!r} (ADR-108 §4)."
            )
        commit = git_commit()
        run_id = db.open_ingest_run(
            {
                "p_event_code": event_code,
                "p_environment": environment,
                "p_git_commit": commit,
                "p_season_end_year": season_end_year,
                "p_url_event": url_event,
                "p_run_url": run_url(),
                "p_override_sha256": override_sha256(event_code),
                "p_prior_fingerprint": prior_fingerprint,
            }
        )
        print(f"run record {run_id} opened on {environment} (commit {commit[:12]})")
        return cls(db, run_id)

    def set_linked(self, linked: int) -> None:
        """FR-198 (D1 A): the count of entries that the apply linked to their
        fencer, on the RUNNING run. A connector with no such write is left alone."""
        if hasattr(self.db, "set_ingest_run_linked"):
            self.db.set_ingest_run_linked(self.run_id, linked)

    def finish(self) -> dict:
        changes = self.db.finish_ingest_run(self.run_id, self.listings()) or {}
        counts = ", ".join(f"{k} {len(v)}" for k, v in changes.items() if isinstance(v, list))
        print(f"run record {self.run_id} finished: {len(self.rounds)} listing(s); {counts}")
        return changes

    def fail(
        self,
        error: str,
        *,
        kind: str | None = None,
        message: str | None = None,
        public: str | None = None,
    ) -> None:
        """Close the row FAILED. A refused listing (ListingRefused) is named with
        its kind, for the gate, and its nameless summary, `public`, for the
        sync's pause reason (G60 A). Never masks the ingestion's own error."""
        if kind:
            self.refusal = {"listing": self.current, "kind": kind, "message": message or error}
            if public:
                self.refusal["public"] = public
        try:
            self.db.fail_ingest_run(self.run_id, error, self.listings())
            # The row holds the whole error; the log its kind, listing and
            # summary, since a refusal's message names fencers (D12, G60 A).
            where = f" [{kind}]" + (f" {self.current}" if self.current else "") if kind else ""
            said = f": {public}" if kind and public else ""
            print(f"run record {self.run_id} failed: {error.split(':', 1)[0]}{where}{said}")
        except Exception as e:
            print(f"  (run record {self.run_id} could not be closed: {e})")
