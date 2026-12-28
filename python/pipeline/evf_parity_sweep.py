"""
The daily EVF parity check (ADR-053, amended 2026-10-25). It reads only.

For every EVF event at ENGINE_COMPUTED whose end date is within --max-age-days
(future events included) and that holds results on PROD:

  1. Pair it with the EVF event of EVF's results API (EvfApiClient, the client
     evf-sync reads with) dated from three days before its start to three days
     after its end: EVF dates a championship by its last day. When two or more
     fit, the ones sharing a weapon with the results PROD holds are kept (an
     épée and a sabre event on one day). None → nothing from EVF yet; still two
     or more → named and not compared.
  2. Compare every PROD result with EVF's row of the same weapon, gender,
     category, place and surname (Polish letters folded): the field size N and
     the points (python/tools/compare_evf_points.py, EVF.PTS.01). An EVF event
     is scored by EVF's rules (ADR-066 amendment), so both are equal when PROD
     holds what EVF published. A fencer EVF lists without a place (place 9999)
     is in EVF's N but not in ours, which counts placed fencers only; where that
     alone moves the points, it is named as EVF's count, not as a difference of
     ours.
  3. The second direction (ADR-130 §9): what EVF published and PROD does not
     hold. Each EVF competition with a row printed POL has a tournament on
     PROD, and each EVF row with the country POL and a place has a result on
     PROD. ADR-129 gives each such row a fencer, so such a row is a lost
     result. An EVF competition with no row printed POL is not stored by rule
     (a source bracket with no fencer of ours), so it is no difference. An
     event that is over, has no result on PROD and is published by EVF is
     compared too.
  4. Send one Telegram message per event with a difference, naming every
     difference, and one summary per run.

It promotes nothing and annotates nothing: results reach PROD only through
promote (ADR-113 §8). A run is red only when a read fails.

With --records, the daily workflow's way (FR-207), the check keeps one record file for
each event and stops for an event that matched or whose differences the admin accepted,
while PROD holds the same results. The comparison above is the same. The messages go to
--outbox, and --send sends them after the record files are on main. How it works:
doc/handbook/subsystems/evf_parity_sweep.html.

CLI::

    python -m python.pipeline.evf_parity_sweep [--max-age-days 60] [--evf-empty-stop-days 30]
    python -m python.pipeline.evf_parity_sweep --records DIR --outbox FILE [--max-age-days 21]
        [--accept EVENT [--difference FINGERPRINT] [--by LOGIN] | --reopen EVENT | --send]

Exit codes with --records: 0 good, 2 a damaged record file, 3 a failed read (the other
records are correct), 4 a message that Telegram refused.

Tests: python/tests/test_evf_parity_sweep.py (EVFCHK.01–18), test_evf_parity_record.py,
test_evf_parity_records.py and test_evf_parity_workflow.py (EVFCHK.19–61).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from python.pipeline.evf_parity_record import (
    CheckRecord,
    DamagedRecord,
    difference_fingerprint,
    prod_fingerprint,
    read_records,
    write_record,
)
from python.pipeline.promotion.lifecycle import warsaw_today
from python.scrapers.evf_results import EvfAccessBlocked
from python.tools.compare_evf_points import compare_with_evf

PAIRING_DAYS = 3  # EVF's date may fall three days either side of our event's dates
EVF_NO_PLACE = 9999  # EVF's place for a fencer it lists without one


@dataclass
class CheckCounters:
    checked: int = 0
    matched: int = 0
    differ: int = 0
    evf_unplaced: int = 0
    empty: int = 0
    no_results: int = 0
    ambiguous: int = 0
    errors: list[str] = field(default_factory=list)
    # The same failed reads for the public run log: the event and the error's type,
    # never its message, which can quote a row (EVFCHK.11, as LOG.PRIV.05).
    error_kinds: list[str] = field(default_factory=list)
    still_empty: list[str] = field(default_factory=list)
    ambiguous_lines: list[str] = field(default_factory=list)
    unplaced_lines: list[str] = field(default_factory=list)


def _to_date(s: Any) -> date | None:
    """Accept date / datetime / ISO string."""
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def pair_evf_event(
    our_start: date,
    evf_events: list[dict],
    *,
    our_end: date | None = None,
    weapons: set[str] | None = None,
) -> tuple[int | None, list[int] | None]:
    """The EVF event with individual results dated from three days before our
    start to three days after our end (EVF dates a championship by its last day):
    (its id, None); (None, None) when there is none; (None, the ids) when two or
    more remain once those sharing none of our weapons are set aside. Pure
    (EVFCHK.04, .08, .09)."""
    first, last = (
        our_start - timedelta(days=PAIRING_DAYS),
        (our_end or our_start) + timedelta(days=PAIRING_DAYS),
    )
    found = [
        e
        for e in evf_events
        if e.get("has_results")
        and not e.get("is_team")
        and (dated := _to_date(e.get("date"))) is not None
        and first <= dated <= last
    ]
    if len(found) > 1 and weapons:
        sharing = [e for e in found if set(e.get("weapons") or ()) & weapons]
        found = sharing or found
    ids = sorted(int(e["evf_id"]) for e in found)
    if len(ids) == 1:
        return ids[0], None
    if not ids:
        return None, None
    return None, ids


def _no_place(row: dict) -> bool:
    return row.get("p") is None or int(row["p"]) >= EVF_NO_PLACE


def _bracket(row: dict) -> tuple[str, str, str]:
    return (row["w"], row["g"], row["v"])


def _compare(
    ours: list[dict], evf_rows: list[dict]
) -> tuple[dict, dict[tuple[str, str, str], list[str]]]:
    """compare_with_evf, with EVF's fencers without a place set apart (EVFCHK.10).

    In a bracket where EVF lists a fencer without a place, EVF's N counts him and
    ours does not (placed fencers only), so EVF's N becomes its number of placed
    fencers there. A result whose N then agrees and whose points still differ
    differs by EVF's count alone: it leaves "mismatched" and its bracket is
    returned with the surnames EVF lists without a place."""
    unplaced: dict[tuple[str, str, str], list[str]] = {}
    for row in evf_rows:
        if _no_place(row):
            unplaced.setdefault(_bracket(row), []).append(str(row["surname"]))
    placed_n: dict[tuple[str, str, str], int] = {}
    for row in evf_rows:
        if not _no_place(row) and _bracket(row) in unplaced:
            placed_n[_bracket(row)] = placed_n.get(_bracket(row), 0) + 1
    evf_placed = [
        dict(row, n=placed_n[_bracket(row)]) if _bracket(row) in placed_n else row
        for row in evf_rows
        if not _no_place(row)
    ]
    out = compare_with_evf(ours, evf_placed)
    by_count = [
        m for m in out["mismatched"] if _bracket(m) in unplaced and int(m["n"]) == int(m["evf_n"])
    ]
    out["mismatched"] = [m for m in out["mismatched"] if m not in by_count]
    counted = {_bracket(m): unplaced[_bracket(m)] for m in by_count}
    return out, counted


def _is_pol(row: dict) -> bool:
    return str(row.get("country") or "").strip().upper() in ("POL", "PL")


def lost_on_prod(ours: list[dict], evf_rows: list[dict]) -> list[str]:
    """The second direction (ADR-130 §9): one line for each EVF competition
    with a row printed POL and no tournament on PROD, and one for each EVF row
    with the country POL and a place that has no result on PROD. Pure. Rows of
    EVF with no country give nothing."""
    from python.tools.compare_evf_points import _key

    held_brackets = {_bracket(r) for r in ours}
    held_rows = {_key(r) for r in ours}
    by_bracket: dict[tuple[str, str, str], list[dict]] = {}
    for row in evf_rows:
        if not _no_place(row):
            by_bracket.setdefault(_bracket(row), []).append(row)
    lines: list[str] = []
    for (w, g, v), rows in sorted(by_bracket.items()):
        polish = [r for r in rows if _is_pol(r)]
        if not polish:
            continue
        if (w, g, v) not in held_brackets:
            names = ", ".join(f"{r['surname']} place {r['p']}" for r in polish)
            lines.append(
                f"  EVF competition with no tournament on PROD: {v} {g} {w} "
                f"({len(rows)} fencers with a place, {len(polish)} rows with the country POL: "
                f"{names})"
            )
            continue
        lines.extend(
            f"  EVF row with the country POL and no result on PROD: "
            f"{r['surname']} {v} {g} {w} place {r['p']}"
            for r in polish
            if _key(r) not in held_rows
        )
    return lines


def _evf_count_lines(counted: dict[tuple[str, str, str], list[str]]) -> list[str]:
    return [
        f"  EVF counts an unplaced fencer: {', '.join(names)} in {v} {g} {w} is in EVF's N "
        "and not in ours (placed fencers only), so the points there differ by that alone"
        for (w, g, v), names in sorted(counted.items())
    ]


def _differences(
    code: str, ours: list[dict], out: dict, counted: dict, lost: list[str] | None = None
) -> str:
    if ours:
        lines = [f"{code}: {out['matched']} of {len(ours)} PROD results carry EVF's N and points"]
    else:
        lines = [f"PROD holds no result of {code}, and EVF published the event"]
    for m in out["mismatched"]:
        lines.append(
            f"  differs: {m['surname']} {m['v']} {m['g']} {m['w']} {m['p']}/{m['n']} "
            f"{m['pts']} — EVF {m['p']}/{m['evf_n']} {m['evf_pts']}"
        )
    for m in out["missing"]:
        lines.append(
            f"  not in EVF's results: {m['surname']} {m['v']} {m['g']} {m['w']} {m['p']}/{m['n']}"
        )
    lines.extend(_evf_count_lines(counted))
    lines.extend(lost or [])
    return "\n".join(lines)


def _summary(c: CheckCounters, stop_days: int) -> str:
    lines = [
        f"📊 EVF parity check (reads only): {c.checked} events; {c.matched} match EVF; "
        f"{c.differ} differ; {c.evf_unplaced} differ only because EVF counts an unplaced "
        f"fencer; {c.empty} with nothing from EVF yet; {c.no_results} without results on "
        f"PROD; {c.ambiguous} not paired; {len(c.errors)} could not be read."
    ]
    if c.still_empty:
        lines.append(f"Nothing from EVF {stop_days} days after the end: {', '.join(c.still_empty)}")
    lines.extend(c.unplaced_lines)
    lines.extend(c.ambiguous_lines)
    lines.extend(f"Read failed: {e}" for e in c.errors)
    return "\n".join(lines)


def run_check(
    *,
    db: Any,
    discover: Callable[[str, str], list[dict]],
    read_evf: Callable[[int], list[dict]],
    notifier: Any | None = None,
    max_age_days: int = 60,
    evf_empty_stop_days: int = 30,
    today: date | None = None,
) -> CheckCounters:
    """Compare each selected PROD event with EVF's published results; write nothing.

    Args:
        db: exposes evf_events_pending_parity(max_age_days) and
            evf_results_for_check(event_code) (rows w, g, v, n, p, surname, pts).
        discover: function(start, end) -> EVF events of the results API starting
            in that range (EvfApiClient.discover_season_events).
        read_evf: function(evf_id) -> EVF's rows w, g, v, n, p, surname, pts.
        notifier: has info() and warning(), or None.
        evf_empty_stop_days: an event this many days past its end with nothing
            from EVF is named in the summary.
    """
    c = CheckCounters()
    today = today or warsaw_today()
    held: list[tuple[dict, list[dict]]] = []
    for event in db.evf_events_pending_parity(max_age_days):
        c.checked += 1
        ours = db.evf_results_for_check(event["txt_code"])
        if ours:
            held.append((event, ours))
        else:
            c.no_results += 1
            # ADR-130 §9: an event that is over and has no result on PROD is
            # compared too, because EVF can hold what the ingest lost.
            ended = _to_date(event.get("dt_end")) or _to_date(event.get("dt_start"))
            if ended is not None and ended < today:
                held.append((event, []))

    evf_events: list[dict] = []
    if held:
        starts = [d for e, _ in held if (d := _to_date(e.get("dt_start"))) is not None]
        ends = [_to_date(e.get("dt_end")) or _to_date(e.get("dt_start")) for e, _ in held]
        window = timedelta(days=PAIRING_DAYS)
        try:
            evf_events = discover(
                str(min(starts) - window), str(max(d for d in ends if d is not None) + window)
            )
        except Exception as exc:  # noqa: BLE001 -- reported, every event counted as unread
            c.errors.extend(f"{e['txt_code']}: EVF events not listed ({exc})" for e, _ in held)
            c.error_kinds.extend(
                f"{e['txt_code']}: EVF events not listed ({type(exc).__name__})" for e, _ in held
            )
            held = []

    for event, ours in held:
        code = event["txt_code"]
        try:
            start = _to_date(event.get("dt_start"))
            end = _to_date(event.get("dt_end")) or start
            evf_id, ambiguous = (
                pair_evf_event(
                    start, evf_events, our_end=end, weapons={r["w"] for r in ours} or None
                )
                if start
                else (None, None)
            )
            if ambiguous:
                c.ambiguous += 1
                ids = " and ".join(str(i) for i in ambiguous)
                c.ambiguous_lines.append(
                    f"{code}: EVF events {ids} both fall within {PAIRING_DAYS} days of its dates "
                    "and share its weapons; not compared."
                )
                continue
            evf_rows = read_evf(evf_id) if evf_id is not None else []
            if not evf_rows:
                if ours:  # an event with no result on PROD is counted as such
                    c.empty += 1
                    if end is not None and (today - end).days >= evf_empty_stop_days:
                        c.still_empty.append(code)
                continue
            out, counted = _compare(ours, evf_rows)
            lost = lost_on_prod(ours, evf_rows)
            if not ours and not lost:
                continue  # no result on PROD, and EVF has no row printed POL
            if out["mismatched"] or out["missing"] or lost:
                c.differ += 1
                if notifier is not None:
                    notifier.warning(_differences(code, ours, out, counted, lost))
            elif counted:
                c.evf_unplaced += 1
                c.unplaced_lines.extend(f"{code}:{line[1:]}" for line in _evf_count_lines(counted))
            else:
                c.matched += 1
        except Exception as exc:  # noqa: BLE001 -- one event never stops another
            c.errors.append(f"{code}: {exc}")
            c.error_kinds.append(f"{code}: {type(exc).__name__}")

    if notifier is not None:
        notifier.info(_summary(c, evf_empty_stop_days))
    return c


# ---------------------------------------------------------------------------
# The check with records (FR-207): it stops for a settled event
# ---------------------------------------------------------------------------

RECORD_DAYS = 21  # how long an event stays in scope after its end or its opened date
SEND_ATTEMPTS = 3
MESSAGE_LIMIT = 4000  # under Telegram's 4096, counted as Telegram counts (UTF-16)

# Never 1: Python gives 1 for a crash, and a crashed run must not reach the commit step.
EXIT_DAMAGED_RECORD = 2
EXIT_FAILED_READ = 3
EXIT_NOT_SENT = 4


def _check_line(event: str, fingerprint: str | None = None) -> str:
    """The last line of every message about one event. The Telegram bot reads it from the
    message that the admin replied to (GAS.REPLY.01–06). Only a message that lists the
    differences carries their fingerprint, so `accept` never accepts an unread list."""
    return f"EVF check · {event}" + (f" · {fingerprint[:8]}" if fingerprint else "")


def _size(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _day(day: date | None, today: date) -> str:
    return "today" if day in (None, today) else f"on {day.day} {day:%b %Y}"


def _count(n: int) -> str:
    return f"{n} difference{'' if n == 1 else 's'}"


def _difference_message(record: CheckRecord, head: str, lines: list[str], today: date) -> str:
    """The list of differences, shortened where Telegram would cut the last lines off."""
    tail = [
        f"{_count(record.differences)}, first reported {_day(record.first_reported, today)}.",
        "To accept, reply to this message with: accept",
        _check_line(record.event, record.difference_fingerprint),
    ]
    shown = len(lines)
    while True:
        more = [f"  and {len(lines) - shown} more differences"] if shown < len(lines) else []
        text = "\n".join([f"⚠️ {head}", *lines[:shown], *more, *tail])
        if shown == 0 or _size(text) <= MESSAGE_LIMIT:
            return text
        shown -= 1


@dataclass
class _Run:
    """What one run of the record check prepares: messages first go to the outbox."""

    today: date
    messages: list[dict[str, str]] = field(default_factory=list)
    unread: dict[str, str] = field(default_factory=dict)  # event -> the error's type
    red: bool = False

    def tell(self, kind: str, event: str, text: str) -> None:
        self.messages.append({"kind": kind, "event": event, "text": text})

    def told(self, event: str) -> bool:
        return any(m["event"] == event for m in self.messages)


def _write_outbox(outbox: Path, messages: list[dict[str, str]]) -> None:
    outbox.write_text(json.dumps(messages, ensure_ascii=False), encoding="utf-8")


def _not_compared(record: CheckRecord, reason: str, fingerprint: str) -> None:
    record.outcome, record.reason = "not_compared", reason
    record.prod_fingerprint = fingerprint
    record.difference_fingerprint, record.differences = None, 0
    record.first_reported = record.settled_on = record.settled_by = None


def _compare_event(
    run: _Run,
    record: CheckRecord,
    event: dict,
    ours: list[dict],
    fingerprint: str,
    evf_events: list[dict],
    read_evf: Callable[[int], list[dict]],
) -> None:
    """Compare one open event and write what it found into its record. The PROD
    fingerprint is written here alone, after a good read: a failed read leaves the
    record as it was, and the next run compares the event."""
    code, today = record.event, run.today
    start = _to_date(event["dt_start"]) or today
    end = _to_date(event["dt_end"]) or start
    evf_id, ambiguous = pair_evf_event(
        start, evf_events, our_end=end, weapons={r["w"] for r in ours} or None
    )
    if ambiguous:
        reason = f"EVF events {' and '.join(str(i) for i in ambiguous)} both fit"
        if record.reason != reason or record.message_due == "two_events":
            run.tell(
                "two_events",
                code,
                f"⚠️ {code}: {reason} its dates and weapons, so the check compares neither.\n"
                + _check_line(code),
            )
        _not_compared(record, reason, fingerprint)
        record.evf_event = None
        return
    evf_rows = read_evf(evf_id) if evf_id is not None else []
    record.evf_event = evf_id
    if not evf_rows:
        _not_compared(record, "nothing from EVF yet", fingerprint)
        return

    out, counted = _compare(ours, evf_rows)
    lost = lost_on_prod(ours, evf_rows)
    if not ours and not lost:
        # Never a match: EVF can still add a row of a POL fencer (ADR-130 §9).
        _not_compared(record, "no result on PROD, no POL row at EVF", fingerprint)
        return
    head, *lines = _differences(code, ours, out, {}, lost).splitlines()
    if not lines:
        record.outcome, record.reason = "matched", None
        record.prod_fingerprint = fingerprint
        record.difference_fingerprint, record.differences = None, 0
        record.first_reported, record.settled_by = None, None
        record.settled_on = today
        text = [f"✅ {code}: {len(ours)} of {len(ours)} PROD results match EVF."]
        text += _evf_count_lines(counted)
        text += ["The check stops for this event.", _check_line(code)]
        run.tell("match", code, "\n".join(text))
        return

    found = difference_fingerprint(lines)
    same = found == record.difference_fingerprint
    record.reason, record.prod_fingerprint = None, fingerprint
    if same and record.outcome == "accepted":
        return
    if not same:
        record.difference_fingerprint, record.first_reported = found, today
        record.settled_on = record.settled_by = None
    record.differences = len(lines)
    record.outcome = "differs"
    if not same or record.message_due == "difference":
        run.tell("difference", code, _difference_message(record, head, lines, today))


def _read_and_compare(
    run: _Run,
    open_events: list[tuple[CheckRecord, dict, list[dict], str]],
    records: dict[str, CheckRecord],
    discover: Callable[[str, str], list[dict]],
    read_evf: Callable[[int], list[dict]],
) -> None:
    def failed(record: CheckRecord, exc: Exception, blocked_before: date | None) -> None:
        run.unread[record.event] = type(exc).__name__
        if isinstance(exc, EvfAccessBlocked):
            # The first blocked run is green: the next one does the comparison.
            run.red = run.red or blocked_before is not None
            record.read_blocked_on = run.today
        else:
            run.red = True

    starts = [_to_date(e["dt_start"]) or run.today for _, e, _, _ in open_events]
    ends = [_to_date(e["dt_end"]) or run.today for _, e, _, _ in open_events]
    window = timedelta(days=PAIRING_DAYS)
    try:
        evf_events = discover(str(min(starts) - window), str(max(ends) + window))
    except Exception as exc:  # noqa: BLE001 -- reported, every open event stays open
        for record, *_ in open_events:
            failed(record, exc, record.read_blocked_on)
        return
    before = {code: r.read_blocked_on for code, r in records.items()}
    for record in records.values():
        record.read_blocked_on = None
    for record, event, ours, fingerprint in open_events:
        try:
            _compare_event(run, record, event, ours, fingerprint, evf_events, read_evf)
        except Exception as exc:  # noqa: BLE001 -- one event never stops another
            failed(record, exc, before[record.event])


def _repeat_refused_messages(run: _Run, records: dict[str, CheckRecord], settled: set[str]) -> None:
    """A message that Telegram refused in the last run goes out now. The comparison has
    prepared it again where it could; else a short one gives the outcome."""
    for code, record in records.items():
        if record.message_due is None or code in run.unread:
            continue
        if not run.told(code) and not (record.message_due == "notice" and code in settled):
            more = (
                "\nFor the list of differences, reply to this message with: reopen"
                if record.outcome == "differs"
                else ""
            )
            run.tell(
                record.message_due,
                code,
                f"ℹ️ {code}: Telegram refused an earlier message about this event. "  # noqa: RUF001
                f"Its outcome is {record.outcome}.{more}\n{_check_line(code)}",
            )
        record.message_due = None


def _seasons_that_are_over(
    folder: Path, seasons: list[str], active: str | None, in_scope: set[str]
) -> list[Path]:
    """The season folders to delete: another season is active and no event is in scope."""
    over: list[Path] = []
    for path in sorted(p for p in folder.iterdir() if p.is_dir()):
        if path.name not in seasons:
            print(f"{path.name} is not the code of a season on PROD: the folder stays")
        elif active is not None and path.name != active and path.name not in in_scope:
            over.append(path)
    return over


def run_record_check(
    *,
    db: Any,
    discover: Callable[[str, str], list[dict]],
    read_evf: Callable[[int], list[dict]],
    folder: Path,
    outbox: Path,
    max_age_days: int = RECORD_DAYS,
    today: date | None = None,
) -> int:
    """One daily run with records (FR-207). It writes the record folder and the outbox,
    and nothing on PROD; send_outbox sends the messages once the files are on main.

    Args:
        db: exposes evf_events_for_check(), seasons_for_check() and
            evf_results_for_check(event_code); all of them read.
        discover, read_evf: as in run_check.
    """
    today = today or warsaw_today()
    scope = timedelta(days=max_age_days)
    try:
        records = read_records(folder)
    except DamagedRecord as exc:
        print(f"Damaged file, nothing is compared or written: {exc}")
        return EXIT_DAMAGED_RECORD
    before = {code: replace(record) for code, record in records.items()}
    run = _Run(today)

    held: list[tuple[CheckRecord, dict, list[dict], str, date]] = []
    for event in db.evf_events_for_check():
        code = event["txt_code"]
        start = _to_date(event["dt_start"])
        end = _to_date(event["dt_end"]) or start
        if start is None or end is None or start > today:
            continue
        record = records.get(code)
        if record is None:
            if end + scope < today:
                continue
            record = records[code] = CheckRecord(code, event["season"], opened_on=today)
        ours = db.evf_results_for_check(code)
        fingerprint = prod_fingerprint(ours)
        if record.prod_fingerprint not in (None, fingerprint):
            # New results open the event again, whatever its outcome and its age.
            record.opened_on, record.notice_on = today, None
        held.append((record, event, ours, fingerprint, max(end, record.opened_on) + scope))

    in_scope = [h for h in held if today <= h[4]]
    open_events: list[tuple[CheckRecord, dict, list[dict], str]] = []
    for record, event, ours, fingerprint, _ in in_scope:
        ended = (_to_date(event["dt_end"]) or today) < today
        if record.settled(fingerprint):
            continue
        if ours or ended:
            open_events.append((record, event, ours, fingerprint))
        else:
            _not_compared(record, "no result on PROD yet", fingerprint)
    if open_events:
        _read_and_compare(run, open_events, records, discover, read_evf)

    settled = {r.event for r, _, _, fingerprint, _ in held if r.settled(fingerprint)}
    for record, _, _, _, last_day in held:
        code = record.event
        if code in settled or code in run.unread or today < last_day:
            continue
        if record.notice_on is None or record.message_due == "notice":
            record.notice_on = today
            why = f" ({record.reason})" if record.reason else ""
            run.tell(
                "notice",
                code,
                f"⚠️ {code}: the check of this event ends, and the event is not settled. "
                f"Its outcome is {record.outcome}{why}.\n{_check_line(code)}",
            )
    _repeat_refused_messages(run, records, settled)

    over: list[Path] = []
    try:
        seasons, active = db.seasons_for_check()
        over = _seasons_that_are_over(folder, seasons, active, {h[0].season for h in in_scope})
    except Exception as exc:  # noqa: BLE001 -- no folder goes without a known active season
        run.unread["the seasons"] = type(exc).__name__
        run.red = True

    gone = {path.name for path in over}
    for code, record in records.items():
        if record.season not in gone and record != before.get(code):
            write_record(folder, record)
    for path in over:
        for file in path.glob("*.json"):
            file.unlink()
        if not any(path.iterdir()):
            path.rmdir()
        print(f"The season {path.name} is over: its check records are deleted")
    _write_outbox(outbox, run.messages)

    # The public run log: event codes, outcomes and the types of errors, never a row.
    for name, kind in run.unread.items():
        print(f"Read failed: {name}: {kind}")
    for record, _, _, _, _ in in_scope:
        state = "settled" if record.event in settled else "open"
        print(f"{record.event} {record.outcome} ({state})")
    print(
        f"in_scope={len(in_scope)} compared={len(open_events) - sum(o[0].event in run.unread for o in open_events)} "
        f"settled={sum(h[0].event in settled for h in in_scope)} messages={len(run.messages)} "
        f"unread={len(run.unread)}"
    )
    return EXIT_FAILED_READ if run.red else 0


def _records_for_command(folder: Path) -> dict[str, CheckRecord] | None:
    try:
        return read_records(folder)
    except DamagedRecord as exc:
        print(f"Damaged file, nothing is written: {exc}")
        return None


def accept_event(
    event: str, difference: str, *, folder: Path, outbox: Path, by: str, today: date | None = None
) -> int:
    """The admin accepts the differences of one event. It reads the record alone: no
    PROD, no EVF. ``difference`` is the fingerprint of the message that the admin
    replied to; with none, the difference of the record is accepted."""
    today = today or warsaw_today()
    records = _records_for_command(folder)
    if records is None:
        return EXIT_DAMAGED_RECORD
    record = records.get(event)
    refusal = None
    if record is None:
        refusal = "the event has no check record."
    elif record.outcome != "differs":
        refusal = f"the outcome of the event is {record.outcome}, so there is nothing to accept."
    elif not (record.difference_fingerprint or "").startswith(difference):
        refusal = (
            "the differences changed after that message. "
            "Reply to the newest message with the differences of this event."
        )
    if record is None or refusal:
        print(f"{event}: not accepted")
        text, kind = f"⚠️ {event}: not accepted, {refusal}", "refused"
    else:
        first = _day(record.first_reported, today)
        record.outcome, record.settled_on, record.settled_by = "accepted", today, by or None
        record.message_due = None
        write_record(folder, record)
        print(f"{event}: accepted")
        kind = "accepted"
        text = (
            f"✅ {event}: {_count(record.differences)} accepted, first reported {first}.\n"
            "The check stops for this event."
        )
    _write_outbox(outbox, [{"kind": kind, "event": event, "text": f"{text}\n{_check_line(event)}"}])
    return 0


def reopen_event(event: str, *, folder: Path, outbox: Path, today: date | None = None) -> int:
    """The next daily run compares the event again, whatever its outcome and its age."""
    today = today or warsaw_today()
    records = _records_for_command(folder)
    if records is None:
        return EXIT_DAMAGED_RECORD
    record = records.get(event)
    if record is None:
        print(f"{event}: not reopened")
        kind, text = "refused", f"⚠️ {event}: not reopened, the event has no check record."
    else:
        write_record(
            folder,
            CheckRecord(record.event, record.season, opened_on=today, reason="reopened"),
        )
        print(f"{event}: reopened")
        kind = "reopened"
        text = f"ℹ️ {event}: reopened. The next daily run compares it again."  # noqa: RUF001
    _write_outbox(outbox, [{"kind": kind, "event": event, "text": f"{text}\n{_check_line(event)}"}])
    return 0


def send_outbox(
    outbox: Path, folder: Path, send: Callable[[str], bool], *, pause: float = 5.0
) -> int:
    """Send the prepared messages, once their records are on main. A message that
    Telegram refuses SEND_ATTEMPTS times is due in the next run: its record says so."""
    messages = json.loads(outbox.read_text(encoding="utf-8"))
    refused = 0
    for message in messages:
        for attempt in range(SEND_ATTEMPTS):
            if attempt:
                time.sleep(pause)
            if send(message["text"]):
                break
        else:
            refused += 1
            record = read_records(folder).get(message["event"])
            if record is not None:
                record.message_due = message["kind"]
                write_record(folder, record)
    print(f"messages sent={len(messages) - refused} refused={refused}")
    return EXIT_NOT_SENT if refused else 0


# ---------------------------------------------------------------------------
# CLI entry
# ---------------------------------------------------------------------------


def _discover(start: str, end: str) -> list[dict]:
    from python.scrapers.evf_results import EvfApiClient

    client = EvfApiClient()
    client.connect()
    try:
        return client.discover_season_events(start, end)
    finally:
        client.close()


def _main_with_records(args: argparse.Namespace) -> int:
    from python.pipeline.db_connector import create_db_connector
    from python.telegram import send_message
    from python.tools.compare_evf_points import read_evf

    if args.accept:
        return accept_event(
            args.accept, args.difference, folder=args.records, outbox=args.outbox, by=args.by
        )
    if args.reopen:
        return reopen_event(args.reopen, folder=args.records, outbox=args.outbox)
    if args.send:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        chat = os.environ.get("TELEGRAM_CHAT_ID", "")
        return send_outbox(
            args.outbox, args.records, lambda text: send_message(token, chat, text, parse_mode=None)
        )
    return run_record_check(
        db=create_db_connector(),
        discover=_discover,
        read_evf=read_evf,
        folder=args.records,
        outbox=args.outbox,
        max_age_days=RECORD_DAYS if args.max_age_days is None else args.max_age_days,
    )


def main() -> int:
    from python.pipeline.db_connector import create_db_connector
    from python.pipeline.notifications import TelegramNotifier
    from python.tools.compare_evf_points import read_evf

    parser = argparse.ArgumentParser(description="Daily EVF parity check (ADR-053); reads only")
    parser.add_argument("--max-age-days", type=int, help="60, or 21 with --records")
    parser.add_argument("--evf-empty-stop-days", type=int, default=30)
    parser.add_argument("--records", type=Path, help="the folder of the check records")
    parser.add_argument("--outbox", type=Path, help="the file of the prepared messages")
    parser.add_argument("--accept", metavar="EVENT", help="accept the differences of an event")
    parser.add_argument("--difference", default="", help="the fingerprint of the message")
    parser.add_argument("--by", default="", help="the GitHub login that accepts")
    parser.add_argument("--reopen", metavar="EVENT", help="compare an event again")
    parser.add_argument("--send", action="store_true", help="send the prepared messages")
    args = parser.parse_args()
    if args.records is not None:
        if args.outbox is None:
            parser.error("--records needs --outbox")
        return _main_with_records(args)

    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"),
        os.environ.get("TELEGRAM_CHAT_ID"),
    )
    c = run_check(
        db=create_db_connector(),
        discover=_discover,
        read_evf=read_evf,
        notifier=notifier,
        max_age_days=60 if args.max_age_days is None else args.max_age_days,
        evf_empty_stop_days=args.evf_empty_stop_days,
    )
    # A failed read used to reach Telegram only, so the run log said "errors=1" and
    # nothing more (EVFCHK.11; mailbox errors plan 2026-11-28, E4). The public log
    # names the event and the error's type; Telegram keeps the whole text.
    for kind in c.error_kinds:
        print(f"Read failed: {kind}")
    print(
        f"checked={c.checked} matched={c.matched} differ={c.differ} empty={c.empty} "
        f"no_results={c.no_results} ambiguous={c.ambiguous} errors={len(c.errors)}"
    )
    return 1 if c.errors else 0


if __name__ == "__main__":
    sys.exit(main())
