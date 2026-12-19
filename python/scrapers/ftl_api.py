"""The FTL_API reader: Fencing Time's Final Results API behind the reader contract.

The reader is a black box. It gives the internal schema that the old reader
gives from a page of FencingTimeLive, and no caller sees a name of the API:

    tournament_events_list(url)   the entries of one event, kept and skipped,
                                  as parse_event_schedule(html, with_skips=True)
    content(uuid)                 the content of one entry: each fencer with or
                                  without a place, the competitor count, and
                                  the fields gender, weapon and age as hints
    results(uuid)                 one ParsedTournament, as ftl.parse_json
    event_identity(url)           one SourceIdentity, as read_source_identity

What stays in this file: the base URL and the key (two secrets: the checkout's
.env on LOCAL, the secrets of GitHub Actions in a workflow), the paths of the
requests, the join of the fencers and the results by competitor_id, and the HTTP
statuses. An error of the reader names the request and its status. It never
holds the base URL, the key or a name of a fencer, because it reaches a log.

What an entry is. The reader gives no verdict. ADR-130 (17 Dec 2026): the
content of an entry decides what it is, and a field of the source is a hint.
The rule of 28 Nov 2026 ("gender = Mixed is the pool round") ended: an EVF
circuit event had that field wrong on 29 of 35 entries, and the rule skipped 17
entries with results. The content validation (python/pipeline/content_validation.py)
decides from `content(uuid)`. The fencers and the results of an entry are read
one time: `content` and `results` use the same two answers.

The case of a name. The API gives the surname in title case and the page gives
capital letters. The reader gives the name as the API gives it (the user, 28 Nov
2026: the two forms do not have to be identical). The matcher compares in small
letters.

The count and the kept list. Each request is drawn from the day's ledger on CERT
before it is sent (ADR-120 §1): ten at a draw, the rest given back when the client
closes, 1200 a day (Q5 A); the old reader keeps its own count and its cap of 120.
The Tournament Events List of one event goes out a maximum of one time in 15
minutes (the API document). The client keeps the last list of each event on CERT,
eight fields of each entry and no fencer, and in those 15 minutes it gives that list
again with no request (Q17 A, the user, 29 Nov 2026: "A, keep it"). The reader
never waits (Q2 B). The clock of CERT decides the age, so CI and LOCAL agree.

Plans: doc/plans/ftl-api-local-ingest-test-budapest-2026-11-28.html (signed
28 Nov 2026) and doc/plans/ftl-results-api-reader-2026-11-27.html (rev 8, signed
28 Nov 2026). Selected for one run by python/scrapers/ftl_source.py.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx

# One run (plan rev 8, 03.8), and the day of the FTL_API reader (Q5 A, ADR-120).
MAX_REQUESTS = 200
DAILY_REQUESTS = 1200
DRAW = 10
# Their document: a minimum of 15 minutes between two requests for the
# Tournament Events List of one event (Q17 A).
KEPT_SECONDS = 15 * 60
# The fields of an entry that the reader reads: master data, no fencer.
KEPT_FIELDS = ("event_id", "name", "gender", "finished", "date", "weapon", "age", "size")
# The fields that are hints for the content validation (ADR-130 §5).
HINT_FIELDS = ("gender", "weapon", "age")
PACE_SECONDS = 1.0
TIMEOUT_SECONDS = 30.0
USER_AGENT = "SPWS-ranklist/1.0 (Polish Veterans Fencing Association ranking)"
RESULTS_URL = "https://www.fencingtimelive.com/events/results/"
# The identity of an event gives each day from the start to the end only when
# the range is that of one event; a wrong range gives its two days only.
MAX_EVENT_DAYS = 21

KEY_NAME = "FTL_API_KEY"
BASE_NAME = "FTL_API_BASE"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_DROP = str.maketrans("", "", "\"'\r")
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_EVENTS_LIST_PATH = re.compile(r"/tournaments/([0-9A-Fa-f]{32})/events")


class Stop(Exception):
    """The client stops. No more request goes out."""


class FtlApiError(RuntimeError):
    """The FTL_API reader could not read. The message names the request and its
    status only."""


@dataclass(frozen=True)
class ApiGrant:
    """What a draw on the day's count of the FTL_API reader was granted."""

    requests: int
    used_requests: int
    cap_requests: int


class BudgetStop(Stop):
    """The day's cap of the FTL_API reader is reached: the request was not sent."""

    def __init__(self, grant: ApiGrant, kind: str):
        super().__init__(
            "the daily cap of the FTL_API reader is reached: "
            f"{grant.used_requests}/{grant.cap_requests} requests today; {kind} was not "
            "sent (ADR-120: the next day reads it)"
        )
        self.grant = grant


class FtlApiBudgetSpent(FtlApiError):
    """The day's cap of the FTL_API reader is reached: nothing more was sent."""


class ApiLedger(Protocol):
    """The day's count of the FTL_API reader (CERT: python/scrapers/ftl_ledger.py)."""

    def take(self, requests: int) -> ApiGrant: ...

    def give_back(self, requests: int) -> int: ...


class KeptLists(Protocol):
    """The last Tournament Events List of each event, younger than an age."""

    def get(self, tournament_id: str, max_age_seconds: int) -> list[dict[str, Any]] | None: ...

    def put(self, tournament_id: str, entries: list[dict[str, Any]]) -> None: ...


@dataclass
class Reply:
    """One response of the API: its status, its JSON body and its headers."""

    kind: str
    status: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    kept: bool = False

    @property
    def ok(self) -> bool:
        return self.status == 200

    def status_text(self) -> str:
        if self.kept:
            return "the kept response of the last 15 minutes (not sent)"
        return f"HTTP {self.status}" if self.status else f"no response ({self.error})"


class ApiClient:
    """GET requests to the Final Results API: at most `limit`, one second apart.

    The key goes in the header X-Api-Key (their document, page 1). A refusal of the
    first request stops the client, because then the key is wrong. No cookie of a
    response goes out with a later request.

    With a ledger, each request is drawn from the day's count before it is sent,
    and the requests drawn and not used go back when the client closes. With kept
    lists, a Tournament Events List of the last 15 minutes goes out again with no
    request, and each list that the API gives is kept."""

    def __init__(
        self,
        base: str,
        key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], object] = time.sleep,
        limit: int = MAX_REQUESTS,
        user_agent: str = USER_AGENT,
        ledger: ApiLedger | None = None,
        kept: KeptLists | None = None,
    ):
        self._ledger = ledger
        self._kept = kept
        self._allowance = 0
        self._client = httpx.Client(
            base_url=base,
            headers={"X-Api-Key": key, "User-Agent": user_agent, "Accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
            follow_redirects=False,
        )
        self._sleep = sleep
        self.limit = limit
        self.sent = 0

    def get(self, kind: str, path: str) -> Reply:
        listed = _events_list_id(path) if self._kept is not None else None
        if listed is not None and self._kept is not None:
            entries = self._kept.get(listed, KEPT_SECONDS)
            if entries is not None:
                return Reply(kind, 200, entries, kept=True)
        if self.sent >= self.limit:
            raise Stop(f"the limit of {self.limit} requests: nothing more was sent")
        self._draw(kind)
        if self.sent:
            self._sleep(PACE_SECONDS)
        self.sent += 1
        try:
            resp = self._client.get(path)
        except httpx.HTTPError as e:
            return Reply(kind, 0, error=type(e).__name__)
        finally:
            self._client.cookies.clear()
        if self.sent == 1 and resp.status_code in (401, 403):
            raise Stop(
                f"the first request was refused (HTTP {resp.status_code}): check the value "
                "of FTL_API_KEY. 1 request went out"
            )
        try:
            body = resp.json()
        except ValueError:
            body = None
        reply = Reply(kind, resp.status_code, body, dict(resp.headers))
        if listed is not None and self._kept is not None and reply.ok:
            self._kept.put(listed, kept_entries(body))
        return reply

    def _draw(self, kind: str) -> None:
        """One request from the day's count; a new draw when the last is used."""
        if self._ledger is None:
            return
        if self._allowance == 0:
            grant = self._ledger.take(DRAW)
            if grant.requests == 0:
                raise BudgetStop(grant, kind)
            self._allowance = grant.requests
        self._allowance -= 1

    def close(self) -> None:
        try:
            if self._ledger is not None and self._allowance:
                self._ledger.give_back(self._allowance)
                self._allowance = 0
        finally:
            self._client.close()


def _events_list_id(path: str) -> str | None:
    """The ID of the event of a request for its Tournament Events List, or None."""
    m = _EVENTS_LIST_PATH.fullmatch(path)
    return m.group(1).upper() if m else None


def kept_entries(body: Any) -> list[dict[str, Any]]:
    """The entries of a Tournament Events List with the fields that the reader
    reads (KEPT_FIELDS): master data, no fencer."""
    return [{k: e[k] for k in KEPT_FIELDS if k in e} for e in items(body)]


def entries(kind: str, body: Any) -> list[dict[str, Any]]:
    """The entries of an answer of the reader: a list, or an object with a list
    (an empty list too). An answer of any other form is an error that names the
    request only, never the body (R2 of the ingest report of 5 Dec 2026). An
    empty list is "nothing is final yet" (ADR-124, D3 A), so the reader must not
    read an unknown form as one."""
    if isinstance(body, list):
        return [x for x in body if isinstance(x, dict)]
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list) and all(isinstance(x, dict) for x in value):
                return value
    raise FtlApiError(f"{kind}: the answer has an unknown form; nothing was read")


def items(body: Any) -> list[dict[str, Any]]:
    """The entries of a response: the list itself, or the first list in an object.
    The check tool reads each answer with it; the reader uses `entries`."""
    if isinstance(body, list):
        return [x for x in body if isinstance(x, dict)]
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
                return value
    return []


def _from_file(env_file: Path, name: str) -> str:
    """The first ``NAME=`` entry's value, without quotation marks or carriage
    returns, as python/supabase_token.py reads its entry; "" when there is none."""
    try:
        lines = env_file.read_bytes().decode("utf-8", "replace").split("\n")
    except OSError:
        return ""
    prefix = f"{name}="
    for line in lines:
        if line.startswith(prefix):
            return line.removeprefix(prefix).translate(_DROP).strip()
    return ""


def api_settings(
    env: Mapping[str, str] | None = None, env_file: Path | None = None
) -> tuple[str, str]:
    """(base URL, key). The checkout's .env wins over the environment, as for the
    Supabase token; a workflow has no .env and gives the two secrets as
    environment variables. FTL_API_ENV_FILE names a different file (the tests
    name one that does not exist)."""
    env = os.environ if env is None else env
    path = env_file or Path(env.get("FTL_API_ENV_FILE") or ENV_FILE)
    base = _from_file(path, BASE_NAME) or (env.get(BASE_NAME) or "").strip()
    key = _from_file(path, KEY_NAME) or (env.get(KEY_NAME) or "").strip()
    return base.rstrip("/"), key


def _day(value: Any) -> str | None:
    """The ISO day of an entry's date, or None."""
    text = str(value or "")[:10]
    return text if _ISO_DAY.fullmatch(text) else None


def _fencer_name(fencer: Mapping[str, Any]) -> str:
    """The name of a fencer of the API: the surname, then the first name."""
    return " ".join(
        part
        for part in (
            str(fencer.get("last_name") or "").strip(),
            str(fencer.get("first_name") or "").strip(),
        )
        if part
    )


class FtlApiReader:
    """The operations of the reader contract, from the Final Results API."""

    # The API gives a tournament only once it is final, about 13 hours after
    # its final (measured 6 Dec 2026; ADR-124): an empty list is "nothing is
    # final yet", not a wrong link.
    final_only = True

    def __init__(self, client: ApiClient):
        self._client = client
        self._entries: dict[str, dict[str, Any]] = {}
        self._tid: str | None = None
        # The fencers and the results of each entry that this run read.
        self._raw: dict[str, list[dict[str, Any]]] = {}
        # FR-196 (D1 A): the fencers of each entry with no result row.
        self._no_result: dict[str, list[dict[str, Any]]] = {}

    def __enter__(self) -> FtlApiReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    @property
    def sent(self) -> int:
        """The count of the requests of this run."""
        return self._client.sent

    def _reply(self, kind: str, path: str) -> Reply:
        try:
            reply = self._client.get(kind, path)
        except BudgetStop as e:
            raise FtlApiBudgetSpent(str(e)) from None
        except Stop as e:
            raise FtlApiError(f"{kind}: {e}") from None
        if not reply.ok:
            raise FtlApiError(f"{kind}: {reply.status_text()}")
        return reply

    def _get(self, kind: str, path: str) -> list[dict[str, Any]]:
        return entries(kind, self._reply(kind, path).body)

    @staticmethod
    def _tournament_id(url: str) -> str:
        from python.scrapers.ftl import extract_ftl_uuid

        tid = extract_ftl_uuid(url)
        if tid is None:
            raise ValueError(f"{url!r} has no FencingTimeLive ID: nothing was sent")
        return tid

    def _tournament_entries(self, tid: str) -> dict[str, dict[str, Any]]:
        """The entries of the Tournament Events List of one event. A run reads
        them one time: a second operation on the same event uses them again."""
        if self._tid != tid:
            entries = self._get("Get Tournament Events", f"/tournaments/{tid}/events")
            self._entries = {str(e.get("event_id") or "").strip(): e for e in entries}
            self._tid = tid
        return self._entries

    def listings(self, url: str) -> list[dict]:
        """Each entry of the Tournament Events List of one event, before the
        skip rules, in the sequence of the source: {uuid, name, finished, day}.
        Each call reads the entries again."""
        self._tid = None
        self._tournament_entries(self._tournament_id(url))
        return [
            {
                "uuid": uuid,
                "name": str(e.get("name") or "").strip(),
                "finished": e.get("finished") is True,
                "day": _day(e.get("date")),
            }
            for uuid, e in self._entries.items()
        ]

    def tournament_events_list(self, url: str) -> tuple[list[dict], list[dict]]:
        """The entries of one event, (kept, skipped), by the skip rules of the
        page parser (classify_schedule)."""
        from python.tools.scrape_ftl_event_urls import classify_schedule

        return classify_schedule(self.listings(url))

    # The three page-only functions (plan ftl-results-api-reader-2026-11-27
    # rev 8, 03.2). The API has no page, so they send nothing.

    def results_page(self, url: str) -> tuple[int, str] | None:
        """P1, the check that a results page opens: not checked."""
        return None

    def results_page_metadata(self, url: str) -> dict | None:
        """P2, the date on one results page: no date."""
        return None

    def page_client(self) -> Any:
        """P3, the pages of team matches: the run stops."""
        raise FtlApiError(
            "the pages of FencingTimeLive (team matches) are page-only: the FTL_API "
            "reader reads no page; nothing was sent"
        )

    def _rows(self, uuid: str) -> list[dict[str, Any]]:
        """The rows of one entry, read one time: each result with the name and
        the country of its fencer, in the sequence of the results."""
        if uuid in self._raw:
            return self._raw[uuid]
        fencers = self._get("Get Event Fencers", f"/events/{uuid}/fencers")
        results = self._get("Get Event Results", f"/events/{uuid}/results")
        by_id = {f.get("competitor_id"): f for f in fencers}
        # FR-196 (D1 A): the fencers of the source with no result row.
        with_result = {r.get("competitor_id") for r in results}
        self._no_result[uuid] = [
            {"name": _fencer_name(f), "country": f.get("country"), "status": f.get("status")}
            for f in fencers
            if f.get("competitor_id") not in with_result
        ]
        rows = []
        for r in results:
            fencer = by_id.get(r.get("competitor_id"))
            if fencer is None:
                raise FtlApiError(
                    f"Get Event Results: a result of the entry {uuid} has no fencer "
                    "in Get Event Fencers; nothing was written"
                )
            name = _fencer_name(fencer)
            rows.append(
                {
                    "id": r.get("competitor_id"),
                    "name": name,
                    "place": r.get("place"),
                    "country": fencer.get("country"),
                    "excluded": r.get("excluded"),
                }
            )
        self._raw[uuid] = rows
        return rows

    def content(self, uuid: str) -> dict[str, Any]:
        """The content of one entry for the content validation (ADR-130 §2):
        each fencer that is not excluded, with or without a place, the
        competitor count of the entry (the field size) and the fields gender,
        weapon and age as hints. Two requests, the same two that `results`
        uses."""
        from python.scrapers import ftl

        entry = self._entries.get(uuid) or {}
        rows = []
        excluded = []
        for r in self._rows(uuid):
            name, mark = ftl._split_name_and_marker(str(r.get("name") or ""))
            text = str(r.get("place") or "").strip()
            row = {
                "name": name,
                "place": ftl._parse_place(text),
                "place_text": text,
                "country": r.get("country") or None,
                "age_mark": mark,
            }
            # FR-196: an excluded row is no content, but the participation list
            # names it (rule 6, point P1).
            (excluded if r.get("excluded") else rows).append(row)
        no_result = []
        for f in self._no_result.get(uuid, []):
            name, mark = ftl._split_name_and_marker(str(f.get("name") or ""))
            no_result.append(
                {
                    "name": name,
                    "place_text": str(f.get("status") or ""),
                    "country": f.get("country") or None,
                    "age_mark": mark,
                }
            )
        size = entry.get("size")
        return {
            "rows": rows,
            "excluded_rows": excluded,
            "no_result_rows": no_result,
            "competitors": size if isinstance(size, int) and not isinstance(size, bool) else None,
            # The API leaves an empty field out: an absent field is an empty hint.
            "hints": {k: entry.get(k) for k in HINT_FIELDS},
        }

    def results(self, uuid: str):
        """The results of one entry as a ParsedTournament. The existing parser
        owns the rules: a place with a "T", a row with no place, an excluded
        fencer, the age marker."""
        from python.scrapers import ftl

        return ftl.parse_json(self._rows(uuid), source_url=f"{RESULTS_URL}{uuid}")

    def event_identity(self, url: str):
        """What the API says about one event, as the SourceIdentity that the
        page gives (python/pipeline/source_identity.py): the name, the place,
        the days and the weapons. Get Tournament by ID gives the name, the city,
        the state, the country, the venue, the start and the end (their
        document, page 4); the entries of the Tournament Events List give the
        weapons. The identity check compares them with the Event database
        table, as it compares the page."""
        from python.pipeline.source_identity import SourceIdentity
        from python.pipeline.weapon_words import find_weapons

        tid = self._tournament_id(url)
        body = self._reply("Get Tournament by ID", f"/tournaments/{tid}").body
        body = body if isinstance(body, dict) else {}
        entries = self._tournament_entries(tid).values()
        name = str(body.get("name") or "").strip()
        place = [str(body.get(k) or "").strip() for k in ("city", "state", "country", "venue")]
        words = " ".join(f"{e.get('weapon') or ''} {e.get('name') or ''}" for e in entries)
        return SourceIdentity(
            url=url,
            title=name,
            text=" ".join(part for part in (name, *place) if part),
            dates=frozenset(_event_days(body.get("start"), body.get("end"))),
            weapons=frozenset(find_weapons(words)),
        )


def _event_days(start: Any, end: Any) -> set[date]:
    """Each day from the start to the end, when the two agree as the days of
    one event; else only the days that the API gives."""
    first, last = (_as_date(_day(v)) for v in (start, end))
    days = {d for d in (first, last) if d is not None}
    if first is not None and last is not None and 0 <= (last - first).days <= MAX_EVENT_DAYS:
        days |= {first + timedelta(days=n) for n in range((last - first).days + 1)}
    return days


def _as_date(day: str | None) -> date | None:
    return date.fromisoformat(day) if day else None


def open_api_reader(
    env: Mapping[str, str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], object] = time.sleep,
    stores: tuple[ApiLedger, KeptLists] | None = None,
) -> FtlApiReader:
    """The FTL_API reader of one run, with the day's count and the kept lists of
    CERT (`stores` names others: the tests). With no key or no base URL, or with
    no ledger, it opens nothing and sends nothing."""
    base, key = api_settings(env)
    if not (base and key):
        raise FtlApiError(
            f"{KEY_NAME} or {BASE_NAME} is absent (the checkout's .env on LOCAL, the "
            "secrets of GitHub Actions in a workflow): nothing was sent"
        )
    if stores is None:
        from python.scrapers.ftl_ledger import cert_api_stores

        stores = cert_api_stores()
    ledger, kept = stores
    return FtlApiReader(
        ApiClient(base, key, transport=transport, sleep=sleep, ledger=ledger, kept=kept)
    )
