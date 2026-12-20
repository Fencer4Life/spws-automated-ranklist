"""The content validation of the ingest (ADR-130): the content of a source decides
what an entry is.

Plan: doc/plans/ingest-content-validation-plan-2026-12-16.html (rev 2, signed by
the user in chat on 16 Dec 2026). ADR-130 signed on 17 Dec 2026.

CV.C2.*   the kind of an entry, from its fencers and their places
CV.C3.*   the place pattern is the second sign
CV.C4.*   no fencer is lost
CV.C5.*   no fencer has two results
CV.C6.*   the count of the results and the competitor count
CV.C7.*   a hint that disagrees gives a warning
CV.C8.*   an entry with the age marks of two categories
CV.OVR.*  the answer of the administrator: skip a link, process a link
CV.EVT.*  the test event of 35 entries (python/tests/content_event.py)
CV.REC.*  the report in the form of the run record

Each name of a fencer is invented.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from python.pipeline import content_validation as cv
from python.tests import content_event as ev

URL = "https://www.fencingtimelive.com/events/results/"


def _rows(names_places, *, country="POL", mark=None):
    return tuple(
        cv.Row(
            name=n,
            place=p if isinstance(p, int) else None,
            place_text=str(p or ""),
            country=country,
            age_mark=mark,
        )
        for n, p in names_places
    )


def _de(names):
    """A direct elimination: two fencers at place 3 when it has four or more."""
    places = (
        [1, 2, 3, 3, *range(5, len(names) + 1)] if len(names) >= 4 else range(1, len(names) + 1)
    )
    return list(zip(names, places, strict=False))


def _pool(names):
    return [(n, i + 1) for i, n in enumerate(names)]


def _entry(
    uuid,
    name,
    rows,
    *,
    weapon: str | None = "EPEE",
    gender: str | None = "M",
    cats=("V2",),
    competitors=None,
    hints=None,
    named=True,
):
    return cv.Entry(
        uuid=uuid,
        name=name,
        url=URL + uuid,
        weapon=weapon,
        gender=gender,
        categories=tuple(cats),
        names_a_category=named,
        rows=_rows(rows) if rows and not isinstance(rows[0], cv.Row) else tuple(rows),
        competitors=competitors,
        hints=dict(hints or {}),
    )


A = [f"Wymyślony{c} Jan" for c in "abcdefgh"]
B = [f"Zmyślony{c} Adam" for c in "abcdef"]


def _event():
    """One pool round of two age categories, and the direct elimination of each."""
    return [
        _entry("P", "V2-3 Men's épée", _pool(A + B), cats=("V2", "V3")),
        _entry("D2", "V2 Men's épée direct", _de(A), cats=("V2",)),
        _entry("D3", "V3 Men's épée direct", _de(B), cats=("V3",)),
    ]


def _kinds(report):
    return {v.entry.uuid: v.kind for v in report.verdicts}


def _checks(items):
    return [f["check"] for f in items]


# ---------------------------------------------------------------------------
# C2 · the kind of an entry
# ---------------------------------------------------------------------------


def test_CV_C2_01_a_pool_round_is_an_entry_whose_fencers_all_have_a_place_in_smaller_entries():
    report = cv.validate(_event(), event_over=True)
    assert _kinds(report) == {"P": cv.POOL_ROUND, "D2": cv.RESULTS, "D3": cv.RESULTS}
    assert report.findings == []
    assert [v.entry.uuid for v in report.kept] == ["D2", "D3"]
    pool = report.verdict("P")
    assert pool.covered_by == ["V2 Men's épée direct", "V3 Men's épée direct"]
    assert pool.reason.startswith("pool round")
    assert "14" in pool.reason  # the proof: the count of the fencers


def test_CV_C2_02_no_field_and_no_word_of_the_name_decides():
    """The fields say the opposite of the content, and the kinds do not change."""
    entries = _event()
    wrong = [
        replace(entries[0], hints={"gender": "Mens", "weapon": "Epee", "age": "Vet-50"}),
        replace(entries[1], hints={"gender": "Mixed", "weapon": "Foil", "age": None}),
        replace(entries[2], hints={"gender": "Mixed", "weapon": "Foil", "age": None}),
    ]
    report = cv.validate(wrong, event_over=True)
    assert _kinds(report) == {"P": cv.POOL_ROUND, "D2": cv.RESULTS, "D3": cv.RESULTS}
    assert report.findings == []


def test_CV_C2_03_an_entry_where_no_fencer_has_a_place_is_no_place():
    entries = [
        *_event(),
        _entry("N", "V4 Men's épée direct", [(A[7], "DNF")], cats=("V4",)),
    ]
    report = cv.validate(entries, event_over=True)
    assert _kinds(report)["N"] == cv.NO_PLACE
    assert report.verdict("N").reason.startswith("no result")
    assert "DNF" in report.verdict("N").reason
    assert report.findings == []
    assert "N" not in [v.entry.uuid for v in report.kept]


def test_CV_C2_04_only_an_entry_of_the_same_weapon_and_gender_counts():
    """A fencer who fences two weapons has no effect: the foil entry is not a
    pool round because its fencers have a place in a smaller épée entry."""
    entries = [
        _entry("F", "V2 Men's foil", _de(A), weapon="FOIL"),
        _entry("E", "V2 Men's épée direct", _de(A[:6])),
        _entry("E2", "V3 Men's épée direct", _de(A[6:]), cats=("V3",)),
    ]
    report = cv.validate(entries, event_over=True)
    assert _kinds(report)["F"] == cv.RESULTS
    assert report.findings == []


def test_CV_C2_05_a_pool_round_does_not_prove_a_larger_pool_round():
    """Only an entry with results gives a final place."""
    entries = [
        _entry("BIG", "V2-3 Men's épée", _pool(A + B), cats=("V2", "V3")),
        _entry("SMALL", "V2 Men's épée", _pool(A)),
        _entry("D2", "V2 Men's épée direct", _de(A[:7])),
    ]
    report = cv.validate(entries, event_over=True)
    kinds = _kinds(report)
    assert kinds["D2"] == cv.RESULTS
    assert kinds["BIG"] == cv.RESULTS  # the fencers of B have no final place
    assert "C3" in _checks(report.findings)


def test_CV_C2_06_a_pool_round_of_each_gender_has_no_gender_in_its_name():
    """SPWS: one pool round of all fencers of a weapon. Its name gives no
    gender, so the entries of each gender of that weapon prove it."""
    women = [f"Zmyślona{c} Anna" for c in "abcd"]
    entries = [
        _entry("MIX", "Szpada", _pool(A + women), gender=None, cats=()),
        _entry("M", "Szpada Mężczyzn v2", _de(A)),
        _entry("F", "Szpada Kobiet v2", _de(women), gender="F"),
    ]
    report = cv.validate(entries, event_over=True, international=False)
    assert _kinds(report) == {"MIX": cv.POOL_ROUND, "M": cv.RESULTS, "F": cv.RESULTS}
    assert report.findings == []


# ---------------------------------------------------------------------------
# C3 · the place pattern
# ---------------------------------------------------------------------------


def test_CV_C3_01_results_with_one_fencer_at_place_3_is_a_finding_after_the_event():
    entries = [_entry("X", "V2 Men's épée", _pool(A))]
    report = cv.validate(entries, event_over=True)
    assert _kinds(report)["X"] == cv.RESULTS
    assert _checks(report.findings) == ["C3"]
    assert report.findings[0]["uuid"] == "X"
    assert report.kept == []


def test_CV_C3_02_while_the_event_is_not_over_such_an_entry_waits():
    """Its direct elimination can be not final yet (ADR-124). It holds the
    event open, and it is not a finding."""
    from python.pipeline.promotion import lifecycle

    entries = [
        _entry("X", "V2 Men's épée", _pool(A)),
        _entry("D3", "V3 Men's épée", _de(B), cats=("V3",)),
    ]
    report = cv.validate(entries, event_over=False)
    assert report.findings == []
    waits = report.verdict("X")
    assert waits.state == cv.WAITS
    assert lifecycle.is_not_final(waits.reason)
    assert [v.entry.uuid for v in report.kept] == ["D3"]


def test_CV_C3_03_fewer_than_four_placed_fencers_say_nothing():
    entries = [_entry("X", "V4 Men's foil direct", _de(A[:3]), weapon="FOIL", cats=("V4",))]
    report = cv.validate(entries, event_over=True)
    assert report.findings == []
    assert [v.entry.uuid for v in report.kept] == ["X"]


def test_CV_C3_04_a_pool_round_with_two_fencers_at_place_3_is_a_finding():
    entries = _event()
    tied = [(n, 3 if p == 4 else p) for n, p in _pool(A + B)]
    entries[0] = _entry("P", "V2-3 Men's épée", tied, cats=("V2", "V3"))
    report = cv.validate(entries, event_over=True)
    assert _kinds(report)["P"] == cv.POOL_ROUND
    assert _checks(report.findings) == ["C3"]


# ---------------------------------------------------------------------------
# C4, C5 · no fencer is lost, and no fencer has two results
# ---------------------------------------------------------------------------


def test_CV_C4_01_a_fencer_with_a_place_and_no_kept_entry_is_a_finding():
    """An entry with results and a name that gives no weapon cannot be kept."""
    entries = [
        _entry("D2", "V2 Men's épée direct", _de(A)),
        _entry("ODD", "Final of the day", _de(B), weapon=None, gender=None, cats=(), named=False),
    ]
    report = cv.validate(entries, event_over=True)
    assert _checks(report.findings) == ["C4"]
    finding = report.findings[0]
    assert finding["uuid"] == "ODD" and finding["count"] == 6
    assert "Zmyślony" not in finding["text"]  # a public line names no fencer


def test_CV_C4_02_an_entry_that_cannot_be_kept_and_loses_no_fencer_is_no_finding():
    """A second list of the same direct elimination ("Cat 2 DE"): each fencer
    has a final place in the kept entry."""
    entries = [
        _entry("D2", "V2 Men's épée direct", _de(A)),
        replace(
            _entry("SUB", "Men's épée Cat 2 DE", _de(A), cats=(), named=False),
            keepable=False,
            skip_reason="DE sub-event (the parent bracket is the result)",
        ),
    ]
    report = cv.validate(entries, event_over=True)
    assert report.findings == []
    assert [v.entry.uuid for v in report.kept] == ["D2"]
    assert report.verdict("SUB").reason == "DE sub-event (the parent bracket is the result)"


def test_CV_C5_01_a_fencer_with_a_place_in_two_kept_entries_is_a_finding():
    entries = [
        _entry("D2", "V2 Men's épée direct", _de(A)),
        _entry("D2b", "V2 Men's épée final", _de(A)),
    ]
    report = cv.validate(entries, event_over=True)
    assert "C5" in _checks(report.findings)
    c5 = next(f for f in report.findings if f["check"] == "C5")
    assert c5["count"] == 8


def test_CV_C5_02_the_domestic_route_has_the_keep_rule_for_this():
    """ADR-076: one source for each category. A listing of two categories and
    a listing of one of them hold the same fencers on purpose."""
    entries = [
        _entry("D2", "Szpada Mężczyzn v2", _de(A)),
        _entry("D23", "Szpada Mężczyzn v2v3", _de(A + B), cats=("V2", "V3")),
    ]
    report = cv.validate(entries, event_over=True, international=False)
    assert "C5" not in _checks(report.findings)


# ---------------------------------------------------------------------------
# C6 · the competitor count
# ---------------------------------------------------------------------------


def test_CV_C6_01_fewer_results_than_competitors_in_a_kept_entry_is_a_finding():
    entries = [_entry("D2", "V2 Men's épée direct", _de(A), competitors=9)]
    report = cv.validate(entries, event_over=True)
    assert _checks(report.findings) == ["C6"]
    assert "9" in report.findings[0]["text"] and "8" in report.findings[0]["text"]


def test_CV_C6_02_a_row_with_no_place_is_a_result_row():
    rows = [*_de(A[:7]), (A[7], "DNF")]
    entries = [_entry("D2", "V2 Men's épée direct", rows, competitors=8)]
    assert cv.validate(entries, event_over=True).findings == []


def test_CV_C6_03_in_an_entry_that_is_not_stored_the_difference_is_a_warning():
    entries = _event()
    entries[0] = _entry("P", "V2-3 Men's épée", _pool(A + B), cats=("V2", "V3"), competitors=15)
    report = cv.validate(entries, event_over=True)
    assert report.findings == []
    assert _checks(report.warnings) == ["C6"]


def test_CV_C6_04_no_competitor_count_is_no_check():
    entries = [_entry("D2", "V2 Men's épée direct", _de(A), competitors=None)]
    report = cv.validate(entries, event_over=True)
    assert report.findings == [] and report.warnings == []


# ---------------------------------------------------------------------------
# C7 · the hints
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hints", "expected"),
    [
        ({"gender": "Mens", "weapon": "Epee", "age": "Vet-50"}, []),
        ({"gender": "Mixed", "weapon": "Epee", "age": "Vet-50"}, ["gender"]),
        ({"gender": "Womens", "weapon": "Epee", "age": "Vet-50"}, ["gender"]),
        ({"gender": "Mens", "weapon": "Foil", "age": "Vet-50"}, ["weapon"]),
        ({"gender": "Mens", "weapon": "Epee", "age": None}, ["age"]),
        ({"gender": "Mens", "weapon": "Epee", "age": "Vet-60"}, ["age"]),
        ({"gender": "Mixed", "weapon": "Saber", "age": ""}, ["gender", "weapon", "age"]),
    ],
)
def test_CV_C7_01_a_hint_that_disagrees_is_a_warning_and_never_a_finding(hints, expected):
    entries = [_entry("D2", "V2 Men's épée direct", _de(A), hints=hints)]
    report = cv.validate(entries, event_over=True)
    assert report.findings == []
    assert [w["hint"] for w in report.warnings if w["check"] == "C7"] == expected
    assert [v.entry.uuid for v in report.kept] == ["D2"]


def test_CV_C7_02_the_age_field_of_a_name_with_two_categories_agrees_with_one_of_them():
    hints = {"gender": "Mens", "weapon": "Epee", "age": "Vet-60"}
    entries = _event()
    entries[0] = _entry("P", "V2-3 Men's épée", _pool(A + B), cats=("V2", "V3"), hints=hints)
    assert cv.validate(entries, event_over=True).warnings == []


def test_CV_C7_03_an_entry_with_no_hint_gives_no_warning():
    """A reader that gives no field (a page) gives no hint."""
    assert cv.validate(_event(), event_over=True).warnings == []


# ---------------------------------------------------------------------------
# C8 · the age marks, and the category of a kept entry (D3 A)
# ---------------------------------------------------------------------------


def test_CV_C8_01_the_category_is_the_youngest_category_that_the_name_gives():
    rows = [*_rows(_de(A[:5]), mark="2"), *_rows([(A[5], 6)], mark="1")]
    entries = [
        _entry("J", "V1-2 Women's foil direct", rows, weapon="FOIL", gender="F", cats=("V1", "V2"))
    ]
    report = cv.validate(entries, event_over=True)
    verdict = report.verdict("J")
    assert report.findings == []
    assert verdict.state == cv.KEPT and verdict.category == "V1"
    assert verdict.marks == {"V1": 1, "V2": 5}
    assert len(verdict.other_marks) == 5  # the report names each fencer of the other mark
    assert [w["check"] for w in report.warnings] == ["C8"]


def test_CV_C8_02_an_older_fencer_in_an_entry_of_one_category_is_named():
    rows = [*_rows(_de(A[:5]), mark="3"), *_rows([(A[5], 6)], mark="4")]
    entries = [_entry("J", "V3 Women's épée direct", rows, gender="F", cats=("V3",))]
    report = cv.validate(entries, event_over=True)
    verdict = report.verdict("J")
    assert verdict.category == "V3"
    assert verdict.other_marks == [A[5]]
    assert report.findings == []


def test_CV_C8_03_a_fencer_with_no_mark_is_no_difference():
    rows = [*_rows(_de(A[:5]), mark="2"), *_rows([(A[5], 6)], mark=None)]
    entries = [_entry("J", "V2 Men's épée", rows)]
    report = cv.validate(entries, event_over=True)
    assert report.verdict("J").other_marks == []
    assert report.warnings == []


def test_CV_C8_04_the_domestic_route_takes_the_category_from_the_birth_year():
    rows = [*_rows(_de(A[:5]), mark="2"), *_rows([(A[5], 6)], mark="3")]
    entries = [_entry("J", "Szpada Mężczyzn v2v3", rows, cats=("V2", "V3"))]
    report = cv.validate(entries, event_over=True, international=False)
    assert report.warnings == [] and report.verdict("J").category is None


def test_CV_C8_05_a_kept_international_entry_with_no_category_in_its_name_has_none():
    """ADR-105 §5.3 stays for it: the route refuses the event."""
    entries = [_entry("J", "Men's épée", _de(A), cats=("V0", "V1", "V2", "V3", "V4"), named=False)]
    report = cv.validate(entries, event_over=True)
    assert report.verdict("J").state == cv.KEPT
    assert report.verdict("J").category is None


# ---------------------------------------------------------------------------
# The answer of the administrator
# ---------------------------------------------------------------------------


def test_CV_OVR_01_process_keeps_an_entry_with_one_fencer_at_place_3():
    """An organizer fences a bout for place 3."""
    entries = [_entry("X", "V2 Men's épée", _pool(A))]
    report = cv.validate(entries, event_over=True, overrides={"process": [URL + "X"]})
    assert report.findings == []
    assert [v.entry.uuid for v in report.kept] == ["X"]
    assert report.verdict("X").answered == "process"


def test_CV_OVR_02_skip_takes_an_entry_out_and_its_fencers_are_not_lost():
    entries = [
        _entry("X", "V2 Men's épée", _pool(A)),
        _entry("D3", "V3 Men's épée", _de(B), cats=("V3",)),
    ]
    report = cv.validate(entries, event_over=True, overrides={"skip": [URL + "X"]})
    assert report.findings == []
    assert report.verdict("X").state == cv.ADMIN_SKIP
    assert [v.entry.uuid for v in report.kept] == ["D3"]


# ---------------------------------------------------------------------------
# The test event, and the record
# ---------------------------------------------------------------------------


def _event_report(**kw):
    from python.tests.test_ftl_api_reader import Api, _reader

    api = Api(ev.bodies(**kw))
    with _reader(api) as reader:
        listed, _skipped = reader.tournament_events_list(ev.SCHEDULE)
        entries = [cv.describe(b, reader.content(b["uuid"])) for b in listed]
    return cv.validate(entries, event_over=True), api


def test_CV_EVT_01_the_event_of_35_entries_has_23_results_8_pool_rounds_4_no_place():
    report, api = _event_report()
    by_kind: dict[str, list[str]] = {}
    for v in report.verdicts:
        by_kind.setdefault(v.kind, []).append(v.entry.name)
    assert sorted(by_kind[cv.RESULTS]) == sorted(ev.names_of(ev.RES))
    assert sorted(by_kind[cv.POOL_ROUND]) == sorted(ev.names_of(ev.POOL))
    assert sorted(by_kind[cv.NO_PLACE]) == sorted(ev.names_of(ev.DNF))
    assert (len(by_kind[cv.RESULTS]), len(by_kind[cv.POOL_ROUND]), len(by_kind[cv.NO_PLACE])) == (
        23,
        8,
        4,
    )
    assert report.findings == []
    assert len(report.kept) == 23
    # C1: one request for the list, two for each entry.
    assert len(api.requests) == 1 + 2 * 35


def test_CV_EVT_02_the_warnings_of_the_event_29_gender_14_weapon_22_age():
    report, _api = _event_report()
    hints = [w["hint"] for w in report.warnings if w["check"] == "C7"]
    assert (hints.count("gender"), hints.count("weapon"), hints.count("age")) == (29, 14, 22)
    assert sorted(w["name"] for w in report.warnings if w["check"] == "C6") == [
        "V1 Men’s épée",
        "V3-4 Men’s épée",
    ]


def test_CV_EVT_03_the_five_entries_with_the_marks_of_two_categories():
    report, _api = _event_report()
    two = {v.entry.name: (v.category, v.marks) for v in report.kept if len(v.marks) > 1}
    assert two == {
        "V1 Women’s épée direct": ("V1", {"V0": 1, "V1": 8}),
        "V3 Women’s épée direct": ("V3", {"V3": 5, "V4": 1}),
        "V3-4 Women’s foil direct": ("V3", {"V3": 2, "V4": 1}),
        "V1-2 Women’s foil direct": ("V1", {"V1": 1, "V2": 5}),
        "V3-4 Women's Sabre": ("V3", {"V3": 1, "V4": 1}),
    }
    assert {v.entry.name: v.category for v in report.kept}["V2 Men’s épée"] == "V2"


def test_CV_EVT_04_the_fencer_with_dnf_has_one_result_only():
    report, _api = _event_report()
    lone = report.verdict(ev.uuid_by_name("V0 Women’s épée direct"))
    assert lone.kind == cv.NO_PLACE and lone.placed == 0
    fencer = lone.entry.rows[0].key
    holding = [v.entry.name for v in report.kept if fencer in {r.key for r in v.entry.rows}]
    assert holding == ["V1 Women’s épée direct"]


def test_CV_EVT_05_a_lost_entry_is_a_finding():
    """The direct elimination of one category is absent from the source after
    the event: its pool round is then an entry with results and the pool pattern."""
    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    report, _api = _event_report(only=names)
    assert "C3" in _checks(report.findings)
    assert report.verdict(ev.uuid_by_name("V3-4 Men’s épée")).kind == cv.RESULTS


def test_CV_REC_01_the_record_has_each_entry_each_finding_and_each_warning():
    import json

    report, _api = _event_report()
    record = report.to_record()
    json.dumps(record)  # the run record stores it as JSON
    assert len(record["entries"]) == 35
    assert record["findings"] == [] and len(record["warnings"]) == 29 + 14 + 22 + 2 + 5
    one = next(e for e in record["entries"] if e["name"] == "V3-4 Men’s épée")
    assert one["kind"] == cv.POOL_ROUND and one["state"] == cv.POOL_ROUND
    assert one["fencers"] == 30 and one["placed"] == 30 and one["third"] == 1
    assert one["covered_by"] == ["V3 Men’s épée direct", "V4 Men’s épée direct"]
    kept = next(e for e in record["entries"] if e["name"] == "V3 Men’s épée direct")
    assert kept["state"] == cv.KEPT and kept["category"] == "V3"
    assert kept["pol"] == [
        r.name for r in report.verdict(kept["uuid"]).entry.rows if r.country == "POL"
    ]
    assert record["summary"] == {
        "entries": 35,
        "kept": 23,
        "pool_rounds": 8,
        "no_place": 4,
        "waiting": 0,
        "findings": 0,
        "warnings": 72,
    }


def test_CV_REC_02_the_lines_of_a_report_name_no_fencer():
    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    report, _api = _event_report(only=names)
    text = "\n".join([*report.lines(), report.summary_text()])
    assert "C3" in text and "V3-4 Men’s épée" in text
    assert "Zmyślon" not in text


def test_CV_REC_03_two_reports_join_into_one():
    one = cv.validate(_event(), event_over=True)
    two = cv.validate([_entry("X", "V2 Men's épée", _pool(A))], event_over=True)
    joined = cv.join([one, two])
    assert joined is not None
    assert len(joined.verdicts) == 4
    assert _checks(joined.findings) == ["C3"]
    assert cv.join([]) is None


# ---------------------------------------------------------------------------
# The walkover (ADR-066, ADR-130 §7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "  "])
def test_CV_WALK_01_a_lone_fencer_with_an_empty_place_is_a_walkover_and_the_report_says_so(text):
    rows = (cv.Row(name=A[0], place=None, place_text=text, country="POL"),)
    entries = [_entry("W", "V4 Women's foil", rows, weapon="FOIL", gender="F", cats=("V4",))]
    report = cv.validate(entries, event_over=True)
    verdict = report.verdict("W")
    assert verdict.kind == cv.RESULTS and verdict.state == cv.KEPT and verdict.placed == 1
    assert report.findings == []
    assert [w["check"] for w in report.warnings] == ["walkover"]
    assert verdict.to_record()["walkover"] is True


@pytest.mark.parametrize("text", ["DNF", "DNS", "DNQ", "dnf"])
def test_CV_WALK_02_a_lone_fencer_with_a_no_result_text_is_no_walkover(text):
    rows = (cv.Row(name=A[0], place=None, place_text=text, country="POL"),)
    entries = [_entry("W", "V4 Women's foil", rows, weapon="FOIL", gender="F", cats=("V4",))]
    report = cv.validate(entries, event_over=True)
    assert report.verdict("W").kind == cv.NO_PLACE
    assert report.kept == [] and report.warnings == []
    assert report.verdict("W").to_record()["walkover"] is False


def test_CV_WALK_03_two_fencers_with_an_empty_place_are_no_walkover():
    rows = tuple(cv.Row(name=n, place=None, place_text="", country="POL") for n in A[:2])
    entries = [_entry("W", "V4 Women's foil", rows, weapon="FOIL", gender="F", cats=("V4",))]
    assert cv.validate(entries, event_over=True).verdict("W").kind == cv.NO_PLACE


def test_CV_WALK_04_a_walkover_fencer_with_a_place_in_a_second_entry_is_a_finding():
    """No fencer has two results for one competition (C5)."""
    rows = (cv.Row(name=A[0], place=None, place_text="", country="POL"),)
    entries = [
        _entry("W", "V4 Men's épée direct", rows, cats=("V4",)),
        _entry("D3", "V3 Men's épée direct", _de(A[:6]), cats=("V3",)),
    ]
    report = cv.validate(entries, event_over=True)
    assert "C5" in _checks(report.findings)


def test_PLIST_14_the_report_is_the_same_with_and_without_the_two_new_lists():
    """PLIST.14 (FR-196): no verdict reads `excluded_rows` or `no_result_rows`.
    The invented event of 35 entries, with and without the two lists."""
    from python.tests.test_ftl_api_reader import Api, _reader

    api = Api(ev.bodies())
    with _reader(api) as reader:
        listed, _skipped = reader.tournament_events_list(ev.SCHEDULE)
        entries = [cv.describe(b, reader.content(b["uuid"])) for b in listed]
    extra = cv.Row(name="Dodatkowy Jan", place=None, country="POL")
    loaded = [replace(e, excluded_rows=(extra,), no_result_rows=(extra,)) for e in entries]
    bare = [replace(e, excluded_rows=(), no_result_rows=()) for e in entries]
    assert (
        cv.validate(loaded, event_over=True).to_record()
        == cv.validate(bare, event_over=True).to_record()
    )
    assert cv.describe(listed[0], {"rows": []}).excluded_rows == ()


# ---------------------------------------------------------------------------
# C3 · one rule for each organizer (fix I9; plan
# doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html rev 9, signed
# 20 Dec 2026). The count at place 3 is a rule of EVF only. A pool round of an
# SPWS event holds all fencers of its weapon. PZSz and FIE have no pool round.
# ---------------------------------------------------------------------------

W = [f"Zmyślona{c} Ewa" for c in "abcde"]
POOL_NAME = "Szpada kobiet i mężczyzn - eliminacje grupowe"


def _spws_event(*, pool_gender="F", pool_name=POOL_NAME, pool_rows=None):
    """An SPWS weapon: one pool round of all fencers, and three brackets with
    a bout for place 3 (one fencer at place 3). The name reader gives "F" to a
    name with „kobiet i mężczyzn”."""
    return [
        _entry(
            "P",
            pool_name,
            pool_rows if pool_rows is not None else _pool(A + B + W),
            gender=pool_gender,
            cats=(),
            named=False,
        ),
        _entry("M2", "Szpada Mężczyzn V2", _pool(A), cats=("V2",)),
        _entry("M3", "Szpada Mężczyzn V3", _pool(B), cats=("V3",)),
        _entry("K", "Szpada Kobiet V0, V1", _pool(W), gender="F", cats=("V0", "V1")),
    ]


def _states(report):
    return {v.entry.uuid: v.state for v in report.verdicts}


def test_CV_C3_05_spws_results_with_one_fencer_at_place_3_are_no_finding():
    report = cv.validate(
        [_entry("M2", "Szpada Mężczyzn V2", _pool(A))], event_over=True, organizer="SPWS"
    )
    assert report.ok
    assert _kinds(report) == {"M2": cv.RESULTS}
    assert _states(report) == {"M2": cv.KEPT}


def test_CV_C3_06_spws_entry_with_all_fencers_of_its_weapon_is_a_pool_round():
    report = cv.validate(_spws_event(), event_over=True, organizer="SPWS")
    assert report.ok
    assert _states(report) == {"P": cv.POOL_ROUND, "M2": cv.KEPT, "M3": cv.KEPT, "K": cv.KEPT}
    assert "pool" not in [w.get("hint") for w in report.warnings]


def test_CV_C3_07_spws_pool_round_of_men_only_with_the_word_men_is_a_pool_round():
    entries = [
        _entry("P", "Szpada mężczyzn - eliminacje grupowe", _pool(A + B), cats=(), named=False),
        _entry("M2", "Szpada Mężczyzn V2", _pool(A), cats=("V2",)),
        _entry("M3", "Szpada Mężczyzn V3", _pool(B), cats=("V3",)),
    ]
    report = cv.validate(entries, event_over=True, organizer="SPWS")
    assert report.ok
    assert _states(report) == {"P": cv.POOL_ROUND, "M2": cv.KEPT, "M3": cv.KEPT}


def test_CV_C3_08_spws_results_with_two_fencers_at_place_3_are_no_finding():
    report = cv.validate(
        [_entry("M2", "Szpada Mężczyzn V2", _de(A))], event_over=True, organizer="SPWS"
    )
    assert report.ok
    assert _states(report) == {"M2": cv.KEPT}


def test_CV_C3_09_evf_keeps_the_rule_of_two_fencers_at_place_3():
    entries = [_entry("M2", "V2 Men's épée", _pool(A))]
    report = cv.validate(entries, event_over=True, organizer="EVF")
    assert _checks(report.findings) == ["C3"]
    assert cv.validate(entries, event_over=True).findings == report.findings


def test_CV_C3_10_an_event_in_the_shape_of_ppw1_has_no_finding():
    entries = []
    for weapon, word in (("EPEE", "Szpada"), ("FOIL", "Floret"), ("SABRE", "Szabla")):
        groups = {
            f"{word} Mężczyzn V{n}": [f"Wymyślony{weapon}{n}{c} Jan" for c in "abcde"]
            for n in (1, 2, 3)
        }
        groups[f"{word} Kobiet V0, V1"] = [f"Zmyślona{weapon}{c} Ewa" for c in "abcd"]
        groups[f"{word} Kobiet V2, V4"] = [f"Zmyślona{weapon}{c} Ada" for c in "ab"]
        groups = dict(
            list(groups.items())[: 5 if weapon == "EPEE" else 4 if weapon == "FOIL" else 5]
        )
        everyone = [n for names in groups.values() for n in names]
        entries.append(
            _entry(
                f"P{weapon}",
                f"{word} kobiet i mężczyzn - eliminacje grupowe",
                _pool(everyone),
                weapon=weapon,
                gender="F",
                cats=(),
                named=False,
            )
        )
        for name, names in groups.items():
            entries.append(
                _entry(
                    name,
                    name,
                    _pool(names),
                    weapon=weapon,
                    gender="F" if "Kobiet" in name else "M",
                    cats=("V1",),
                )
            )
    assert len(entries) == 17
    report = cv.validate(entries, event_over=True, organizer="SPWS")
    assert report.ok
    assert report.summary()["pool_rounds"] == 3
    assert report.summary()["kept"] == 14


def test_CV_C3_11_spws_pool_fencer_with_a_dnf_row_in_a_bracket_gives_no_warning():
    event = _spws_event()
    hurt = "Wymyślonyx Jan"
    event[0] = replace(event[0], rows=_rows([*_pool(A + B + W), (hurt, 20)]))
    event[1] = replace(event[1], rows=_rows([*_pool(A), (hurt, "DNF")]))
    report = cv.validate(event, event_over=True, organizer="SPWS")
    assert report.ok
    assert _states(report)["P"] == cv.POOL_ROUND
    assert "pool" not in [w.get("hint") for w in report.warnings]


@pytest.mark.parametrize(
    ("name", "named"),
    [("Szpada - eliminacje grupowe", False), (POOL_NAME, False), ("Mixed épée V2", True)],
)
def test_CV_C3_12_spws_entry_alone_in_its_weapon_with_a_pool_sign_waits(name, named):
    entries = [
        _entry("P", name, _pool(A + B), cats=() if not named else ("V2",), named=named),
        _entry("F", "Floret Mężczyzn V2", _pool(A), weapon="FOIL"),
    ]
    open_ = cv.validate(entries, event_over=False, organizer="SPWS")
    assert open_.ok
    assert _states(open_) == {"P": cv.WAITS, "F": cv.WAITS}  # F is alone in foil (D9 A)
    over = cv.validate(entries, event_over=True, organizer="SPWS")
    assert _checks(over.findings) == ["C3"]
    assert _states(over)["P"] == cv.OPEN


def test_CV_C3_18_spws_entry_alone_in_its_weapon_waits_with_each_name():
    """D9 A (signed 20 Dec 2026): an SPWS event has a pool round for each
    weapon, so a lone entry says that the source is not complete. It waits
    while the event is open, also when its name gives an age category. After
    the end of the event, it holds results."""
    entries = [_entry("M2", "Szpada Mężczyzn V2", _pool(A))]
    open_ = cv.validate(entries, event_over=False, organizer="SPWS")
    assert open_.ok
    assert _states(open_) == {"M2": cv.WAITS}
    over = cv.validate(entries, event_over=True, organizer="SPWS")
    assert over.ok
    assert _states(over) == {"M2": cv.KEPT}


def test_CV_C3_18_an_entry_of_a_different_organizer_does_not_wait_for_that_cause():
    entries = [_entry("M2", "V2 Men's épée", _de(A))]
    for organizer in ("EVF", "FIE", "PZSz"):
        report = cv.validate(entries, event_over=False, organizer=organizer)
        assert _states(report) == {"M2": cv.KEPT}


def test_CV_C3_13_spws_pool_fencer_with_no_row_in_a_bracket_gets_a_warning_only():
    event = _spws_event(pool_rows=[*_pool(A + B + W), ("Wymyślonyx Jan", 20)])
    report = cv.validate(event, event_over=True, organizer="SPWS")
    assert report.ok
    assert _states(report) == {"P": cv.POOL_ROUND, "M2": cv.KEPT, "M3": cv.KEPT, "K": cv.KEPT}
    warning = next(w for w in report.warnings if w.get("hint") == "pool")
    assert warning["count"] == 1
    assert "Wymyślonyx" not in warning["text"]


@pytest.mark.parametrize("organizer", ["FIE", "PZSz"])
def test_CV_C3_14_15_fie_and_pzsz_results_with_one_fencer_at_place_3_are_no_finding(organizer):
    report = cv.validate(
        [_entry("M2", "V2 Men's épée", _pool(A))], event_over=True, organizer=organizer
    )
    assert report.ok
    assert _states(report) == {"M2": cv.KEPT}


@pytest.mark.parametrize("organizer", ["FIE", "PZSz"])
def test_CV_C3_14_16_fie_and_pzsz_have_no_pool_round(organizer):
    report = cv.validate(_event(), event_over=True, organizer=organizer)
    assert _checks(report.findings) == ["C2"]
    assert report.findings[0]["uuid"] == "P"
    assert _states(report)["P"] == cv.OPEN
    assert cv.validate(_event(), event_over=True, organizer="EVF").ok


def test_CV_C3_17_an_organizer_with_no_row_gets_the_rule_of_evf_and_a_warning():
    entries = [_entry("M2", "V2 Men's épée", _pool(A))]
    report = cv.validate(entries, event_over=True, organizer="NOWY")
    assert _checks(report.findings) == ["C3"]
    warning = next(w for w in report.warnings if w["check"] == "organizer")
    assert "NOWY" in warning["text"]


def test_CV_C3_17_each_organizer_of_the_registry_has_a_row():
    from python.pipeline import organizers

    codes = {f.organizer for f in organizers.FAMILIES}
    assert codes
    assert codes <= set(cv.ORGANIZER_RULES)
    assert {"EVF", "SPWS", "PZSz", "FIE"} <= set(cv.ORGANIZER_RULES)


def test_CV_C3_17_the_database_check_names_the_organizers_of_the_table_of_rules():
    """pgTAP 167 refuses an organizer of tbl_organizer that its list does not
    have. That list and the table of rules name the same organizers."""
    import re
    from pathlib import Path

    sql = Path("supabase/tests/167_event_has_an_organizer.sql").read_text(encoding="utf-8")
    listed = re.search(r"txt_code NOT IN \(([^)]*)\)", sql)
    assert listed is not None
    assert set(re.findall(r"'([^']+)'", listed.group(1))) == set(cv.ORGANIZER_RULES)


class _NoRead:
    def content(self, uuid):
        raise AssertionError("the run read the source before it knew the organizer")


def test_CV_C3_10_the_ingest_gives_the_organizer_of_the_event_to_the_validation(monkeypatch):
    from python.pipeline import international_sources as sources

    seen = {}

    def fake(entries, **kw):
        seen.update(kw)
        return cv.Report([])

    monkeypatch.setattr(cv, "validate", fake)
    sources._validated(_NoRead(), [], [], {"txt_code": "PPW1-2098-2099", "dt_end": "2098-01-01"})
    assert seen["organizer"] == "SPWS"
    sources._validated(
        _NoRead(), [], [], {"txt_code": "PPW1-2098-2099", "tbl_organizer": {"txt_code": "EVF"}}
    )
    assert seen["organizer"] == "EVF"
    sources._validated(_NoRead(), [], [], None)
    assert seen["organizer"] == "EVF"


def test_CV_ORG_02_an_event_record_with_no_organizer_stops_the_run_before_a_read():
    from python.pipeline import international_sources as sources

    listing = {"uuid": "X", "name": "Szpada Mężczyzn V2"}
    with pytest.raises(ValueError, match="EVENT_HAS_NO_ORGANIZER"):
        sources._validated(_NoRead(), [listing], [], {"txt_code": "ZZZ9-2098-2099"})


def test_CV_C3_06_spws_entries_with_the_same_fencers_and_no_pool_sign_are_results():
    """Two or more entries with the same fencers do not say which one is the
    pool round. With no pool sign in a name, each holds results."""
    entries = [
        _entry(u, f"Szpada Mężczyzn V{n}", _pool(A), cats=(f"V{n}",))
        for u, n in (("M1", 1), ("M2", 2), ("M3", 3))
    ]
    report = cv.validate(entries, event_over=True, organizer="SPWS")
    assert set(_states(report).values()) == {cv.KEPT}
