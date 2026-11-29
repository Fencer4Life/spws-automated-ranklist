"""FTLCHK.01–14 — the API test of Fencing Time's Final Results API (plan rev 7 §10).

`python/tools/ftl_api_check.py` sends at most 20 real requests, one time, to check
each assumption of the FTL_API reader before any product code uses the API. These
tests send no request: every response is saved in this file, and each name in a
saved response is an invented name. The workflow log is public, so the tests also
prove that the report holds no fencer name, no key and no base URL.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from python.pipeline.promotion.run_record import listing_sha256, schedule_sha256
from python.scrapers.ftl import parse_json
from python.tools import ftl_api_check as chk

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ftl-api-check.yml"

KEY = "test-key-0f1e2d3c4b5a"
BASE = "https://api.example.test/v2"
ENV = {"FTL_API_KEY": KEY, "FTL_API_BASE": BASE}

# The four events of the API test (plan rev 7 §10, instructions page Part C).
FULL, ONE, SHARED, LIST = "PPW1-2026-2027", "PPS1f-2026-2027", "MSW-2026-2027", "PEW1e-2023-2024"
ROLES = chk.Roles(full=FULL, one=ONE, shared=SHARED, list_only=LIST)

T_FULL, T_ONE, T_SHARED, T_LIST = ("A1" * 16, "B2" * 16, "C3" * 16, "D4" * 16)
U_SINGLE, U_JOINT, U_POOL, U_TEAM = ("1A" * 16, "22" * 16, "33" * 16, "44" * 16)
U_ONE, U_JUNIOR, U_SHARED, U_TEAM2 = ("55" * 16, "66" * 16, "77" * 16, "88" * 16)

POOL_REASON = "qualification / eliminations pool (pools-only — no DE)"
TEAM_REASON = "team event (not an individual result)"
JUNIOR_REASON = "junior / age-restricted (non-veteran)"

# Invented fencers: (competitor_id, last_name, first_name, country, place).
SINGLE = [
    ("c" * 31 + "1", "PRZYKŁADOWY", "Jan", "POL", "1"),
    ("c" * 31 + "2", "TESTOWY", "Adam", "POL", "2"),
    ("c" * 31 + "3", "WZORCOWY", "Piotr", "POL", "3"),
]
JOINT = [
    ("d" * 31 + "1", "NIEZNANY 1", "Karol", "POL", "1"),
    ("d" * 31 + "2", "ZMYŚLONY 0", "Tomasz", "POL", "2"),
    ("d" * 31 + "3", "FIKCYJNY 2", "Marek", "POL", "3"),
]
POOL = [
    ("e" * 31 + "1", "PRZYKŁADOWY", "Jan", "POL", "1"),
    ("e" * 31 + "2", "TESTOWY", "Adam", "POL", "2"),
]
ONE_ROWS = [
    ("f" * 31 + "1", "PRZYKŁADOWA", "Anna", "POL", "1"),
    ("f" * 31 + "2", "TESTOWA", "Ewa", "POL", "2"),
]
SHARED_ROWS = [
    ("a" * 31 + "1", "EXEMPLAR", "John", "GBR", "1"),
    ("a" * 31 + "2", "MUSTER", "Hans", "GER", "2"),
    ("a" * 31 + "3", "EXEMPLE", "Jean", "FRA", "3T"),
    ("a" * 31 + "4", "ESEMPIO", "Marco", "ITA", "3T"),
]
FENCER_NAMES = [
    part for rows in (SINGLE, JOINT, POOL, ONE_ROWS, SHARED_ROWS) for r in rows for part in r[1:3]
]


# ----------------------------------------------------------------- saved data


def _api_fencers(rows: list[tuple[str, str, str, str, str]]) -> list[dict[str, Any]]:
    return [
        {"competitor_id": c, "last_name": last, "first_name": first, "country": cc}
        for c, last, first, cc, _ in rows
    ]


def _api_results(rows: list[tuple[str, str, str, str, str]]) -> list[dict[str, Any]]:
    return [{"competitor_id": c, "place": place} for c, _, _, _, place in rows]


def _page_rows(rows: list[tuple[str, str, str, str, str]]) -> list[dict[str, Any]]:
    """The rows of the results page, as the old reader read them."""
    return [
        {"id": c, "name": f"{last} {first}", "place": place, "country": cc}
        for c, last, first, cc, place in rows
    ]


def _round(
    name: str, uuid: str, rows: list[tuple[str, str, str, str, str]], categories: list[str]
) -> dict[str, Any]:
    """One kept listing of a stored CERT run (run_record.ListingLog.add_round)."""
    parsed = parse_json(_page_rows(rows)).results
    return {
        "name": name,
        "uuid": uuid,
        "url": f"https://www.fencingtimelive.com/events/results/{uuid}",
        "sha256": listing_sha256(name, uuid, True, parsed),
        "count": len(parsed),
        "has_de": True,
        "status": "committed",
        "rows": [[r.place, r.fencer_name] for r in parsed],
        "outcome": {"skipped": False, "tournaments": [{"category": c, "n": 3} for c in categories]},
    }


def _stored(
    kept: list[dict[str, Any]], skipped: list[tuple[str, str, str]], last_day: str
) -> dict[str, Any]:
    """The jsonb_listings of a stored CERT run: its Tournament Events List and listings."""
    return {
        "schedule": {
            "sha256": schedule_sha256(
                [{"uuid": k["uuid"], "name": k["name"]} for k in kept],
                [{"uuid": u, "name": n, "reason": r} for u, n, r in skipped],
            ),
            "kept": len(kept),
            "skipped": [{"name": n, "reason": r} for _, n, r in skipped],
            "last_day": last_day,
        },
        "rounds": kept,
    }


def _entry(uuid: str, name: str, day: str, *, team: bool = False) -> dict[str, Any]:
    return {
        "event_id": uuid,
        "name": name,
        "weapon": "Epee",
        "gender": "Mens",
        "date": day,
        "size": 3,
        "started": True,
        "finished": True,
        "is_team": team,
    }


SINGLE_NAME, JOINT_NAME = "Szpada Mężczyzn V2", "Floret Mężczyzn V2, V1, V0"
POOL_NAME = "Szpada kobiet i mężczyzn - eliminacje grupowe"
ONE_NAME, JUNIOR_NAME = "Floret Kobiet", "Junior Młodszy 2011-12 Floret Chłopców"
SHARED_NAME, TEAM_NAME = "Vet-60    Men's Épée", "Vet 40-59   Team Men's Épée"


def _cert() -> FakeCert:
    return FakeCert(
        events={
            FULL: _event(FULL, "SPWS", T_FULL, "2026-09-26", "2026-09-27"),
            ONE: _event(ONE, "PZSz", T_ONE, "2026-10-24", "2026-10-24"),
            SHARED: _event(SHARED, "FIE", T_SHARED, "2026-10-09", "2026-10-17"),
            LIST: _event(LIST, "EVF", T_LIST, "2023-01-07", "2023-01-08"),
        },
        runs={
            FULL: _stored(
                [
                    _round(SINGLE_NAME, U_SINGLE, SINGLE, ["V2"]),
                    _round(JOINT_NAME, U_JOINT, JOINT, ["V0", "V1", "V2"]),
                ],
                [(U_POOL, POOL_NAME, POOL_REASON)],
                "2026-09-27",
            ),
            ONE: _stored(
                [_round(ONE_NAME, U_ONE, ONE_ROWS, ["V0"])],
                [(U_JUNIOR, JUNIOR_NAME, JUNIOR_REASON)],
                "2026-10-24",
            ),
            SHARED: _stored(
                [_round(SHARED_NAME, U_SHARED, SHARED_ROWS, ["V3"])],
                [(U_TEAM2, TEAM_NAME, TEAM_REASON)],
                "2026-10-12",
            ),
        },
    )


def _event(code: str, organizer: str, tid: str, start: str, end: str) -> dict[str, Any]:
    return {
        "txt_code": code,
        "organizer": organizer,
        "txt_name": f"Name of {code}",
        "txt_location": "Warszawa",
        "txt_country": "POL",
        "dt_start": start,
        "dt_end": end,
        "url_event": f"https://www.fencingtimelive.com/tournaments/eventSchedule/{tid}",
    }


def _responses() -> dict[str, Any]:
    """Each path of the API test, and the saved body that the fake API gives."""
    return {
        f"/v2/tournaments/{T_FULL}/events": [
            _entry(U_SINGLE, SINGLE_NAME, "2026-09-26"),
            _entry(U_JOINT, JOINT_NAME, "2026-09-27"),
            _entry(U_POOL, POOL_NAME, "2026-09-26"),
        ],
        f"/v2/tournaments/{T_FULL}": {
            "name": f"Name of {FULL}",
            "city": "Warszawa",
            "country": "POL",
            "start": "2026-09-26",
            "end": "2026-09-27",
        },
        f"/v2/events/{U_SINGLE}/fencers": _api_fencers(SINGLE),
        f"/v2/events/{U_SINGLE}/results": _api_results(SINGLE),
        f"/v2/events/{U_JOINT}/fencers": _api_fencers(JOINT),
        f"/v2/events/{U_JOINT}/results": _api_results(JOINT),
        f"/v2/events/{U_POOL}/fencers": _api_fencers(POOL),
        f"/v2/events/{U_POOL}/results": _api_results(POOL),
        f"/v2/tournaments/{T_ONE}/events": [
            _entry(U_ONE, ONE_NAME, "2026-10-24"),
            _entry(U_JUNIOR, JUNIOR_NAME, "2026-10-24"),
        ],
        f"/v2/events/{U_ONE}/fencers": _api_fencers(ONE_ROWS),
        f"/v2/events/{U_ONE}/results": _api_results(ONE_ROWS),
        f"/v2/tournaments/{T_SHARED}/events": [
            _entry(U_SHARED, SHARED_NAME, "2026-10-12"),
            _entry(U_TEAM2, TEAM_NAME, "2026-10-16", team=True),
        ],
        f"/v2/events/{U_SHARED}/fencers": _api_fencers(SHARED_ROWS),
        f"/v2/events/{U_SHARED}/results": _api_results(SHARED_ROWS),
        f"/v2/tournaments/{T_LIST}/events": [_entry("99" * 16, "Epee Men 50", "2023-01-07")],
    }


EXPECTED_PATHS = [
    f"/v2/tournaments/{T_FULL}/events",
    f"/v2/tournaments/{T_FULL}",
    f"/v2/events/{U_SINGLE}/fencers",
    f"/v2/events/{U_SINGLE}/results",
    f"/v2/events/{U_JOINT}/fencers",
    f"/v2/events/{U_JOINT}/results",
    f"/v2/events/{U_POOL}/fencers",
    f"/v2/events/{U_POOL}/results",
    f"/v2/events/{U_SINGLE}/results",
    f"/v2/tournaments/{T_ONE}/events",
    f"/v2/events/{U_ONE}/fencers",
    f"/v2/events/{U_ONE}/results",
    f"/v2/tournaments/{T_SHARED}/events",
    f"/v2/events/{U_SHARED}/fencers",
    f"/v2/events/{U_SHARED}/results",
    f"/v2/tournaments/{T_LIST}/events",
]


class FakeCert:
    """The two reads of CERT that the tool makes, from saved rows."""

    def __init__(self, events: dict[str, Any], runs: dict[str, Any]):
        self.events, self.runs, self.reads = events, runs, 0

    def event(self, code: str) -> dict[str, Any] | None:
        self.reads += 1
        return self.events.get(code)

    def stored_run(self, code: str) -> dict[str, Any] | None:
        self.reads += 1
        return self.runs.get(code)


class FakeApi:
    """A fake Final Results API: it records each request and gives the saved body."""

    def __init__(self, bodies: dict[str, Any], status: Callable[[str], int] | None = None):
        self.bodies, self.status = bodies, status or (lambda _path: 200)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        code = self.status(path)
        if code != 200:
            return httpx.Response(code, json={"message": "Forbidden"})
        if path not in self.bodies:
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(200, json=self.bodies[path], headers={"X-RateLimit-Remaining": "99"})

    @property
    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


from python.tests.test_ftl_api_ledger_and_kept_list import Kept, Ledger  # noqa: E402


def _client(api: FakeApi, sleeps: list[float] | None = None, limit: int = 20) -> chk.ApiClient:
    record = sleeps if sleeps is not None else []
    return chk.ApiClient(
        BASE, KEY, transport=httpx.MockTransport(api), sleep=record.append, limit=limit
    )


def _run(api: FakeApi, cert: FakeCert | None = None) -> tuple[chk.Report, list[str]]:
    lines: list[str] = []
    report = chk.Report(out=lines.append, hide=(KEY, BASE))
    chk.run(ROLES, cert or _cert(), _client(api), report)
    return report, lines


def _verdicts(report: chk.Report, assumption: str, code: str) -> list[str]:
    return [f.verdict for f in report.findings if f.assumption == assumption and f.code == code]


# ----------------------------------------------------------------- the tests


def test_FTLCHK_01_with_no_key_or_no_base_url_the_tool_sends_nothing(capsys):
    """FTLCHK.01: an empty secret stops the tool before CERT and before the API."""
    for env in ({"FTL_API_BASE": BASE}, {"FTL_API_KEY": KEY}, {}):
        api, cert = FakeApi(_responses()), _cert()
        code = chk.main(
            ["--full", FULL, "--one", ONE, "--shared", SHARED, "--list", LIST],
            env=env,
            cert=cert,
            transport=httpx.MockTransport(api),
            sleep=lambda _s: None,
        )
        assert code == 1
        assert api.requests == [] and cert.reads == 0
    assert "nothing was sent" in capsys.readouterr().out


def test_FTLCHK_02_each_request_is_a_get_with_the_key_and_the_client_name():
    """FTLCHK.02: X-Api-Key carries the key (their document, page 1); the client says who reads."""
    api = FakeApi(_responses())
    _run(api)
    assert api.requests
    for request in api.requests:
        assert request.method == "GET"
        assert request.url.host == "api.example.test"
        assert request.url.path.startswith("/v2/")
        assert request.headers["X-Api-Key"] == KEY
        assert request.headers["User-Agent"] == chk.USER_AGENT
    assert "SPWS-ranklist" in chk.USER_AGENT


def test_FTLCHK_03_the_client_sends_at_most_20_requests_one_second_apart():
    """FTLCHK.03: the 21st request is refused before it goes out; no wait before the first."""
    api, sleeps = FakeApi(_responses()), []
    client = _client(api, sleeps)
    path = f"/tournaments/{T_LIST}/events"
    for _ in range(chk.MAX_REQUESTS):
        client.get("list", path)
    with pytest.raises(chk.Stop, match="20 requests"):
        client.get("list", path)
    assert chk.MAX_REQUESTS == 20
    assert len(api.requests) == 20 and client.sent == 20
    assert sleeps == [chk.PACE_SECONDS] * 19 and chk.PACE_SECONDS == 1.0


def test_FTLCHK_04_a_refused_first_request_stops_the_test():
    """FTLCHK.04: HTTP 403 on the first request means the key; one request went out.
    A 403 later (a date outside the allowed range, A14) is a finding, not a stop."""
    api = FakeApi(_responses(), status=lambda _p: 403)
    lines: list[str] = []
    report = chk.Report(out=lines.append, hide=(KEY, BASE))
    with pytest.raises(chk.Stop, match="FTL_API_KEY"):
        chk.run(ROLES, _cert(), _client(api), report)
    assert len(api.requests) == 1

    later = FakeApi(_responses(), status=lambda p: 403 if T_LIST in p else 200)
    report, _ = _run(later)
    assert _verdicts(report, "A14", LIST) == ["no"]
    assert len(later.requests) == 16


def test_FTLCHK_05_the_entries_come_from_the_stored_run_by_rule():
    """FTLCHK.05: one category, the most categories, the pool-only skip, the first
    listing, and the first listing with a shared place."""
    runs = _cert().runs

    def name(selector: str, code: str) -> str | None:
        found = chk.pick(selector, runs[code])
        return None if found is None else found["name"]

    assert name("single", FULL) == SINGLE_NAME
    assert name("joint", FULL) == JOINT_NAME
    assert name("pool_only", FULL) == POOL_NAME
    assert name("first", ONE) == ONE_NAME
    assert name("shared_place", SHARED) == SHARED_NAME
    assert name("shared_place", FULL) is None


def test_FTLCHK_06_the_four_spws_events_take_16_requests_in_this_sequence():
    """FTLCHK.06: plan rev 7 §10 — 8 + 1, then 3, 3 and 1."""
    api = FakeApi(_responses())
    _run(api)
    assert api.paths == EXPECTED_PATHS


def test_FTLCHK_07_responses_equal_to_the_stored_run_give_equal_hashes():
    """FTLCHK.07: the API rows, converted to the rows of the page and parsed by the
    old reader's parse_json, give the hashes of the stored CERT run (A3, A7, A8)."""
    report, _ = _run(FakeApi(_responses()))
    assert _verdicts(report, "A1", FULL) == ["yes"]
    assert "equal" in _verdicts(report, "A3", FULL)
    assert _verdicts(report, "A8", FULL) == ["equal", "equal"]
    assert _verdicts(report, "A8", SHARED) == ["equal"]
    assert "equal" in _verdicts(report, "A7", FULL)
    assert _verdicts(report, "A10", FULL) == ["yes"]
    assert _verdicts(report, "A19", SHARED) == ["equal"]
    assert _verdicts(report, "A16", "-") == ["not tested"]
    a9 = [f for f in report.findings if f.assumption == "A9" and f.code == SHARED]
    assert a9 and "9A: 2" in a9[0].detail
    a11 = [f for f in report.findings if f.assumption == "A11" and f.code == FULL]
    assert a11 and "last_name: 3" in a11[0].detail


def test_FTLCHK_08_the_report_names_no_fencer_and_holds_no_key_and_no_base_url():
    """FTLCHK.08: the log of the workflow is public. A different name is printed
    only as its form: each letter is a or A, each digit is 9."""
    bodies = _responses()
    bodies[f"/v2/events/{U_SINGLE}/fencers"][0]["last_name"] = "PRZYKŁADOWA"
    report, lines = _run(FakeApi(bodies))
    text = "\n".join(lines)
    for leak in [*FENCER_NAMES, KEY, BASE, "api.example.test"]:
        assert leak not in text, leak
    assert _verdicts(report, "A8", FULL)[0] == "not equal"
    assert "AAAAAAAAAAA Aaa" in text


def test_FTLCHK_09_the_form_of_a_text():
    """FTLCHK.09: the form keeps the shape of a text and drops its letters."""
    assert chk.form("ŻÓŁĆ Ęła-9 x") == "AAAA Aaa-9 a"
    assert chk.form("3T") == "9A"
    assert chk.form("") == ""
    assert chk.describe_id("ab" * 16) == "32 characters, hex, lower case"
    assert chk.describe_id("XY-12") == "5 characters, upper case, with dashes"
    assert chk.describe_id("AB-12") == "5 characters, hex, upper case, with dashes"


def test_FTLCHK_10_an_unexpected_error_prints_its_type_and_frames_only(capsys):
    """FTLCHK.10: an error message can name a fencer; the public log keeps the frames."""

    class Broken(FakeCert):
        def event(self, code: str) -> dict[str, Any] | None:
            raise RuntimeError("PRZYKŁADOWA Anna, born 1972, broke the read")

    code = chk.main(
        ["--full", FULL, "--one", ONE, "--shared", SHARED, "--list", LIST],
        env=ENV,
        cert=Broken({}, {}),
        transport=httpx.MockTransport(FakeApi(_responses())),
        sleep=lambda _s: None,
        stores=(Ledger(), Kept()),
    )
    out = capsys.readouterr()
    text = out.out + out.err
    assert code == 1
    assert "RuntimeError" in text and 'test_ftl_api_check.py", line' in text
    for leak in ("PRZYKŁADOWA", "1972", "broke the read"):
        assert leak not in text, leak


def test_FTLCHK_11_cert_is_read_only_and_a_code_is_checked_before_the_sql():
    """FTLCHK.11: the tool writes no database; a code outside [A-Za-z0-9_-] is refused."""

    class Transport:
        read_only = True

        def __init__(self) -> None:
            self.sql: list[str] = []

        def fetch_json(self, sql: str) -> Any:
            self.sql.append(sql)
            return None

    transport = Transport()
    reader = chk.CertReader(transport)
    assert reader.event(FULL) is None and reader.stored_run(FULL) is None
    assert all(f"'{FULL}'" in sql for sql in transport.sql)
    with pytest.raises(ValueError):
        reader.event("PPW1'; DELETE FROM tbl_event; --")
    transport.read_only = False
    with pytest.raises(ValueError):
        chk.CertReader(transport)
    managed = chk.cert_reader(token="t")
    assert managed.transport.read_only is True
    assert "sdomfjncmfydlkygzpgw" in getattr(managed.transport, "endpoint", "")


def test_FTLCHK_12_a_dry_run_reads_cert_and_sends_nothing(capsys):
    """FTLCHK.12: --dry-run needs no key; it prints the planned requests of the stored runs."""
    api, cert = FakeApi(_responses()), _cert()
    code = chk.main(
        ["--full", FULL, "--one", ONE, "--shared", SHARED, "--list", LIST, "--dry-run"],
        env={},
        cert=cert,
        transport=httpx.MockTransport(api),
        sleep=lambda _s: None,
    )
    out = capsys.readouterr().out
    assert code == 0 and api.requests == [] and cert.reads > 0
    assert f"GET /tournaments/{T_FULL}/events" in out
    assert "16 requests planned" in out
    for leak in FENCER_NAMES:
        assert leak not in out, leak


def test_FTLCHK_13_the_workflow_starts_by_hand_and_holds_only_what_it_needs():
    """FTLCHK.13: no timer; the key and the base URL from the repository secrets;
    no secret of the old reader; each input reaches the script through env only."""
    text = WORKFLOW.read_text(encoding="utf-8")
    spec = yaml.safe_load(text)
    on = spec.get("on") or spec.get(True)
    assert set(on) == {"workflow_dispatch"}
    inputs = on["workflow_dispatch"]["inputs"]
    assert {k: v["default"] for k, v in inputs.items()} == {
        "full": FULL,
        "one": ONE,
        "shared": SHARED,
        "list": LIST,
    }
    assert spec["permissions"] == {"contents": "read"}
    (job,) = spec["jobs"].values()
    (check,) = [s for s in job["steps"] if "python.tools.ftl_api_check" in str(s.get("run", ""))]
    env = check["env"]
    assert env["FTL_API_KEY"] == "${{ secrets.FTL_API_KEY }}"
    assert env["FTL_API_BASE"] == "${{ secrets.FTL_API_BASE }}"
    assert env["SUPABASE_ACCESS_TOKEN"] == "${{ secrets.SUPABASE_ACCESS_TOKEN }}"
    for absent in ("FTL_USERNAME", "FTL_PASSWORD", "FTL_READS", "SERVICE_ROLE", "--body"):
        assert absent not in text, absent
    assert "${{ inputs." not in str(check["run"])
    assert 'if ! [[ "$EVENT_CODE" =~ ^[A-Za-z0-9_-]+$ ]]' in text


def test_FTLCHK_14_the_made_results_url_and_the_ids():
    """FTLCHK.14: A2 — the results URL made from event_id equals the stored URL, and
    the report says how an ID differs: exactly, or only by case and dashes."""
    bodies = _responses()
    bodies[f"/v2/tournaments/{T_FULL}/events"][0]["event_id"] = U_SINGLE.lower()
    report, lines = _run(FakeApi(bodies))
    a2 = [f for f in report.findings if f.assumption == "A2" and f.code == FULL]
    assert [f.verdict for f in a2] == ["equal after case and dashes", "equal"]
    assert f"https://www.fencingtimelive.com/events/results/{U_JOINT}" in "\n".join(lines)


def test_FTLCHK_15_the_api_test_draws_from_the_ledger_and_obeys_the_15_minutes(capsys):
    """FTLCHK.15 (plan ftl-results-api-reader rev 8, step 12, issue I98): each request
    of the API test is drawn from the day's ledger, and the Tournament Events List
    of an event that the reader read in the last 15 minutes is not sent again."""
    api, ledger = FakeApi(_responses()), Ledger()
    kept = Kept({T_FULL: [{"event_id": "1A" * 16, "name": "Vet-50 Mens Epee"}]})
    code = chk.main(
        ["--full", FULL, "--one", ONE, "--shared", SHARED, "--list", LIST],
        env=ENV,
        cert=_cert(),
        transport=httpx.MockTransport(api),
        sleep=lambda _s: None,
        stores=(ledger, kept),
    )
    out = capsys.readouterr().out
    assert code == 0
    assert f"/tournaments/{T_FULL}/events" not in "".join(api.paths)
    assert "the kept response of the last 15 minutes (not sent)" in out
    assert ledger.calls[0] == ("take", 10) and ledger.calls[-1][0] == "give_back"
    assert ledger.used == len(api.requests)


def test_FTLCHK_16_the_report_and_the_help_name_an_event_by_its_organizer():
    """FTLCHK.16 (plan ftl-results-api-reader, I73): an event is named by its
    organizer. The tool reads an event of each organizer, so its report and its
    help say "event", never "SPWS event" for each of them."""
    no_url = dict(_cert().events[FULL], url_event=None)
    report, _lines = _run(FakeApi(_responses()), FakeCert({FULL: no_url}, {}))
    skipped = {f.code: f.detail for f in report.findings if f.verdict == "skipped"}
    assert skipped[FULL] == "the event has no FencingTimeLive URL"
    assert skipped[ONE] == "no such event on CERT"
    assert "SPWS event" not in (chk.__doc__ or "")
    helps = {
        a.dest: a.help
        for a in chk._parser()._actions
        if a.dest in ("full", "one", "shared", "list")
    }
    assert helps == {
        "full": "an SPWS event with a stored run",
        "one": "one PZSz event with a stored run",
        "shared": "an event with a shared place",
        "list": "the oldest event with an FTL URL",
    }
