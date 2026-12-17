"""The daily count of the FTL_API reader and the kept Tournament Events List.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html, rev 8, section 03.8 and
step 12. The user's decisions: Q2 B (the reader never waits), Q5 A (the daily cap
of the FTL_API reader is 1200 requests, in the ledger of ADR-120; the old reader
keeps 120), Q17 A (29 Nov 2026: "A, keep it": the reader keeps the last Tournament
Events List of an event on CERT and gives it again in 15 minutes, with no request).

FTLAPI.CAP.*   each request of the FTL_API reader is drawn from the day's ledger.
FTLAPI.KEPT.*  the Tournament Events List of one event goes out a maximum of one
               time in 15 minutes: the kept list answers, with no request.

No test sends a request: each response comes from httpx.MockTransport, and each
name of a fencer is an invented name. The age of a kept list is checked by CERT
(supabase/tests/142_ftl_api_ledger_and_kept_list.sql); the fake store here holds
only the lists that CERT gives as younger than 15 minutes.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import httpx
import pytest

from python.tests.test_ftl_api_reader import (
    BASE,
    ENTRIES,
    KEY,
    SCHEDULE,
    U_V2,
    U_W3,
    Api,
    T,
    _bodies,
)

KEPT_FIELDS = {"event_id", "name", "gender", "finished", "date", "weapon", "age", "size"}


class Ledger:
    """The day's count of the FTL_API reader, as fn_ftl_api_ledger_take gives it."""

    def __init__(self, used: int = 0, cap: int = 1200):
        self.used = used
        self.cap = cap
        self.calls: list[tuple[str, int]] = []

    def take(self, requests: int):
        from python.scrapers.ftl_api import ApiGrant

        self.calls.append(("take", requests))
        granted = min(requests, max(self.cap - self.used, 0))
        self.used += granted
        return ApiGrant(granted, self.used, self.cap)

    def give_back(self, requests: int) -> int:
        self.calls.append(("give_back", requests))
        self.used = max(self.used - requests, 0)
        return self.used


class Kept:
    """The kept Tournament Events Lists. Each list here is younger than the age
    that the reader names, as CERT gives it; a put list is kept at once."""

    def __init__(self, lists: dict[str, list[dict]] | None = None):
        self.lists = dict(lists or {})
        self.gets: list[tuple[str, int]] = []
        self.puts: list[tuple[str, list[dict]]] = []

    def get(self, tournament_id: str, max_age_seconds: int) -> list[dict] | None:
        self.gets.append((tournament_id, max_age_seconds))
        return self.lists.get(tournament_id)

    def put(self, tournament_id: str, entries: list[dict]) -> None:
        self.puts.append((tournament_id, entries))
        self.lists[tournament_id] = entries


def _env(tmp_path) -> dict[str, str]:
    return {
        "FTL_API_BASE": BASE,
        "FTL_API_KEY": KEY,
        "FTL_API_ENV_FILE": str(tmp_path / "absent.env"),
    }


def _open(tmp_path, api: Api, ledger: Ledger, kept: Kept, sleeps: list | None = None):
    from python.scrapers import ftl_api

    pause = (sleeps if sleeps is not None else []).append
    return ftl_api.open_api_reader(
        _env(tmp_path),
        transport=httpx.MockTransport(api),
        sleep=pause,
        stores=(ledger, kept),
    )


def _kept_entries(tmp_path) -> list[dict]:
    kept = Kept()
    with _open(tmp_path, Api(), Ledger(), kept) as reader:
        reader.tournament_events_list(SCHEDULE)
    return kept.puts[0][1]


# ----------------------------------------------------------------- the daily count


def test_FTLAPI_CAP_01_a_run_draws_ten_before_its_first_request_and_gives_back_the_rest(
    tmp_path,
):
    ledger, api = Ledger(), Api()
    with _open(tmp_path, api, ledger, Kept()) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.results(U_V2)
    assert len(api.requests) == 3
    assert ledger.calls == [("take", 10), ("give_back", 7)]
    assert ledger.used == 3


def test_FTLAPI_CAP_02_at_the_cap_nothing_is_sent(tmp_path):
    from python.scrapers import ftl_api

    ledger, api = Ledger(used=1200), Api()
    with (
        _open(tmp_path, api, ledger, Kept()) as reader,
        pytest.raises(ftl_api.FtlApiBudgetSpent) as spent,
    ):
        reader.tournament_events_list(SCHEDULE)
    assert api.requests == []
    assert isinstance(spent.value, ftl_api.FtlApiError)
    text = str(spent.value)
    assert "1200/1200" in text and "was not sent" in text
    assert KEY not in text and BASE not in text


def test_FTLAPI_CAP_03_the_eleventh_request_draws_again(tmp_path):
    ledger, api = Ledger(), Api()
    with _open(tmp_path, api, ledger, Kept()) as reader:
        reader.tournament_events_list(SCHEDULE)
        for _ in range(5):
            reader._raw.clear()  # a run reads the rows of an entry one time (ADR-130)
            reader.results(U_V2)
    assert len(api.requests) == 11
    assert ledger.calls == [("take", 10), ("take", 10), ("give_back", 9)]
    assert ledger.used == 11


def test_FTLAPI_CAP_04_the_caps_of_the_two_readers_and_of_one_run():
    """Q5 A: 1200 a day for the FTL_API reader, 120 for the old reader (ADR-120).
    One run stops at 200 requests (03.8)."""
    from python.scrapers import ftl_api, ftl_auth

    assert ftl_api.DAILY_REQUESTS == 1200
    assert ftl_api.MAX_REQUESTS == 200
    assert ftl_api.DRAW == 10
    assert ftl_auth.DAILY_REQUESTS == 120


def test_FTLAPI_CAP_05_with_a_key_and_no_token_the_reader_opens_nothing(tmp_path):
    """ADR-120 §1: with no ledger, nothing is read. The conftest removes the
    Supabase token, so CERT's ledger cannot be built."""
    from python.scrapers import ftl_api

    api = Api()
    with pytest.raises(ftl_api.FtlApiError, match="ledger") as refused:
        ftl_api.open_api_reader(_env(tmp_path), transport=httpx.MockTransport(api))
    assert api.requests == []
    assert "nothing was sent" in str(refused.value)


def test_FTLAPI_CAP_06_the_limit_of_one_run_stops_before_a_draw():
    from python.scrapers import ftl_api

    ledger, api = Ledger(), Api()
    client = ftl_api.ApiClient(
        BASE,
        KEY,
        transport=httpx.MockTransport(api),
        sleep=lambda _s: None,
        limit=1,
        ledger=ledger,
    )
    with ftl_api.FtlApiReader(client) as reader:
        reader.tournament_events_list(SCHEDULE)
        with pytest.raises(ftl_api.FtlApiError, match="limit of 1 requests"):
            reader.results(U_V2)
    assert ledger.calls == [("take", 10), ("give_back", 9)]


# ----------------------------------------------------------------- the kept list


def test_FTLAPI_KEPT_01_the_first_read_keeps_the_entries_with_eight_fields(tmp_path):
    """The kept list is master data: the fields that the reader reads, no fencer."""
    kept = Kept()
    with _open(tmp_path, Api(), Ledger(), kept) as reader:
        reader.tournament_events_list(SCHEDULE)
    assert kept.gets == [(T, 900)]
    assert [tid for tid, _ in kept.puts] == [T]
    entries = kept.puts[0][1]
    assert len(entries) == len(ENTRIES)
    assert all(set(e) == KEPT_FIELDS for e in entries)
    assert entries[0] == {
        "event_id": U_V2,
        "name": "Vet-50 Mens Epee",
        "gender": "Mens",
        "finished": True,
        "date": "2026-11-14",
        "weapon": "Epee",
        "age": "Vet-50",
        "size": 4,
    }


def test_FTLAPI_KEPT_02_a_kept_list_goes_out_again_with_no_request(tmp_path):
    kept_entries = _kept_entries(tmp_path)
    with _open(tmp_path, Api(), Ledger(), Kept()) as reader:
        sent = reader.tournament_events_list(SCHEDULE)

    ledger, api, sleeps = Ledger(), Api(), []
    with _open(tmp_path, api, ledger, Kept({T: kept_entries}), sleeps) as reader:
        again = reader.tournament_events_list(SCHEDULE)
    assert again == sent
    assert api.requests == []
    assert ledger.calls == []
    assert sleeps == []


def test_FTLAPI_KEPT_03_the_kept_list_serves_each_operation_of_the_event(tmp_path):
    """The hints of the content read the fields gender, weapon and age, and
    event_identity the field weapon: each from the kept list. Get Tournament by
    ID goes out, and the two requests for the content of one entry."""
    tournament = {
        "name": "Invented Veterans Cup",
        "city": "Sampletown",
        "country": "POL",
        "start": "2026-11-14",
        "end": "2026-11-15",
    }
    api = Api({**_bodies(), f"/v2/tournaments/{T}": tournament})
    with _open(tmp_path, api, Ledger(), Kept({T: _kept_entries(tmp_path)})) as reader:
        reader.tournament_events_list(SCHEDULE)
        hints = reader.content(U_V2)["hints"]
        identity = reader.event_identity(SCHEDULE)
    assert hints == {"gender": "Mens", "weapon": "Epee", "age": "Vet-50"}
    assert api.paths == [
        f"/v2/events/{U_V2}/fencers",
        f"/v2/events/{U_V2}/results",
        f"/v2/tournaments/{T}",
    ]
    assert identity.dates == frozenset({date(2026, 11, 14), date(2026, 11, 15)})
    assert identity.weapons == frozenset({"EPEE", "FOIL", "SABRE"})


def test_FTLAPI_KEPT_04_two_reads_of_one_run_send_one_request(tmp_path):
    """listings() reads the entries again at each call; in 15 minutes the kept
    list answers the second call."""
    api, kept = Api(), Kept()
    with _open(tmp_path, api, Ledger(), kept) as reader:
        first = reader.tournament_events_list(SCHEDULE)
        second = reader.tournament_events_list(SCHEDULE)
    assert first == second
    assert api.paths == [f"/v2/tournaments/{T}/events"]
    assert len(kept.puts) == 1


def test_FTLAPI_KEPT_05_a_refused_read_keeps_nothing(tmp_path):
    from python.scrapers import ftl_api

    api, kept = Api({f"/v2/tournaments/{T}/events": (500, {"message": "x"})}), Kept()
    with (
        _open(tmp_path, api, Ledger(), kept) as reader,
        pytest.raises(ftl_api.FtlApiError, match="HTTP 500"),
    ):
        reader.tournament_events_list(SCHEDULE)
    assert kept.puts == []


def test_FTLAPI_KEPT_06_the_fencers_and_the_results_are_never_kept(tmp_path):
    api, kept = Api(), Kept()
    with _open(tmp_path, api, Ledger(), kept) as reader:
        reader.tournament_events_list(SCHEDULE)
        reader.results(U_V2)
        reader.results(U_W3)
    assert kept.gets == [(T, 900)]
    assert [tid for tid, _ in kept.puts] == [T]
    assert len(api.requests) == 5


def test_FTLAPI_KEPT_07_the_reader_holds_the_15_minutes():
    """Their document: a minimum of 15 minutes between two requests for the
    Tournament Events List of one event. The code names the age; CERT's clock
    decides it, so CI and LOCAL agree."""
    from python.scrapers import ftl_api

    assert ftl_api.KEPT_SECONDS == 15 * 60
    assert set(ftl_api.KEPT_FIELDS) == KEPT_FIELDS


def test_FTLAPI_KEPT_08_the_database_function_accepts_the_fields_of_the_reader():
    """FTLAPI.KEPT.08 (ADR-121 §4, amendment of 17 Dec 2026; fix plan
    kept-events-list-accepts-age-and-size, F2a). The reader and the database
    function that keeps the list have the same list of fields. ADR-130 release 1
    gave the reader the fields age and size, the function accepted six fields,
    and the first ingest after the release stopped (Łomianki, 17 Dec 2026).

    The list of the function comes from the newest migration that defines it."""
    from python.scrapers import ftl_api

    migrations = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    head = "FUNCTION fn_ftl_events_list_put("
    newest = max(
        (m for m in migrations.glob("*.sql") if head in m.read_text(encoding="utf-8")),
        key=lambda m: m.name,
    )
    text = newest.read_text(encoding="utf-8")
    body = text[text.index(head) :]
    body = body[: body.index("$$;")]
    allowed = re.search(r"k\.field NOT IN \(([^)]*)\)", body)
    assert allowed, f"{newest.name}: the function has no list of fields"
    assert sorted(re.findall(r"'([a-z_]+)'", allowed.group(1))) == sorted(ftl_api.KEPT_FIELDS)
    # The error of a refused list names each field that the function accepts.
    refusal = re.search(r"RAISE EXCEPTION '(FTL_EVENTS_LIST:[^']*)'", body)
    assert refusal
    assert all(re.search(rf"\b{field}\b", refusal.group(1)) for field in ftl_api.KEPT_FIELDS)
