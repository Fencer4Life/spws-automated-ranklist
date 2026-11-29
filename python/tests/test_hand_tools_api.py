"""TOOLS.API.13–18, FTL.GUARD.01 — the tools that a person starts read through the
reader contract, and no file out of python/scrapers/ opens the old reader.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, step 11, signed by
the user in chat on 28 Nov 2026. Places 13 to 18 of section 03.2:

  13  audit_results.scrape_url
  14  recreate_active_season_2025_2026._post_commit_validate_counts
  15  scrape_ftl_event_urls.scrape_all
  16  scrape_ftl_individual (the individual results of one country)
  17  set_event_source_urls.fetch_source_identity
  18  scrape_team_events (page-only function P3: the run stops with the API)

The record of the old reader is FTLOLD.13 to FTLOLD.18. No test sends a request.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from python.pipeline.promotion.run_record import canonical_name
from python.tests.test_ftl_api_reader import TOURNAMENT, Api, _reader
from python.tests.test_ftl_old_reader_record import RESULTS, SCHED_ID, SCHEDULE, Pages, _kept
from python.tests.test_route_domestic_api import made_api

ROOT = Path(__file__).resolve().parents[2]


def _with_api(api, call):
    from python.scrapers import ftl_api

    with patch.object(ftl_api, "open_api_reader", side_effect=lambda env=None: _reader(api)):
        return call()


def _with_pages(monkeypatch, call):
    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        out = call()
    monkeypatch.delenv("FTL_SOURCE")
    return out


def _first() -> str:
    return _kept()[0]["uuid"]


def test_TOOLS_API_13_the_audit_tool_reads_one_listing(monkeypatch):
    from python.tools.audit_results import scrape_url

    api = made_api()
    by_api = _with_api(api, lambda: scrape_url(f"{RESULTS}{_first()}"))
    by_page = _with_pages(monkeypatch, lambda: scrape_url(f"{RESULTS}{_first()}"))

    assert api.paths == [f"/v2/events/{_first()}/fencers", f"/v2/events/{_first()}/results"]

    def rows(found):
        return sorted((canonical_name(r["fencer_name"]), r["place"], r["country"]) for r in found)

    assert rows(by_api) == rows(by_page)


def test_TOOLS_API_14_the_count_check_reads_the_results_through_the_reader():
    from python.tools import recreate_active_season_2025_2026 as tool

    rows = [
        {
            "txt_code": "PPW9-V2-M-EPEE-2025-2026",
            "enum_age_category": "V2",
            "url_results": f"{RESULTS}{_first()}",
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
    api = made_api()
    findings = _with_api(
        api, lambda: tool._post_commit_validate_counts(db, 9, season_end_year=2026)
    )

    assert api.paths == [f"/v2/events/{_first()}/fencers", f"/v2/events/{_first()}/results"]
    assert all(f.reason != "fetch_error" for f in findings)


def test_TOOLS_API_15_the_event_url_tool_reads_three_tournament_events_lists(monkeypatch):
    from python.scrapers.ftl import extract_ftl_uuid
    from python.tools import scrape_ftl_event_urls as tool

    entries = made_api().bodies[f"/v2/tournaments/{SCHED_ID}/events"]
    ids = [extract_ftl_uuid(u) for u in tool.EVENT_URLS.values()]
    api = Api({f"/v2/tournaments/{tid}/events": entries for tid in ids})
    by_api = _with_api(api, tool.scrape_all)
    by_page = _with_pages(monkeypatch, tool.scrape_all)

    assert api.paths == [f"/v2/tournaments/{tid}/events" for tid in ids]
    assert by_api == by_page


def test_TOOLS_API_16_the_individual_results_tool(tmp_path, monkeypatch):
    """Each listing of the Tournament Events List in source order, except a team
    event: its fencers and its results. A listing that the API refuses is
    skipped, as the tool skipped a page error. The date of a results page is
    page-only (P2): no request."""
    from python.tools import scrape_ftl_individual as tool

    api = made_api()
    out = tmp_path / "individual.json"
    monkeypatch.setattr(
        sys, "argv", ["tool", "--schedule", SCHED_ID, "--name", "Invented Cup", "--out", str(out)]
    )
    db = SimpleNamespace(fetch_fencer_db=lambda: [])
    with patch("python.pipeline.db_connector.create_db_connector", return_value=db):
        _with_api(api, tool.main)

    expected = [f"/v2/tournaments/{SCHED_ID}/events"]
    for row in api.bodies[f"/v2/tournaments/{SCHED_ID}/events"]:
        expected.append(f"/v2/events/{row['event_id']}/fencers")
        if f"/v2/events/{row['event_id']}/fencers" in api.bodies:
            expected.append(f"/v2/events/{row['event_id']}/results")
    assert api.paths == expected
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["source"] == SCHEDULE


def test_TOOLS_API_17_the_identity_of_an_event():
    from python.tools.set_event_source_urls import fetch_source_identity

    api = Api({**made_api().bodies, f"/v2/tournaments/{SCHED_ID}": TOURNAMENT})
    ident = _with_api(api, lambda: fetch_source_identity(SCHEDULE + "#today"))

    assert api.paths == [f"/v2/tournaments/{SCHED_ID}", f"/v2/tournaments/{SCHED_ID}/events"]
    assert ident.title == TOURNAMENT["name"]
    assert ident.url == SCHEDULE + "#today"


def test_TOOLS_API_18_the_team_results_tool_stops_with_the_ftl_api_reader(tmp_path, monkeypatch):
    from python.scrapers.ftl_api import FtlApiError
    from python.tools import scrape_team_events as tool

    api = made_api()
    out = tmp_path / "teams.json"
    monkeypatch.setattr(
        sys, "argv", ["tool", "--schedule", SCHED_ID, "--name", "Invented Cup", "--out", str(out)]
    )
    with pytest.raises(FtlApiError, match="nothing was sent"):
        _with_api(api, tool.main)
    assert api.paths == []
    assert not out.exists()


# ---------------------------------------------------------------------------
# FTL.GUARD.01 · the black box
# ---------------------------------------------------------------------------

OLD_READER = {"get_authed_ftl_client", "FtlPageReader"}


def _names_of_the_old_reader(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            found += [a.name for a in node.names if a.name in OLD_READER]
        elif isinstance(node, ast.Name) and node.id in OLD_READER:
            found.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in OLD_READER:
            found.append(node.attr)
    return found


def test_FTL_GUARD_01_no_file_out_of_the_scrapers_opens_the_old_reader():
    """Each place reads FencingTimeLive through the reader contract
    (python/scrapers/ftl_source.py). The old reader stays in python/scrapers/."""
    offenders = {}
    for path in sorted((ROOT / "python").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(("python/scrapers/", "python/tests/")):
            continue
        names = _names_of_the_old_reader(path)
        if names:
            offenders[rel] = sorted(set(names))
    assert offenders == {}
