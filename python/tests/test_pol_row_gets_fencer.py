"""ADM.POL — each result printed POL at an international event gets a fencer (ADR-129).

ADR-129 §1–§5 (signed 15 Dec 2026), amending ADR-106 §1–§2 and ADR-110 §1.
A row whose source prints POL is matched in four steps, and the first step
that gives exactly one fencer ends the search:

1. exact identity (surname, first given name, a birth year in the category);
2. a stored, unrevoked alias of one fencer whose birth year does not
   contradict the category;
3. exactly one registration of any event (surname, first given name, gender,
   a declared birth year in the category; the two name words reversed fit too);
4. the matcher's link (score 95 or more, the birth year does not contradict,
   the gender fits) when the alias checker says "same person"; the printed
   name is then written as an alias.

No match makes a new fencer: from the registration of step 3 (declared birth
year), else from the source (estimated birth year). A POL row is never
PENDING, and no identity question stops a listing. A row of another country is
decided as before. All names here are invented.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.types import Overrides, PipelineContext

SEASON_END = 2026  # V1 = born 1977–1986 (the year before counts too, EVF)


def _f(fid, sur, first, by, *, gender="M", aliases=None, revoked=None, estimated=False):
    return {
        "id_fencer": fid,
        "txt_surname": sur,
        "txt_first_name": first,
        "int_birth_year": by,
        "bool_birth_year_estimated": estimated,
        "json_name_aliases": aliases,
        "json_user_confirmed_aliases": None,
        "json_revoked_aliases": revoked,
        "enum_gender": gender,
        "txt_nationality": "POL",
    }


def _reg(sur, first, by, *, gender="M", id_fencer=None, club=None):
    return {
        "txt_surname": sur,
        "txt_first_name": first,
        "int_birth_year": by,
        "enum_gender": gender,
        "id_fencer": id_fencer,
        "txt_club": club,
    }


ROSTER = [
    _f(11, "PRZYKŁADOWY", "Bogdan", 1980),  # no SPWS start
    _f(12, "WZORCOWY", "Cezary", 1981, aliases=["WZORCOWY-LIS Cezary"]),
    _f(
        13, "TESTOWY", "Dariusz", 1979, aliases=["TESTOWSKI Dariusz"], revoked=["TESTOWSKI Dariusz"]
    ),
    _f(14, "ZMYŚLONY", "Edward", 1960, aliases=["ZMYSLONY-KOT Edward"]),  # V3, not V1
    _f(15, "KOWALEWSKI", "Piotr", 1980),
    _f(16, "GOLAWSKI", "Maciej", 1982),
    _f(17, "LINKOWANY", "Feliks", 1984),  # a registration links to him
]
STARTERS: set[int] = set()


def _admit(name, country="POL", *, registrations=(), roster=ROSTER, gender="M", year=None):
    from python.pipeline.international_admission import admit

    return admit(
        name,
        country,
        category="V1",
        season_end_year=SEASON_END,
        roster=roster,
        spws_starters=STARTERS,
        registrations=registrations,
        bracket_gender=gender,
        row_birth_year=year,
    )


# ---------------------------------------------------------------------------
# ADR-129 §1 — the four steps
# ---------------------------------------------------------------------------


def test_ADM_POL_01_step_1_an_exact_identity_is_stored_without_an_spws_start():
    """ADM.POL.01 PRZYKLADOWY Bogdan, printed POL, has no SPWS start: stored by
    exact identity (ADR-129 §1 step 1; ADR-106 §1 needed a start)."""
    a = _admit("PRZYKLADOWY Bogdan")
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 11, "exact")


def test_ADM_POL_02_step_2_a_stored_alias_is_stored():
    """ADM.POL.02 an alias of one fencer, not revoked, with a birth year in
    the category, stores the row (step 2)."""
    a = _admit("WZORCOWY-LIS Cezary")
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 12, "alias")


def test_ADM_POL_03_a_revoked_alias_or_a_contradicting_year_does_not_link():
    """ADM.POL.03 a revoked alias is no alias, and an alias of a fencer whose
    confirmed year contradicts the category does not link: both rows make a
    new fencer."""
    assert _admit("TESTOWSKI Dariusz").decision == "NEW"
    assert _admit("ZMYSLONY-KOT Edward").decision == "NEW"


def test_ADM_POL_04_step_3_a_registration_with_a_fencer_link_gives_that_fencer():
    """ADM.POL.04 the row fits one registration (another event's), and the
    registration links fencer 17: the row is his (step 3)."""
    regs = [_reg("LINKOWANY-NOWY", "Feliks", 1984, id_fencer=17)]
    a = _admit("LINKOWANY-NOWY Feliks", registrations=regs)
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 17, "registration")


def test_ADM_POL_05_step_3_a_registration_without_a_link_gives_the_new_fencer_its_data():
    """ADM.POL.05 the row fits one registration with no fencer link: a new
    fencer with the declared year (not estimated), the registered gender and
    the registered name (ADR-129 §2)."""
    regs = [_reg("NIEZNANY", "Grzegorz", 1978, club="AZS Przykład")]
    a = _admit("NIEZNANY Grzegorz", registrations=regs)
    assert (a.decision, a.id_fencer, a.step) == ("NEW", None, "registration")
    assert a.fencer == {
        "txt_surname": "NIEZNANY",
        "txt_first_name": "Grzegorz",
        "int_birth_year": 1978,
        "enum_gender": "M",
    }


def test_ADM_POL_06_step_3_reversed_name_words_fit_and_take_the_source_order():
    """ADM.POL.06 (D9) the registration has the first name in the surname
    field: the row fits it, and the new fencer takes the source's order."""
    regs = [_reg("HENRYK", "Odwrotny", 1983)]
    a = _admit("ODWROTNY Henryk", registrations=regs)
    assert (a.decision, a.step) == ("NEW", "registration")
    assert a.fencer is not None
    assert (a.fencer["txt_surname"], a.fencer["txt_first_name"]) == ("ODWROTNY", "Henryk")
    assert a.fencer["int_birth_year"] == 1983


def test_ADM_POL_07_one_person_registered_twice_is_one_fit_two_years_are_none():
    """ADM.POL.07 two registrations (two events) with the same year are one
    person; two different years in the category fit nobody, so the row
    makes a fencer from the source, with an estimated year."""
    same = [_reg("DWUKROTNY", "Igor", 1980), _reg("Dwukrotny", "Igor", 1980)]
    a = _admit("DWUKROTNY Igor", registrations=same)
    assert a.fencer is not None
    assert (a.decision, a.step, a.fencer["int_birth_year"]) == ("NEW", "registration", 1980)

    two = [_reg("DWUKROTNY", "Igor", 1980), _reg("DWUKROTNY", "Igor", 1982)]
    b = _admit("DWUKROTNY Igor", registrations=two)
    assert (b.decision, b.step, b.fencer) == ("NEW", None, None)


def test_ADM_POL_08_a_registration_out_of_the_category_or_gender_does_not_fit():
    """ADM.POL.08 a declared year outside the category, or another gender,
    is no fit."""
    old = [_reg("STARSZY", "Jerzy", 1950)]
    assert _admit("STARSZY Jerzy", registrations=old).fencer is None
    woman = [_reg("INNA", "Joanna", 1980, gender="F")]
    assert _admit("INNA Joanna", registrations=woman, gender="M").fencer is None


def test_ADM_POL_09_step_4_a_same_person_fuzzy_link_is_stored_with_an_alias():
    """ADM.POL.09 KOWALEWSKI Pjotr scores 95 against KOWALEWSKI Piotr, the
    year fits and the alias checker says same person: linked, and the
    printed name is the alias to write (step 4)."""
    a = _admit("KOWALEWSKI Pjotr")
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 15, "fuzzy")
    assert a.alias == "KOWALEWSKI Pjotr"


def test_ADM_POL_10_step_4_never_links_another_first_name():
    """ADM.POL.10 GOLAWSKI Marcin scores 95 against GOLAWSKI Maciej, but the
    alias checker says another person: a new fencer, no alias."""
    a = _admit("GOLAWSKI Marcin")
    assert (a.decision, a.id_fencer, a.alias) == ("NEW", None, None)


def test_ADM_POL_11_step_4_never_links_across_genders():
    """ADM.POL.11 in a women's bracket the matcher never offers a man, so
    KOWALEWSKA Piotra makes a new fencer."""
    a = _admit("KOWALEWSKA Piotra", gender="F")
    assert a.decision == "NEW"


def test_ADM_POL_12_no_match_makes_a_fencer_and_a_pol_row_is_never_pending():
    """ADM.POL.12 a POL row with no match is NEW with no fencer data (the
    source gives it); PENDING is never the decision of a POL row."""
    a = _admit("OBCY Kamil")
    assert (a.decision, a.id_fencer, a.fencer, a.entered_for) == ("NEW", None, None, "POL")


@pytest.mark.parametrize("country", ["GER", None])
def test_ADM_POL_13_another_country_is_decided_as_before(country):
    """ADM.POL.13 (§5) a row of another country, or of none, with no SPWS
    start is rejected: no registration, no fuzzy step, no new fencer."""
    regs = [_reg("NIEZNANY", "Grzegorz", 1978)]
    assert _admit("NIEZNANY Grzegorz", country, registrations=regs).decision == "REJECTED"
    assert _admit("KOWALEWSKI Pjotr", country).decision == "REJECTED"
    assert _admit("PRZYKLADOWY Bogdan", country).decision == "REJECTED"


# ---------------------------------------------------------------------------
# ADR-129 §2 — ResolveFencers writes the fencer and the alias
# ---------------------------------------------------------------------------


def _row(name, place, country="POL", year=None):
    return ParsedResult(
        source_row_id=f"t:{name}:{place}",
        fencer_name=name,
        place=place,
        fencer_country=country,
        birth_year=year,
    )


def _resolve(rows, *, registrations=(), code="PEW3efs-2025-2026"):
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.bridge import LEGACY
    from python.pipeline.plugins.resolve_fencers import ResolveFencers

    parsed = ParsedTournament(
        source_kind=SourceKind.FTL,
        results=rows,
        weapon="FOIL",
        gender="M",
        category_hint="V1",
        season_end_year=SEASON_END,
    )
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": code}
    ctx = Context()
    ctx.data[LEGACY] = pctx
    ctx.data["parsed"] = parsed
    ctx.data["event"] = pctx.event
    db = MagicMock()
    db.fetch_fencer_db.return_value = [dict(f) for f in ROSTER]
    db.fetch_spws_starter_ids.return_value = set()
    db.fetch_registrations_for_identity.return_value = list(registrations)
    db.fetch_registration_birth_years.return_value = []
    db.insert_fencer.side_effect = [901, 902, 903]
    plugin = ResolveFencers()
    ctx._begin(plugin)
    plugin.run(ctx, Services(db=db))
    ctx._end()
    return pctx, db


def test_ADM_POL_14_a_new_fencer_is_written_with_an_estimated_year_and_stored():
    """ADM.POL.14 OBCY Kamil makes fencer 901: POL, the bracket's gender, the
    category's estimated year, marked estimated; his row is AUTO_CREATED with
    POL as its evidence, and the run's created list names him."""
    pctx, db = _resolve([_row("OBCY Kamil", 14)])
    payload = db.insert_fencer.call_args.args[0]
    assert payload["txt_surname"] == "OBCY" and payload["txt_first_name"] == "Kamil"
    assert payload["txt_nationality"] == "POL" and payload["enum_gender"] == "M"
    assert payload["bool_birth_year_estimated"] is True
    assert 1977 <= payload["int_birth_year"] <= 1986
    (m,) = pctx.matches
    assert (m.id_fencer, m.method, m.entered_for) == (901, "AUTO_CREATED", "POL")
    assert [c["id_fencer"] for c in pctx.created_fencers] == [901]


def test_ADM_POL_15_a_registration_gives_the_declared_year_not_estimated():
    """ADM.POL.15 NIEZNANY Grzegorz registered for another event, born 1978:
    the new fencer has that year, not marked estimated, so he is not
    PENDING (ADR-129 §3)."""
    regs = [_reg("NIEZNANY", "Grzegorz", 1978)]
    pctx, db = _resolve([_row("NIEZNANY Grzegorz", 21)], registrations=regs)
    payload = db.insert_fencer.call_args.args[0]
    assert (payload["int_birth_year"], payload["bool_birth_year_estimated"]) == (1978, False)
    assert pctx.matches[0].method == "AUTO_CREATED"


def test_ADM_POL_16_a_fuzzy_link_writes_the_alias_through_the_connector():
    """ADM.POL.16 the fuzzy link stores the row for fencer 15 and writes the
    printed name as his alias with db.add_fencer_alias; nothing is created."""
    pctx, db = _resolve([_row("KOWALEWSKI Pjotr", 5)])
    db.add_fencer_alias.assert_called_once_with(15, "KOWALEWSKI Pjotr")
    db.insert_fencer.assert_not_called()
    assert (pctx.matches[0].id_fencer, pctx.matches[0].method) == (15, "AUTO_MATCHED")


def test_ADM_POL_17_the_registrations_are_read_once_and_only_when_needed():
    """ADM.POL.17 one read of the registrations for the event, however many
    POL rows have no year from the source (D10: the declared year is the
    third value of such a row); none when no row is printed POL, and none
    when the source gives the year of each POL row."""
    _, db = _resolve([_row("OBCY Kamil", 1), _row("OBCY Lech", 2)])
    assert db.fetch_registrations_for_identity.call_count == 1
    _, db = _resolve([_row("PRZYKLADOWY Bogdan", 1, "GER")])
    db.fetch_registrations_for_identity.assert_not_called()
    _, db = _resolve([_row("PRZYKLADOWY Bogdan", 1, year=1980)])
    db.fetch_registrations_for_identity.assert_not_called()


def test_ADM_POL_18_the_same_new_person_twice_in_one_event_is_one_fencer():
    """ADM.POL.18 the second listing row of a fencer the run just created
    finds him by exact identity: one insert, two rows for fencer 901."""
    pctx, db = _resolve([_row("OBCY Kamil", 3), _row("OBCY Kamil", 9)])
    assert db.insert_fencer.call_count == 1
    assert [m.id_fencer for m in pctx.matches] == [901, 901]


# ---------------------------------------------------------------------------
# The recorded run carries the alias to the apply (ADR-119 §3, ADR-108)
# ---------------------------------------------------------------------------


def test_ADM_POL_19_the_recorded_run_records_the_alias_and_the_apply_writes_it():
    """ADM.POL.19 RecordingConnector records add_fencer_alias as a plan
    operation; apply_plan sends it to the connector; the reads of the
    registrations pass through to the target."""
    from python.pipeline.promotion.plan import RecordingConnector, apply_plan

    target = MagicMock()
    target.fetch_registrations_for_identity.return_value = [{"txt_surname": "X"}]
    rec = RecordingConnector(target, None, target="CERT")
    rec.add_fencer_alias(15, "KOWALEWSKI Pjotr")
    assert rec.ops == [{"op": "add_fencer_alias", "id_fencer": 15, "alias": "KOWALEWSKI Pjotr"}]
    assert rec.fetch_registrations_for_identity() == [{"txt_surname": "X"}]

    db = MagicMock()
    apply_plan(rec.ops, db)
    db.add_fencer_alias.assert_called_once_with(15, "KOWALEWSKI Pjotr")


def test_ADM_POL_20_the_connector_writes_the_alias_with_the_existing_function():
    """ADM.POL.20 DbConnector.add_fencer_alias calls fn_update_fencer_aliases
    with the one alias; fetch_registrations_for_identity reads every
    registration with its link."""
    from python.pipeline.db_connector import DbConnector

    conn = DbConnector.__new__(DbConnector)
    conn._sb = MagicMock()
    conn.add_fencer_alias(15, "KOWALEWSKI Pjotr")
    conn._sb.rpc.assert_called_once_with(
        "fn_update_fencer_aliases", {"p_id_fencer": 15, "p_alias": "KOWALEWSKI Pjotr"}
    )
    conn._sb.table.return_value.select.return_value.execute.return_value.data = [{"a": 1}]
    assert conn.fetch_registrations_for_identity() == [{"a": 1}]
    cols = conn._sb.table.return_value.select.call_args.args[0]
    for col in ("txt_surname", "txt_first_name", "enum_gender", "int_birth_year", "id_fencer"):
        assert col in cols


def test_ADM_POL_21_namesakes_who_both_fit_are_never_picked_by_a_name_step():
    """ADM.POL.21 two fencers BLIZNIAK Jan both fit V1, and one has the alias
    "BLIZNIAK Jan" (his own name without Polish letters): no alias or fuzzy
    step picks him. A registration that links one of them decides; without
    one the row is NEW."""
    twins = [
        _f(31, "BLIŹNIAK", "Jan", 1979, aliases=["BLIZNIAK Jan"]),
        _f(32, "BLIŹNIAK", "Jan", 1985),
    ]
    a = _admit("BLIZNIAK Jan", roster=twins)
    assert (a.decision, a.id_fencer, a.reason) == ("NEW", None, "two roster fencers fit")
    regs = [_reg("BLIŹNIAK", "Jan", 1985, id_fencer=32)]
    b = _admit("BLIZNIAK Jan", roster=twins, registrations=regs)
    assert (b.decision, b.id_fencer, b.step) == ("STORED", 32, "registration")


# ---------------------------------------------------------------------------
# ADR-129 §3 (D2 A): the new fencer is public at once; the gate does not wait
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "fid", "kind"),
    [
        ("PEW3efs-2026-2027", 900, "information"),  # created by this international run
        ("PEW3efs-2026-2027", 282, "identity"),  # an estimated year from before the run
        ("PPW1-2026-2027", 900, "identity"),  # the domestic route does not change (§5)
    ],
)
def test_ADM_POL_23_the_estimated_year_of_a_fencer_the_run_made_is_named_not_blocking(
    code, fid, kind
):
    """ADM.POL.23 at an international event, the estimated year of a fencer
    that the run created is information that names him: promote writes him,
    and the admin confirms the year on PROD (ADR-129 §3, D2 A, D3 A). Any
    other estimated year still blocks, as does a new domestic fencer's."""
    from python.tests.test_promotion_gate import _checks, _eval, _run

    run = _run(txt_event_code=code)
    run["jsonb_master_data"]["created"] = [
        {"id_fencer": 900, "surname": "OBCY", "first_name": "Kamil", "birth_year": 1981}
    ]
    who = {"id_fencer": fid, "surname": "OBCY", "first_name": "Kamil", "birth_year": 1981}
    result = _eval(run=run, checks=_checks(event=code, estimated_years=[who]))
    found = [f for f in result.findings if "estimated" in f.check]
    assert [f.kind for f in found] == [kind]
    assert "OBCY Kamil" in found[0].message


def test_ADM_POL_24_the_telegram_message_names_each_new_fencer_and_each_fuzzy_link():
    """ADM.POL.24 (ADR-129 §3) the message of a run names each fencer its plan
    creates, with the year and whether it is an estimate, and each alias a
    fuzzy link writes, with the fencer; a plan with neither has no message."""
    from python.pipeline.promotion.cert_apply import identity_changes_text

    ops = [
        {
            "op": "insert_fencer",
            "id_fencer": 901,
            "fencer": {
                "txt_surname": "OBCY",
                "txt_first_name": "Kamil",
                "int_birth_year": 1981,
                "bool_birth_year_estimated": True,
            },
        },
        {
            "op": "insert_fencer",
            "id_fencer": 902,
            "fencer": {
                "txt_surname": "NIEZNANY",
                "txt_first_name": "Grzegorz",
                "int_birth_year": 1978,
                "bool_birth_year_estimated": False,
            },
        },
        {"op": "add_fencer_alias", "id_fencer": 15, "alias": "KOWALEWSKI Pjotr"},
        {"op": "ingest_results", "rows": []},
    ]
    names = {15: "KOWALEWSKI Piotr"}
    text = identity_changes_text("CERT", "PEW3efs-2026-2027", ops, names)
    assert text is not None
    assert "PEW3efs-2026-2027 on CERT" in text
    assert "OBCY Kamil (#901), born 1981, an estimate: confirm the year" in text
    assert "NIEZNANY Grzegorz (#902), born 1978, declared" in text
    assert "KOWALEWSKI Pjotr → KOWALEWSKI Piotr (#15)" in text
    assert identity_changes_text("CERT", "X", [{"op": "ingest_results"}], {}) is None


def test_ADM_POL_25_the_run_record_keeps_the_country_and_the_aliases_written():
    """ADM.POL.25 (I7) the identity part of the run record keeps the federation
    the source printed for a held row, and the printed names that fuzzy links
    wrote as aliases."""
    from types import SimpleNamespace

    from python.pipeline.promotion.run_record import _identity

    held = {
        "scraped_name": "OBCY Kamil",
        "place": 9,
        "method": "PENDING",
        "notes": "held",
        "entered_for": "POL",
    }
    linked = {"scraped_name": "KOWALEWSKI Pjotr", "place": 5, "method": "AUTO_MATCHED"}
    fragment = SimpleNamespace(
        section="IDENTITY",
        payload={
            "matches": [held, linked],
            "alias_writebacks": [{"scraped": "KOWALEWSKI Pjotr", "id_fencer": 15}],
        },
    )
    got = _identity(SimpleNamespace(report=[fragment]))
    assert got["pending"] == [
        {"scraped_name": "OBCY Kamil", "place": 9, "notes": "held", "entered_for": "POL"}
    ]
    assert got["aliases"] == [{"scraped": "KOWALEWSKI Pjotr", "id_fencer": 15}]


# ---------------------------------------------------------------------------
# D10 A (signed 15 Dec 2026): always SURNAME, first name and birth year
# ---------------------------------------------------------------------------
# The user: "we always compare SURNAME Name BY. always the 3 only then we do
# this Namesake stuff". The birth year of a row is the year the source gives,
# else the declared year of its one registration, else unknown. With a known
# year a confirmed fencer fits only when the two years are equal; a fencer
# with an estimated year fits by his category and takes the year of the row.
# With no known year the category is the third value.


def test_ADM_POL_26_a_known_year_must_equal_a_confirmed_year():
    """ADM.POL.26 PRZYKLADOWY Bogdan is born 1980, confirmed. A row with the
    year 1980 is he; a row with 1983 (the same category) is another person,
    so it makes a new fencer; a row with no year fits by the category."""
    same = _admit("PRZYKLADOWY Bogdan", year=1980)
    assert (same.decision, same.id_fencer, same.step) == ("STORED", 11, "exact")
    other = _admit("PRZYKLADOWY Bogdan", year=1983)
    assert (other.decision, other.id_fencer) == ("NEW", None)
    unknown = _admit("PRZYKLADOWY Bogdan")
    assert (unknown.decision, unknown.id_fencer) == ("STORED", 11)


def test_ADM_POL_27_an_estimated_year_fits_by_category_and_takes_the_year_of_the_row():
    """ADM.POL.27 SZACOWANY Leon has an estimated year in V1: a row with the
    year 1984 is he, and the admission gives him 1984; an estimated year of
    another category is no fit."""
    roster = [
        _f(41, "SZACOWANY", "Leon", 1981, estimated=True),
        _f(42, "DALEKI", "Marek", 1960, estimated=True),
    ]
    a = _admit("SZACOWANY Leon", roster=roster, year=1984)
    assert (a.decision, a.id_fencer, a.birth_year) == ("STORED", 41, 1984)
    assert _admit("DALEKI Marek", roster=roster, year=1984).decision == "NEW"
    # No known year: the fencer keeps his estimate.
    assert _admit("SZACOWANY Leon", roster=roster).birth_year is None


def test_ADM_POL_28_the_declared_year_of_the_registration_tells_namesakes_apart():
    """ADM.POL.28 two BLIŹNIAK Jan, born 1979 and 1985, both in V1. The row
    has no year from the source; its one registration, with no fencer link,
    declares 1985: the row is the fencer born 1985, by exact identity."""
    twins = [_f(31, "BLIŹNIAK", "Jan", 1979), _f(32, "BLIŹNIAK", "Jan", 1985)]
    a = _admit("BLIZNIAK Jan", roster=twins, registrations=[_reg("BLIŹNIAK", "Jan", 1985)])
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 32, "exact")
    # The year of the source wins over nothing: 1979 is the other twin.
    assert _admit("BLIZNIAK Jan", roster=twins, year=1979).id_fencer == 31


def test_ADM_POL_29_an_alias_or_a_fuzzy_link_needs_the_same_confirmed_year():
    """ADM.POL.29 with a known year, the alias step and the fuzzy step link a
    confirmed fencer only when the years are equal."""
    assert _admit("WZORCOWY-LIS Cezary", year=1981).id_fencer == 12
    assert _admit("WZORCOWY-LIS Cezary", year=1983).decision == "NEW"
    assert _admit("KOWALEWSKI Pjotr", year=1980).id_fencer == 15
    assert _admit("KOWALEWSKI Pjotr", year=1982).decision == "NEW"


def test_ADM_POL_30_a_row_of_another_country_ignores_the_year():
    """ADM.POL.30 (§5) the rule of ADR-106 §1 for another country does not
    change: the category decides, with or without a year in the source."""
    from python.pipeline.international_admission import admit

    a = admit(
        "PRZYKLADOWY Bogdan",
        "GER",
        category="V1",
        season_end_year=SEASON_END,
        roster=ROSTER,
        spws_starters={11},
        row_birth_year=1983,
    )
    assert (a.decision, a.id_fencer) == ("STORED", 11)


def test_ADM_POL_31_the_pipeline_gives_the_year_of_the_row_and_writes_the_fencers_year():
    """ADM.POL.31 ResolveFencers gives the admission the birth year that the
    source printed. A fencer with an estimated year gets it, confirmed, with
    one write through the connector, and the run reports the move."""
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.bridge import LEGACY
    from python.pipeline.plugins.resolve_fencers import ResolveFencers

    parsed = ParsedTournament(
        source_kind=SourceKind.FTL,
        results=[_row("SZACOWANY Leon", 4, year=1984), _row("PRZYKLADOWY Bogdan", 6, year=1983)],
        weapon="FOIL",
        gender="M",
        category_hint="V1",
        season_end_year=SEASON_END,
    )
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": "PEW3efs-2025-2026"}
    ctx = Context()
    ctx.data[LEGACY] = pctx
    ctx.data["parsed"] = parsed
    ctx.data["event"] = pctx.event
    db = MagicMock()
    db.fetch_fencer_db.return_value = [
        _f(41, "SZACOWANY", "Leon", 1981, estimated=True),
        _f(11, "PRZYKŁADOWY", "Bogdan", 1980),
    ]
    db.fetch_spws_starter_ids.return_value = set()
    db.insert_fencer.return_value = 950
    plugin = ResolveFencers()
    ctx._begin(plugin)
    plugin.run(ctx, Services(db=db))
    ctx._end()

    db.update_fencer_birth_year.assert_called_once_with(41, 1984, estimated=False)
    assert [(m.id_fencer, m.method) for m in pctx.matches] == [
        (41, "AUTO_MATCHED"),
        (950, "AUTO_CREATED"),  # Bogdan born 1983 is not the fencer born 1980
    ]
    (moved,) = pctx.reconciled_fencers
    assert (moved["id_fencer"], moved["old_birth_year"], moved["new_birth_year"]) == (
        41,
        1981,
        1984,
    )
    assert moved["was_confirmed"] is False
    assert db.insert_fencer.call_args.args[0]["int_birth_year"] == 1983
    assert db.insert_fencer.call_args.args[0]["bool_birth_year_estimated"] is False


# ---------------------------------------------------------------------------
# D14 (the user's rule of 15 Dec 2026, release 2, C11): a declared year in the
# category of the bracket overwrites a confirmed year; out of it, it is ignored.
# ---------------------------------------------------------------------------


def test_ADM_POL_32_a_declared_year_in_the_category_overwrites_a_confirmed_year():
    """ADM.POL.32 PRZYKLADOWY Bogdan is born 1980, confirmed. His registration,
    with no fencer link, declares 1983, in V1. Release 1 made a new fencer.
    With D14 he is the row, and the admission gives him the declared year."""
    a = _admit("PRZYKLADOWY Bogdan", registrations=[_reg("PRZYKŁADOWY", "Bogdan", 1983)])
    assert (a.decision, a.id_fencer, a.step) == ("STORED", 11, "exact")
    assert (a.birth_year, a.overwrites_confirmed) == (1983, True)


def test_ADM_POL_33_a_declared_year_out_of_the_category_is_ignored():
    """ADM.POL.33 a declared 1960 is V3, not V1: the registration does not
    fit, the category is the third value, and no year is written."""
    a = _admit("PRZYKLADOWY Bogdan", registrations=[_reg("PRZYKŁADOWY", "Bogdan", 1960)])
    assert (a.decision, a.id_fencer, a.birth_year, a.overwrites_confirmed) == (
        "STORED",
        11,
        None,
        False,
    )


def test_ADM_POL_34_namesakes_keep_their_years():
    """ADM.POL.34 two BLIŹNIAK Jan, 1979 and 1985, confirmed. A declared 1983
    fits neither: a new fencer, and no year of a namesake is overwritten."""
    twins = [_f(31, "BLIŹNIAK", "Jan", 1979), _f(32, "BLIŹNIAK", "Jan", 1985)]
    a = _admit("BLIZNIAK Jan", roster=twins, registrations=[_reg("BLIŹNIAK", "Jan", 1983)])
    assert (a.decision, a.id_fencer, a.birth_year, a.overwrites_confirmed) == (
        "NEW",
        None,
        1983,
        False,
    )


def test_ADM_POL_35_a_year_that_the_source_prints_does_not_overwrite():
    """ADM.POL.35 D14 is about the declared year. A year of the source that
    differs from a confirmed year is still another person (D10 A)."""
    a = _admit("PRZYKLADOWY Bogdan", year=1983)
    assert (a.decision, a.overwrites_confirmed) == ("NEW", False)


def test_ADM_POL_36_the_pipeline_writes_the_declared_year_and_reports_the_overwrite():
    """ADM.POL.36 ResolveFencers writes the declared year, confirmed, and the
    run reports a move of a confirmed year, anchored on the declaration."""
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.bridge import LEGACY
    from python.pipeline.plugins.resolve_fencers import ResolveFencers

    parsed = ParsedTournament(
        source_kind=SourceKind.FTL,
        results=[_row("PRZYKLADOWY Bogdan", 6)],
        weapon="FOIL",
        gender="M",
        category_hint="V1",
        season_end_year=SEASON_END,
    )
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": "PEW3efs-2025-2026"}
    ctx = Context()
    ctx.data[LEGACY] = pctx
    ctx.data["parsed"] = parsed
    ctx.data["event"] = pctx.event
    db = MagicMock()
    db.fetch_fencer_db.return_value = [_f(11, "PRZYKŁADOWY", "Bogdan", 1980)]
    db.fetch_spws_starter_ids.return_value = set()
    db.fetch_registrations_for_identity.return_value = [_reg("PRZYKŁADOWY", "Bogdan", 1983)]
    plugin = ResolveFencers()
    ctx._begin(plugin)
    plugin.run(ctx, Services(db=db))
    ctx._end()

    db.update_fencer_birth_year.assert_called_once_with(11, 1983, estimated=False)
    db.insert_fencer.assert_not_called()
    (moved,) = pctx.reconciled_fencers
    assert (moved["old_birth_year"], moved["new_birth_year"], moved["was_confirmed"]) == (
        1980,
        1983,
        True,
    )
    assert moved["anchor"] == "declared at registration"


@pytest.mark.parametrize(
    ("code", "kind", "check"),
    [
        ("PEW3efs-2026-2027", "information", "info.declaration_over_confirmed"),
        ("PPW1-2026-2027", "identity", "identity.declaration_over_confirmed"),  # §5
    ],
)
def test_ADM_POL_37_at_an_international_event_the_overwrite_is_information(code, kind, check):
    """ADM.POL.37 the gate check that blocks a declaration over a confirmed
    year becomes information at an international event (D14). It names the
    fencer and both years. The domestic route does not change."""
    from python.tests.test_promotion_gate import _checks, _eval, _with_identity

    moved = {
        "id_fencer": 11,
        "scraped_name": "PRZYKLADOWY Bogdan",
        "old_birth_year": 1980,
        "new_birth_year": 1983,
        "was_confirmed": True,
        "anchor": "declared at registration",
    }
    run = _with_identity(reconciled=[moved])
    run["txt_event_code"] = code
    result = _eval(run=run, checks=_checks(event=code, fitting_years={"11": [1980, 1981, 1983]}))
    found = [f for f in result.findings if "declaration" in f.check]
    assert [(f.kind, f.check) for f in found] == [(kind, check)]
    assert "PRZYKLADOWY Bogdan" in found[0].message
    assert "1980" in found[0].message and "1983" in found[0].message


def test_ADM_POL_38_a_fencer_with_an_spws_start_takes_the_declared_year_too():
    """ADM.POL.38 most fencers that D14 meets have an SPWS start. ADR-106 §1
    stores such a row first; it carries the declared year and the overwrite
    too, and an estimated year of an SPWS starter takes the declared year."""
    from python.pipeline.international_admission import admit

    def go(roster, by):
        return admit(
            "PRZYKLADOWY Bogdan",
            "POL",
            category="V1",
            season_end_year=SEASON_END,
            roster=roster,
            spws_starters={11},
            registrations=[_reg("PRZYKŁADOWY", "Bogdan", by)],
            bracket_gender="M",
        )

    a = go(ROSTER, 1983)
    assert (a.decision, a.id_fencer, a.birth_year, a.overwrites_confirmed) == (
        "STORED",
        11,
        1983,
        True,
    )
    b = go([_f(11, "PRZYKŁADOWY", "Bogdan", 1981, estimated=True)], 1983)
    assert (b.id_fencer, b.birth_year, b.overwrites_confirmed) == (11, 1983, False)
    c = go(ROSTER, 1980)
    assert (c.id_fencer, c.birth_year) == (11, None)


def test_ADM_POL_39_the_ingest_does_not_make_a_deleted_fencer_again():
    """ADM.POL.39 (C3, Q1 A) the administrator deleted NIEISTNIEJĄCY Zenon,
    a fencer that an ingest made by error. The next ingest makes no fencer
    for his row and stores no result; another new fencer is made as before."""
    from python.pipeline.core.contract import Context, Services
    from python.pipeline.plugins.bridge import LEGACY
    from python.pipeline.plugins.resolve_fencers import ResolveFencers

    parsed = ParsedTournament(
        source_kind=SourceKind.FTL,
        results=[_row("NIEISTNIEJACY Zenon", 3), _row("NOWICJUSZ Kamil", 5)],
        weapon="FOIL",
        gender="M",
        category_hint="V1",
        season_end_year=SEASON_END,
    )
    pctx = PipelineContext(parsed=parsed, overrides=Overrides(), season_end_year=SEASON_END)
    pctx.event = {"id_event": 1, "txt_code": "PEW3efs-2025-2026"}
    ctx = Context()
    ctx.data[LEGACY] = pctx
    ctx.data["parsed"] = parsed
    ctx.data["event"] = pctx.event
    db = MagicMock()
    db.fetch_fencer_db.return_value = []
    db.fetch_spws_starter_ids.return_value = set()
    db.fetch_registrations_for_identity.return_value = []
    db.fetch_deleted_fencers.return_value = [
        {"txt_surname": "NIEISTNIEJĄCY", "txt_first_name": "Zenon"}
    ]
    db.insert_fencer.return_value = 951
    plugin = ResolveFencers()
    ctx._begin(plugin)
    plugin.run(ctx, Services(db=db))
    ctx._end()

    assert [(m.scraped_name, m.id_fencer, m.method) for m in pctx.matches] == [
        ("NIEISTNIEJACY Zenon", None, "EXCLUDED"),
        ("NOWICJUSZ Kamil", 951, "AUTO_CREATED"),
    ]
    assert db.insert_fencer.call_count == 1
    assert "deleted" in pctx.matches[0].notes


def test_ADM_POL_40_a_blocked_gate_tells_the_admin_that_new_fencers_wait():
    """ADM.POL.40 (ADR-129 release 3, R10) a CERT run made fencers and its gate
    blocks, so no promote follows: one message gives the count and names the
    view. It names no fencer (the message of ADM.POL.24 does). A gate that
    passed, and a plan with no new fencer, give no message."""
    from python.pipeline.promotion.cert_apply import waiting_fencers_text

    made = {"op": "insert_fencer", "id_fencer": 901, "fencer": {"txt_surname": "OBCY"}}
    ops = [made, dict(made, id_fencer=902), {"op": "ingest_results", "rows": []}]
    text = waiting_fencers_text("CERT", "PEW5efs-2026-2027", ops, gate_passed=False)
    assert text is not None
    assert "PEW5efs-2026-2027 on CERT: the gate blocks the promote" in text
    assert "2 new fencers wait in the view Fencers on CERT (Nowo zaczytani)" in text
    assert "OBCY" not in text
    one = waiting_fencers_text("CERT", "PEW5efs-2026-2027", [made], gate_passed=False)
    assert one is not None and "1 new fencer waits in the view Fencers" in one
    assert waiting_fencers_text("CERT", "X", ops, gate_passed=True) is None
    assert waiting_fencers_text("CERT", "X", [{"op": "ingest_results"}], gate_passed=False) is None
