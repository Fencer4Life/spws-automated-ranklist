"""The Health snapshot: one record of the measured numbers of CERT and PROD each day.

ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
rev 4, release 2. Decisions D10 (an alert 14 days before a secret expires), D12 (one
new step of the job audit of event-close.yml) and D13 (the Size check of ADR-125
stays the one alert for its three values: this step sends nothing for them).
Tests: python/tests/test_health_snapshot.py (HSNAP.01-22).

Each day, for CERT and then PROD, the step:

1. reads the size of the telemetry tables (fn_telemetry_size) and the secrets
   (tbl_health_secret) of the environment,
2. reads the disk and the request counts from the Supabase Management API,
3. writes the snapshot through fn_health_record, which adds fn_size_report and
   fn_health_measure itself; the numbers of steps 2 and 4 go into its detail,
4. sends a Telegram message only when a state changed since the last snapshot:
   the telemetry limit (70 %, 100 %, back below 70 %) and the date of a secret
   (14 days before it, and after it),
5. keeps the WAL file counter (fn_wal_counter) and the WAL files of a day: the
   increase since the previous snapshot, scaled to 24 hours. At WAL_FILES_DAY_ALERT
   a day it sends one message (the ADR-126 amendment of 2026-12-10; each WAL file
   costs 16 MB of disk work, the Disk IO Budget of the compute).

The last run of each active workflow is read once, from the GitHub Actions API,
and kept in both snapshots, with the timer of the workflow file. Each snapshot
also holds the database size and the file size of the other environment, because
the limit of the Free plan is for the two together and the Health dashboard reads
one environment (release 4). A read that fails is kept as an error in the snapshot;
a write that fails sends a Telegram error, and the other environment still runs.
The job log gets numbers only (the log of this repository is public).

Example:
  python -m python.tools.health_snapshot
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

MB = 1_000_000
MANAGEMENT = "https://api.supabase.com/v1/projects"
GITHUB = "https://api.github.com/repos"
SECRET_WINDOW_DAYS = 14  # D10
WARN_SHARE = 70  # S1: the first message at 70 % of the limit
# Plan telemetry-no-visitor-write (signed 2026-12-10), release 1: one message when the
# WAL files of a day reach this value. On 9 Dec 2026 PROD closed 351; the fix expects
# 36 to 123.
WAL_FILES_DAY_ALERT = 200
MIN_WAL_SECONDS = 3600  # two counters closer than one hour give no number
ENVS = ("CERT", "PROD")
ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_FOLDER = ".github/workflows"
CRON_LINE = re.compile(r"""^\s*-\s*cron:\s*['"]?([^'"#\n]+?)['"]?\s*(?:#.*)?$""")


class Http(Protocol):
    def get(self, url: str, *, headers: dict[str, str], timeout: float) -> Any: ...


class Notifier(Protocol):
    def warning(self, message: str) -> None: ...
    def error(self, message: str) -> None: ...


class Db(Protocol):
    def record(self, env: str, api: dict) -> None: ...
    def previous(self, env: str, today: dt.date) -> dict | None: ...
    def secrets(self) -> list[dict]: ...
    def telemetry_size(self) -> dict: ...
    def size_report(self) -> dict: ...
    def wal_counter(self) -> dict: ...
    def previous_wal(self, env: str, today: dt.date) -> dict | None: ...


class ReadError(RuntimeError):
    """An API answered with something other than HTTP 200."""


def _get(http: Http, url: str, headers: dict) -> Any:
    response = http.get(url, headers=headers, timeout=20)
    if response.status_code != 200:
        # The URL is safe to name; the headers hold the token and are never printed.
        raise ReadError(
            f"HTTP {response.status_code} for {url.split('/v1/')[-1].split('/repos/')[-1]}"
        )
    return response.json()


def _error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:200]


def read_management(ref: str, token: str, http: Http) -> dict:
    """The disk, the requests of the last day and the 7-day series of one project."""
    headers = {"Authorization": f"Bearer {token}"}
    base = f"{MANAGEMENT}/{ref}"
    try:
        disk = _get(http, f"{base}/config/disk/util", headers)["metrics"]
        day = _get(http, f"{base}/analytics/endpoints/usage.api-requests-count", headers)
        week = _get(http, f"{base}/analytics/endpoints/usage.api-counts?interval=7day", headers)
    except Exception as exc:  # noqa: BLE001 - a failed read is kept, never raised
        return {"error": _error(exc)}
    return {
        "disk_used_bytes": int(disk["fs_used_bytes"]),
        "disk_size_bytes": int(disk["fs_size_bytes"]),
        "requests_day": int(day["result"][0]["count"]) if day.get("result") else 0,
        "requests_7day": [
            {
                "day": row["timestamp"][:10],
                "rest": int(row.get("total_rest_requests", 0)),
                "auth": int(row.get("total_auth_requests", 0)),
                "storage": int(row.get("total_storage_requests", 0)),
                "realtime": int(row.get("total_realtime_requests", 0)),
            }
            for row in week.get("result", [])
        ],
    }


def workflow_timers(path: str, root: Path = ROOT) -> list[str]:
    """Each `cron` line of one workflow file. No file, or no timer: an empty list."""
    file = (root / path).resolve()
    folder = (root / WORKFLOW_FOLDER).resolve()
    if file.parent != folder or not file.is_file():
        return []
    timers: list[str] = []
    for line in file.read_text(encoding="utf-8").splitlines():
        found = CRON_LINE.match(line)
        if found:
            timers.append(found.group(1).strip())
    return timers


def read_workflows(repo: str, token: str, http: Http, root: Path = ROOT) -> list[dict]:
    """The last run of each active workflow of the repository, and its timer."""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    try:
        listed = _get(http, f"{GITHUB}/{repo}/actions/workflows?per_page=100", headers)["workflows"]
        runs: list[dict] = []
        for wf in listed:
            if wf.get("state") != "active":
                continue
            last = _get(
                http, f"{GITHUB}/{repo}/actions/workflows/{wf['id']}/runs?per_page=1", headers
            )
            for run in last.get("workflow_runs", [])[:1]:
                runs.append(
                    {
                        "workflow": wf["path"].rsplit("/", 1)[-1],
                        "name": wf["name"],
                        "conclusion": run.get("conclusion") or run.get("status"),
                        "at": run["created_at"],
                        "url": run["html_url"],
                        "timer": workflow_timers(wf["path"], root),
                    }
                )
        return runs
    except Exception as exc:  # noqa: BLE001 - a failed read is kept, never raised
        return [{"error": _error(exc)}]


def _telemetry_level(share: float) -> int:
    return 2 if share >= 100 else 1 if share >= WARN_SHARE else 0


def _secret_level(days_left: int) -> int:
    return 2 if days_left < 0 else 1 if days_left <= SECRET_WINDOW_DAYS else 0


def evaluate(
    env: str, telemetry: dict, secrets: list[dict], previous: dict | None, today: dt.date
) -> tuple[dict, list[str]]:
    """The alert state of today, and one message for each state that changed."""
    before = previous or {}
    messages: list[str] = []

    limit_mb = int(telemetry["limit_kb"]) / 1000
    size_mb = int(telemetry["bytes"]) / MB
    share = 100 * size_mb / limit_mb if limit_mb else 0
    level = _telemetry_level(share)
    if level != int(before.get("telemetry", 0)):
        head = (
            f"Telemetry on {env}: {size_mb:.1f} MB, {share:.0f} % of the limit of {limit_mb:g} MB."
        )
        if level == 2:
            messages.append(
                head + " The write function makes no new rows now; the counts that exist still add."
            )
        elif level == 1:
            messages.append(head + " At 100 % new rows stop.")
        else:
            messages.append(head + f" It is back below {WARN_SHARE} %.")

    secret_state: dict[str, int] = {}
    seen = before.get("secrets") or {}
    for row in secrets:
        name = row["txt_name"]
        expires = dt.date.fromisoformat(str(row["dt_expires"])[:10])
        days_left = (expires - today).days
        slevel = _secret_level(days_left)
        secret_state[name] = slevel
        if slevel > int(seen.get(name, 0)):
            if slevel == 2:
                messages.append(
                    f"Secret {name} on {env}: it expired on {expires.isoformat()}. Replace it."
                )
            else:
                messages.append(
                    f"Secret {name} on {env}: it expires on {expires.isoformat()}, in {days_left} days."
                )
    return {"telemetry": level, "secrets": secret_state}, messages


def wal_files_day(now: dict, before: dict | None) -> int | None:
    """The WAL files of one day: the increase of the counter, scaled to 24 hours.

    None when there is no previous counter, when the counter went back (a reset of
    the statistics), or when the two counters are less than one hour apart.
    """
    if not before or "archived" not in before or "at" not in before:
        return None
    seconds = (
        dt.datetime.fromisoformat(str(now["at"])) - dt.datetime.fromisoformat(str(before["at"]))
    ).total_seconds()
    files = int(now["archived"]) - int(before["archived"])
    if seconds < MIN_WAL_SECONDS or files < 0:
        return None
    return round(files * 86_400 / seconds)


def read_wal(db: Db, env: str, today: dt.date) -> dict:
    """The WAL counter of today with the files of a day. A read that fails is kept."""
    try:
        now = dict(db.wal_counter())
        now["files_day"] = wal_files_day(now, db.previous_wal(env, today))
        return now
    except Exception as exc:  # noqa: BLE001 - the counter is an extra; the snapshot still runs
        return {"error": _error(exc)}


def evaluate_wal(env: str, wal: dict, previous: dict | None) -> tuple[int, list[str]]:
    """The WAL alert state of today, and one message when it changed."""
    before = int((previous or {}).get("wal", 0))
    files = wal.get("files_day")
    if files is None:
        return before, []
    level = 1 if files >= WAL_FILES_DAY_ALERT else 0
    if level == before:
        return level, []
    if level:
        return level, [
            f"WAL files on {env}: {files} a day, the alert is at {WAL_FILES_DAY_ALERT}. "
            "Each file costs 16 MB of disk work (the Disk IO Budget). See the Health dashboard."
        ]
    return level, [f"WAL files on {env}: {files} a day, back below {WAL_FILES_DAY_ALERT}."]


def read_sizes(dbs: Mapping[str, Db]) -> dict[str, dict]:
    """The size report of each environment. A read that fails leaves that one out."""
    sizes: dict[str, dict] = {}
    for env in ENVS:
        try:
            sizes[env] = dbs[env].size_report()
        except Exception:  # noqa: BLE001 - the other size is an extra; the snapshot still runs
            continue
    return sizes


def peer_size(env: str, sizes: Mapping[str, dict]) -> dict | None:
    """The database size and the file size of the other environment."""
    for other in ENVS:
        if other != env and other in sizes:
            return {
                "env": other,
                "db_bytes": int(sizes[other].get("db_bytes") or 0),
                "files_bytes": int(sizes[other].get("files_bytes") or 0),
            }
    return None


def _line(env: str, management: dict, telemetry: dict, workflows: list[dict]) -> str:
    """Numbers only, for the public job log."""
    limit_mb = int(telemetry["limit_kb"]) / 1000
    size_mb = int(telemetry["bytes"]) / MB
    share = 100 * size_mb / limit_mb if limit_mb else 0
    if "error" in management:
        api = "Management API: not read"
    else:
        api = (
            f"disk {management['disk_used_bytes'] / MB:.0f} MB of {management['disk_size_bytes'] / MB:.0f} MB, "
            f"{management['requests_day']} requests in the last day"
        )
    failed = sum(1 for w in workflows if w.get("conclusion") == "failure")
    return (
        f"{env}: {api}, telemetry {size_mb:.2f} MB ({share:.0f} % of {limit_mb:g} MB), "
        f"{failed} workflow(s) failed in their last run."
    )


def snapshot(
    dbs: Mapping[str, Db],
    *,
    refs: dict[str, str],
    token: str,
    repo: str,
    gh_token: str,
    http: Http,
    notifier: Notifier,
    today: dt.date,
    dry_run: bool = False,
) -> int:
    """Measure, write and alert for each environment. 1 when a write failed."""
    workflows = read_workflows(repo, gh_token, http)
    sizes = read_sizes(dbs)
    failed = 0
    for env in ENVS:
        db = dbs[env]
        try:
            management = read_management(refs[env], token, http)
            telemetry = db.telemetry_size()
            previous = db.previous(env, today)
            state, messages = evaluate(env, telemetry, db.secrets(), previous, today)
            wal = read_wal(db, env, today)
            state["wal"], wal_messages = evaluate_wal(env, wal, previous)
            messages += wal_messages
            line = _line(env, management, telemetry, workflows)
            if dry_run:
                print(f"{line} Dry run: nothing written, {len(messages)} message(s) not sent.")
                continue
            api = {
                "management": management,
                "workflows": workflows,
                "alert_state": state,
                "wal": wal,
            }
            peer = peer_size(env, sizes)
            if peer:
                api["peer"] = peer
            db.record(env, api)
            for message in messages:
                notifier.warning(message)
            print(f"{line} Snapshot written, {len(messages)} message(s) sent.")
        except Exception as exc:  # noqa: BLE001 - one environment never stops the other
            failed += 1
            print(f"{env}: Health snapshot FAILED ({type(exc).__name__}).")
            if not dry_run:
                notifier.error(f"Health snapshot of {env} FAILED: {_error(exc)}")
    return 1 if failed else 0


class SupabaseDb:
    """One environment, through its service role key."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def record(self, env: str, api: dict) -> None:
        self._client.rpc("fn_health_record", {"p_env": env, "p_api": api}).execute()

    def previous(self, env: str, today: dt.date) -> dict | None:
        rows = (
            self._client.table("tbl_health_snapshot")
            .select("dt_day,jsonb_detail")
            .eq("txt_env", env)
            .lt("dt_day", today.isoformat())
            .order("dt_day", desc=True)
            .limit(1)
            .execute()
            .data
        )
        if not rows:
            return None
        return (rows[0].get("jsonb_detail") or {}).get("api", {}).get("alert_state")

    def secrets(self) -> list[dict]:
        return list(
            self._client.table("tbl_health_secret").select("txt_name,dt_expires").execute().data
        )

    def telemetry_size(self) -> dict:
        return dict(self._client.rpc("fn_telemetry_size", {}).execute().data)

    def size_report(self) -> dict:
        return dict(self._client.rpc("fn_size_report", {}).execute().data)

    def wal_counter(self) -> dict:
        return dict(self._client.rpc("fn_wal_counter", {}).execute().data)

    def previous_wal(self, env: str, today: dt.date) -> dict | None:
        rows = (
            self._client.table("tbl_health_snapshot")
            .select("dt_day,jsonb_detail")
            .eq("txt_env", env)
            .lt("dt_day", today.isoformat())
            .order("dt_day", desc=True)
            .limit(1)
            .execute()
            .data
        )
        if not rows:
            return None
        wal = (rows[0].get("jsonb_detail") or {}).get("api", {}).get("wal")
        return wal if isinstance(wal, dict) and "error" not in wal else None


def main() -> int:
    import httpx
    from python.pipeline.db_connector import make_supabase_client
    from python.pipeline.notifications import TelegramNotifier
    from python.supabase_token import supabase_access_token

    dbs: dict[str, Db] = {
        env: SupabaseDb(
            make_supabase_client(
                os.environ[f"SUPABASE_{env}_URL"], os.environ[f"SUPABASE_{env}_KEY"]
            )
        )
        for env in ENVS
    }
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    with httpx.Client() as http:
        return snapshot(
            dbs,
            refs={env: os.environ[f"SUPABASE_{env}_REF"] for env in ENVS},
            token=supabase_access_token() or "",
            repo=os.environ.get("GITHUB_REPOSITORY", ""),
            gh_token=os.environ.get("GITHUB_TOKEN", ""),
            http=http,
            notifier=notifier,
            today=dt.datetime.now(ZoneInfo("Europe/Warsaw")).date(),
            dry_run=os.environ.get("DRY_RUN") == "true",
        )


if __name__ == "__main__":
    sys.exit(main())
