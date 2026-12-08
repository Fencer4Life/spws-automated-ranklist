"""TMARCH.01–08 — the monthly move of the telemetry days older than 62 days.

ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
rev 4, decision S2 A, release 3: the old days of tbl_telemetry_view and
tbl_telemetry_count go to gzip files in the private bucket telemetry-archive,
the tool reads each file back, and only then the database deletes the rows.

The database is a fake. It holds invented lines and answers the functions of
migration 20261210000002 as the database does: the lines of one old day in the
order of the database, a refusal for a day inside the window, a maximum of
1,000 rows in one answer, and a delete only for the same count and MD5.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import date, timedelta

import pytest

from python.tools import telemetry_archive as ta

TODAY = date(2027, 3, 1)
KEEP = 62
OLD = TODAY - timedelta(days=KEEP + 5)  # 5 days outside the window
OLDER = TODAY - timedelta(days=KEEP + 40)
INSIDE = TODAY - timedelta(days=10)


def _lines(day: date, n: int) -> list[str]:
    return sorted(
        json.dumps(
            {
                "t": "count",
                "dt_day": day.isoformat(),
                "form": "ranklist",
                "name": f"n{i:04d}",
                "int_count": i,
            }
        )
        for i in range(n)
    )


class _Resp:
    def __init__(self, data):
        self.data = data


class _Query:
    """One call: rpc(...) or table(...), with the filters that the tool uses."""

    def __init__(self, db: FakeDb, kind: str, name: str, params: dict | None = None):
        self.db, self.kind, self.name, self.params = db, kind, name, params or {}
        self._lt: str | None = None
        self._range: tuple[int, int] | None = None
        self._limit: int | None = None

    def select(self, _cols: str) -> _Query:
        return self

    def lt(self, _col: str, value: str) -> _Query:
        self._lt = value
        return self

    def order(self, _col: str) -> _Query:
        return self

    def limit(self, n: int) -> _Query:
        self._limit = n
        return self

    def range(self, a: int, b: int) -> _Query:
        self._range = (a, b)
        return self

    def execute(self) -> _Resp:
        db = self.db
        db.calls.append((self.name, dict(self.params)))
        if self.kind == "table":
            days = sorted(d for d in db.days if self._lt is None or d.isoformat() < self._lt)
            return _Resp([{"dt_day": d.isoformat()} for d in days][: self._limit])
        if self.name == "fn_telemetry_size":
            return _Resp({"keep_days": KEEP})
        day = date.fromisoformat(self.params["p_day"])
        if self.name == "fn_telemetry_archive_days":
            if day >= TODAY - timedelta(days=KEEP):
                raise RuntimeError("TELEMETRY_ARCHIVE_DAY: inside the window of the database")
            rows = [{"line": line} for line in db.days.get(day, [])]
            a, b = self._range or (0, 999)
            return _Resp(rows[a : min(b, a + 999) + 1])  # max-rows: 1,000 in one answer
        if self.name == "fn_telemetry_archive_delete":
            if db.refuse_delete:
                raise RuntimeError("TELEMETRY_ARCHIVE_MISMATCH")
            lines = db.days.get(day, [])
            md5 = hashlib.md5("\n".join(lines).encode()).hexdigest()  # noqa: S324
            if self.params["p_rows"] != len(lines) or self.params["p_md5"] != md5:
                raise RuntimeError("TELEMETRY_ARCHIVE_MISMATCH")
            del db.days[day]
            return _Resp(len(lines))
        raise AssertionError(self.name)


class FakeDb:
    def __init__(self, days: dict[date, list[str]]):
        self.days = dict(days)
        self.calls: list[tuple[str, dict]] = []
        self.refuse_delete = False

    def rpc(self, name: str, params: dict | None = None) -> _Query:
        return _Query(self, "rpc", name, params)

    def table(self, name: str) -> _Query:
        return _Query(self, "table", name)


class Notes:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)


@pytest.fixture
def db() -> FakeDb:
    return FakeDb({OLDER: _lines(OLDER, 3), OLD: _lines(OLD, 5), INSIDE: _lines(INSIDE, 4)})


def test_tmarch_01_plan_lists_only_the_days_older_than_the_window(db, tmp_path):
    report = ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=False, notifier=Notes())
    assert [(r.day, r.n_rows) for r in report] == [(OLDER, 3), (OLD, 5)]


def test_tmarch_02_plan_writes_no_file_and_deletes_no_row(db, tmp_path):
    ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=False, notifier=Notes())
    assert list(tmp_path.rglob("*")) == []
    assert set(db.days) == {OLDER, OLD, INSIDE}
    assert not [c for c in db.calls if c[0] == "fn_telemetry_archive_delete"]


def test_tmarch_03_apply_writes_one_file_and_one_manifest_for_each_day_then_deletes(db, tmp_path):
    lines = list(db.days[OLD])
    report = ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=True, notifier=Notes())
    assert sum(r.n_rows for r in report) == 8
    stem = tmp_path / "telemetry" / OLD.isoformat()[:7] / OLD.isoformat()
    assert gzip.decompress(stem.with_suffix(".jsonl.gz").read_bytes()).decode().split("\n") == lines
    manifest = json.loads(stem.with_suffix(".json").read_text())
    assert manifest["n_rows"] == 5
    assert manifest["md5"] == hashlib.md5("\n".join(lines).encode()).hexdigest()  # noqa: S324
    assert set(db.days) == {INSIDE}  # the days inside the window stay


def test_tmarch_04_a_day_with_more_than_1000_lines_is_read_in_pages(tmp_path):
    db = FakeDb({OLD: _lines(OLD, 2500)})
    report = ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=True, notifier=Notes())
    assert report[0].n_rows == 2500
    assert db.days == {}  # the delete got the count and the MD5 of all 2,500 lines


def test_tmarch_05_a_file_that_reads_back_different_stops_the_run_and_deletes_nothing(db, tmp_path):
    class Broken(ta.LocalTarget):
        def get(self, path: str) -> bytes:
            return gzip.compress(b"not the lines")

    notes = Notes()
    with pytest.raises(ta.ArchiveMismatch):
        ta.archive(db, Broken(tmp_path), today=TODAY, apply=True, notifier=notes)
    assert set(db.days) == {OLDER, OLD, INSIDE}
    assert "No row of this day was deleted" in notes.errors[0]


def test_tmarch_06_a_delete_that_the_database_refuses_keeps_the_file_and_sends_an_error(
    db, tmp_path
):
    db.refuse_delete = True
    notes = Notes()
    with pytest.raises(ta.ArchiveMismatch):
        ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=True, notifier=notes)
    assert (
        tmp_path / "telemetry" / OLDER.isoformat()[:7] / f"{OLDER.isoformat()}.jsonl.gz"
    ).exists()
    assert set(db.days) == {OLDER, OLD, INSIDE}
    assert "the database refused the delete" in notes.errors[0]


def test_tmarch_07_with_no_old_day_the_tool_does_nothing(tmp_path):
    db = FakeDb({INSIDE: _lines(INSIDE, 4)})
    assert ta.archive(db, ta.LocalTarget(tmp_path), today=TODAY, apply=True, notifier=Notes()) == []
    assert not [c for c in db.calls if c[0].startswith("fn_telemetry_archive")]


def test_tmarch_08_a_moved_day_reads_back_as_rows(db, tmp_path):
    target = ta.LocalTarget(tmp_path)
    ta.archive(db, target, today=TODAY, apply=True, notifier=Notes())
    rows = ta.read_day(target, OLD)
    assert len(rows) == 5
    assert rows[0]["form"] == "ranklist"
    assert ta.read_day(target, INSIDE) == []
