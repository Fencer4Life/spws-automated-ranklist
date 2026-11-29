"""HASH.* — the two hashes of a run have one form for each reader of one source.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, section 03.6, signed
by the user in chat on 28 Nov 2026 (issues I62, I70 and I88: "so what? fix it.").

The hash of a listing and the hash of the Tournament Events List have one owner,
python/pipeline/promotion/run_record.py. The results sync, promote and the daily
close compare two hashes for equality. The old reader of FencingTimeLive gives the
surname in capital letters, the row IDs of the page and the sequence of the page.
The FTL_API reader gives title case, the IDs of the API and the sequence of the
API. One source must give one hash, and a real change must give a different hash.

No test sends a request, and each name of a fencer is an invented name.
"""

from __future__ import annotations

import dataclasses

import pytest

from python.pipeline.ir import ParsedResult
from python.pipeline.promotion import lifecycle
from python.pipeline.promotion import run_record as rr

U = "1A" * 16
NAME = "Vet-50 Men's Epee"


def _row(name: str, place: int, row_id: str, *, country: str = "POL", mark: str | None = None):
    return ParsedResult(
        source_row_id=row_id,
        fencer_name=name,
        place=place,
        fencer_country=country,
        raw_age_marker=mark,
    )


def _page() -> list[ParsedResult]:
    """One listing as the old reader gives it."""
    return [
        _row("WZORCOWY Jan", 1, "ftl:p1", mark="2"),
        _row("PRZYKŁADOWY-DRUGI Piotr", 2, "ftl:p2"),
        _row("BEISPIEL Hans", 3, "ftl:p3", country="GER"),
        _row("MINTA Imre", 3, "ftl:p4", country="HUN"),
    ]


def _api() -> list[ParsedResult]:
    """The same listing as the FTL_API reader gives it: title case, the IDs of
    the API, and the two fencers at place 3 in the other sequence."""
    return [
        _row("Wzorcowy Jan", 1, "ftl:901", mark="2"),
        _row("Przykładowy-Drugi Piotr", 2, "ftl:902"),
        _row("Minta Imre", 3, "ftl:904", country="HUN"),
        _row("Beispiel Hans", 3, "ftl:903", country="GER"),
    ]


# ---------------------------------------------------------------------------
# HASH.01–03 · one listing
# ---------------------------------------------------------------------------


def test_HASH_01_the_two_readers_give_one_hash_of_a_listing():
    """The case of a name, the row ID and the sequence of two rows with one
    place do not change the hash. The name of the listing is canonical too."""
    page = rr.listing_sha256(NAME, U, True, _page())
    assert page == rr.listing_sha256(NAME, U, True, _api())
    assert page == rr.listing_sha256("VET-50  Mens Epee ", U, True, _api())
    assert page == rr.listing_sha256(NAME, U, True, list(reversed(_api())))


def _changed(**change):
    rows = _api()
    rows[0] = dataclasses.replace(rows[0], **change)
    return rows


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(_changed(place=2), id="a place"),
        pytest.param(_changed(fencer_name="Wzorcowy Janusz"), id="a letter of a name"),
        pytest.param(_changed(fencer_name="Wzorcówy Jan"), id="a letter with a diacritic"),
        pytest.param(_changed(fencer_country="GER"), id="a country"),
        pytest.param(_changed(raw_age_marker="3"), id="an age mark"),
        pytest.param(_changed(bool_excluded=True), id="the excluded flag"),
        pytest.param(_changed(birth_year=1960), id="a birth year"),
        pytest.param(_changed(source_vcat_hint="V3"), id="an age category of the source"),
        pytest.param([*_api(), _row("Nowy Adam", 5, "ftl:905")], id="a new row"),
        pytest.param(_api()[:-1], id="a removed row"),
    ],
)
def test_HASH_02_a_real_change_of_a_row_gives_a_different_hash(rows):
    assert rr.listing_sha256(NAME, U, True, rows) != rr.listing_sha256(NAME, U, True, _page())


def test_HASH_03_the_id_the_name_and_the_direct_elimination_flag_are_in_the_hash():
    base = rr.listing_sha256(NAME, U, True, _page())
    assert base != rr.listing_sha256(NAME, "2B" * 16, True, _page())
    assert base != rr.listing_sha256("Vet-60 Men's Epee", U, True, _page())
    assert base != rr.listing_sha256(NAME, U, False, _page())


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        ("Vet-50 Men's Epee", "vet-50 mens epee"),
        ("  VET-50   MEN’S\tEPEE ", "vet-50 mens epee"),
        ("PRZYKŁADOWY-DRUGI Piotr", "przykładowy-drugi piotr"),
        ("O'Wzorcowy Jan", "owzorcowy jan"),
        (None, ""),
    ],
)
def test_HASH_04_a_canonical_name_has_the_case_folded_one_space_and_no_apostrophe(given, canonical):
    assert rr.canonical_name(given) == canonical


# ---------------------------------------------------------------------------
# HASH.05–07 · the Tournament Events List
# ---------------------------------------------------------------------------

POOLS_PAGE = "pool round (no direct elimination round on its results page)"
KEPT = [
    {"uuid": "U1", "name": "Vet-50 Men's Epee"},
    {"uuid": "U2", "name": "Vet-60 Women's Foil"},
]
SKIPPED = [
    {"uuid": "U3", "name": "Vet-50 Epee Pools", "reason": POOLS_PAGE},
    {"uuid": "U4", "name": "Vet Team Men's Epee", "reason": "team event"},
]


def test_HASH_05_the_two_readers_give_one_hash_of_the_tournament_events_list():
    """The sequence of the entries, the case and the spaces of a name, and the
    words of a skip reason do not change the hash."""
    kept = [
        {"uuid": "U2", "name": "Vet-60 Womens Foil"},
        {"uuid": "U1", "name": "VET-50 Mens  Epee"},
    ]
    skipped = [
        {"uuid": "U4", "name": "Vet Team Mens Epee", "reason": "a team entry"},
        {"uuid": "U3", "name": "Vet-50 Epee Pools", "reason": "pool round (gender is Mixed)"},
    ]
    assert rr.schedule_sha256(kept, skipped) == rr.schedule_sha256(KEPT, SKIPPED)


def _not_final(entry: dict) -> dict:
    return {**entry, "reason": lifecycle.NOT_FINAL}


@pytest.mark.parametrize(
    ("kept", "skipped"),
    [
        pytest.param([*KEPT, {"uuid": "U5", "name": "Vet-70 Men's Epee"}], SKIPPED, id="added"),
        pytest.param(KEPT[:1], SKIPPED, id="removed"),
        pytest.param(
            [KEPT[0], {"uuid": "U2", "name": "Vet-70 Women's Foil"}], SKIPPED, id="renamed"
        ),
        pytest.param([*KEPT, {**SKIPPED[0]}], SKIPPED[1:], id="a skipped entry is kept"),
        pytest.param(KEPT[:1], [*SKIPPED, _not_final(KEPT[1])], id="a kept entry is not final"),
        pytest.param(KEPT, [_not_final(SKIPPED[0]), SKIPPED[1]], id="a skipped entry is not final"),
        pytest.param(
            KEPT,
            [*SKIPPED, {"uuid": "U6", "name": "Open Foil", "reason": "guest event"}],
            id="skip",
        ),
    ],
)
def test_HASH_06_a_real_change_of_the_tournament_events_list_gives_a_different_hash(kept, skipped):
    assert rr.schedule_sha256(kept, skipped) != rr.schedule_sha256(KEPT, SKIPPED)


def test_HASH_07_each_reason_that_waits_for_a_final_listing_is_one_state():
    """A listing that is not final holds its event open (ADR-119 G44 A), so that
    state is in the hash. The words of the reason are not: each engine has its
    own words for one state."""
    seen_once = [{**SKIPPED[0], "reason": lifecycle.SEEN_ONCE}, SKIPPED[1]]
    engine = [{**SKIPPED[0], "reason": lifecycle.not_final_at("Engarde", "running")}, SKIPPED[1]]
    waits = rr.schedule_sha256(KEPT, [_not_final(SKIPPED[0]), SKIPPED[1]])
    assert waits == rr.schedule_sha256(KEPT, seen_once) == rr.schedule_sha256(KEPT, engine)


# ---------------------------------------------------------------------------
# HASH.08 · the two readers, through their own code
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, js):
        self._js = js

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._js


class _Page:
    """The results data of one listing as the page of FencingTimeLive gives it."""

    def __init__(self, rows: list[dict]):
        self.rows = rows

    def get(self, url: str):
        return _Resp(self.rows)


def test_HASH_08_one_listing_through_the_old_reader_and_the_ftl_api_reader_has_one_hash():
    """The data of one listing goes through each reader and through the one row
    parser. The page gives the surname in capital letters, with the age mark of
    our seed file; the API gives title case, in its own sequence."""
    from python.scrapers import ftl_source
    from python.tests.test_ftl_api_reader import Api, T, _reader

    page_rows = [
        {"id": "a" * 32, "name": "WZORCOWY (2) Jan", "place": "1", "country": "POL"},
        {"id": "b" * 32, "name": "BEISPIEL Hans", "place": "3T", "country": "GER"},
        {"id": "c" * 32, "name": "MINTA Imre", "place": "3T", "country": "HUN"},
        {"id": "d" * 32, "name": "PRZYKŁADOWY Piotr", "place": "2", "country": "POL"},
        {"id": "e" * 32, "name": "ABSENT Ann", "place": "", "country": "GBR"},
    ]
    fencers = [
        {"competitor_id": "1", "last_name": "Minta", "first_name": "Imre", "country": "HUN"},
        {"competitor_id": "2", "last_name": "Wzorcowy (2)", "first_name": "Jan", "country": "POL"},
        {"competitor_id": "3", "last_name": "Przykładowy", "first_name": "Piotr", "country": "POL"},
        {"competitor_id": "4", "last_name": "Beispiel", "first_name": "Hans", "country": "GER"},
        {"competitor_id": "5", "last_name": "Absent", "first_name": "Ann", "country": "GBR"},
    ]
    results = [
        {"competitor_id": "2", "place": "1", "excluded": False},
        {"competitor_id": "3", "place": "2", "excluded": False},
        {"competitor_id": "1", "place": "3T", "excluded": False},
        {"competitor_id": "4", "place": "3T", "excluded": False},
    ]
    api = Api(
        {
            f"/v2/tournaments/{T}/events": [],
            f"/v2/events/{U}/fencers": fencers,
            f"/v2/events/{U}/results": results,
        }
    )

    from_page = ftl_source.FtlPageReader.over(_Page(page_rows)).results(U)
    with _reader(api) as reader:
        from_api = reader.results(U)

    assert [r.fencer_name for r in from_page.results] != [r.fencer_name for r in from_api.results]
    assert rr.listing_sha256(NAME, U, True, from_page.results) == rr.listing_sha256(
        "Vet-50 Mens Epee", U, True, from_api.results
    )


def test_HASH_09_the_form_of_a_listing_hash_does_not_move_with_no_plan():
    """A recorded CERT run holds this hash, and promote and the daily close
    compute it again. A change of the form needs a signed plan, as rev 8 03.6."""
    rows = [
        ParsedResult("ftl:p1", "WZORCOWY Jan", 1, fencer_country="POL", raw_age_marker="2"),
        ParsedResult("ftl:p2", "BEISPIEL Hans", 2, fencer_country="GER"),
    ]
    assert rr.listing_sha256(NAME, U, True, rows) == (
        "d9b3e83e19451880843ebd1b909b469a5a79c84b3ea56ac3f32935c1745be922"
    )
