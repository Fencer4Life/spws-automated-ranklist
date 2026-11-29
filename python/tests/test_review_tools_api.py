"""REVIEW.API.*, URLCHK.API.*, EVFREPAIR.API.* — places 8 to 12 read through the
reader contract.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, step 10, signed by
the user in chat on 28 Nov 2026:

  8–10  review_cli.Fetcher: one URL, one event with its skips, one event
  11    url_reachability: page-only function P1, "not checked" with the API
  12    evf_sync._heal_future_completed: the identity of the event, and the
        page-only function P2 (no date with the API)

The record of the old reader is FTLOLD.08 to FTLOLD.12. The made form of the
saved event is the one of DOM.API.*. No test sends a request.
"""

from __future__ import annotations

from unittest.mock import patch

from python.pipeline.promotion.run_record import canonical_name
from python.tests.test_ftl_api_reader import TOURNAMENT, Api, _reader
from python.tests.test_ftl_old_reader_record import DATA, RESULTS, SCHED_ID, SCHEDULE, Pages, _kept
from python.tests.test_route_domestic_api import made_api


def _with_api(api, call):
    from python.scrapers import ftl_api

    with patch.object(ftl_api, "open_api_reader", side_effect=lambda env=None: _reader(api)):
        return call()


def _with_pages(monkeypatch, call, pages=None):
    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = pages or Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        out = call()
    monkeypatch.delenv("FTL_SOURCE")
    return out, pages


def _brackets(parsed: list) -> list[tuple]:
    return [
        (
            p.weapon,
            p.gender,
            p.category_hint,
            p.source_url,
            p.tournament_name,
            sorted((canonical_name(r.fencer_name), r.place, r.fencer_country) for r in p.results),
        )
        for p in parsed
    ]


def _each(*parts: str) -> list[str]:
    return [f"/v2/events/{k['uuid']}/{part}" for k in _kept() for part in parts]


# ---------------------------------------------------------------------------
# REVIEW.API.01–04 · places 8 to 10
# ---------------------------------------------------------------------------


def test_REVIEW_API_01_an_event_with_its_skips_gives_the_brackets_of_the_old_reader(monkeypatch):
    from python.pipeline.review_cli import Fetcher

    api = made_api()
    by_api = _with_api(api, lambda: Fetcher().fetch_event_url_with_skips(SCHEDULE))
    by_page, _pages = _with_pages(
        monkeypatch, lambda: Fetcher().fetch_event_url_with_skips(SCHEDULE)
    )

    assert api.paths == [f"/v2/tournaments/{SCHED_ID}/events", *_each("fencers", "results")]
    assert _brackets(by_api[0]) == _brackets(by_page[0])
    assert by_api[1] == by_page[1]


def test_REVIEW_API_02_an_event_gives_the_brackets_of_the_old_reader(monkeypatch):
    from python.pipeline.review_cli import Fetcher

    api = made_api()
    by_api = _with_api(api, lambda: Fetcher().fetch_event_url(SCHEDULE))
    by_page, _pages = _with_pages(monkeypatch, lambda: Fetcher().fetch_event_url(SCHEDULE))

    assert api.paths == [f"/v2/tournaments/{SCHED_ID}/events", *_each("fencers", "results")]
    assert len(by_api) == 24
    assert _brackets(by_api) == _brackets(by_page)


def test_REVIEW_API_03_one_url_of_results_data_reads_one_listing():
    from python.pipeline.review_cli import Fetcher

    uuid = _kept()[0]["uuid"]
    api = made_api()
    parsed = _with_api(api, lambda: Fetcher().fetch_url(f"{DATA}{uuid}"))

    assert api.paths == [f"/v2/events/{uuid}/fencers", f"/v2/events/{uuid}/results"]
    assert parsed.source_url == f"{DATA}{uuid}"
    assert parsed.results


def test_REVIEW_API_04_a_results_page_url_reads_the_results_data(monkeypatch):
    """I95: the old reader read the results page of a human URL as JSON, then
    parsed the page as an XML export. The URL names one listing, so the reader
    reads its results."""
    from python.pipeline.review_cli import Fetcher

    uuid = _kept()[0]["uuid"]
    parsed, pages = _with_pages(monkeypatch, lambda: Fetcher().fetch_url(f"{RESULTS}{uuid}"))

    assert pages.got == [f"{DATA}{uuid}"]
    assert parsed.source_url == f"{RESULTS}{uuid}"
    assert parsed.results


def test_REVIEW_API_05_an_injected_client_is_used_as_before():
    """A test or a tool that gives its own client gets the requests of before."""
    from python.pipeline.review_cli import Fetcher

    pages = Pages()
    uuid = _kept()[0]["uuid"]
    parsed = Fetcher(http_client=pages).fetch_url(f"{DATA}{uuid}")
    assert pages.got == [f"{DATA}{uuid}"]
    assert parsed.results


# ---------------------------------------------------------------------------
# URLCHK.API.01 · place 11, page-only function P1
# ---------------------------------------------------------------------------


def test_URLCHK_API_01_the_ftl_api_reader_does_not_check_a_results_page():
    from python.pipeline.url_reachability import check_results_url

    api = made_api()
    url = f"{RESULTS}{_kept()[0]['uuid']}"
    verdict = _with_api(api, lambda: check_results_url(url))

    assert api.paths == []
    assert (verdict.ok, verdict.reason) == (False, "NOT_CHECKED")
    assert "nothing was sent" in (verdict.evidence or "")


# ---------------------------------------------------------------------------
# EVFREPAIR.API.01–02 · place 12
# ---------------------------------------------------------------------------

FUTURE = {
    "id_event": 9,
    "txt_code": "PEW9-2099-2100",
    "enum_status": "COMPLETED",
    "dt_start": "2099-10-25",
    "url_event": SCHEDULE,
}


def test_EVFREPAIR_API_01_the_days_of_the_event_come_from_its_identity(capsys):
    """The event URL gives the days of the event: Get Tournament by ID and the
    Tournament Events List. A dry run writes nothing."""
    from python.scrapers import evf_sync

    bodies = {**made_api().bodies, f"/v2/tournaments/{SCHED_ID}": TOURNAMENT}
    api = Api(bodies)
    with patch.object(evf_sync, "_management_query", return_value=[]) as sql:
        _with_api(
            api,
            lambda: evf_sync._heal_future_completed("r", "t", [FUTURE], [], "", "", dry_run=True),
        )

    assert api.paths == [f"/v2/tournaments/{SCHED_ID}", f"/v2/tournaments/{SCHED_ID}/events"]
    assert sql.call_count == 0
    assert "PEW9-2099-2100: dt → 2026-11-14..2026-11-16 [date healed]" in capsys.readouterr().out


def test_EVFREPAIR_API_02_a_results_page_gives_no_date_with_the_ftl_api_reader(capsys):
    """Page-only function P2: the dates of the results pages of the event. The
    FTL_API reader sends nothing for them, so the event is demoted (dry run)."""
    from python.scrapers import evf_sync

    no_url = {**FUTURE, "url_event": None}
    rows = [{"url_results": f"{RESULTS}{_kept()[0]['uuid']}"}]
    api = made_api()
    with patch.object(evf_sync, "_management_query", return_value=rows):
        _with_api(
            api,
            lambda: evf_sync._heal_future_completed("r", "t", [no_url], [], "", "", dry_run=True),
        )

    assert api.paths == []
    assert "enum_status COMPLETED → PLANNED [no date recoverable]" in capsys.readouterr().out


def test_FTL_ID_01_the_id_reader_reads_each_url_form_of_one_listing():
    """extract_ftl_uuid says "any FTL URL pattern": the results data URL is one
    (the review tool and the Admin import tool get it)."""
    from python.scrapers.ftl import extract_ftl_uuid

    u = "D8131FF685714FCD9BCE050A79E2EEE0"
    for url in (
        f"https://www.fencingtimelive.com/events/results/{u}",
        f"https://www.fencingtimelive.com/events/results/data/{u}",
        f"https://fencingtimelive.com/events/results/data/{u.lower()}?x=1",
        f"https://www.fencingtimelive.com/tournaments/eventSchedule/{u}#today",
    ):
        assert extract_ftl_uuid(url) == u, url
    assert extract_ftl_uuid("https://www.fencingtimelive.com/events/view/x") is None
