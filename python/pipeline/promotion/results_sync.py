"""The hourly results sync (ADR-119 §4: D5–D9, D12, G7).

`results-sync.yml` runs a cycle every hour from 08:13 to 20:13 UTC, started by
the Telegram bot's hourly trigger, GitHub's morning cron line staying as a
backstop (G47 A); a scheduled cycle within 20 minutes of the last ends at its
select. The hourly cycles run only on a day whose morning cycle took an event:
that cycle writes its count on CERT, and the bot asks for it before each hourly
dispatch (FR-186). Its select
takes the active-season events on the route whose window is open (the first
day to the day after the end date in Warsaw, by the moment the cron was due),
neither COMPLETED nor CANCELLED, with a results link on CERT or on PROD (the
link is the switch, G7), and not paused (D8). Each one, one at a time in the
cert-write lane, is:

  1. compared: the schedule and every final listing, read as the ingest reads
     them and hashed as the run record hashes them, against the latest
     FINISHED CERT run and PROD's fingerprint: nothing to do, promote only, or
     changed;
  2. when changed, refreshed from PROD, ingested on CERT and promoted to PROD
     (ingest-event.yml and promote.yml, called);
  3. reported in one line (§04.6), and paused on any failure.

This module holds the pure parts: the window, the select, the compare, the
lines and the pause rules. A pause reason never names a fencer: it is shown in
the morning line and the Actions log, and the refusal itself stays on the run
row and in Telegram (D12).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from python.pipeline.organizers import INTERNATIONAL, ROSTER, route_of
from python.pipeline.promotion import lifecycle
from python.supabase_token import supabase_access_token

CLOSED = ("COMPLETED", "CANCELLED")
NO_LINK = "no results link on CERT or PROD; set it in Admin, then sync again"

# The thirteen cycles, as two slots (G28 A, G47 A). MORNING is the one cron
# line of results-sync.yml (FR-186): GitHub names the line that fired, so a
# morning run it starts late is still the morning cycle. HOURLY is the slot of
# the bot's cycles in the UTC hours 09 to 20 (bot_slot).
MORNING = "13 8 * * *"
HOURLY = "13 9-20 * * *"

# A cycle's verdict, recorded on the event's row (tbl_results_sync_event).
UNCHANGED = "unchanged"
PROMOTED = "promoted"
NOTHING_FINAL = "nothing_final"
FAILED = "failed"
BLOCKED = "blocked"
REFUSED = "refused"
STOPPED = "stopped"
BUDGET = "budget"  # ADR-120: FTL's daily cap reached; nothing read, nothing paused
# ADR-124, D11 A: promote refused because the source changed after the CERT run.
# The first such refusal pauses nothing; the next cycle reads the event again.
SOURCE_CHANGED = "source_changed"
VERDICTS = (
    UNCHANGED,
    PROMOTED,
    NOTHING_FINAL,
    FAILED,
    BLOCKED,
    REFUSED,
    STOPPED,
    BUDGET,
    SOURCE_CHANGED,
)
# D8 A: the morning line names a PLANNED event with a link for this many days
# after its end date, from the second day on (the first is in window).
NO_RESULT_DAYS = range(2, 8)

# An event read only from FencingTimeLive follows the cycles of every other
# event (FR-186, Q6 A of 4 Dec 2026; the four FTL hours of ADR-120 §3 are gone).
# Its compare stays the schedule alone (schedule_only), and the cap stays.
# ADR-120 §1: from this share of the day's cap, a sent line carries the count.
FTL_WARN_SHARE = 0.8


# ---------------------------------------------------------------- the window


def _days(row: Mapping[str, Any]) -> tuple[dt.date, dt.date]:
    """An event row's first and last day; no end date is a one-day event."""
    first = lifecycle.as_date(row["dt_start"])
    end = row.get("dt_end")
    return first, lifecycle.as_date(end) if end not in (None, "") else first


def in_window(row: Mapping[str, Any], day: dt.date, delay_hours: int = 0) -> bool:
    """The sync reads an event from its first day to the day after its end. An
    event whose links all have a delay (`delay_of`) starts one day later: its
    engine gives no final bracket on the day of the final (ADR-124, D2 A)."""
    first, last = _days(row)
    if delay_hours > 0:
        first += dt.timedelta(days=1)
    return first <= day <= last + dt.timedelta(days=1)


def _link_urls(code: str, row: Mapping[str, Any]) -> list[str]:
    """The results links that the route of the event reads (`has_link`)."""
    if route_of(code) == INTERNATIONAL:
        from python.pipeline.international_sources import event_sources

        return [s["url"] for s in event_sources(row)]
    url = (row.get("url_event") or "").strip()
    return [url] if url else []


def delay_engine(code: str, row: Mapping[str, Any]) -> Any | None:
    """The engine whose delay the sync waits for, when each link of the event is
    of an engine with a delay; None when one link has none, or the event has no
    link (ADR-124, D2 A)."""
    from python.pipeline.international_sources import ENGINES, engine_of

    engines = [ENGINES[engine_of(u)] for u in _link_urls(code, row)]
    if not engines or any(e.delay_hours == 0 for e in engines):
        return None
    return min(engines, key=lambda e: e.delay_hours)


def delay_of(code: str, row: Mapping[str, Any]) -> int:
    """The shortest delay of the links of the event, in hours: 0 when one link
    has no delay (ADR-124, D2 A)."""
    engine = delay_engine(code, row)
    return engine.delay_hours if engine is not None else 0


def delay_cause_text(engine: Any) -> str:
    """The cause of a delay, as the morning line and the cycle line give it."""
    return f"{engine.label} gives a result up to {engine.delay_hours} hours after the final."


def is_morning(cron: str | None) -> bool:
    """The day's first cycle, which sends the ☀ line (G28 A, G29 A)."""
    return (cron or "").strip() == MORNING


def _hours(cron: str) -> range:
    """The UTC hours of one of the two cron lines: `13 8 * * *` → 8, `13 9-20 * * *` → 9–20."""
    first, _, last = cron.split()[1].partition("-")
    return range(int(first), int(last or first) + 1)


def bot_slot(now: dt.datetime) -> str | None:
    """The cron line a cycle the Telegram bot starts stands for (G47 A): the
    UTC hour it runs in, so the 08 UTC hour is the morning cycle; outside the
    cycles' hours, none."""
    hour = now.astimezone(dt.UTC).hour
    return next((line for line in (MORNING, HOURLY) if hour in _hours(line)), None)


def due_moment(cron: str | None, now: dt.datetime) -> dt.datetime:
    """A scheduled run's due moment in Warsaw (GitHub starts them late); a
    manual run's clock."""
    if cron is None:
        return now.astimezone(lifecycle.WARSAW)
    from python.scrapers.pzsz_start_list_store import scheduled_moment

    return scheduled_moment(cron, now)


def due_day(cron: str | None, now: dt.datetime) -> dt.date:
    """The Warsaw date a cycle works on, by its due moment."""
    return due_moment(cron, now).date()


# ---------------------------------------------------------------- the select


def has_link(code: str, row: Mapping[str, Any]) -> bool:
    """A results link the event's route reads (G7): url_event, or for the
    international route any result slot or an EVF results id."""
    if route_of(code) == INTERNATIONAL:
        from python.pipeline.international_sources import event_sources

        return bool(event_sources(row))
    return bool((row.get("url_event") or "").strip())


def ftl_only(code: str, row: Mapping[str, Any]) -> bool:
    """Every source of the event is a FencingTimeLive schedule (ADR-120 §3):
    its `url_event` on the domestic and roster routes, every result slot on the
    international route (an EVF results id is not FTL)."""
    from python.pipeline.ingest_cli import is_ftl_schedule

    if route_of(code) == INTERNATIONAL:
        from python.pipeline.international_sources import event_sources

        urls = [s["url"] for s in event_sources(row)]
        return bool(urls) and all(is_ftl_schedule(u) for u in urls)
    return is_ftl_schedule((row.get("url_event") or "").strip())


def schedule_only(code: str, row: Mapping[str, Any]) -> bool:
    """The compare reads the schedule alone (ADR-120 §3): an FTL-only event,
    except a PZSz event, whose compare also hashes its start lists (G35 A)."""
    return route_of(code) != ROSTER and ftl_only(code, row)


@dataclass
class Selection:
    """What one cycle takes (`events`, the matrix) and what it does not."""

    events: list[str] = field(default_factory=list)
    paused: list[dict] = field(default_factory=list)
    no_link: list[str] = field(default_factory=list)
    resume: list[str] = field(default_factory=list)
    refused: str | None = None
    off: bool = False
    # ADR-124, D2 A: in window, but its engine gives no final bracket today
    # ({"code", "engine", "hours"}); the count of FR-186 omits it.
    delayed: list[dict] = field(default_factory=list)
    # D8 A: a PLANNED event with a link, 2 to 7 days after its end date
    # ({"code", "dt_end"}).
    no_result: list[dict] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.events)

    def matrix(self) -> str:
        """The cycle job's matrix: each event with the season end year
        ingest-event.yml needs."""
        return json.dumps(
            [{"event_code": c, "season_end_year": season_end_year(c)} for c in self.events]
        )


def season_end_year(code: str) -> int:
    """The season an event code names ends in its last year: PPW2-2026-2027 → 2027."""
    match = re.search(r"-(\d{4})$", code)
    if match is None:
        raise ValueError(f"not an event code with its season: {code!r}")
    return int(match.group(1))


def select(
    cert_rows: Iterable[Mapping[str, Any]],
    prod_rows: Mapping[str, Mapping[str, Any]],
    pauses: Mapping[str, Mapping[str, Any]],
    *,
    day: dt.date,
    code: str | None = None,
    scheduled: bool = True,
    switch: str | None = None,
) -> Selection:
    """The events of a cycle. `cert_rows` are CERT's active-season events on
    the route, `prod_rows` PROD's link columns by code, `pauses` the pause rows
    by code. A manual code is taken in or out of its window, and its pause is
    lifted first (`resume`); the switch `RESULTS_SYNC=off` ends a scheduled
    select only. An FTL-only event is taken as every other event (FR-186), from
    the day after its first day: its engine has a delay (ADR-124, D2 A). The
    select also lists a PLANNED event with a link that has no result 2 to 7
    days after its end date (D8 A)."""
    rows = {str(r["txt_code"]): r for r in cert_rows}

    def linked(c: str) -> bool:
        return has_link(c, rows[c]) or has_link(c, prod_rows.get(c) or {})

    def paused(c: str) -> bool:
        return bool((pauses.get(c) or {}).get("paused_at"))

    if code is not None:
        row = rows.get(code)
        if row is None:
            return Selection(refused=f"{code} is not an event of the active season on the route")
        if row.get("enum_status") in CLOSED:
            return Selection(refused=f"{code} is {row['enum_status']}: the sync does not take it")
        if not linked(code):
            return Selection(refused=f"{code}: {NO_LINK}")
        return Selection(events=[code], resume=[code] if paused(code) else [])
    if scheduled and (switch or "").strip().lower() == "off":
        return Selection(off=True)
    out = Selection()
    for c in sorted(rows):
        row = rows[c]
        if row.get("enum_status") in CLOSED or row.get("dt_start") in (None, ""):
            continue
        last = _days(row)[1]
        if (
            row.get("enum_status") == "PLANNED"
            and (day - last).days in NO_RESULT_DAYS
            and linked(c)
        ):
            out.no_result.append({"code": c, "dt_end": last.isoformat()})
        if not in_window(row, day):
            continue
        if not linked(c):
            out.no_link.append(c)
        elif paused(c):
            out.paused.append({"code": c, **pauses[c]})
        else:
            links = row if has_link(c, row) else prod_rows.get(c) or {}
            engine = delay_engine(c, links)
            if engine is not None and not in_window(row, day, engine.delay_hours):
                out.delayed.append({"code": c, "engine": engine.label, "hours": engine.delay_hours})
            else:
                out.events.append(c)
    return out


# ---------------------------------------------------------------- the compare


@dataclass(frozen=True)
class Comparison:
    """The compare step: `changed` (ingest), `promote_only` (PROD is behind
    the latest finished run), the run compared with, and the rounds whose
    content that run did not hold (name, rows)."""

    changed: bool
    promote_only: bool
    previous_run: int | None
    new: list[tuple[str, int]]


def _key(r: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(r.get("name")),
        str(r.get("uuid")),
        str(r.get("sha256") or ""),
        str(r.get("start_list_sha256") or ""),
    )


def _signature(listings: Mapping[str, Any]) -> tuple:
    """What a cycle compares: the schedule hash, every listing's hash with its
    start list's (§04.9), the result slots and the PZSz event. Not a round's
    verdict, which the commit decides."""
    return (
        (listings.get("schedule") or {}).get("sha256"),
        sorted(_key(r) for r in listings.get("rounds") or []),
        listings.get("sources"),
        listings.get("pzsz_event"),
    )


def new_rounds(
    listings: Mapping[str, Any], before: Mapping[str, Any] | None
) -> list[tuple[str, int]]:
    """The rounds whose content the earlier run did not hold, in read order."""
    held = {_key(r) for r in (before or {}).get("rounds") or []}
    return [
        (str(r["name"]), int(r.get("count") or 0))
        for r in listings.get("rounds") or []
        if r.get("sha256") and _key(r) not in held
    ]


def compare(
    read: Any, previous_run: Mapping[str, Any] | None, prod_fingerprint: str | None
) -> Comparison:
    """Step 1 of a cycle, pure: the read (ingest_cli.EventRead) hashed as the
    run record hashes it, against the latest FINISHED CERT run (`id`,
    `listings`, `result_fingerprint`) and the fingerprint PROD holds."""
    from python.pipeline.promotion.run_record import ListingLog

    log = ListingLog()
    log.add_read(read)
    now = json.loads(json.dumps(log.listings(), ensure_ascii=False, default=str))
    if previous_run is None:
        return Comparison(True, False, None, new_rounds(now, None))
    before = previous_run.get("listings") or {}
    run_id = int(previous_run["id"])
    if _signature(now) != _signature(before):
        return Comparison(True, False, run_id, new_rounds(now, before))
    current = prod_fingerprint == previous_run.get("result_fingerprint")
    return Comparison(False, not current, run_id, [])


def schedule_unchanged(
    code: str,
    row: Mapping[str, Any],
    previous_run: Mapping[str, Any],
    *,
    read_ftl: Callable[[str], tuple[list[dict], list[dict]]] | None = None,
    read_sources: Callable[..., tuple[list[dict], list[dict]]] | None = None,
) -> bool:
    """An FTL-only event's schedule is the one the latest finished CERT run
    read (ADR-120 §3): its links are the run's, and the schedule read now hashes
    as the run recorded it, exactly as the daily close checks it (`close.check`).
    One request per FTL schedule; a changed link is a change without a read."""
    from python.pipeline.promotion.run_record import schedule_sha256

    listings = previous_run.get("listings") or {}
    if route_of(code) == INTERNATIONAL:
        from python.pipeline.international_sources import event_sources, read_schedule

        urls = [s["url"] for s in event_sources(row)]
        if urls != [s["url"] for s in listings.get("sources") or []]:
            return False
        event = {
            "txt_code": code,
            "arr_weapons": row.get("arr_weapons"),
            "weapons_of_others": row.get("weapons_of_others"),  # Q14 A
        }
        kept, skipped = (read_sources or read_schedule)(urls, event=event)
    else:
        url = (row.get("url_event") or "").strip()
        if url != (previous_run.get("url_event") or "").strip():
            return False
        if read_ftl is None:
            from python.pipeline.promotion.close import read_ftl_schedule as read_ftl
        kept, skipped = read_ftl(url)
    kept, not_final = lifecycle.split_final(kept)
    now = schedule_sha256(kept, [*skipped, *not_final])
    return now == (listings.get("schedule") or {}).get("sha256")


# ---------------------------------------------------------------- the outcome


@dataclass(frozen=True)
class Cycle:
    """What one event's cycle did, as its outcome job reads it: the compare,
    the refresh report when the refresh ran, the CERT run row the cycle ended
    on (`id`, `status`, `error`, `listings`, `gate`, `promote`: the ledger),
    the promote job (`result`, `writes`), and an error that opened no run."""

    code: str
    moment: dt.datetime
    comparison: Comparison | None
    run_url: str | None = None
    run: Mapping[str, Any] | None = None
    refresh: str | None = None
    promote: Mapping[str, Any] | None = None
    error: str | None = None
    prod_holds_previous: bool = True
    # The weapons of the event (Q13 A): one of which the run read no listing is
    # named with the listings not final.
    weapons: frozenset[str] | None = None
    # The end date of the event, for the date of the error of a weapon absent
    # from the source (plan ftl-results-api-reader rev 9, 03.12).
    dt_end: dt.date | None = None
    # The last cycle of the event before this one ({"at", "verdict"}, read
    # before this cycle is recorded): it tells the first cycle after the safe
    # delay window (DELAY.13) and a second refusal of the kind source_changed
    # (D11 A). ADR-124.
    last_cycle: Mapping[str, Any] | None = None
    # The run of the compare's previous_run: an unchanged cycle reads its
    # weapons for the one error after the window (DELAY.13).
    previous: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class _Said:
    verdict: str
    line: str | None = None
    pause: str | None = None


def _refresh_stop(text: str | None) -> tuple[str, str, str | None] | None:
    """The refresh report's stop or refusal: its status, what it says (a
    stop's counts, a refusal's kind) and where its named lines are stored
    (G48 A), or None."""
    status = re.search(r"^status: (stopped_\w+|refused)$", text or "", re.M)
    if status is None:
        return None
    reason = re.search(r"^reason: (.+)$", text or "", re.M)
    counts_line = re.search(r"^counts: (\{.*\})$", text or "", re.M)
    counts = json.loads(counts_line.group(1)) if counts_line else {}
    stored = re.search(r"^stored: (staging-reports/\S+)$", text or "", re.M)
    return (
        status.group(1),
        reason.group(1) if reason else ", ".join(f"{n} {what}" for what, n in counts.items()),
        stored.group(1) if stored else None,
    )


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _not_final(run: Mapping[str, Any], weapons: Iterable[str] | None = None) -> list[str]:
    listings = run.get("listings") or {}
    skipped = (listings.get("schedule") or {}).get("skipped") or []
    names = [str(s.get("name")) for s in skipped if lifecycle.is_not_final(s.get("reason"))]
    return names + lifecycle.absent_names(listings, weapons)


def _not_final_part(run: Mapping[str, Any], weapons: Iterable[str] | None = None) -> str | None:
    """The listings not final, by name, as the cycle's line gives them (G44 A
    (3)): on the day after the end date they are what the close leaves out. A
    weapon of the event of which the run read no listing is one of them
    (`weapons`, plan ftl-results-api-reader rev 8, Q13 A)."""
    names = _not_final(run, weapons)
    if not names:
        return None
    return f"{_plural(len(names), 'listing')} not final: {', '.join(names)}"


def _error_type(error: str | None) -> str:
    return str(error or "").split(":", 1)[0].strip() or "error"


def refusal_reason(refusal: dict) -> str:
    """A recorded refusal as the pause reason says it: its kind, its listing and
    what it means, never a name (D12, G60 A). A run recorded before G60 has no
    summary; its kind's meaning stands in."""
    from python.pipeline.core.contract import REFUSAL_MEANING

    kind = refusal["kind"]
    head = ", ".join(str(x) for x in (kind, refusal.get("listing")) if x)
    said = refusal.get("public") or REFUSAL_MEANING.get(kind)
    return f"{head}: {said}" if said else head


def _paused(code: str, fix: str = "Fix it") -> str:
    return f"   PAUSED. {fix}, then send: sync {code}"


def _said(c: Cycle) -> _Said:
    """The verdict, the message and the pause of a cycle. A cycle that ingested
    a run in which a weapon of the event is absent from the source adds the
    error to its message, also during the event (plan ftl-results-api-reader
    rev 11, 03.12, Q21 B, the user, 29 Nov 2026: "send a Telegram error. let
    the admin look"). A cycle whose run gave the event a weapon and a new code
    names them before the error (Q22 A, 03.13): the ingest of the sync is
    quiet. A cycle whose run dropped rows of the source adds that error too
    (OPH.ROW.05, D4 B of the plan fixes-after-munich-trial), and so does a
    cycle whose run made a fencer with no birth year (ADR-129 R18). The lines
    change no verdict and no pause.

    ADR-124, D4 A: in the safe delay window of the engines that the run read,
    the error of an absent weapon waits, and the line says that the event waits
    for it (⏳)."""
    said = _said_of_the_run(c)
    if said.line is None:
        return said
    line = said.line
    if (change := _header_change(c)) is not None:
        line = f"{line}\n⚠ {change}"
    if (absent := _absent_error(c)) is not None:
        due, text = absent
        line = f"{line}\n{'❌' if due else '⏳'} {text}"
    if (error := _dropped_rows_error(c)) is not None:
        line = f"{line}\n❌ {error}"
    if (error := _birth_year_error(c)) is not None:
        line = f"{line}\n❌ {error}"
    return _Said(said.verdict, line, said.pause)


def _birth_year_error(c: Cycle) -> str | None:
    """The new fencers of the cycle's run whose birth year no data gives
    (ADR-129 R18), as a manual CERT ingest sends them."""
    from python.pipeline import international_admission

    cmp, run = c.comparison, c.run
    if cmp is None or not cmp.changed or run is None or run.get("status") != "FINISHED":
        return None
    return international_admission.birth_year_no_data_error(c.code, run.get("listings") or {})


def _dropped_rows_error(c: Cycle) -> str | None:
    """The rows that the reader of the cycle's run dropped, as a manual CERT
    ingest sends them."""
    from python.pipeline import source_consistency

    cmp, run = c.comparison, c.run
    if cmp is None or not cmp.changed or run is None or run.get("status") != "FINISHED":
        return None
    return source_consistency.dropped_rows_error(c.code, run.get("listings") or {})


def _header_change(c: Cycle) -> str | None:
    """The weapons change of the cycle's run, as a manual CERT ingest sends it."""
    from python.pipeline.promotion.cert_apply import change_text

    cmp, run = c.comparison, c.run
    if cmp is None or not cmp.changed or run is None or run.get("status") != "FINISHED":
        return None
    change = (run.get("listings") or {}).get("event_weapons")
    return change_text("CERT", change) if change else None


def _absent_error(c: Cycle) -> tuple[bool, str] | None:
    """(due, text): the error of the weapons absent from the source of the
    cycle's run, or, in the safe delay window, the text that the event waits for
    them (due False); None when the run read each weapon."""
    cmp, run = c.comparison, c.run
    if cmp is None or not cmp.changed or run is None or run.get("status") != "FINISHED":
        return None
    listings = run.get("listings") or {}
    absent = lifecycle.absent_weapons(listings, c.weapons)
    if not absent or c.dt_end is None:
        return None
    if not lifecycle.absent_error_due(listings, dt_end=c.dt_end, now=c.moment):
        return False, lifecycle.absent_wait_text(c.code, absent, listings=listings, dt_end=c.dt_end)
    return True, _weapon_error(c, listings, absent)


def _weapon_error(c: Cycle, listings: Mapping[str, Any], absent: list[str]) -> str:
    """The error of the weapons absent from the source, on the day of the cycle."""
    assert c.dt_end is not None
    today = c.moment.astimezone(lifecycle.WARSAW).date()
    status = lifecycle.event_status(listings, dt_end=c.dt_end, today=today, weapons=c.weapons)
    return lifecycle.weapon_absent_error(
        c.code,
        absent,
        dt_end=c.dt_end,
        today=today,
        completed=status.status == lifecycle.COMPLETED,
        ftl=lifecycle.reads_ftl(listings),
    )


def _error_after_window(c: Cycle) -> str | None:
    """DELAY.13: the error of the weapons absent from the run that CERT holds,
    once, in the first cycle after the safe delay window, when the compare is
    unchanged. The last cycle of the event before the end of the window, and
    this one after it, make this cycle the first. An engine with no delay sent
    the error with its changed cycle. Documented limit: an outcome job that is
    recorded late can miss it; the daily close of the next morning sends it."""
    run = c.previous
    if run is None or c.dt_end is None:
        return None
    listings = run.get("listings") or {}
    hours = lifecycle.delay_hours_read(listings)
    absent = lifecycle.absent_weapons(listings, c.weapons)
    if hours == 0 or not absent:
        return None
    end = lifecycle.delay_window_end(c.dt_end, hours)
    at = (c.last_cycle or {}).get("at")
    if c.moment < end or (at is not None and _ts(at) >= end):
        return None
    return _weapon_error(c, listings, absent)


def _said_of_the_run(c: Cycle) -> _Said:
    head = f"{c.code} · cycle {c.moment.astimezone(lifecycle.WARSAW):%H:%M}"
    stop = _refresh_stop(c.refresh)
    if stop is not None:
        status, said, stored = stop
        where = f"; its report: {stored}" if stored else ""
        if status == "refused":
            return _Said(
                FAILED,
                "\n".join(
                    [
                        f"❌ {head} · nothing written, CERT and PROD unchanged",
                        f"   the PROD→CERT refresh refused ({said}){where}",
                        _paused(c.code),
                    ]
                ),
                f"refresh refused: {said}",
            )
        detail = f"{status}; {said}" if said else status
        return _Said(
            STOPPED,
            "\n".join(
                [
                    f"⏸ {head} · nothing written",
                    f"   the PROD→CERT refresh needs the administrator ({detail}){where}",
                    _paused(c.code, "Apply the refresh"),
                ]
            ),
            f"refresh: {status}",
        )
    if (
        c.error is not None
        and c.run is None
        and _error_type(c.error) in ("FtlBudgetSpent", "FtlApiBudgetSpent")
    ):
        # ADR-120 §1: nothing was read or written, and nothing is paused: the
        # next day's allowance reads the event.
        detail = c.error.split(":", 1)[1].strip()
        return _Said(
            BUDGET,
            f"⏸ {head} · FTL's daily cap is reached: nothing was read or written\n   {detail}",
        )
    if c.error is not None and c.run is None:
        return _Said(
            FAILED,
            "\n".join(
                [
                    f"❌ {head} · nothing written, CERT and PROD unchanged",
                    f"   {c.error}",
                    _paused(c.code),
                ]
            ),
            f"read failed: {_error_type(c.error)}",
        )
    cmp = c.comparison
    if cmp is not None and not cmp.changed and not cmp.promote_only:
        error = _error_after_window(c)
        if error is None:
            return _Said(UNCHANGED)
        return _Said(UNCHANGED, f"❌ {head} · CERT run {cmp.previous_run}, unchanged\n{error}")
    run = c.run
    if cmp is None or run is None:
        return _Said(
            FAILED,
            "\n".join(
                [
                    f"❌ {head} · the cycle ended before a CERT run",
                    f"   {c.run_url}",
                    _paused(c.code),
                ]
            ),
            "no run",
        )

    prev = cmp.previous_run
    prod_part = f"PROD keeps run {prev}" if prev and c.prod_holds_previous else "PROD unchanged"
    run_head = f"{head} · CERT run {run['id']}"
    if run.get("status") == "FAILED":
        refusal = (run.get("listings") or {}).get("refusal")
        kind = _error_type(run.get("error"))
        if refusal:
            where = f" {refusal['listing']}" if refusal.get("listing") else ""
            detail = f"{kind} [{refusal['kind']}]{where}: {refusal.get('message')}"
            reason = refusal_reason(refusal)
        else:
            detail, reason = str(run.get("error")), kind
        cert_part = f"CERT unchanged (run {prev} stands)" if prev else "CERT unchanged"
        return _Said(
            FAILED,
            "\n".join(
                [
                    f"❌ {run_head} FAILED, {cert_part}, {prod_part}",
                    f"   {detail}",
                    _paused(c.code),
                ]
            ),
            reason,
        )

    rounds = (run.get("listings") or {}).get("rounds") or []
    gate = run.get("gate")
    if (
        gate is None
        and not cmp.promote_only
        and not any(r.get("status") == "committed" for r in rounds)
    ):
        cause = lifecycle.delay_cause(run.get("listings") or {})  # ADR-124, DELAY.17
        return _Said(
            NOTHING_FINAL,
            f"⏳ {run_head} · nothing final yet, nothing written · "
            f"{_not_final_part(run, c.weapons) or '0 listings not final'}"
            + (f"\n   {cause}" if cause else ""),
        )
    # A promote-only cycle replays the run whatever its stored gate said;
    # promote's own gate decides, and its refusal is on the ledger (S3).
    if not cmp.promote_only and (gate is None or not gate.get("passed")):
        findings = [f for f in (gate or {}).get("findings") or [] if f.get("kind") != "information"]
        counts = Counter(str(f.get("kind")) for f in findings)
        lines = [f"   [{f.get('kind')}] {f.get('check')}: {f.get('message')}" for f in findings]
        if gate is None:
            lines = [f"   the gate did not run: {c.run_url}"]
        return _Said(
            BLOCKED,
            "\n".join(
                [f"❌ {run_head} · the gate blocks promote, {prod_part}", *lines, _paused(c.code)]
            ),
            "gate: " + (", ".join(f"{n} {k}" for k, n in counts.items()) or "did not run"),
        )

    ledger = run.get("promote") or {}
    current = not ledger.get("ts") or _ts(ledger["ts"]) >= c.moment
    job = (c.promote or {}).get("result")
    if current and ledger.get("outcome") == "refused":
        # ADR-124, D11 A: a source that changed between the CERT run and
        # promote's read is no error of the data. The first time, the next
        # cycle reads the event again; a second time in a row, it pauses.
        if (
            ledger.get("kind") == SOURCE_CHANGED
            and (c.last_cycle or {}).get("verdict") != SOURCE_CHANGED
        ):
            return _Said(
                SOURCE_CHANGED,
                "\n".join(
                    [
                        f"⏳ {run_head} · promote to PROD refused, PROD unchanged",
                        f"   {ledger.get('reason')}",
                        "   The source changed after the CERT run: "
                        "the next cycle reads the event again.",
                    ]
                ),
            )
        return _Said(
            REFUSED,
            "\n".join(
                [
                    f"❌ {run_head} · promote to PROD refused, PROD unchanged",
                    f"   {ledger.get('reason')}",
                    _paused(c.code),
                ]
            ),
            "promote refused",
        )
    reached = current and ledger.get("outcome") in ("applied", "skipped")
    if job != "success" or not reached:
        what = (
            "promoted to PROD, then the promote job failed"
            if reached
            else "promote to PROD failed, PROD unchanged"
        )
        return _Said(
            FAILED,
            "\n".join(
                [
                    f"❌ {run_head} · {what}",
                    f"   the promote job failed: {c.run_url}",
                    _paused(c.code),
                ]
            ),
            "promote failed",
        )

    writes = (c.promote or {}).get("writes")
    if ledger.get("outcome") == "skipped":
        done = "PROD already holds it"
    elif writes is None:
        done = "promoted to PROD"
    else:
        done = f"promoted to PROD ({_plural(int(writes), 'write')})"
    parts = []
    if cmp.new:
        parts.append("new: " + ", ".join(f"{name} ({n})" for name, n in cmp.new))
    if waiting := _not_final_part(run, c.weapons):
        parts.append(waiting)
    parts.append(f"report: staging-reports/{c.code}/full.md")
    return _Said(PROMOTED, f"✅ {run_head} · {done}\n   " + " · ".join(parts))


def _ts(value: Any) -> dt.datetime:
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def cycle_line(cycle: Cycle) -> str | None:
    """The one Telegram line of a cycle (§04.6); None when nothing changed."""
    return _said(cycle).line


def verdict(cycle: Cycle) -> str:
    """The cycle's verdict, recorded on the event's row."""
    return _said(cycle).verdict


def pause_for(cycle: Cycle) -> tuple[str, str | None] | None:
    """The pause a failed cycle writes (D8): its reason, free of names, and the
    Actions run; None when the cycle did not fail."""
    said = _said(cycle)
    return None if said.pause is None else (said.pause, cycle.run_url)


# ---------------------------------------------------------------- the morning


def _since(paused_at: Any, moment: dt.datetime) -> str:
    at = _ts(paused_at).astimezone(lifecycle.WARSAW)
    today = moment.astimezone(lifecycle.WARSAW).date()
    if at.date() == today:
        return f"since {at:%H:%M}"
    if at.date() == today - dt.timedelta(days=1):
        return f"since yesterday {at:%H:%M}"
    return f"since {at.day} {at:%b} {at:%H:%M}"


def morning_line(moment: dt.datetime, selection: Selection) -> str:
    """The ☀ line: every event in window, syncing, paused, without a link, or
    taken from tomorrow for the delay of its engine (ADR-124, D2 A); then each
    PLANNED event with a link and no result after its end date (D8 A)."""
    from python.pipeline.international_sources import Engine

    head = f"☀ {moment.astimezone(lifecycle.WARSAW):%H:%M}"
    parts = [f"{c} (syncing)" for c in selection.events]
    parts += [
        f"{p['code']} (PAUSED {_since(p['paused_at'], moment)}: {p.get('paused_reason')})"
        for p in selection.paused
    ]
    parts += [f"{c} (no results link)" for c in selection.no_link]
    parts += [
        f"{d['code']} (from tomorrow: "
        f"{delay_cause_text(Engine('', d['engine'], False, d['hours']))})"
        for d in selection.delayed
    ]
    line = f"{head} · in window: " + " · ".join(parts) if parts else f"{head} · nothing in window"
    if selection.no_result:
        line += " · no result after the end date: " + " · ".join(
            f"{n['code']} (ended {n['dt_end']})" for n in selection.no_result
        )
    return line


# ---------------------------------------------------------------- the command line


def public_error(e: BaseException) -> str:
    """A failure that opened no run, as a step may hand it on: a step's
    environment is printed in its log (D12), so only the pipeline's own
    messages pass with their text; any other error passes as its type. A
    source the reader refused says what its kind means (G60 A)."""
    from python.pipeline.core.contract import REFUSAL_MEANING, SourceRefused
    from python.pipeline.promotion.cert_apply import GateUnavailable
    from python.scrapers.ftl_auth import FtlAuthError
    from python.scrapers.name_cells import SourceNotUnderstood
    from python.scrapers.pzsz_start_list_store import StoredStartListError

    kind = type(e).__name__
    if isinstance(e, SourceRefused):
        kind += f" ({REFUSAL_MEANING.get(e.kind, e.kind)})"
    elif not isinstance(
        e, (FtlAuthError, GateUnavailable, SourceNotUnderstood, StoredStartListError)
    ):
        return kind
    text = " ".join(str(e).split())
    return f"{kind}: {text}" if text else kind


class SyncSql:
    """CERT or PROD through a Management-API transport (refresh.Transport):
    the events, their links and pauses, the runs, and the sync's writes."""

    def __init__(self, transport: Any):
        self.transport = transport

    def _call(self, sql: str, **params: Any) -> Any:
        from python.pipeline.promotion.refresh import _literal as literal

        return self.transport.fetch_json(
            sql.replace("{p}", f"(SELECT {literal(params)} AS p) a") if params else sql
        )

    def events(self) -> list[dict]:
        return (
            self._call(
                "SELECT coalesce(jsonb_agg(jsonb_build_object('txt_code', e.txt_code, "
                "'enum_status', e.enum_status, 'dt_start', e.dt_start, 'dt_end', e.dt_end, "
                "'url_event', e.url_event, 'url_event_2', e.url_event_2, 'url_event_3', e.url_event_3, "
                "'url_event_4', e.url_event_4, 'url_event_5', e.url_event_5, "
                "'id_evf_event', e.id_evf_event) ORDER BY e.txt_code), '[]'::jsonb) AS j "
                "FROM tbl_event e JOIN tbl_season s ON s.id_season = e.id_season "
                f"WHERE s.bool_active AND e.txt_code ~ '{_route_regex()}'"
            )
            or []
        )

    def links(self) -> dict[str, dict]:
        return {e["txt_code"]: e for e in self.events()}

    def pauses(self) -> dict[str, dict]:
        return (
            self._call(
                "SELECT coalesce(jsonb_object_agg(txt_event_code, jsonb_build_object("
                "'paused_at', ts_paused_at, 'paused_reason', txt_paused_reason, "
                "'paused_by_run', url_paused_by_run)), '{}'::jsonb) AS j "
                "FROM tbl_results_sync_event WHERE ts_paused_at IS NOT NULL"
            )
            or {}
        )

    def resume(self, code: str) -> bool:
        return bool(
            self._call(
                "SELECT to_jsonb(fn_results_sync_resume(p->>'code')) AS j FROM {p}", code=code
            )
        )

    def pause(self, code: str, reason: str, run_url: str | None) -> None:
        self._call(
            "SELECT jsonb_build_object('paused', TRUE) AS j FROM {p}, "
            "LATERAL (SELECT fn_results_sync_pause(p->>'code', p->>'reason', p->>'run_url')) f",
            code=code,
            reason=reason,
            run_url=run_url,
        )

    def cycle(self, code: str, verdict: str) -> None:
        self._call(
            "SELECT jsonb_build_object('recorded', TRUE) AS j FROM {p}, "
            "LATERAL (SELECT fn_results_sync_cycle(p->>'code', p->>'verdict')) f",
            code=code,
            verdict=verdict,
        )

    def begin(self, trigger: str, morning: bool, day: dt.date) -> dict:
        """A scheduled cycle's start (G47 A): {"begun": true, "morning_line": …},
        or {"begun": false, "minutes": …} within 20 minutes of the last."""
        return (
            self._call(
                "SELECT fn_results_sync_begin(p->>'trigger', (p->>'morning')::boolean, "
                "(p->>'day')::date) AS j FROM {p}",
                trigger=trigger,
                morning=morning,
                day=day.isoformat(),
            )
            or {}
        )

    def last_cycle(self, code: str) -> dict | None:
        """The last cycle of the event: {"at", "verdict"}, or None (ADR-124)."""
        return self._call(
            "SELECT jsonb_build_object('at', ts_last_cycle_at, 'verdict', txt_last_verdict) AS j "
            "FROM tbl_results_sync_event, {p} WHERE txt_event_code = p->>'code' "
            "AND ts_last_cycle_at IS NOT NULL",
            code=code,
        )

    def morning_count(self, day: dt.date, count: int) -> None:
        """FR-186, ADR-124 D7 A: each scheduled cycle that began writes the count
        of the events it takes; the bot reads it before each hourly dispatch."""
        self._call(
            "SELECT to_jsonb(fn_results_sync_morning_count((p->>'day')::date, "
            "(p->>'count')::int)) AS j FROM {p}",
            day=day.isoformat(),
            count=count,
        )

    def latest_finished_run(self, code: str) -> dict | None:
        return self._call(
            "SELECT jsonb_build_object('id', id_ingest_run, 'url_event', url_event, "
            "'listings', jsonb_listings, "
            "'result_fingerprint', txt_result_fingerprint) AS j FROM tbl_ingest_run, {p} "
            "WHERE txt_event_code = p->>'code' AND txt_environment = 'cert' "
            "AND txt_status = 'FINISHED' ORDER BY id_ingest_run DESC LIMIT 1",
            code=code,
        )

    def event_end(self, code: str) -> str | None:
        """The end date of the event (else its start date), or None."""
        return self._call(
            "SELECT to_jsonb(COALESCE(dt_end, dt_start)::TEXT) AS j FROM tbl_event, {p} "
            "WHERE txt_code = p->>'code'",
            code=code,
        )

    def event_weapons(self, code: str) -> list[str] | None:
        """The weapons of the event (tbl_event.arr_weapons), or None."""
        return self._call(
            "SELECT to_jsonb(arr_weapons) AS j FROM tbl_event, {p} WHERE txt_code = p->>'code'",
            code=code,
        )

    def ftl_today(self, day: dt.date) -> dict | None:
        """The day's FTL count (ADR-120 §1): the requests and sign-ins of the
        old reader and the requests of the FTL_API reader, or None."""
        return self._call(
            "SELECT jsonb_build_object('used_requests', int_requests, "
            "'used_sign_ins', int_sign_ins, 'used_api_requests', int_api_requests) AS j "
            "FROM tbl_ftl_read_ledger, {p} "
            "WHERE dt_day = (p->>'day')::date",
            day=day.isoformat(),
        )

    def run(self, run_id: int) -> dict | None:
        return self.transport.fetch_json(
            "SELECT jsonb_build_object('id', id_ingest_run, 'status', txt_status, "
            "'error', txt_error, 'listings', jsonb_listings, 'gate', jsonb_gate, "
            "'promote', jsonb_promote, 'result_fingerprint', txt_result_fingerprint) AS j "
            f"FROM tbl_ingest_run WHERE id_ingest_run = {int(run_id)}"
        )

    def result_fingerprint(self, code: str) -> str | None:
        return self._call(
            "SELECT to_jsonb(fn_event_result_fingerprint(p->>'code')) AS j FROM {p}", code=code
        )


def _route_regex() -> str:
    from python.pipeline.organizers import route_code_regex

    return route_code_regex()


Send = Callable[[str], None]
Output = Callable[..., None]


def run_select(
    cert: Any,
    prod: Any,
    *,
    now: dt.datetime,
    cron: str | None,
    code: str | None = None,
    switch: str | None = None,
    dry_run: bool = False,
    by_bot: bool = False,
    send: Send,
    output: Output,
) -> int:
    """The select job: the matrix of this cycle's events, a manual code's pause
    lifted first, and the ☀ line on the morning cycle (G29 A). A cycle the
    Telegram bot starts (`by_bot`) is scheduled, its slot the UTC hour it runs
    in, its moment now (G47 A). A scheduled cycle records its start on CERT
    first, and ends here within 20 minutes of the last; the day's ☀ line goes
    to the first morning cycle only. Its log names events and reasons only."""
    if by_bot:
        cron = bot_slot(now)
        if cron is None:
            output(events="[]", count=0, moment=now.astimezone(lifecycle.WARSAW).isoformat())
            print(
                f"no cycle is due at {now.astimezone(dt.UTC):%H:%M} UTC: "
                "the cycles run in the UTC hours 08 to 20"
            )
            return 0
        moment = now.astimezone(lifecycle.WARSAW)
    else:
        moment = due_moment(cron, now)
    selection = select(
        cert.events(),
        prod.links(),
        cert.pauses(),
        day=moment.date(),
        code=code,
        scheduled=cron is not None,
        switch=switch,
    )
    morning = is_morning(cron)
    if cron is not None and not selection.off and not dry_run:
        begun = cert.begin("bot" if by_bot else "cron", morning, moment.date())
        if not begun.get("begun"):
            output(events="[]", count=0, moment=moment.isoformat())
            print(
                f"a scheduled cycle began {begun.get('minutes', 0)} minute(s) ago: "
                "this one ends here"
            )
            return 0
        morning = morning and bool(begun.get("morning_line"))
        # FR-186: the bot reads this count before each hourly dispatch. ADR-124
        # D7 A: each scheduled cycle writes it, so the hourly cycles stop once no
        # event is left to take (an event COMPLETED during the day).
        cert.morning_count(moment.date(), selection.count)
    output(events=selection.matrix(), count=selection.count, moment=moment.isoformat())
    if selection.off:
        print("RESULTS_SYNC=off: no scheduled cycle runs")
        return 0
    if selection.refused is not None:
        print(selection.refused)
        if not dry_run:
            send(selection.refused)
            output(reported="true")
        return 1
    for c in selection.resume:
        if dry_run:
            print(f"(dry run) would lift the pause of {c}")
        else:
            cert.resume(c)
            print(f"lifted the pause of {c}")
    print(f"{selection.count} event(s) to sync: {', '.join(selection.events) or 'none'}")
    if morning:
        line = morning_line(moment, selection)
        print(line)
        if not dry_run:
            send(line)
    return 0


def run_compare(
    code: str,
    *,
    read: Callable[[], Any],
    cert: Any,
    prod: Any,
    output: Output,
    event: Callable[[], Mapping[str, Any] | None] | None = None,
    unchanged: Callable[[str, Mapping[str, Any], Mapping[str, Any]], bool] | None = None,
) -> int:
    """The compare step (R3.3 A): it decides whether the cycle refreshes and
    ingests (`changed`) or only promotes (`promote_only`). It writes no
    result; its read stores only what the ingest's read stores (G35 A). An
    FTL-only event (`event`, its row) is compared by its schedule alone
    (`schedule_unchanged`, ADR-120 §3): the ingest reads its listings when the
    schedule changed."""
    how = ""
    try:
        previous = cert.latest_finished_run(code)
        fingerprint = prod.result_fingerprint(code)
        row = event() if event is not None else None
        if row is not None and schedule_only(code, row):
            how = "FTL schedule only"
            run_id = None if previous is None else int(previous["id"])
            same = previous is not None and (unchanged or schedule_unchanged)(code, row, previous)
            if same:
                assert previous is not None
                got = Comparison(
                    False, fingerprint != previous.get("result_fingerprint"), run_id, []
                )
            else:
                got = Comparison(True, False, run_id, [])
        else:
            got = compare(read(), previous, fingerprint)
    except Exception as e:
        error = public_error(e)
        output(changed="", promote_only="", previous_run="", new="[]", error=error)
        print(f"{code}: the read failed: {error}")
        return 1
    output(
        changed=str(got.changed).lower(),
        promote_only=str(got.promote_only).lower(),
        previous_run="" if got.previous_run is None else str(got.previous_run),
        new=json.dumps(got.new, ensure_ascii=False),
        error="",
    )
    what = "changed" if got.changed else "promote only" if got.promote_only else "nothing to do"
    rounds = f": new {', '.join(name for name, _ in got.new)}" if got.new else ""
    against = f"against CERT run {got.previous_run or 'none'}"
    print(f"{code}: {what} ({', '.join(x for x in (how, against) if x)}){rounds}")
    return 0


def run_outcome(
    code: str,
    *,
    cert: Any,
    prod: Any,
    moment: dt.datetime,
    comparison: Comparison | None,
    run_id: int | None,
    error: str | None,
    refresh: Mapping[str, str] | None,
    promote: Mapping[str, str] | None,
    run_url: str | None,
    send: Send,
    dry_run: bool = False,
) -> int:
    """The outcome job (R3.2 A): the cycle recorded on the event's row, the
    pause on any failure, and the one Telegram line. The log carries the
    verdict and the pause reason, never the line, which can name a fencer.
    A dry run says what the cycle would do and writes and sends nothing."""
    if dry_run:
        print(f"(dry run) {code}: {_would(comparison, error)}")
        return 0
    previous = cert.run(comparison.previous_run) if comparison and comparison.previous_run else None
    run = (
        cert.run(run_id) if run_id else previous if comparison and comparison.promote_only else None
    )
    if comparison is not None and comparison.changed and not comparison.new and run and previous:
        # An FTL schedule-only compare read no listing (ADR-120 §3): the new
        # listings are the ones this run holds and the previous one did not.
        comparison = replace(
            comparison,
            new=new_rounds(run.get("listings") or {}, previous.get("listings") or {}),
        )
    status = (refresh or {}).get("status")
    stored = (refresh or {}).get("stored")  # G48 A: where the named lines are
    reason = (refresh or {}).get("reason")  # a refusal's kind, which names no one
    refresh_text = (
        f"status: {status}\ncounts: {(refresh or {}).get('counts') or '{}'}"
        + (f"\nreason: {reason}" if reason else "")
        + (f"\nstored: {stored}" if stored else "")
        if status
        else None
    )
    writes = str((promote or {}).get("writes") or "").strip()
    from python.pipeline.source_identity import event_weapons

    weapons = event_weapons({"txt_code": code, "arr_weapons": cert.event_weapons(code)})
    # ADR-124: the last cycle before this one, read before this one is recorded.
    last_cycle = cert.last_cycle(code)
    cycle = Cycle(
        code,
        moment,
        comparison,
        run_url=run_url,
        run=run,
        refresh=refresh_text,
        promote={
            "result": (promote or {}).get("result"),
            "writes": int(writes) if writes.isdigit() else None,
        },
        error=error or None,
        weapons=frozenset(weapons) or None,
        dt_end=_end_of(cert, code),
        prod_holds_previous=previous is not None
        and prod.result_fingerprint(code) == previous.get("result_fingerprint"),
        last_cycle=last_cycle,
        previous=previous,
    )
    said = _said(cycle)
    told = f"{code}: {said.verdict}" + (f", paused: {said.pause}" if said.pause else "")
    cert.cycle(code, said.verdict)
    if said.pause is not None:
        cert.pause(code, said.pause, run_url)
    if said.line is not None:
        count = _ftl_count(cert, moment)
        send(f"{said.line} · {count}" if count else said.line)
    print(told)
    return 0


def _end_of(cert: Any, code: str) -> dt.date | None:
    """The end date of the event as CERT gives it (a date or ISO text, as
    `lifecycle.season_end` reads one), or None."""
    end = cert.event_end(code)
    if isinstance(end, dt.date):
        return end
    return lifecycle.as_date(end) if isinstance(end, str) and end else None


def _ftl_count(cert: Any, moment: dt.datetime) -> str | None:
    """The day's count of the reader in use once it reaches FTL_WARN_SHARE of its
    cap (ADR-120 §1), for the cycle's line; None below it, or when it cannot be
    read. The FTL_API reader has its own count and cap (plan
    ftl-results-api-reader rev 8, Q5 A)."""
    from python.scrapers import ftl_api, ftl_source
    from python.scrapers.ftl_auth import DAILY_REQUESTS, DAILY_SIGN_INS

    try:
        got = cert.ftl_today(moment.astimezone(lifecycle.WARSAW).date())
        api = ftl_source.configured_source() == ftl_source.FINAL_RESULTS_API
    except Exception:  # the count is a courtesy; the cycle's line goes out without it
        return None
    if api:
        used = int((got or {}).get("used_api_requests") or 0)
        if used < FTL_WARN_SHARE * ftl_api.DAILY_REQUESTS:
            return None
        return f"FTL API today: {used}/{ftl_api.DAILY_REQUESTS} requests"
    used = int((got or {}).get("used_requests") or 0)
    if used < FTL_WARN_SHARE * DAILY_REQUESTS:
        return None
    signs = int((got or {}).get("used_sign_ins") or 0)
    return f"FTL today: {used}/{DAILY_REQUESTS} requests, {signs}/{DAILY_SIGN_INS} sign-ins"


def _would(comparison: Comparison | None, error: str | None) -> str:
    """A dry run's outcome (G36 A): the cycle never refreshed, ingested or
    promoted, so there is no run to judge; it says what the cycle would do
    from the compare alone. A failed read is reported as a real cycle reports
    it, since the read is the same."""
    if comparison is None:
        return f"would fail and pause: read failed: {_error_type(error)}"
    if comparison.changed:
        would = "would refresh CERT, ingest, and promote once the run finishes and its gate passes"
        return f"{would}: {len(comparison.new)} new listing(s)" if comparison.new else would
    if comparison.promote_only:
        return f"would promote CERT run {comparison.previous_run} to PROD"
    return UNCHANGED


def _github_output(**values: Any) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def _read_for(code: str, season_end_year: int) -> Callable[[], Any]:
    """The compare's read: the event as the recorded ingest reads it, through
    the step's CERT connector, so it stores what that read stores: the first
    sighting of a bracket from an engine without a finished signal, which the
    60-minute rule counts from, and a PZSz start list it captured (G35 A,
    SYNC.CYCLE.08)."""

    def read() -> Any:
        from python.pipeline import ingest_cli
        from python.pipeline.db_connector import create_db_connector
        from python.pipeline.organizers import require_route

        require_route(code)
        db = create_db_connector()
        event = db.find_event_by_code(code)
        if event is None:
            raise ValueError(f"Event {code!r} not found in tbl_event.")
        url_event = event.get("url_event") or event.get("url_results")
        return ingest_cli.read_event(event, code, season_end_year, url_event, None, db=db)

    return read


def _event_for(code: str) -> Callable[[], Mapping[str, Any] | None]:
    """The event's CERT row, which tells the compare whether it is read from
    FTL alone and so compared by its schedule (ADR-120 §3), with the weapons of
    the events on the same result link (Q14 A)."""

    def event() -> Mapping[str, Any] | None:
        from python.pipeline.db_connector import create_db_connector
        from python.pipeline.international_sources import events_sharing_a_link, with_others

        db = create_db_connector()
        row = db.find_event_by_code(code)
        return None if row is None else with_others(row, events_sharing_a_link(db, row))

    return event


def main(argv: Iterable[str] | None = None) -> int:
    import argparse
    import sys

    from python.pipeline.notifications import TelegramNotifier
    from python.pipeline.promotion.refresh import CERT_REF, PROD_REF, ManagementTransport
    from python.pipeline.promotion.run_record import run_url

    ap = argparse.ArgumentParser(description="The hourly results sync (ADR-119 §4).")
    ap.add_argument("step", choices=("select", "compare", "outcome"))
    ap.add_argument("--code", default=None, help="one event (a manual sync, or the cycle's)")
    ap.add_argument("--season-end-year", type=int, default=None)
    ap.add_argument("--cron", default="", help="the cron line that fired; empty for a manual run")
    ap.add_argument("--moment", default="", help="the cycle's due moment (the select's output)")
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="select and compare only: no result, verdict or pause written, nothing sent",
    )
    ap.add_argument(
        "--scheduled",
        action="store_true",
        help="started by the Telegram bot's hourly trigger: a scheduled cycle (G47 A)",
    )
    args = ap.parse_args(list(argv) if argv is not None else None)
    if args.scheduled and args.code:
        ap.error("a scheduled cycle takes no event code")

    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required", file=sys.stderr)
        return 1
    writes_cert = args.step != "compare" and not args.dry_run
    cert = SyncSql(ManagementTransport(CERT_REF, token, read_only=not writes_cert))
    prod = SyncSql(ManagementTransport(PROD_REF, token, read_only=True))
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    code = args.code or None
    if args.step == "select":
        return run_select(
            cert,
            prod,
            now=dt.datetime.now(dt.UTC),
            cron=args.cron.strip() or None,
            code=code,
            switch=os.environ.get("RESULTS_SYNC"),
            dry_run=args.dry_run,
            by_bot=args.scheduled,
            send=notifier.send,
            output=_github_output,
        )
    if code is None or args.season_end_year is None:
        ap.error(f"{args.step} needs --code and --season-end-year")
    if args.step == "compare":
        return run_compare(
            code,
            read=_read_for(code, args.season_end_year),
            cert=cert,
            prod=prod,
            output=_github_output,
            event=_event_for(code),
        )
    env = os.environ
    changed = env.get("SYNC_CHANGED", "")
    comparison = (
        Comparison(
            changed == "true",
            env.get("SYNC_PROMOTE_ONLY") == "true",
            int(env["SYNC_PREVIOUS_RUN"]) if env.get("SYNC_PREVIOUS_RUN") else None,
            [(str(n), int(c)) for n, c in json.loads(env.get("SYNC_NEW") or "[]")],
        )
        if changed in ("true", "false")
        else None
    )
    run_id = env.get("SYNC_RUN_ID", "")
    return run_outcome(
        code,
        cert=cert,
        prod=prod,
        moment=dt.datetime.fromisoformat(args.moment) if args.moment else dt.datetime.now(dt.UTC),
        comparison=comparison,
        run_id=int(run_id) if run_id.isdigit() else None,
        error=env.get("SYNC_ERROR") or None,
        refresh={
            "status": env.get("SYNC_REFRESH_STATUS", ""),
            "counts": env.get("SYNC_REFRESH_COUNTS", ""),
            "stored": env.get("SYNC_REFRESH_REPORT", ""),
            "reason": env.get("SYNC_REFRESH_REASON", ""),
        },
        promote={
            "result": env.get("SYNC_PROMOTE_RESULT", ""),
            "writes": env.get("SYNC_PROMOTE_WRITES", ""),
        },
        run_url=run_url(),
        send=notifier.send,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
