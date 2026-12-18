"""RSEN — a recompute keeps each result of a PZSz senior event in its tournament.

On 17 Dec 2026 a birth-year save put the senior event PPS2e-2026-2027 on the
recompute queue. The drain ran RECOMPUTE_DOMESTIC, and the write step filed
each result under the age category of the fencer, as for a PPW event: it made
five tournaments V0, V1 and V2, moved the nine results out of the two SENIOR
tournaments and gave them the places 1 to N. PPS and MPS are senior events. A
PZSz field is never split (ADR-100, ADR-111).

- RSEN.01  the module of a roster type (PPS, MPS) is the source-field module;
- RSEN.02  a roster type is never filed by the joined module;
- RSEN.03  each type of the organizer registry that is not domestic keeps the
           tournament of the source;
- RSEN.04  a recompute writes each result back to its SENIOR tournament with
           the stored place and the stored N, and makes no tournament;
- RSEN.05  the row keeps the age category of the fencer as its source
           category, never SENIOR;
- RSEN.06  a birth year that gives a different age category changes the
           source category of the row only: no move, no new tournament.
- RSEN.07  the type list of the database guard (a PZSz senior tournament is
           SENIOR only) is equal to the roster route of the organizer
           registry. RSEN.08 reads the same list from the LOCAL database
           (test_pipeline_integration.py); RSEN.09 to RSEN.15 are pgTAP
           (supabase/tests/162_pzsz_tournament_senior_only.sql).

All names and numbers are invented.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from python.pipeline import organizers
from python.pipeline import run as run_module
from python.pipeline.core.contract import Services
from python.pipeline.engine.flows import Flow, FlowParams
from python.pipeline.joined_brackets import (
    SOURCE_FIELD_PLACE,
    JoinedBracketNotAllowed,
    module_for,
)

CLASSIC = "EVF_CLASSIC_V1_2025_2026"
JOINED = "SPWS_EVF_JOINED_V1_2026_2027"

EVENT = {"id_event": 31, "txt_code": "PPS7e-2126-2127", "id_season": 5}
SENIOR_F = "PPS7e-SENIOR-F-EPEE-2126-2127"
SENIOR_M = "PPS7e-SENIOR-M-EPEE-2126-2127"
SEASON_END = 2127


def _row(fencer, place, by, *, gender, tid, code, n):
    return {
        "id_fencer": fencer,
        "place": place,
        "enum_age_category": "SENIOR",
        "int_birth_year": by,
        "weapon": "EPEE",
        "gender": gender,
        "date": "2126-11-14",
        "id_tournament": tid,
        "tournament_code": code,
        "participant_count": n,
        "scraped_name": f"INVENTED Fencer{fencer}",
        "confidence": 100,
        "match_method": "AUTO_MATCH",
    }


# Two senior fields: women 91 fencers, men 142. Ages in 2127: 45 (V1), 33 (V0),
# 38 (V0), 57 (V2).
ROWS = [
    _row(901, 61, 2082, gender="F", tid=71, code=SENIOR_F, n=91),
    _row(902, 74, 2094, gender="F", tid=71, code=SENIOR_F, n=91),
    _row(903, 70, 2089, gender="M", tid=72, code=SENIOR_M, n=142),
    _row(904, 139, 2070, gender="M", tid=72, code=SENIOR_M, n=142),
]
TOURNAMENTS = [
    {
        "id_tournament": tid,
        "enum_weapon": "EPEE",
        "enum_gender": gender,
        "enum_age_category": "SENIOR",
        "enum_type": "PPS",
        "txt_code": code,
    }
    for tid, gender, code in ((71, "F", SENIOR_F), (72, "M", SENIOR_M))
]


def _db(rows):
    db = MagicMock()
    db.get_type_engine.return_value = CLASSIC
    db.fetch_event_results.return_value = rows
    db.fetch_birth_years_batch.return_value = {r["id_fencer"]: r["int_birth_year"] for r in rows}
    db.fetch_event_tournaments.return_value = TOURNAMENTS
    made: list[tuple] = []

    def find_or_create(_ev, _weapon, gender, vcat, _date, ttype, **_kw):
        made.append((gender, vcat, ttype))
        return {("F", "SENIOR"): 71, ("M", "SENIOR"): 72}.get((gender, vcat), 900 + len(made))

    db.find_or_create_tournament.side_effect = find_or_create
    db.ingest_results.return_value = {"ok": True}
    db.made = made
    return db


def _recompute(db):
    cfg = {"id_event": 31, "season_end_year": SEASON_END, "event": EVENT}
    return run_module.run_flow(
        FlowParams(Flow.RECOMPUTE_DOMESTIC, id_event=31), svc=Services(db=db, config=cfg)
    )


def _written(db):
    """{tournament_id: (rows, participant_count)} from the ingest_results calls."""
    out = {}
    for call in db.ingest_results.call_args_list:
        (tid, rows), kwargs = call
        out[tid] = (rows, kwargs["participant_count"])
    return out


class TestModuleOfARosterType:
    @pytest.mark.parametrize("ttype", sorted(organizers.types_of_route(organizers.ROSTER)))
    def test_RSEN_01_a_roster_type_has_the_source_field_module(self, ttype):
        assert module_for(CLASSIC, ttype).name == SOURCE_FIELD_PLACE

    @pytest.mark.parametrize("ttype", sorted(organizers.types_of_route(organizers.ROSTER)))
    def test_RSEN_02_a_roster_type_is_never_filed_by_the_joined_module(self, ttype):
        with pytest.raises(JoinedBracketNotAllowed):
            module_for(JOINED, ttype)

    def test_RSEN_03_each_type_that_is_not_domestic_keeps_the_source_tournament(self):
        """A new organizer of the registry cannot fall to the category module
        with no decision: only a domestic type is split by age category."""
        domestic = organizers.domestic_types()
        types = {f.tournament_type for f in organizers.FAMILIES if organizers.route_of_family(f)}
        assert {"PPS", "MPS"} <= types - domestic
        for ttype in sorted(types - domestic):
            assert module_for(CLASSIC, ttype).name == SOURCE_FIELD_PLACE, ttype
        for ttype in sorted(domestic):
            assert module_for(CLASSIC, ttype).name != SOURCE_FIELD_PLACE, ttype


class TestRecomputeOfASeniorEvent:
    def test_RSEN_04_each_result_stays_in_its_senior_tournament(self):
        db = _db(ROWS)
        ctx = _recompute(db)
        assert set(db.made) == {("F", "SENIOR", "PPS"), ("M", "SENIOR", "PPS")}
        written = _written(db)
        assert set(written) == {71, 72}
        rows_f, n_f = written[71]
        rows_m, n_m = written[72]
        assert (n_f, n_m) == (91, 142)
        assert sorted((r["id_fencer"], r["int_place"]) for r in rows_f) == [(901, 61), (902, 74)]
        assert sorted((r["id_fencer"], r["int_place"]) for r in rows_m) == [(903, 70), (904, 139)]
        committed = ctx.get("committed")
        assert committed["moved"] == []
        db.clear_tournament_results.assert_not_called()

    def test_RSEN_05_the_row_keeps_the_age_category_of_the_fencer(self):
        db = _db(ROWS)
        _recompute(db)
        source = {
            r["id_fencer"]: r["enum_source_age_category"]
            for rows, _ in _written(db).values()
            for r in rows
        }
        assert source == {901: "V1", 902: "V0", 903: "V0", 904: "V2"}

    def test_RSEN_06_a_new_birth_year_changes_the_source_category_only(self):
        """Fencer 903 was born in 2089 (V0). The year becomes 2086: age 41, V1.
        The result stays in the SENIOR tournament at place 70 of 142."""
        rows = [dict(r) for r in ROWS]
        rows[2]["int_birth_year"] = 2086
        db = _db(rows)
        ctx = _recompute(db)
        assert set(db.made) == {("F", "SENIOR", "PPS"), ("M", "SENIOR", "PPS")}
        rows_m, n_m = _written(db)[72]
        moved = next(r for r in rows_m if r["id_fencer"] == 903)
        assert (moved["int_place"], n_m, moved["enum_source_age_category"]) == (70, 142, "V1")
        assert ctx.get("committed")["moved"] == []


def test_RSEN_07_the_type_list_of_the_guard_is_the_roster_route():
    """RSEN.07 (ADR-100, amendment of 2026-12-18; plan
    pzsz-tournament-senior-only-guard-plan-2026-12-18, G1 = A). The database
    refuses an age category other than SENIOR in a tournament of a PZSz senior
    type. Its list of those types is one function, and the list of the pipeline
    is the roster route of the organizer registry. A new roster type in one of
    the two and not in the other fails here.

    The list of the database comes from the newest migration that defines it."""
    migrations = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    head = "FUNCTION fn_roster_tournament_types("
    with_list = [m for m in migrations.glob("*.sql") if head in m.read_text(encoding="utf-8")]
    assert with_list, "no migration defines fn_roster_tournament_types"
    newest = max(with_list, key=lambda m: m.name)
    text = newest.read_text(encoding="utf-8")
    body = text[text.index(head) :]
    body = body[: body.index("$$;")]
    listed = re.search(r"ARRAY\[([^\]]*)\]", body)
    assert listed, f"{newest.name}: the function has no list of types"
    assert sorted(re.findall(r"'([A-Z]+)'", listed.group(1))) == sorted(organizers.roster_types())
