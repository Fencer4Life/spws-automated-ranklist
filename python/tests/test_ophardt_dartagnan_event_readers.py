"""OPH.EVT / DART.EVT / INTL.EVT — an Ophardt or d'Artagnan event page expands into its brackets.

doc/plans/evf-circuit-four-events-organiser-sources-plan-2026-10-02.html. Munich
2024, Munich 2025 and Chania 2026 publish on Ophardt (fencingworldwide); the
tournament page (``/{lang}/{id}-{year}/tournament/``) lists one competition per
weapon, gender and age band, each with a ``/results/`` page. Salzburg 2026
publishes on d'Artagnan; its ``index.html`` lists the competitions, combined
pool rounds included. Only individual single-category competitions are
brackets; anything else is skipped with a reason, never guessed (ADR-105).

An Ophardt page prints a competition's day and month ("08.12.:") and no year.
The year comes from the competition's results page, which prints when its
results were last transmitted ("Last transmission: 08.12.2024 13:02"): the
competition day is the latest one on or before that moment. The number in the
URL ("-2024") is Ophardt's season, not the year: Chania on 2 May 2026 is
``32819-2025``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

OPH = Path(__file__).parent / "fixtures" / "ophardt"
DART = Path(__file__).parent / "fixtures" / "dartagnan"
FWW = "https://www.fencingworldwide.com"
SALZBURG = "https://dartagnan.live/turniere/EuropeanVeteransCup_2026/de/index.html"


def _page(name: str) -> str:
    return (OPH / name).read_text(encoding="utf-8")


def test_OPH_EVT_01_a_tournament_page_lists_each_competition_with_weapon_gender_category():
    from python.scrapers.ophardt import parse_tournament_competitions

    kept, skipped = parse_tournament_competitions(
        _page("tournament_32812-2025_munich2025.html"), f"{FWW}/en/32812-2025/tournament/"
    )

    assert skipped == []
    assert len(kept) == 16
    by_id = {c["id"]: c for c in kept}
    assert by_id["903539-2025"] == {
        "id": "903539-2025",
        "weapon": "FOIL",
        "gender": "M",
        "category": "V1",
        "title": "Foil Men's O40",
        "day_month": (7, 12),
        "url": f"{FWW}/en/903539-2025/results/",
    }
    assert by_id["912301-2025"]["weapon"] == "SABRE"
    assert by_id["912301-2025"]["gender"] == "F"
    assert by_id["912301-2025"]["category"] == "V2"
    assert {(c["weapon"], c["gender"]) for c in kept} == {
        (w, g) for w in ("FOIL", "SABRE") for g in ("M", "F")
    }
    assert {c["category"] for c in kept} == {"V1", "V2", "V3", "V4"}


def test_OPH_EVT_02_the_three_event_pages_give_sixteen_brackets_each():
    from python.scrapers.ophardt import parse_tournament_competitions

    for name, tid, weapons in (
        ("tournament_30657-2024_munich2024.html", "30657-2024", {"FOIL", "SABRE"}),
        ("tournament_32812-2025_munich2025.html", "32812-2025", {"FOIL", "SABRE"}),
        ("tournament_32819-2025_chania2026.html", "32819-2025", {"EPEE", "SABRE"}),
    ):
        kept, skipped = parse_tournament_competitions(_page(name), f"{FWW}/en/{tid}/tournament/")
        assert (len(kept), skipped) == (16, []), name
        assert {c["weapon"] for c in kept} == weapons, name
        assert len({(c["weapon"], c["gender"], c["category"]) for c in kept}) == 16, name


def test_OPH_EVT_03_team_events_and_age_bands_outside_EVF_are_skipped_not_guessed():
    from python.scrapers.ophardt import parse_tournament_competitions

    def item(cid: str, kind: str, title: str) -> str:
        return (
            f'<li><a href="/en/{cid}/global/" class="dropdown-item"><small>07.12.:</small>'
            f'<span title="{kind}"><i></i></span> {title} </a></li>'
        )

    html = (
        "<ul>"
        + "".join(
            [
                item("1-2024", "Individual", "Foil Men&#039;s O40"),
                item("2-2024", "Team", "Foil Men&#039;s O40"),
                item("3-2024", "Individual", "Sabre Women&#039;s U23"),
                item("4-2024", "Individual", "Epee Men&#039;s O80"),
                item("5-2024", "Individual", "Epee Mixed O60"),
            ]
        )
        + "</ul>"
    )

    kept, skipped = parse_tournament_competitions(html, f"{FWW}/en/9-2024/tournament/")

    assert [c["id"] for c in kept] == ["1-2024"]
    assert {s["url"]: s["reason"] for s in skipped} == {
        f"{FWW}/en/2-2024/results/": "team event",
        f"{FWW}/en/3-2024/results/": "no EVF category (U23)",
        f"{FWW}/en/4-2024/results/": "no EVF category (O80)",
        f"{FWW}/en/5-2024/results/": "no single gender",
    }
    assert all(s["name"] for s in skipped)


def test_OPH_EVT_04_the_year_comes_from_the_results_page_never_from_the_url():
    from python.scrapers.ophardt import resolve_day_month, transmission_date

    munich = transmission_date(_page("results_903540-2024_munich_foil_men_v2.html"))
    chania = transmission_date(_page("results_920967-2025_chania_epee_women_v1.html"))
    assert munich == date(2024, 12, 8)
    assert chania == date(2026, 5, 2)
    assert munich is not None and chania is not None

    assert resolve_day_month((8, 12), munich) == date(2024, 12, 8)
    assert resolve_day_month((7, 12), munich) == date(2024, 12, 7)
    # Chania 2026's URL says 2025; its competition is in May 2026.
    assert resolve_day_month((2, 5), chania) == date(2026, 5, 2)
    # Results transmitted after New Year belong to the December before.
    assert resolve_day_month((31, 12), date(2027, 1, 2)) == date(2026, 12, 31)
    assert transmission_date("<p>no data yet</p>") is None


def test_DART_EVT_01_an_index_lists_single_category_competitions_and_skips_pool_rounds():
    from python.scrapers.dartagnan import list_dartagnan_competitions, parse_dartagnan_event_index

    html = (DART / "index.html").read_text(encoding="utf-8")
    kept, skipped = list_dartagnan_competitions(html, SALZBURG)

    assert len(kept) == 16
    assert kept[0] == {
        "id": "6687",
        "weapon": "EPEE",
        "gender": "M",
        "category": "V1",
        "title": "Men Epee V1",
        "rankings_url": SALZBURG.replace("index.html", "6687-rankings.html"),
    }
    assert sorted(s["name"] for s in skipped) == [
        "Men Epee V3/V4 Runde",
        "Men Foil V1/V2 Runde",
        "Men Foil V3/V4 Runde",
        "Women Epee V1/V2 Runde",
        "Women Epee V3/V4 Runde",
        "Women Foil V1/V2/V3/V4 Runde",
    ]
    assert {s["reason"] for s in skipped} == {"no single category"}
    # The existing index reader is unchanged.
    assert parse_dartagnan_event_index(html, SALZBURG) == [
        {k: v for k, v in c.items() if k != "title"} for c in kept
    ]


def _fetcher(served: dict[str, str]):
    from python.pipeline.review_cli import Fetcher

    f = Fetcher.__new__(Fetcher)
    f._get = lambda url: served[url]  # type: ignore[method-assign]
    return f


def test_DART_EVT_02_the_runner_reads_each_competition_never_the_index_as_a_bracket():
    index = (DART / "index.html").read_text(encoding="utf-8")
    rankings = (DART / "6687-rankings.html").read_text(encoding="utf-8")

    class Served(dict):
        def __missing__(self, url: str) -> str:
            assert url.endswith("-rankings.html"), url
            return rankings

    parsed, skipped = _fetcher(Served({SALZBURG: index})).fetch_event_url_with_skips(SALZBURG)

    assert len(parsed) == 16
    assert len(skipped) == 6
    first = parsed[0]
    assert (first.weapon, first.gender, first.category_hint) == ("EPEE", "M", "V1")
    assert first.source_url.endswith("/6687-rankings.html")
    assert first.tournament_name == "Men Epee V1"
    assert all(p.results for p in parsed)
    assert {(p.weapon, p.gender, p.category_hint) for p in parsed} == {
        (w, g, v) for w in ("EPEE", "FOIL") for g in ("M", "F") for v in ("V1", "V2", "V3", "V4")
    }


def test_INTL_EVT_01_the_runner_expands_an_ophardt_tournament_with_each_bracket_dated():
    url = f"{FWW}/en/30657-2024/tournament/"
    results = _page("results_903540-2024_munich_foil_men_v2.html")

    class Served(dict):
        def __missing__(self, u: str) -> str:
            assert u.endswith("/results/"), u
            return results

    parsed, skipped = _fetcher(
        Served({url: _page("tournament_30657-2024_munich2024.html")})
    ).fetch_event_url_with_skips(url)

    assert (len(parsed), skipped) == (16, [])
    by_url = {p.source_url: p for p in parsed}
    v2 = by_url[f"{FWW}/en/903540-2024/results/"]
    assert (v2.weapon, v2.gender, v2.category_hint) == ("FOIL", "M", "V2")
    assert v2.tournament_name == "Foil Men's O50"
    assert v2.parsed_date == date(2024, 12, 8)
    assert {p.parsed_date for p in parsed} == {date(2024, 12, 7), date(2024, 12, 8)}
    assert all(p.results for p in parsed)


def test_INTL_EVT_02_an_ophardt_results_page_is_still_one_bracket():
    url = f"{FWW}/en/903540-2024/results/"
    parsed, skipped = _fetcher(
        {url: _page("results_903540-2024_munich_foil_men_v2.html")}
    ).fetch_event_url_with_skips(url)

    assert (len(parsed), skipped) == (1, [])
    assert parsed[0].source_url == url
    assert parsed[0].results


# --------------------------------------------------------------------------
# OPH.ROW / OPH.EVT.05-07 — the rows that the reader drops, and a title with
# two age bands (doc/plans/fixes-after-munich-trial-staging-report-ophardt-
# reader-tools-2026-12-05.html, D4 B and D5 A)
# --------------------------------------------------------------------------

TWO_BANDS = f"{FWW}/en/9-2026/tournament/"
O60 = "Sabre Women&#039;s O60"
O60_O70 = "Sabre Women&#039;s O60 O70"


def _results_row(place: str, athlete: int | None, cells: int = 4) -> str:
    """One row of a results table, as the fixtures print it. `athlete` None
    gives a name with no /athlete/ link."""
    name = (
        f'<a href="/athlete/{athlete}/" target="_blank">SURNAME{athlete} First</a>'
        if athlete
        else "SURNAME First"
    )
    tds = [
        f"<td>{place}</td>",
        '<td class="nation"><img class="flag-small" src="/img/flags/ger.svg"/> GER</td>',
        f'<td class="name">{name}</td>',
        '<td width="100"></td>',
    ]
    return f"<tr>{''.join(tds[:cells])}</tr>"


def _results_page(*rows: str, cid: str = "5-2026", pools: bool = True, direct: bool = True) -> str:
    """A results page with its buttons: the pool round and the DE table, each
    only when the competition has it (the pages of Munich 2026 are the pattern)."""
    buttons = f'<a href="/en/{cid}/global/" class="btn">Overview</a>'
    if pools:
        buttons += f'<a href="/en/{cid}/pools/1" class="btn">Pools</a>'
    if direct:
        buttons += f'<a href="/en/{cid}/direct/{2 if pools else 1}" class="btn">DE Table</a>'
    return (
        f"{buttons}<p>Last transmission: 28.11.2026 16:00</p>"
        f'<table class="table startlist"><tbody>{"".join(rows)}</tbody></table>'
    )


def _tournament_page(*items: tuple[str, str]) -> str:
    return (
        "<ul>"
        + "".join(
            f'<li><a href="/en/{cid}/global/" class="dropdown-item"><small>28.11.:</small>'
            f'<span title="Individual"><i></i></span> {title} </a></li>'
            for cid, title in items
        )
        + "</ul>"
    )


def test_OPH_ROW_01_a_row_with_a_place_and_no_athlete_link_is_dropped_and_counted():
    from python.pipeline import source_consistency as sc
    from python.scrapers.ophardt import parse_results

    parsed = parse_results(
        _results_page(_results_row("1.", 11), _results_row("2.", None), _results_row("3.", 13))
    )

    assert [r.place for r in parsed.results] == [1, 3]
    assert parsed.raw_pool_size == 2
    assert parsed.source_disagreements == [
        {"kind": sc.DROPPED_ROWS, "detail": "1 row with a place and no athlete link"}
    ]


def test_OPH_ROW_02_a_row_with_no_place_number_or_less_than_three_cells_is_counted():
    from python.pipeline import source_consistency as sc
    from python.scrapers.ophardt import parse_results

    parsed = parse_results(
        _results_page(
            _results_row("1.", 11),
            _results_row("T2.", 12),
            _results_row("T2.", 13),
            _results_row("DNS", 14),
            _results_row("", 15),
            _results_row("4.", 16, cells=2),
        )
    )

    # N is the count of the placed rows: a row with no place number is not in it.
    assert [r.place for r in parsed.results] == [1, 2, 2]
    assert parsed.raw_pool_size == 3
    assert parsed.source_disagreements == [
        {"kind": sc.DROPPED_ROWS, "detail": "1 row with less than three cells"},
        {"kind": sc.DROPPED_ROWS, "detail": "2 rows with a place text that is not a number"},
    ]


def test_OPH_ROW_02_the_real_pages_have_no_dropped_row():
    from python.scrapers.ophardt import parse_results

    for name in (
        "results_903540-2024_munich_foil_men_v2.html",
        "results_920967-2025_chania_epee_women_v1.html",
    ):
        parsed = parse_results(_page(name))
        assert parsed.results and parsed.source_disagreements == [], name


def test_OPH_EVT_05_a_title_with_two_age_bands_and_no_de_table_is_the_joint_pool_round():
    from python.pipeline.international_sources import POOL_ROUND
    from python.scrapers.ophardt import parse_tournament_competitions

    page = _tournament_page(("1-2026", O60), ("2-2026", O60_O70))
    kept, skipped = parse_tournament_competitions(page, TWO_BANDS)

    # A title with two age bands is never a source bracket of one category.
    assert skipped == []
    assert [(c["id"], c["category"]) for c in kept] == [("1-2026", "V3"), ("2-2026", None)]

    joint = f"{FWW}/en/2-2026/results/"
    parsed, skipped = _fetcher(
        {
            TWO_BANDS: page,
            f"{FWW}/en/1-2026/results/": _results_page(_results_row("1.", 11), cid="1-2026"),
            joint: _results_page(
                _results_row("1.", 21), _results_row("2.", 22), cid="2-2026", direct=False
            ),
        }
    ).fetch_event_url_with_skips(TWO_BANDS)

    assert [(p.tournament_name, p.category_hint) for p in parsed] == [("Sabre Women's O60", "V3")]
    assert skipped == [
        {"weapon": "SABRE", "name": "Sabre Women's O60 O70", "url": joint, "reason": POOL_ROUND}
    ]


def test_OPH_EVT_06_a_title_with_two_age_bands_and_a_de_table_has_no_category():
    page = _tournament_page(("1-2026", O60), ("2-2026", O60_O70))
    parsed, skipped = _fetcher(
        {
            TWO_BANDS: page,
            f"{FWW}/en/1-2026/results/": _results_page(_results_row("1.", 11), cid="1-2026"),
            f"{FWW}/en/2-2026/results/": _results_page(
                _results_row("1.", 21), _results_row("2.", 22), cid="2-2026", pools=False
            ),
        }
    ).fetch_event_url_with_skips(TWO_BANDS)

    # The route refuses a source bracket with no category (ROUTE.SRC.04, "combined").
    assert skipped == []
    assert [(p.tournament_name, p.category_hint) for p in parsed] == [
        ("Sabre Women's O60", "V3"),
        ("Sabre Women's O60 O70", None),
    ]


def test_OPH_EVT_07_one_age_band_with_a_de_table_and_no_pool_round_stays_a_bracket():
    """Women's foil O60 and O70 and women's sabre O60 and O70 of Munich 2026:
    a DE table, no pool round of their own, and a final ranking each."""
    page = _tournament_page(("1-2026", O60), ("3-2026", "Sabre Women&#039;s O70"))
    parsed, skipped = _fetcher(
        {
            TWO_BANDS: page,
            f"{FWW}/en/1-2026/results/": _results_page(
                _results_row("1.", 11), _results_row("2.", None), cid="1-2026", pools=False
            ),
            f"{FWW}/en/3-2026/results/": _results_page(
                _results_row("1.", 31), cid="3-2026", pools=False
            ),
        }
    ).fetch_event_url_with_skips(TWO_BANDS)

    assert skipped == []
    assert [(p.tournament_name, p.category_hint, len(p.results)) for p in parsed] == [
        ("Sabre Women's O60", "V3", 1),
        ("Sabre Women's O70", "V4", 1),
    ]
    # OPH.ROW.03: the source bracket keeps the count of its dropped rows.
    assert [d["detail"] for d in parsed[0].source_disagreements] == [
        "1 row with a place and no athlete link"
    ]
    assert parsed[1].source_disagreements == []
