"""The Telemetry collector: the counts of the public forms, with no visitor write.

Plan doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed 2026-12-10),
release 3, and the fix plan doc/plans/telemetry-collector-rate-limit-fix-plan-2026-12-10.html
(signed 2026-12-10, F1 and F2). Tests: python/tests/test_telemetry_collect.py (TCOL.01-15).

The root cause (doc/plans/prod-disk-io-explained-2026-12-09.html): on Supabase,
archive_timeout is 120 s, so each write closes a WAL file of 16 MB within 2 minutes.
One telemetry post was one write. Now a public page sends its counts with GET to
fn_telemetry_ping: a read writes nothing, and the Supabase edge log keeps the
address with the batch in p_d.

Each run, for one environment, the collector:

1. lists the closed hours of the last 23 hours (an hour is closed LOG_LAG after its
   end, because the log arrives some minutes late),
2. leaves out the hours that tbl_telemetry_hour already holds,
3. reads the ping lines of these hours from the Management API logs endpoint in ONE
   read: the time and the address only, never the IP address or a header (risk R8).
   One read for each hour got HTTP 429 (too many requests) on PROD on 2026-12-10.
   A full page is read again in two halves. On HTTP 429 the reader waits and reads
   again, at most 3 times,
4. puts each line into the hour of its own time, and writes the batches of all these hours in one call of fn_telemetry_write_hours,
   which checks each batch (fn_telemetry_add) and remembers each hour.

A run that fails writes nothing and exits 1; the workflow then sends a Telegram
message. The next run reads the same hours again, because the log keeps one day.
The job log gets numbers only (the log of this repository is public).

Example:
  SUPABASE_URL=… SUPABASE_KEY=… SUPABASE_REF=… python -m python.tools.telemetry_collect
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

UTC = dt.UTC
LOGS_URL = "https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/logs"
LOG_LAG = dt.timedelta(minutes=15)
WINDOW_HOURS = 23  # the logs endpoint takes 24 hours or less
MAX_URL_CHARS = 8000  # as MAX_URL_CHARS of frontend/src/lib/telemetry/core.ts
# A page this full can miss lines, so its time is read again in two halves. The
# Supabase logs query gives at most 1,000 rows in a run (guide "Query logs with
# SQL"); PROD had about 30 ping lines an hour on 2026-12-10.
ROW_LIMIT = 1000
# HTTP 429 (too many requests): wait, then read again, at most 3 times (plan F2,
# doc/plans/telemetry-collector-rate-limit-fix-plan-2026-12-10.html).
WAITS = (10.0, 30.0, 60.0)
MAX_WAIT = 120.0  # a longer Retry-After is cut to this
PING_PATH = "/rest/v1/rpc/fn_telemetry_ping"

# The time and the address only (risk R8: the edge log also holds the IP address).
LOG_SQL = (
    "select timestamp, log_attributes['request.url'] as url from logs "
    "where source = 'edge_logs' "
    "and log_attributes['request.method'] = 'GET' "
    f"and log_attributes['request.path'] = '{PING_PATH}' "
    "and toInt32OrZero(log_attributes['response.status_code']) = 200 "
    f"order by timestamp limit {ROW_LIMIT}"
)


class ReadError(RuntimeError):
    """The logs endpoint answered with an error, or with a full page of rows."""


class FullPageError(ReadError):
    """A read gave ROW_LIMIT rows: it can miss lines, so the time is read in two halves."""


class LogReader(Protocol):
    def lines(self, ref: str, start: dt.datetime, end: dt.datetime) -> list[dict]: ...


class Db(Protocol):
    def written_hours(self, first: dt.datetime, last: dt.datetime) -> set[dt.datetime]: ...
    def write_hours(self, payload: dict) -> dict: ...


class Http(Protocol):
    def get(self, url: str, *, params: dict, headers: dict, timeout: float) -> Any: ...


def _iso(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def closed_hours(now: dt.datetime) -> list[dt.datetime]:
    """The start of each closed hour of the window, the oldest first (UTC)."""
    end = (now - LOG_LAG).astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return [end - dt.timedelta(hours=n) for n in range(WINDOW_HOURS, 0, -1)]


def parse_time(value: Any) -> dt.datetime | None:
    """The time of a log line: an ISO text (UTC when it has no zone) or microseconds."""
    try:
        if isinstance(value, int | float):
            return dt.datetime.fromtimestamp(value / 1_000_000, tz=UTC)
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        return None


def batch_of(url: str) -> dict | None:
    """The batch in p_d of a ping address, or None."""
    if not isinstance(url, str) or len(url) > MAX_URL_CHARS + 200:
        return None
    values = parse_qs(urlsplit(url).query).get("p_d")
    if not values:
        return None
    try:
        batch = json.loads(values[0])
    except ValueError:
        return None
    return batch if isinstance(batch, dict) else None


def read_lines(reader: LogReader, ref: str, start: dt.datetime, end: dt.datetime) -> list[dict]:
    """The lines from start to end in one read (plan F1). A full page can miss lines,
    so the time is read again in two halves, cut on the hour, down to one hour."""
    try:
        return reader.lines(ref, start, end)
    except FullPageError:
        hours = int((end - start) / dt.timedelta(hours=1))
        if hours <= 1:
            raise
        middle = start + dt.timedelta(hours=hours // 2)
        return read_lines(reader, ref, start, middle) + read_lines(reader, ref, middle, end)


def collect(
    db: Db, reader: LogReader, *, ref: str, now: dt.datetime, dry_run: bool = False
) -> dict:
    """Read the new closed hours and write them in one call. The numbers of the run."""
    hours = closed_hours(now)
    done = db.written_hours(hours[0], hours[-1])
    new = [h for h in hours if h not in done]
    by_hour: dict[dt.datetime, list[dict]] = {h: [] for h in new}
    lines_seen = dropped = 0
    if new:
        one_hour = dt.timedelta(hours=1)
        for row in read_lines(reader, ref, new[0], new[-1] + one_hour):
            t = parse_time(row.get("timestamp"))
            if t is None:
                continue
            start = t.replace(minute=0, second=0, microsecond=0)
            if start not in by_hour:
                continue  # an hour that the ledger holds, or after the window
            lines_seen += 1
            batch = batch_of(row.get("url", ""))
            if batch is None:
                dropped += 1
            else:
                by_hour[start].append(batch)
    payload = [{"at": _iso(h), "batches": b} for h, b in by_hour.items() if b]
    result = None
    if payload and not dry_run:
        result = db.write_hours({"hours": payload})
    return {
        "hours_read": len(new),
        "hours_sent": len(payload),
        "lines": lines_seen,
        "dropped": dropped,
        "result": result,
    }


class ManagementLogReader:
    """The Management API logs endpoint, with the personal access token."""

    def __init__(self, token: str, http: Http, sleep: Callable[[float], None] = time.sleep) -> None:
        self._token = token
        self._http = http
        self._sleep = sleep

    def lines(self, ref: str, start: dt.datetime, end: dt.datetime) -> list[dict]:
        response = self._get(ref, start, end)
        for wait in range(len(WAITS)):
            if response.status_code != 429:
                break
            self._sleep(self._wait(response, wait))
            response = self._get(ref, start, end)
        if response.status_code != 200:
            # The headers hold the token and are never printed.
            raise ReadError(f"HTTP {response.status_code} for logs of {_iso(start)}")
        body = response.json() or {}
        if body.get("error"):
            raise ReadError(f"the logs endpoint refused the query of {_iso(start)}")
        rows = list(body.get("result") or [])
        if len(rows) >= ROW_LIMIT:
            raise FullPageError(
                f"{len(rows)} lines from {_iso(start)} to {_iso(end)}: the read can miss lines"
            )
        return rows

    def _get(self, ref: str, start: dt.datetime, end: dt.datetime) -> Any:
        return self._http.get(
            LOGS_URL.format(ref=ref),
            params={
                "sql": LOG_SQL,
                "iso_timestamp_start": _iso(start),
                "iso_timestamp_end": _iso(end),
            },
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=30,
        )

    @staticmethod
    def _wait(response: Any, attempt: int) -> float:
        """The seconds of Retry-After, or the wait of this attempt (WAITS)."""
        headers = getattr(response, "headers", None) or {}
        try:
            seconds = float(headers.get("Retry-After", ""))
        except ValueError:
            seconds = WAITS[attempt]
        return min(max(seconds, 0.0), MAX_WAIT)


class SupabaseDb:
    """One environment, through its service role key."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def written_hours(self, first: dt.datetime, last: dt.datetime) -> set[dt.datetime]:
        rows = (
            self._client.table("tbl_telemetry_hour")
            .select("ts_hour")
            .gte("ts_hour", _iso(first))
            .lte("ts_hour", _iso(last))
            .execute()
            .data
        )
        return {t for t in (parse_time(r["ts_hour"]) for r in rows) if t is not None}

    def write_hours(self, payload: dict) -> dict:
        return dict(
            self._client.rpc("fn_telemetry_write_hours", {"p_hours": payload}).execute().data
        )


def main() -> int:
    import httpx
    from python.pipeline.db_connector import make_supabase_client
    from python.supabase_token import supabase_access_token

    db = SupabaseDb(make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]))
    dry_run = os.environ.get("DRY_RUN") == "true"
    with httpx.Client() as http:
        reader = ManagementLogReader(supabase_access_token() or "", http)
        try:
            report = collect(
                db,
                reader,
                ref=os.environ["SUPABASE_REF"],
                now=dt.datetime.now(UTC),
                dry_run=dry_run,
            )
        except Exception as exc:  # noqa: BLE001 - the workflow sends the Telegram message
            print(f"Telemetry collector FAILED: {type(exc).__name__}: {exc}")
            return 1
    result = report["result"] or {}
    print(
        f"Telemetry collector: {report['hours_read']} hour(s) read, {report['lines']} line(s), "
        f"{report['dropped']} dropped, {report['hours_sent']} hour(s) sent, "
        f"{result.get('hours_written', 0)} written, {result.get('refused', 0)} batch(es) refused"
        + (" (dry run: nothing written)" if dry_run else "")
        + "."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
