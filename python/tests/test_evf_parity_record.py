"""EVFCHK.22 — the fingerprints and the file of a check record (FR-207)."""

from __future__ import annotations

from datetime import date

import pytest

from python.pipeline.evf_parity_record import (
    CheckRecord,
    DamagedRecord,
    difference_fingerprint,
    prod_fingerprint,
    read_records,
    write_record,
)

ROWS = [
    {"w": "EPEE", "g": "M", "v": "V2", "n": 12, "p": 3, "surname": "KOWALSKI", "pts": 50.0},
    {"w": "FOIL", "g": "F", "v": "V1", "n": 9, "p": 1, "surname": "ŻAK", "pts": 64.0},
]


def test_EVFCHK_22_the_prod_fingerprint_follows_the_results_and_not_their_sequence():
    first = prod_fingerprint(ROWS)
    assert prod_fingerprint(list(reversed(ROWS))) == first
    assert prod_fingerprint([dict(r, pts=str(r["pts"])) for r in ROWS]) == first
    assert prod_fingerprint([dict(ROWS[0], p=4), ROWS[1]]) != first
    assert prod_fingerprint([dict(ROWS[0], n=13), ROWS[1]]) != first
    assert prod_fingerprint([dict(ROWS[0], pts=51.0), ROWS[1]]) != first
    assert prod_fingerprint([]) != first


def test_EVFCHK_22_the_difference_fingerprint_does_not_depend_on_the_sequence():
    assert difference_fingerprint(["a", "b"]) == difference_fingerprint(["b", "a"])
    assert difference_fingerprint(["a"]) != difference_fingerprint(["a", "b"])


def test_EVFCHK_22_a_record_file_reads_back_as_it_was_written(tmp_path):
    record = CheckRecord(
        event="PEW2efs-2098-2099", season="SPWS-2098-2099", opened_on=date(2098, 11, 5)
    )
    write_record(tmp_path, record)
    path = tmp_path / "SPWS-2098-2099" / "PEW2efs-2098-2099.json"
    assert path.is_file()
    assert read_records(tmp_path) == {"PEW2efs-2098-2099": record}


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '{"event": "OTHER", "season": "S", "outcome": "matched", "opened_on": "2098-11-05"}',
        '{"event": "PEW2efs", "season": "S", "outcome": "fine", "opened_on": "2098-11-05"}',
        '{"event": "PEW2efs", "season": "S", "outcome": "matched", "opened_on": "soon"}',
    ],
)
def test_EVFCHK_41_a_file_that_is_no_valid_record_is_refused_with_its_path(tmp_path, text):
    (tmp_path / "S").mkdir()
    (tmp_path / "S" / "PEW2efs.json").write_text(text, encoding="utf-8")
    with pytest.raises(DamagedRecord, match=r"S/PEW2efs\.json"):
        read_records(tmp_path)
