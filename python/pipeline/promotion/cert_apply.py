"""The CERT ingest is plan + apply (ADR-119 §3: D3, D4, R2.1 C, B1–B10).

A recorded run (`ingest_cli --from-url --record-run cert`, as ingest-event.yml
runs it; `local` for the LOCAL rehearsal) takes promote's own path against its
own database, so ingest and promote write through one function:

  1. read every final listing (ingest_cli.read_event); a read failure opens
     no run and writes nothing (B1);
  2. save a link given with the command, the administrator's write (B2);
  3. read what the event holds: its result fingerprint is the apply's prior,
     NULL while it holds no result (B3);
  4. open the run (fn_ingest_run_open records the inputs, the roster and the
     prior the plan starts from; promote accepts PROD holding that prior, G17);
  5. plan the ingestion against the database, a new fencer taking a reserved
     id (plan.plan_event, B6); a refused listing closes the run FAILED, and
     nothing is written;
  6. write it with one fn_promote_event_apply call: no expected fingerprint
     (compute and return), the prior, the run's inputs, the plan's status. It
     deletes the event's tournaments the plan does not name (D4). A refusal
     rolls everything back; a call that ends without an answer is settled by
     reading the database again (B5);
  7. close the run FINISHED: the database records the fingerprint the apply
     reached;
  8. drain the recompute queue, run the gate (its outcome lands on the run
     row), send the staging report and run the joining check (B7).

A run in which no listing is final writes nothing: FINISHED while the event
holds no result, FAILED while it does (R2.1 C).

The gate's findings name fencers, so they go to Telegram; the log carries the
verdict and the counts only (B7, D12's rule). The apply, the drain and the gate
are module functions, so the tests replace them (python/tests/cert_apply_fakes.py).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from python.pipeline.promotion.replay import (
    MAX_DRAIN_ROUNDS,
    TIME_LIMIT,
    ApplyError,
    linked_text,
)
from python.supabase_token import supabase_access_token

NOTHING_FINAL = "nothing_final"


def applied_line(result: dict, target: str, reached: Any, status: str | None) -> str:
    """The job log line of the apply on the target; FR-198 adds the linked entries."""
    return (
        f"applied: {result.get('writes')} write(s), "
        f"{result.get('deleted') or 0} tournament(s) the plan does not name deleted, "
        f"{linked_text(int(result.get('linked') or 0))}; "
        f"{target} holds {str(reached)[:12]}, status {status}"
    )


class RecordedRunError(ValueError):
    """A recorded run stopped. `reported` is True once Telegram was told, so
    the CLI does not say it twice (B7)."""

    reported = False


class NothingFinal(RecordedRunError):
    """R2.1 C: no listing is final, and the event holds an earlier run's results."""


class ApplyRefused(RecordedRunError):
    """The database refused the apply and rolled it back: nothing was written."""


class ApplyUnanswered(RecordedRunError):
    """The apply's call ended without an answer, and the database holds what it held."""


class EventCodeTaken(RecordedRunError):
    """A listing read gives the event a weapon, and the code of ADR-046 for its
    weapons is the code of a second event (plan ftl-results-api-reader rev 9,
    03.11): the run stops before a write."""


class LocalFilesAbsent(RecordedRunError):
    """The last finished run of the event read local files of listings, and this
    run has none of them (I121, plan budapest-listings-from-screenshots rev 2).
    The apply would delete their tournaments (ADR-119 §3 b): the run stops before
    a write."""


class GateUnavailable(RecordedRunError):
    """The gate cannot read PROD, so the run does not start."""


class GateBlocked(RecordedRunError):
    """CERT holds the run; the gate blocks its promote. Telegram has the findings."""

    reported = True


@dataclass
class Recorded:
    """What a recorded run did."""

    run_id: int
    status: str | None
    fingerprint: str | None
    writes: int | None = 0
    contexts: list = field(default_factory=list)
    drained: list[int] = field(default_factory=list)
    gate_passed: bool | None = None


def weapons_message(target: str, op: dict, event: dict) -> str:
    """What the operation set_event_weapons of a run changed (plan
    ftl-results-api-reader rev 9, 03.11): the weapon, the old code and the new
    code. `event` is the event as the run read it."""
    from python.pipeline.source_identity import event_weapons

    added = sorted(set(op["weapons"]) - event_weapons(dict(event)))
    return change_text(target, {**op, "added": added})


def change_text(target: str, change: dict) -> str:
    """The text of a change of the event header: the weapon, the old code and
    the new code. `change` is the change as the run keeps it
    (`jsonb_listings.event_weapons`: old_code, new_code, weapons, added). The
    manual CERT ingest sends it, and the cycle line of the results sync gives
    it (Q22 A, plan ftl-results-api-reader rev 11, 03.13)."""
    weapons = ", ".join(change["weapons"])
    head = (
        f"{change['old_code']} on {target}: the results hold "
        f"{', '.join(change.get('added') or [])}, a weapon that the event did not have."
    )
    if change["new_code"] == change["old_code"]:
        return f"{head} The event now has the weapons {weapons}; its code stays."
    return f"{head} The event now has the weapons {weapons} and the code {change['new_code']}."


def identity_changes_text(
    target: str, event_code: str, ops: list[dict], names: dict[int, str]
) -> str | None:
    """ADR-129 §3: the fencers that the run's plan creates and the aliases its
    fuzzy links write, for Telegram (never the log, which names no fencer).
    `names` gives the name of a linked fencer by id. None when the plan has
    neither."""
    made = [op for op in ops if op.get("op") == "insert_fencer"]
    links = [op for op in ops if op.get("op") == "add_fencer_alias"]
    if not made and not links:
        return None
    lines = [f"🆕 {event_code} on {target}: the fencers and aliases of this run (ADR-129)."]
    for op in made:
        f = op.get("fencer") or {}
        who = f"{f.get('txt_surname')} {f.get('txt_first_name')} (#{op.get('id_fencer')})"
        by = f.get("int_birth_year")
        if by is None:
            lines.append(f"New fencer {who}, birth year unknown: enter the year.")
        elif f.get("bool_birth_year_estimated"):
            lines.append(f"New fencer {who}, born {by}, an estimate: confirm the year on PROD.")
        else:
            lines.append(f"New fencer {who}, born {by}, declared at registration.")
    for op in links:
        fid = int(op.get("id_fencer") or 0)
        lines.append(
            f"Fuzzy link: {op.get('alias')} → {names.get(fid, 'fencer')} (#{fid}); "
            "the printed name is now his alias."
        )
    return "\n".join(lines)


def waiting_fencers_text(
    target: str, event_code: str, ops: list[dict], *, gate_passed: bool
) -> str | None:
    """ADR-129 release 3 (R10): the run made fencers and its gate blocks, so no
    promote takes them to PROD. One message gives the count and names the view;
    the message of identity_changes_text names each fencer. None when the gate
    passed or the plan made no fencer."""
    n = sum(1 for op in ops if op.get("op") == "insert_fencer")
    if gate_passed or n == 0:
        return None
    return (
        f"⏸ {event_code} on {target}: the gate blocks the promote. "
        f"{n} new fencer{' waits' if n == 1 else 's wait'} in the view Fencers on CERT (Nowo zaczytani). "
        "Check each one and save it. The save sends the fencer to PROD and starts the ingest again."
    )


def _send_identity_changes(event_code: str, plan: Any, db: Any, notifier: Any, target: str) -> None:
    """Send identity_changes_text to Telegram; best effort for the names."""
    if notifier is None:
        return
    ids = [op["id_fencer"] for op in plan.ops if op.get("op") == "add_fencer_alias"]
    names: dict[int, str] = {}
    try:
        basics = db.fetch_fencer_basics_batch(ids) if ids else {}
        names = {i: f"{b.get('txt_surname')} {b.get('txt_first_name')}" for i, b in basics.items()}
    except Exception:  # a name is a help; the id is in the message
        names = {}
    text = identity_changes_text(target, event_code, plan.ops, names)
    if text is not None:
        notifier.warning(text)


def absent_error(event: dict, plan: Any, today: Any) -> str | None:
    """The error of the weapons of the event absent from the source (plan
    ftl-results-api-reader rev 9, 03.12), or None. Each CERT ingest that finds
    them sends it, also during the event (Q21 B, the user, 29 Nov 2026:
    "send a Telegram error. let the admin look. but make sure you accept ALL
    data that comes regardless of what you expect"). It stops nothing: the run took each listing that the source gave."""
    from python.pipeline.promotion import lifecycle
    from python.pipeline.source_identity import event_weapons

    op = next((o for o in plan.ops if o.get("op") == "set_event_weapons"), None)
    weapons = op["weapons"] if op else event_weapons(dict(event))
    absent = lifecycle.absent_weapons(plan.listings, weapons)
    end = event.get("dt_end") or event.get("dt_start")
    if not absent or not end:
        return None
    code = op["new_code"] if op else str(event.get("txt_code") or plan.event_code)
    return lifecycle.weapon_absent_error(
        code,
        absent,
        dt_end=lifecycle.as_date(end),
        today=today,
        completed=plan.status == lifecycle.COMPLETED,
        ftl=lifecycle.reads_ftl(plan.listings),
    )


def _code_after(plan: Any, event_code: str) -> str:
    """The code of the event after its plan: the new code of set_event_weapons,
    else `event_code` (Q22 A)."""
    return next(
        (str(op["new_code"]) for op in plan.ops if op.get("op") == "set_event_weapons"),
        event_code,
    )


def _send_absent_error(event: dict, plan: Any, notifier: Any) -> None:
    """The error of the weapons absent from the source. In the safe delay window
    of an engine with a delay, a text that the event waits for them takes its
    place (ADR-124, D4 A): the engine possibly gives them later."""
    from python.pipeline.promotion import lifecycle

    now = lifecycle.warsaw_now()
    end = event.get("dt_end") or event.get("dt_start")
    if end and not lifecycle.absent_error_due(
        plan.listings, dt_end=lifecycle.as_date(end), now=now
    ):
        text = absent_wait(event, plan)
        if text is not None:
            print(text)
            if notifier is not None:
                notifier.info(text)
        return
    text = absent_error(event, plan, lifecycle.warsaw_today(now))
    if text is None:
        return
    print(text)
    if notifier is not None:
        notifier.error(text)


def absent_wait(event: dict, plan: Any) -> str | None:
    """The text that the event waits for its weapons absent from the source, or
    None when the run read each weapon (ADR-124, D4 A)."""
    from python.pipeline.promotion import lifecycle
    from python.pipeline.source_identity import event_weapons

    op = next((o for o in plan.ops if o.get("op") == "set_event_weapons"), None)
    weapons = op["weapons"] if op else event_weapons(dict(event))
    absent = lifecycle.absent_weapons(plan.listings, weapons)
    end = event.get("dt_end") or event.get("dt_start")
    if not absent or not end:
        return None
    code = op["new_code"] if op else str(event.get("txt_code") or plan.event_code)
    return lifecycle.absent_wait_text(
        code, absent, listings=plan.listings, dt_end=lifecycle.as_date(end)
    )


def nothing_final_text(event_code: str, run_id: int, listings: Any, *, first_day: Any) -> str:
    """The text of a run with nothing final. A run that read an engine with a
    delay names the delay, and the day from which the results sync takes the
    event (ADR-124, DELAY.17)."""
    from python.pipeline.promotion import lifecycle

    text = f"nothing is final yet in {event_code}: nothing was written (run {run_id})."
    cause = lifecycle.delay_cause(listings)
    if cause is None:
        return text
    text = f"{text} {cause}"
    if lifecycle.sync_delay_read(listings) > 0:
        day = lifecycle.as_date(first_day) + dt.timedelta(days=1)
        text += f" The results sync reads the event from {day.isoformat()} on."
    return text


def _send_dropped_rows_error(event_code: str, plan: Any, notifier: Any) -> None:
    """The one error of the run for the rows that its reader dropped (OPH.ROW.04,
    D4 B of doc/plans/fixes-after-munich-trial-staging-report-ophardt-reader-
    tools-2026-12-05.html). It stops nothing: the run took each other row and
    committed each source bracket."""
    from python.pipeline import source_consistency

    text = source_consistency.dropped_rows_error(event_code, plan.listings)
    if text is None:
        return
    print(text)
    if notifier is not None:
        notifier.error(text)


def _send_birth_year_errors(event_code: str, plan: Any, notifier: Any) -> None:
    """ADR-129 R18, source 5 (the user's rule of 17 Dec 2026): the error of each
    new fencer whose birth year no data gives. It stops nothing (D2 A): the run
    stored the result on a fencer with no birth year. Telegram gets the full
    text, with the name, the four facts and the link to the results of the
    bracket. The log gives the count only, because it names no fencer."""
    from python.pipeline import international_admission

    text = international_admission.birth_year_no_data_error(event_code, plan.listings)
    if text is None:
        return
    n = len(international_admission.no_data_fencers(plan.listings))
    print(
        f"{event_code}: {n} new fencer{'' if n == 1 else 's'} with no birth year, because no "
        "data gives one. Telegram and the run row have the names."
    )
    if notifier is not None:
        notifier.error(text)


def _refuse_a_taken_code(event: dict, read: Any, db: Any, notifier: Any, target: str) -> None:
    """Stop the run before a write when the weapons read give the event the
    code of a second event (plan ftl-results-api-reader rev 9, 03.11). Telegram
    names the two events."""
    from python.pipeline.source_identity import header_change

    change = header_change(event, read.listings)
    if change is None or change["new_code"] == change["old_code"]:
        return
    other = db.find_event_by_code(change["new_code"])
    if other is None or other.get("id_event") == event.get("id_event"):
        return
    message = (
        f"{change['old_code']} on {target}: a listing of {', '.join(change['added'])} gives "
        f"the event the code {change['new_code']}, and {change['new_code']} is the code of a "
        "second event. Nothing was written. Look at the two events, then ingest again."
    )
    print(message)
    if notifier is not None:
        notifier.error(message)
    refused = EventCodeTaken(message)
    refused.reported = notifier is not None
    raise refused


def _refuse_absent_files(event_code: str, read: Any, db: Any, notifier: Any, target: str) -> None:
    """I121: stop the run before a write when the last finished run of the event
    read local files of listings (local_listings) and this run reads none of their
    listings, from a file or from the API (Q3 A). A workflow of GitHub Actions does
    not hold the files, and the apply would delete their tournaments (ADR-119 §3 b)."""
    from python.pipeline.local_listings import SOURCE

    last = db.last_finished_run(event_code, target.lower())
    rounds = ((last or {}).get("jsonb_listings") or {}).get("rounds") or []
    now = {str(rec.get("uuid")).upper() for rec in read.listings}
    absent = [
        r
        for r in rounds
        if r.get("source") == SOURCE
        and r.get("status") == "committed"
        and str(r.get("uuid")).upper() not in now
    ]
    if not absent:
        return
    names = ", ".join(f"{r.get('file')} ({r.get('name')})" for r in absent)
    message = (
        f"{event_code} on {target}: the last run read the local files {names}, and this run "
        "has none of them. The files stay in local-inputs/ftl/ of the computer that holds "
        "them, and git does not hold them. The apply would delete their tournaments. Nothing "
        "was written. Start the run on the computer that holds the files."
    )
    print(message)
    if notifier is not None:
        notifier.error(message)
    stopped = LocalFilesAbsent(message)
    stopped.reported = notifier is not None
    raise stopped


def _send_content_warnings(event_code: str, read: Any, notifier: Any, target: str) -> None:
    """One warning for a read whose content validation has warnings and no
    finding (ADR-130 §5): the summary with the count of each kind. A warning
    stops nothing. The text names no fencer."""
    report = getattr(read, "validation", None)
    if report is None or report.findings or not report.warnings:
        return
    text = f"{event_code} on {target}: {report.summary_text()}"
    print(text)
    if notifier is not None:
        notifier.warning(text)


def _send_content_findings(
    event_code: str, run_id: int, error: BaseException, notifier: Any, target: str
) -> None:
    """The error of a run that the content validation stopped (ADR-130 §8):
    the summary, each finding and how the administrator answers. The text
    names entries and counts, never a fencer."""
    from python.pipeline.content_validation import ANSWER, ContentFindings

    if not isinstance(error, ContentFindings):
        return
    text = (
        f"⛔ {event_code} on {target}: the content validation stopped run {run_id}. "
        f"Nothing was written.\n{error.report.summary_text()}\n{ANSWER}"
    )
    print(text)
    if notifier is not None:
        notifier.error(text)
        error.reported = True  # pyright: ignore[reportAttributeAccessIssue]


def _send_file_notes(event_code: str, read: Any, notifier: Any) -> None:
    """The local files of the run (plan budapest-listings-from-screenshots rev 2):
    a file with no URL is an error for the admin, and its rows are read (the
    user's rule: take all the data). A file of a listing that the API gives is not
    read, and Telegram names it (Q3 A). A message names a file, never a fencer."""
    for rec in read.listings:
        for problem in rec.get("problems") or []:
            text = f"{event_code}: {problem}"
            print(text)
            if notifier is not None:
                notifier.error(text)
        if superseded := rec.get("superseded_file"):
            text = (
                f"{event_code}: the API gives {rec.get('name')!r}, so the local file "
                f"{superseded} is not read."
            )
            print(text)
            if notifier is not None:
                notifier.warning(text)


# ---------------------------------------------------------------- the seams


def applier_for(db: Any) -> Any:
    """fn_promote_event_apply as one call of the database's service-role API."""
    from python.pipeline.promotion.replay import ApiApplier

    return ApiApplier(db)


def drain(db: Any) -> list[int]:
    """The database's recompute queue, drained to empty (ADR-072); the events recomputed."""
    from python.pipeline.recompute.worker import drain_recompute_queue

    ids: list[int] = []
    for _ in range(MAX_DRAIN_ROUNDS):
        batch = drain_recompute_queue(db, debounce_window=0)
        if not batch:
            return ids
        ids += batch
    print(
        f"(the recompute queue was not empty after {MAX_DRAIN_ROUNDS} drains; "
        "the scheduled drain continues)"
    )
    return ids


def require_gate(environment: str) -> None:
    """The gate reads PROD after the apply; without the access token the run
    does not start, so it never writes and then stops short of the gate."""
    if not supabase_access_token():
        raise GateUnavailable(
            "SUPABASE_ACCESS_TOKEN is required: the gate reads PROD after the apply "
            f"({environment} run). Nothing was read or written."
        )


def gate_for(event_code: str, environment: str, *, prod_code: str | None = None) -> Any:
    """The gate on the run just recorded: the database writable (its outcome
    lands on the run row), PROD read-only (ADR-108 §5). The run was made by
    this checkout, so the commit it is checked against is this checkout's;
    promote's own gate checks main's. `prod_code` is the code that PROD holds
    when the run gave the event a new code (Q22 A)."""
    from python.pipeline.promotion.gate import run_gate
    from python.pipeline.promotion.refresh import (
        CERT_REF,
        PROD_REF,
        LocalTransport,
        ManagementTransport,
    )
    from python.pipeline.promotion.run_record import git_commit

    token = supabase_access_token()
    prod = ManagementTransport(PROD_REF, token, read_only=True)
    target = (
        LocalTransport()
        if environment == "local"
        else ManagementTransport(CERT_REF, token, read_only=False)
    )
    other = {"prod_code": prod_code} if prod_code and prod_code != event_code else {}
    return run_gate(
        event_code, target, prod, main_commit=git_commit(), environment=environment, **other
    )


def _lift_pause(db: Any, event_code: str) -> None:
    """D8: a finished run lifts the results sync's pause of its event. A
    failure to lift it is said, never a failure of the run."""
    try:
        if db.resume_results_sync(event_code):
            print(f"the results sync's pause of {event_code} is lifted")
    except Exception as e:
        print(f"(the results sync's pause of {event_code} was not lifted: {type(e).__name__})")


# ---------------------------------------------------------------- the run


def ingest_recorded(
    event: dict,
    event_code: str,
    season_end_year: int,
    url_event: str | None,
    url_event_override: str | None,
    *,
    db: Any,
    environment: str,
    notifier: Any = None,
    send_telegram: bool = False,
    md_target: str = "local",
) -> Recorded:
    """One recorded run of `event_code` on `db` (CERT, or LOCAL), steps 1–8 above."""
    from python.pipeline import ingest_cli
    from python.pipeline.core.contract import ListingRefused
    from python.pipeline.promotion.plan import plan_event
    from python.pipeline.promotion.run_record import RunRecord

    require_gate(environment)
    target = environment.upper()

    # 1) Read every final listing. A failure here opens no run.
    read = ingest_cli.read_event(
        event, event_code, season_end_year, url_event, url_event_override, db=db
    )
    # Q18 B: a weapon read whose new code a second event holds stops the run here.
    _refuse_a_taken_code(event, read, db, notifier, target)
    # I121: a run without the local files of the last run stops here; then the
    # notes of the local files go to Telegram.
    _refuse_absent_files(event_code, read, db, notifier, target)
    _send_file_notes(event_code, read, notifier)
    # ADR-130 §5: the warnings of the content validation, as one message.
    _send_content_warnings(event_code, read, notifier, target)

    # 2) A link given with the command is the administrator's write (N15),
    # saved once the listings it names were read.
    if url_event_override and (event.get("url_event") or "").strip() != url_event_override:
        db.set_event_url_event(event["id_event"], url_event_override)
        event["url_event"] = url_event_override

    # 3) What the event holds: the prior the apply checks (B3).
    state = db.event_result_state(event_code)
    prior = state.get("fingerprint") if state.get("has_results") else None

    # 4) The run opens on the inputs the plan reads, with the prior it starts
    # from, which promote accepts PROD holding (G17).
    run = RunRecord.open(
        db,
        event_code=event_code,
        environment=environment,
        season_end_year=season_end_year,
        url_event=url_event or "",
        prior_fingerprint=prior,
    )
    ingest_cli._github_output(run_id=str(run.run_id))

    # 5) The plan: every write recorded, none made.
    try:
        plan = plan_event(
            event_code,
            season_end_year,
            db,
            url_event=url_event or "",
            created=None,
            read=read,
            log=run,
            target=target,
        )
    except BaseException as e:
        kind = e.kind if isinstance(e, ListingRefused) else None
        public = e.summary if isinstance(e, ListingRefused) else None
        if isinstance(e, ListingRefused):
            e.listing = run.current  # the CLI's log names the listing, never the fencer (D12)
        run.fail(f"{type(e).__name__}: {e}", kind=kind, message=str(e), public=public)
        # ADR-130 §8: a finding of the content validation stopped the run
        # before a write. Telegram gets the summary and each finding.
        _send_content_findings(event_code, run.run_id, e, notifier, target)
        # R4: the message is on this run's row; the CLI's log says so.
        e.run_id = run.run_id  # pyright: ignore[reportAttributeAccessIssue]
        ingest_cli._github_output(finished="false", gate="")
        raise

    # R2.1 C: nothing final writes nothing, and never empties an event.
    if plan.status is None:
        if state.get("has_results"):
            message = (
                f"No listing of {event_code} is final now, but {target} holds the results of "
                "an earlier run; nothing was deleted. Look at the source, then ingest again."
            )
            run.fail(f"NothingFinal: {message}", kind=NOTHING_FINAL, message=message)
            ingest_cli._github_output(finished="false", gate="")
            raise NothingFinal(message)
        run.finish()
        ingest_cli._github_output(finished="true", gate="")
        _lift_pause(db, event_code)
        # ADR-124, DELAY.11 and DELAY.17: the text names the delay of the engine,
        # and a manual ingest gets it in Telegram.
        text = nothing_final_text(
            event_code,
            run.run_id,
            plan.listings,
            first_day=event.get("dt_start") or event.get("dt_end"),
        )
        print(text)
        if notifier is not None:
            notifier.info(text)
        _send_absent_error(event, plan, notifier)  # Q21 B; ADR-124 D4 A in the window
        return Recorded(run.run_id, None, state.get("fingerprint"), contexts=plan.contexts)

    # 6) One apply.
    params = {
        "p_event_code": event_code,
        "p_plan": json.loads(json.dumps(plan.to_json(), default=str)),
        "p_expected_fingerprint": None,
        "p_expected_inputs": db.ingest_run_input_parts(run.run_id),
        "p_prior_fingerprint": prior,
        "p_status": plan.status,
        "p_dry_run": False,
    }
    try:
        result = applier_for(db).apply(params) or {}
    except ApplyError as e:
        if not e.uncertain:
            message = f"The apply of {event_code} on {target} refused, and nothing was written: {e}"
            if TIME_LIMIT.search(str(e)):
                message += (
                    " The API's time limit cut the call off and PostgreSQL rolled it back; an "
                    "event too large for the limit needs a direct database connection "
                    "(ADR-108 §6, option A)."
                )
            run.fail(f"ApplyRefused: {message}", message=message)
            ingest_cli._github_output(finished="false", gate="")
            raise ApplyRefused(message) from e
        # B5: only the apply writes the event inside the cert-write lane, so an
        # event that moved from the prior is the apply's commit. A committed
        # set_event_weapons gave the event its new code (Q22 A).
        renamed = _code_after(plan, event_code)
        holder = renamed if db.find_event_by_code(renamed) else event_code
        now = db.event_result_state(holder)
        if (now.get("fingerprint"), bool(now.get("has_results"))) == (
            state.get("fingerprint"),
            bool(state.get("has_results")),
        ):
            message = (
                f"The apply of {event_code} ended without an answer ({e}), and {target} holds "
                "what it held before: run the ingest again."
            )
            run.fail(f"ApplyUnanswered: {message}", message=message)
            ingest_cli._github_output(finished="false", gate="")
            raise ApplyUnanswered(message) from e
        print(f"the apply's call ended without an answer ({e}); {target} moved, so it committed")
        result = {"fingerprint": now.get("fingerprint"), "writes": None, "event": holder}

    # 7) The run closes on what the apply wrote; a finished run lifts the
    # results sync's pause of the event (D8). FR-198 (D1 A): before it closes,
    # the run keeps the count of the entries that the apply linked.
    if result.get("linked") is not None:
        run.set_linked(int(result["linked"]))
    run.finish()
    # Q22 A: the apply follows the code that set_event_weapons gave. From here
    # the event and each of its records have it; PROD keeps the old code until
    # promote replays the run, so the gate reads PROD by that one.
    prod_code = event_code
    event_code = str(result.get("event") or _code_after(plan, event_code))
    ingest_cli._github_output(finished="true", event_code=event_code)
    _lift_pause(db, event_code)
    reached = result.get("fingerprint")
    print(applied_line(result, target, reached, plan.status))
    # Q18 B: the run changed the weapons of the event, and possibly its code.
    for op in plan.ops:
        if op.get("op") == "set_event_weapons":
            text = weapons_message(target, op, event)
            print(text)
            if notifier is not None:
                notifier.warning(text)
    # Q13, Q21 B: a weapon of the event absent from the source is an error, also
    # during the event; the run took each listing that the source gave.
    _send_absent_error(event, plan, notifier)
    # D4 B: the rows that a reader dropped are one error for the admin.
    _send_dropped_rows_error(event_code, plan, notifier)
    # ADR-129 R18: a new fencer whose birth year no data gives is one error.
    _send_birth_year_errors(event_code, plan, notifier)
    # ADR-129 §3: each new fencer and each fuzzy link, by name, to Telegram.
    _send_identity_changes(event_code, plan, db, notifier, target)
    # S2 A: an event of an ended season was completed although something would
    # have kept it open; the warning names listings and dates, never a fencer.
    for warning in plan.listings.get("lifecycle_warnings") or []:
        text = f"{event_code} on {target}: {warning}."
        print(text)
        if notifier is not None:
            notifier.warning(text)
    held = db.event_result_state(event_code).get("fingerprint")
    if held != reached:
        text = (
            f"{target} holds {str(held)[:12]} for {event_code} after run {run.run_id}, "
            f"not the {str(reached)[:12]} its apply reached: something else wrote the event."
        )
        print(text)
        if notifier is not None:
            notifier.error(text)

    # 8) After the commit: the drain, the gate, the report, the joining check.
    drained = drain(db)
    gate = gate_for(
        event_code,
        environment,
        **({"prod_code": prod_code} if prod_code != event_code else {}),
    )
    counts = Counter(f.kind for f in gate.findings if f.blocking)
    summary = ", ".join(f"{n} {kind}" for kind, n in counts.items())
    print(f"gate: {'passed' if gate.passed else 'BLOCKED'}" + (f" ({summary})" if summary else ""))
    ingest_cli._github_output(gate="passed" if gate.passed else "blocked")
    # ADR-129 release 3 (R10): the new fencers of a blocked run wait for the admin.
    waiting = waiting_fencers_text(target, event_code, plan.ops, gate_passed=gate.passed)
    if waiting is not None and notifier is not None:
        notifier.warning(waiting)

    current = db.find_event_by_code(event_code) or event
    sources = next(
        (op["sources"] for op in plan.ops if op.get("op") == "set_event_ingest_sources"), None
    )
    post = ingest_cli._fire_staging_report(
        current,
        plan.contexts,
        db,
        schedule_skips=read.skipped,
        source_decisions=sources,
        notifier=notifier,
        md_target=md_target,
        linked_entries=result.get("linked"),
        participation=run.participation,
    )  # ADR-075
    if send_telegram:
        ingest_cli._send_staging_via_telegram(
            notifier,
            event_code,
            post,
            n_tournaments=len(plan.contexts),
            hint="" if gate.passed else None,
        )
    if not gate.passed and notifier is not None:
        notifier.error(
            "\n".join(
                [
                    f"⛔ The gate blocks promote of {event_code}: {target} holds run "
                    f"{run.run_id}, and PROD keeps what it holds.",
                    *gate.lines(),
                ]
            )
        )
    ingest_cli._after_event_run(current, db, notifier)

    if not gate.passed:
        blocked = GateBlocked(f"The gate blocks promote of {event_code}: {summary}")
        blocked.reported = notifier is not None
        raise blocked
    return Recorded(
        run.run_id,
        plan.status,
        reached,
        writes=result.get("writes"),
        contexts=plan.contexts,
        drained=drained,
        gate_passed=True,
    )
