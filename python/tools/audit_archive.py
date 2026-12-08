"""Move old audit rows to compressed files, and read them back.

Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
signed by the user in chat on 8 Dec 2026. Release 2: D5 option C, D6, and the
answer to Q2 (an erasure request anonymizes the name and keeps the record).
Tests: python/tests/test_audit_archive.py (AUDSZ.21-27b) and
supabase/tests/153_audit_log_archive.sql (AUDSZ.17-20i).

The database decides which rows move (fn_audit_archive_movable). The tool reads
the table in id ranges of CHUNK_IDS ids (fn_audit_archive_bounds), because the
API stops a statement at 8 s. For each month in each id range this tool:

1. reads the movable rows as text lines (fn_audit_archive_page),
2. writes one gzip file of the lines and one manifest,
3. reads the file back and compares the count and the MD5,
4. only then asks the database to delete the same rows
   (fn_audit_archive_delete, which compares the count and the MD5 again).

If a read-back differs, the run deletes nothing, sends one Telegram error and
stops. On CERT and PROD the files go to the private bucket audit-archive. On
LOCAL, where Storage is off (ADR-061), they go to a folder: keep that folder
outside the repository, because the rows hold names and birth years (ADR-078).

Examples:
  python -m python.tools.audit_archive plan
  python -m python.tools.audit_archive archive --target local --dir ~/spws-audit-archive
  python -m python.tools.audit_archive archive --apply --target storage
  python -m python.tools.audit_archive find --table tbl_event --row-id 58 --dir ...
  python -m python.tools.audit_archive restore --month 2026-01 --out /tmp/x --dir ...
  python -m python.tools.audit_archive anonymize --fencer-id 12 --name "SURNAME Name" ...
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

BUCKET = "audit-archive"
ROOT = "tbl_audit_log"
# Ids in one call to the database. The database refuses more than 1,000, and
# PostgREST gives at most 1,000 rows in one answer (max-rows).
CHUNK_IDS = 1000


class ArchiveMismatch(RuntimeError):
    """A file read back is not the file written, or the table changed."""


class Notifier(Protocol):
    def error(self, message: str) -> None: ...


class Target(Protocol):
    def put(self, path: str, data: bytes) -> None: ...
    def get(self, path: str) -> bytes: ...
    def list(self, prefix: str) -> list[str]: ...


class LocalTarget:
    """A folder on this computer (LOCAL)."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser()

    def put(self, path: str, data: bytes) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def get(self, path: str) -> bytes:
        return (self.root / path).read_bytes()

    def list(self, prefix: str) -> list[str]:
        folder = self.root / prefix
        if not folder.is_dir():
            return []
        return sorted(f"{prefix}/{p.name}" for p in folder.iterdir())


class StorageTarget:
    """The private Supabase Storage bucket audit-archive (CERT and PROD)."""

    def __init__(self, client: Any, bucket: str = BUCKET) -> None:
        self._client = client
        # The telemetry move (telemetry_archive.py) uses the bucket telemetry-archive.
        self._name = bucket

    def _bucket(self) -> Any:
        return self._client.storage.from_(self._name)

    def put(self, path: str, data: bytes) -> None:
        self._bucket().upload(
            path, data, file_options={"content-type": "application/octet-stream", "upsert": "true"}
        )

    def get(self, path: str) -> bytes:
        return self._bucket().download(path)

    def list(self, prefix: str) -> list[str]:
        entries = self._bucket().list(
            prefix, {"limit": 1000, "sortBy": {"column": "name", "order": "asc"}}
        )
        return sorted(f"{prefix}/{e['name']}" for e in entries)


@dataclass(frozen=True)
class MonthReport:
    month: str
    n_rows: int
    n_bytes: int
    files: int = 0


def _md5(text: bytes) -> str:
    return hashlib.md5(text).hexdigest()  # noqa: S324 - a check sum, the database computes the same md5()


def _paths(month: str, ids: list[int]) -> tuple[str, str]:
    stem = f"{ROOT}/{month[:7]}/{min(ids):09d}-{max(ids):09d}"
    return f"{stem}.jsonl.gz", f"{stem}.json"


def _ranges(db: Any, chunk: int) -> list[tuple[int, int]]:
    bounds = (db.rpc("fn_audit_archive_bounds", {}).execute().data or [{}])[0]
    lo, hi = bounds.get("min_id"), bounds.get("max_id")
    if lo is None or hi is None:
        return []
    return [(a, min(a + chunk - 1, int(hi))) for a in range(int(lo), int(hi) + 1, chunk)]


def _move(
    db: Any,
    target: Target,
    *,
    month: str,
    before: datetime,
    lo: int,
    hi: int,
    notifier: Notifier,
) -> tuple[int, int]:
    """Write, read back and delete the movable rows of one month in one id range.
    Returns the rows and the bytes of text that moved."""
    params = {"p_month": month, "p_before": before.isoformat(), "p_from_id": lo, "p_to_id": hi}
    page = db.rpc("fn_audit_archive_page", params).execute().data or []
    lines = [r["line"] for r in page]
    if not lines:
        return 0, 0
    text = "\n".join(lines).encode("utf-8")
    md5 = _md5(text)
    ids = [int(r["id_log"]) for r in page]
    data_path, manifest_path = _paths(month, ids)
    target.put(data_path, gzip.compress(text, mtime=0))
    target.put(
        manifest_path,
        json.dumps(
            {
                "table": ROOT,
                "month": month,
                "n_rows": len(lines),
                "md5": md5,
                "min_id": min(ids),
                "max_id": max(ids),
                "before": before.isoformat(),
                "written": datetime.now(UTC).isoformat(timespec="seconds"),
                "anonymized": [],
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
            f"Audit archive {month[:7]}: the file read back is not the file written "
            f"({data_path}). No row of this file was deleted. The run stopped."
        )
        notifier.error(message)
        raise ArchiveMismatch(message)

    try:
        db.rpc("fn_audit_archive_delete", {**params, "p_rows": len(lines), "p_md5": md5}).execute()
    except Exception as exc:
        message = (
            f"Audit archive {month[:7]}: the database refused the delete ({exc}). "
            f"The file {data_path} stays. The run stopped."
        )
        notifier.error(message)
        raise ArchiveMismatch(message) from exc
    return len(lines), len(text)


def archive(
    db: Any,
    target: Target,
    *,
    before: datetime,
    apply: bool,
    notifier: Notifier,
    chunk: int = CHUNK_IDS,
) -> list[MonthReport]:
    """Move each row with no change (G1), and each machine row of the results
    created before `before` (G2, G3). Without `apply`, only report the months.

    Each call to the database reads one id range of at most `chunk` ids, so no
    statement reads the whole table (the API stops a statement at 8 s)."""
    totals: dict[str, list[int]] = {}
    for lo, hi in _ranges(db, chunk):
        params = {"p_before": before.isoformat(), "p_from_id": lo, "p_to_id": hi}
        for m in db.rpc("fn_audit_archive_plan", params).execute().data or []:
            month = str(m["month"])[:10]
            total = totals.setdefault(month, [0, 0, 0])
            if not apply:
                total[0] += int(m["n_rows"])
                total[1] += int(m["n_bytes"])
                continue
            n_rows, n_bytes = _move(
                db, target, month=month, before=before, lo=lo, hi=hi, notifier=notifier
            )
            if n_rows:
                total[0] += n_rows
                total[1] += n_bytes
                total[2] += 1
    return [
        MonthReport(month, n_rows, n_bytes, files)
        for month, (n_rows, n_bytes, files) in sorted(totals.items())
        if n_rows
    ]


def _data_files(target: Target, month: str) -> list[str]:
    return [p for p in target.list(f"{ROOT}/{month[:7]}") if p.endswith(".jsonl.gz")]


def read_month(target: Target, month: str) -> list[dict]:
    """Each archived row of one month ("YYYY-MM"), in id_log order."""
    rows: list[dict] = []
    for path in _data_files(target, month):
        text = gzip.decompress(target.get(path)).decode("utf-8")
        rows.extend(json.loads(line) for line in text.splitlines() if line)
    return sorted(rows, key=lambda r: r["id_log"])


def _months(target: Target) -> list[str]:
    return sorted(
        p.rsplit("/", 1)[-1] for p in target.list(ROOT) if "." not in p.rsplit("/", 1)[-1]
    )


def find(target: Target, *, table: str, row_id: int) -> list[dict]:
    """Each archived row of one table and one row id, in id_log order."""
    found = [
        r
        for month in _months(target)
        for r in read_month(target, month)
        if r.get("txt_table_name") == table and r.get("id_row") == row_id
    ]
    return sorted(found, key=lambda r: r["id_log"])


def restore(target: Target, month: str, out_dir: Path | str) -> Path:
    """Write the rows of one month as plain JSON lines, to load on LOCAL."""
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    file = out / f"{ROOT}-{month[:7]}.jsonl"
    file.write_text("".join(json.dumps(r) + "\n" for r in read_month(target, month)))
    return file


def _mentions_fencer(row: dict, fencer_id: int) -> bool:
    if row.get("txt_table_name") == "tbl_fencer" and row.get("id_row") == fencer_id:
        return True
    return any(
        isinstance(v, dict) and v.get("id_fencer") == fencer_id
        for v in (row.get("jsonb_old_values"), row.get("jsonb_new_values"))
    )


def _replace(value: Any, names: list[str], replacement: str) -> Any:
    if isinstance(value, str):
        for name in names:
            value = value.replace(name, replacement)
        return value
    if isinstance(value, dict):
        return {k: _replace(v, names, replacement) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, names, replacement) for v in value]
    return value


def anonymize(target: Target, *, fencer_id: int, names: list[str], replacement: str) -> list[str]:
    """Q2: replace the names of one fencer in each archived row of that fencer.
    The rows stay. Returns the data files that changed."""
    ordered = sorted({n for n in names if n}, key=len, reverse=True)
    changed: list[str] = []
    for month in _months(target):
        for path in _data_files(target, month):
            lines = gzip.decompress(target.get(path)).decode("utf-8").split("\n")
            new_lines = []
            for line in lines:
                row = json.loads(line) if line else None
                if row is not None and _mentions_fencer(row, fencer_id):
                    new_row = _replace(row, ordered, replacement)
                    if new_row != row:
                        line = json.dumps(new_row)
                new_lines.append(line)
            if new_lines == lines:
                continue
            text = "\n".join(new_lines).encode("utf-8")
            target.put(path, gzip.compress(text, mtime=0))
            manifest_path = path.removesuffix(".jsonl.gz") + ".json"
            manifest = json.loads(target.get(manifest_path))
            manifest["md5"] = _md5(text)
            manifest["anonymized"] = sorted({*manifest.get("anonymized", []), fencer_id})
            target.put(manifest_path, json.dumps(manifest, indent=2).encode("utf-8"))
            changed.append(path)
    return changed


def resolve_days(db: Any, days: int | None) -> int:
    """The days given, or else the days of the configuration row (D7)."""
    if days is not None:
        return days
    return int(db.rpc("fn_audit_archive_keep_days", {}).execute().data)


def _target(args: argparse.Namespace) -> Target:
    if args.target == "local":
        if not args.dir:
            sys.exit("--dir is necessary with --target local (a folder outside the repository).")
        return LocalTarget(args.dir)
    from python.pipeline.db_connector import make_supabase_client

    return StorageTarget(
        make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="audit_archive",
        description="Move old audit rows to compressed files, and read them back.",
    )
    parser.add_argument("--target", choices=["local", "storage"], default="local")
    parser.add_argument("--dir", help="the folder for --target local")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "archive"):
        p = sub.add_parser(name)
        p.add_argument(
            "--days",
            type=int,
            default=None,
            help="move the machine rows older than this number of days "
            "(default: int_keep_days of tbl_audit_archive_config, D7)",
        )
        if name == "archive":
            p.add_argument(
                "--apply", action="store_true", help="write the files and delete the rows"
            )
    p = sub.add_parser("find")
    p.add_argument("--table", required=True)
    p.add_argument("--row-id", type=int, required=True)
    p = sub.add_parser("restore")
    p.add_argument("--month", required=True, help="YYYY-MM")
    p.add_argument("--out", required=True)
    p = sub.add_parser("anonymize")
    p.add_argument("--fencer-id", type=int, required=True)
    p.add_argument("--name", action="append", required=True, help="a name to replace; repeat it")
    p.add_argument("--replacement", default=None)
    args = parser.parse_args(argv)

    if args.command in ("plan", "archive"):
        from python.pipeline.db_connector import make_supabase_client
        from python.pipeline.notifications import TelegramNotifier

        db = make_supabase_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
        before = datetime.now(UTC) - timedelta(days=resolve_days(db, args.days))
        notifier = TelegramNotifier(
            os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        )
        apply = args.command == "archive" and args.apply
        target = _target(args) if apply else LocalTarget(args.dir or ".")
        report = archive(db, target, before=before, apply=apply, notifier=notifier)
        print(f"{'Moved' if apply else 'Movable'} (before {before:%Y-%m-%d}):")
        for m in report:
            print(
                f"  {m.month[:7]}  {m.n_rows:>8} rows  {m.n_bytes / 1e6:8.2f} MB  {m.files} files"
            )
        print(f"  total  {sum(m.n_rows for m in report):>8} rows")
        return 0

    target = _target(args)
    if args.command == "find":
        for row in find(target, table=args.table, row_id=args.row_id):
            print(json.dumps(row, ensure_ascii=False))
    elif args.command == "restore":
        print(restore(target, args.month, args.out))
    else:
        replacement = args.replacement or f"ANONYMIZED {args.fencer_id}"
        for path in anonymize(
            target, fencer_id=args.fencer_id, names=args.name, replacement=replacement
        ):
            print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
