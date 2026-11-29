"""PZSz admission — surname, first name and birth year, or a confirmed alias (ADR-111).

RTM PZSZ.ADM.01–16. A PZSz (PPS, MPS) row is kept only when exactly one
fencer in the fencer table matches its surname, its first name and the birth
year from the PZSz start list. Everything else is skipped: no fencer is
created, no alias written, no birth year changed and nothing queued for
review. Nobody matched: nothing is written at all.

The names are synthetic. The namesake case mirrors Poznań (6 October 2026):
a junior born 2008 on the start list, and our veteran of the same name born
1976.
"""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from python.pipeline.core.contract import Context, Services
from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.plugins.bridge import ensure_pctx
from python.pipeline.plugins.pzsz_admission import (
    SKIPPED,
    STORED,
    AdmitPzszRoster,
    admit,
    start_list_years,
)
from python.pipeline.plugins.pzsz_commit import CommitPzszSenior
from python.pipeline.types import Overrides
from python.scrapers.pzsz_start_list import Starter

PLUGIN_SOURCE = Path(__file__).resolve().parents[1] / "pipeline" / "plugins" / "pzsz_admission.py"


def _fencer(id_, surname, first, by, *, estimated=False, aliases=(), confirmed=(), revoked=()):
    return {
        "id_fencer": id_,
        "txt_surname": surname,
        "txt_first_name": first,
        "int_birth_year": by,
        "bool_birth_year_estimated": estimated,
        "txt_nationality": "POL",
        "enum_gender": "M",
        "json_name_aliases": list(aliases),
        "json_user_confirmed_aliases": list(confirmed),
        "json_revoked_aliases": list(revoked),
    }


def _starter(name, year):
    return Starter(name, year)


def _years(*starters):
    return start_list_years(starters)


# ---------------------------------------------------------------------------
# admit() — one row
# ---------------------------------------------------------------------------


class TestAdmit:
    def test_exact_identity_is_stored(self):
        """PZSZ.ADM.01: one roster fencer with this surname, first name and
        the start list's birth year is stored."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Wzorcowy Jan", 1971)), roster=roster)
        assert (a.decision, a.id_fencer, a.birth_year) == (STORED, 101, 1971)

    def test_a_namesake_with_another_birth_year_is_skipped(self):
        """PZSZ.ADM.02: the Poznań case — the start list's junior (2008) is
        not our veteran (1976). Skipped, and the namesake is named."""
        roster = [_fencer(156, "PRÓBNY", "Jakub", 1976)]
        a = admit("PRÓBNY Jakub", years=_years(_starter("Próbny Jakub", 2008)), roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((156, 1976),)
        assert "namesake" in a.reason

    def test_a_name_missing_from_the_start_list_is_skipped(self):
        """PZSZ.ADM.03: no start-list entry, no birth year, no admission."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Inny Ktoś", 1971)), roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "not on the start list" in a.reason

    def test_a_name_twice_on_the_start_list_is_skipped(self):
        """PZSZ.ADM.03: two starters print the same name; which birth year
        belongs to this row cannot be told."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        years = _years(_starter("Wzorcowy Jan", 1971), _starter("WZORCOWY JAN", 2005))
        a = admit("WZORCOWY Jan", years=years, roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "twice on the start list" in a.reason

    def test_two_roster_fencers_with_the_same_identity_are_skipped(self):
        """PZSZ.ADM.04: two fencers of ours share surname, first name and
        birth year — the row is not guessed onto either."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971), _fencer(102, "Wzorcowy", "Jan", 1971)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Wzorcowy Jan", 1971)), roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "two fencers" in a.reason

    def test_nobody_of_that_name_is_skipped(self):
        """PZSZ.ADM.03: a starter who is not in the fencer table."""
        a = admit("OBCY Adam", years=_years(_starter("Obcy Adam", 1990)), roster=[])
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "not in the fencer table" in a.reason

    def test_polish_letters_and_case_are_folded(self):
        """PZSZ.ADM.05: ŁĘGOWSKI Paweł on FTL, Łęgowski Paweł on the start
        list and Legowski Pawel in the roster are one identity."""
        roster = [_fencer(103, "Legowski", "Pawel", 1966)]
        a = admit("ŁĘGOWSKI Paweł", years=_years(_starter("Łęgowski Paweł", 1966)), roster=roster)
        assert (a.decision, a.id_fencer) == (STORED, 103)

    def test_a_plain_name_alias_does_not_count(self):
        """PZSZ.ADM.05 (Q4 A, kept by K1 A): a matcher alias nobody confirmed
        (json_name_aliases) is not identity, even with our canonical name on
        the start list in the right year."""
        roster = [_fencer(104, "WZORCOWY", "Jan", 1971, aliases=["ALIAS Jan"])]
        years = _years(_starter("Alias Jan", 1971), _starter("Wzorcowy Jan", 1971))
        a = admit("ALIAS Jan", years=years, roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)


# ---------------------------------------------------------------------------
# admit() — a user-confirmed alias (ADR-111 amendment K1 A, 25 Oct 2026)
# ---------------------------------------------------------------------------


def _hyphenated(**kw):
    """Mirrors PPS1e 2026/27 with synthetic names: FTL prints a hyphenated
    surname, the start list our canonical one, 1976."""
    return _fencer(139, "WZOROWY", "Adam", 1976, confirmed=["WZOROWY-DŁUGI Adam"], **kw)


class TestConfirmedAlias:
    def test_a_confirmed_alias_is_stored_under_our_names_start_list_year(self):
        """PZSZ.ADM.09: the FTL name is one fencer's confirmed alias; the
        start list prints our canonical name with our birth year: stored."""
        a = admit(
            "WZOROWY-DŁUGI Adam",
            years=_years(_starter("Wzorowy Adam", 1976)),
            roster=[_hyphenated()],
        )
        assert (a.decision, a.id_fencer, a.birth_year) == (STORED, 139, 1976)
        assert "alias" in a.reason

    def test_a_revoked_alias_is_not_used(self):
        """PZSZ.ADM.09: an alias in json_revoked_aliases is not identity."""
        a = admit(
            "WZOROWY-DŁUGI Adam",
            years=_years(_starter("Wzorowy Adam", 1976)),
            roster=[_hyphenated(revoked=["WZOROWY-DŁUGI Adam"])],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)

    def test_the_start_list_year_under_our_name_must_equal_ours(self):
        """PZSZ.ADM.10: our canonical name on the start list with another
        birth year (a junior namesake) — skipped, as without the alias."""
        a = admit(
            "WZOROWY-DŁUGI Adam",
            years=_years(_starter("Wzorowy Adam", 2008)),
            roster=[_hyphenated()],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((139, 1976),)

    def test_our_name_missing_from_the_start_list_is_skipped(self):
        """PZSZ.ADM.10: no birth year under our canonical name, nothing to
        compare: skipped."""
        a = admit(
            "WZOROWY-DŁUGI Adam",
            years=_years(_starter("Szybki Adam", 1976)),
            roster=[_hyphenated()],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)

    def test_an_alias_shared_by_two_fencers_is_skipped(self):
        """PZSZ.ADM.10: the alias must name exactly one fencer of ours."""
        other = _fencer(140, "DŁUGI", "Adam", 1976, confirmed=["WZOROWY-DŁUGI Adam"])
        years = _years(_starter("Wzorowy Adam", 1976), _starter("Długi Adam", 1976))
        a = admit("WZOROWY-DŁUGI Adam", years=years, roster=[_hyphenated(), other])
        assert (a.decision, a.id_fencer) == (SKIPPED, None)

    def test_our_name_also_printed_by_another_ftl_row_is_skipped(self):
        """PZSZ.ADM.11: the start-list entry under our name belongs to
        another FTL row, so the alias row cannot claim its birth year."""
        a = admit(
            "WZOROWY-DŁUGI Adam",
            years=_years(_starter("Wzorowy Adam", 1976)),
            roster=[_hyphenated()],
            listing=["WZOROWY-DŁUGI Adam", "WZOROWY Adam"],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)

    def test_a_canonical_namesake_is_not_overridden_by_an_alias(self):
        """PZSZ.ADM.10: when our fencers carry the FTL name canonically, the
        canonical decision stands and no alias is consulted."""
        roster = [
            _fencer(150, "ALIAS", "Jan", 1960),
            _fencer(104, "WZORCOWY", "Jan", 1971, confirmed=["ALIAS Jan"]),
        ]
        years = _years(_starter("Alias Jan", 2008), _starter("Wzorcowy Jan", 1971))
        a = admit("ALIAS Jan", years=years, roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((150, 1960),)

    def test_an_estimated_roster_year_is_compared_exactly(self):
        """PZSZ.ADM.05 (Q3 A): our estimated 1970 against a printed 1971 is a
        mismatch, skipped and reported as a namesake."""
        roster = [_fencer(105, "WZORCOWY", "Jan", 1970, estimated=True)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Wzorcowy Jan", 1971)), roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((105, 1970),)
        assert "estimated" in a.reason


# ---------------------------------------------------------------------------
# AdmitPzszRoster — the plugin step, and CommitPzszSenior after it
# ---------------------------------------------------------------------------


def _parsed(rows, gender="M"):
    return ParsedTournament(
        source_kind=SourceKind.FTL,
        results=[
            ParsedResult(source_row_id=f"r{place}", fencer_name=name, place=place)
            for name, place in rows
        ],
        parsed_date=date(2026, 10, 4),
        weapon="SABRE",
        gender=gender,
        organizer_hint="PZSz",
        season_end_year=2027,
    )


def _run(parsed, roster, start_list):
    db = MagicMock()
    db.fetch_fencer_db.return_value = roster
    db.find_or_create_tournament.return_value = 501
    ctx = Context()
    pctx = ensure_pctx(
        ctx,
        parsed=parsed,
        overrides=Overrides(),
        season_end_year=2027,
        event_code="PPS1s-2026-2027",
    )
    event = {"id_event": 7, "txt_code": "PPS1s-2026-2027", "enum_type": "PPS"}
    pctx.event = event
    ctx.set("event", event)
    svc = Services(db=db, config={"start_list": start_list})
    for plugin in (AdmitPzszRoster(), CommitPzszSenior()):
        ctx._begin(plugin)
        try:
            plugin.run(ctx, svc)
        finally:
            ctx._end()
    return ctx, db


ROSTER = [
    _fencer(101, "WZORCOWY", "Jan", 1971),
    _fencer(156, "PRÓBNY", "Jakub", 1976),
]
START = [
    _starter("Szybki Adam", 2004),
    _starter("Próbny Jakub", 2008),
    _starter("Wzorcowy Jan", 1971),
]


class TestPluginAndCommit:
    def test_stored_row_keeps_its_place_and_the_whole_field_n(self):
        """PZSZ.ADM.01: the one stored veteran keeps place 3 of 3 and N is
        the whole field, written to one SENIOR tournament."""
        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        _, db = _run(parsed, ROSTER, START)
        db.find_or_create_tournament.assert_called_once()
        assert db.find_or_create_tournament.call_args.args[3] == "SENIOR"
        # N travels with the rows (fn_ingest_tournament_results sets it), the
        # one write promote can replay (ADR-111 §6).
        db.set_tournament_participant_count.assert_not_called()
        (_, rows), kwargs = db.ingest_results.call_args
        assert [(r["id_fencer"], r["int_place"]) for r in rows] == [(101, 3)]
        assert kwargs["participant_count"] == 3

    def test_the_report_lists_every_skipped_starter_namesakes_first(self):
        """PZSZ.ADM.02: the run report names each skipped row with its
        reason; a namesake comes before a stranger."""
        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        ctx, _ = _run(parsed, ROSTER, START)
        (identity,) = [f for f in ctx.report if f.section == "IDENTITY"]
        skipped = identity.payload["skipped"]
        assert [s["scraped_name"] for s in skipped] == ["PRÓBNY Jakub", "SZYBKI Adam"]
        assert skipped[0]["namesakes"] == [{"id_fencer": 156, "birth_year": 1976}]
        assert skipped[0]["start_list_birth_year"] == 2008

    def test_the_staging_report_shows_why_each_starter_was_skipped(self):
        """PZSZ.ADM.02: the automation report lists the PZSz field's rows with
        the start list's birth year and the reason, namesakes first — not the
        domestic category split, which read every skipped row as 'no birth
        year' on the first LOCAL run (6 Oct 2026)."""
        from python.pipeline.plugins.staging_formatter import render_staging_md

        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        ctx, _ = _run(parsed, ROSTER, START)
        md = render_staging_md("PPS1s-2026-2027", None, [ctx.report], [], "stamp")
        section = md.split("## Category split per source listing", 1)[1]
        assert "PZSz senior field" in section
        assert "no birth year" not in section
        assert section.index("PRÓBNY Jakub") < section.index("SZYBKI Adam")
        assert "namesake, another birth year" in section
        assert "#156 born 1976" in section
        assert "| 2 | PRÓBNY Jakub | 2008 |" in section

    def test_nothing_is_created_linked_changed_or_queued(self):
        """PZSZ.ADM.06: no fencer, alias, birth-year change or review row,
        whatever the rows."""
        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        ctx, db = _run(parsed, ROSTER, START)
        db.insert_fencer.assert_not_called()
        db.update_fencer_birth_year.assert_not_called()
        db.merge_fencers.assert_not_called()
        db.queue_pzsz_match_review.assert_not_called()
        # An alias is never written through the connector; it travels as a
        # write-back in the IDENTITY report, which must stay empty here.
        (identity,) = [f for f in ctx.report if f.section == "IDENTITY"]
        assert identity.payload["alias_writebacks"] == []
        assert identity.payload["created"] == []

    def test_nobody_matched_writes_nothing(self):
        """PZSZ.ADM.07 (Q2 A): no tournament, no participant count, no
        result — and the run says nothing was written."""
        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2)])
        ctx, db = _run(parsed, ROSTER, START)
        db.find_or_create_tournament.assert_not_called()
        db.set_tournament_participant_count.assert_not_called()
        db.ingest_results.assert_not_called()
        committed = ctx.get("committed")
        assert committed["persisted"] is False
        assert committed["tournaments"] == []

    def test_a_confirmed_alias_row_is_committed(self):
        """PZSZ.ADM.09: as PPS1e 2026/27 place 37 — WZOROWY-DŁUGI Adam
        on FTL is stored as our #139 with the start list's 1976."""
        parsed = _parsed([("WZORCOWY Jan", 3), ("WZOROWY-DŁUGI Adam", 37)])
        start = [*START, _starter("Wzorowy Adam", 1976)]
        _, db = _run(parsed, [*ROSTER, _hyphenated()], start)
        (_, rows), _kwargs = db.ingest_results.call_args
        assert [(r["id_fencer"], r["int_place"]) for r in rows] == [(101, 3), (139, 37)]

    def test_a_fencer_is_stored_at_most_once_per_listing(self):
        """PZSZ.ADM.11: two rows resolving to one fencer (here a canonical row
        with a second given name and an alias row) are both skipped and
        reported; the rest of the listing is stored."""
        parsed = _parsed(
            [("WZORCOWY Jan", 3), ("WZOROWY Adam Jan", 10), ("WZOROWY-DŁUGI Adam", 37)]
        )
        start = [
            *START,
            _starter("Wzorowy Adam Jan", 1976),
            _starter("Wzorowy Adam", 1976),
        ]
        ctx, db = _run(parsed, [*ROSTER, _hyphenated()], start)
        (_, rows), _kwargs = db.ingest_results.call_args
        assert [(r["id_fencer"], r["int_place"]) for r in rows] == [(101, 3)]
        (identity,) = [f for f in ctx.report if f.section == "IDENTITY"]
        twice = [s for s in identity.payload["skipped"] if s["place"] in (10, 37)]
        assert len(twice) == 2
        assert all("#139" in s["reason"] for s in twice)

    def test_a_run_without_a_start_list_refuses(self):
        """PZSZ.ADM.07: without a start list there is no birth year to
        compare, so the step stops rather than skipping everyone."""
        parsed = _parsed([("WZORCOWY Jan", 1)])
        try:
            _run(parsed, ROSTER, None)
        except AssertionError as exc:
            assert "start list" in str(exc)
        else:
            raise AssertionError("AdmitPzszRoster ran without a start list")


# ---------------------------------------------------------------------------
# admit() — the start list read under each name of our fencer (ADR-111
# amendment of 29 Nov 2026, I136; plan pzsz-admission-every-name-and-rows-
# to-check-2026-11-29, Q1 A)
# ---------------------------------------------------------------------------


def _double(id_=160, **kw):
    """Mirrors PPS2e 2026/27 with synthetic names: FencingTimeLive and the
    start list both print the hyphenated surname that is our confirmed alias,
    1992; our canonical name is the first surname only. The alias is stored
    twice, once with the "(0)" mark, as the real one is."""
    return _fencer(
        id_,
        "PRZYKŁADOWA",
        "Ewa",
        1992,
        confirmed=["PRZYKŁADOWA - DRUGA (0) Ewa", "PRZYKŁADOWA - DRUGA Ewa"],
        **kw,
    )


class TestEveryNameOfOurFencer:
    def test_the_start_list_prints_the_alias_that_ftl_prints(self):
        """PZSZ.ADM.12: the row name is our confirmed alias and the start list
        prints that same name with our birth year: stored."""
        a = admit(
            "Przykładowa - Druga Ewa",
            years=_years(_starter("Przykładowa - Druga Ewa", 1992)),
            roster=[_double()],
        )
        assert (a.decision, a.id_fencer, a.birth_year) == (STORED, 160, 1992)
        assert "alias" in a.reason

    def test_the_row_name_on_the_start_list_decides_first(self):
        """PZSZ.ADM.12: the entry under the row name decides, as §2 does: its
        other year is a namesake, although our canonical name is on the start
        list in our year."""
        years = _years(_starter("Przykładowa - Druga Ewa", 2009), _starter("Przykładowa Ewa", 1992))
        a = admit("Przykładowa - Druga Ewa", years=years, roster=[_double()])
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((160, 1992),)

    def test_our_canonical_row_name_reads_the_start_list_under_our_alias(self):
        """PZSZ.ADM.13: the reverse case. FencingTimeLive prints our canonical
        name, the start list only our confirmed alias with our year: stored."""
        a = admit(
            "PRZYKŁADOWA Ewa",
            years=_years(_starter("Przykładowa - Druga Ewa", 1992)),
            roster=[_double()],
        )
        assert (a.decision, a.id_fencer, a.birth_year) == (STORED, 160, 1992)

    def test_a_second_given_name_reads_the_start_list_under_our_name(self):
        """PZSZ.ADM.13: FencingTimeLive adds a second given name, the start
        list prints our canonical name with our year: stored."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        a = admit("WZORCOWY Jan Maria", years=_years(_starter("Wzorcowy Jan", 1971)), roster=roster)
        assert (a.decision, a.id_fencer, a.birth_year) == (STORED, 101, 1971)

    def test_two_candidates_read_no_other_name(self):
        """PZSZ.ADM.13: two fencers of ours carry the row name; no other name
        is read, and both are reported."""
        roster = [_double(), _fencer(161, "Przykładowa", "Ewa", 1980)]
        a = admit(
            "PRZYKŁADOWA Ewa",
            years=_years(_starter("Przykładowa - Druga Ewa", 1992)),
            roster=roster,
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert set(a.namesakes) == {(160, 1992), (161, 1980)}

    def test_another_year_under_the_other_name_is_a_namesake(self):
        """PZSZ.ADM.14: the entry under the other name has another year (a
        junior): skipped and reported as a namesake."""
        a = admit(
            "PRZYKŁADOWA Ewa",
            years=_years(_starter("Przykładowa - Druga Ewa", 2009)),
            roster=[_double()],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((160, 1992),)
        assert "another birth year" in a.reason

    def test_another_ftl_row_prints_the_other_name(self):
        """PZSZ.ADM.14: the entry under the other name belongs to another FTL
        row of the listing, so this row cannot claim its birth year."""
        a = admit(
            "PRZYKŁADOWA Ewa",
            years=_years(_starter("Przykładowa - Druga Ewa", 1992)),
            roster=[_double()],
            listing=["PRZYKŁADOWA Ewa", "Przykładowa - Druga Ewa"],
        )
        assert (a.decision, a.id_fencer) == (SKIPPED, None)

    def test_the_other_name_twice_on_the_start_list_is_skipped(self):
        """PZSZ.ADM.14: two starters print the other name; which birth year
        belongs to this row cannot be told."""
        years = _years(
            _starter("Przykładowa - Druga Ewa", 1992), _starter("PRZYKŁADOWA-DRUGA Ewa", 2009)
        )
        a = admit("PRZYKŁADOWA Ewa", years=years, roster=[_double()])
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "twice" in a.reason

    def test_two_other_names_on_the_start_list_are_skipped(self):
        """PZSZ.ADM.14: the start list prints two other names of our fencer;
        which entry belongs to this row cannot be told."""
        roster = [
            _fencer(139, "WZOROWY", "Adam", 1976, confirmed=["WZOROWY-DŁUGI Adam", "DŁUGI Adam"])
        ]
        years = _years(_starter("Wzorowy Adam", 1976), _starter("Długi Adam", 1976))
        a = admit("WZOROWY-DŁUGI Adam", years=years, roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert a.namesakes == ((139, 1976),)


# ---------------------------------------------------------------------------
# The rows to check: a skipped row with a fencer of ours (I135, Q2 A)
# ---------------------------------------------------------------------------


def _gaps(md):
    return md.split("## Detected automation gaps", 1)[1].split("\n## ", 1)[0]


class TestRowsToCheck:
    def test_a_row_not_on_the_start_list_names_our_fencer(self):
        """PZSZ.ADM.15: as PPS2e men's place 67, the row name is our fencer's,
        the start list has no entry: skipped, and the fencer is named."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Inny Ktoś", 1971)), roster=roster)
        assert (a.decision, a.id_fencer) == (SKIPPED, None)
        assert "not on the start list" in a.reason
        assert a.namesakes == ((101, 1971),)

    def test_a_row_twice_on_the_start_list_names_our_fencer(self):
        """PZSZ.ADM.15: the row name twice on the start list."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971)]
        years = _years(_starter("Wzorcowy Jan", 1971), _starter("WZORCOWY JAN", 2005))
        a = admit("WZORCOWY Jan", years=years, roster=roster)
        assert "twice on the start list" in a.reason
        assert a.namesakes == ((101, 1971),)

    def test_two_fencers_of_ours_who_match_are_named(self):
        """PZSZ.ADM.15: two fencers of ours with one identity are both named."""
        roster = [_fencer(101, "WZORCOWY", "Jan", 1971), _fencer(102, "Wzorcowy", "Jan", 1971)]
        a = admit("WZORCOWY Jan", years=_years(_starter("Wzorcowy Jan", 1971)), roster=roster)
        assert "two fencers" in a.reason
        assert set(a.namesakes) == {(101, 1971), (102, 1971)}

    def test_two_rows_of_one_fencer_name_the_fencer(self):
        """PZSZ.ADM.15: the two rows skipped by the rule of once per listing
        name the fencer, with our birth year."""
        parsed = _parsed(
            [("WZORCOWY Jan", 3), ("WZOROWY Adam Jan", 10), ("WZOROWY-DŁUGI Adam", 37)]
        )
        start = [*START, _starter("Wzorowy Adam Jan", 1976), _starter("Wzorowy Adam", 1976)]
        ctx, _ = _run(parsed, [*ROSTER, _hyphenated()], start)
        (identity,) = [f for f in ctx.report if f.section == "IDENTITY"]
        twice = [s for s in identity.payload["skipped"] if s["place"] in (10, 37)]
        assert [s["namesakes"] for s in twice] == [[{"id_fencer": 139, "birth_year": 1976}]] * 2

    def test_the_staging_report_shows_our_fencer_in_the_column_ours(self):
        """PZSZ.ADM.15: the PZSz section names our fencer on the row, and the
        row comes before a stranger."""
        from python.pipeline.plugins.staging_formatter import render_staging_md

        parsed = _parsed([("SZYBKI Adam", 1), ("WZORCOWY Jan", 3)])
        ctx, _ = _run(parsed, ROSTER, [_starter("Szybki Adam", 2004)])
        md = render_staging_md("PPS1s-2026-2027", None, [ctx.report], [], "stamp")
        section = md.split("## Category split per source listing", 1)[1]
        assert "| 3 | WZORCOWY Jan | — | not on the start list | #101 born 1971 |" in section
        assert section.index("WZORCOWY Jan") < section.index("SZYBKI Adam")

    def test_the_head_lists_each_row_to_check(self):
        """PZSZ.ADM.16 (Q2 A): the head of the report gives the number of rows
        to check and each row, a namesake of another year too."""
        from python.pipeline.plugins.staging_formatter import render_staging_md

        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        ctx, _ = _run(
            parsed, ROSTER, [_starter("Szybki Adam", 2004), _starter("Próbny Jakub", 2008)]
        )
        gaps = _gaps(render_staging_md("PPS1s-2026-2027", None, [ctx.report], [], "stamp"))
        assert "No automation gaps detected" not in gaps
        assert "**2 PZSz row(s) to check**" in gaps
        assert "place 2: PRÓBNY Jakub" in gaps and "#156 born 1976" in gaps
        assert "place 3: WZORCOWY Jan" in gaps and "#101 born 1971" in gaps
        assert "SZYBKI Adam" not in gaps

    def test_a_report_with_no_row_to_check_keeps_its_head(self):
        """PZSZ.ADM.16: a stranger and a stored row are not rows to check."""
        from python.pipeline.plugins.staging_formatter import render_staging_md

        parsed = _parsed([("SZYBKI Adam", 1), ("WZORCOWY Jan", 3)])
        ctx, _ = _run(parsed, ROSTER, START)
        gaps = _gaps(render_staging_md("PPS1s-2026-2027", None, [ctx.report], [], "stamp"))
        assert "No automation gaps detected" in gaps

    def test_the_formatter_counts_the_rows_to_check(self):
        """PZSZ.ADM.16: the staging step keeps the number for the caption."""
        from python.pipeline.plugins.staging_formatter import StagingFormatter

        parsed = _parsed([("SZYBKI Adam", 1), ("PRÓBNY Jakub", 2), ("WZORCOWY Jan", 3)])
        run_ctx, _ = _run(
            parsed, ROSTER, [_starter("Szybki Adam", 2004), _starter("Próbny Jakub", 2008)]
        )
        ctx = Context()
        ctx.data["_bracket_reports"] = [run_ctx.report]
        ctx.data["event"] = {"txt_code": "PPS1s-2026-2027"}
        plugin = StagingFormatter()
        ctx._begin(plugin)
        try:
            plugin.run(ctx, Services(db=None, config={"md_target": "none"}))
        finally:
            ctx._end()
        assert ctx.get("_rows_to_check") == 2

    def test_the_caption_gives_the_number_of_rows_to_check(self):
        """PZSZ.ADM.16: Telegram shows the number before the file is open; with
        none, the caption stays as it is."""
        from python.pipeline import ingest_cli
        from python.pipeline.notifications import TelegramNotifier

        notifier = MagicMock()
        post = MagicMock()
        post.get.side_effect = lambda k, *a: {"_rendered_md": "# r", "_rows_to_check": 3}.get(k)
        ingest_cli._send_staging_via_telegram(notifier, "PPS2e-2026-2027", post, n_tournaments=2)
        assert notifier.send_staging_report.call_args.kwargs["extras"]["rows_to_check"] == 3

        notif = TelegramNotifier(bot_token="ABC", chat_id="123")
        captions = []
        for extras in ({"rows_to_check": 3}, {"rows_to_check": 0}, {}):
            with patch.object(notif, "send_document") as send:
                notif.send_staging_report(
                    event_code="PPS2e-2026-2027", md_bytes=b"# r", kind="full", extras=extras
                )
                captions.append(send.call_args.args[2])
        assert "3 PZSz rows to check" in captions[0]
        assert "to check" not in captions[1] and "to check" not in captions[2]


class TestIndependence:
    def test_shares_nothing_with_the_evf_admission(self):
        """PZSZ.ADM.08: the PZSz plugin began as a copy of the EVF admission
        and imports nothing from it, so a change on either side cannot alter
        the other."""
        tree = ast.parse(PLUGIN_SOURCE.read_text(encoding="utf-8"))
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        } | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        assert not any("international_admission" in m for m in imported), imported
