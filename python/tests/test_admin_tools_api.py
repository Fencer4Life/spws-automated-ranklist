"""URLS.API.*, IMPORT.API.* — the two tools of Admin read through the reader contract.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, step 9, signed by
the user in chat on 28 Nov 2026. Places 6 and 7 of section 03.2:

  populate_tournament_urls.discover_tournament_urls   the URL of each tournament
  scrape_tournament.scrape_and_parse                  the rows of one tournament

The record of the old reader is FTLOLD.06 and FTLOLD.07. The made form of the
saved event is the one of DOM.API.* (test_route_domestic_api.py). No test sends a
request.
"""

from __future__ import annotations

from unittest.mock import patch

from python.pipeline.promotion.run_record import canonical_name
from python.tests.test_ftl_api_reader import _reader
from python.tests.test_ftl_old_reader_record import (
    DATA_JSON,
    ONE,
    RESULTS,
    SCHED_ID,
    SCHEDULE,
    Pages,
)
from python.tests.test_route_domestic_api import made_api


def _with_api(api, call):
    from python.scrapers import ftl_api

    with patch.object(ftl_api, "open_api_reader", return_value=_reader(api)):
        return call()


def _with_pages(monkeypatch, call):
    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        out = call()
    monkeypatch.delenv("FTL_SOURCE")
    return out


def test_URLS_API_01_the_urls_of_the_tournaments_come_from_the_tournament_events_list(
    monkeypatch,
):
    """One request: the Tournament Events List. The result equals the result
    that the old reader gives from the page."""
    from python.tools import populate_tournament_urls as tool

    api = made_api()
    by_api = _with_api(api, lambda: tool.discover_tournament_urls(SCHEDULE))
    by_page = _with_pages(monkeypatch, lambda: tool.discover_tournament_urls(SCHEDULE))

    assert api.paths == [f"/v2/tournaments/{SCHED_ID}/events"]
    assert len(by_api) == 24
    assert by_api == by_page


def _rows(rows: list[dict]) -> list[tuple]:
    return sorted((canonical_name(r["fencer_name"]), r["place"], r["country"]) for r in rows)


def test_IMPORT_API_01_the_rows_of_one_tournament_come_from_the_reader(monkeypatch):
    """Two requests: the fencers and the results of the listing. The rows equal
    the rows of the old reader, except the case of a surname."""
    from python.tools.scrape_tournament import scrape_and_parse

    api = made_api()
    url = f"{RESULTS}{_first_kept()}"
    by_api = _with_api(api, lambda: scrape_and_parse(url))
    by_page = _with_pages(monkeypatch, lambda: scrape_and_parse(url))

    assert api.paths == [
        f"/v2/events/{_first_kept()}/fencers",
        f"/v2/events/{_first_kept()}/results",
    ]
    assert set(by_api[0]) == {"fencer_name", "place", "country"}
    assert _rows(by_api) == _rows(by_page)
    assert len(by_api) == len([e for e in DATA_JSON if not e.get("excluded")])


def test_IMPORT_API_02_the_age_mark_of_our_seed_form_is_read_by_the_pipeline_parser(
    monkeypatch,
):
    """The tool reads a name with the parser of the pipeline
    (python/pipeline/vcat_marker.py, ADR-065, ADR-080): the age mark between the
    surname and the given name is not in the name of the row."""
    from python.tools.scrape_tournament import scrape_and_parse

    rows = [
        {"id": "a" * 32, "name": "WZORCOWY (2) Jan", "place": "1", "country": "POL"},
        {"id": "b" * 32, "name": "DE LA PRZYKŁAD 3 Ana", "place": "2", "country": "ESP"},
    ]

    class _Data(Pages):
        def get(self, url, **_kw):
            self.got.append(url)
            from python.tests.test_ftl_old_reader_record import _Resp

            return _Resp(200, "", rows)

    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = _Data()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        parsed = scrape_and_parse(f"{RESULTS}{ONE}")

    assert [(r["fencer_name"], r["place"], r["country"]) for r in parsed] == [
        ("WZORCOWY Jan", 1, "POL"),
        ("DE LA PRZYKŁAD Ana", 2, "ESP"),
    ]


def _first_kept() -> str:
    from python.tests.test_ftl_old_reader_record import _kept

    return _kept()[0]["uuid"]
