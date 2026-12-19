"""What the readers give to the content validation (ADR-130 §2, §3, §6).

NAME.RANGE.*  a name like "V3-4" gives each age category of its range
NAME.FACTS.*  the facts of a name for the content validation
FTLAPI.05     the rule of the gender field ended
FTLAPI.18–21  the FTL_API reader gives the content of an entry

No test sends a request, and each name of a fencer is invented.
"""

from __future__ import annotations

import pytest

from python.tests.test_ftl_api_reader import (
    FENCERS,
    RESULT_ROWS,
    SCHEDULE,
    U_MIX,
    U_V2,
    Api,
    T,
    _bodies,
    _entry,
    _reader,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("V3-4 Women’s foil direct", [("FOIL", "F", "V3"), ("FOIL", "F", "V4")]),
        ("V1-2 Women’s foil direct", [("FOIL", "F", "V1"), ("FOIL", "F", "V2")]),
        ("V0-4 Women’s épée", [("EPEE", "F", f"V{i}") for i in range(5)]),
        (
            "V2 – V4 Women's Sabre",
            [("SABRE", "F", "V2"), ("SABRE", "F", "V3"), ("SABRE", "F", "V4")],
        ),
        ("Szpada Mężczyzn V3-V4", [("EPEE", "M", "V3"), ("EPEE", "M", "V4")]),
    ],
)
def test_NAME_RANGE_01_a_range_of_two_category_marks_is_each_category_between_them(name, expected):
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    assert parse_tournament_name(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("V2 Men's Sabre", ("SABRE", "M", "V2")),
        ("V3 Men’s épée direct", ("EPEE", "M", "V3")),
        ("V0 V1 Men’s foil", [("FOIL", "M", "V0"), ("FOIL", "M", "V1")]),
        ("FLORET MĘŻCZYZN v0v1v2", [("FOIL", "M", "V0"), ("FOIL", "M", "V1"), ("FOIL", "M", "V2")]),
        ("V2-2026 Men's épée", ("EPEE", "M", "V2")),
    ],
)
def test_NAME_RANGE_02_each_other_name_reads_as_before(name, expected):
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    assert parse_tournament_name(name) == expected


def test_NAME_FACTS_01_the_facts_of_a_name_for_the_content_validation():
    from python.tools.scrape_ftl_event_urls import name_facts

    two = name_facts("V1-2 Women’s foil direct")
    assert (two.weapon, two.gender_word, two.categories) == ("FOIL", "F", ("V1", "V2"))
    assert two.names_a_category and two.parsed

    none = name_facts("Men's épée")
    assert none.parsed and not none.names_a_category
    assert none.categories == ("V0", "V1", "V2", "V3", "V4")

    all_fencers = name_facts("Szpada kat. 2")
    assert all_fencers.parsed and all_fencers.gender_word is None  # no gender word
    assert all_fencers.weapon == "EPEE" and all_fencers.categories == ("V2",)

    mixed = name_facts("Mixed Épée")
    assert not mixed.parsed and mixed.weapon == "EPEE" and mixed.gender_word is None

    odd = name_facts("Final of the day")
    assert not odd.parsed and odd.weapon is None and odd.categories == ()


def test_FTLAPI_18_the_content_of_an_entry_is_each_fencer_with_or_without_a_place():
    rows = [*RESULT_ROWS[:4], {"competitor_id": "c6", "place": "DNF", "excluded": False}]
    api = Api({**_bodies(), f"/v2/events/{U_V2}/results": rows})
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        content = reader.content(U_V2)

    assert [(r["name"], r["place"], r["place_text"], r["country"]) for r in content["rows"]] == [
        ("Przykładowy Jan", 1, "1", "POL"),
        ("Wzorcowy Piotr", 2, "2", "POL"),
        ("Beispiel Hans", 3, "3T", "GER"),
        ("Minta Imre", 3, "3T", "HUN"),
        ("Absent Ann", None, "DNF", "GBR"),
    ]
    assert [r["age_mark"] for r in content["rows"]] == [None, "2", None, None, None]
    assert content["competitors"] == 4  # the field size of the entry
    assert content["hints"] == {"gender": "Mens", "weapon": "Epee", "age": "Vet-50"}


def test_FTLAPI_19_the_content_and_the_results_of_an_entry_cost_two_requests():
    api = Api()
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.content(U_V2)
        parsed = reader.results(U_V2)
        reader.content(U_V2)
    assert api.paths == [
        f"/v2/tournaments/{T}/events",
        f"/v2/events/{U_V2}/fencers",
        f"/v2/events/{U_V2}/results",
    ]
    assert [r.place for r in parsed.results] == [1, 2, 3, 3]


def test_FTLAPI_20_an_excluded_fencer_is_no_content_and_an_absent_field_is_an_empty_hint():
    """The API leaves an empty field out of an entry (the event that showed the
    defect has no field age on 22 entries). The hint is then empty, and the
    content validation gives a warning for it."""
    whole = _entry(U_V2, "Vet-50 Mens Epee", "Mens", "2026-11-14")
    entries = [{k: v for k, v in whole.items() if k not in ("age", "size")}]
    api = Api({**_bodies(), f"/v2/tournaments/{T}/events": entries})
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        content = reader.content(U_V2)
    assert len(content["rows"]) == 4  # c5 is excluded
    assert content["competitors"] is None
    assert content["hints"] == {"gender": "Mens", "weapon": "Epee", "age": None}


def test_FTLAPI_21_the_kept_list_keeps_the_age_and_the_size_and_no_fencer():
    from python.scrapers import ftl_api

    assert {"age", "size"} <= set(ftl_api.KEPT_FIELDS)
    entry = {**_entry(U_V2, "Vet-50 Mens Epee", "Mens", "2026-11-14"), "x": 1}
    kept = ftl_api.kept_entries([entry])
    assert kept[0]["age"] == "Vet-50" and kept[0]["size"] == 4 and "x" not in kept[0]


def test_FTLAPI_05_the_rule_of_the_gender_field_ended():
    """ADR-130 §1 supersedes the rule of 28 Nov 2026 ("gender = Mixed is the
    pool round"). The reader has no verdict from a field. An entry with the
    field Mixed and results is content as each other entry."""
    bodies = {
        **_bodies(),
        f"/v2/events/{U_MIX}/fencers": FENCERS,
        f"/v2/events/{U_MIX}/results": RESULT_ROWS,
    }
    with _reader(Api(bodies)) as reader:
        assert not hasattr(reader, "has_direct_elimination")
        assert not hasattr(reader, "joined_listing_has_direct_elimination")
        reader.listings(SCHEDULE)
        content = reader.content(U_MIX)
    assert content["hints"]["gender"] == "Mixed"
    assert [r["place"] for r in content["rows"]] == [1, 2, 3, 3]


def test_PLIST_13_an_excluded_row_and_a_fencer_with_no_result_have_their_own_lists():
    """PLIST.13 (FR-196, D1 A): the content keeps the excluded rows and the
    fencers of the source with no result row apart; the rows for the content
    validation are the same as before. No new request."""
    api = Api()
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        content = reader.content(U_V2)
    assert [r["name"] for r in content["rows"]] == [
        "Przykładowy Jan",
        "Wzorcowy Piotr",
        "Beispiel Hans",
        "Minta Imre",
    ]
    assert [(r["name"], r["country"]) for r in content["excluded_rows"]] == [("Exemple Guy", "FRA")]
    assert [(r["name"], r["country"]) for r in content["no_result_rows"]] == [("Absent Ann", "GBR")]
    assert api.paths == [
        f"/v2/tournaments/{T}/events",
        f"/v2/events/{U_V2}/fencers",
        f"/v2/events/{U_V2}/results",
    ]
