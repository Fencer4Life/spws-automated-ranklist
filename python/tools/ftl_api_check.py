"""The API test of Fencing Time's Final Results API (FTLCHK; plan rev 7, section 10).

Each fact about the Final Results API comes from its document. This tool checks
the facts one time, before any product code uses the API. It sends at most 20
real requests, compares each response with the stored CERT run of the same SPWS
event (tbl_ingest_run), and prints one report. It writes no database: CERT is
read through a read-only transaction.

The log of a workflow run is public. Thus the report holds no fencer name, no key
and no base URL. A text that differs is printed as its form: each letter becomes
"a" or "A", and each digit becomes "9". An unexpected error prints its type and
its frames, never its message, because a message can name a fencer.

Four roles, one SPWS event each (the workflow ftl-api-check.yml gives them):

* ``--full``: the Tournament Events List, Get Tournament by ID, the fencers and
  the results of three entries (one age category, the most age categories, the
  pool-only entry that the old reader skipped), and one second request for results.
* ``--one``: the Tournament Events List and the first listing (an organiser's reach).
* ``--shared``: the Tournament Events List and the first listing with a shared place.
* ``--list``: the Tournament Events List only (the oldest SPWS event, the date range).

Usage:
    python -m python.tools.ftl_api_check --full PPW1-2026-2027 --one PPS1f-2026-2027 \\
        --shared MSW-2026-2027 --list PEW1e-2023-2024 [--dry-run]

FTL_API_KEY and FTL_API_BASE come from the repository secrets; SUPABASE_ACCESS_TOKEN
reads CERT. ``--dry-run`` reads CERT and prints the planned requests: it needs no
key and sends nothing.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from python.pipeline.promotion.refresh import CERT_REF, ManagementTransport
from python.pipeline.promotion.run_record import listing_sha256, schedule_sha256
from python.scrapers.ftl import extract_ftl_uuid, parse_json
from python.supabase_token import supabase_access_token

MAX_REQUESTS = 20
PACE_SECONDS = 1.0
TIMEOUT_SECONDS = 30.0
USER_AGENT = (
    "SPWS-ranklist/1.0 (Polish Veterans Fencing Association ranking; Final Results API test)"
)
RESULTS_URL = "https://www.fencingtimelive.com/events/results/"
CODE = re.compile(r"^[A-Za-z0-9_-]+$")
QUOTA_HEADER = re.compile(r"(?i)limit|quota|remaining|reset|retry|usage")
PAGING_KEYS = frozenset({"next", "page", "pages", "cursor", "total", "offset", "limit", "has_more"})
POOL_ONLY = "pools-only"
TEAM = "team event"
NAME_FIELDS = ("last_name", "first_name", "middle_name", "suffix")
ENTRY_VALUES = (
    "age",
    "gender",
    "weapon",
    "level",
    "size",
    "started",
    "finished",
    "event_class",
    "is_team",
    "para_category",
)
ROLE_TARGETS: dict[str, tuple[str, ...]] = {
    "full": ("single", "joint", "pool_only"),
    "one": ("first",),
    "shared": ("shared_place",),
    "list": (),
}


class Stop(Exception):
    """The API test stops. No more request goes out."""


# ----------------------------------------------------------------- the forms


def form(text: str) -> str:
    """The shape of a text with no letter of it: each letter is a or A, each digit 9."""
    return "".join(
        "A" if c.isupper() else "a" if c.isalpha() else "9" if c.isdigit() else c for c in text
    )


def describe_id(text: str) -> str:
    """The form of an ID: its length, hex or not, its case, its dashes."""
    parts = [f"{len(text)} characters"]
    bare = text.replace("-", "")
    if bare and all(c in "0123456789abcdefABCDEF" for c in bare):
        parts.append("hex")
    letters = [c for c in text if c.isalpha()]
    if letters:
        if all(c.isupper() for c in letters):
            parts.append("upper case")
        elif all(c.islower() for c in letters):
            parts.append("lower case")
        else:
            parts.append("mixed case")
    if "-" in text:
        parts.append("with dashes")
    return ", ".join(parts)


def frames_only(e: BaseException) -> str:
    """An error as the public log shows it: its type and its frames, never its message."""
    frames = "\n".join(
        f'  File "{f.filename}", line {f.lineno}, in {f.name}'
        for f in traceback.extract_tb(e.__traceback__)
    )
    return f"Traceback (frames only; a message can name a fencer):\n{frames}\n{type(e).__name__}"


def _norm(uuid: Any) -> str:
    return str(uuid or "").replace("-", "").upper()


def _counts(counter: Counter[str]) -> str:
    return ", ".join(f"{k}: {v}" for k, v in sorted(counter.items())) or "none"


# ----------------------------------------------------------------- the API


@dataclass
class Reply:
    """One response of the API: its status, its JSON body and its headers."""

    kind: str
    status: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200

    def status_text(self) -> str:
        return f"HTTP {self.status}" if self.status else f"no response ({self.error})"


class ApiClient:
    """GET requests to the Final Results API: at most `limit`, one second apart.

    The key goes in the header X-Api-Key (their document, page 1). A refusal of the
    first request stops the test, because then the key is wrong."""

    def __init__(
        self,
        base: str,
        key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], object] = time.sleep,
        limit: int = MAX_REQUESTS,
    ):
        self._client = httpx.Client(
            base_url=base,
            headers={"X-Api-Key": key, "User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
            follow_redirects=False,
        )
        self._sleep = sleep
        self.limit = limit
        self.sent = 0

    def get(self, kind: str, path: str) -> Reply:
        if self.sent >= self.limit:
            raise Stop(f"the limit of {self.limit} requests: nothing more was sent")
        if self.sent:
            self._sleep(PACE_SECONDS)
        self.sent += 1
        try:
            resp = self._client.get(path)
        except httpx.HTTPError as e:
            return Reply(kind, 0, error=type(e).__name__)
        if self.sent == 1 and resp.status_code in (401, 403):
            raise Stop(
                f"the first request was refused (HTTP {resp.status_code}): check the value "
                "of FTL_API_KEY. 1 request went out"
            )
        try:
            body = resp.json()
        except ValueError:
            body = None
        return Reply(kind, resp.status_code, body, dict(resp.headers))

    def close(self) -> None:
        self._client.close()


def _items(body: Any) -> list[dict[str, Any]]:
    """The entries of a response: the list itself, or the first list in an object."""
    if isinstance(body, list):
        return [x for x in body if isinstance(x, dict)]
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
                return value
    return []


def _shape(body: Any) -> str:
    if isinstance(body, list):
        return "a JSON list"
    if isinstance(body, dict):
        return f"a JSON object with the keys {', '.join(sorted(body))}"
    return "no JSON body"


def _fields(items: Iterable[Mapping[str, Any]]) -> str:
    names = sorted({k for item in items for k in item})
    return ", ".join(names) or "none"


# ----------------------------------------------------------------- CERT


class Transport(Protocol):
    read_only: bool

    def fetch_json(self, sql: str) -> Any: ...


class Cert(Protocol):
    def event(self, code: str) -> dict[str, Any] | None: ...

    def stored_run(self, code: str) -> dict[str, Any] | None: ...


def _checked(code: str) -> str:
    if not CODE.match(code):
        raise ValueError("an event code holds only letters, digits, '-' and '_'")
    return code


class CertReader:
    """The two reads of CERT: the entry of the SPWS event and its last stored run."""

    def __init__(self, transport: Transport):
        if not transport.read_only:
            raise ValueError("the API test reads CERT through a read-only transport only")
        self.transport = transport

    def event(self, code: str) -> dict[str, Any] | None:
        return self.transport.fetch_json(
            "SELECT to_jsonb(x) AS j FROM (SELECT e.txt_code, o.txt_code AS organizer, "
            "e.txt_name, e.txt_location, e.txt_country, e.dt_start, e.dt_end, e.url_event "
            "FROM tbl_event e JOIN tbl_organizer o USING (id_organizer) "
            f"WHERE e.txt_code = '{_checked(code)}') x"
        )

    def stored_run(self, code: str) -> dict[str, Any] | None:
        return self.transport.fetch_json(
            "SELECT r.jsonb_listings AS j FROM tbl_ingest_run r "
            f"WHERE r.txt_event_code = '{_checked(code)}' AND r.txt_status = 'FINISHED' "
            "AND r.jsonb_listings ? 'schedule' "
            "ORDER BY r.ts_finished DESC NULLS LAST, r.id_ingest_run DESC LIMIT 1"
        )


def cert_reader(token: str | None = None) -> CertReader:
    """CERT through the Management API, read only (as ftl_ledger.cert_stores reads it)."""
    token = token or supabase_access_token()
    if not token:
        raise Stop("SUPABASE_ACCESS_TOKEN is not set, so CERT cannot be read: nothing was sent")
    return CertReader(ManagementTransport(CERT_REF, token, read_only=True))


# ----------------------------------------------------------------- the selection


def _categories(listing: Mapping[str, Any]) -> int:
    return len((listing.get("outcome") or {}).get("tournaments") or [])


def _has_shared_place(listing: Mapping[str, Any]) -> bool:
    places = [row[0] for row in listing.get("rows") or []]
    return len(places) != len(set(places))


def pick(selector: str, listings: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The listing of the stored run that a selector names, by a rule, or None."""
    rounds = [r for r in (listings or {}).get("rounds") or [] if r.get("rows")]
    skipped = ((listings or {}).get("schedule") or {}).get("skipped") or []
    if selector == "single":
        return next((r for r in rounds if _categories(r) == 1), None)
    if selector == "joint":
        best = max(rounds, key=_categories, default=None)
        return best if best is not None and _categories(best) >= 2 else None
    if selector == "pool_only":
        return next((s for s in skipped if POOL_ONLY in str(s.get("reason"))), None)
    if selector == "first":
        return rounds[0] if rounds else None
    if selector == "shared_place":
        return next((r for r in rounds if _has_shared_place(r)), None)
    raise ValueError(f"no selector {selector!r}")


def _find(entries: Sequence[Mapping[str, Any]], stored: Mapping[str, Any]) -> Mapping | None:
    """The API entry of a stored listing: by its ID, else by its exact name.

    A skipped listing of the stored run has no ID, so the test finds it by its
    name. That comparison is in this test tool only, never a rule of the product."""
    uuid = _norm(stored.get("uuid"))
    if uuid:
        for e in entries:
            if _norm(e.get("event_id")) == uuid:
                return e
    return next((e for e in entries if e.get("name") == stored.get("name")), None)


# ----------------------------------------------------------------- the report


@dataclass(frozen=True)
class Finding:
    assumption: str
    code: str
    verdict: str
    detail: str


class Report:
    """The lines of the report. A secret value never reaches the output."""

    def __init__(self, out: Callable[[str], object] = print, hide: Iterable[str] = ()):
        self._out = out
        self._hide = tuple(h for h in hide if h)
        self.findings: list[Finding] = []

    def line(self, text: str) -> None:
        for secret in self._hide:
            text = text.replace(secret, "***")
        self._out(text)

    def finding(self, assumption: str, code: str, verdict: str, detail: str = "") -> None:
        self.findings.append(Finding(assumption, code, verdict, detail))
        self.line(f"{assumption:<4} {code:<18} {verdict:<28} {detail}".rstrip())


@dataclass(frozen=True)
class Roles:
    full: str
    one: str
    shared: str
    list_only: str


@dataclass
class _State:
    first_headers: dict[str, str] | None = None
    last_headers: dict[str, str] = field(default_factory=dict)
    kinds: set[str] = field(default_factory=set)

    def seen(self, reply: Reply, report: Report) -> None:
        if reply.status and self.first_headers is None:
            self.first_headers = dict(reply.headers)
        if reply.status:
            self.last_headers = dict(reply.headers)
        items = _items(reply.body) or ([reply.body] if isinstance(reply.body, dict) else [])
        if reply.ok and reply.kind not in self.kinds and items:
            self.kinds.add(reply.kind)
            report.line(f"     fields of {reply.kind}: {_fields(items)}")


# ----------------------------------------------------------------- the checks


def run(roles: Roles, cert: Cert, client: ApiClient | None, report: Report) -> Report:
    """Check each assumption. With no client (a dry run), print the planned requests."""
    state = _State()
    planned = 0
    for role, code in (
        ("full", roles.full),
        ("one", roles.one),
        ("shared", roles.shared),
        ("list", roles.list_only),
    ):
        planned += _check_event(role, code, cert, client, report, state)
    if client is None:
        report.line(f"{planned} requests planned. Nothing was sent (dry run).")
        return report
    report.finding(
        "A15",
        "-",
        "info",
        f"headers of the first response: {', '.join(sorted(state.first_headers or {}))}. "
        "Quota headers of the last response: "
        + (
            ", ".join(
                f"{k}={v}" for k, v in sorted(state.last_headers.items()) if QUOTA_HEADER.search(k)
            )
            or "none"
        ),
    )
    report.finding("A16", "-", "not tested", "a past SPWS event has no unfinished SPWS tournament")
    verdicts = Counter(f.verdict for f in report.findings)
    report.line(f"{client.sent} requests sent; the limit is {client.limit}.")
    report.line(f"Verdicts: {_counts(verdicts)}")
    return report


def _check_event(
    role: str, code: str, cert: Cert, client: ApiClient | None, report: Report, state: _State
) -> int:
    """One SPWS event of one role. Gives the count of requests (planned or sent)."""
    event = cert.event(code)
    if event is None:
        report.finding("A1", code, "skipped", "no such SPWS event on CERT")
        return 0
    tid = extract_ftl_uuid(str(event.get("url_event") or ""))
    if tid is None:
        report.finding("A1", code, "skipped", "the SPWS event has no FencingTimeLive URL")
        return 0
    listings = cert.stored_run(code) if role != "list" else None
    targets: list[tuple[str, dict[str, Any]]] = []
    for selector in ROLE_TARGETS[role]:
        stored = pick(selector, listings)
        if stored is None:
            report.finding("SEL", code, "skipped", f"the stored CERT run has no {selector} listing")
        else:
            targets.append((selector, stored))

    if client is None:
        return _dry(role, code, tid, targets, report)

    sent_before = client.sent
    reply = client.get("Get Tournament Events", f"/tournaments/{tid}/events")
    state.seen(reply, report)
    entries = _items(reply.body) if reply.ok else []
    report.finding(
        "A1",
        code,
        "yes" if reply.ok else "no",
        f"Get Tournament Events: {reply.status_text()}, {len(entries)} entries",
    )
    report.finding(
        "A13",
        code,
        "yes" if reply.ok else "no",
        f"organiser {event.get('organizer')}: {reply.status_text()}",
    )
    if role == "list":
        report.finding(
            "A14",
            code,
            "yes" if reply.ok else "no",
            f"start date {event.get('dt_start')}: {reply.status_text()}",
        )
        return client.sent - sent_before
    if not reply.ok:
        return client.sent - sent_before

    _check_list(code, event, listings or {}, reply.body, entries, report)
    if role == "full":
        by_id = client.get("Get Tournament by ID", f"/tournaments/{tid}")
        state.seen(by_id, report)
        _check_tournament(code, event, by_id, report)

    first_results: tuple[str, Reply] | None = None
    for selector, stored in targets:
        entry = _find(entries, stored)
        label = f"{selector} '{stored.get('name')}'"
        if entry is None:
            report.finding("A2", code, "not found", f"{label}: no entry of the response")
            continue
        eid = str(entry.get("event_id") or "")
        fencers = client.get("Get Event Fencers", f"/events/{eid}/fencers")
        state.seen(fencers, report)
        results = client.get("Get Event Results", f"/events/{eid}/results")
        state.seen(results, report)
        _check_listing(code, selector, label, stored, entry, fencers, results, report)
        if role == "full" and selector == "single":
            first_results = (eid, results)

    if first_results is not None:
        eid, first = first_results
        again = client.get("Get Event Results", f"/events/{eid}/results")
        state.seen(again, report)
        same = again.ok and again.body == first.body
        report.finding(
            "A10",
            code,
            "yes" if same else "no",
            f"a second request for the same results, at once: {again.status_text()}, "
            + ("the same rows in the same sequence" if same else "a different response"),
        )
    return client.sent - sent_before


def _dry(
    role: str, code: str, tid: str, targets: Sequence[tuple[str, Mapping]], report: Report
) -> int:
    lines = [f"GET /tournaments/{tid}/events"]
    if role == "full":
        lines.append(f"GET /tournaments/{tid}")
    for selector, stored in targets:
        label = f"{selector} '{stored.get('name')}'"
        eid = stored.get("uuid") or "<its ID in the response>"
        lines += [f"GET /events/{eid}/fencers ({label})", f"GET /events/{eid}/results ({label})"]
    single = next((s for sel, s in targets if sel == "single"), None)
    if role == "full" and single is not None:
        lines.append(f"GET /events/{single.get('uuid')}/results (the second request)")
    for text in lines:
        report.line(f"     {code:<18} {text}")
    return len(lines)


def _check_list(
    code: str,
    event: Mapping[str, Any],
    listings: Mapping[str, Any],
    body: Any,
    entries: Sequence[Mapping[str, Any]],
    report: Report,
) -> None:
    """A3, A4, A5, A18 and A19: the Tournament Events List against the stored run."""
    schedule = listings.get("schedule") or {}
    kept_names = [str(r.get("name")) for r in listings.get("rounds") or []]
    reasons = {str(s.get("name")): s.get("reason") for s in schedule.get("skipped") or []}
    stored_names = set(kept_names) | set(reasons)
    api_names = [str(e.get("name")) for e in entries]

    paging = sorted(PAGING_KEYS & set(body)) if isinstance(body, dict) else []
    stored_count = int(schedule.get("kept") or 0) + len(reasons)
    report.finding(
        "A18",
        code,
        "equal" if len(entries) == stored_count and not paging else "not equal",
        f"{len(entries)} entries in {_shape(body)}; the stored run has {stored_count}"
        + (f"; paging keys: {', '.join(paging)}" if paging else ""),
    )

    only_api = sorted(set(api_names) - stored_names)
    only_stored = sorted(stored_names - set(api_names))
    report.finding(
        "A3",
        code,
        "equal" if not only_api and not only_stored else "not equal",
        f"names: {len(set(api_names) & stored_names)} equal"
        + (
            f"; only in the response: {', '.join(form(n) for n in only_api[:5])}"
            if only_api
            else ""
        )
        + (
            f"; only in the stored run: {', '.join(form(n) for n in only_stored[:5])}"
            if only_stored
            else ""
        ),
    )
    if schedule.get("sha256"):
        kept = [
            {"uuid": _norm(e.get("event_id")), "name": e.get("name")}
            for e in entries
            if e.get("name") in kept_names
        ]
        skipped = [
            {"uuid": _norm(e.get("event_id")), "name": e.get("name"), "reason": reasons[n]}
            for e in entries
            if (n := str(e.get("name"))) in reasons
        ]
        same = schedule_sha256(kept, skipped) == schedule.get("sha256")
        order = [str(k["name"]) for k in kept] == kept_names
        report.finding(
            "A3",
            code,
            "equal" if same else "not equal",
            "the hash of the Tournament Events List (IDs, names, sequence)"
            + ("" if same or order else "; the kept names are in a different sequence"),
        )

    finished = sum(1 for e in entries if e.get("finished") is True)
    report.finding(
        "A4",
        code,
        "yes" if entries and finished == len(entries) else "no",
        f"{finished} of {len(entries)} entries have finished = true",
    )

    start, end = str(event.get("dt_start") or ""), str(event.get("dt_end") or "")
    days = [str(e.get("date") or "")[:10] for e in entries if e.get("name") in kept_names]
    inside = sum(1 for d in days if start <= d <= end)
    last = max(days, default="")
    stored_last = str(schedule.get("last_day") or "")
    report.finding(
        "A5",
        code,
        "equal" if days and inside == len(days) and last == stored_last else "not equal",
        f"{inside} of {len(days)} kept entries have a date from {start} to {end}; "
        f"the last date {'equals' if last == stored_last else 'is not'} the stored last day",
    )

    teams = sum(1 for e in entries if e.get("is_team") is True)
    stored_teams = sum(1 for r in reasons.values() if str(r).startswith(TEAM))
    report.finding(
        "A19",
        code,
        "equal" if teams == stored_teams else "not equal",
        f"{teams} team entries; the stored run skipped {stored_teams} team entries",
    )


def _check_tournament(code: str, event: Mapping[str, Any], reply: Reply, report: Report) -> None:
    """A17: Get Tournament by ID against the entry of the SPWS event on CERT."""
    if not reply.ok or not isinstance(reply.body, dict):
        report.finding("A17", code, "no", f"Get Tournament by ID: {reply.status_text()}")
        return
    body = reply.body
    parts, equal = [], True
    for api_field, column, width in (
        ("name", "txt_name", None),
        ("city", "txt_location", None),
        ("country", "txt_country", None),
        ("start", "dt_start", 10),
        ("end", "dt_end", 10),
    ):
        ours = str(event.get(column) or "")[:width]
        theirs = str(body.get(api_field) or "")[:width]
        if ours == theirs:
            parts.append(f"{api_field} equal")
        else:
            equal = False
            parts.append(f"{api_field} {form(theirs)!r} against {form(ours)!r}")
    report.finding("A17", code, "equal" if equal else "not equal", "; ".join(parts))


def _page_rows(
    fencers: Sequence[Mapping[str, Any]], results: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The rows of the results page, made from the two responses (joined by
    competitor_id), so that the old reader's parse_json reads them."""
    by_id = {f.get("competitor_id"): f for f in fencers}
    rows = []
    for r in results:
        f = by_id.get(r.get("competitor_id")) or {}
        name = " ".join(str(f[k]) for k in ("last_name", "first_name") if f.get(k))
        rows.append(
            {
                "id": r.get("competitor_id"),
                "name": name,
                "place": r.get("place"),
                "country": f.get("country"),
                "excluded": r.get("excluded"),
            }
        )
    return rows


def _check_listing(
    code: str,
    selector: str,
    label: str,
    stored: Mapping[str, Any],
    entry: Mapping[str, Any],
    fencers_reply: Reply,
    results_reply: Reply,
    report: Report,
) -> None:
    """A2, A6 to A9, A11 and A12 for one entry."""
    eid = str(entry.get("event_id") or "")
    if stored.get("uuid"):
        made = RESULTS_URL + eid
        if made == stored.get("url"):
            verdict = "equal"
        elif _norm(eid) == _norm(stored.get("uuid")):
            verdict = "equal after case and dashes"
        else:
            verdict = "not equal"
        report.finding(
            "A2", code, verdict, f"{label}: made results URL {made}; event_id: {describe_id(eid)}"
        )
    if not (fencers_reply.ok and results_reply.ok):
        report.finding(
            "A6",
            code,
            "no",
            f"{label}: fencers {fencers_reply.status_text()}, "
            f"results {results_reply.status_text()}",
        )
        return
    fencers, results = _items(fencers_reply.body), _items(results_reply.body)
    ids = Counter(str(f.get("competitor_id")) for f in fencers)
    matched = sum(1 for r in results if ids.get(str(r.get("competitor_id"))) == 1)
    repeated = sum(1 for n in ids.values() if n > 1)
    report.finding(
        "A6",
        code,
        "yes" if results and matched == len(results) and not repeated else "no",
        f"{label}: {matched} of {len(results)} results have one fencer; "
        f"{len(fencers)} fencers, {repeated} repeated IDs",
    )

    parsed = parse_json(_page_rows(fencers, results)).results
    if stored.get("rows") is not None:
        rows = stored.get("rows") or []
        ours = [str(row[1]) for row in rows]
        theirs = [r.fencer_name for r in parsed]
        if ours == theirs:
            report.finding("A7", code, "equal", f"{label}: {len(theirs)} names")
        else:
            pairs = [(a, b) for a, b in zip(ours, theirs, strict=False) if a != b][:5]
            note = (
                "the same names in a different sequence" if sorted(ours) == sorted(theirs) else ""
            )
            report.finding(
                "A7",
                code,
                "not equal",
                f"{label}: {len(ours)} stored names, {len(theirs)} names of the response"
                + (f"; {note}" if note else "")
                + "".join(f"; {form(a)!r} against {form(b)!r}" for a, b in pairs),
            )
        stored_places = [int(row[0]) for row in rows]
        places = [r.place for r in parsed]
        report.finding(
            "A7",
            code,
            "equal" if stored_places == places else "not equal",
            f"{label}: places",
        )
        countries = Counter(form(str(r.fencer_country or "")) for r in parsed)
        report.finding("A7", code, "info", f"{label}: forms of the countries: {_counts(countries)}")
        same = listing_sha256(
            str(stored.get("name")), str(stored.get("uuid")), bool(stored.get("has_de")), parsed
        ) == stored.get("sha256")
        first_id = str(results[0].get("competitor_id")) if results else ""
        report.finding(
            "A8",
            code,
            "equal" if same else "not equal",
            f"{label}: the hash of the listing (IDs, names, places, countries, age markers); "
            f"competitor_id: {describe_id(first_id)}",
        )

    places = Counter(form(str(r.get("place") or "")) for r in results)
    excluded = sum(1 for r in results if r.get("excluded") is True)
    no_place = sum(1 for r in results if not r.get("place"))
    report.finding(
        "A9",
        code,
        "info",
        f"{label}: forms of the places: {_counts(places)}; excluded {excluded}; "
        f"without a place {no_place}",
    )

    if selector == "joint":
        digits = Counter(
            k for f in fencers for k in NAME_FIELDS if any(c.isdigit() for c in str(f.get(k, "")))
        )
        markers = sum(1 for r in parsed if r.raw_age_marker)
        report.finding(
            "A11",
            code,
            "yes" if markers else "no",
            f"{label}: a digit in "
            + ", ".join(f"{k}: {digits.get(k, 0)}" for k in NAME_FIELDS)
            + f"; age markers after the parse: {markers}",
        )
    if selector in ("single", "pool_only"):
        values = ", ".join(f"{k}={entry[k]}" for k in ENTRY_VALUES if k in entry)
        report.finding(
            "A12",
            code,
            "info",
            f"{label}: {values}; {len(fencers)} fencers, {len(results)} results",
        )


# ----------------------------------------------------------------- the command


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--full", required=True, help="the SPWS event of SPWS with a stored run")
    p.add_argument("--one", required=True, help="one SPWS event of PZSz with a stored run")
    p.add_argument("--shared", required=True, help="an SPWS event with a shared place")
    p.add_argument("--list", required=True, help="the oldest SPWS event with an FTL URL")
    p.add_argument("--dry-run", action="store_true", help="read CERT; send nothing")
    return p


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    cert: Cert | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], object] | None = None,
    out: Callable[[str], object] = print,
) -> int:
    args = _parser().parse_args(argv)
    env = os.environ if env is None else env
    key = (env.get("FTL_API_KEY") or "").strip()
    base = (env.get("FTL_API_BASE") or "").strip()
    roles = Roles(full=args.full, one=args.one, shared=args.shared, list_only=args.list)
    for code in (roles.full, roles.one, roles.shared, roles.list_only):
        if not CODE.match(code):
            out("An event code holds only letters, digits, '-' and '_': nothing was sent.")
            return 2
    if not args.dry_run and not (key and base):
        out("FTL_API_KEY or FTL_API_BASE is empty: nothing was sent.")
        return 1

    report = Report(out=out, hide=(key, base))
    client: ApiClient | None = None
    try:
        reader = cert if cert is not None else cert_reader()
        if not args.dry_run:
            client = ApiClient(base, key, transport=transport, sleep=sleep or time.sleep)
        report.line(
            f"API test of the Final Results API: {roles.full}, {roles.one}, {roles.shared}, "
            f"{roles.list_only}; at most {MAX_REQUESTS} requests"
        )
        run(roles, reader, client, report)
    except Stop as e:
        report.line(f"Stopped: {e}")
        return 1
    except Exception as e:  # noqa: BLE001 - the public log gets the frames only
        print(frames_only(e), file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
