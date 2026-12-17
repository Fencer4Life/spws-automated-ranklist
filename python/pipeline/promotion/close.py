"""The daily close (ADR-108 §7, decision P4b A, build step 11).

The last promote of an event usually runs on its final day, before the end date
has passed, so the event stays IN_PROGRESS. Every morning `event-close.yml` (in
`prod-write`) takes each event of the active season, of every organizer (ADR-113), that is still
IN_PROGRESS on CERT or PROD and whose end date has passed, re-reads the
organiser's schedule, and completes the event on CERT and then on PROD when:

  - every listing is final, and none is dated after the end date;
  - the schedule is the one the latest finished CERT run read (nothing was
    added, removed or renamed since);
  - by the rule, that run read every listing;
  - CERT and PROD both hold that run's result (`fn_event_result_fingerprint`).

Otherwise it changes nothing and says on Telegram what to do: wait, ingest CERT
and promote again, promote, or correct the event's dates. A weapon of the event
absent from the source is an error: each morning the close looks at the event,
and on the morning it completes it, Telegram gets it (plan
ftl-results-api-reader rev 9, 03.12, Q13, Q20 A). It is idempotent: an
environment already COMPLETED is not written again, so a close that stopped
after CERT is finished by the next run, and a failure raises (the workflow
alerts).

Before closing anything it completes every open event of a past season, on CERT
then PROD, through the validator's steps and touching no result (the user's rule
of 4 Nov 2026, closing plan rev 5 N1, CLOSE.PAST.01–05): an open event is
permitted only in the active season. This replaces ADR-119 G64 A, which only
named such events. It looks only at seasons that ended one to three days ago, so
a season is looked at on the three mornings after it ends (S1 A, CLOSE.WIN), and
when it completed anything on PROD it tells the workflow (`prod_completed`),
which exports PROD's seed (S3 A, CLOSE.SEED). A database invariant (pgTAP 128)
fails preflight and CI on any drift.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from python.pipeline.promotion import lifecycle
from python.pipeline.promotion.run_record import schedule_sha256
from python.supabase_token import supabase_access_token

_CODE = re.compile(r"^[A-Za-z0-9_-]+$")
Schedule = tuple[list[dict], list[dict]]


def route_code_regex() -> str:
    """Every event code the route carries, from the organizer registry
    (ADR-113 §6, ADR-119 §2): SPWS, PZSz, EVF, FIE and any organizer added."""
    from python.pipeline.organizers import route_code_regex as _regex

    return _regex()


class CloseFailed(RuntimeError):
    """At least one event could not be written; the others were handled.
    `closed` holds what the past-season pass did write before it failed."""

    def __init__(self, message: str, *, closed: dict[str, list[str]] | None = None):
        super().__init__(message)
        self.closed: dict[str, list[str]] = closed or {}


class Env(Protocol):
    name: str

    def events_to_close(self, today: dt.date) -> list[str]: ...

    def event(self, code: str) -> dict | None: ...

    def result_fingerprint(self, code: str) -> str | None: ...

    def latest_finished_run(self, code: str) -> dict | None: ...

    def set_status(self, code: str, status: str) -> None: ...


class Notifier(Protocol):
    def warning(self, message: str) -> None: ...

    def success(self, message: str) -> None: ...

    def error(self, message: str) -> None: ...

    def info(self, message: str) -> None: ...


@dataclass
class Outcome:
    code: str
    closed: bool
    reasons: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)


def check(
    code: str,
    cert: Env,
    prod: Env,
    read_schedule: Callable[[str], Schedule],
    today: dt.date,
    read_sources: Callable[..., Schedule] | None = None,  # (urls, *, event)
) -> list[str]:
    """Why the event cannot be closed today; empty when it can. An
    international run is checked against the result slots it read
    (`read_sources`, ADR-113); every other run against its FTL schedule. A
    weapon of the event of which the run read no listing is absent from the
    source: it waits as a listing that is not final (plan ftl-results-api-reader
    rev 8, 03.7, Q13 A), and the last reason, `Absent`, carries it to the error
    (rev 9, 03.12)."""
    from python.pipeline.source_identity import event_weapons

    cert_event, prod_event = cert.event(code), prod.event(code)
    if prod_event is None or cert_event is None:
        return [f"the event is missing on {'PROD' if prod_event is None else 'CERT'}"]
    end = lifecycle.as_date(prod_event["dt_end"])
    reasons: list[str] = []
    if lifecycle.as_date(cert_event["dt_end"]) != end:
        reasons.append(
            f"CERT and PROD give different end dates ({cert_event['dt_end']}, {prod_event['dt_end']})"
        )
    run = cert.latest_finished_run(code)
    if run is None:
        return [*reasons, "CERT has no finished run of it: ingest CERT, then promote"]

    listings = run.get("listings") or {}
    if listings.get("sources") is not None:
        if read_sources is None:
            # The close runs after the end date, so every published bracket of
            # an engine without a finished signal is settled (ADR-119 §1).
            from python.pipeline.international_sources import read_schedule as _read_sources

            read_sources = _read_sources
        # The event's weapons and those of the events on the same link, so the
        # re-read classifies as the run's read (Q14 A).
        from python.pipeline.international_sources import with_others

        event_row = with_others(
            {
                "txt_code": code,
                "arr_weapons": cert_event.get("arr_weapons"),
                # ADR-130: the content validation of the re-read decides as the
                # run decided: with the end date and the source choices.
                "dt_end": cert_event.get("dt_end"),
                "json_source_overrides": cert_event.get("json_source_overrides"),
            },
            cert_event.get("events_sharing_a_link") or [],
        )
        kept, skipped = read_sources([s["url"] for s in listings["sources"]], event=event_row)
    else:
        kept, skipped = read_schedule(run["url_event"])
    kept, not_final = lifecycle.split_final(kept)
    skipped = [*skipped, *not_final]
    # Every engine's not-final bracket: FTL's from its schedule row, and an
    # Engarde competition still running, which the reader already skipped.
    waiting = [s for s in skipped if lifecycle.is_not_final(s.get("reason"))]
    weapons = event_weapons({"txt_code": code, "arr_weapons": cert_event.get("arr_weapons")})
    absent = lifecycle.absent_weapons(listings, weapons)
    unread = [lifecycle.WEAPON_ABSENT.format(w) for w in absent]
    if waiting or unread:
        names = ", ".join([*(s["name"] for s in waiting), *unread])
        if lifecycle.holds_open(end, today):
            reasons.append(f"not final yet: {names}")
        else:
            reasons.append(LeftOut(names))
    late = lifecycle.last_day([*kept, *waiting])
    if late and late > end.isoformat():
        reasons.append(
            f"a listing is dated {late}, after the end date {end.isoformat()}: "
            "correct the event's dates"
        )
    if schedule_sha256(kept, skipped) != (listings.get("schedule") or {}).get("sha256"):
        reasons.append(
            "the schedule changed since the CERT run (a listing was added, removed, renamed "
            "or finished): ingest CERT and promote again"
        )
    verdict = lifecycle.event_status(listings, dt_end=end, today=today, weapons=weapons)
    if verdict.status != lifecycle.COMPLETED:
        reasons.extend(f"the CERT run: {r}" for r in verdict.reasons)
    fingerprint = run.get("result_fingerprint")
    if cert.result_fingerprint(code) != fingerprint:
        reasons.append("CERT no longer holds its run's result: ingest CERT again")
    if prod.result_fingerprint(code) != fingerprint:
        reasons.append(_promote_reason(run.get("promote")))
    if absent:
        reasons.append(
            Absent(
                absent,
                end,
                ftl=lifecycle.reads_ftl(listings),
                hours=lifecycle.delay_hours_read(listings),
                listings=listings,
            )
        )
    return reasons


class LeftOut(str):
    """Listings still not final at the source after the day after the end date
    (G44 A (3)): they no longer hold the event, which closes without them,
    and the close's message names them."""

    def line(self) -> str:
        return (
            f"completed without {self}: still not final at the source after the day after "
            "the end date; a manual ingest takes their results if they appear"
        )


class Absent(str):
    """The weapons of the event absent from the source (plan
    ftl-results-api-reader rev 9, 03.12, Q13): an error that the close sends
    each morning it looks at the event, and on the morning it completes it. It
    holds nothing by itself: the listing it stands for waits (`not final yet`),
    or the close leaves it out (`LeftOut`)."""

    weapons: tuple[str, ...]
    end: dt.date
    # Whether the CERT run read FencingTimeLive (`lifecycle.reads_ftl`): the
    # sentence about a person at the event is for FencingTimeLive only (D6 A).
    ftl: bool
    # The longest delay of the engines that the run read (ADR-124, D4 A): in the
    # safe delay window the error waits, and the close says that the event waits.
    hours: int
    listings: Mapping[str, Any]

    def __new__(
        cls,
        weapons: Iterable[str],
        end: dt.date,
        *,
        ftl: bool = True,
        hours: int = 0,
        listings: Mapping[str, Any] | None = None,
    ) -> Absent:
        names = tuple(weapons)
        absent = super().__new__(cls, "absent from the source: " + ", ".join(names))
        absent.weapons = names
        absent.end = end
        absent.ftl = ftl
        absent.hours = hours
        absent.listings = listings or {}
        return absent

    def due(self, now: dt.datetime) -> bool:
        """The error is due: the safe delay window of the run's engines is over,
        or they have none (ADR-124, D4 A)."""
        return not lifecycle.in_delay_window(self.end, self.hours, now)

    def message(self, code: str, *, today: dt.date, completed: bool) -> str:
        return lifecycle.weapon_absent_error(
            code, self.weapons, dt_end=self.end, today=today, completed=completed, ftl=self.ftl
        )

    def wait_text(self, code: str) -> str:
        """The text in place of the error in the safe delay window."""
        return lifecycle.absent_wait_text(
            code, self.weapons, listings=self.listings, dt_end=self.end
        )


class Quoted(str):
    """A reason quoting the promote ledger: Telegram gets it whole, the public
    Actions log only `public`, since a refusal can name a fencer (D12)."""

    public: str

    def __new__(cls, text: str, public: str) -> Quoted:
        quoted = super().__new__(cls, text)
        quoted.public = public
        return quoted


def _promote_reason(entry: Mapping[str, Any] | None) -> str:
    """Why PROD lacks the CERT run's result: the ledger's refusal when the last
    promote was refused (ADR-119 §3, D10), else the instruction to promote."""
    if not entry or entry.get("outcome") != "refused":
        return "PROD does not hold the CERT run's result: promote it"
    ts = dt.datetime.fromisoformat(str(entry.get("ts")))
    head = f"promote refused at {ts.astimezone(lifecycle.WARSAW):%Y-%m-%d %H:%M}"
    return Quoted(
        f"{head}: {entry.get('reason')}",
        f"{head} (the reason is in Telegram and on the CERT run's row)",
    )


def close_events(
    cert: Env,
    prod: Env,
    *,
    read_schedule: Callable[[str], Schedule],
    notifier: Notifier | None,
    today: dt.date,
    write: bool = True,
    read_sources: Callable[..., Schedule] | None = None,  # (urls, *, event)
    now: dt.datetime | None = None,
) -> list[Outcome]:
    """Close every event that can be closed; report the others. `now` is the
    time of the close, for the safe delay window (ADR-124); with none, the close
    works at the start of `today` in Warsaw, as a morning close."""
    if now is None:
        now = dt.datetime.combine(today, dt.time(0), tzinfo=lifecycle.WARSAW)
    codes = sorted({*cert.events_to_close(today), *prod.events_to_close(today)})
    outcomes: list[Outcome] = []
    failures: list[str] = []
    for code in codes:
        try:
            found = check(code, cert, prod, read_schedule, today, read_sources)
        except Exception as e:  # one event's failure does not stop the others
            failures.append(f"{code}: {type(e).__name__}: {e}")
            continue
        left_out = [r for r in found if isinstance(r, LeftOut)]
        absent = next((r for r in found if isinstance(r, Absent)), None)
        reasons = [r for r in found if not isinstance(r, (LeftOut, Absent))]
        if reasons:
            outcomes.append(Outcome(code, False, reasons))
            head = f"Daily close: {code} stays IN_PROGRESS.\n"
            message = head + "\n".join(f"• {r}" for r in reasons)
            print(head + "\n".join(f"• {getattr(r, 'public', r)}" for r in reasons))
            if notifier is not None and write:
                notifier.warning(message)
            _absent_error(absent, code, today, notifier, write, completed=False, now=now)
            continue
        outcome = Outcome(code, True)
        where = cert.name
        try:
            for env in (cert, prod):  # CERT first, then PROD
                where = env.name
                event = env.event(code) or {}
                for step in lifecycle.steps(event.get("status"), lifecycle.COMPLETED):
                    if write:
                        env.set_status(code, step)
                    outcome.written.append(f"{env.name}:{step}")
        except Exception as e:
            failures.append(f"{code} on {where}: {type(e).__name__}: {e}")
            continue
        outcomes.append(outcome)
        message = f"Daily close: {code} is COMPLETED ({', '.join(outcome.written) or 'already'})."
        message += "".join(f"\n• {r.line()}" for r in left_out)
        print(message if write else f"(dry run) {message}")
        if notifier is not None and write:
            notifier.success(message)
        _absent_error(absent, code, today, notifier, write, completed=True, now=now)
    if failures:
        message = "Daily close failed:\n" + "\n".join(f"• {f}" for f in failures)
        print(message, file=sys.stderr)
        if notifier is not None:
            notifier.error(message)
        raise CloseFailed(message)
    return outcomes


def _absent_error(
    absent: Absent | None,
    code: str,
    today: dt.date,
    notifier: Notifier | None,
    write: bool,
    *,
    completed: bool,
    now: dt.datetime,
) -> None:
    """The error of the weapons absent from the source, if any (rev 9, 03.12).
    It names the event and its weapons only, so the public log gets it too. In
    the safe delay window of the run's engines, a text that the event waits
    takes its place (ADR-124, D4 A)."""
    if absent is None:
        return
    if not completed and not absent.due(now):
        wait = absent.wait_text(code)
        print(wait if write else f"(dry run) {wait}")
        if notifier is not None and write:
            notifier.info(wait)
        return
    text = absent.message(code, today=today, completed=completed)
    print(text if write else f"(dry run) {text}")
    if notifier is not None and write:
        notifier.error(text)


class PastSeasons(Protocol):
    name: str

    def past_season_open(self, ended_from: dt.date, ended_to: dt.date) -> list[dict]: ...

    def set_status(self, code: str, status: str) -> None: ...


def close_past_season_events(
    cert: PastSeasons,
    prod: PastSeasons,
    *,
    notifier: Notifier | None,
    today: dt.date,
    write: bool = True,
) -> dict[str, list[str]]:
    """Complete every open event of a past season, on CERT then PROD (the
    user's rule of 4 Nov 2026, closing plan rev 5 N1: an open event is permitted
    only in the active season). Each goes through the validator's steps, no
    result is touched, and one line says what was done. A dry run computes the
    steps and writes and sends nothing. Replaces ADR-119 G64 A, which only
    named such events. Only seasons that ended one to three days ago are looked
    at (S1 A): on any other morning nothing is found, written or said."""
    ended_from, ended_to = lifecycle.past_season_window(today)
    found: dict[str, dict[str, str]] = {}  # code → {env name: status}
    for env in (cert, prod):
        for row in env.past_season_open(ended_from, ended_to):
            found.setdefault(str(row["code"]), {})[env.name] = str(row["status"])
    closed: dict[str, list[str]] = {}
    failures: list[str] = []
    for code in sorted(found):
        written: list[str] = []
        failed = False
        for env in (cert, prod):  # CERT first, then PROD
            status = found[code].get(env.name)
            if status is None:
                continue
            try:
                for step in lifecycle.steps(status, lifecycle.COMPLETED):
                    if write:
                        env.set_status(code, step)
                    written.append(f"{env.name}:{step}")
            except Exception as e:
                failures.append(f"{code} on {env.name}: {type(e).__name__}: {e}")
                failed = True
                break
        closed[code] = written
        if failed:
            continue
        by_status: dict[str, list[str]] = {}
        for name, status in found[code].items():
            by_status.setdefault(status, []).append(name.upper())
        where = " and ".join(
            f"{status} on {' and '.join(names)}" for status, names in by_status.items()
        )
        message = f"Daily close: {code} of a past season was {where}: COMPLETED."
        print(message if write else f"(dry run) {message}")
        if notifier is not None and write:
            notifier.success(message)
    if failures:
        message = "Daily close failed:\n" + "\n".join(f"• {f}" for f in failures)
        print(message, file=sys.stderr)
        if notifier is not None:
            notifier.error(message)
        raise CloseFailed(message, closed=closed)
    return closed


def wrote_prod(closed: Mapping[str, list[str]]) -> bool:
    """Whether the past-season pass wrote anything on PROD (S3 A)."""
    return any(step.startswith("prod:") for steps in closed.values() for step in steps)


# ---------------------------------------------------------------------------
# The environments over SQL (the gate's transports)
# ---------------------------------------------------------------------------


def _code(code: str) -> str:
    if not _CODE.match(code or ""):
        raise ValueError(f"not an event code: {code!r}")
    return code


class SqlEnv:
    """One environment through a `fetch_json` transport (refresh.Transport)."""

    def __init__(self, name: str, transport: Any):
        self.name = name
        self.transport = transport

    def events_to_close(self, today: dt.date) -> list[str]:
        return (
            self.transport.fetch_json(
                "SELECT coalesce(jsonb_agg(e.txt_code ORDER BY e.txt_code), '[]'::jsonb) AS j "
                "FROM tbl_event e JOIN tbl_season s ON s.id_season = e.id_season "
                f"WHERE s.bool_active AND e.enum_status = 'IN_PROGRESS' AND e.txt_code ~ '{route_code_regex()}' "
                f"AND e.dt_end < DATE '{today.isoformat()}'"
            )
            or []
        )

    def past_season_open(self, ended_from: dt.date, ended_to: dt.date) -> list[dict]:
        """Every event not closed (COMPLETED, SCORED or CANCELLED), of any
        organizer or code, of a season that ended between the two dates."""
        return (
            self.transport.fetch_json(
                "SELECT coalesce(jsonb_agg(jsonb_build_object('code', e.txt_code, "
                "'status', e.enum_status) ORDER BY e.txt_code), '[]'::jsonb) AS j "
                "FROM tbl_event e JOIN tbl_season s ON s.id_season = e.id_season "
                "WHERE e.enum_status NOT IN ('COMPLETED', 'SCORED', 'CANCELLED') "
                f"AND s.dt_end BETWEEN DATE '{ended_from.isoformat()}' "
                f"AND DATE '{ended_to.isoformat()}'"
            )
            or []
        )

    def event(self, code: str) -> dict | None:
        return self.transport.fetch_json(
            "SELECT jsonb_build_object('code', txt_code, 'status', enum_status, "
            "'dt_end', dt_end, 'url_event', url_event, 'arr_weapons', arr_weapons, "
            "'json_source_overrides', json_source_overrides, "
            "'events_sharing_a_link', fn_events_sharing_a_link(txt_code)) AS j "
            f"FROM tbl_event WHERE txt_code = '{_code(code)}'"
        )

    def result_fingerprint(self, code: str) -> str | None:
        return self.transport.fetch_json(
            f"SELECT to_jsonb(fn_event_result_fingerprint('{_code(code)}')) AS j"
        )

    def latest_finished_run(self, code: str) -> dict | None:
        return self.transport.fetch_json(
            "SELECT jsonb_build_object('url_event', url_event, 'listings', jsonb_listings, "
            "'result_fingerprint', txt_result_fingerprint, 'promote', jsonb_promote) AS j "
            "FROM tbl_ingest_run "
            f"WHERE txt_event_code = '{_code(code)}' AND txt_environment = 'cert' "
            "AND txt_status = 'FINISHED' ORDER BY id_ingest_run DESC LIMIT 1"
        )

    def set_status(self, code: str, status: str) -> None:
        if status not in (lifecycle.IN_PROGRESS, lifecycle.COMPLETED):
            raise ValueError(f"the close sets IN_PROGRESS or COMPLETED, not {status!r}")
        done = self.transport.fetch_json(
            f"WITH u AS (UPDATE tbl_event SET enum_status = '{status}' "
            f"WHERE txt_code = '{_code(code)}' RETURNING txt_code) "
            "SELECT coalesce(jsonb_agg(txt_code), '[]'::jsonb) AS j FROM u"
        )
        if done != [code]:
            raise RuntimeError(f"{self.name}: setting {code} to {status} updated {done}")


def read_ftl_schedule(url: str) -> Schedule:
    """The organiser's Tournament Events List as the ingestion reads it: through
    the reader of the run (python/scrapers/ftl_source.py; plan
    ftl-results-api-reader-2026-11-27 rev 8, step 8)."""
    from python.scrapers import ftl_source

    with ftl_source.open_reader() as reader:
        return reader.tournament_events_list(url)


def _github_output(**values: str) -> None:
    """Step outputs for event-close.yml; the job installs no Supabase client,
    so this does not import ingest_cli for its twin."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")


def main(argv: Iterable[str] | None = None) -> int:
    from python.pipeline.notifications import TelegramNotifier
    from python.pipeline.promotion.refresh import CERT_REF, PROD_REF, ManagementTransport

    ap = argparse.ArgumentParser(description="The daily close (ADR-108 §7).")
    ap.add_argument("--dry-run", action="store_true", help="read only: report, write nothing")
    ap.add_argument("--today", default=None, help="the date in Warsaw (default: today)")
    args = ap.parse_args(list(argv) if argv is not None else None)

    token = supabase_access_token()
    if not token:
        print("SUPABASE_ACCESS_TOKEN is required", file=sys.stderr)
        return 1
    cert = SqlEnv("cert", ManagementTransport(CERT_REF, token, read_only=args.dry_run))
    prod = SqlEnv("prod", ManagementTransport(PROD_REF, token, read_only=args.dry_run))
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    # ADR-124: the close of today works at the time of now (the safe delay window);
    # a close of a given day works at the start of that day.
    now = None if args.today else lifecycle.warsaw_now()
    today = dt.date.fromisoformat(args.today) if args.today else lifecycle.warsaw_today(now)
    failed = False
    try:
        past = close_past_season_events(
            cert, prod, notifier=notifier, today=today, write=not args.dry_run
        )
    except CloseFailed as e:
        past, failed = e.closed, True
    # S3 A: the workflow exports PROD's seed when this wrote PROD, even on a red run.
    _github_output(prod_completed="true" if not args.dry_run and wrote_prod(past) else "false")
    if failed:
        return 1
    try:
        outcomes = close_events(
            cert,
            prod,
            read_schedule=read_ftl_schedule,
            notifier=notifier,
            today=today,
            write=not args.dry_run,
            now=now,
        )
    except CloseFailed:
        return 1
    closed = sum(o.closed for o in outcomes)
    print(
        f"daily close {today.isoformat()}: {closed} closed, {len(outcomes) - closed} left open, "
        f"{len(past)} of a past season completed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
