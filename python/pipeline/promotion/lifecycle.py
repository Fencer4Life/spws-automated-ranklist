"""The event lifecycle rule (ADR-108 §7, build step 11).

A listing is final only when its FTL schedule row says Finished. A domestic
ingestion skips a listing that is not final and lists it under the schedule's
skips, so the run record, promote's source check and the admin accordion all
show it. An event is COMPLETED once every listing is final and read, no listing
is dated after the end date, and today in Warsaw is later than the end date;
otherwise it is IN_PROGRESS. Organisers sometimes add a tournament the next day,
which is why the end date matters.

The same rule runs on CERT (the ingestion), in promote's plan (the status its
apply sets on PROD) and in the daily close (`promotion/close.py`).

The weapons of the event in the Event database table are the expectation
(plan ftl-results-api-reader rev 8, 03.7, Q13 A, issue I76): the FTL_API reader
cannot see a listing that is not final, so a weapon of the event of which the run
read no listing acts as a listing that is not final. It holds the event through
the day after the end date; then the event completes, and the close names it.

An event whose season has ended is never left open by a run (the user's rule of
4 Nov 2026, S2 A on doc/plans/past-season-close-when-2026-11-04.html): what
would have kept it IN_PROGRESS becomes a warning, and it is COMPLETED. The daily
close looks for open events of a past season only on the three mornings after
a season ends (S1 A, `past_season_window`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")
# Every reason a bracket is skipped as not yet final starts "not final", whatever
# the engine (ADR-119 §1), and keeps the event IN_PROGRESS. FTL's text is the
# one recorded runs hash their schedules with, so it never changes.
NOT_FINAL_PREFIX = "not final"
NOT_FINAL = "not final (its schedule row does not say Finished)"
SEEN_ONCE = "not final (no finished signal; its content is not yet 60 minutes old)"
# A weapon of the event of which the run read no listing: the weapon is
# absent from the source (Q13 A). The user, 29 Nov 2026: "this is an error
# state for us" (plan ftl-results-api-reader rev 9, 03.12).
WEAPON_ABSENT = "the weapon {} (absent from the source)"
ABSENT_ERROR = (
    "{code}: the source gives no listing of {weapon}, a weapon of the event. "
    "A person at the event possibly did not mark its tournaments finished."
)
# The second sentence of ABSENT_ERROR is true for FencingTimeLive only: its
# Final Results API gives a listing only with the status Finished. A run that
# read a different results engine gets one sentence (plan
# fixes-after-munich-trial-staging-report-ophardt-reader-tools-2026-12-05, D6 A).
ABSENT_ERROR_OTHER_ENGINE = (
    "{code}: the source gives no source bracket of {weapon}, a weapon of the event."
)
IN_PROGRESS = "IN_PROGRESS"
COMPLETED = "COMPLETED"
# S1 A: the daily close looks at a season on the three mornings after its end date.
PAST_SEASON_DAYS = 3


def is_not_final(reason: object) -> bool:
    """True for a skip that waits for the bracket to finish, from any engine."""
    return str(reason or "").startswith(NOT_FINAL_PREFIX)


def not_final_at(engine: str, state: object) -> str:
    """The skip reason for a bracket the engine itself shows unfinished."""
    return f"{NOT_FINAL_PREFIX} ({engine} shows it {state})"


def warsaw_today(now: dt.datetime | None = None) -> dt.date:
    """Today's date in Warsaw."""
    return (now or dt.datetime.now(dt.UTC)).astimezone(WARSAW).date()


def past_season_window(today: dt.date) -> tuple[dt.date, dt.date]:
    """The season end dates the daily close looks at today: one to three days
    ago (S1 A), so a season is looked at on the three mornings after it ends."""
    return today - dt.timedelta(days=PAST_SEASON_DAYS), today - dt.timedelta(days=1)


def split_final(kept: Iterable[Mapping[str, Any]]) -> tuple[list[dict], list[dict]]:
    """The final listings, and a schedule skip for each one that is not. A
    listing without the mark counts as not final."""
    final: list[dict] = []
    skips: list[dict] = []
    for k in kept:
        if k.get("finished") is True:
            final.append(dict(k))
        else:
            skips.append({**k, "reason": NOT_FINAL})
    return final, skips


def absent_weapons(listings: Mapping[str, Any], weapons: Iterable[Any] | None) -> list[str]:
    """Each weapon of the event (`weapons`: tbl_event.arr_weapons, else the
    letters of a PEW code) of which the run read no listing: the weapon is
    absent from the source. A listing read with no fencer of ours (dropped) or
    skipped by the keep-rule shows that the source has the weapon; a listing
    whose name was not understood does not."""
    read = {
        str(r.get("weapon") or "").upper()
        for r in listings.get("rounds") or []
        if r.get("status") != "unparseable"
    }
    expected = sorted({str(w).upper() for w in weapons or [] if w})
    return [w for w in expected if w not in read]


def absent_names(listings: Mapping[str, Any], weapons: Iterable[Any] | None) -> list[str]:
    """Each weapon absent from the source, as the name of a listing that is not
    final (Q13 A)."""
    return [WEAPON_ABSENT.format(w) for w in absent_weapons(listings, weapons)]


def reads_ftl(listings: Mapping[str, Any]) -> bool:
    """True when the run of these listings read FencingTimeLive. An
    international run records each result link that it read (`sources`,
    ADR-113). A domestic run and a PZSz run record none, and they read
    FencingTimeLive only."""
    from python.pipeline.international_sources import engine_of

    sources = listings.get("sources")
    if sources is None:
        return True
    return any(engine_of(str(s.get("url") or "")) == "ftl" for s in sources)


def weapon_absent_error(
    code: str,
    weapons: Iterable[str],
    *,
    dt_end: dt.date,
    today: dt.date,
    completed: bool,
    ftl: bool = True,
) -> str:
    """The error for the weapons of the event absent from the source (plan
    ftl-results-api-reader rev 9, 03.12): one line for each weapon, then the
    date. While the event waits, the day it waits through (`holds_open`); on the
    morning it completes, that it is COMPLETED without them; after the hold,
    while another reason keeps it open, the last day it waited (Q20 A).

    `ftl` says whether the run read FencingTimeLive (`reads_ftl`). The
    sentence about a person at the event is for FencingTimeLive only (D6 A)."""
    line = ABSENT_ERROR if ftl else ABSENT_ERROR_OTHER_ENGINE
    absent = list(weapons)
    one = len(absent) == 1
    last = (dt_end + dt.timedelta(days=1)).isoformat()
    if completed:
        tail = f"The event is COMPLETED without {'the weapon' if one else 'these weapons'}."
    elif holds_open(dt_end, today):
        tail = f"The event waits for {'it' if one else 'them'} through {last}."
    else:
        tail = f"The event does not wait for {'it' if one else 'them'} after {last}."
    return "\n".join([*(line.format(code=code, weapon=w) for w in absent), tail])


def last_day(entries: Iterable[Mapping[str, Any]]) -> str | None:
    """The latest ISO day among the entries, or None."""
    return max((e["day"] for e in entries if e.get("day")), default=None)


@dataclass(frozen=True)
class Verdict:
    status: str
    committed: bool
    reasons: list[str] = field(default_factory=list)
    # G44 A (3): listings still not final at the source after the day after the
    # end date; the event completes without them, and they are named.
    left_out: list[str] = field(default_factory=list)
    # S2 A: what would have kept an event of an ended season open; it completes.
    warnings: list[str] = field(default_factory=list)


def holds_open(dt_end: dt.date, today: dt.date) -> bool:
    """A listing not final holds its event open through the day after the end
    date, the results sync's last day (G44 A (3)). After it the event
    completes without the listing; a manual ingest takes it if it appears."""
    return today <= dt_end + dt.timedelta(days=1)


def event_status(
    listings: Mapping[str, Any],
    *,
    dt_end: dt.date,
    today: dt.date,
    season_end: dt.date | None = None,
    weapons: Iterable[Any] | None = None,
) -> Verdict:
    """The rule over what a run read (`ListingLog.listings()`). `season_end` is
    the end date of the event's season, when known: once it has passed, the
    event is COMPLETED and the reasons become one warning (S2 A). `weapons` are
    the weapons of the event: one of which the run read no listing acts as a
    listing that is not final (Q13 A)."""
    schedule = listings.get("schedule") or {}
    rounds = listings.get("rounds") or []
    reasons: list[str] = []
    left_out: list[str] = []

    not_final = [s["name"] for s in schedule.get("skipped") or [] if is_not_final(s.get("reason"))]
    not_final += absent_names(listings, weapons)
    if not_final and holds_open(dt_end, today):
        reasons.append(f"not final yet: {', '.join(not_final)}")
    else:
        left_out = not_final

    unparseable = [r["name"] for r in rounds if r.get("status") == "unparseable"]
    read = [r for r in rounds if r.get("status") != "unparseable"]
    if unparseable:
        reasons.append(f"not read (name not understood): {', '.join(unparseable)}")
    elif len(read) < int(schedule.get("kept") or 0):
        reasons.append(f"{int(schedule.get('kept') or 0) - len(read)} listing(s) not read")

    late = schedule.get("last_day")
    if late and late > dt_end.isoformat():
        reasons.append(
            f"a listing is dated {late}, after the end date {dt_end.isoformat()}: "
            "correct the event's dates"
        )

    if today <= dt_end:
        reasons.append(
            f"the end date {dt_end.isoformat()} has not passed (today in Warsaw: {today.isoformat()})"
        )

    committed = any(r.get("status") == "committed" for r in rounds)
    if reasons and season_end is not None and today > season_end:
        warning = (
            f"its season ended {season_end.isoformat()}, so it is COMPLETED although: "
            + "; ".join(reasons)
        )
        return Verdict(COMPLETED, committed, [], left_out, [warning])
    return Verdict(COMPLETED if not reasons else IN_PROGRESS, committed, reasons, left_out)


def target_status(
    listings: Mapping[str, Any],
    *,
    dt_end: dt.date,
    today: dt.date,
    season_end: dt.date | None = None,
    weapons: Iterable[Any] | None = None,
) -> str | None:
    """The status a run leaves the event in, or None when it committed nothing
    (an event without a result is not moved to IN_PROGRESS, ADR-037)."""
    v = event_status(listings, dt_end=dt_end, today=today, season_end=season_end, weapons=weapons)
    return v.status if v.committed else None


def season_end(db: Any, event: Mapping[str, Any]) -> dt.date | None:
    """The end date of the event's season, or None when the database cannot say
    (a connector without `find_season_by_id`, or no season)."""
    find = getattr(db, "find_season_by_id", None)
    id_season = event.get("id_season")
    if find is None or id_season is None:
        return None
    season = find(id_season)
    if not isinstance(season, Mapping):
        return None
    end = season.get("dt_end")
    if isinstance(end, dt.date):
        return end
    return as_date(end) if isinstance(end, str) and end else None


def run_verdict(
    db: Any, event: Mapping[str, Any], listings: Mapping[str, Any], today: dt.date
) -> Verdict | None:
    """The rule for one run of `event`, with its season's end date read from
    `db` and the event's weapons (arr_weapons, else a PEW code's letters, Q13 A);
    None when the event has no date."""
    from python.pipeline.source_identity import event_weapons

    end = event.get("dt_end") or event.get("dt_start")
    if not end:
        return None
    return event_status(
        listings,
        dt_end=as_date(end),
        today=today,
        season_end=season_end(db, event),
        weapons=event_weapons(dict(event)),
    )


def steps(current: str | None, target: str) -> list[str]:
    """The writes from `current` to `target` through the transition validator's
    pairs: one write, and an unchanged status is not written. PLANNED goes to
    COMPLETED in one write (I139, 2026-11-29, migration
    20261129000003_event_status_planned_to_completed.sql), so no event shows
    IN_PROGRESS on the way."""
    if current == target:
        return []
    return [target]


def as_date(value: Any) -> dt.date:
    """An event date as read from the database (a date or ISO text)."""
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])


def apply(
    db: Any, event: Mapping[str, Any], listings: Mapping[str, Any], today: dt.date
) -> str | None:
    """Set the event's status by the rule through `db.set_event_status`.
    Returns the status written, or None when nothing changed."""
    verdict = run_verdict(db, event, listings, today)
    if verdict is None or not verdict.committed:
        return None
    current = event.get("enum_status")
    todo = steps(current, verdict.status)
    for status in todo:
        db.set_event_status(event["id_event"], status)
    if todo:
        why = (
            "; ".join(verdict.reasons or verdict.warnings)
            or "every listing is final and read, and the end date has passed"
        )
        print(f"lifecycle: {event.get('txt_code')} {current} -> {verdict.status} ({why})")
    return todo[-1] if todo else None
