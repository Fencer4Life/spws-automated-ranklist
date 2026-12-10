"""TCOL.01–10 — the Telemetry collector: telemetry with no visitor write.

Plan doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed 2026-12-10),
release 3. A public page sends its counts with GET to fn_telemetry_ping. The read
writes nothing, and the Supabase edge log keeps the address. Four times a day the
collector reads the edge log lines of the closed hours, and writes the batches of
each hour one time through fn_telemetry_write_hours. The database checks each batch
(fn_telemetry_add) and remembers each written hour (tbl_telemetry_hour).

Every log line here is invented. No line holds an IP address or a real visit.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
import yaml

from python.tools import telemetry_collect as tc

ROOT = Path(__file__).resolve().parents[2]
UTC = dt.UTC
NOW = dt.datetime(2026, 12, 10, 12, 20, tzinfo=UTC)
BASE = "https://example-ref.supabase.co/rest/v1/rpc/fn_telemetry_ping"


def ping(batch: Any) -> str:
    text = batch if isinstance(batch, str) else json.dumps(batch, separators=(",", ":"))
    return f"{BASE}?p_d={quote(text, safe='')}"


def line(hour: dt.datetime, minute: int, batch: Any) -> dict:
    return {"timestamp": (hour + dt.timedelta(minutes=minute)).isoformat(), "url": ping(batch)}


VIEW = {"form": "ranklist", "place": "page", "device": "phone", "views": 1}
USE = {
    "form": "ranklist",
    "place": "page",
    "device": "desktop",
    "items": [{"n": "filter-weapon", "a": "use", "c": 2}],
}


class FakeReader:
    def __init__(
        self, lines: dict[dt.datetime, list[dict]] | None = None, fail: bool = False
    ) -> None:
        self.by_hour = lines or {}
        self.fail = fail
        self.calls: list[tuple[str, dt.datetime, dt.datetime]] = []

    def lines(self, ref: str, start: dt.datetime, end: dt.datetime) -> list[dict]:
        self.calls.append((ref, start, end))
        if self.fail:
            raise tc.ReadError("HTTP 500 for logs")
        return list(self.by_hour.get(start, []))


class FakeDb:
    def __init__(self, done: set[dt.datetime] | None = None) -> None:
        self.done = done or set()
        self.writes: list[dict] = []

    def written_hours(self, first: dt.datetime, last: dt.datetime) -> set[dt.datetime]:
        return {h for h in self.done if first <= h <= last}

    def write_hours(self, payload: dict) -> dict:
        self.writes.append(payload)
        return {
            "hours_written": len(payload["hours"]),
            "hours_skipped": 0,
            "batches": sum(len(h["batches"]) for h in payload["hours"]),
            "refused": 0,
        }


def hour(h: int, day: int = 10) -> dt.datetime:
    return dt.datetime(2026, 12, day, h, tzinfo=UTC)


def test_TCOL_01_the_closed_hours_of_the_window():
    """TCOL.01 — the hours that ended at least LOG_LAG ago, inside the 23 hours that
    the log keeps for a read (the API takes 24 hours or less)."""
    hours = tc.closed_hours(NOW)
    assert hours[0] == hour(13, 9) and hours[-1] == hour(11)
    assert len(hours) == tc.WINDOW_HOURS == 23
    # 12:10 is only 10 minutes after 12:00: the hour 11:00 is not closed yet for the log.
    assert tc.closed_hours(dt.datetime(2026, 12, 10, 12, 10, tzinfo=UTC))[-1] == hour(10)


def test_TCOL_02_the_batch_of_a_ping_address():
    """TCOL.02 — the batch is the JSON object in p_d. Anything else gives no batch."""
    assert tc.batch_of(ping(VIEW)) == VIEW
    assert tc.batch_of(f"{BASE}") is None
    assert tc.batch_of(ping("not json")) is None
    assert tc.batch_of(ping([1, 2])) is None
    long = {
        "form": "ranklist",
        "place": "page",
        "device": "phone",
        "items": [{"n": "x" * 30, "a": "use", "c": 1}] * 300,
    }
    assert tc.batch_of(ping(long)) is None  # longer than MAX_URL_CHARS: never from our page


def test_TCOL_03_one_write_with_each_new_hour_and_its_batches():
    """TCOL.03 — the hours in tbl_telemetry_hour are not read again; the other hours
    go in one write, with their batches; a bad address is counted, not sent."""
    reader = FakeReader(
        {
            hour(9): [
                line(hour(9), 5, VIEW),
                line(hour(9), 50, USE),
                {"timestamp": hour(9).isoformat(), "url": BASE},
            ],
            hour(10): [line(hour(10), 1, VIEW)],
            hour(11): [line(hour(11), 59, USE)],
        }
    )
    db = FakeDb(done={hour(10)})
    report = tc.collect(db, reader, ref="example-ref", now=NOW)
    assert [c[1] for c in reader.calls if c[1] in (hour(9), hour(10), hour(11))] == [
        hour(9),
        hour(11),
    ]
    (payload,) = db.writes
    assert payload == {
        "hours": [
            {"at": "2026-12-10T09:00:00Z", "batches": [VIEW, USE]},
            {"at": "2026-12-10T11:00:00Z", "batches": [USE]},
        ]
    }
    assert report == {
        "hours_read": 22,
        "hours_sent": 2,
        "lines": 4,
        "dropped": 1,
        "result": {"hours_written": 2, "hours_skipped": 0, "batches": 3, "refused": 0},
    }


def test_TCOL_04_no_line_no_write():
    """TCOL.04 — a window with no ping sends nothing: no write, no WAL file."""
    db = FakeDb()
    report = tc.collect(db, FakeReader(), ref="example-ref", now=NOW)
    assert db.writes == [] and report["hours_sent"] == 0


def test_TCOL_05_a_line_outside_its_hour_is_not_counted():
    """TCOL.05 — a line at 10:00:00 can come in the read of 09:00 and of 10:00. Each
    line counts only in the hour of its own time."""
    reader = FakeReader({hour(9): [line(hour(9), 60, VIEW), line(hour(9), 30, USE)]})
    db = FakeDb()
    tc.collect(db, reader, ref="example-ref", now=NOW)
    assert db.writes[0]["hours"] == [{"at": "2026-12-10T09:00:00Z", "batches": [USE]}]
    assert tc.parse_time(1_765_357_200_000_000) == dt.datetime(2025, 12, 10, 9, tzinfo=UTC)


def test_TCOL_06_a_failed_read_raises_and_writes_nothing():
    """TCOL.06 — a log read that fails stops the run with no write. The workflow then
    fails and its step "Notify failure" sends the Telegram message."""
    db = FakeDb()
    with pytest.raises(tc.ReadError):
        tc.collect(db, FakeReader(fail=True), ref="example-ref", now=NOW)
    assert db.writes == []


def test_TCOL_07_a_dry_run_reads_and_writes_nothing():
    """TCOL.07 — DRY_RUN: the numbers of the run, and no write."""
    db = FakeDb()
    report = tc.collect(
        db,
        FakeReader({hour(9): [line(hour(9), 5, VIEW)]}),
        ref="example-ref",
        now=NOW,
        dry_run=True,
    )
    assert db.writes == [] and report["hours_sent"] == 1 and report["result"] is None


def test_TCOL_08_the_log_query_reads_only_the_time_and_the_address():
    """TCOL.08 — privacy (plan risk R8): the edge log also holds the IP address and the
    headers of each request. The query selects the time and the address only, of the
    successful GET reads of fn_telemetry_ping."""
    sql = tc.LOG_SQL.lower()
    assert sql.startswith("select timestamp, log_attributes['request.url'] as url from logs")
    for word in (
        "ip",
        "cf_connecting",
        "user_agent",
        "headers",
        "referer",
        "asorganization",
        "city",
    ):
        assert word not in sql.replace("request.url", "").replace("request.path", "").replace(
            "request.method", ""
        )
    assert "'/rest/v1/rpc/fn_telemetry_ping'" in sql and "'get'" in sql and "= 200" in sql
    assert f"limit {tc.ROW_LIMIT}" in sql


class FakeResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> Any:
        return self._body


class FakeHttp:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.calls: list[dict] = []

    def get(self, url: str, *, params: dict, headers: dict, timeout: float) -> FakeResponse:
        self.calls.append({"url": url, "params": params, "headers": headers})
        return self.response


def test_TCOL_09_the_management_log_reader():
    """TCOL.09 — the reader calls the Management API logs endpoint with the SQL and the
    hour; it refuses an error, a status other than 200, and a full page of rows (the
    read could miss lines)."""
    http = FakeHttp(
        FakeResponse(200, {"result": [{"timestamp": "2026-12-10T09:05:00", "url": BASE}]})
    )
    reader = tc.ManagementLogReader("test-token-not-real", http)
    rows = reader.lines("example-ref", hour(9), hour(10))
    assert rows == [{"timestamp": "2026-12-10T09:05:00", "url": BASE}]
    (call,) = http.calls
    assert (
        call["url"] == "https://api.supabase.com/v1/projects/example-ref/analytics/endpoints/logs"
    )
    assert call["params"] == {
        "sql": tc.LOG_SQL,
        "iso_timestamp_start": "2026-12-10T09:00:00Z",
        "iso_timestamp_end": "2026-12-10T10:00:00Z",
    }
    assert call["headers"]["Authorization"] == "Bearer test-token-not-real"
    for bad in (
        FakeResponse(500, {}),
        FakeResponse(200, {"error": "bad sql"}),
        FakeResponse(200, {"result": [{"timestamp": "t", "url": BASE}] * tc.ROW_LIMIT}),
    ):
        with pytest.raises(tc.ReadError):
            tc.ManagementLogReader("t", FakeHttp(bad)).lines("example-ref", hour(9), hour(10))


def test_TCOL_10_the_workflow_runs_four_times_a_day_for_cert_and_prod():
    """TCOL.10 — D2: four runs a day, off the hour (WFCRON.01). One job for CERT and one
    for PROD, each in the write lane of its environment, with a Telegram message when
    it fails. The service role key, the reference and the access token come from secrets."""
    wf = yaml.safe_load(
        (ROOT / ".github/workflows/telemetry-collect.yml").read_text(encoding="utf-8")
    )
    on = wf.get("on") or wf.get(True)
    (cron,) = [s["cron"] for s in on["schedule"]]
    minute, hours = cron.split()[:2]
    assert minute != "0" and len(hours.split(",")) == 4
    assert "workflow_dispatch" in on
    for env in ("cert", "prod"):
        job = wf["jobs"][env]
        assert (
            job["concurrency"]["group"] == f"{env}-write" and job["concurrency"]["queue"] == "max"
        )
        steps = {s.get("name"): s for s in job["steps"]}
        run_env = steps["Collect the telemetry of the closed hours"]["env"]
        assert (
            run_env["SUPABASE_KEY"] == f"${{{{ secrets.SUPABASE_{env.upper()}_SERVICE_ROLE_KEY }}}}"
        )
        assert run_env["SUPABASE_REF"] == f"${{{{ secrets.SUPABASE_{env.upper()}_REF }}}}"
        assert run_env["SUPABASE_ACCESS_TOKEN"] == "${{ secrets.SUPABASE_ACCESS_TOKEN }}"
        assert steps["Notify failure"]["if"] == "failure()"
