"""FAGE — the age of a fencer does not come from a bracket of two age categories.

ADR-129, amendment of 2026-12-17 (R16 to R21), and ADR-130, amendment of
2026-12-17 (signed by the user on 2026-12-17: "Sign, D2 = A", "Sign both").

The general rule stays for a bracket with one age category. A bracket whose
fencers have the age marks of two or more categories, or whose name gives two
or more categories, is the exception. In it the bracket says nothing about the
age of one fencer:

- the age category of a fencer is the age mark of the row; with no mark it is
  one of the categories that the bracket holds;
- each step of the admission uses that category;
- the birth year comes from the fencer table, then the entry list, then an
  estimate from the age mark, then an estimate from a bracket of one age
  category; with none of them the fencer has no birth year, the run gives an
  error and goes on (D2 A).

The result keeps the tournament of the bracket. All names here are invented.
The season ends in 2026: V0 is 1987 to 1996, V1 1977 to 1986, V2 1967 to 1976,
V3 1957 to 1966.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.types import Overrides, PipelineContext

SEASON_END = 2026
TWO = "V1-2 Women's foil direct"  # a name of two age categories
ONE = "V1 Women's épée direct"  # a name of one age category


def _f(fid, sur, first, by, *, gender="F", estimated=False, nat="POL"):
    return {
        "id_fencer": fid,
        "txt_surname": sur,
        "txt_first_name": first,
        "int_birth_year": by,
        "bool_birth_year_estimated": estimated,
        "json_name_aliases": None,
        "json_user_confirmed_aliases": None,
        "json_revoked_aliases": None,
        "enum_gender": gender,
        "txt_nationality": nat,
    }


def _reg(sur, first, by, *, gender="F", id_fencer=None):
    return {
        "txt_surname": sur,
        "txt_first_name": first,
        "int_birth_year": by,
        "enum_gender": gender,
        "id_fencer": id_fencer,
        "txt_club": None,
    }


ROSTER = [
    _f(21, "STARSZA", "Anna", 1971),  # V2
    _f(22, "MŁODSZA", "Beata", 1991),  # V0
    _f(23, "RÓWNA", "Celina", 1981),  # V1
    _f(24, "IMIENNICZKA", "Dorota", 1961),  # V3, a namesake of a row of V1 or V2
    _f(25, "POTWIERDZONA", "Ewa", 1969),  # V2, a registration declares 1972
    _f(26, "ZAGRANICZNA", "Flora", 1971, nat="GER"),  # V2, with an SPWS start
]
STARTERS = {26}


def _row(name, place, *, mark=None, country="POL", year=None):
    return ParsedResult(
        source_row_id=f"t:{name}:{place}",
        fencer_name=name,
        place=place,
        fencer_country=country,
        birth_year=year,
        raw_age_marker=mark,
    )


def _parsed(rows, *, name=TWO, category="V1"):
    return ParsedTournament(
        source_kind=SourceKind.FTL,
        results=rows,
        weapon="FOIL",
        gender="F",
        category_hint=category,
        season_end_year=SEASON_END,
        tournament_name=name,
        source_url="https://www.fencingtimelive.com/events/results/" + "AB" * 16,
    )


def _resolve(rows, *, name=TWO, category="V1", registrations=(), roster=ROSTER):
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.bridge import LEGACY
    from python.pipeline.plugins.resolve_fencers import ResolveFencers

    parsed = _parsed(rows, name=name, category=category)
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": "PEW9f-2025-2026"}
    ctx = Context()
    ctx.data[LEGACY] = pctx
    ctx.data["parsed"] = parsed
    ctx.data["event"] = pctx.event
    db = MagicMock()
    db.fetch_fencer_db.return_value = [dict(f) for f in roster]
    db.fetch_spws_starter_ids.return_value = set(STARTERS)
    db.fetch_registrations_for_identity.return_value = list(registrations)
    db.fetch_registration_birth_years.return_value = []
    db.insert_fencer.side_effect = [901, 902, 903, 904, 905, 906]
    plugin = ResolveFencers()
    ctx._begin(plugin)
    plugin.run(ctx, Services(db=db))
    ctx._end()
    return pctx, db


# ---------------------------------------------------------------------------
# R17: the age categories of a bracket and of a fencer
# ---------------------------------------------------------------------------


def test_FAGE_01_a_bracket_holds_the_categories_of_its_marks_and_of_its_name():
    """FAGE.01 the two signs of the exception: the age marks of the fencers, or
    the name of the bracket. A bracket with one category in its name and in its
    marks holds one category."""
    from python.pipeline.international_admission import bracket_age_categories

    by_name = _parsed([_row("A Anna", 1), _row("B Beata", 2)], name=TWO)
    assert bracket_age_categories(by_name) == ("V1", "V2")
    by_marks = _parsed([_row("A Anna", 1, mark="0"), _row("B Beata", 2, mark="1")], name=ONE)
    assert bracket_age_categories(by_marks) == ("V0", "V1")
    one = _parsed([_row("A Anna", 1, mark="1"), _row("B Beata", 2)], name=ONE)
    assert bracket_age_categories(one) == ("V1",)
    # A name that gives no age category adds nothing to the category of the bracket.
    no_name = _parsed([_row("A Anna", 1)], name="Szpada Kobiet", category="V2")
    assert bracket_age_categories(no_name) == ("V2",)


def test_FAGE_02_the_category_of_a_fencer_is_the_own_mark_else_each_of_the_bracket():
    """FAGE.02 the age mark of the row is the category of the fencer. With no
    mark it is one of the categories that the bracket holds."""
    from python.pipeline.international_admission import fencer_age_categories

    held = ("V1", "V2")
    assert fencer_age_categories(_row("A Anna", 1, mark="2"), held) == ("V2",)
    assert fencer_age_categories(_row("A Anna", 1, mark="0"), ("V1",)) == ("V0",)
    assert fencer_age_categories(_row("A Anna", 1), held) == ("V1", "V2")
    assert fencer_age_categories(_row("A Anna", 1), ("V1",)) == ("V1",)


# ---------------------------------------------------------------------------
# R17: who the fencer is
# ---------------------------------------------------------------------------


def test_FAGE_03_a_fencer_of_the_older_category_is_the_fencer_of_the_table():
    """FAGE.03 the case of Łomianki: a fencer born 1971 has the mark (2) in a
    bracket that is stored as V1. She is fencer 21. No fencer is made."""
    pctx, db = _resolve([_row("STARSZA Anna", 3, mark="2")])
    (m,) = pctx.matches
    assert (m.id_fencer, m.method) == (21, "AUTO_MATCHED")
    db.insert_fencer.assert_not_called()
    assert pctx.created_fencers == []


def test_FAGE_04_a_fencer_of_a_younger_category_in_a_bracket_of_one_name_category():
    """FAGE.04 the second case of Łomianki: a V0 fencer with the mark (0) in a
    bracket whose name gives V1 only. The marks of the bracket show the
    exception, and she is fencer 22."""
    rows = [_row("RÓWNA Celina", 1, mark="1"), _row("MŁODSZA Beata", 7, mark="0")]
    pctx, db = _resolve(rows, name=ONE)
    assert [(m.id_fencer, m.method) for m in pctx.matches] == [
        (23, "AUTO_MATCHED"),
        (22, "AUTO_MATCHED"),
    ]
    db.insert_fencer.assert_not_called()


def test_FAGE_05_with_no_mark_a_bracket_of_two_categories_accepts_each_of_them():
    """FAGE.05 a source with no age marks: the name gives V1 and V2, and a
    fencer of each of them is the fencer of the table."""
    pctx, db = _resolve([_row("STARSZA Anna", 3), _row("RÓWNA Celina", 4)])
    assert [m.id_fencer for m in pctx.matches] == [21, 23]
    db.insert_fencer.assert_not_called()


def test_FAGE_06_a_namesake_of_a_different_category_does_not_match():
    """FAGE.06 IMIENNICZKA Dorota of the table is V3. A row with the mark (2)
    is a different person, and so is a row with no mark in a bracket of V1 and
    V2: the birth year still tells namesakes apart."""
    pctx, db = _resolve([_row("IMIENNICZKA Dorota", 2, mark="2")])
    assert pctx.matches[0].method == "AUTO_CREATED"
    pctx, db = _resolve([_row("IMIENNICZKA Dorota", 2)])
    assert pctx.matches[0].method == "AUTO_CREATED"


def test_FAGE_07_a_bracket_of_one_category_follows_the_general_rule():
    """FAGE.07 the general rule stays: in a bracket of V1 only, with no mark, a
    fencer of V2 is not the row (ADR-129 §1), and a fencer of V1 is."""
    rows = [_row("STARSZA Anna", 1), _row("RÓWNA Celina", 2)]
    pctx, db = _resolve(rows, name=ONE)
    assert [m.method for m in pctx.matches] == ["AUTO_CREATED", "AUTO_MATCHED"]


def test_FAGE_08_a_row_of_a_different_country_follows_the_same_rule():
    """FAGE.08 ZAGRANICZNA Flora has an SPWS start, and the source prints GER.
    With the mark (2) in the bracket stored as V1 she is fencer 26. Before, the
    category of the bracket rejected her row, and the result was lost."""
    pctx, db = _resolve([_row("ZAGRANICZNA Flora", 5, mark="2", country="GER")])
    assert [(m.id_fencer, m.entered_for) for m in pctx.matches] == [(26, "GER")]
    assert pctx.rejected == []


def test_FAGE_09_the_result_keeps_the_category_of_the_bracket():
    """FAGE.09 the admission uses the category of the fencer. The row goes on
    with the category of the bracket, so the result is in its tournament."""
    from python.pipeline.stages import _admit_international_rows

    row = _row("STARSZA Anna", 3, mark="2")
    parsed = _parsed([row])
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": "PEW9f-2025-2026"}
    db = MagicMock()
    db.fetch_spws_starter_ids.return_value = set()
    db.fetch_registrations_for_identity.return_value = []
    roster = [dict(f) for f in ROSTER]
    ((cat, r, admission),) = list(_admit_international_rows(pctx, [("V1", row)], roster, db))
    assert cat == "V1" and r is row
    assert (admission.decision, admission.id_fencer) == ("STORED", 21)


def test_FAGE_10_six_fencers_of_two_categories_are_six_fencers_of_the_table():
    """FAGE.10 a bracket with the structure of "V1-2 Women's foil direct" of
    Łomianki: one fencer of V1 and five of V2, each in the fencer table. The
    run makes no fencer."""
    roster = [_f(40 + i, f"ZMYŚLONA{chr(65 + i)}", "Ida", 1970 + i) for i in range(5)]
    roster.append(_f(46, "ZMYŚLONAF", "Ida", 1980))
    rows = [_row(f"ZMYŚLONA{chr(65 + i)} Ida", i + 1, mark="2") for i in range(5)]
    rows.append(_row("ZMYŚLONAF Ida", 6, mark="1"))
    pctx, db = _resolve(rows, roster=roster)
    assert {m.id_fencer for m in pctx.matches} == {40, 41, 42, 43, 44, 46}
    assert len(pctx.matches) == 6
    db.insert_fencer.assert_not_called()


# ---------------------------------------------------------------------------
# R18: the order of the sources of a birth year
# ---------------------------------------------------------------------------


def test_FAGE_11_the_entry_list_gives_the_declared_year_of_the_fencers_category():
    """FAGE.11 source 2: NOWA Greta is not in the fencer table. Her
    registration declares 1972, which is V2, and her mark is (2). Before, the
    run dropped the registration because 1972 is not V1, and estimated."""
    regs = [_reg("NOWA", "Greta", 1972)]
    pctx, db = _resolve([_row("NOWA Greta", 4, mark="2")], registrations=regs)
    payload = db.insert_fencer.call_args.args[0]
    assert (payload["int_birth_year"], payload["bool_birth_year_estimated"]) == (1972, False)
    assert pctx.created_fencers[0]["birth_year_source"] == "entry list"


def test_FAGE_12_the_declared_year_replaces_a_confirmed_year_in_the_fencers_category():
    """FAGE.12 rule R2 (D14) with the category of the fencer: POTWIERDZONA Ewa
    is born 1969, confirmed, and her registration declares 1972. She has the
    mark (2). She is the row, and the declared year replaces her year."""
    from python.pipeline.international_admission import admit

    a = admit(
        "POTWIERDZONA Ewa",
        "POL",
        category=("V2",),
        season_end_year=SEASON_END,
        roster=[dict(f) for f in ROSTER],
        spws_starters=set(),
        registrations=[_reg("POTWIERDZONA", "Ewa", 1972)],
        bracket_gender="F",
    )
    assert (a.decision, a.id_fencer) == ("STORED", 25)
    assert (a.birth_year, a.overwrites_confirmed) == (1972, True)


def test_FAGE_13_a_late_entry_with_an_age_mark_gets_the_estimate_of_the_mark():
    """FAGE.13 source 3: no fencer of the table, no registration, the mark (2).
    The estimate is a year of V2, not of the bracket's V1, and it has the mark
    of an estimate."""
    pctx, db = _resolve([_row("SPÓŹNIONA Hanna", 5, mark="2")])
    payload = db.insert_fencer.call_args.args[0]
    assert 1967 <= payload["int_birth_year"] <= 1976
    assert payload["bool_birth_year_estimated"] is True
    assert pctx.created_fencers[0]["birth_year_source"] == "age mark"


def test_FAGE_14_a_late_entry_with_no_mark_in_a_bracket_of_one_category():
    """FAGE.14 source 4: no mark, and the bracket holds one age category. The
    estimate is a year of that category (the general rule, ADM.POL.14)."""
    pctx, db = _resolve([_row("SPÓŹNIONA Hanna", 5)], name=ONE)
    payload = db.insert_fencer.call_args.args[0]
    assert 1977 <= payload["int_birth_year"] <= 1986
    assert payload["bool_birth_year_estimated"] is True
    assert pctx.created_fencers[0]["birth_year_source"] == "bracket"


def test_FAGE_15_no_data_gives_no_birth_year_and_the_run_goes_on():
    """FAGE.15 source 5 (D2 A): no fencer of the table, no registration, no age
    mark, and a bracket of two age categories. No year is invented. The new
    fencer has no birth year, the result is stored, and each other row too."""
    rows = [_row("BEZDANYCH Irena", 2), _row("STARSZA Anna", 3, mark="2")]
    pctx, db = _resolve(rows)
    payload = db.insert_fencer.call_args.args[0]
    assert payload["int_birth_year"] is None
    assert payload["bool_birth_year_estimated"] is False
    assert [(m.id_fencer, m.method) for m in pctx.matches] == [
        (901, "AUTO_CREATED"),
        (21, "AUTO_MATCHED"),
    ]
    made = pctx.created_fencers[0]
    assert made["birth_year_source"] == "none"
    assert made["bracket_categories"] == ["V1", "V2"]


def _listings(created, *, name=TWO):
    return {
        "rounds": [
            {
                "name": name,
                "url": "https://www.fencingtimelive.com/events/results/" + "AB" * 16,
                "identity": {"created": created},
            }
        ]
    }


def test_FAGE_16_the_error_names_each_fact_and_has_the_link_to_the_bracket():
    """FAGE.16 the error of source 5: the name of the fencer, the four facts,
    the bracket with its categories, and the link to its results. A run with no
    such fencer has no error."""
    from python.pipeline.international_admission import birth_year_no_data_error

    made = {
        "id_fencer": 901,
        "txt_surname": "BEZDANYCH",
        "txt_first_name": "Irena",
        "birth_year": None,
        "birth_year_source": "none",
        "bracket_categories": ["V1", "V2"],
    }
    text = birth_year_no_data_error("PEW9f-2025-2026", _listings([made]))
    assert text is not None
    assert "PEW9f-2025-2026: the birth year of BEZDANYCH Irena cannot be estimated" in text
    assert "no fencer of the fencer table has this name" in text
    assert "the entry list of the event has no registration with this name" in text
    assert "the name has no age mark in the source" in text
    assert f'the bracket "{TWO}" holds more than one age category (V1, V2)' in text
    assert "https://www.fencingtimelive.com/events/results/" + "AB" * 16 in text
    estimated = dict(made, birth_year=1971, birth_year_source="age mark")
    assert birth_year_no_data_error("PEW9f-2025-2026", _listings([estimated])) is None
    assert birth_year_no_data_error("PEW9f-2025-2026", {"rounds": []}) is None
    # A bracket with no age category at all: the text says so.
    del made["bracket_categories"]
    text = birth_year_no_data_error("PEW9f-2025-2026", _listings([made]))
    assert text is not None and f'the bracket "{TWO}" gives no age category' in text


def test_FAGE_17_the_run_sends_the_error_and_the_log_gives_the_count_only(capsys):
    """FAGE.17 Telegram gets the full text as an error. The public log of the
    job gives the count and no name."""
    from python.pipeline.promotion.cert_apply import _send_birth_year_errors

    made = {
        "id_fencer": 901,
        "txt_surname": "BEZDANYCH",
        "txt_first_name": "Irena",
        "birth_year": None,
        "birth_year_source": "none",
        "bracket_categories": ["V1", "V2"],
    }
    notifier = MagicMock()
    plan = SimpleNamespace(listings=_listings([made]))
    _send_birth_year_errors("PEW9f-2025-2026", plan, notifier)
    (sent,) = [c.args[0] for c in notifier.error.call_args_list]
    assert "BEZDANYCH Irena" in sent
    printed = capsys.readouterr().out
    assert "1 new fencer" in printed and "BEZDANYCH" not in printed
    notifier.reset_mock()
    _send_birth_year_errors("PEW9f-2025-2026", SimpleNamespace(listings={"rounds": []}), notifier)
    notifier.error.assert_not_called()


@pytest.mark.parametrize(
    ("mark", "name", "expected"),
    [("2", TWO, "V2"), (None, ONE, "V1"), (None, TWO, None), ("0", ONE, "V0")],
)
def test_FAGE_18_the_category_of_an_estimate(mark, name, expected):
    """FAGE.18 the estimate comes from the age mark, else from a bracket of one
    age category, else from nothing."""
    from python.pipeline.international_admission import (
        bracket_age_categories,
        estimate_category,
    )

    row = _row("A Anna", 1, mark=mark)
    held = bracket_age_categories(_parsed([row], name=name))
    assert estimate_category(row, held) == expected


def test_FAGE_20_a_new_fencer_with_no_birth_year_waits_the_gate_holds_the_promote():
    """FAGE.20 (ADR-129 R18, D2 A): a new fencer whose birth year no data gives
    waits in the view Fencers under "Nowo zaczytani". In the system, a fencer
    that waits is on CERT only (R9), so the gate holds the promote until the
    administrator gives the year. The finding names the fencer and the view,
    once: the line of an estimated year does not repeat it. A new fencer whose
    year has a source holds nothing."""
    from python.tests.test_promotion_gate import _checks, _eval, _run

    code = "PEW9f-2025-2026"
    made = {
        "id_fencer": 901,
        "scraped_name": "BEZDANYCH Irena",
        "txt_surname": "BEZDANYCH",
        "txt_first_name": "Irena",
        "birth_year": None,
        "birth_year_source": "none",
        "bracket_categories": ["V1", "V2"],
    }
    who = {"id_fencer": 901, "surname": "BEZDANYCH", "first_name": "Irena", "birth_year": None}

    def findings(created):
        run = _run(txt_event_code=code)
        run["jsonb_master_data"]["created"] = [dict(who)]
        run["jsonb_listings"]["rounds"][0]["identity"]["created"] = [created]
        result = _eval(run=run, checks=_checks(event=code, estimated_years=[who]))
        return [f for f in result.findings if "BEZDANYCH" in f.message]

    (found,) = findings(made)
    assert (found.kind, found.check) == ("identity", "identity.new_fencer_no_birth_year")
    assert "BEZDANYCH Irena (#901)" in found.message
    assert "Nowo zaczytani" in found.message
    # With a source of the year, the fencer is information only, as before.
    (found,) = findings(dict(made, birth_year=1981, birth_year_source="age mark"))
    assert (found.kind, found.check) == ("information", "info.new_fencer_estimated_year")
