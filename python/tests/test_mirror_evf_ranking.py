"""EVFMIRROR.01–05 — LOCAL takes PROD's EVF ranking (FR-174, ADR-036 amendment).

The EVF read (evf-ranking-sync.yml) writes the ranked fencers and their places
to CERT and PROD only, so after scripts/mirror-prod-local.sh LOCAL held none
and every start of an EVF event was unranked there (I147, 30 Nov 2026). The
mirror now copies the two tables: PROD's rows are read inside a read-only
transaction and LOCAL is made equal to them in one statement, read dates
included, so LOCAL seeds an EVF event as PROD does and EVF gets no request.

Plan doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html (rev 2, Q7 A, W5).
The fencers here are synthetic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from python.pipeline.promotion import refresh as rf
from python.tools import mirror_evf_ranking as mer

ROOT = Path(__file__).resolve().parents[2]

READ_AT = "2026-11-22T13:39:53.692872+00:00"

PROD_ROWS = {
    "fencers": [
        {
            "id_evf": "00000000-0000-4000-8000-000000000001",
            "txt_surname": "WZORCOWY",
            "txt_first_name": "Jan",
            "enum_gender": "M",
            "int_category": 2,
            "txt_country": "POL",
            "ts_read": READ_AT,
        },
        {
            "id_evf": "00000000-0000-4000-8000-000000000002",
            "txt_surname": "O'PRÓBNA",
            "txt_first_name": "Anna",
            "enum_gender": "F",
            "int_category": 1,
            "txt_country": "OTH",
            "ts_read": READ_AT,
        },
    ],
    "places": [
        {
            "id_evf": "00000000-0000-4000-8000-000000000001",
            "enum_weapon": "EPEE",
            "enum_gender": "M",
            "int_category": 2,
            "int_place": 3,
            "num_points": 41.5,
            "ts_read": READ_AT,
        },
    ],
}

SUMMARY = {
    "fencers": 2,
    "places": 1,
    "fencers_read": "1795873193.692872",
    "places_read": "1795873193.692872",
}


class _Prod:
    read_only = True

    def __init__(self, summary: dict[str, Any]):
        self.summary = summary
        self.sql: list[str] = []

    def fetch_json(self, sql: str) -> Any:
        self.sql.append(sql)
        if "count(*)" in sql:
            return self.summary
        return PROD_ROWS


class _Local:
    read_only = False

    def __init__(self, summary: dict[str, Any]):
        self.summary = summary
        self.writes: list[str] = []

    def fetch_json(self, sql: str) -> Any:
        if "count(*)" in sql and "INSERT" not in sql:
            return self.summary
        self.writes.append(sql)
        return {"fencers": 2, "places": 1, "fencers_removed": 0, "places_removed": 0}


class TestTransports:
    def test_prod_is_read_through_a_read_only_transport_only(self):
        """EVFMIRROR.01: PROD is read through a read-only transport, never a writable one."""
        writable = _Prod(SUMMARY)
        writable.read_only = False
        with pytest.raises(rf.RefreshError, match="read-only"):
            mer.copy_evf_ranking(writable, _Local(SUMMARY))
        assert writable.sql == []

    def test_local_is_written_through_a_writable_transport_only(self):
        """EVFMIRROR.02: the copy writes LOCAL only, and refuses a read-only target."""
        reader = _Local(SUMMARY)
        reader.read_only = True
        prod = _Prod(SUMMARY)
        with pytest.raises(rf.RefreshError, match="LOCAL"):
            mer.copy_evf_ranking(prod, reader)
        assert prod.sql == []


class TestCopy:
    def test_local_takes_prods_rows_and_read_dates_in_one_statement(self):
        """EVFMIRROR.03: one statement makes LOCAL's two tables PROD's, read dates included."""
        prod, local = _Prod(SUMMARY), _Local(SUMMARY)
        out = mer.copy_evf_ranking(prod, local)
        assert len(local.writes) == 1
        sql = local.writes[0]
        # The rows and their read dates travel as one jsonb literal.
        assert READ_AT in sql
        assert "O''PRÓBNA" not in sql  # dollar-quoted: the apostrophe is not doubled
        assert "O'PRÓBNA" in sql
        # Both tables are written with the read dates of PROD, and a row PROD no
        # longer holds goes.
        for table in ("tbl_evf_ranking_fencer", "tbl_evf_ranking_place"):
            assert f"INSERT INTO {table}" in sql
            assert f"DELETE FROM {table}" in sql
        assert sql.count("ts_read") >= 4
        assert out == {"fencers": 2, "places": 1, "read": READ_AT}

    def test_the_read_orders_rows_so_two_copies_send_the_same_statement(self):
        """EVFMIRROR.03: PROD's rows are read in a fixed order."""
        prod = _Prod(SUMMARY)
        mer.copy_evf_ranking(prod, _Local(SUMMARY))
        read = prod.sql[0]
        assert "ORDER BY id_evf)" in read
        assert "ORDER BY id_evf, enum_weapon)" in read

    @pytest.mark.parametrize(
        "field, value",
        [("fencers", 1), ("places", 0), ("fencers_read", "1"), ("places_read", None)],
    )
    def test_a_count_or_read_date_that_differs_from_prods_stops_the_copy(self, field, value):
        """EVFMIRROR.04: after the copy, counts and the newest read date must equal PROD's."""
        differs = {**SUMMARY, field: value}
        with pytest.raises(rf.RefreshError, match=field):
            mer.copy_evf_ranking(_Prod(SUMMARY), _Local(differs))


def test_the_mirror_copies_the_evf_ranking_as_its_last_step():
    """EVFMIRROR.05: scripts/mirror-prod-local.sh runs the copy last, after the start lists."""
    script = (ROOT / "scripts" / "mirror-prod-local.sh").read_text()
    start_lists = script.index("python.tools.mirror_start_lists")
    copy = script.index("python.tools.mirror_evf_ranking")
    assert copy > start_lists
    assert "=== 7/7 " in script
    assert "/6 " not in script
