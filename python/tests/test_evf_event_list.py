"""EVFLIST.01-08 - the reader asks EVF for its event list (ADR-028).

The reader tried the EVF event IDs 26 to 119 one by one, because `/events` with
no page size gives only the 20 oldest events. The fake server below does the
same, and its `total` tells the truth. The events are invented.
"""

from __future__ import annotations

import inspect

import pytest

from python.scrapers.evf_results import EvfApiClient

DEFAULT_PAGE = 20


def _event(eid: int, day: str, *, opens: str | None = None, weapon: int = 2) -> dict:
    comp = {"id": eid * 10, "weaponId": weapon, "categoryId": 1, "starts": day, "total": 12}
    return {
        "id": eid,
        "name": f"EVF Circuit - Testville {eid}",
        "opens": opens or day,
        "location": "Testville",
        "competitions": [comp],
    }


class FakeEvf:
    """EVF's API: `/events` in pages, `/events/competitions` for one event."""

    def __init__(self, events: list[dict], *, lost: int = 0, broken: int | None = None):
        self.events, self.lost, self.broken = events, lost, broken
        self.asked: list[int] = []

    def post(self, path: str, model=None) -> dict:
        if path == "/events":
            size = (model or {}).get("pagesize", DEFAULT_PAGE) if model else DEFAULT_PAGE
            page = self.events[: min(size, len(self.events) - self.lost)]
            return {"data": {"list": page, "total": len(self.events)}}
        assert path == "/events/competitions" and model is not None
        self.asked.append(model["id"])
        found = next((e for e in self.events if e["id"] == model["id"]), None)
        if found is None:
            raise RuntimeError("EVF API error (403): This action is unauthorized.")
        if model["id"] == self.broken:
            raise RuntimeError("EVF API error (500): broken")
        return {"data": {"list": found["competitions"]}}


def _client(monkeypatch, evf: FakeEvf) -> EvfApiClient:
    client = EvfApiClient(request_delay=0)
    monkeypatch.setattr(client, "_post", evf.post)
    return client


OLD = [_event(i, "2019-03-02") for i in range(1, 25)]


def test_EVFLIST_01_the_list_has_every_event_of_evf(monkeypatch):
    evf = FakeEvf([*OLD, _event(140, "2026-11-14")])

    ids = [e["id"] for e in _client(monkeypatch, evf).get_events()]

    assert len(ids) == 25 and ids[-1] == 140


def test_EVFLIST_02_a_list_that_is_not_complete_is_an_error(monkeypatch):
    evf = FakeEvf([*OLD, _event(140, "2026-11-14")], lost=1)

    with pytest.raises(RuntimeError, match="24 of 25"):
        _client(monkeypatch, evf).get_events()


def test_EVFLIST_03_an_answer_with_no_total_is_an_error(monkeypatch):
    client = EvfApiClient(request_delay=0)
    monkeypatch.setattr(client, "_post", lambda path, model=None: {"data": {"list": OLD}})

    with pytest.raises(RuntimeError, match="total"):
        client.get_events()


def test_EVFLIST_04_an_event_id_above_119_is_found_and_no_other_event_is_asked(monkeypatch):
    evf = FakeEvf([*OLD, _event(140, "2026-11-14"), _event(141, "2027-08-07")])

    found = _client(monkeypatch, evf).discover_season_events("2026-08-01", "2027-07-31")

    assert [(e["evf_id"], e["date"], e["has_results"]) for e in found] == [
        (140, "2026-11-14", True)
    ]
    assert evf.asked == [140]


def test_EVFLIST_05_an_error_of_evf_is_never_read_as_no_event(monkeypatch):
    evf = FakeEvf([*OLD, _event(100, "2026-11-14")], broken=100)

    with pytest.raises(RuntimeError, match="500"):
        _client(monkeypatch, evf).discover_season_events("2026-08-01", "2027-07-31")


def test_EVFLIST_06_a_wrong_opening_date_does_not_hide_an_event(monkeypatch):
    evf = FakeEvf([*OLD, _event(100, "2026-11-14", opens="2001-01-01")])

    found = _client(monkeypatch, evf).discover_season_events("2026-08-01", "2027-07-31")

    assert [e["evf_id"] for e in found] == [100]


def test_EVFLIST_07_a_failed_calendar_page_is_never_an_empty_season(monkeypatch):
    """The list has no calendar IDs, so it cannot replace the calendar page."""
    from python.scrapers import evf_calendar

    def no_page():
        raise RuntimeError("the calendar page failed")

    monkeypatch.setattr(evf_calendar, "_fetch_html_list", no_page)
    client = _client(monkeypatch, FakeEvf([*OLD, _event(100, "2026-11-14")]))

    with pytest.raises(evf_calendar.CalendarIntegrityError, match="missing EVF calendar id"):
        evf_calendar.scrape_full_season_calendar(
            "2026-08-01", "2027-07-31", client=client, skip_details=True
        )


def test_EVFLIST_08_no_event_id_is_an_option_of_the_reader_or_the_tool(capsys):
    from python.tools import evf_event_completeness

    assert "scan_range" not in inspect.signature(EvfApiClient.discover_season_events).parameters
    with pytest.raises(SystemExit):
        evf_event_completeness.main(["--help"])
    assert "scan" not in capsys.readouterr().out.split("options:")[1]
