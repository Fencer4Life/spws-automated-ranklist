"""HSNAP.01–18 — the Health snapshot step of the daily job `audit`.

ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
rev 4, release 2; decisions D10 (an alert 14 days before a secret expires), D12
(one new step of the job audit of event-close.yml) and D13 (the Size check of
ADR-125 stays the one alert for its three values).

For CERT and then PROD the step reads the Management API (the disk and the
request counts), reads the last run of each workflow once, writes one snapshot
through fn_health_record, and sends a Telegram message only when a state
changes: the telemetry limit at 70 % and at 100 %, and a secret 14 days before
its date and after it. Every number here is invented, in the shape that the
Management API gave in release 0.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
import yaml

from python.tools import health_snapshot as hs

ROOT = Path(__file__).resolve().parents[2]
TODAY = dt.date(2027, 3, 10)


# --- fakes ---------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> Any:
        return self._body


class FakeHttp:
    """Answers by the end of the URL; records each URL and each header set."""

    def __init__(self, answers: dict[str, FakeResponse]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def get(self, url: str, headers: dict | None = None, **_: Any) -> FakeResponse:
        self.calls.append((url, headers or {}))
        for end, answer in self.answers.items():
            if url.split("?")[0].endswith(end) or url.endswith(end):
                return answer
        return FakeResponse(404, {"message": "not found"})


def management_answers(used: int = 350_000_000, day: int = 2063) -> dict[str, FakeResponse]:
    return {
        "config/disk/util": FakeResponse(
            200,
            {
                "timestamp": "2027-03-10T04:17:00Z",
                "metrics": {
                    "fs_size_bytes": 8_000_000_000,
                    "fs_avail_bytes": 7_600_000_000,
                    "fs_used_bytes": used,
                },
            },
        ),
        "usage.api-requests-count": FakeResponse(200, {"result": [{"count": day}]}),
        "usage.api-counts?interval=7day": FakeResponse(
            200,
            {
                "result": [
                    {
                        "timestamp": "2027-03-03T00:00:00",
                        "total_rest_requests": 25,
                        "total_auth_requests": 1,
                        "total_storage_requests": 0,
                        "total_realtime_requests": 0,
                    },
                    {
                        "timestamp": "2027-03-04T00:00:00",
                        "total_rest_requests": 31,
                        "total_auth_requests": 0,
                        "total_storage_requests": 2,
                        "total_realtime_requests": 0,
                    },
                ]
            },
        ),
    }


def github_answers() -> dict[str, FakeResponse]:
    return {
        "/actions/workflows": FakeResponse(
            200,
            {
                "workflows": [
                    {"id": 1, "name": "CI", "path": ".github/workflows/ci.yml", "state": "active"},
                    {
                        "id": 2,
                        "name": "Daily Event Close",
                        "path": ".github/workflows/event-close.yml",
                        "state": "active",
                    },
                    {
                        "id": 3,
                        "name": "Old",
                        "path": ".github/workflows/old.yml",
                        "state": "disabled_manually",
                    },
                ]
            },
        ),
        "/workflows/1/runs": FakeResponse(
            200,
            {
                "workflow_runs": [
                    {
                        "conclusion": "success",
                        "status": "completed",
                        "created_at": "2027-03-09T20:00:00Z",
                        "html_url": "https://example.invalid/r/1",
                    }
                ]
            },
        ),
        "/workflows/2/runs": FakeResponse(
            200,
            {
                "workflow_runs": [
                    {
                        "conclusion": "failure",
                        "status": "completed",
                        "created_at": "2027-03-10T04:17:00Z",
                        "html_url": "https://example.invalid/r/2",
                    }
                ]
            },
        ),
    }


class FakeDb:
    def __init__(
        self,
        env: str,
        *,
        telemetry_kb: float = 100,
        limit_kb: int = 10_000,
        previous: dict | None = None,
        secrets: list[dict] | None = None,
        fail: bool = False,
    ) -> None:
        self.env = env
        self.telemetry_kb = telemetry_kb
        self.limit_kb = limit_kb
        self.previous_state = previous
        self.secret_rows = secrets or []
        self.fail = fail
        self.recorded: list[tuple[str, dict]] = []
        self.size: dict | None = {"db_bytes": 400_000_000, "limit_db_mb": 250}
        # The WAL file counter of today and the one of the previous snapshot.
        self.wal: dict | None = {"archived": 1_000, "at": "2026-12-10T05:00:00+00:00"}
        self.previous_wal_counter: dict | None = None

    def record(self, env: str, api: dict) -> None:
        if self.fail:
            raise RuntimeError("the database refused the write")
        self.recorded.append((env, api))

    def previous(self, env: str, today: dt.date) -> dict | None:
        return self.previous_state

    def secrets(self) -> list[dict]:
        return self.secret_rows

    def telemetry_size(self) -> dict:
        return {"bytes": int(self.telemetry_kb * 1000), "limit_kb": self.limit_kb}

    def size_report(self) -> dict:
        if self.size is None:
            raise RuntimeError("the size report was refused")
        return self.size

    def wal_counter(self) -> dict:
        if self.wal is None:
            raise RuntimeError("the WAL counter was refused")
        return self.wal

    def previous_wal(self, env: str, today: dt.date) -> dict | None:
        return self.previous_wal_counter


class FakeNotifier:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def warning(self, message: str) -> None:
        self.warnings.append(message)

    def error(self, message: str) -> None:
        self.errors.append(message)


def run(
    dbs: dict[str, FakeDb],
    *,
    dry_run: bool = False,
    mgmt: FakeHttp | None = None,
    notifier: FakeNotifier | None = None,
) -> tuple[int, FakeNotifier, FakeHttp]:
    notifier = notifier or FakeNotifier()
    http = mgmt or FakeHttp(management_answers() | github_answers())
    code = hs.snapshot(
        dbs,
        refs={"CERT": "certref", "PROD": "prodref"},
        token="test-token-not-real",
        repo="o/r",
        gh_token="gh-test-token",
        http=http,
        notifier=notifier,
        today=TODAY,
        dry_run=dry_run,
    )
    return code, notifier, http


def two(**kw: Any) -> dict[str, FakeDb]:
    return {"CERT": FakeDb("CERT", **kw), "PROD": FakeDb("PROD", **kw)}


# --- reading ------------------------------------------------------------------


def test_HSNAP_01_the_management_numbers():
    """HSNAP.01 — the disk, the requests of the last day and the 7-day series."""
    numbers = hs.read_management(
        "prodref", "t", FakeHttp(management_answers(used=350_000_000, day=14_623))
    )
    assert numbers["disk_used_bytes"] == 350_000_000
    assert numbers["disk_size_bytes"] == 8_000_000_000
    assert numbers["requests_day"] == 14_623
    assert numbers["requests_7day"][1] == {
        "day": "2027-03-04",
        "rest": 31,
        "auth": 0,
        "storage": 2,
        "realtime": 0,
    }


def test_HSNAP_02_a_failed_management_read_is_kept_not_raised():
    """HSNAP.02 — a refused read becomes an error in the numbers; the snapshot is still written."""
    numbers = hs.read_management("prodref", "t", FakeHttp({}))
    assert "error" in numbers
    dbs = two()
    code, _, _ = run(dbs, mgmt=FakeHttp(github_answers()))
    assert code == 0
    assert "error" in dbs["PROD"].recorded[0][1]["management"]


def test_HSNAP_03_the_last_run_of_each_active_workflow(tmp_path: Path):
    """HSNAP.03 — one line for each active workflow: its last conclusion, time and link."""
    runs = hs.read_workflows("o/r", "gh", FakeHttp(github_answers()), root=tmp_path)
    assert runs == [
        {
            "workflow": "ci.yml",
            "name": "CI",
            "conclusion": "success",
            "at": "2027-03-09T20:00:00Z",
            "url": "https://example.invalid/r/1",
            "timer": [],
        },
        {
            "workflow": "event-close.yml",
            "name": "Daily Event Close",
            "conclusion": "failure",
            "at": "2027-03-10T04:17:00Z",
            "url": "https://example.invalid/r/2",
            "timer": [],
        },
    ]


def test_HSNAP_17_the_timer_of_each_workflow(tmp_path: Path):
    """HSNAP.17 — release 4: the tab System shows the timer of a workflow. The step reads
    each `cron` line of the workflow file when it runs, so no copy of a timer goes
    out of date. A workflow with no timer, or with no file, has an empty list."""
    folder = tmp_path / ".github" / "workflows"
    folder.mkdir(parents=True)
    (folder / "ci.yml").write_text("on:\n  push:\n    branches: [main]\n")
    (folder / "event-close.yml").write_text(
        "on:\n  schedule:\n"
        "    - cron: '17 4 * * *'  # each day\n"
        '    - cron: "47 16 * * 1-5"\n'
        "    # - cron: '0 0 * * *'\n"
        "  workflow_dispatch:\n"
    )
    runs = hs.read_workflows("o/r", "gh", FakeHttp(github_answers()), root=tmp_path)
    assert [r["timer"] for r in runs] == [[], ["17 4 * * *", "47 16 * * 1-5"]]
    # the real file of the daily job has its timer
    real = hs.workflow_timers(".github/workflows/event-close.yml", ROOT)
    assert len(real) >= 1 and all(len(t.split()) == 5 for t in real)
    # a path that leaves the folder of the workflows is never read
    assert hs.workflow_timers("../../etc/passwd", tmp_path) == []


def test_HSNAP_18_each_snapshot_holds_the_size_of_the_other_environment():
    """HSNAP.18 — release 4: the limit of the Free plan is for CERT and PROD together,
    and the dashboard reads one environment. Each snapshot thus holds the database
    size and the file size of the other environment. A size read that fails leaves
    the numbers out, and the snapshot is still written."""
    dbs = two()
    dbs["CERT"].size = {"db_bytes": 88_000_000, "files_bytes": 3_000_000}
    dbs["PROD"].size = {"db_bytes": 70_000_000, "files_bytes": 5_000_000}
    code, _, _ = run(dbs)
    assert code == 0
    assert dbs["PROD"].recorded[0][1]["peer"] == {
        "env": "CERT",
        "db_bytes": 88_000_000,
        "files_bytes": 3_000_000,
    }
    assert dbs["CERT"].recorded[0][1]["peer"] == {
        "env": "PROD",
        "db_bytes": 70_000_000,
        "files_bytes": 5_000_000,
    }

    dbs = two()
    dbs["CERT"].size = None  # the read of CERT fails
    code, notifier, _ = run(dbs)
    assert code == 0 and notifier.errors == []
    assert "peer" not in dbs["PROD"].recorded[0][1]
    assert dbs["CERT"].recorded[0][1]["peer"]["env"] == "PROD"


def test_HSNAP_04_one_snapshot_for_each_environment():
    """HSNAP.04 — CERT, then PROD; each gets its own Management numbers and the same runs."""
    dbs = two()
    code, _, http = run(dbs)
    assert code == 0
    assert [e for e, _ in dbs["CERT"].recorded] == ["CERT"]
    assert [e for e, _ in dbs["PROD"].recorded] == ["PROD"]
    api = dbs["PROD"].recorded[0][1]
    assert set(api) >= {"management", "workflows", "alert_state"}
    assert len(api["workflows"]) == 2
    urls = [u for u, _ in http.calls]
    assert any("/projects/certref/" in u for u in urls) and any(
        "/projects/prodref/" in u for u in urls
    )
    assert sum("/actions/workflows" in u and "/runs" not in u for u in urls) == 1


def test_HSNAP_05_one_failed_environment_does_not_stop_the_other():
    """HSNAP.05 — CERT fails, PROD is still written; one Telegram error; exit 1."""
    dbs = {"CERT": FakeDb("CERT", fail=True), "PROD": FakeDb("PROD")}
    code, notifier, _ = run(dbs)
    assert code == 1
    assert len(dbs["PROD"].recorded) == 1
    assert len(notifier.errors) == 1 and "CERT" in notifier.errors[0]


# --- the telemetry limit (S1) ---------------------------------------------------


def test_HSNAP_06_below_70_percent_no_message():
    """HSNAP.06 — 50 % of the limit: nothing is sent."""
    _, notifier, _ = run(two(telemetry_kb=5_000))
    assert notifier.warnings == []


def test_HSNAP_07_at_70_percent_one_message():
    """HSNAP.07 — the first day at 70 %: one message with the size, the share and the limit."""
    dbs = {"CERT": FakeDb("CERT"), "PROD": FakeDb("PROD", telemetry_kb=7_100)}
    _, notifier, _ = run(dbs)
    (message,) = notifier.warnings
    assert "PROD" in message and "71 %" in message and "10 MB" in message
    assert dbs["PROD"].recorded[0][1]["alert_state"]["telemetry"] == 1


def test_HSNAP_08_the_same_state_sends_nothing_again():
    """HSNAP.08 — still at 70 % the next day: the state did not change, nothing is sent."""
    previous = {"telemetry": 1, "secrets": {}}
    _, notifier, _ = run(two(telemetry_kb=7_500, previous=previous))
    assert notifier.warnings == []


def test_HSNAP_09_at_the_limit_one_message():
    """HSNAP.09 — 100 %: one message that says new rows stop."""
    _, notifier, _ = run(
        {
            "CERT": FakeDb("CERT"),
            "PROD": FakeDb("PROD", telemetry_kb=10_000, previous={"telemetry": 1}),
        }
    )
    (message,) = notifier.warnings
    assert "100 %" in message and "no new" in message


def test_HSNAP_10_back_below_70_percent_one_message():
    """HSNAP.10 — the state falls back: one message, then quiet."""
    _, notifier, _ = run(
        {
            "CERT": FakeDb("CERT"),
            "PROD": FakeDb("PROD", telemetry_kb=3_000, previous={"telemetry": 2}),
        }
    )
    (message,) = notifier.warnings
    assert "below 70 %" in message


# --- the dates of the secrets (D10) ---------------------------------------------


def test_HSNAP_11_a_secret_14_days_before_its_date():
    """HSNAP.11 — 14 days before the date: one message; the next day nothing again."""
    secret = [{"txt_name": "GH_DISPATCH_PAT", "dt_expires": "2027-03-24"}]
    dbs = {"CERT": FakeDb("CERT"), "PROD": FakeDb("PROD", secrets=secret)}
    _, notifier, _ = run(dbs)
    (message,) = notifier.warnings
    assert "GH_DISPATCH_PAT" in message and "2027-03-24" in message and "14 days" in message
    state = dbs["PROD"].recorded[0][1]["alert_state"]
    _, again, _ = run(
        {"CERT": FakeDb("CERT"), "PROD": FakeDb("PROD", secrets=secret, previous=state)}
    )
    assert again.warnings == []


def test_HSNAP_12_a_secret_after_its_date():
    """HSNAP.12 — the date has passed: one message that the secret expired."""
    secret = [{"txt_name": "GH_DISPATCH_PAT", "dt_expires": "2027-03-01"}]
    _, notifier, _ = run(
        {
            "CERT": FakeDb("CERT"),
            "PROD": FakeDb("PROD", secrets=secret, previous={"secrets": {"GH_DISPATCH_PAT": 1}}),
        }
    )
    (message,) = notifier.warnings
    assert "expired" in message


def test_HSNAP_13_no_message_for_the_values_of_the_size_check():
    """HSNAP.13 — D13: the databases are above the Size check limit (400 MB of 250 MB),
    and the Health snapshot sends nothing for it; the Size check of ADR-125 does."""
    _, notifier, _ = run(two())
    assert notifier.warnings == []


# --- safety -------------------------------------------------------------------


def test_HSNAP_14_a_dry_run_writes_and_sends_nothing():
    """HSNAP.14 — the manual dry run of event-close.yml: it reads, writes nothing, sends nothing."""
    dbs = two(telemetry_kb=9_000)
    code, notifier, _ = run(dbs, dry_run=True)
    assert code == 0
    assert dbs["CERT"].recorded == [] and dbs["PROD"].recorded == []
    assert notifier.warnings == [] and notifier.errors == []


def test_HSNAP_15_the_log_holds_numbers_and_no_token(capsys: pytest.CaptureFixture[str]):
    """HSNAP.15 — the public job log gets numbers only: never a token."""
    run(two())
    out = capsys.readouterr().out
    assert "PROD" in out and "MB" in out
    assert "test-token-not-real" not in out and "gh-test-token" not in out


def test_HSNAP_16_the_step_in_the_job_audit():
    """HSNAP.16 — D12: the step "Write the Health snapshot" runs in the job audit of
    event-close.yml, after the Size check, with the Management token, the refs, the
    service keys and a GitHub token that reads Actions; the job reads Actions only."""
    wf = yaml.safe_load((ROOT / ".github/workflows/event-close.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["audit"]
    names = [s.get("name") for s in job["steps"]]
    assert names.index("Write the Health snapshot") > names.index("Check the database size")
    step = job["steps"][names.index("Write the Health snapshot")]
    assert step["run"].strip().startswith("python -m python.tools.health_snapshot")
    assert set(step["env"]) >= {
        "SUPABASE_ACCESS_TOKEN",
        "SUPABASE_CERT_REF",
        "SUPABASE_PROD_REF",
        "SUPABASE_CERT_URL",
        "SUPABASE_CERT_KEY",
        "SUPABASE_PROD_URL",
        "SUPABASE_PROD_KEY",
        "GITHUB_TOKEN",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "DRY_RUN",
    }
    assert job["permissions"] == {"contents": "read", "actions": "read"}


def test_HSNAP_16b_the_private_bucket_of_the_telemetry_files():
    """HSNAP.16b — the bucket telemetry-archive comes one release before the move that
    writes to it (ADR-109), and it is private."""
    migration = next((ROOT / "supabase/migrations").glob("*_telemetry_archive_bucket.sql"))
    text = migration.read_text(encoding="utf-8")
    assert "'telemetry-archive', 'telemetry-archive', false" in text


# --- the WAL files of a day (plan telemetry-no-visitor-write, release 1) ---------


def test_HSNAP_19_the_snapshot_holds_the_wal_counter_and_the_files_of_a_day():
    """HSNAP.19 — the step reads the WAL file counter (fn_wal_counter) and keeps it in
    the snapshot. With the counter of the previous snapshot, it gives the WAL files of
    one day: the increase, scaled to 24 hours."""
    dbs = two()
    dbs["PROD"].previous_wal_counter = {"archived": 700, "at": "2026-12-09T05:00:00+00:00"}
    dbs["PROD"].wal = {"archived": 1_051, "at": "2026-12-10T05:00:00+00:00"}
    code, _, _ = run(dbs)
    assert code == 0
    wal = dbs["PROD"].recorded[0][1]["wal"]
    assert wal["archived"] == 1_051 and wal["at"] == "2026-12-10T05:00:00+00:00"
    assert wal["files_day"] == 351

    # 12 hours: 100 files are 200 a day.
    dbs = two()
    dbs["CERT"].previous_wal_counter = {"archived": 900, "at": "2026-12-09T17:00:00+00:00"}
    run(dbs)
    assert dbs["CERT"].recorded[0][1]["wal"]["files_day"] == 200


def test_HSNAP_20_no_files_of_a_day_without_a_good_previous_counter():
    """HSNAP.20 — no previous snapshot, a counter that went back (a reset), or less than
    one hour between the two counters: the files of the day are null, and no message."""
    for previous in (
        None,
        {"archived": 5_000, "at": "2026-12-09T05:00:00+00:00"},
        {"archived": 990, "at": "2026-12-10T04:30:00+00:00"},
    ):
        dbs = two()
        dbs["PROD"].previous_wal_counter = previous
        _, notifier, _ = run(dbs)
        assert dbs["PROD"].recorded[0][1]["wal"]["files_day"] is None
        assert notifier.warnings == []


def test_HSNAP_21_one_message_when_the_wal_files_pass_the_alert_and_when_they_fall():
    """HSNAP.21 — at the alert value of WAL files a day, one Telegram message; the next
    day at the same state, nothing; back below the alert value, one message."""
    assert hs.WAL_FILES_DAY_ALERT == 200
    dbs = two()
    dbs["PROD"].previous_wal_counter = {"archived": 700, "at": "2026-12-09T05:00:00+00:00"}
    dbs["PROD"].wal = {"archived": 1_051, "at": "2026-12-10T05:00:00+00:00"}
    _, notifier, _ = run(dbs)
    (message,) = notifier.warnings
    assert "PROD" in message and "351" in message and "200" in message
    assert dbs["PROD"].recorded[0][1]["alert_state"]["wal"] == 1

    dbs = two(previous={"telemetry": 0, "secrets": {}, "wal": 1})
    dbs["PROD"].previous_wal_counter = {"archived": 700, "at": "2026-12-09T05:00:00+00:00"}
    dbs["PROD"].wal = {"archived": 1_051, "at": "2026-12-10T05:00:00+00:00"}
    dbs["CERT"].previous_wal_counter = {"archived": 990, "at": "2026-12-09T05:00:00+00:00"}
    _, notifier, _ = run(dbs)
    (message,) = notifier.warnings  # CERT falls below: one message; PROD stays: none
    assert "CERT" in message and "below" in message


def test_HSNAP_22_a_failed_wal_read_is_kept_and_the_snapshot_is_still_written():
    """HSNAP.22 — the WAL counter is an extra: a read that fails is kept as an error,
    the snapshot is written, and no Telegram error goes out."""
    dbs = two()
    dbs["PROD"].wal = None
    code, notifier, _ = run(dbs)
    assert code == 0 and notifier.errors == []
    assert "error" in dbs["PROD"].recorded[0][1]["wal"]
