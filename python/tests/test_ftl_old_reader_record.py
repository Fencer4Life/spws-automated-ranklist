"""FTLOLD.* — the old reader of FencingTimeLive on record, at each of its 18 places.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, step 5, signed by
the user in chat on 28 Nov 2026. Steps 6 to 11 move each place behind the reader
contract (python/scrapers/ftl_source.py). The old reader stays in the code: one
run on LOCAL names it with FTL_SOURCE=web_scrape (the mark old_reader). These
tests record what it sends and what each place gives, from the saved pages of the
repository (python/tests/fixtures/ftl/). They passed before the move, and they
passed after it with no edit.

ADR-130 (17 Dec 2026) changed what a run reads, for each reader: the content of
each final listing decides what it is. FTLOLD.01 to FTLOLD.04 record that read:
the results page and the results data of each final listing, and of each final
listing that a skip rule of the name calls a pool round (the three "MIKST"
listings of the saved schedule).

The one boundary is the client of the old reader, `get_authed_ftl_client`
(python/scrapers/ftl_auth.py, ADR-120). The fixture `pages` replaces it, also in
each module that bound the name at its import. No test sends a request.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.old_reader

FIXTURES = Path(__file__).parent / "fixtures" / "ftl"
FTL = "https://www.fencingtimelive.com"
SCHED_ID = "BC4FAB2F4A5E466DAA8FC46EB73E50F6"
SCHEDULE = f"{FTL}/tournaments/eventSchedule/{SCHED_ID}"
RESULTS = f"{FTL}/events/results/"
DATA = f"{FTL}/events/results/data/"
ONE = "1DAD5541330547AC9204125523A0C1A9"

SCHEDULE_HTML = (FIXTURES / "event_schedule_PPW2.html").read_text(encoding="utf-8")
RESULTS_HTML = (FIXTURES / f"results_{ONE}.html").read_text(encoding="utf-8")
DATA_JSON = json.loads((FIXTURES / f"data_{ONE}.json").read_text(encoding="utf-8"))

# Modules that bind the client of the old reader at their import.
BOUND = (
    "python.scrapers.evf_sync",
    "python.tools.scrape_team_events",
    "python.tools.scrape_ftl_individual",
    "python.tools.scrape_tournament",
)


def _kept() -> list[dict]:
    """The listings that the saved schedule page keeps, read by its own parser."""
    from python.tools.scrape_ftl_event_urls import parse_event_schedule

    return parse_event_schedule(SCHEDULE_HTML)


class _Resp:
    def __init__(self, status: int, text: str = "", js=None):
        self.status_code = status
        self.text = text
        self._js = js

    def raise_for_status(self) -> None:
        if self.status_code != 200:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._js


class Pages:
    """FencingTimeLive as the old reader sees it: the saved pages only."""

    def __init__(self) -> None:
        self.got: list[str] = []
        self.opened = 0
        self.closed = 0

    def __enter__(self) -> Pages:
        self.opened += 1
        return self

    def __exit__(self, *exc: object) -> bool:
        self.closed += 1
        return False

    def get(self, url: str, **_kw):
        self.got.append(url)
        low = url.lower()
        if "/tournaments/eventschedule/" in low:
            return _Resp(200, SCHEDULE_HTML)
        if "/events/results/data/" in low:
            return _Resp(200, json.dumps(DATA_JSON), DATA_JSON)
        if "/events/results/" in low:
            return _Resp(200, RESULTS_HTML)
        return _Resp(404, "")


@pytest.fixture
def pages():
    fake = Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: fake):
        patches = []
        for name in BOUND:
            module = importlib.import_module(name)
            if hasattr(module, "get_authed_ftl_client"):
                patches.append(patch.object(module, "get_authed_ftl_client", lambda *a, **k: fake))
        for p in patches:
            p.start()
        try:
            yield fake
        finally:
            for p in patches:
                p.stop()


def _each_listing(*parts: str) -> list[str]:
    return [f"{part}{k['uuid']}" for k in _kept() for part in parts]


def _each_pool_by_name(*parts: str) -> list[str]:
    """The final listings that the name calls a pool round: the run reads them
    too, because the name is a hint (ADR-130 §1)."""
    from python.tools.scrape_ftl_event_urls import parse_event_schedule

    _kept_listings, skipped = parse_event_schedule(SCHEDULE_HTML, with_skips=True)
    return [f"{part}{s['uuid']}" for s in skipped if s["finished"] for part in parts]


def _content_read() -> list[str]:
    return [*_each_listing(RESULTS, DATA), *_each_pool_by_name(RESULTS, DATA)]


def test_FTLOLD_00_the_saved_pages_hold_one_event_with_24_listings():
    kept = _kept()
    assert len(kept) == 24
    assert len({k["uuid"] for k in kept}) == 24


# ---------------------------------------------------------------------------
# FTLOLD.01–05 · the results intake
# ---------------------------------------------------------------------------


def test_FTLOLD_01_the_spws_route(pages):
    """Place 1, ingest_cli._read_domestic: the schedule page, then the results
    page and the results data of each final listing."""
    from python.pipeline import ingest_cli

    read = ingest_cli._read_domestic(
        {"dt_start": "2025-10-25"}, "PPW9-2025-2026", 2026, SCHEDULE + "#today"
    )

    assert pages.got == [SCHEDULE + "#today", *_content_read()]
    assert (len(read.kept), len(read.skipped), len(read.listings)) == (24, 3, 24)
    assert all(r["has_de"] for r in read.listings)
    assert read.validation.findings == []
    assert {r["count"] for r in read.listings} == {len(DATA_JSON)}
    assert pages.opened == pages.closed == 1


def test_FTLOLD_02_the_pzsz_route(pages):
    """Place 2, ingest_cli._read_pzsz, with the stored start lists given."""
    from python.pipeline import ingest_cli

    pairs = {
        ingest_cli._pzsz_weapon_gender(k["name"])
        for k in _kept()
        if ingest_cli._pzsz_weapon_gender(k["name"])
    }
    lists = {pair: SimpleNamespace(starters=[]) for pair in pairs}
    read = ingest_cli._read_pzsz(
        {"dt_start": "2025-10-25", "id_pzsz_event": 7},
        "PZSZ9-2025-2026",
        2026,
        SCHEDULE,
        db=None,
        pzsz_start_lists=lists,
    )

    assert len(pairs) == 6
    assert pages.got == [SCHEDULE, *_content_read()]
    assert (len(read.kept), len(read.skipped), len(read.listings)) == (24, 3, 24)
    assert {r["cats"][0] for r in read.listings} == {"SENIOR"}


def test_FTLOLD_03_the_schedule_of_an_international_event(pages):
    """Place 3, international_sources.read_schedule: the schedule page, then
    the content of each final listing (ADR-130: the close reads as the ingest)."""
    from python.pipeline import international_sources as src

    kept, skipped = src.read_schedule([SCHEDULE], event={"txt_code": "PEW9-2025-2026"})

    assert pages.got == [SCHEDULE, *_content_read()]
    assert (len(kept), len(skipped)) == (24, 3)


def test_FTLOLD_04_the_brackets_of_an_international_event(pages):
    """Place 4, international_sources.read_brackets through _ftl_schedule: the
    schedule page, then the results page and the results data of each final
    listing. The rows of a listing are read one time."""
    from python.pipeline import international_sources as src

    recs, kept, skipped = src.read_brackets({"txt_code": "PEW9-2025-2026"}, [SCHEDULE])

    assert pages.got == [SCHEDULE, *_content_read()]
    assert (len(recs), len(kept), len(skipped)) == (24, 24, 3)
    assert {tuple(r["cats"]) for r in recs} == {("V0",), ("V1",), ("V2",), ("V3",), ("V4",)}
    assert pages.opened == pages.closed == 1


def test_FTLOLD_05_the_schedule_of_the_daily_close(pages):
    """Place 5, promotion/close.read_ftl_schedule: one request."""
    from python.pipeline.promotion import close

    kept, skipped = close.read_ftl_schedule(SCHEDULE)

    assert pages.got == [SCHEDULE]
    assert (len(kept), len(skipped)) == (24, 3)


# ---------------------------------------------------------------------------
# FTLOLD.06–07 · the two tools of Admin
# ---------------------------------------------------------------------------


def test_FTLOLD_06_the_urls_of_the_tournaments(pages):
    """Place 6, populate_tournament_urls.discover_tournament_urls."""
    from python.tools import populate_tournament_urls as tool

    found = tool.discover_tournament_urls(SCHEDULE)

    assert pages.got == [SCHEDULE]
    assert len(found) == 24
    assert {f["url"] for f in found} == {f"{RESULTS}{k['uuid']}" for k in _kept()}


def test_FTLOLD_07_the_results_of_one_tournament(pages):
    """Place 7, scrape_tournament.scrape_and_parse: the results data only."""
    from python.tools.scrape_tournament import scrape_and_parse

    rows = scrape_and_parse(f"{RESULTS}{ONE}")

    assert pages.got == [f"{DATA}{ONE}"]
    assert len(rows) == len([e for e in DATA_JSON if not e.get("excluded")])
    assert set(rows[0]) == {"fencer_name", "place", "country"}


# ---------------------------------------------------------------------------
# FTLOLD.08–10 · the review tool
# ---------------------------------------------------------------------------


def test_FTLOLD_08_the_review_tool_reads_one_url(pages):
    """Place 8, review_cli.Fetcher._get with its own client."""
    from python.pipeline.review_cli import Fetcher

    parsed = Fetcher().fetch_url(f"{DATA}{ONE}")

    assert pages.got == [f"{DATA}{ONE}"]
    assert len(parsed.results) > 0


def test_FTLOLD_09_the_review_tool_reads_an_event_with_its_skips(pages):
    """Place 9, review_cli.Fetcher.fetch_event_url_with_skips."""
    from python.pipeline.review_cli import Fetcher

    parsed, skipped = Fetcher().fetch_event_url_with_skips(SCHEDULE)

    assert pages.got == [SCHEDULE, *_each_listing(DATA)]
    assert (len(parsed), len(skipped)) == (24, 3)


def test_FTLOLD_10_the_review_tool_reads_an_event(pages):
    """Place 10, review_cli.Fetcher.fetch_event_url."""
    from python.pipeline.review_cli import Fetcher

    parsed = Fetcher().fetch_event_url(SCHEDULE)

    assert pages.got == [SCHEDULE, *_each_listing(DATA)]
    assert len(parsed) == 24


# ---------------------------------------------------------------------------
# FTLOLD.11–12 · the URL check and the EVF repair
# ---------------------------------------------------------------------------


def test_FTLOLD_11_the_url_check_reads_the_page(pages):
    """Place 11, url_reachability: page-only function P1."""
    from python.pipeline import url_reachability

    status, text = url_reachability._default_fetch_for_url(SCHEDULE)(SCHEDULE)

    assert pages.got == [SCHEDULE]
    assert (status, text) == (200, SCHEDULE_HTML)


def test_FTLOLD_12_the_evf_repair_reads_a_date_from_the_page(pages):
    """Place 12, evf_sync._heal_future_completed: page-only function P2. A dry
    run writes nothing."""
    from python.scrapers import evf_sync

    future = {
        "id_event": 9,
        "txt_code": "PEW9-2099-2100",
        "enum_status": "COMPLETED",
        "dt_start": "2099-10-25",
        "url_event": SCHEDULE,
    }
    with patch.object(evf_sync, "_management_query", return_value=[]) as sql:
        evf_sync._heal_future_completed("ref", "token", [future], [], "", "", dry_run=True)

    assert pages.got == [SCHEDULE]
    assert sql.call_count == 0


# ---------------------------------------------------------------------------
# FTLOLD.13–18 · the tools that a person starts
# ---------------------------------------------------------------------------


def test_FTLOLD_13_the_audit_tool(pages):
    """Place 13, audit_results.scrape_url."""
    from python.tools.audit_results import scrape_url

    rows = scrape_url(f"{RESULTS}{ONE}")

    assert pages.got == [f"{DATA}{ONE}"]
    assert len(rows) == len([e for e in DATA_JSON if not e.get("excluded")])


def test_FTLOLD_14_the_count_check_of_the_season_rebuild(pages):
    """Place 14, recreate_active_season_2025_2026._post_commit_validate_counts.

    The one record that step 11 changed, on purpose (issue I95): before the
    move the check read the results PAGE of the listing as JSON, failed, and
    parsed the page as an XML export. Now the fetcher reads the results data
    of the listing that the URL names."""
    from python.tools import recreate_active_season_2025_2026 as tool

    rows = [
        {
            "txt_code": "PPW9-V2-M-EPEE-2025-2026",
            "enum_age_category": "V2",
            "url_results": f"{RESULTS}{ONE}",
            "int_participant_count": 1,
        }
    ]

    class _Query:
        def select(self, *_a):
            return self

        def eq(self, *_a):
            return self

        def execute(self):
            return SimpleNamespace(data=rows)

    db = SimpleNamespace(_sb=SimpleNamespace(table=lambda _name: _Query()))
    findings = tool._post_commit_validate_counts(db, 9, season_end_year=2026)

    assert pages.got == [f"{DATA}{ONE}"]
    assert isinstance(findings, list)


def test_FTLOLD_15_the_event_url_tool(pages):
    """Place 15, scrape_ftl_event_urls.scrape_all: three schedule pages."""
    from python.tools import scrape_ftl_event_urls as tool

    mappings = tool.scrape_all()

    assert pages.got == [
        u.replace("https://fencingtimelive.com", FTL) for u in tool.EVENT_URLS.values()
    ]
    assert len(mappings) == 3 * 24


def test_FTLOLD_16_the_individual_results_tool(pages, tmp_path, monkeypatch):
    """Place 16, scrape_ftl_individual.main."""
    from python.tools import scrape_ftl_individual as tool

    out = tmp_path / "individual.json"
    monkeypatch.setattr(
        sys, "argv", ["tool", "--schedule", SCHED_ID, "--name", "Invented Cup", "--out", str(out)]
    )
    db = SimpleNamespace(fetch_fencer_db=lambda: [])
    with patch("python.pipeline.db_connector.create_db_connector", return_value=db):
        tool.main()

    # The tool reads each individual listing of the page, the pool rounds too:
    # its results data, then its results page for the date.
    from python.tools.scrape_team_events import parse_event_list

    listed = [e["eid"] for e in parse_event_list(SCHEDULE_HTML)]
    assert len(listed) == 27
    assert pages.got == [SCHEDULE, *[f"{part}{eid}" for eid in listed for part in (DATA, RESULTS)]]
    assert json.loads(out.read_text(encoding="utf-8"))["source"] == SCHEDULE


def test_FTLOLD_17_the_identity_of_an_event(pages):
    """Place 17, set_event_source_urls.fetch_source_identity."""
    from python.tools.set_event_source_urls import fetch_source_identity

    ident = fetch_source_identity(SCHEDULE + "#today")

    assert pages.got == [SCHEDULE]
    assert ident.url == SCHEDULE + "#today"
    assert ident.weapons == frozenset({"EPEE", "FOIL", "SABRE"})
    assert ident.dates


def test_FTLOLD_18_the_team_results_tool(pages, tmp_path, monkeypatch):
    """Place 18, scrape_team_events.main: page-only function P3."""
    from python.tools import scrape_team_events as tool

    out = tmp_path / "teams.json"
    monkeypatch.setattr(
        sys, "argv", ["tool", "--schedule", SCHED_ID, "--name", "Invented Cup", "--out", str(out)]
    )
    tool.main()

    assert pages.got[0] == SCHEDULE
    assert json.loads(out.read_text(encoding="utf-8"))["tournaments"] is not None
