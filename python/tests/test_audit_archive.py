"""AUDSZ.21–26 — old audit rows move to compressed files, and come back.

Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
signed by the user in chat on 8 Dec 2026. Release 2: D6 and the answer to Q2
(an erasure request anonymizes the name and keeps the record).

The database is a fake that holds invented audit rows and answers the four
archive functions of migration 20261209000001 as the database does: the same
lines, and a delete only for the same count and MD5. No row of a real fencer.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from python.tools import audit_archive as aa

BEFORE = datetime(2001, 3, 1, tzinfo=UTC)


def _row(
    id_log: int,
    month: int,
    *,
    table: str = "tbl_result",
    id_fencer: int = 1,
    name: str = "TESTOWSKI Jan",
) -> dict:
    return {
        "id_log": id_log,
        "txt_table_name": table,
        "id_row": id_log,
        "txt_action": "DELETE",
        "jsonb_old_values": {
            "id_result": id_log,
            "id_fencer": id_fencer,
            "txt_scraped_name": name,
            "int_place": 1,
        },
        "jsonb_new_values": None,
        "txt_admin_user": None,
        "ts_created": f"2001-{month:02d}-10T12:00:00+00:00",
    }


class _Resp:
    def __init__(self, data):
        self.data = data


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return _Resp(self._fn())


class FakeDb:
    """The archive functions over invented rows, with the server's own rules."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = {r["id_log"]: r for r in rows}
        self.deletes: list[dict] = []

    def _month_rows(self, month: str, max_id: int) -> list[dict]:
        return sorted(
            (
                r
                for r in self.rows.values()
                if r["ts_created"][:7] == month[:7] and r["id_log"] <= max_id
            ),
            key=lambda r: r["id_log"],
        )

    @staticmethod
    def _line(r: dict) -> str:
        return json.dumps(r, separators=(", ", ": "))

    def rpc(self, name: str, params: dict):
        if name == "fn_audit_archive_plan":
            months: dict[str, list[dict]] = {}
            for r in self.rows.values():
                months.setdefault(r["ts_created"][:7] + "-01", []).append(r)
            return _Call(
                lambda: [
                    {
                        "month": m,
                        "n_rows": len(rs),
                        "n_bytes": sum(len(self._line(r)) for r in rs),
                        "min_id": min(r["id_log"] for r in rs),
                        "max_id": max(r["id_log"] for r in rs),
                    }
                    for m, rs in sorted(months.items())
                ]
            )
        if name == "fn_audit_archive_page":
            rows = [
                r
                for r in self._month_rows(params["p_month"], params["p_max_id"])
                if r["id_log"] > params["p_after"]
            ][: params["p_limit"]]
            return _Call(lambda: [{"id_log": r["id_log"], "line": self._line(r)} for r in rows])
        if name == "fn_audit_archive_delete":
            rows = self._month_rows(params["p_month"], params["p_max_id"])
            text = "\n".join(self._line(r) for r in rows)

            def delete():
                if (
                    len(rows) != params["p_rows"]
                    or hashlib.md5(text.encode()).hexdigest() != params["p_md5"]
                ):
                    raise RuntimeError("AUDIT_ARCHIVE_MISMATCH")
                for r in rows:
                    del self.rows[r["id_log"]]
                self.deletes.append(params)
                return len(rows)

            return _Call(delete)
        raise AssertionError(f"unexpected rpc {name}")


class FakeNotifier:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)


@pytest.fixture
def rows() -> list[dict]:
    return [_row(1, 1), _row(2, 1, id_fencer=2, name="KOWALSKA Anna"), _row(3, 2), _row(4, 2)]


def test_AUDSZ_21_a_file_read_back_gives_the_same_rows(tmp_path: Path, rows):
    """AUDSZ.21 — the archive writes one gzip file for each month; read back,
    it holds the same rows, value for value; then the rows leave the table."""
    db = FakeDb(rows)
    target = aa.LocalTarget(tmp_path)
    report = aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())

    assert [m.month for m in report] == ["2001-01-01", "2001-02-01"]
    assert db.rows == {}
    back = aa.read_month(target, "2001-01")
    assert back == rows[:2]
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert "tbl_audit_log/2001-01/000000001-000000002.jsonl.gz" in files
    manifest = json.loads((tmp_path / "tbl_audit_log/2001-01/000000001-000000002.json").read_text())
    assert manifest["n_rows"] == 2 and len(manifest["md5"]) == 32


def test_AUDSZ_22_a_bad_read_back_deletes_nothing(tmp_path: Path, rows):
    """AUDSZ.22 — if the file read back is not the file written, the run
    deletes nothing, sends one Telegram error and stops."""

    class BrokenTarget(aa.LocalTarget):
        def get(self, path: str) -> bytes:
            return gzip.compress(b"not the rows")

    db = FakeDb(rows)
    notifier = FakeNotifier()
    with pytest.raises(aa.ArchiveMismatch):
        aa.archive(db, BrokenTarget(tmp_path), before=BEFORE, apply=True, notifier=notifier)
    assert len(db.rows) == 4
    assert db.deletes == []
    assert len(notifier.errors) == 1 and "2001-01" in notifier.errors[0]


def test_AUDSZ_22b_the_plan_mode_writes_and_deletes_nothing(tmp_path: Path, rows):
    """AUDSZ.22b — without apply, the run reports the months and writes nothing."""
    db = FakeDb(rows)
    report = aa.archive(
        db, aa.LocalTarget(tmp_path), before=BEFORE, apply=False, notifier=FakeNotifier()
    )
    assert [(m.month, m.n_rows) for m in report] == [("2001-01-01", 2), ("2001-02-01", 2)]
    assert len(db.rows) == 4
    assert list(tmp_path.rglob("*")) == []


def test_AUDSZ_23_a_second_run_moves_nothing_twice(tmp_path: Path, rows):
    """AUDSZ.23 — a second run finds no row, writes no file and deletes nothing."""
    db = FakeDb(rows)
    target = aa.LocalTarget(tmp_path)
    aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())
    files = sorted(tmp_path.rglob("*"))
    report = aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())
    assert report == []
    assert sorted(tmp_path.rglob("*")) == files
    assert len(db.deletes) == 2


def test_AUDSZ_24_find_gives_each_row_of_one_row_id(tmp_path: Path):
    """AUDSZ.24 — find reads each file of the months and gives the rows of one
    table and one row id, in id_log order."""
    rows = [_row(1, 1), _row(2, 2), _row(3, 3)]
    rows[2]["id_row"] = 1
    db = FakeDb(rows)
    target = aa.LocalTarget(tmp_path)
    aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())
    found = aa.find(target, table="tbl_result", row_id=1)
    assert [r["id_log"] for r in found] == [1, 3]


def test_AUDSZ_25_restore_writes_the_plain_lines_of_a_month(tmp_path: Path, rows):
    """AUDSZ.25 — restore writes the rows of one month as plain JSON lines, to
    load into a work table on LOCAL."""
    db = FakeDb(rows)
    target = aa.LocalTarget(tmp_path / "files")
    aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())
    out = aa.restore(target, "2001-02", tmp_path / "out")
    lines = out.read_text().splitlines()
    assert [json.loads(line)["id_log"] for line in lines] == [3, 4]


def test_AUDSZ_26_anonymize_replaces_the_name_and_keeps_the_record(tmp_path: Path, rows):
    """AUDSZ.26 — the answer to Q2: an erasure request replaces the name of one
    fencer in each file and keeps each row; other fencers do not change."""
    db = FakeDb(rows)
    target = aa.LocalTarget(tmp_path)
    aa.archive(db, target, before=BEFORE, apply=True, notifier=FakeNotifier())

    changed = aa.anonymize(
        target, fencer_id=2, names=["KOWALSKA Anna", "KOWALSKA", "Anna"], replacement="ANONYMIZED 2"
    )
    assert changed == ["tbl_audit_log/2001-01/000000001-000000002.jsonl.gz"]
    back = aa.read_month(target, "2001-01")
    assert [r["id_log"] for r in back] == [1, 2]
    assert back[1]["jsonb_old_values"]["txt_scraped_name"] == "ANONYMIZED 2"
    assert back[0]["jsonb_old_values"]["txt_scraped_name"] == "TESTOWSKI Jan"
    assert (
        "KOWALSKA"
        not in gzip.decompress(
            target.get("tbl_audit_log/2001-01/000000001-000000002.jsonl.gz")
        ).decode()
    )
    manifest = json.loads(target.get("tbl_audit_log/2001-01/000000001-000000002.json"))
    text = gzip.decompress(target.get("tbl_audit_log/2001-01/000000001-000000002.jsonl.gz"))
    assert manifest["md5"] == hashlib.md5(text).hexdigest()
    assert manifest["anonymized"] == [2]


def test_AUDSZ_26b_the_storage_target_uses_the_private_bucket():
    """AUDSZ.26b — on CERT and PROD the files go to the bucket audit-archive."""

    class Bucket:
        def __init__(self):
            self.files: dict[str, bytes] = {}

        def upload(self, path, data, file_options):
            assert file_options["upsert"] == "true"
            self.files[path] = data

        def download(self, path):
            return self.files[path]

        def list(self, prefix, options=None):
            return [{"name": p.split("/")[-1]} for p in self.files if p.startswith(prefix + "/")]

    class Storage:
        def __init__(self):
            self.bucket = Bucket()
            self.names: list[str] = []

        def from_(self, name):
            self.names.append(name)
            return self.bucket

    class Client:
        storage = Storage()

    target = aa.StorageTarget(Client())
    target.put("tbl_audit_log/2001-01/a.jsonl.gz", b"x")
    assert target.get("tbl_audit_log/2001-01/a.jsonl.gz") == b"x"
    assert target.list("tbl_audit_log/2001-01") == ["tbl_audit_log/2001-01/a.jsonl.gz"]
    assert set(Client.storage.names) == {"audit-archive"}
