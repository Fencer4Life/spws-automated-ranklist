"""The FTL_API reader: Fencing Time's Final Results API behind the reader contract.

Plan: doc/plans/ftl-api-local-ingest-test-budapest-2026-11-28.html (signed by the
user in chat on 28 Nov 2026: D1 A, D2 A, D3 the user's own rule).

FTLAPI.*     python/scrapers/ftl_api.py: three operations that give the internal
             schema the old reader gives from a page.
FTLSRC.*     python/scrapers/ftl_source.py: which reader one run opens.
SCHED.SPLIT  the Tournament Events List parser is two functions: the rows of the
             page, and the skip rules that the two readers share.
INTL.API.*   the international route reads through the reader contract.

No test sends a request: each response comes from httpx.MockTransport, and each
name of a fencer is an invented name.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

BASE = "https://api.example.test/v2"
KEY = "k-invented-key"
T = "ABCDEF0123456789ABCDEF0123456789"
SCHEDULE = f"https://www.fencingtimelive.com/tournaments/eventSchedule/{T}#today"
RESULTS = "https://www.fencingtimelive.com/events/results/"

U_V2 = "1A" * 16
U_W3 = "2B" * 16
U_MIX = "3C" * 16
U_OPEN = "4D" * 16
U_TEAM = "5E" * 16
U_SABRE = "6F" * 16
U_JOINT = "7A" * 16

FIXTURE = Path(__file__).parent / "fixtures" / "ftl" / "event_schedule_PPW2.html"


def _entry(uuid, name, gender, day, *, finished=True, team=False, weapon="Epee"):
    return {
        "event_id": uuid,
        "name": name,
        "age": "Vet-50",
        "gender": gender,
        "weapon": weapon,
        "date": day,
        "time": "09:00",
        "size": 4,
        "started": True,
        "finished": finished,
        "is_team": team,
    }


ENTRIES = [
    _entry(U_V2, "Vet-50 Mens Epee", "Mens", "2026-11-14"),
    _entry(U_W3, "Vet-60 Womens Foil", "Womens", "2026-11-15T09:00:00", weapon="Foil"),
    # No word of its name says "mixed" or "pool": only the field gender does.
    _entry(U_MIX, "Vet-50 Epee Pools", "Mixed", "2026-11-14"),
    _entry(U_OPEN, "Vet-70 Mens Epee", "Mens", "2026-11-15", finished=False),
    _entry(U_TEAM, "Vet Team Mens Epee", "Mens", "2026-11-15", team=True),
    _entry(U_SABRE, "Vet-50 Mens Saber", "Mens", "not a date", weapon="Saber"),
]

FENCERS = [
    {
        "competitor_id": "c1",
        "id": "x1",
        "first_name": "Jan",
        "last_name": "Przykładowy",
        "country": "POL",
    },
    {
        "competitor_id": "c2",
        "id": "x2",
        "first_name": "Piotr",
        "last_name": "Wzorcowy 2",
        "country": "POL",
    },
    {
        "competitor_id": "c3",
        "id": "x3",
        "first_name": "Hans",
        "last_name": "Beispiel",
        "country": "GER",
    },
    {
        "competitor_id": "c4",
        "id": "x4",
        "first_name": "Imre",
        "last_name": "Minta",
        "country": "HUN",
    },
    {
        "competitor_id": "c5",
        "id": "x5",
        "first_name": "Guy",
        "last_name": "Exemple",
        "country": "FRA",
    },
    {
        "competitor_id": "c6",
        "id": "x6",
        "first_name": "Ann",
        "last_name": "Absent",
        "country": "GBR",
    },
]
RESULT_ROWS = [
    {"competitor_id": "c1", "place": "1", "excluded": False},
    {"competitor_id": "c2", "place": "2", "excluded": False},
    {"competitor_id": "c3", "place": "3T", "excluded": False},
    {"competitor_id": "c4", "place": "3T", "excluded": False},
    {"competitor_id": "c5", "place": "5", "excluded": True},
]  # c6 has no result: the fencer did not fence


def _bodies() -> dict:
    return {
        f"/v2/tournaments/{T}/events": ENTRIES,
        f"/v2/events/{U_V2}/fencers": FENCERS,
        f"/v2/events/{U_V2}/results": RESULT_ROWS,
        f"/v2/events/{U_W3}/fencers": FENCERS[:2],
        f"/v2/events/{U_W3}/results": RESULT_ROWS[:2],
    }


class Api:
    """The API as the reader sees it. A body that is a tuple carries its status."""

    def __init__(self, bodies: dict | None = None, *, fail: str | None = None):
        self.bodies = _bodies() if bodies is None else bodies
        self.fail = fail
        self.requests: list[httpx.Request] = []

    @property
    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail and request.url.path.endswith(self.fail):
            raise httpx.ConnectError(f"no route to {request.url}", request=request)
        body = self.bodies.get(request.url.path, (404, {"message": "Not Found"}))
        status, payload = body if isinstance(body, tuple) else (200, body)
        return httpx.Response(status, json=payload, headers={"Set-Cookie": "session=abc; Path=/"})


def _reader(api: Api, sleeps: list | None = None, **kw):
    from python.scrapers import ftl_api

    pause = (sleeps if sleeps is not None else []).append
    client = ftl_api.ApiClient(BASE, KEY, transport=httpx.MockTransport(api), sleep=pause, **kw)
    return ftl_api.FtlApiReader(client)


# ---------------------------------------------------------------------------
# FTLAPI.01–02 · the Tournament Events List
# ---------------------------------------------------------------------------


def test_FTLAPI_01_the_tournament_events_list_has_the_shape_of_the_page_parser():
    """One request by the ID of the URL. Each entry is {uuid, name, finished, day},
    and the skip rules are the rules of the page parser: a team entry is skipped
    with today's reason."""
    api = Api()
    with _reader(api) as reader:
        kept, skipped = reader.tournament_events_list(SCHEDULE)

    assert api.paths == [f"/v2/tournaments/{T}/events"]
    assert kept == [
        {"uuid": U_V2, "name": "Vet-50 Mens Epee", "finished": True, "day": "2026-11-14"},
        {"uuid": U_W3, "name": "Vet-60 Womens Foil", "finished": True, "day": "2026-11-15"},
        {"uuid": U_MIX, "name": "Vet-50 Epee Pools", "finished": True, "day": "2026-11-14"},
        {"uuid": U_OPEN, "name": "Vet-70 Mens Epee", "finished": False, "day": "2026-11-15"},
        {"uuid": U_SABRE, "name": "Vet-50 Mens Saber", "finished": True, "day": None},
    ]
    assert skipped == [
        {
            "uuid": U_TEAM,
            "name": "Vet Team Mens Epee",
            "reason": "team event (not an individual result)",
            "finished": True,
            "day": "2026-11-15",
        }
    ]


def test_FTLAPI_02_each_request_names_the_client_carries_the_key_and_no_cookie():
    """The key goes in the header of the document. The reader waits one second
    between two requests, and it keeps no cookie of a response (issue I60)."""
    from python.scrapers import ftl_api

    api, sleeps = Api(), []
    with _reader(api, sleeps) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.results(U_V2)

    assert len(api.requests) == 3
    for request in api.requests:
        assert request.method == "GET"
        assert request.headers["x-api-key"] == KEY
        assert request.headers["user-agent"] == ftl_api.USER_AGENT
        assert "cookie" not in request.headers
    assert "SPWS-ranklist" in ftl_api.USER_AGENT
    assert sleeps == [ftl_api.PACE_SECONDS, ftl_api.PACE_SECONDS]
    assert ftl_api.PACE_SECONDS == 1.0


# ---------------------------------------------------------------------------
# FTLAPI.03–04 · the results of one entry
# ---------------------------------------------------------------------------


def test_FTLAPI_03_the_results_are_one_parsed_tournament_in_the_internal_schema():
    """Two requests: the fencers and the results, joined by competitor_id. The
    name is the name of the API, with no change of its case (the user, 28 Nov
    2026). A tie "3T" is place 3; an excluded fencer and a fencer with no result
    are not in the rows; N is the count of the rows."""
    from python.pipeline.ir import SourceKind

    api = Api()
    with _reader(api) as reader:
        parsed = reader.results(U_V2)

    assert api.paths == [f"/v2/events/{U_V2}/fencers", f"/v2/events/{U_V2}/results"]
    assert parsed.source_kind is SourceKind.FTL
    assert parsed.source_url == RESULTS + U_V2
    assert [(r.fencer_name, r.place, r.fencer_country) for r in parsed.results] == [
        ("Przykładowy Jan", 1, "POL"),
        ("Wzorcowy Piotr", 2, "POL"),
        ("Beispiel Hans", 3, "GER"),
        ("Minta Imre", 3, "HUN"),
    ]
    assert [r.source_row_id for r in parsed.results] == ["ftl:c1", "ftl:c2", "ftl:c3", "ftl:c4"]
    assert parsed.raw_pool_size == 4


def test_FTLAPI_04_the_age_marker_in_the_surname_is_read_as_today():
    """The API gives the digit of the age category in last_name (the first API
    test, A11). The existing rule reads it (ADR-080)."""
    api = Api()
    with _reader(api) as reader:
        parsed = reader.results(U_V2)

    assert [r.raw_age_marker for r in parsed.results] == [None, "2", None, None]


# ---------------------------------------------------------------------------
# FTLAPI.05 · direct elimination (decision D3: the user's rule)
# ---------------------------------------------------------------------------


def test_FTLAPI_05_gender_mixed_is_pool_only_and_no_request_asks():
    """The user, 28 Nov 2026: "the gender field value is the signal when
    gender=mixed this is the pool only and we skip". Each other entry has a
    direct-elimination round. The verdict comes from the Tournament Events List
    the reader holds, with no request."""
    from python.scrapers import ftl_api

    api = Api()
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        assert reader.has_direct_elimination(U_MIX) is False
        assert reader.has_direct_elimination(U_V2) is True
        assert reader.has_direct_elimination(U_W3) is True
        assert len(api.requests) == 1
        with pytest.raises(ftl_api.FtlApiError, match="not in the Tournament Events List"):
            reader.has_direct_elimination("0" * 32)

    for spelling in ("mixed", "MIXED", " Mixed "):
        entries = [_entry(U_MIX, "Vet-50 Epee Pools", spelling, "2026-11-14")]
        with _reader(Api({f"/v2/tournaments/{T}/events": entries})) as reader:
            reader.tournament_events_list(SCHEDULE)
            assert reader.has_direct_elimination(U_MIX) is False, spelling


# ---------------------------------------------------------------------------
# FTLAPI.06–07 · refusals, and the request limit
# ---------------------------------------------------------------------------


def test_FTLAPI_06_a_refusal_names_the_request_and_the_status_only():
    """An error of the reader never holds the base URL or the key: it reaches a
    log. A result with no fencer stops the read, so no row gets an empty name."""
    from python.scrapers import ftl_api

    refused = Api({f"/v2/tournaments/{T}/events": (403, {"message": "Forbidden"})})
    with _reader(refused) as reader, pytest.raises(ftl_api.FtlApiError) as e:
        reader.tournament_events_list(SCHEDULE)
    assert "Get Tournament Events" in str(e.value)
    assert "HTTP 403" in str(e.value)

    down = Api(fail="/fencers")
    with _reader(down) as reader, pytest.raises(ftl_api.FtlApiError) as e2:
        reader.results(U_V2)
    assert "Get Event Fencers" in str(e2.value)
    assert "no response" in str(e2.value)

    bodies = _bodies()
    bodies[f"/v2/events/{U_V2}/results"] = [*RESULT_ROWS, {"competitor_id": "c9", "place": "6"}]
    with _reader(Api(bodies)) as reader, pytest.raises(ftl_api.FtlApiError) as e3:
        reader.results(U_V2)
    assert "has no fencer" in str(e3.value)

    with _reader(Api()) as reader, pytest.raises(ValueError, match="no FencingTimeLive ID"):
        reader.tournament_events_list("https://example.test/calendar")

    for error in (e.value, e2.value, e3.value):
        assert "example.test" not in str(error)
        assert KEY not in str(error)
        assert "Przykładowy" not in str(error)


def test_FTLAPI_07_the_reader_stops_at_its_request_limit():
    """One run sends 200 requests at most (plan ftl-results-api-reader rev 8,
    03.8; the LOCAL test of 28 Nov had 60)."""
    from python.scrapers import ftl_api

    assert ftl_api.MAX_REQUESTS == 200
    api = Api()
    with _reader(api, limit=3) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.results(U_V2)
        with pytest.raises(ftl_api.FtlApiError, match="limit of 3 requests"):
            reader.results(U_W3)
    assert len(api.requests) == 3


# ---------------------------------------------------------------------------
# FTLAPI.08–10 · the two settings, and the one client
# ---------------------------------------------------------------------------


def test_FTLAPI_08_the_settings_come_from_the_env_file_then_from_the_environment(tmp_path):
    """As the Supabase token: the checkout's .env wins, and its quotation marks
    are dropped. With no key, the reader opens nothing and sends nothing."""
    from python.scrapers import ftl_api

    env_file = tmp_path / ".env"
    env_file.write_text(
        'OTHER=1\nFTL_API_KEY="from-file"\r\nFTL_API_BASE=https://file.example.test/v2/\n',
        encoding="utf-8",
    )
    environment = {"FTL_API_KEY": "from-env", "FTL_API_BASE": "https://env.example.test/v2"}

    assert ftl_api.api_settings(environment, env_file) == (
        "https://file.example.test/v2",
        "from-file",
    )
    assert ftl_api.api_settings(environment, tmp_path / "absent.env") == (
        "https://env.example.test/v2",
        "from-env",
    )
    assert ftl_api.api_settings({}, tmp_path / "absent.env") == ("", "")
    with pytest.raises(ftl_api.FtlApiError, match="nothing was sent"):
        ftl_api.open_api_reader({"FTL_API_ENV_FILE": str(tmp_path / "absent.env")})


def test_FTLAPI_09_no_test_can_open_the_real_api():
    """The shared test settings point the reader at a .env that does not exist
    and remove the two names, so a test with no injected response sends nothing."""
    from python.scrapers import ftl_api

    with pytest.raises(ftl_api.FtlApiError, match="nothing was sent"):
        ftl_api.open_api_reader()


def test_FTLAPI_10_the_api_test_tool_uses_the_client_of_the_reader():
    """Issue I68: one HTTP client holds the key, the pace and the limit."""
    from python.scrapers import ftl_api
    from python.tools import ftl_api_check

    assert issubclass(ftl_api_check.ApiClient, ftl_api.ApiClient)
    assert ftl_api_check.Reply is ftl_api.Reply
    assert ftl_api_check.Stop is ftl_api.Stop
    assert ftl_api_check.PACE_SECONDS == ftl_api.PACE_SECONDS
    assert ftl_api_check.MAX_REQUESTS == 20


# ---------------------------------------------------------------------------
# FTLSRC.01–04 · which reader one run opens
# ---------------------------------------------------------------------------


def test_FTLSRC_01_the_ftl_api_reader_is_the_reader_in_use_and_a_value_has_a_name():
    """The user, 28 Nov 2026: "the sccrape reader is OFF the API reader is on".
    Plan rev 8, 03.3 and Q11 B: the code gives final_results_api, with no row on
    CERT. Decision D2 A: web_scrape names the old reader for one run on LOCAL.
    An unknown value is refused by name."""
    from python.scrapers import ftl_source

    assert ftl_source.WEB_SCRAPE == "web_scrape"
    assert ftl_source.FINAL_RESULTS_API == "final_results_api"
    assert ftl_source.configured_source({}) == "final_results_api"
    assert ftl_source.configured_source({"FTL_SOURCE": " "}) == "final_results_api"
    assert ftl_source.configured_source({"FTL_SOURCE": "web_scrape"}) == "web_scrape"
    assert ftl_source.configured_source({"FTL_SOURCE": "final_results_api"}) == "final_results_api"
    with pytest.raises(ValueError, match="web_scrape or final_results_api"):
        ftl_source.configured_source({"FTL_SOURCE": "new"})


def test_FTLSRC_02_github_actions_refuses_the_variable():
    """A workflow reads through the reader in use: on GitHub Actions the variable
    is refused, whatever its value, and nothing is sent."""
    from python.scrapers import ftl_source

    assert ftl_source.configured_source({"GITHUB_ACTIONS": "true"}) == "final_results_api"
    for value in ("final_results_api", "web_scrape"):
        with pytest.raises(ftl_source.SourceNotAllowed, match="nothing was sent"):
            ftl_source.configured_source({"GITHUB_ACTIONS": "true", "FTL_SOURCE": value})


def test_FTLSRC_03_open_reader_gives_the_reader_of_the_value(tmp_path, monkeypatch):
    """The FTL_API reader opens only with the ledger of CERT (plan rev 8, step 12),
    so the test names an invented token: to build the transport sends nothing, and
    a reader that sent nothing gives nothing back when it closes."""
    from python.scrapers import ftl_api, ftl_source

    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "t-invented-token")
    assert isinstance(
        ftl_source.open_reader({"FTL_SOURCE": "web_scrape"}), ftl_source.FtlPageReader
    )

    env_file = tmp_path / ".env"
    env_file.write_text(f"FTL_API_KEY={KEY}\nFTL_API_BASE={BASE}\n", encoding="utf-8")
    for env in ({}, {"FTL_SOURCE": "final_results_api"}):
        reader = ftl_source.open_reader({**env, "FTL_API_ENV_FILE": str(env_file)})
        try:
            assert isinstance(reader, ftl_api.FtlApiReader)
        finally:
            reader.close()


def test_FTLSRC_06_with_no_key_the_reader_in_use_opens_nothing(tmp_path):
    """With no key, the run stops before a request: it never falls back to the
    old reader (the user, 28 Nov 2026: the old reader is off)."""
    from python.scrapers import ftl_api, ftl_source

    with pytest.raises(ftl_api.FtlApiError, match="nothing was sent"):
        ftl_source.open_reader({"FTL_API_ENV_FILE": str(tmp_path / "none.env")})


class _Resp:
    def __init__(self, text: str = "", js=None):
        self.text = text
        self._js = js
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._js


class _Pages:
    """FencingTimeLive as the old reader sees it."""

    def __init__(self):
        self.got: list[str] = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True
        return False

    def get(self, url: str, **_kw):
        self.got.append(url)
        if "eventSchedule" in url:
            return _Resp(text="<schedule/>")
        if "/events/results/data/" in url:
            return _Resp(js=[{"id": "f1", "name": "WZORCOWY Jan", "place": "1", "country": "POL"}])
        return _Resp(text='<a href="/tableaus/scores/E1/R1">Tableau</a>')


def test_FTLSRC_04_the_old_reader_sends_the_three_requests_of_today():
    """The old reader behind the reader contract: the same client, the same
    URLs and the same parsers as before the change."""
    from python.scrapers import ftl_source

    pages = _Pages()
    listed = ([{"uuid": "E1", "name": "Vet-50 Men's Epee", "finished": True, "day": None}], [])
    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u + "?www"),
        patch(
            "python.tools.scrape_ftl_event_urls.parse_event_schedule", return_value=listed
        ) as parse,
    ):
        with ftl_source.open_reader({"FTL_SOURCE": "web_scrape"}) as reader:
            assert reader.tournament_events_list(SCHEDULE) == listed
            assert reader.has_direct_elimination("E1") is True
            parsed = reader.results("E1")

    parse.assert_called_once_with("<schedule/>", with_skips=True)
    assert pages.got == [SCHEDULE + "?www", RESULTS + "E1", RESULTS + "data/E1"]
    assert pages.closed is True
    assert parsed.source_url == RESULTS + "E1"
    assert [r.fencer_name for r in parsed.results] == ["WZORCOWY Jan"]


# ---------------------------------------------------------------------------
# SCHED.SPLIT · the rows of the page, and the skip rules
# ---------------------------------------------------------------------------


def test_SCHED_SPLIT_01_the_page_parser_is_its_rows_then_the_skip_rules():
    """parse_event_schedule gives what it gave: the rows of the page, then the
    skip rules. The FTL_API reader gives its rows to the same rules."""
    from python.tools.scrape_ftl_event_urls import (
        classify_schedule,
        parse_event_schedule,
        schedule_rows,
    )

    html = FIXTURE.read_text(encoding="utf-8")
    rows = schedule_rows(html)
    assert rows and set(rows[0]) == {"uuid", "name", "finished", "day"}
    assert classify_schedule(rows) == parse_event_schedule(html, with_skips=True)
    assert classify_schedule(rows)[0] == parse_event_schedule(html)


def test_SCHED_SPLIT_02_the_skip_rules_read_plain_rows():
    """A guest entry, a team entry, and one ID on two days (the later day says
    whether it is final), from rows that no page gave."""
    from python.tools.scrape_ftl_event_urls import classify_schedule

    rows = [
        {"uuid": "A", "name": "Vet-50 Mens Epee (Day 1)", "finished": True, "day": "2026-11-14"},
        {"uuid": "A", "name": "Vet-50 Mens Epee (Day 2)", "finished": False, "day": "2026-11-15"},
        {"uuid": "B", "name": "Open Championship of the City", "finished": True, "day": None},
        {"uuid": "C", "name": "Vet Team Mens Epee", "finished": True, "day": "2026-11-15"},
    ]
    kept, skipped = classify_schedule(rows)

    assert kept == [
        {"uuid": "A", "name": "Vet-50 Mens Epee (Day 1)", "finished": False, "day": "2026-11-15"}
    ]
    assert [(s["uuid"], s["reason"]) for s in skipped] == [
        ("B", "guest event (non-SPWS bracket name)"),
        ("C", "team event (not an individual result)"),
    ]
    assert rows[0]["finished"] is True  # the rows of the caller are not changed


# ---------------------------------------------------------------------------
# INTL.API.01–03 · the international route through the reader contract
# ---------------------------------------------------------------------------

EVENT = {"txt_code": "PEW9ef-2026-2027", "arr_weapons": ["EPEE", "FOIL"]}


def _read(api: Api, event: dict | None = None):
    from python.pipeline import international_sources as src
    from python.scrapers import ftl_source

    with patch.object(ftl_source, "open_reader", return_value=_reader(api)):
        return src.read_brackets(event or EVENT, [SCHEDULE])


# Q14 A (plan ftl-results-api-reader rev 8, 03.9): a second event on the same
# link names sabre, so the sabre entry belongs to it.
SABRE_ELSEWHERE = {**EVENT, "weapons_of_others": ["SABRE"]}


def test_INTL_API_01_the_route_reads_an_spws_event_through_the_ftl_api_reader():
    """The rules of the route do not change: the weapons of the SPWS event, the
    final entries, the pool-only skip, the name of the entry, the source N. Only
    the requests differ: the Tournament Events List, then the fencers and the
    results of each kept entry. No request asks for a skipped entry."""
    from python.pipeline import international_sources as src
    from python.pipeline.promotion import lifecycle

    api = Api()
    recs, kept, skipped = _read(api, SABRE_ELSEWHERE)

    assert api.paths == [
        f"/v2/tournaments/{T}/events",
        f"/v2/events/{U_V2}/fencers",
        f"/v2/events/{U_V2}/results",
        f"/v2/events/{U_W3}/fencers",
        f"/v2/events/{U_W3}/results",
    ]
    assert [(r["uuid"], r["weapon"], r["gender"], r["cats"], r["count"]) for r in recs] == [
        (U_V2, "EPEE", "M", ["V2"], 4),
        (U_W3, "FOIL", "F", ["V3"], 2),
    ]
    first = recs[0]["_base"]
    assert recs[0]["url"] == RESULTS + U_V2
    assert first.raw_pool_size == 4
    assert first.tournament_name == "Vet-50 Mens Epee"
    assert first.parsed_date == date(2026, 11, 14)
    assert [k["uuid"] for k in kept] == [U_V2, U_W3]

    reasons = {s["uuid"]: s["reason"] for s in skipped}
    assert reasons[U_MIX] == src.POOL_ROUND
    assert not lifecycle.is_not_final(reasons[U_MIX])  # a pool round never holds the event open
    assert lifecycle.is_not_final(reasons[U_OPEN])
    assert reasons[U_TEAM] == "team event (not an individual result)"
    assert reasons[U_SABRE] == src.OTHER_WEAPON  # the second event's weapon
    pool = next(s for s in skipped if s["uuid"] == U_MIX)
    assert pool["url"] == RESULTS + U_MIX


def test_INTL_API_08_a_weapon_that_no_second_event_names_is_read():
    """Q14 A: the route reads each weapon of the source. The sabre entry is not
    a weapon of the event, and no second event on the link names it: it is read."""
    api = Api(
        {
            **_bodies(),
            f"/v2/events/{U_SABRE}/fencers": FENCERS[:2],
            f"/v2/events/{U_SABRE}/results": RESULT_ROWS[:2],
        }
    )
    recs, _kept, skipped = _read(api)
    assert [r["weapon"] for r in recs] == ["EPEE", "FOIL", "SABRE"]
    assert f"/v2/events/{U_SABRE}/results" in api.paths
    assert U_SABRE not in {s["uuid"] for s in skipped}


def test_INTL_API_02_a_joined_direct_elimination_stops_the_read():
    """The existing refusal (ADR-105): no category is derived from a birth year.
    A listing for two age categories whose results hold a direct elimination is
    the open case C3 (one older fencer in the younger direct elimination). It
    stops the read before a request for fencers."""
    from python.pipeline.core.contract import SourceRefused

    entries = [
        *ENTRIES[:1],
        _entry(U_JOINT, "Vet-60-70 Women's Foil", "Womens", "2026-11-15", weapon="Foil"),
    ]
    bodies = {
        **_bodies(),
        f"/v2/tournaments/{T}/events": entries,
        f"/v2/events/{U_JOINT}/results": RESULT_ROWS,  # two fencers at place 3
    }
    api = Api(bodies)
    with pytest.raises(SourceRefused) as e:
        _read(api)

    assert e.value.kind == "combined"
    assert api.paths == [f"/v2/tournaments/{T}/events", f"/v2/events/{U_JOINT}/results"]


@pytest.mark.old_reader
def test_INTL_API_03_the_route_opens_the_reader_of_the_run_and_closes_it():
    """The route names no client: it opens the reader of the run. With
    FTL_SOURCE=web_scrape (one run on LOCAL) that is the old reader, with the
    requests of before the change."""
    from python.pipeline import international_sources as src

    pages = _Pages()
    listed = ([{"uuid": "E1", "name": "Vet-50 Men's Epee", "finished": True, "day": None}], [])
    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
        patch("python.tools.scrape_ftl_event_urls.parse_event_schedule", return_value=listed),
    ):
        recs, _kept, _skipped = src.read_brackets({"txt_code": "PEW9e-2026-2027"}, [SCHEDULE])

    assert pages.got == [SCHEDULE, RESULTS + "E1", RESULTS + "data/E1"]
    assert pages.closed is True
    assert [r["uuid"] for r in recs] == ["E1"]


# ---------------------------------------------------------------------------
# The EVF way (the user, 28 Nov 2026): "there are two different ways one is EVF
# the other is SPWS, they exist so for organizer EVF you choose EVF for SPWS you
# chose SPWS". At an EVF event the pools of two or more age categories are
# joined, and each age category has its own direct elimination
# (doc/plans/international-combined-brackets-2026-11-02.html, rev 2).
# ---------------------------------------------------------------------------

U_POULES = "8B" * 16
POOL_RANKING = [
    {"competitor_id": f"c{i}", "place": str(i), "excluded": False} for i in range(1, 5)
]  # places 1, 2, 3, 4: no direct elimination gives this


@pytest.mark.parametrize(
    ("name", "categories"),
    [
        ("Vet-40-50 Poules Men's Foil", ["V1", "V2"]),
        ("Vet-60-70 Poules Women's Epee", ["V3", "V4"]),
        ("Vet-40-70 Poules Women's Foil", ["V1", "V2", "V3", "V4"]),
        ("Vet-40-60 Poules Women's Sabre", ["V1", "V2", "V3"]),
        ("Vet 60-70 Men's Sabre", ["V3", "V4"]),
    ],
)
def test_INTL_SCHED_05b_two_ages_are_the_age_categories_between_them(name, categories):
    """The user, 28 Nov 2026: "Vet-40-50 Poules Men's Foil means V1 and V2",
    "Vet-40-70 Poules Women's Foil means V1, V2, V3 and V4". Read as its first
    age, the listing took the code of "Vet-40 Mens Foil" (Budapest 2026)."""
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    parsed = parse_tournament_name(name)
    assert isinstance(parsed, list), parsed
    assert [c for _w, _g, c in parsed] == categories
    assert {g for _w, g, _c in parsed} == {"F" if "Women" in name else "M"}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Vet-40 Mens Foil", ("FOIL", "M", "V1")),
        ("Vet-70 Men's Foil", ("FOIL", "M", "V4")),
        ("Vet-50 Womens Saber", ("SABRE", "F", "V2")),
    ],
)
def test_INTL_SCHED_05c_one_age_is_one_age_category(name, expected):
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    assert parse_tournament_name(name) == expected


def test_FTLAPI_11_the_results_show_if_a_joined_listing_is_a_direct_elimination():
    """The EVF way by content, as the old reader does with the results page. In a
    direct elimination of an EVF event both semi-final losers are third (EVF
    Circuit Handbook v6.3), so its results hold two fencers at place 3. A listing
    of four or more results without them is the joint pool round. With fewer
    than four results the content cannot say, and the listing is not called a
    pool round. One request, for the results."""
    bodies = {
        f"/v2/events/{U_JOINT}/results": RESULT_ROWS,  # 1, 2, 3T, 3T, and one excluded
        f"/v2/events/{U_POULES}/results": POOL_RANKING,
        f"/v2/events/{U_W3}/results": RESULT_ROWS[:2],
    }
    api = Api(bodies)
    with _reader(api) as reader:
        assert reader.joined_listing_has_direct_elimination(U_JOINT) is True
        assert reader.joined_listing_has_direct_elimination(U_POULES) is False
        assert reader.joined_listing_has_direct_elimination(U_W3) is True

    assert api.paths == [
        f"/v2/events/{U_JOINT}/results",
        f"/v2/events/{U_POULES}/results",
        f"/v2/events/{U_W3}/results",
    ]


def test_FTLSRC_05_the_old_reader_needs_no_second_look_at_a_joined_listing():
    """The page check of the old reader already removed a joint pool round, so a
    joined listing that the route still holds has a direct elimination. No
    request."""
    from python.scrapers import ftl_source

    pages = _Pages()
    reader = ftl_source.FtlPageReader.over(pages)
    assert reader.joined_listing_has_direct_elimination("E1") is True
    assert pages.got == []


def test_INTL_API_04_the_joint_pool_round_of_an_evf_event_is_skipped():
    """Budapest 2026 in small: the joint pool round of V1 and V2, and the two
    listings of its age categories. The route skips the joint pool round with
    the reason of a pool round, sends no request for its fencers, and reads the
    two listings. The kept listings of the run record do not hold it."""
    from python.pipeline import international_sources as src
    from python.pipeline.promotion import lifecycle

    u_v1 = "9C" * 16
    entries = [
        _entry(U_POULES, "Vet-40-50 Poules Men's Foil", "Mens", "2026-11-15", weapon="Foil"),
        _entry(u_v1, "Vet-40 Mens Foil", "Mens", "2026-11-15", weapon="Foil"),
        _entry(U_V2, "Vet-50 Mens Foil", "Mens", "2026-11-15", weapon="Foil"),
    ]
    bodies = {
        f"/v2/tournaments/{T}/events": entries,
        f"/v2/events/{U_POULES}/results": POOL_RANKING,
        f"/v2/events/{u_v1}/fencers": FENCERS[:2],
        f"/v2/events/{u_v1}/results": RESULT_ROWS[:2],
        f"/v2/events/{U_V2}/fencers": FENCERS,
        f"/v2/events/{U_V2}/results": RESULT_ROWS,
    }
    api = Api(bodies)
    recs, kept, skipped = _read(api)

    assert api.paths == [
        f"/v2/tournaments/{T}/events",
        f"/v2/events/{U_POULES}/results",
        f"/v2/events/{u_v1}/fencers",
        f"/v2/events/{u_v1}/results",
        f"/v2/events/{U_V2}/fencers",
        f"/v2/events/{U_V2}/results",
    ]
    assert [(r["uuid"], r["cats"], r["count"]) for r in recs] == [
        (u_v1, ["V1"], 2),
        (U_V2, ["V2"], 4),
    ]
    assert [k["uuid"] for k in kept] == [u_v1, U_V2]
    pool = next(s for s in skipped if s["uuid"] == U_POULES)
    assert pool["reason"] == src.POOL_ROUND
    assert pool["name"] == "Vet-40-50 Poules Men's Foil"
    assert pool["url"] == RESULTS + U_POULES
    assert not lifecycle.is_not_final(pool["reason"])


@pytest.mark.old_reader
def test_INTL_API_05_a_joined_listing_of_the_old_reader_is_refused_as_before():
    """With the old reader the page check runs first, so a listing for two age
    categories that the route still holds is refused, with no more request."""
    from python.pipeline import international_sources as src
    from python.pipeline.core.contract import SourceRefused

    pages = _Pages()
    listed = (
        [{"uuid": "J1", "name": "Vet-60-70 Women's Foil", "finished": True, "day": None}],
        [],
    )
    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
        patch("python.tools.scrape_ftl_event_urls.parse_event_schedule", return_value=listed),
        pytest.raises(SourceRefused) as e,
    ):
        src.read_brackets({"txt_code": "PEW9f-2026-2027"}, [SCHEDULE])

    assert e.value.kind == "combined"
    assert pages.got == [SCHEDULE, RESULTS + "J1"]


# ---------------------------------------------------------------------------
# FTLAPI.12–15, FTLSRC.07 · the identity of an event (plan rev 8, 03.10, step 4)
# ---------------------------------------------------------------------------

TOURNAMENT = {
    "name": "Invented Veterans Cup 2026",
    "city": "Przykładowo",
    "state": "",
    "country": "POL",
    "venue": "Hala Wzorcowa",
    "start": "2026-11-14",
    "end": "2026-11-16T00:00:00",
}


def test_FTLAPI_12_the_identity_of_an_event_comes_from_get_tournament_by_id():
    """The fifth operation gives the SourceIdentity that the page gives: a
    title, a text with the place, each day of the event, and the weapons of its
    entries. Two requests: Get Tournament by ID, Get Tournament Events."""
    from python.pipeline.source_identity import SourceIdentity

    api = Api({**_bodies(), f"/v2/tournaments/{T}": TOURNAMENT})
    with _reader(api) as reader:
        ident = reader.event_identity(SCHEDULE)

    assert isinstance(ident, SourceIdentity)
    assert api.paths == [f"/v2/tournaments/{T}", f"/v2/tournaments/{T}/events"]
    assert ident.url == SCHEDULE
    assert ident.title == "Invented Veterans Cup 2026"
    for word in ("Invented Veterans Cup 2026", "Przykładowo", "POL", "Hala Wzorcowa"):
        assert word in ident.text
    assert ident.dates == frozenset({date(2026, 11, 14), date(2026, 11, 15), date(2026, 11, 16)})
    assert ident.weapons == frozenset({"EPEE", "FOIL", "SABRE"})


def test_FTLAPI_13_a_run_that_read_the_tournament_events_list_sends_it_no_second_time():
    api = Api({**_bodies(), f"/v2/tournaments/{T}": TOURNAMENT})
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.event_identity(SCHEDULE)

    assert api.paths == [f"/v2/tournaments/{T}/events", f"/v2/tournaments/{T}"]


@pytest.mark.parametrize(
    ("start", "end", "days"),
    [
        ("2026-11-14", "2026-11-14", {date(2026, 11, 14)}),
        ("2026-11-16", "2026-11-14", {date(2026, 11, 14), date(2026, 11, 16)}),
        ("2026-11-14", None, {date(2026, 11, 14)}),
        ("no date", "", set()),
        ("2026-01-01", "2026-12-31", {date(2026, 1, 1), date(2026, 12, 31)}),
    ],
)
def test_FTLAPI_14_the_days_of_an_event_are_its_start_to_its_end_only_when_they_agree(
    start, end, days
):
    """A wrong range is no range: the identity check then compares the two days
    that the API gives, and refuses an event with none (it fails closed)."""
    api = Api({**_bodies(), f"/v2/tournaments/{T}": {**TOURNAMENT, "start": start, "end": end}})
    with _reader(api) as reader:
        assert reader.event_identity(SCHEDULE).dates == frozenset(days)


def test_FTLAPI_15_a_refused_identity_names_the_request_and_the_status_only():
    from python.scrapers import ftl_api

    api = Api({**_bodies(), f"/v2/tournaments/{T}": (403, {"message": "Forbidden"})})
    with _reader(api) as reader:
        reader.tournament_events_list(SCHEDULE)
        with pytest.raises(ftl_api.FtlApiError) as e:
            reader.event_identity(SCHEDULE)
    assert str(e.value) == "Get Tournament by ID: HTTP 403"


def test_FTLSRC_07_the_old_reader_reads_the_identity_from_the_page_as_today():
    """The old reader sends the request of fetch_source_identity of today: the
    page of the event, with no part after "#", read by read_source_identity."""
    from python.scrapers import ftl_source

    pages = _Pages()
    seen = {}

    def read(url, html):
        seen.update(url=url, html=html)
        return "the identity"

    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u + "?www"),
        patch("python.pipeline.source_identity.read_source_identity", side_effect=read),
    ):
        with ftl_source.open_reader({"FTL_SOURCE": "web_scrape"}) as reader:
            assert reader.event_identity(SCHEDULE) == "the identity"

    assert pages.got == [SCHEDULE.split("#")[0] + "?www"]
    assert seen == {"url": SCHEDULE, "html": "<schedule/>"}


# ---------------------------------------------------------------------------
# INTL.API.06–07, FINAL.API.01 · the daily close reads as the ingest read
# (plan rev 8, step 8; issue I94)
# ---------------------------------------------------------------------------


def _evf_bodies() -> dict:
    """Budapest 2026 in small: a joint pool round, its two listings, and one
    listing whose name gives no age category the route can read."""
    u_v1 = "9C" * 16
    entries = [
        _entry(U_POULES, "Vet-40-50 Poules Men's Foil", "Mens", "2026-11-15", weapon="Foil"),
        _entry(u_v1, "Vet-40 Mens Foil", "Mens", "2026-11-15", weapon="Foil"),
        _entry(U_V2, "Vet-50 Mens Foil", "Mens", "2026-11-15", weapon="Foil"),
        _entry(U_OPEN, "Veterans Cup", "Mens", "2026-11-15", weapon="Foil"),
    ]
    return {
        f"/v2/tournaments/{T}/events": entries,
        f"/v2/events/{U_POULES}/results": POOL_RANKING,
        f"/v2/events/{u_v1}/fencers": FENCERS[:2],
        f"/v2/events/{u_v1}/results": RESULT_ROWS[:2],
        f"/v2/events/{U_V2}/fencers": FENCERS,
        f"/v2/events/{U_V2}/results": RESULT_ROWS,
    }


def test_INTL_API_06_the_close_reads_an_evf_event_as_the_ingest_read_it():
    """The daily close hashes the Tournament Events List again with the rules of
    the ingest: the joint pool round and a name that gives no age category are
    skipped the same way. It reads no results of a kept listing."""
    from python.pipeline import international_sources as src
    from python.pipeline.promotion.run_record import schedule_sha256
    from python.scrapers import ftl_source

    _recs, kept, skipped = _read(Api(_evf_bodies()))
    api = Api(_evf_bodies())
    with patch.object(ftl_source, "open_reader", return_value=_reader(api)):
        again_kept, again_skipped = src.read_schedule([SCHEDULE], event=EVENT)

    assert schedule_sha256(again_kept, again_skipped) == schedule_sha256(kept, skipped)
    assert {s["uuid"]: s["reason"] for s in again_skipped} == {
        s["uuid"]: s["reason"] for s in skipped
    }
    assert api.paths == [f"/v2/tournaments/{T}/events", f"/v2/events/{U_POULES}/results"]


@pytest.mark.old_reader
def test_INTL_API_07_the_close_skips_a_name_with_no_age_category_as_the_ingest_does():
    """I94 with the old reader: the close kept no skip for such a name, so its
    hash differed from the hash of the run on each day."""
    from python.pipeline import international_sources as src
    from python.pipeline.promotion.run_record import schedule_sha256

    listed = (
        [
            {"uuid": "E1", "name": "Vet-50 Men's Epee", "finished": True, "day": None},
            {"uuid": "E2", "name": "Veterans Cup", "finished": True, "day": None},
        ],
        [],
    )

    def run(reader_call):
        pages = _Pages()
        with (
            patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
            patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
            patch("python.tools.scrape_ftl_event_urls.parse_event_schedule", return_value=listed),
        ):
            return reader_call()

    _recs, kept, skipped = run(lambda: src.read_brackets(EVENT, [SCHEDULE]))
    again = run(lambda: src.read_schedule([SCHEDULE], event=EVENT))
    assert schedule_sha256(*again) == schedule_sha256(kept, skipped)
    assert [s["reason"] for s in again[1]] == [src.UNPARSEABLE]


def test_FINAL_API_01_the_daily_close_reads_the_tournament_events_list_through_the_reader():
    """Place 5: promotion/close.read_ftl_schedule, one request with the FTL_API
    reader. The results sync uses the same function for an SPWS event."""
    from python.pipeline.promotion import close
    from python.scrapers import ftl_api

    api = Api()
    with patch.object(ftl_api, "open_api_reader", return_value=_reader(api)):
        kept, skipped = close.read_ftl_schedule(SCHEDULE)

    assert api.paths == [f"/v2/tournaments/{T}/events"]
    with _reader(Api()) as reader:
        assert (kept, skipped) == reader.tournament_events_list(SCHEDULE)


# ---------------------------------------------------------------------------
# FTLAPI.16–17, FTLSRC.08 · the rows in source order, and the three page-only
# functions (plan rev 8, 03.2: P1, P2, P3)
# ---------------------------------------------------------------------------


def test_FTLAPI_16_the_rows_of_the_tournament_events_list_are_in_source_order():
    """`listings` gives each entry before the skip rules, in the sequence of the
    source: the tournament_events_list of the reader is the skip rules on them."""
    from python.tools.scrape_ftl_event_urls import classify_schedule

    api = Api()
    with _reader(api) as reader:
        rows = reader.listings(SCHEDULE)
        assert [r["uuid"] for r in rows] == [e["event_id"] for e in ENTRIES]
        assert set(rows[0]) == {"uuid", "name", "finished", "day"}
        assert classify_schedule(rows) == reader.tournament_events_list(SCHEDULE)
    assert api.paths == [f"/v2/tournaments/{T}/events"] * 2


def test_FTLAPI_17_the_page_only_functions_send_nothing():
    """P1 gives no page, P2 gives no date, P3 stops: the API has no page."""
    from python.scrapers import ftl_api

    api = Api()
    with _reader(api) as reader:
        assert reader.results_page(RESULTS + U_V2) is None
        assert reader.results_page_metadata(RESULTS + U_V2) is None
        with pytest.raises(ftl_api.FtlApiError, match="nothing was sent"):
            reader.page_client()
    assert api.paths == []


def test_FTLSRC_08_the_old_reader_sends_the_page_requests_of_today():
    from python.scrapers import ftl_source

    pages = _Pages()
    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=pages),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
        patch("python.tools.scrape_ftl_event_urls.schedule_rows", return_value=["the rows"]),
        patch("python.scrapers.ftl.fetch_ftl_event_metadata", return_value={"date": "x"}) as meta,
    ):
        with ftl_source.open_reader({"FTL_SOURCE": "web_scrape"}) as reader:
            assert reader.listings(SCHEDULE) == ["the rows"]
            status, text = reader.results_page(RESULTS + "E1")
            assert reader.results_page_metadata(RESULTS + "E1") == {"date": "x"}
            assert reader.page_client() is pages

    assert pages.got == [SCHEDULE, RESULTS + "E1"]
    assert status == 200 and "tableaus" in text
    meta.assert_called_once_with(RESULTS + "E1", pages)


# ---------------------------------------------------------------------------
# DELAY.15 — an answer of an unknown form is an error; an empty list is not
# (R2 of doc/plans/pps2f-local-ingest-ftl-api-report-2026-12-05.html; ADR-124,
# plan doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html rev 5)
# ---------------------------------------------------------------------------


def test_DELAY_15_an_answer_of_an_unknown_form_is_an_error_and_an_empty_list_is_not():
    """An empty Tournament Events List is "nothing is final yet" (D3 A). Thus the
    reader must not read an answer of a different form as an empty list: an
    object with no list, a text or nothing is an error that names the request
    only, never the body."""
    from python.scrapers import ftl_api

    events = f"/v2/tournaments/{T}/events"
    for body in ({"message": "x"}, "text", None, 7):
        api = Api({events: body})
        with pytest.raises(ftl_api.FtlApiError, match="^Get Tournament Events: .*unknown form"):
            _reader(api).tournament_events_list(SCHEDULE)
    assert _reader(Api({events: []})).tournament_events_list(SCHEDULE) == ([], [])
    assert _reader(Api({events: {"events": []}})).tournament_events_list(SCHEDULE) == ([], [])
    wrapped = _reader(Api({events: {"events": ENTRIES}})).tournament_events_list(SCHEDULE)
    assert wrapped == _reader(Api()).tournament_events_list(SCHEDULE)
    # The check tool reads each answer as before.
    assert ftl_api.items({"message": "x"}) == []
