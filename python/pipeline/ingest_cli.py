"""
CLI entry point for the ingestion pipeline.

Two ingest modes:

1. **Unified XML ingest (Phase 6, post-ADR-050)** — `ingest_xml_unified()`.
   Routes local XMLs through the same S1-S7 pipeline + DraftStore the URL
   path uses, so url_results lands on every draft row and the joint-pool
   detector inside fn_commit_event_draft fires on commit (ADR-049).

2. **Legacy direct write** — `run_ingest()` → `orchestrator.process_xml_file`.
   Bypasses drafts and joint-pool detection; kept only for backward
   compatibility with `--from-storage` until the storage harness migrates.
   Emits a DeprecationWarning on every call.

Usage:
    # Unified (post-fix) — for a known event_code with url_event populated:
    python -m pipeline.ingest_cli --event-code PPW4-SPWS-2025-2026 \\
        path/to/file1.xml path/to/file2.xml --season-end-year 2026
    # Then commit the draft batch:
    python -m pipeline.ingest_cli --commit-draft <run_id>

    # Legacy direct write (deprecated):
    python -m pipeline.ingest_cli path/to/file.xml --season-end-year 2026
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from python.pipeline.db_connector import create_db_connector
from python.pipeline.draft_diff import format_diff
from python.pipeline.draft_store import DraftStore

# The reason has one definition; the staging report reads the same one.
from python.pipeline.international_report import NO_FENCER_OF_OURS
from python.pipeline.notifications import TelegramNotifier
from python.pipeline.orchestrator import IngestResult, process_xml_file
from python.pipeline.storage_handler import unzip_in_memory


def run_ingest(
    path: str,
    season_end_year: int,
    dry_run: bool = False,
    tournament_type: str = "PPW",
    db=None,
    notifier=None,
) -> IngestResult:
    """Process a local XML file or .zip archive.

    Args:
        path: Path to .xml or .zip file.
        season_end_year: End year of the active season.
        dry_run: If True, skip DB writes.
        tournament_type: Default tournament type for routing.
        db: Optional DbConnector (created from env if None).
        notifier: Optional TelegramNotifier (created from env if None).

    Returns:
        Combined IngestResult.
    """
    if db is None:
        db = create_db_connector()
    if notifier is None:
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )

    filepath = Path(path)

    if filepath.suffix.lower() == ".zip":
        zip_bytes = filepath.read_bytes()
        xml_files = unzip_in_memory(zip_bytes)
        combined = IngestResult()
        for fname, xml_bytes in xml_files.items():
            r = process_xml_file(
                file_bytes=xml_bytes,
                filename=fname,
                db=db,
                notifier=notifier,
                season_end_year=season_end_year,
                tournament_type=tournament_type,
                dry_run=dry_run,
            )
            combined.tournament_ids.extend(r.tournament_ids)
            combined.matched += r.matched
            combined.pending += r.pending
            combined.auto_created += r.auto_created
            combined.skipped += r.skipped
            combined.errors.extend(r.errors)
            combined.skipped_files.extend(r.skipped_files)
        notifier.summary(combined)
        return combined
    else:
        xml_bytes = filepath.read_bytes()
        r = process_xml_file(
            file_bytes=xml_bytes,
            filename=filepath.name,
            db=db,
            notifier=notifier,
            season_end_year=season_end_year,
            tournament_type=tournament_type,
            dry_run=dry_run,
        )
        notifier.summary(r)
        return r


def _dry_run_writes(ops: list[dict], since: int) -> list[str]:
    """What a live run would have written, from a dry run's recorded operations
    from `since` on. A fencer the dry run itself created is named, since its id
    is only a placeholder (ADR-119 G23)."""
    names = {
        op["id_fencer"]: f"{op['fencer'].get('txt_surname')} {op['fencer'].get('txt_first_name')}"
        for op in ops
        if op["op"] == "insert_fencer"
    }
    lines = []
    for op in ops[since:]:
        if op["op"] == "insert_fencer":
            by = op["fencer"].get("int_birth_year")
            estimated = ", estimated" if op["fencer"].get("bool_birth_year_estimated") else ""
            year = "birth year unknown" if by is None else f"born {by}{estimated}"
            lines.append(f"[dry-run] would create {names[op['id_fencer']]} ({year})")
        elif op["op"] == "update_fencer_birth_year":
            fid = op["id_fencer"]
            who = f"the new fencer {names[fid]}" if fid in names else f"fencer #{fid}"
            estimated = " (estimated)" if op["estimated"] else ""
            lines.append(
                f"[dry-run] would set the birth year of {who} to {op['birth_year']}{estimated}"
            )
        else:
            lines.append(f"[dry-run] would {op['op']}")
    return lines


def ingest_xml_unified(
    path: str | list[str],
    event_code: str,
    season_end_year: int,
    url_event_override: str | None = None,
    db=None,
    notifier=None,
    dry_run: bool = False,
) -> str | None:
    """Unified XML ingest — the post-ADR-050 replacement for `process_xml_file`.

    Looks up the event's `url_event` (from `tbl_event.url_event` unless
    `url_event_override` is given), parses each XML with that URL set as
    `source_url`, runs the S1-S7 pipeline via `run_pipeline`, and
    materializes drafts under a single `run_id` via `DraftStore`.

    The caller commits via `--commit-draft <run_id>`, which routes through
    `fn_commit_event_draft` — the function that sets `bool_joint_pool_split`
    on sibling rows sharing `url_results` and re-sums
    `int_participant_count` to the full pool size (ADR-049). Bypassing this
    path (as `process_xml_file` did) silently leaves V-cat slices like
    35 / 36 fencers instead of the full combined-pool size.

    Args:
        path: One XML path, or a list of XML paths under the same event.
        event_code: Event identifier (e.g. "PPW4-SPWS-2025-2026").
        season_end_year: Active season's end year (e.g. 2026).
        url_event_override: If given, used instead of tbl_event.url_event.
        db: DbConnector (created from env if None).
        notifier: TelegramNotifier (created from env if None).
        dry_run: Parse + pipeline only; nothing is written. Stage 0's fencer
            creations and birth-year moves are recorded and printed instead
            (ADR-119 G23).

    Returns:
        run_id (str) if drafts were materialized; None if dry_run.

    Raises:
        ValueError: event_code not found, or no url_event populated.
    """
    # Defer imports so test patches on these symbols are honoured.
    from python.pipeline.review_cli import ReviewSession
    from python.scrapers import fencingtime_xml as _ft_xml

    if db is None:
        db = create_db_connector()
    if notifier is None:
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )

    event = db.find_event_by_code(event_code)
    if event is None:
        raise ValueError(
            f"Event {event_code!r} not found in tbl_event. Populate it first or check the spelling."
        )

    url_event = url_event_override or event.get("url_event") or event.get("url_results")
    if not url_event:
        raise ValueError(
            f"Event {event_code!r} has no url_event populated. "
            f"Populate it first:\n"
            f"  UPDATE tbl_event SET url_event = '<URL>' "
            f"WHERE txt_code = '{event_code}';"
        )

    paths = [path] if isinstance(path, (str, Path)) else list(path)

    draft_store = DraftStore(db)
    session = ReviewSession(
        event_code=event_code,
        db=db,
        draft_store=draft_store,
        # ReviewSession's prompt/output callables are unused in batch mode —
        # we drive run_iteration directly without going through its
        # interactive loop. Pass safe defaults so nothing blocks on stdin.
        prompt=lambda _msg: "q",
        output=print,
        season_end_year=season_end_year,
        notifier=notifier,
    )
    # Skip URL reachability validation in batch — the operator vouches for
    # the url_event they populated, and the offline batch path may not have
    # network access to FTL's authed endpoint.
    session.skip_url_validation = True

    # Strip any pre-existing #fragment (e.g. FTL's `#today` decoration)
    # so we don't end up with double-hash URLs like `...#today#FILE.xml`.
    # The first `#` is what browsers honour, so a single per-file fragment
    # keeps the URL clickable AND distinct per source file.
    url_event_base = url_event.split("#", 1)[0]

    # A dry run's pipeline writes nothing (ADR-119 G23): the recording connector
    # keeps Stage 0's writes and answers them back to later stages and files, so
    # the dry run decides what a live run would. New fencers get ids below zero.
    recorder = None
    if dry_run:
        from python.pipeline.promotion.plan import RecordingConnector

        recorder = RecordingConnector(db, None, target="the database", reserve=False)

    for p in paths:
        p_str = str(p)
        file_bytes = Path(p_str).read_bytes()
        # Per-file source_url: event URL + filename fragment. Result:
        #   * each XML file gets a distinct url_results (the fragment),
        #     so the joint-pool detector only groups siblings *within*
        #     one XML (legitimate V0+V1 combined bracket) and never
        #     across files (standalone V2/V3/V4 stay independent).
        #   * The URL remains clickable to the event page (browsers
        #     ignore the # fragment when no matching id exists), so the
        #     UI shows a working link instead of a dead `file://`.
        per_file_url = f"{url_event_base}#{Path(p_str).name}"
        parsed = _ft_xml.parse(file_bytes, source_url=per_file_url)

        if recorder is not None:
            # Run S1-S7 against the recorder; no drafts, no master data.
            from python.pipeline.orchestrator import run_pipeline
            from python.pipeline.overrides import load_for_event

            since = len(recorder.ops)
            ctx = run_pipeline(
                parsed=parsed,
                overrides=load_for_event(event_code),
                db=recorder,
                season_end_year=season_end_year,
                event_code=event_code,
            )
            print(
                f"[dry-run] {p_str}: matches={len(ctx.matches)}, "
                f"halted={ctx.halted}, "
                f"halt={(ctx.halt_reason.value if ctx.halt_reason else '-')}"
            )
            for line in _dry_run_writes(recorder.ops, since):
                print(line)
            continue

        # Pre-check for structural pool-only files — skip cleanly with a
        # log line before the session writes anything. The pipeline would
        # halt on these anyway via s1_validate_ir, but pre-checking lets
        # us avoid noisy halt-state output for an expected-skip.
        if getattr(parsed, "is_pool_only_qualifier", False):
            print(f"  {p_str}: SKIPPED (pool-only qualifier — no DE bracket)")
            continue
        if parsed.weapon_note:
            print(f"  {p_str}: weapon {parsed.weapon_note}")

        ctx, _ = session.run_iteration(parsed)
        print(
            f"  {p_str}: matches={len(ctx.matches)}, halted={ctx.halted}, run_id={session.run_id}"
        )

    return session.run_id if not dry_run else None


def ingest_via_flow(
    path: str | list[str],
    event_code: str,
    season_end_year: int,
    url_event_override: str | None = None,
    db=None,
    notifier=None,
) -> list:
    """NEW pipeline ingest (Step B) — route each source through `run_flow`.

    Parses each XML via the `fencingtime_xml` parser (the FENCINGTIME_XML entry
    in the `scrapers.PARSERS` registry), injects the IR into `svc.config["parsed"]`,
    and runs `INGEST_DOMESTIC`. `Commit` writes live atomically per V-cat bracket
    (Step A) — there is NO draft/review gate (ADR-074: faults auto-resolve inline,
    auto-commit). This is the operator entry point the engine previously lacked.

    Per-file `source_url` = `url_event#<filename>` (same convention as the legacy
    unified path) so each file's rows carry distinct provenance. Pool-only
    qualifier files (no DE bracket) are skipped cleanly.

    Returns one `Context` per ingested file (skipped files omitted).

    Raises:
        ValueError: event_code not found in tbl_event.
    """
    # Deferred imports so test patches on these symbols are honoured and the
    # heavy engine modules only load when this path is taken.
    from python.pipeline.overrides import load_for_event
    from python.scrapers import fencingtime_xml as _ft_xml

    if db is None:
        db = create_db_connector()
    if notifier is None:
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )

    event = db.find_event_by_code(event_code)
    if event is None:
        raise ValueError(
            f"Event {event_code!r} not found in tbl_event. Populate it first or check the spelling."
        )

    url_event = url_event_override or event.get("url_event") or event.get("url_results")
    url_event_base = (url_event or "").split("#", 1)[0]
    overrides = load_for_event(event_code)
    paths = [path] if isinstance(path, (str, Path)) else list(path)

    contexts = []
    for p in paths:
        p_str = str(p)
        file_bytes = Path(p_str).read_bytes()
        per_file_url = f"{url_event_base}#{Path(p_str).name}" if url_event_base else None
        parsed = _ft_xml.parse(file_bytes, source_url=per_file_url)

        if getattr(parsed, "is_pool_only_qualifier", False):
            print(f"  {p_str}: SKIPPED (pool-only qualifier — no DE bracket)")
            continue
        if parsed.weapon_note:
            print(f"  {p_str}: weapon {parsed.weapon_note}")

        ctx = _run_parsed_through_flow(
            parsed, event_code, season_end_year, overrides, db, label=p_str
        )
        contexts.append(ctx)
    _fire_staging_report(event, contexts, db, notifier=notifier)  # ADR-075
    _after_event_run(event, db, notifier)
    return contexts


def _after_event_run(event, db, notifier) -> None:
    """ADR-104 §7: once every listing of the event is committed, check how its
    categories were joined against the scoring table's § 2. It stores the
    verdict and reports a change on Telegram; it never fails the run, because
    every listing is already scored as fenced."""
    from python.pipeline.joined_brackets import joining_check

    try:
        joining_check.run_joining_check(db, notifier, event)
    except Exception as e:
        print(f"  (joining check skipped: {e})")


def _run_parsed_through_flow(
    parsed,
    event_code,
    season_end_year,
    overrides,
    db,
    *,
    label="",
    commit_cats=None,
    flow=None,
    start_list=None,
):
    """Route one already-parsed IR bracket through `run_flow` and print a
    one-line commit summary. Shared by the file path (`ingest_via_flow`) and
    the URL path (`ingest_event_from_url`, both its domestic and its PZSz
    branch). `commit_cats` (the keep-rule's owned set, N13.3) restricts which
    categories `Commit` may write — None ⇒ write all; unused by the PZSz flow,
    which never splits by category. `flow` defaults to INGEST_DOMESTIC.
    `start_list` is the PZSz start list the PZSz admission reads (ADR-111).

    The line says what happened, without a name (ADR-119 G62): a plan's
    recording connector writes nothing, so its brackets are "planned"; an
    international bracket with no fencer of ours says so, with its source N."""
    from python.pipeline.core.contract import Services
    from python.pipeline.engine.flows import Flow, FlowParams
    from python.pipeline.international_report import source_n
    from python.pipeline.promotion.plan import RecordingConnector
    from python.pipeline.run import run_flow

    flow = flow or Flow.INGEST_DOMESTIC
    svc = Services(
        db=db,
        config={
            "parsed": parsed,
            "overrides": overrides,
            "season_end_year": season_end_year,
            "event_code": event_code,
            "commit_cats": commit_cats,
            "start_list": start_list,
        },
    )
    ctx = run_flow(FlowParams(flow), svc=svc)
    committed = ctx.get("committed") or {}
    faults = [f.kind.value for f in ctx.faults]
    if flow == Flow.INGEST_INTERNATIONAL and _no_fencer_of_ours(ctx):
        print(f"  {label}: {NO_FENCER_OF_OURS} ({source_n(parsed)} in the source)")
    elif committed.get("skipped"):
        print(f"  {label}: SKIPPED (dropped {committed.get('dropped')}) faults={faults}")
    else:
        verb = "planned" if isinstance(db, RecordingConnector) else "committed"
        tournaments = committed.get("tournaments") or []
        summary = ", ".join(f"{t['vcat']}→t{t['id_tournament']}(n={t['n']})" for t in tournaments)
        print(f"  {label}: {verb} {len(tournaments)} bracket(s): {summary} faults={faults}")
    return ctx


def _send_staging_via_telegram(
    notifier,
    event_code,
    post_ctx,
    *,
    n_tournaments=None,
    reason="cert-reingest",
    hint: str | None = "",
):
    """N15 — send the rendered staging report(s) to Telegram (reuses ADR-059
    send_staging_report / send_document). `post_ctx` is the POST_COMMIT Context the
    StagingFormatter stashed `_rendered_md` / `_rendered_diff` on. Best-effort: a
    Telegram hiccup never fails the (already-committed) ingest. The CERT ingestion
    hints at `promote <exact code>` (ADR-108 §6); promote's own PROD report passes
    its reason and no hint."""
    if notifier is None or post_ctx is None:
        return
    md = post_ctx.get("_rendered_md")
    diff = post_ctx.get("_rendered_diff")
    try:
        if md:
            extras: dict = {"reason": reason}
            if hint is not None:
                extras["promote_hint"] = hint or f"reply `promote {event_code}` to push to PROD"
            if n_tournaments is not None:
                extras["tournament_count"] = n_tournaments
            # I135: the PZSz rows to check, counted by the StagingFormatter.
            if post_ctx.get("_rows_to_check"):
                extras["rows_to_check"] = post_ctx.get("_rows_to_check")
            notifier.send_staging_report(
                event_code=event_code, md_bytes=md.encode("utf-8"), kind="full", extras=extras
            )
        if diff:
            notifier.send_document(
                diff.encode("utf-8"),
                f"{event_code}-diff.md",
                f"🔀 <b>{event_code}</b> · 3-way diff",
            )
    except Exception as e:  # never fail a committed ingest on delivery
        print(f"  (Telegram staging send skipped: {e})")


def _fire_staging_report(
    event,
    contexts,
    db,
    *,
    schedule_skips=None,
    notifier=None,
    source_decisions=None,
    md_target="local",
    linked_entries=None,
    participation=None,
):
    """Event-scoped POST_COMMIT fire (ADR-075) — render the per-event review files.

    The per-bracket runs each accumulated a `report` (the fifth Context channel);
    here we seed ONE event-level Context with all of them (`_bracket_reports`) so
    `StagingFormatter` shapes them into `<EVENT>.<ts>.md` + `.diff.md` exactly once.
    `source_decisions` (N13) is the keep-rule's per-round verdict (committed / dropped
    pools-only / skipped duplicate) for the omitted + duplicate sections.
    `react=False`: this IS a POST_COMMIT, so it must not re-fire itself.
    """
    if not contexts:
        return None
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.engine.flows import Flow, FlowParams
    from python.pipeline.run import run_flow

    ctx = Context()
    ctx.data["_bracket_reports"] = [c.report for c in contexts]
    ctx.data["event"] = event
    # ADR-113: an EVF or FIE event's report shows each bracket's source N,
    # what was stored and its flags, as the Phase 5 summary did.
    from python.pipeline.international_report import section_lines
    from python.pipeline.plugins import bridge

    pairs = []
    for c in contexts:
        pctx = bridge.get_pctx(c)
        if pctx is not None:
            pairs.append((getattr(pctx, "parsed", None), pctx))
    international = section_lines(event.get("txt_code") or "", pairs)
    if international:
        ctx.data["_international_section"] = international
    # WPN.TITLE: every bracket whose title's weapon overrode the declared one.
    weapon_notes = [
        {"name": parsed.tournament_name or parsed.source_url or "?", "note": parsed.weapon_note}
        for parsed, _ in pairs
        if parsed is not None and getattr(parsed, "weapon_note", None)
    ]
    if weapon_notes:
        ctx.data["_weapon_notes"] = weapon_notes
    if exceptions := source_exception_notes([parsed for parsed, _ in pairs]):
        ctx.data["_source_exceptions"] = exceptions
    from python.pipeline import source_consistency

    # SRC.CONS (G42 A): every bracket's disagreements with its own source.
    if disagreements := source_consistency.notes([parsed for parsed, _ in pairs]):
        ctx.data["_source_disagreements"] = disagreements
    if schedule_skips:
        ctx.data["_schedule_skips"] = schedule_skips
    if source_decisions:
        ctx.data["_source_decisions"] = source_decisions
    if linked_entries is not None:  # FR-198 (D1 A): the apply's count
        ctx.data["_linked_entries"] = linked_entries
    if participation is not None:  # FR-196: the counts of the participation list
        ctx.data["_participation"] = participation
    svc = Services(
        db=db,
        config={"event_code": event.get("txt_code"), "md_target": md_target},
        notifier=notifier,
    )
    return run_flow(
        FlowParams(Flow.POST_COMMIT, id_event=event.get("id_event")),
        ctx=ctx,
        svc=svc,
        react=False,
    )


_FTL_SCHEDULE = re.compile(
    r"^https?://(?:www\.)?fencingtimelive\.com/tournaments/eventSchedule/[^/?#]+(?:[/?#].*)?$",
    re.IGNORECASE,
)


def is_ftl_schedule(url: str | None) -> bool:
    """True for a FencingTimeLive event schedule (`/tournaments/eventSchedule/<id>`),
    the only page a domestic or PZSz URL ingestion reads its listings from."""
    return bool(url) and _FTL_SCHEDULE.match(url or "") is not None


def _require_listings(kept: list, skipped: list, url_event: str, *, final_only: bool) -> None:
    """A schedule that lists nothing at all is the wrong page, not an empty
    event: refuse it before anything is wiped or written. A reader whose list
    gives final listings only (`final_only`, the FTL_API reader) gives an empty
    list until a tournament is final, about 13 hours after its final: that is
    "nothing is final yet", and the run goes on (ADR-124, D3 A)."""
    if final_only:
        return
    if not kept and not skipped:
        raise ValueError(
            f"The FTL schedule {url_event!r} lists no events: nothing was read, wiped or written. "
            "Check the event's results link (URL wyników)."
        )


def _wipe_event_live(db, id_event: int) -> tuple[int, int]:
    """Delete an event's committed results + tournaments (for a clean re-ingest).
    Returns (results_deleted, tournaments_deleted). Keeps the event row."""
    sb = db._sb
    tids = [
        t["id_tournament"]
        for t in sb.table("tbl_tournament")
        .select("id_tournament")
        .eq("id_event", id_event)
        .execute()
        .data
        or []
    ]
    rids = (
        [
            r["id_result"]
            for r in (
                sb.table("tbl_result").select("id_result").in_("id_tournament", tids).execute().data
                or []
            )
        ]
        if tids
        else []
    )
    if rids:
        sb.table("tbl_match_candidate").delete().in_("id_result", rids).execute()
        sb.table("tbl_result").delete().in_("id_tournament", tids).execute()
    for tid in tids:
        sb.table("tbl_tournament").delete().eq("id_tournament", tid).execute()
    return len(rids), len(tids)


# FTL endpoints (reused by the URL ingest path).
_FTL_DATA = "https://www.fencingtimelive.com/events/results/data/"
_FTL_RESULTS = "https://www.fencingtimelive.com/events/results/"


def _ftl_has_direct_elimination(client, uuid: str) -> bool:
    """True iff the FTL results page for this round lists a direct-elimination
    round (N13.1; closing plan rev 5, G65 R2).

    A round with pools but no tableau is a **pools-only qualifier** (ADR-067) and must
    never be scored — this is the from-URL analog of the XML `<Poule>`-no-`<Tableau>`
    check. The page's round links decide (`ftl.has_direct_elimination`), the same
    rule the international route applies; the listing's name plays no part."""
    from python.scrapers.ftl import has_direct_elimination

    resp = client.get(f"{_FTL_RESULTS}{uuid}")
    resp.raise_for_status()
    return has_direct_elimination(resp.text)


def _content_report(reader, final, skipped, event, event_code=None, route_organizer=None):
    """The content validation of a domestic or a roster event (ADR-130 §1):
    (the report, the final listings without each one that waits, the skips of
    those that wait). A listing with the places of a pool round and no direct
    elimination in the source yet waits while the event holds open, as a
    listing that is not final."""
    from python.pipeline import content_validation, international_sources

    # The organizer of the event gives the rule of the validation (ADR-130 §3).
    # A caller with no code in its event row gives the code of the run.
    event = {**(event or {}), "txt_code": (event or {}).get("txt_code") or event_code}
    report = international_sources._validated(
        reader,
        final,
        international_sources.hinted_by_name(skipped),
        event,
        international=False,
        route_organizer=route_organizer,
    )
    waiting = {
        v.entry.uuid: v.reason for v in report.verdicts if v.state == content_validation.WAITS
    }
    kept = [b for b in final if b["uuid"] not in waiting]
    waits = [{**b, "reason": waiting[b["uuid"]]} for b in final if b["uuid"] in waiting]
    return report, kept, waits


def _has_results(report, uuid: str) -> tuple[bool, str | None]:
    """(the listing holds results, the reason when it does not). The verdict
    of the content validation replaces the field of the source (ADR-130 §1).
    A link that the administrator skipped stays for the keep rule, which says so."""
    from python.pipeline import content_validation as cv

    v = report.verdict(uuid)
    if v.state in (cv.KEPT, cv.ADMIN_SKIP):
        return True, None
    return False, v.reason


def _resolve_sources(rounds, overrides=None):
    """Apply the keep-rule to the discovered FTL rounds (N13.3, ADR domain logic).

    `rounds`: list of dicts `{name, uuid, url, weapon, gender, cats:list[str],
    count:int, has_de:bool}`. `overrides`: `{"skip":[url…], "process":[url…]}` (admin
    choices from the event accordion; `process` forces a round to win, `skip` drops it).

    Returns one enriched record per round: `status` (committed|dropped|skipped),
    `commit_cats` (the categories it owns / will write), `reason`, and `duplicate_of`
    (for a set-aside round, the categories it lost and to which kept round).

    Rules: (1) no DE → dropped (pools-only). (2) per `(weapon,gender,category)` keep
    exactly one source — a dedicated single (one category) beats a BRACKET; else the
    smaller-count source; an admin `process` url forces; an admin `skip` url drops.
    """
    from collections import defaultdict

    overrides = overrides or {}
    skip_urls = set(overrides.get("skip") or [])
    process_urls = set(overrides.get("process") or [])

    rec = {
        r["uuid"]: {
            **r,
            "single": len(r["cats"]) == 1,
            "status": None,
            "commit_cats": [],
            "reason": "",
            "duplicate_of": [],
        }
        for r in rounds
    }

    alive = []
    for r in rounds:
        d = rec[r["uuid"]]
        if not r["has_de"]:
            d["status"], d["reason"] = "dropped", r.get("no_de_reason") or "pools-only (no DE)"
        elif r["url"] in skip_urls:
            d["status"], d["reason"] = "skipped", "admin: skipped"
        else:
            alive.append(r)

    candidates = defaultdict(list)
    for r in alive:
        for v in r["cats"]:
            candidates[(r["weapon"], r["gender"], v)].append(r)

    owner = {}
    for cat, cs in candidates.items():
        forced = [r for r in cs if r["url"] in process_urls]
        singles = [r for r in cs if len(r["cats"]) == 1]
        if len(forced) == 1:
            owner[cat] = forced[0]
        elif len(singles) == 1:
            owner[cat] = singles[0]
        elif len(singles) > 1:
            owner[cat] = None  # anomaly: two dedicated singles
        else:
            owner[cat] = min(cs, key=lambda r: r["count"])  # smaller BRACKET wins

    for r in alive:
        d = rec[r["uuid"]]
        owned = [v for v in r["cats"] if owner.get((r["weapon"], r["gender"], v)) is r]
        d["commit_cats"] = owned
        if owned:
            d["status"] = "committed"
        else:
            d["status"] = "skipped"
            d["reason"] = "duplicate — categories owned by a kept source"
            d["duplicate_of"] = [
                {"category": v, "kept": k["name"]}
                for v in r["cats"]
                if (k := owner.get((r["weapon"], r["gender"], v))) is not None and k is not r
            ]
    return list(rec.values())


def ingest_event_from_url(
    event_code: str,
    season_end_year: int,
    db=None,
    notifier=None,
    replace: bool = False,
    url_event_override: str | None = None,
    send_telegram: bool = False,
    md_target: str = "local",
    record_run: str | None = None,
    listing_log=None,
) -> list:
    """NEW pipeline ingest of a whole SPWS FTL event from its `url_event`
    (eventSchedule) — the URL entry the engine previously lacked (§3.2 gap).

    REUSES the existing scrapers end-to-end: the reader of the run
    (`python.scrapers.ftl_source`: the FTL_API reader, or the old reader for
    one run on LOCAL), the skip rules of the Tournament Events List
    (bracket discovery + MIKST/DE/guest skip filters),
    `parse_tournament_name` (name → weapon/gender/V-cat, combined → split-by-BY),
    `ftl.parse_json` (FTL data → IR). Each discovered bracket is routed through
    `run_flow(INGEST_DOMESTIC)` (Step B), so `Commit` writes live per V-cat bracket.

    `replace=True` wipes the event's existing results+tournaments first (a clean
    re-ingest). No notifier is built unless one is passed (avoids Telegram).

    `record_run` ('local' or 'cert') records the run in tbl_ingest_run for
    promote (ADR-108 §4) and makes it plan + apply (ADR-119 §3,
    python/pipeline/promotion/cert_apply.py): every listing read first, the
    ingestion planned against the database and written by one
    fn_promote_event_apply call, which replaces the event, so `replace` is
    refused with it. A recorded run returns the plan's per-listing contexts.

    `listing_log` is a ListingLog of the caller, for a run that is not
    recorded: the run fills it with the sources and the listings that it read
    (`plan_check live` saves them for the plan half, PLANCHK.01).
    """
    # ADR-119 §2: an event the route does not carry is refused by name, before
    # anything is read or recorded.
    from python.pipeline.organizers import require_route

    require_route(event_code)
    if record_run:
        from python.pipeline.promotion.run_record import ENVIRONMENTS

        if record_run not in ENVIRONMENTS:
            raise ValueError(
                f"A run is recorded on {' or '.join(ENVIRONMENTS)}, not {record_run!r} (ADR-108 §4)."
            )
        if replace:
            raise ValueError(
                "--replace is refused with --record-run: a recorded run replaces the event "
                "through its one apply (ADR-119 §3). Nothing was read or written."
            )
    if db is None:
        db = create_db_connector()

    event = db.find_event_by_code(event_code)
    if event is None:
        raise ValueError(f"Event {event_code!r} not found in tbl_event.")
    # ADR-113: an EVF or FIE event takes its own driver below (every result URL,
    # or EVF's results when it has none), so it needs no url_event.
    from python.pipeline.stages import _is_international_intake

    url_event = url_event_override or event.get("url_event") or event.get("url_results")
    if not url_event and not _is_international_intake(event):
        raise ValueError(f"Event {event_code!r} has no url_event populated.")

    if record_run:
        from python.pipeline.promotion import cert_apply

        return cert_apply.ingest_recorded(
            event,
            event_code,
            season_end_year,
            url_event,
            url_event_override,
            db=db,
            environment=record_run,
            notifier=notifier,
            send_telegram=send_telegram,
            md_target=md_target,
        ).contexts

    from python.pipeline.promotion import lifecycle
    from python.pipeline.promotion.run_record import ListingLog

    # ADR-108 §7: every run keeps the listings it read, so the lifecycle rule
    # can set the event's status at the end.
    log = listing_log if listing_log is not None else ListingLog()
    contexts = _ingest_event_rounds(
        event,
        event_code,
        season_end_year,
        url_event,
        url_event_override,
        db=db,
        notifier=notifier,
        replace=replace,
        send_telegram=send_telegram,
        md_target=md_target,
        run=log,
    )
    if hasattr(db, "set_event_status"):
        current = db.find_event_by_code(event_code)
        if current is not None:
            lifecycle.apply(db, current, log.listings(), lifecycle.warsaw_today())
    return contexts


@dataclass
class EventRead:
    """Everything a route's reader read before anything is written (ADR-119 §3,
    B9): the schedule's kept and skipped listings, the listings whose names were
    not understood, every listing read with its parsed rows and the keep-rule's
    verdict (`decisions`, one per listing, in listing order), and the route's
    own inputs (the international result slots, the PZSz event and its start
    lists). The committer writes from it alone; a recorded run logs it before
    the commit starts, so a run that fails part-way still lists every listing."""

    route: str
    kept: list
    skipped: list
    unparseable: list
    listings: list
    decisions: list
    overrides: Any
    sources: list | None = None
    pzsz_event: int | None = None
    start_lists: dict | None = None
    # ADR-130: the report of the content validation (content_validation.Report),
    # or None for a route that reads no FencingTimeLive link.
    validation: Any = None


def read_event(
    event,
    event_code,
    season_end_year,
    url_event,
    url_event_override=None,
    *,
    db,
    pzsz_start_lists=None,
    sources=None,
    finality=None,
) -> EventRead:
    """Read an event's final listings without writing a result (ADR-119 §3).
    The organizer registry's route class picks the reader (ADR-119 §2):
    domestic (SPWS), roster (PZSz: plan mode passes the CERT run's stored
    start lists, ADR-112 §4), or international (EVF, FIE and any federation
    registered as such: plan mode passes the result slots and URLs the CERT
    run read, `sources`, and what it took from engines without a finished
    signal, `finality`; ADR-113, ADR-119 §1). A reader stores only its own
    inputs: the sightings of a bracket without a finished signal, and a PZSz
    start list it captured (ADR-112 §3)."""
    from python.pipeline import organizers

    route = organizers.require_route(event_code)
    if route == organizers.INTERNATIONAL:
        return _read_international(
            event,
            event_code,
            season_end_year,
            url_event_override,
            db=db,
            sources=sources,
            finality=finality,
        )
    # The 25 Oct 2026 results-link RCA (issue #3): a calendar page in the
    # results link finished a run green with nothing read. Refused here,
    # before the link is saved or anything is written.
    if not is_ftl_schedule(url_event):
        raise ValueError(
            f"Event {event_code!r}: {url_event!r} is not an FTL event schedule "
            "(https://www.fencingtimelive.com/tournaments/eventSchedule/<id>); "
            "nothing was read, saved or written."
        )
    if route == organizers.ROSTER:
        return _read_pzsz(
            event,
            event_code,
            season_end_year,
            url_event,
            db=db,
            pzsz_start_lists=pzsz_start_lists,
        )
    return _read_domestic(event, event_code, season_end_year, url_event)


def _read_domestic(event, event_code, season_end_year, url_event) -> EventRead:
    """An SPWS event: every final listing of its FTL schedule, the keep-rule's
    one source per category (N13.3), each listing to commit only the
    categories it owns.

    The route reads through the reader of the run (python/scrapers/ftl_source.py;
    plan ftl-results-api-reader-2026-11-27 rev 8, step 6): the Tournament Events
    List, whether a listing has a direct elimination, and its results. The rules
    of the route do not depend on the reader (DOM.API.*)."""
    from datetime import date as _date

    from python.pipeline import organizers, source_consistency
    from python.pipeline.ir import ParsedTournament, SourceKind
    from python.pipeline.overrides import load_for_event
    from python.pipeline.promotion.lifecycle import split_final
    from python.scrapers import ftl_source
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    overrides = load_for_event(event_code)  # identity/alias overrides
    src_overrides = event.get(
        "json_source_overrides"
    )  # admin skip/process (N13.4 col; None until set)
    dt = str(event.get("dt_start") or "")[:10]
    parsed_date = _date.fromisoformat(dt) if dt else None
    unparseable = []
    round_recs = []

    with ftl_source.open_reader() as reader:
        kept, skipped = reader.tournament_events_list(url_event)
        _require_listings(
            kept, skipped, url_event, final_only=bool(getattr(reader, "final_only", False))
        )
        # ADR-108 §7: a listing whose schedule row does not say Finished is
        # skipped and listed; it keeps the event IN_PROGRESS.
        kept, not_final = split_final(kept)
        skipped = [*skipped, *not_final]
        # ADR-130: the content of each final listing decides what it is.
        report, kept, waits = _content_report(reader, kept, skipped, event, event_code, "SPWS")
        skipped = [*skipped, *waits]
        print(f"discovered {len(kept)} round(s), {len(skipped)} schedule-skipped")
        for s in skipped:
            print(f"  schedule-skip {s['name']!r}: {s['reason']}")

        # 1) classify each kept round: DE present? which categories? how many fencers?
        for b in kept:
            pn = parse_tournament_name(b["name"])
            if pn is None:
                print(f"  SKIP {b['name']!r}: unparseable name")
                unparseable.append({"name": b["name"], "uuid": b["uuid"]})
                continue
            combined = isinstance(pn, list)
            weapon, gender = (pn[0][0], pn[0][1]) if combined else (pn[0], pn[1])
            cats = [t[2] for t in pn] if combined else [pn[2]]
            url = f"{_FTL_RESULTS}{b['uuid']}"
            has_de, no_de_reason = _has_results(report, b["uuid"])  # Rule 1, by the content
            # SRC.CONS (G42 A): the bracket is whole, so its places are checked;
            # SPWS admits every participant, so its countries are not.
            base = source_consistency.checked(reader.results(b["uuid"]), international=False)
            for line in source_consistency.lines(b["name"], base):
                print(line)
            round_recs.append(
                dict(
                    name=b["name"],
                    uuid=b["uuid"],
                    url=url,
                    weapon=weapon,
                    gender=gender,
                    cats=cats,
                    count=len(base.results),
                    has_de=has_de,
                    no_de_reason=no_de_reason,
                    _base=base,
                )
            )

    # 2) keep-rule: one source per category (Rule 2), honouring admin overrides.
    # The verdicts come back one per listing, in listing order.
    decisions = _resolve_sources(round_recs, overrides=src_overrides)

    # 3) a committed listing writes only the categories it OWNS (commit_cats)
    for r, d in zip(round_recs, decisions, strict=True):
        combined = len(r["cats"]) != 1
        r["_commit"] = {
            "parsed": ParsedTournament(
                source_kind=SourceKind.FTL,
                results=r["_base"].results,
                raw_pool_size=len(r["_base"].results),
                weapon=r["weapon"],
                gender=r["gender"],
                category_hint=None if combined else r["cats"][0],
                parsed_date=parsed_date,
                season_end_year=season_end_year,
                source_url=r["url"],
                organizer_hint="SPWS",
                tournament_name=r["name"],
                source_disagreements=r["_base"].source_disagreements,  # SRC.CONS
            ),
            "label": f"{r['name']} [{r['weapon']}/{r['gender']}, owns {d['commit_cats']}]",
            "commit_cats": set(d["commit_cats"]),
            "flow": None,
            "start_list": None,
        }
    return EventRead(
        organizers.DOMESTIC,
        kept,
        skipped,
        unparseable,
        round_recs,
        decisions,
        overrides,
        validation=report,
    )


def _commit_event(read: EventRead, event_code, season_end_year, *, db, run) -> list:
    """Commit every listing the keep-rule kept, from what was read: one flow
    per listing (ADR-119 §3, B9). `run` receives each listing's outcome."""
    from python.pipeline import organizers

    contexts = []
    for r, d in zip(read.listings, read.decisions, strict=True):
        if d["status"] != "committed":
            print(f"  {d['status'].upper()} {r['name']!r}: {d['reason']}")
            continue
        commit = r["_commit"]
        if run is not None:
            run.begin(r)
        ctx = _run_parsed_through_flow(
            commit["parsed"],
            event_code,
            season_end_year,
            read.overrides,
            db,
            label=commit["label"],
            commit_cats=commit["commit_cats"],
            flow=commit["flow"],
            start_list=commit["start_list"],
        )
        contexts.append(ctx)
        if read.route == organizers.INTERNATIONAL and _no_fencer_of_ours(ctx):
            # ADR-105: only our fencers' rows are stored, so a bracket none of
            # them fenced stores nothing. That is not a failed commit (gate).
            d.update(status="dropped", reason=NO_FENCER_OF_OURS, commit_cats=[])
        if run is not None:
            run.add_outcome(r, d, ctx)
    return contexts


def _set_event_weapons(event: dict, read: EventRead, db, run=None) -> str | None:
    """Give the event each weapon that a listing read has and the event does
    not, and the code of ADR-046 for them (plan ftl-results-api-reader rev 9,
    03.11, Q18 B). Returns the new code, or None when nothing changes or the
    connector cannot write it."""
    from python.pipeline.source_identity import header_change

    change = header_change(event, read.listings)
    if change is None or not hasattr(db, "set_event_weapons"):
        return None
    done = db.set_event_weapons(
        event["id_event"], change["old_code"], change["new_code"], change["weapons"]
    )
    code = (done or {}).get("event") or change["new_code"]
    event.update(txt_code=code, arr_weapons=change["weapons"])
    if run is not None and hasattr(run, "event_weapons"):
        run.event_weapons = dict(change)  # Q22 A: the run keeps the old code
    print(
        f"weapons: {change['old_code']} has a listing of {', '.join(change['added'])}, "
        f"a weapon that the event did not have; the event is now {code}, "
        f"weapons {', '.join(change['weapons'])}"
    )
    return code


def _ingest_event_rounds(
    event,
    event_code,
    season_end_year,
    url_event,
    url_event_override,
    *,
    db,
    notifier,
    replace,
    send_telegram,
    md_target,
    run,
    post_run=True,
    pzsz_start_lists=None,
    sources=None,
    finality=None,
    read=None,
) -> list:
    """`ingest_event_from_url` from its read on: read every final listing
    (`read_event`, or the `read` a recorded run made), save a link given with
    the command, commit the listings, then the staging report, Telegram and
    the joining check. `run` is the run record (ADR-108 §4), a ListingLog, or
    None; it receives everything read before the commit starts, then each
    listing's outcome. Plan mode passes `post_run=False`: the staging report,
    the joining check and Telegram run after the apply commits (ADR-108 §6,
    ADR-119 §3)."""
    if read is None:
        read = read_event(
            event,
            event_code,
            season_end_year,
            url_event,
            url_event_override,
            db=db,
            pzsz_start_lists=pzsz_start_lists,
            sources=sources,
            finality=finality,
        )
    if run is not None:
        run.add_read(read)
    # ADR-130 §8: a finding of the content validation stops the run here,
    # before a write. The run record has the report already.
    _stop_at_a_finding(read)

    # N15: an admin-managed write to tbl_event.url_event (operator-entered,
    # never auto-scraped), saved once the listings it names were read.
    if url_event_override:
        if hasattr(db, "set_event_url_event"):
            db.set_event_url_event(event["id_event"], url_event_override)
        event["url_event"] = url_event_override
    if replace:
        nr, nt = _wipe_event_live(db, event["id_event"])
        print(f"replace: deleted {nr} results + {nt} tournaments\n")

    # Q18 B (plan ftl-results-api-reader rev 9, 03.11): a weapon read that the
    # event does not have. The operation comes before the commit, so each
    # tournament gets the new code; the commit runs under it.
    event_code = _set_event_weapons(event, read, db, run) or event_code

    contexts = _commit_event(read, event_code, season_end_year, db=db, run=run)

    # persist the discovered rounds + status for the event accordion (N13.4)
    sources_rec = _ingest_source_records(read.decisions, read.skipped)
    if hasattr(db, "set_event_ingest_sources"):
        try:
            db.set_event_ingest_sources(event["id_event"], sources_rec)
        except Exception as e:  # never fail an ingest on the display-data write
            print(f"  (ingest-sources persist skipped: {e})")

    # FR-196: the participation list of an event with our registration on PROD.
    _write_participants(db, event, read, run)
    # FR-198: the entries of the event get the fencer of their result.
    _link_event_registrations(db, event, event_code)

    if not post_run:
        return contexts
    post = _fire_staging_report(
        event,
        contexts,
        db,
        schedule_skips=read.skipped,
        source_decisions=sources_rec,
        notifier=notifier,
        md_target=md_target,
        participation=getattr(run, "participation", None),
    )  # ADR-075
    if send_telegram:
        _send_staging_via_telegram(notifier, event_code, post, n_tournaments=len(contexts))
    _after_event_run(event, db, notifier)
    return contexts


NO_LIST_LINE = "no list: registration off on PROD"


def _registration_on_prod(db, event: dict) -> bool:
    """FR-196 (D2 A): the registration switch of PROD decides. On CERT the
    refresh keeps it as a fact (the switch of CERT is off by design); with no
    fact (PROD in promote, LOCAL as the mirror of PROD) the event's own switch."""
    fact = None
    if hasattr(db, "fetch_registration_on_prod"):
        fact = db.fetch_registration_on_prod(event["id_event"])
    if fact is not None:
        return bool(fact)
    return bool(event.get("bool_use_spws_registration"))


def _write_participants(db, event: dict, read, run) -> None:
    """FR-196: one operation replace_event_participants with the pairs of the
    run, for an event with our registration on PROD. The run record gets the
    counts of each weapon, or the line that the registration is off on PROD.
    A route that reads no Fencing Time content has no list."""
    report = getattr(read, "validation", None)
    if report is None or not hasattr(db, "replace_event_participants"):
        return
    from python.pipeline import content_validation as cv
    from python.pipeline import participation_list

    if not _registration_on_prod(db, event):
        if run is not None:
            run.participation = {"registration_on_prod": False, "line": NO_LIST_LINE}
        return
    verdicts = [v for v in report.verdicts if v.state != cv.ADMIN_SKIP]
    # I13: the builder takes a category from a bracket before a pool round.
    pools = {v.entry.uuid for v in verdicts if v.kind == cv.POOL_ROUND}
    built = participation_list.build((v.entry for v in verdicts), pools=pools)
    db.replace_event_participants(event["id_event"], participation_list.rows(built.pairs))
    if run is not None:
        run.participation = {"registration_on_prod": True, "weapons": built.counts}


def _link_event_registrations(db, event: dict, event_code: str) -> None:
    """FR-198 (plan participation-list rev 3, release 4): one operation for an
    event with entries, after the results. The database function decides each
    link on its own target. An event with no entry gets no operation, so its
    plan stays as before. After a rename (Q18 B) the recorder reads the entries
    under the code that the target still holds."""
    if not hasattr(db, "link_event_registrations"):
        return
    if not db.fetch_registration_birth_years(event_code):
        return
    db.link_event_registrations(event["id_event"])


def _stop_at_a_finding(read) -> None:
    """Print the report of the content validation, then stop at a finding."""
    from python.pipeline import content_validation

    report = getattr(read, "validation", None)
    if report is None:
        return
    print(report.summary_text())
    for line in report.lines():
        print(line)
    content_validation.require_no_findings(report)


def _no_fencer_of_ours(ctx) -> bool:
    """An international bracket whose commit was skipped because no row
    resolved to one of our fencers: ValidateCounts counted 0 participants. A
    PENDING row still counts, and Commit refuses it (ADR-106 §1)."""
    from python.pipeline.core.contract import FaultKind

    committed = ctx.get("committed") or {}
    return bool(committed.get("skipped")) and any(
        f.kind == FaultKind.BELOW_MIN and str(f.detail).startswith("0<") for f in ctx.faults
    )


def _read_international(
    event,
    event_code,
    season_end_year,
    url_event_override,
    *,
    db,
    sources=None,
    finality=None,
) -> EventRead:
    """An event on the international route (EVF, FIE and any federation
    registered as international; ADR-113, ADR-119 §2): every final bracket of
    every result URL the event holds, or of EVF's results when it holds none
    (`international_sources`), each to go through `Flow.INGEST_INTERNATIONAL`.
    One bracket is one tournament with the source N and each fencer's source
    place (ADR-105), and the rows are decided by identity (ADR-106). Promote's
    plan passes the slots and URLs the CERT run read (`sources`) and what that
    run took from engines without a finished signal (`finality`), so PROD reads
    exactly them; the CERT ingest decides with the sightings it stores."""
    from dataclasses import replace as _replace
    from datetime import date as _date

    from python.pipeline import content_validation, international_sources, organizers
    from python.pipeline.engine.flows import Flow
    from python.pipeline.overrides import load_for_event

    if sources is None:
        sources = international_sources.event_sources(event, url_event_override)
    if finality is None:
        finality = international_sources.sightings_for(db, event)
    # Q14 A: a listing of a weapon that a second event on the same link names,
    # and the event does not have, belongs to that event. Promote's plan asks
    # PROD through its recorder.
    read_as = international_sources.with_others(
        event, international_sources.events_sharing_a_link(db, event)
    )
    reports: list = []
    recs, kept, skipped = international_sources.read_brackets(
        read_as, [s["url"] for s in sources], finality=finality, reports=reports
    )
    # A finished FTL bracket whose name is not understood is recorded as not
    # read, as the domestic driver does, so the event stays IN_PROGRESS.
    unparseable = [
        {"name": s["name"], "uuid": s["uuid"]}
        for s in skipped
        if s.get("reason") == international_sources.UNPARSEABLE
    ]
    skipped = [s for s in skipped if s.get("reason") != international_sources.UNPARSEABLE]
    print(f"discovered {len(recs)} bracket(s), {len(skipped)} skipped")
    for s in [*skipped, *unparseable]:
        print(f"  skip {s['name']!r}: {s.get('reason', international_sources.UNPARSEABLE)}")
    from python.pipeline import source_consistency

    for r in recs:
        # SRC.CONS (G42 A): every disagreement, computed once onto the bracket.
        r["_base"] = source_consistency.checked(r["_base"])
        if note := getattr(r["_base"], "weapon_note", None):
            print(f"  weapon {r['name']!r}: {note}")
        for line in exception_lines(r["name"], r["_base"]):
            print(line)
        for line in source_consistency.lines(r["name"], r["_base"]):  # SRC.CONS (G42 A)
            print(line)

    organizer = organizers.organizer_of(event_code)
    overrides = load_for_event(event_code)
    dt = str(event.get("dt_start") or "")[:10]
    event_date = _date.fromisoformat(dt) if dt else None
    decisions = []
    for r in recs:
        category = r["cats"][0]
        r["_commit"] = {
            "parsed": _replace(
                r["_base"],
                parsed_date=r["_base"].parsed_date or event_date,
                season_end_year=season_end_year,
                organizer_hint=organizer,
            ),
            "label": f"{r['name']} [{r['weapon']}/{r['gender']} {category}, {organizer}]",
            "commit_cats": None,
            "flow": Flow.INGEST_INTERNATIONAL,
            "start_list": None,
        }
        decisions.append(
            {
                "name": r["name"],
                "url": r["url"],
                "uuid": r["uuid"],
                "weapon": r["weapon"],
                "gender": r["gender"],
                "cats": r["cats"],
                "count": r["count"],
                "status": "committed",
                "reason": "",
                "commit_cats": [category],
            }
        )
    return EventRead(
        organizers.INTERNATIONAL,
        kept,
        skipped,
        unparseable,
        recs,
        decisions,
        overrides,
        sources=[{"slot": s["slot"], "url": s["url"]} for s in sources],
        validation=content_validation.join(reports),
    )


def _pzsz_fetch(url: str, params: dict) -> str:
    """One pzszerm.pl page as served. A JavaScript check page comes back as it
    is; the start-list reader refuses it (ADR-111)."""
    from python.scrapers.pzsz_start_list_store import fetch_page

    return fetch_page(url, params)


def _pzsz_start_lists_for_cert(id_pzsz: int, event_code: str, db) -> dict:
    """The CERT ingest's start lists (ADR-112 §3): a capture first, so a list
    pzszerm.pl serves today is stored, then the newest stored version for
    each weapon and gender. A gated day therefore runs from the stored list;
    only when none was ever stored does the run stop, with nothing written."""
    import httpx

    from python.scrapers.pzsz_start_list import PzszPageError
    from python.scrapers.pzsz_start_list_store import capture_event_start_lists, newest_by_series

    try:
        stored = capture_event_start_lists(id_pzsz, _pzsz_fetch, db.store_pzsz_start_list)
        print(
            f"PZSz start lists of event {id_pzsz}: read from pzszerm.pl, {stored} new version(s) stored"
        )
    except (PzszPageError, httpx.HTTPError) as e:
        print(f"PZSz start lists of event {id_pzsz}: not read from pzszerm.pl now ({e})")
    lists = newest_by_series(db.fetch_pzsz_start_lists(id_pzsz))
    if not lists:
        raise PzszPageError(
            f"No PZSz start list is stored for {event_code} (PZSz event {id_pzsz}), and "
            "pzszerm.pl did not serve one now. The daily PZSz capture stores it on the next "
            "day pzszerm.pl serves its pages; pages saved in a browser can be stored with "
            "`python -m python.scrapers.pzsz_start_list_store store`. Nothing was written."
        )
    for (weapon, gender), sl in sorted(lists.items()):
        print(
            f"  {weapon}/{gender}: {len(sl.starters)} starters, stored {sl.captured} "
            f"from {sl.source}"
        )
    return lists


def _pzsz_weapon_gender(name: str) -> tuple[str, str] | None:
    """Weapon and gender from an FTL listing name. A PZSz field is one senior
    competition, so whatever category the name seems to carry ("Seniorzy"
    reads as V0 for SPWS) is dropped (ADR-111)."""
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    parsed = parse_tournament_name(name)
    if parsed is None:
        return None
    weapon, gender, _ = parsed[0] if isinstance(parsed, list) else parsed
    return weapon, gender


def _read_pzsz(
    event,
    event_code,
    season_end_year,
    url_event,
    *,
    db,
    pzsz_start_lists=None,
) -> EventRead:
    """A PZSz event (PPS, MPS), ADR-111: the places from the event's FTL schedule,
    the birth years from the PZSz start lists, every kept listing to go through
    `Flow.INGEST_PZSZ_SENIOR`. The keep-rule is the domestic one, with one
    category per listing, SENIOR.

    The start lists are stored inputs (ADR-112): the CERT ingest captures,
    then reads the newest stored version; promote's plan is given the
    versions the CERT run used (`pzsz_start_lists`) and never fetches.
    Everything is read before anything is written."""
    from datetime import date as _date

    from python.pipeline import organizers, source_consistency
    from python.pipeline.engine.flows import Flow
    from python.pipeline.ir import ParsedTournament, SourceKind
    from python.pipeline.overrides import load_for_event
    from python.pipeline.promotion.lifecycle import split_final
    from python.pipeline.promotion.run_record import start_list_sha256
    from python.scrapers import ftl_source

    id_pzsz = event.get("id_pzsz_event")
    if not id_pzsz:
        raise ValueError(
            f"Event {event_code!r} has no id_pzsz_event, so its PZSz start lists cannot be found."
        )
    if pzsz_start_lists is None:
        start_lists = _pzsz_start_lists_for_cert(int(id_pzsz), event_code, db)
    else:
        start_lists = pzsz_start_lists

    overrides = load_for_event(event_code)
    dt = str(event.get("dt_start") or "")[:10]
    parsed_date = _date.fromisoformat(dt) if dt else None
    unparseable = []
    round_recs = []

    # Through the reader of the run (python/scrapers/ftl_source.py; plan
    # ftl-results-api-reader-2026-11-27 rev 8, step 7, PZSZ.API.*).
    with ftl_source.open_reader() as reader:
        kept, skipped = reader.tournament_events_list(url_event)
        _require_listings(
            kept, skipped, url_event, final_only=bool(getattr(reader, "final_only", False))
        )
        kept, not_final = split_final(kept)
        skipped = [*skipped, *not_final]
        # ADR-130: the content of each final listing decides what it is.
        report, kept, waits = _content_report(reader, kept, skipped, event, event_code, "PZSz")
        skipped = [*skipped, *waits]
        print(f"discovered {len(kept)} round(s), {len(skipped)} schedule-skipped")
        for s in skipped:
            print(f"  schedule-skip {s['name']!r}: {s['reason']}")

        for b in kept:
            wg = _pzsz_weapon_gender(b["name"])
            if wg is None:
                print(f"  SKIP {b['name']!r}: unparseable name")
                unparseable.append({"name": b["name"], "uuid": b["uuid"]})
                continue
            weapon, gender = wg
            if (weapon, gender) not in start_lists:
                message = (
                    f"{b['name']!r} is {weapon}/{gender}, and PZSz event {id_pzsz} has no "
                    "such start list: without it no birth year can be compared."
                )
                if pzsz_start_lists is not None:
                    from python.pipeline.promotion.plan import PlanRefused

                    raise PlanRefused("precondition", message)
                raise ValueError(message)
            url = f"{_FTL_RESULTS}{b['uuid']}"
            has_de, no_de_reason = _has_results(report, b["uuid"])
            # SRC.CONS (G42 A): a whole senior bracket; its places are checked.
            base = source_consistency.checked(reader.results(b["uuid"]), international=False)
            for line in source_consistency.lines(b["name"], base):
                print(line)
            starters = start_lists[(weapon, gender)].starters
            round_recs.append(
                dict(
                    name=b["name"],
                    uuid=b["uuid"],
                    url=url,
                    weapon=weapon,
                    gender=gender,
                    cats=["SENIOR"],
                    count=len(base.results),
                    has_de=has_de,
                    no_de_reason=no_de_reason,
                    start_list_sha256=start_list_sha256(starters),
                    _base=base,
                    _starters=starters,
                )
            )

    decisions = _resolve_sources(round_recs, overrides=event.get("json_source_overrides"))
    for r in round_recs:
        r["_commit"] = {
            "parsed": ParsedTournament(
                source_kind=SourceKind.FTL,
                results=r["_base"].results,
                raw_pool_size=len(r["_base"].results),
                weapon=r["weapon"],
                gender=r["gender"],
                category_hint=None,
                parsed_date=parsed_date,
                season_end_year=season_end_year,
                source_url=r["url"],
                organizer_hint="PZSz",
                tournament_name=r["name"],
                source_disagreements=r["_base"].source_disagreements,  # SRC.CONS
            ),
            "label": f"{r['name']} [{r['weapon']}/{r['gender']}, PZSz senior field]",
            "commit_cats": None,
            "flow": Flow.INGEST_PZSZ_SENIOR,
            "start_list": r["_starters"],
        }
    return EventRead(
        organizers.ROSTER,
        kept,
        skipped,
        unparseable,
        round_recs,
        decisions,
        overrides,
        pzsz_event=int(id_pzsz),
        start_lists=start_lists,
    )


def _ingest_source_records(decisions, schedule_skips):
    """Shape the keep-rule decisions + schedule skips into the display records stored
    on `tbl_event.json_ingest_sources` and shown in the accordion (N13.4)."""
    out = []
    for d in decisions:
        out.append(
            {
                "name": d["name"],
                "url": d["url"],
                "weapon": d.get("weapon"),
                "gender": d.get("gender"),
                "categories": d.get("cats", []),
                "count": d.get("count"),
                "status": d["status"],
                "reason": d.get("reason", ""),
                "committed_categories": d.get("commit_cats", []),
                "duplicate_of": d.get("duplicate_of", []),
            }
        )
    from python.pipeline.international_sources import skip_url

    for s in schedule_skips or []:
        # The link of the skip, so the operator can click and validate a
        # name-skipped round (e.g. ELIMINACJE) really is a pools round. A skip of
        # FencingTimeLive with no link gets the results link of its id; a skip
        # of a second engine keeps its own link (STG.INTL.05, F13).
        out.append(
            {
                "name": s["name"],
                "url": skip_url(s),
                "status": "dropped",
                "reason": s["reason"],
                "categories": [],
                "count": None,
            }
        )
    return out


def _is_recorded_refusal(e: BaseException) -> bool:
    """A recorded run's own stop: a refused listing, apply or gate (ADR-119 §3)."""
    from python.pipeline.core.contract import ListingRefused
    from python.pipeline.promotion.cert_apply import RecordedRunError

    return isinstance(e, (ListingRefused, RecordedRunError))


def _refusal_head(e: BaseException) -> str:
    """A refusal as the public log shows it: its kind, its listing (D12) and
    what it means, without a name (G60 A)."""
    kind, listing = getattr(e, "kind", None), getattr(e, "listing", None)
    summary = getattr(e, "summary", None)
    return (
        type(e).__name__
        + (f" [{kind}]" if kind else "")
        + (f" {listing}" if listing else "")
        + (f": {summary}" if summary else "")
    )


def source_exception_notes(parsed_list: Iterable[Any]) -> list[dict]:
    """NAME.CELLS (G41 A): every bracket's source exceptions, for the staging
    report, which lists each by name."""
    return [
        {
            "name": parsed.tournament_name or parsed.source_url or "?",
            "exceptions": list(parsed.source_exceptions),
        }
        for parsed in parsed_list
        if parsed is not None and getattr(parsed, "source_exceptions", None)
    ]


def exception_lines(name: str, parsed: Any) -> list[str]:
    """A bracket's source exceptions as the public log shows them: counted,
    never named (D12)."""
    n = len(getattr(parsed, "source_exceptions", None) or [])
    if not n:
        return []
    return [
        f"  names {name!r}: {n} row(s) repeat the name in both name cells at the source, "
        "read as exceptions (listed in the staging report)"
    ]


def _frames_only(e: BaseException, where: str) -> str:
    """An error as a public log shows it (G38 A): its type and the frames it
    was raised through (file, line, function), never its message. `where` says
    where the message is for this run (`message_place`)."""
    import traceback

    frames = "\n".join(
        f'  File "{f.filename}", line {f.lineno}, in {f.name}'
        for f in traceback.extract_tb(e.__traceback__)
    )
    return f"Traceback (frames only; the message is {where}):\n{frames}\n{type(e).__name__}"


def message_place(e: BaseException, environment: str, *, telegram: bool) -> str:
    """Where the message of a failed recorded run is (R4 of
    doc/plans/pps2f-local-ingest-ftl-api-report-2026-12-05.html). A failure in
    the plan step is on the row of the run that it opened (`run_id`); a failed
    read opens no run. Telegram has it only when the notifier sends."""
    row = f"on the {environment.upper()} run's row"
    if getattr(e, "run_id", None) is not None:
        return f"{row} and in Telegram" if telegram else row
    return "in Telegram" if telegram else "in no record"


def _github_output(**values: str) -> None:
    """Step outputs for the workflow (ingest-event.yml reads `reported`, and a
    recorded run's `run_id`, `finished` and `gate`)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def _handle_draft_commands(args, notifier) -> bool:
    """Phase 2 (ADR-050) draft-management commands.

    Returns True if a draft command was invoked (caller should exit), False
    otherwise (caller continues with the path/from-storage flow).
    """
    db = create_db_connector()
    store = DraftStore(db)

    if args.list_drafts:
        drafts = store.list_drafts()
        if not drafts:
            print("No outstanding drafts.")
            return True
        print(f"{'run_id':<40}  {'tournaments':>11}  {'results':>7}  first_seen")
        for d in drafts:
            print(
                f"{d['run_id']:<40}  {d['tournament_count']:>11}  "
                f"{d['result_count']:>7}  {d.get('first_seen', '?')}"
            )
        return True

    if args.commit_draft:
        result = store.commit(args.commit_draft)
        n_t = result.get("tournaments_committed", 0)
        n_r = result.get("results_committed", 0)
        if n_t == 0 and n_r == 0:
            # Per Decision D1: zero-count outcome → Telegram warning + exit 1
            notifier.warning(
                f"Commit target {args.commit_draft} not found "
                f"(0 tournaments, 0 results). Run --list-drafts to inspect."
            )
            print(f"⚠ No draft found for run_id {args.commit_draft}")
            sys.exit(1)
        print(
            f"Committed draft {args.commit_draft}: {n_t} tournaments, {n_r} results, "
            f"{result.get('joint_pool_siblings_flagged', 0)} joint-pool siblings flagged."
        )
        return True

    if args.discard_draft:
        result = store.discard(args.discard_draft)
        n_t = result.get("tournaments_discarded", 0)
        n_r = result.get("results_discarded", 0)
        if n_t == 0 and n_r == 0:
            notifier.warning(
                f"Discard target {args.discard_draft} not found (0 tournaments, 0 results)."
            )
            print(f"⚠ No draft found for run_id {args.discard_draft}")
            sys.exit(1)
        print(f"Discarded draft {args.discard_draft}: {n_t} tournaments, {n_r} results.")
        return True

    if args.resume_run_id:
        tournaments, results = store.read_drafts(args.resume_run_id)
        if not tournaments and not results:
            print(f"⚠ No draft found for run_id {args.resume_run_id}")
            sys.exit(1)
        # Build a payload that matches the dry-run RPC shape so format_diff
        # can render the same markdown.
        payload = {"tournaments": tournaments, "results": results}
        # Local computation of the rpc_result counts (no RPC call needed).
        rpc_result = {
            "tournaments_would_create": len(tournaments),
            "results_would_create": len(results),
            "joint_pool_sibling_groups": _count_joint_groups(tournaments),
        }
        md = format_diff(
            run_id=args.resume_run_id,
            payload=payload,
            rpc_result=rpc_result,
            event_match=None,
        )
        print(md)
        return True

    return False


def _count_joint_groups(tournaments: list[dict]) -> int:
    """Count distinct (weapon, gender, url_results) groups with ≥2 tournaments."""
    from collections import Counter

    keys = Counter(
        (t.get("enum_weapon"), t.get("enum_gender"), t.get("url_results"))
        for t in tournaments
        if t.get("url_results")
    )
    return sum(1 for count in keys.values() if count >= 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest FencingTime XML results")
    parser.add_argument(
        "path",
        nargs="*",
        help="Path(s) to .xml or .zip file(s). With "
        "--event-code, multiple XMLs land in a single "
        "draft batch (one run_id).",
    )
    parser.add_argument("--season-end-year", type=int)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse without writing (the XML paths without --flow). Refused with "
        "--flow, which writes live.",
    )
    parser.add_argument("--tournament-type", default="PPW")
    parser.add_argument(
        "--from-storage",
        action="store_true",
        help="Process files from Supabase Storage staging/ (legacy direct-write path; deprecated).",
    )
    parser.add_argument(
        "--event-code",
        default=None,
        help="Route XML through the unified pipeline for "
        "this event_code (recommended). Joint-pool + "
        "url_results are handled at commit via "
        "fn_commit_event_draft (ADR-049).",
    )
    parser.add_argument(
        "--url-event",
        default=None,
        help="With --flow --from-url: the event's FTL schedule; the ingest saves it as "
        "the event's results link (URL wyników, tbl_event.url_event) before reading it. "
        "With XML paths: the base of each file's source URL, not saved.",
    )
    parser.add_argument(
        "--flow",
        choices=["ingest_domestic"],
        default=None,
        help="Route through the NEW rule-driven pipeline "
        "(run_flow). Requires --event-code. Commit writes "
        "live atomically per V-cat bracket — no draft gate "
        "(ADR-074).",
    )
    parser.add_argument(
        "--from-url",
        action="store_true",
        help="With --flow: ingest the whole event from its "
        "tbl_event.url_event (FTL eventSchedule), reusing the "
        "FTL scrapers. No XML paths needed.",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="With --flow --from-url: wipe the event's existing "
        "results+tournaments before re-ingesting.",
    )
    parser.add_argument(
        "--send-telegram",
        action="store_true",
        help="With --flow --from-url: send the staging report(s) "
        "(full + diff) to Telegram (ADR-059 reuse).",
    )
    parser.add_argument(
        "--record-run",
        choices=["local", "cert"],
        default=None,
        help="With --flow --from-url: record the run in tbl_ingest_run for promote "
        "(ADR-108 §4). ingest-event.yml passes cert when its target is cert.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="With --record-run: send nothing to Telegram; the results sync's outcome "
        "job reports the cycle in one line (ADR-119 §4, R3.2 A).",
    )
    parser.add_argument(
        "--md-target",
        choices=["local", "storage", "both"],
        default="local",
        help="Where the staging .md lands: local FS (default), the "
        "Supabase Storage bucket, or both.",
    )
    # Phase 2 (ADR-050) draft-management commands. Mutually exclusive with
    # each other; do not require --season-end-year.
    draft_group = parser.add_mutually_exclusive_group()
    draft_group.add_argument(
        "--commit-draft", metavar="UUID", help="Commit a materialized draft to live tables"
    )
    draft_group.add_argument("--discard-draft", metavar="UUID", help="Discard a materialized draft")
    draft_group.add_argument(
        "--list-drafts", action="store_true", help="List outstanding drafts (run_id, counts, age)"
    )
    draft_group.add_argument(
        "--resume-run-id", metavar="UUID", help="Re-render the markdown diff for an existing draft"
    )
    args = parser.parse_args()

    # Draft commands take precedence and don't need --season-end-year.
    is_draft_cmd = bool(
        args.list_drafts or args.commit_draft or args.discard_draft or args.resume_run_id
    )
    if not is_draft_cmd and args.season_end_year is None:
        parser.error(
            "--season-end-year is required unless using a --*-draft / --list-drafts / --resume-run-id flag"
        )
    if args.dry_run and args.flow:
        parser.error("--dry-run is not supported with --flow: the flow writes live")
    if args.record_run and not (args.flow and args.from_url):
        parser.error(
            "--record-run records a URL ingestion: it needs --flow ingest_domestic --from-url"
        )
    if args.record_run and args.replace:
        parser.error(
            "--replace is refused with --record-run: a recorded run replaces the event "
            "through its one apply (ADR-119 §3)"
        )
    if args.quiet and not args.record_run:
        parser.error("--quiet is for a recorded run (--record-run), as the results sync runs it")

    if is_draft_cmd:
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )
        try:
            _handle_draft_commands(args, notifier)
        except SystemExit:
            raise
        except Exception as e:
            notifier.notify_pipeline_failure(str(e))
            raise
        return

    if args.flow:
        # NEW rule-driven pipeline path (Step B). Auto-commit, no draft gate.
        if not args.event_code:
            parser.error("--flow requires --event-code")
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )
        try:
            if args.from_url:
                ingest_event_from_url(
                    event_code=args.event_code,
                    season_end_year=args.season_end_year,
                    notifier=None if args.quiet else notifier,
                    replace=args.replace,
                    url_event_override=args.url_event,
                    send_telegram=args.send_telegram and not args.quiet,
                    md_target=args.md_target,
                    record_run=args.record_run,
                )
            else:
                if not args.path:
                    parser.error("--flow requires at least one XML path (or --from-url)")
                ingest_via_flow(
                    path=args.path,
                    event_code=args.event_code,
                    season_end_year=args.season_end_year,
                    url_event_override=args.url_event,
                    notifier=notifier,
                )
        except Exception as e:
            # ADR-119 §3 (B7): one message per failure. A failure the recorded
            # run already told Telegram is not repeated, and the workflow's own
            # generic line is skipped once this step has reported.
            if not args.quiet and not getattr(e, "reported", False):
                notifier.notify_pipeline_failure(str(e))
            _github_output(reported="true")
            if args.record_run:
                from python.pipeline.promotion.results_sync import public_error

                _github_output(error=public_error(e))
            # D12 (S9): a recorded run's refusal names fencers; its message is
            # on the run row and in Telegram, the log gets its kind and listing.
            if args.record_run and _is_recorded_refusal(e):
                print(
                    # I116: the environment of the run, LOCAL or CERT.
                    f"{_refusal_head(e)} (the rows are named on the "
                    f"{args.record_run.upper()} run's row)",
                    file=sys.stderr,
                )
                sys.exit(1)
            # G38 A: any other error of a recorded run logs where it was
            # raised, never its message, which can name a fencer.
            if args.record_run:
                telegram = not args.quiet and bool(getattr(notifier, "enabled", False))
                where = message_place(e, args.record_run, telegram=telegram)
                print(_frames_only(e, where), file=sys.stderr)
                sys.exit(1)
            raise
        return

    if args.from_storage:
        from python.pipeline.storage_handler import StorageHandler

        db = create_db_connector()
        from python.pipeline.db_connector import make_supabase_client

        sb = make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
        storage = StorageHandler(sb)
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )

        try:
            staging_files = storage.list_staging_files()
            for fpath in staging_files:
                file_bytes = storage.download_file(fpath)
                fname = Path(fpath).name

                # Handle both .zip and .xml files in staging
                if fname.lower().endswith(".zip"):
                    xml_files = unzip_in_memory(file_bytes)
                elif fname.lower().endswith(".xml"):
                    xml_files = {fname: file_bytes}
                else:
                    continue

                for xname, xml_bytes in xml_files.items():
                    process_xml_file(
                        file_bytes=xml_bytes,
                        filename=xname,
                        db=db,
                        notifier=notifier,
                        season_end_year=args.season_end_year,
                        tournament_type=args.tournament_type,
                    )

            # ADR-025: do NOT auto-delete staging files — admin triggers cleanup via Telegram
            notifier.info(f"{len(staging_files)} file(s) in staging ready for cleanup.")
        except Exception as e:
            notifier.notify_pipeline_failure(str(e))
            raise
    elif args.event_code:
        # Unified pipeline path (post-ADR-050).
        if not args.path:
            parser.error("--event-code requires at least one XML path")
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )
        try:
            run_id = ingest_xml_unified(
                path=args.path,
                event_code=args.event_code,
                season_end_year=args.season_end_year,
                url_event_override=args.url_event,
                dry_run=args.dry_run,
                notifier=notifier,
            )
            if run_id:
                print(f"Draft batch run_id: {run_id}")
                print(f"Commit with: python -m python.pipeline.ingest_cli --commit-draft {run_id}")
        except Exception as e:
            notifier.notify_pipeline_failure(str(e))
            raise
    elif args.path:
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"),
            os.environ.get("TELEGRAM_CHAT_ID"),
        )
        try:
            # Legacy path: nargs="*" gives a list; take the first element.
            path = args.path[0] if isinstance(args.path, list) else args.path
            result = run_ingest(
                path=path,
                season_end_year=args.season_end_year,
                dry_run=args.dry_run,
                tournament_type=args.tournament_type,
            )
            print(
                f"Matched: {result.matched}, Pending: {result.pending}, "
                f"Auto-created: {result.auto_created}, Skipped: {result.skipped}"
            )
            if result.errors:
                print(f"Errors: {result.errors}")
        except Exception as e:
            notifier.notify_pipeline_failure(str(e))
            raise
    else:
        parser.error("Either path or --from-storage is required")


if __name__ == "__main__":
    main()
