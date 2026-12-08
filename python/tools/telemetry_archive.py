"""The monthly move of the telemetry days that are older than the window.

ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
rev 4, decision S2 A, release 3. The pattern is the audit move of ADR-125
(python/tools/audit_archive.py):

1. Read the lines of one old day (fn_telemetry_archive_days), in pages.
2. Write the lines to a gzip file, and a manifest with the count and the MD5.
3. Read the file back. If it is not the file written, stop: no row is deleted.
4. The database deletes the rows of the day only for the same count and MD5
   (fn_telemetry_archive_delete).

The files are in the private bucket telemetry-archive (CERT and PROD), or in a
folder (LOCAL):  telemetry/YYYY-MM/YYYY-MM-DD.jsonl.gz  and  .json

    python -m python.tools.telemetry_archive plan
    python -m python.tools.telemetry_archive --target storage archive --apply
    python -m python.tools.telemetry_archive --target local --dir ~/tm archive --apply

Tests: python/tests/test_telemetry_archive.py (TMARCH.01–08).
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from python.tools.audit_archive import (
    ArchiveMismatch,
    LocalTarget,
    Notifier,
    StorageTarget,
    Target,
    _md5,
)

__all__ = ["ArchiveMismatch", "DayReport", "LocalTarget", "archive", "read_day"]

BUCKET = "telemetry-archive"
ROOT = "telemetry"
# PostgREST gives at most 1,000 rows in one answer (max-rows).
PAGE = 1000
TABLES = ("tbl_telemetry_view", "tbl_telemetry_count")


@dataclass(frozen=True)
class DayReport:
    day: date
    n_rows: int
    n_bytes: int


def _paths(day: date) -> tuple[str, str]:
    stem = f"{ROOT}/{day.isoformat()[:7]}/{day.isoformat()}"
    return f"{stem}.jsonl.gz", f"{stem}.json"


def _keep_days(db: Any) -> int:
    return int(db.rpc("fn_telemetry_size", {}).execute().data["keep_days"])


def _oldest(db: Any, cutoff: date) -> date | None:
    """The oldest day before the cutoff that has a row in one of the two tables."""
    days = []
    for table in TABLES:
        rows = (
            db.table(table)
            .select("dt_day")
            .lt("dt_day", cutoff.isoformat())
            .order("dt_day")
            .limit(1)
            .execute()
            .data
            or []
        )
        days += [date.fromisoformat(str(r["dt_day"])[:10]) for r in rows]
    return min(days) if days else None


def _lines(db: Any, day: date) -> list[str]:
    """The lines of one old day, in the order of the database. The database
    computes its MD5 over the same order, so the tool does not sort them."""
    out: list[str] = []
    while True:
        page = (
            db.rpc("fn_telemetry_archive_days", {"p_day": day.isoformat()})
            .order("line")
            .range(len(out), len(out) + PAGE - 1)
            .execute()
            .data
            or []
        )
        out += [r["line"] for r in page]
        if len(page) < PAGE:
            return out


def _move(db: Any, target: Target, day: date, lines: list[str], notifier: Notifier) -> int:
    """Write, read back and delete one day. Returns the bytes of text."""
    text = "\n".join(lines).encode("utf-8")
    md5 = _md5(text)
    data_path, manifest_path = _paths(day)
    target.put(data_path, gzip.compress(text, mtime=0))
    target.put(
        manifest_path,
        json.dumps(
            {
                "tables": list(TABLES),
                "day": day.isoformat(),
                "n_rows": len(lines),
                "md5": md5,
                "written": datetime.now(UTC).isoformat(timespec="seconds"),
            },
            indent=2,
        ).encode("utf-8"),
    )

    try:
        back = gzip.decompress(target.get(data_path))
    except (OSError, EOFError) as exc:
        back = repr(exc).encode()
    if back != text:
        message = (
            f"Telemetry archive {day.isoformat()}: the file read back is not the file written "
            f"({data_path}). No row of this day was deleted. The run stopped."
        )
        notifier.error(message)
        raise ArchiveMismatch(message)

    try:
        db.rpc(
            "fn_telemetry_archive_delete",
            {"p_day": day.isoformat(), "p_rows": len(lines), "p_md5": md5},
        ).execute()
    except Exception as exc:
        message = (
            f"Telemetry archive {day.isoformat()}: the database refused the delete ({exc}). "
            f"The file {data_path} stays. The run stopped."
        )
        notifier.error(message)
        raise ArchiveMismatch(message) from exc
    return len(text)


def archive(
    db: Any, target: Target, *, today: date, apply: bool, notifier: Notifier
) -> list[DayReport]:
    """Move each day older than the window (int_telemetry_keep_days, 62).
    Without `apply`, only report the days. `today` is the day in Warsaw."""
    cutoff = today - timedelta(days=_keep_days(db))
    day = _oldest(db, cutoff)
    report: list[DayReport] = []
    while day is not None and day < cutoff:
        lines = _lines(db, day)
        if lines:
            n_bytes = (
                _move(db, target, day, lines, notifier)
                if apply
                else len("\n".join(lines).encode("utf-8"))
            )
            report.append(DayReport(day, len(lines), n_bytes))
        day += timedelta(days=1)
    return report


def read_day(target: Target, day: date) -> list[dict]:
    """The rows of a day that the move wrote; an empty list if no file has it."""
    data_path, _ = _paths(day)
    if data_path not in target.list(f"{ROOT}/{day.isoformat()[:7]}"):
        return []
    text = gzip.decompress(target.get(data_path)).decode("utf-8")
    return [json.loads(line) for line in text.split("\n") if line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="telemetry_archive",
        description="Move the telemetry days older than the window to compressed files.",
    )
    parser.add_argument("--target", choices=["local", "storage"], default="local")
    parser.add_argument("--dir", help="the folder for --target local")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    p = sub.add_parser("archive")
    p.add_argument("--apply", action="store_true", help="write the files and delete the rows")
    args = parser.parse_args(argv)

    from python.pipeline.db_connector import make_supabase_client
    from python.pipeline.notifications import TelegramNotifier

    db = make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    apply = args.command == "archive" and args.apply
    if not apply:
        target: Target = LocalTarget(args.dir or ".")
    elif args.target == "local":
        if not args.dir:
            sys.exit("--dir is necessary with --target local (a folder outside the repository).")
        target = LocalTarget(args.dir)
    else:
        target = StorageTarget(db, BUCKET)
    today = datetime.now(ZoneInfo("Europe/Warsaw")).date()
    report = archive(db, target, today=today, apply=apply, notifier=notifier)
    print(f"{'Moved' if apply else 'Movable'} telemetry days:")
    for r in report:
        print(f"  {r.day.isoformat()}  {r.n_rows:>7} rows  {r.n_bytes / 1e3:9.1f} kB")
    print(f"  total  {len(report)} days  {sum(r.n_rows for r in report)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
