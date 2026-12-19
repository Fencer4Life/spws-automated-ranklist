"""PLIST.01–16, 34 — the participation list of an event (FR-196).

Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
release 2 (rev 2, signed 2026-12-19), with D1 = A of
doc/plans/participation-list-source-facts-2026-12-19.html: a fencer of the
source with no result row in the weapon is a pair with the mark DNS.

The builder takes the entries of the content validation of the run and gives
one pair for each fencer and weapon: the key is the folded name, the country
and the weapon. All names are invented.
"""

from __future__ import annotations

from python.pipeline import participation_list as pl
from python.pipeline.content_validation import Entry, Row
from python.pipeline.promotion import plan


def row(name: str, place: int | None = None, text: str = "", country: str = "POL", mark=None):
    return Row(name=name, place=place, place_text=text, country=country, age_mark=mark)


def entry(
    uuid: str,
    weapon: str,
    gender: str | None,
    cats: tuple[str, ...],
    rows=(),
    excluded=(),
    no_result=(),
) -> Entry:
    return Entry(
        uuid=uuid,
        name=f"entry {uuid}",
        url=f"https://example.test/{uuid}",
        weapon=weapon,
        gender=gender,
        categories=cats,
        rows=tuple(rows),
        excluded_rows=tuple(excluded),
        no_result_rows=tuple(no_result),
    )


def pairs_of(entries) -> dict[tuple[str, str], pl.Pair]:
    return {(p.weapon, p.key): p for p in pl.build(entries).pairs}


POOL = "pool"


class TestOnePairForEachFencerAndWeapon:
    def test_pool_round_and_two_brackets_give_one_pair(self) -> None:
        """PLIST.01"""
        out = pairs_of(
            [
                entry(POOL, "EPEE", None, ("V1", "V2"), [row("WZORCOWY Jan", 3)]),
                entry("b1", "EPEE", "M", ("V1",), [row("WZORCOWY Jan", 2)]),
                entry("b2", "EPEE", "M", ("V1", "V2"), [row("Wzorcowy Jan", 5)]),
            ]
        )
        assert list(out) == [("EPEE", "wzorcowy jan|POL")]
        assert out[("EPEE", "wzorcowy jan|POL")].counted

    def test_two_and_three_weapons_give_two_and_three_pairs(self) -> None:
        """PLIST.02"""
        two = pl.build(
            [
                entry("e", "EPEE", "M", ("V1",), [row("PRZYKLAD Adam", 1)]),
                entry("f", "FOIL", "M", ("V1",), [row("PRZYKLAD Adam", 2)]),
            ]
        )
        assert len(two.pairs) == 2
        three = pl.build(
            [
                entry("e", "EPEE", "M", ("V1",), [row("PRZYKLAD Adam", 1)]),
                entry("f", "FOIL", "M", ("V1",), [row("PRZYKLAD Adam", 2)]),
                entry("s", "SABRE", "M", ("V1",), [row("PRZYKLAD Adam", 3)]),
            ]
        )
        assert len(three.pairs) == 3


class TestTheMark:
    def test_dnf_and_dnq_are_counted(self) -> None:
        """PLIST.03"""
        out = pairs_of(
            [
                entry(
                    "b",
                    "EPEE",
                    "M",
                    ("V2",),
                    [row("ODPADLY Jan", None, "DNF"), row("NIEDOPUSZCZONY Ewa", None, "DNQ")],
                )
            ]
        )
        assert out[("EPEE", "odpadly jan|POL")].mark == "DNF"
        assert out[("EPEE", "odpadly jan|POL")].counted
        assert out[("EPEE", "niedopuszczony ewa|POL")].mark == "DNQ"
        assert out[("EPEE", "niedopuszczony ewa|POL")].counted

    def test_only_dns_is_dns_and_not_counted(self) -> None:
        """PLIST.04"""
        out = pairs_of([entry("b", "EPEE", "M", ("V2",), [row("NIEOBECNY Jan", None, "DNS")])])
        p = out[("EPEE", "nieobecny jan|POL")]
        assert p.mark == "DNS" and not p.counted

    def test_dns_in_one_entry_and_a_place_in_another_is_counted(self) -> None:
        """PLIST.05"""
        out = pairs_of(
            [
                entry("b1", "EPEE", "M", ("V2",), [row("ZMIENNY Jan", None, "DNS")]),
                entry("b2", "EPEE", "M", ("V3",), [row("ZMIENNY Jan", 4)]),
            ]
        )
        p = out[("EPEE", "zmienny jan|POL")]
        assert p.mark is None and p.counted

    def test_excluded_is_marked_and_not_counted_also_with_a_place(self) -> None:
        """PLIST.06 — rule 6 (point P1): an excluded row is counted nowhere."""
        out = pairs_of(
            [
                entry(POOL, "EPEE", None, ("V2",), [row("WYKLUCZONY Jan", 7)]),
                entry("b", "EPEE", "M", ("V2",), [], excluded=[row("WYKLUCZONY Jan")]),
            ]
        )
        p = out[("EPEE", "wykluczony jan|POL")]
        assert p.mark == "EXCLUDED" and not p.counted

    def test_a_walkover_row_is_counted(self) -> None:
        """PLIST.12 — one fencer with an empty place (ADR-066) has place 1."""
        out = pairs_of([entry("b", "FOIL", "F", ("V4",), [row("SAMOTNA Anna")])])
        p = out[("FOIL", "samotna anna|POL")]
        assert p.mark is None and p.counted

    def test_a_fencer_with_no_result_row_is_dns(self) -> None:
        """PLIST.34 — D1 A: the fencer list of the source has the person, the
        results have no row in any entry of the weapon."""
        out = pairs_of(
            [
                entry(
                    POOL,
                    "SABRE",
                    None,
                    ("V2",),
                    [row("OBECNY Jan", 1)],
                    no_result=[row("WYCOFANY Jan")],
                )
            ]
        )
        p = out[("SABRE", "wycofany jan|POL")]
        assert p.mark == "DNS" and not p.counted

    def test_a_no_result_row_and_a_result_in_another_entry_is_counted(self) -> None:
        """PLIST.34 — the person changed category: the result decides."""
        out = pairs_of(
            [
                entry(POOL, "SABRE", None, ("V2",), [], no_result=[row("PRZENIESIONY Jan")]),
                entry("b", "SABRE", "M", ("V3",), [row("PRZENIESIONY Jan", 2)]),
            ]
        )
        assert out[("SABRE", "przeniesiony jan|POL")].counted


class TestTheKeyAndTheName:
    def test_two_countries_give_two_pairs(self) -> None:
        """PLIST.07"""
        out = pairs_of(
            [
                entry(
                    "b",
                    "EPEE",
                    "M",
                    ("V1",),
                    [row("NOWAK Jan", 1, country="POL"), row("NOWAK Jan", 2, country="CZE")],
                )
            ]
        )
        assert set(out) == {("EPEE", "nowak jan|POL"), ("EPEE", "nowak jan|CZE")}

    def test_the_name_is_the_api_text_and_the_key_is_folded(self) -> None:
        """PLIST.08"""
        out = pairs_of([entry("b", "EPEE", "M", ("V1",), [row("Łączyński Żaneta", 1)])])
        p = out[("EPEE", "laczynski zaneta|POL")]
        assert p.name == "Łączyński Żaneta"
        assert p.key == "laczynski zaneta|POL"


class TestGenderAndCategory:
    def test_the_gender_of_a_mixed_pool_comes_from_the_bracket(self) -> None:
        """PLIST.09"""
        out = pairs_of(
            [
                entry(POOL, "FOIL", None, ("V1",), [row("MIESZANA Ola", 4)]),
                entry("b", "FOIL", "F", ("V1",), [row("MIESZANA Ola", 1)]),
            ]
        )
        assert out[("FOIL", "mieszana ola|POL")].gender == "F"

    def test_a_pool_only_fencer_of_a_mixed_pool_has_no_gender(self) -> None:
        """PLIST.09 — issue I7: no bracket, no gender."""
        out = pairs_of([entry(POOL, "FOIL", None, ("V1",), [row("TYLKOGRUPA Ola", 4)])])
        assert out[("FOIL", "tylkogrupa ola|POL")].gender is None

    def test_category_from_the_bracket_else_the_mark_else_empty(self) -> None:
        """PLIST.10"""
        out = pairs_of(
            [
                entry("one", "EPEE", "M", ("V2",), [row("JEDNA Kat", 1)]),
                entry("two", "SABRE", "M", ("V0", "V1"), [row("ZNAK Kat", 1, mark="1")]),
                entry("bare", "FOIL", "M", ("V3", "V4"), [row("BRAK Kat", 1)]),
            ]
        )
        assert out[("EPEE", "jedna kat|POL")].category == "V2"
        assert out[("SABRE", "znak kat|POL")].category == "V1"
        assert out[("FOIL", "brak kat|POL")].category is None


class TestTheCounts:
    def test_the_counts_of_one_weapon(self) -> None:
        """PLIST.11"""
        out = pl.build(
            [
                entry(
                    POOL,
                    "EPEE",
                    None,
                    ("V1",),
                    [row("A Jan", 1), row("B Jan", 2), row("C Jan", None, "DNS")],
                    no_result=[row("D Jan")],
                ),
                entry("b", "EPEE", "M", ("V1",), [row("A Jan", 1)], excluded=[row("E Jan")]),
            ]
        )
        assert out.counts["EPEE"] == {
            "names": 6,
            "pairs": 5,
            "counted": 2,
            "dns": 2,
            "excluded": 1,
            "scratched": 0,
        }

    def test_the_rows_for_the_database_hold_no_fencer_and_no_birth_year(self) -> None:
        """PLIST.08 — the rows of the operation: the fields of the table only."""
        rows = pl.rows(pl.build([entry("b", "EPEE", "M", ("V1",), [row("WIERSZ Jan", 1)])]).pairs)
        assert rows == [
            {
                "weapon": "EPEE",
                "name": "WIERSZ Jan",
                "country": "POL",
                "gender": "M",
                "category": "V1",
                "mark": None,
                "key": "wiersz jan|POL",
                "url": "https://example.test/b",
                "status": None,
            }
        ]


class TestTheStatus:
    """PLIST.38 — rev 4: the Fencing Time status of a pair. The reader gives
    the status of a fencer with no result row as its place text."""

    def test_a_scratched_person_with_no_result_is_scratched_and_dns(self) -> None:
        out = pairs_of(
            [
                entry(
                    POOL,
                    "SABRE",
                    None,
                    ("V2",),
                    [row("OBECNA Ola", 1)],
                    no_result=[row("WYCOFANA Ola", text="Scratched")],
                )
            ]
        )
        p = out[("SABRE", "wycofana ola|POL")]
        assert (p.status, p.mark, p.counted) == ("Scratched", "DNS", False)
        assert out[("SABRE", "obecna ola|POL")].status is None

    def test_a_scratched_person_who_fenced_another_entry_is_scratched_and_counted(self) -> None:
        out = pairs_of(
            [
                entry(
                    POOL,
                    "SABRE",
                    None,
                    ("V2", "V3", "V4"),
                    [],
                    no_result=[row("PRZENIESIONA Ola", text="Scratched")],
                ),
                entry("b", "SABRE", "F", ("V1",), [row("PRZENIESIONA Ola", 2)]),
            ]
        )
        p = out[("SABRE", "przeniesiona ola|POL")]
        assert (p.status, p.mark, p.counted) == ("Scratched", None, True)

    def test_a_checked_in_person_with_no_result_is_checked_in_and_dns(self) -> None:
        out = pairs_of(
            [
                entry(
                    POOL,
                    "EPEE",
                    None,
                    ("V1",),
                    [row("OBECNY Jan", 1)],
                    no_result=[row("ZAMELDOWANY Jan", text="CheckedIn")],
                )
            ]
        )
        p = out[("EPEE", "zameldowany jan|POL")]
        assert (p.status, p.mark) == ("CheckedIn", "DNS")

    def test_scratched_wins_over_checked_in_and_the_count_has_it(self) -> None:
        built = pl.build(
            [
                entry(
                    "p1",
                    "FOIL",
                    None,
                    ("V1",),
                    [],
                    no_result=[row("DWOJAKI Jan", text="CheckedIn")],
                ),
                entry(
                    "p2",
                    "FOIL",
                    None,
                    ("V2",),
                    [],
                    no_result=[row("DWOJAKI Jan", text="Scratched")],
                ),
            ]
        )
        assert built.pairs[0].status == "Scratched"
        assert built.counts["FOIL"]["scratched"] == 1
        assert pl.rows(built.pairs)[0]["status"] == "Scratched"


class TestThePlan:
    def test_the_recorder_records_one_operation_with_the_rows(self) -> None:
        """PLIST.15"""

        class _Target:
            pass

        rec = plan.RecordingConnector(_Target(), created=[])
        rows = [{"weapon": "EPEE", "name": "WIERSZ Jan", "key": "wiersz jan|POL"}]
        rec.replace_event_participants(7, rows)
        assert rec.ops == [{"op": "replace_event_participants", "id_event": 7, "rows": rows}]

    def test_apply_plan_applies_the_operation(self) -> None:
        """PLIST.16"""

        class _Db:
            def __init__(self) -> None:
                self.calls: list[tuple[int, list]] = []

            def replace_event_participants(self, id_event: int, rows: list) -> int:
                self.calls.append((id_event, rows))
                return len(rows)

        db = _Db()
        rows = [{"weapon": "EPEE", "name": "WIERSZ Jan", "key": "wiersz jan|POL"}]
        plan.apply_plan([{"op": "replace_event_participants", "id_event": 7, "rows": rows}], db)
        assert db.calls == [(7, rows)]


class TestTheCategoryComesFromTheOwnAgeMark:
    """PLIST.43–44 (I13, plan doc/plans/actual-revenue-name-match-fix-plan-2026-12-19.html
    rev 3, signed 2026-12-19): the age category of a pair is the own age mark of
    a row first, then the one category of a bracket, then of a pool. A pool of
    V0 and V1 can have the name of one category ("V1 Men's épée")."""

    def test_the_own_age_mark_wins_over_the_category_of_a_pool(self) -> None:
        """PLIST.43"""
        out = pairs_of(
            [
                entry(POOL, "EPEE", None, ("V1",), [row("MLODY Jan", 3, mark="0")]),
                entry("b", "EPEE", "M", ("V0",), [row("MLODY Jan", 1)]),
            ]
        )
        assert out[("EPEE", "mlody jan|POL")].category == "V0"
        only_pool = pairs_of([entry(POOL, "EPEE", None, ("V1",), [row("MLODY Jan", 3, mark="0")])])
        assert only_pool[("EPEE", "mlody jan|POL")].category == "V0"

    def test_with_no_mark_a_bracket_wins_over_a_pool(self) -> None:
        """PLIST.44"""
        entries = [
            entry(POOL, "EPEE", None, ("V1",), [row("MLODY Jan", 3)]),
            entry("b", "EPEE", "M", ("V0",), [row("MLODY Jan", 1)]),
        ]
        built = pl.build(entries, pools={POOL})
        assert {p.key: p.category for p in built.pairs} == {"mlody jan|POL": "V0"}
        alone = pl.build(entries[:1], pools={POOL})
        assert alone.pairs[0].category == "V1"
