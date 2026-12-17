"""Which reader of FencingTimeLive one run opens: the one door of the reader contract.

A caller asks `open_reader()` for a reader and uses its operations:

    tournament_events_list(url) -> (kept, skipped)
    content(uuid) -> dict
    results(uuid) -> ParsedTournament
    event_identity(url) -> SourceIdentity
    listings(url) -> the entries before the skip rules, in source order

and the three page-only functions of plan rev 8 (03.2), which only the old
reader can give:

    results_page(url) -> (status, text) | None        P1, the URL check
    results_page_metadata(url) -> dict | None         P2, the date of one page
    page_client() -> client                           P3, team match pages

`FtlPageReader` is the old reader: the pages of FencingTimeLive, with the client,
the URLs and the parsers of before this file. `FtlApiReader`
(python/scrapers/ftl_api.py) reads Fencing Time's Final Results API.

The reader in use is the FTL_API reader, `final_results_api`. The user, 28 Nov
2026: "the sccrape reader is OFF the API reader is on. the pipeline needs to work
through the API". The code gives the value, and no row of a database names it
(plan doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, 03.3 and Q11 B,
signed 28 Nov 2026): a change of reader is a release.

The environment variable FTL_SOURCE (decision D2 A of
doc/plans/ftl-api-local-ingest-test-budapest-2026-11-28.html) names the reader
for one run on LOCAL: `final_results_api` or `web_scrape`. GitHub Actions refuses
the variable, so each workflow reads through the reader in use. With no key, the
FTL_API reader opens nothing: a run never falls back to the old reader.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Protocol

WEB_SCRAPE = "web_scrape"
FINAL_RESULTS_API = "final_results_api"
SOURCES = (WEB_SCRAPE, FINAL_RESULTS_API)
VARIABLE = "FTL_SOURCE"

FTL_RESULTS = "https://www.fencingtimelive.com/events/results/"
FTL_DATA = "https://www.fencingtimelive.com/events/results/data/"


class SourceNotAllowed(RuntimeError):
    """The run cannot name its reader here."""


class Reader(Protocol):
    """The reader contract."""

    # True: the Tournament Events List of the reader gives final listings only,
    # so an empty list means that nothing is final yet (ADR-124, D3 A). False:
    # the list gives each listing, also before it finishes, so an empty list is
    # a wrong link.
    final_only: bool

    def __enter__(self) -> Reader: ...

    def __exit__(self, *exc: object) -> Any: ...

    def tournament_events_list(self, url: str) -> tuple[list[dict], list[dict]]: ...

    def content(self, uuid: str) -> dict[str, Any]: ...

    def results(self, uuid: str) -> Any: ...

    def event_identity(self, url: str) -> Any: ...

    def listings(self, url: str) -> list[dict]: ...

    def results_page(self, url: str) -> tuple[int, str] | None: ...

    def results_page_metadata(self, url: str) -> dict | None: ...

    def page_client(self) -> Any: ...


IN_USE = FINAL_RESULTS_API


def configured_source(env: Mapping[str, str] | None = None) -> str:
    """The reader of this run: the reader in use, `final_results_api`, with no
    variable."""
    env = os.environ if env is None else env
    value = (env.get(VARIABLE) or "").strip()
    if not value:
        return IN_USE
    if env.get("GITHUB_ACTIONS"):
        raise SourceNotAllowed(
            f"{VARIABLE} is refused on GitHub Actions: a workflow reads FencingTimeLive "
            f"through the reader in use, {IN_USE}; nothing was sent"
        )
    if value not in SOURCES:
        raise ValueError(f"{VARIABLE} is {' or '.join(SOURCES)}, not {value!r}; nothing was sent")
    return value


class FtlPageReader:
    """The old reader behind the reader contract: the pages of FencingTimeLive.

    Each operation sends the request it sent before this class, through the one
    FencingTimeLive client (python/scrapers/ftl_auth.py, ADR-120)."""

    # The schedule page lists each tournament, also before it finishes.
    final_only = False

    def __init__(self, client: Any = None, *, timeout: float | None = None):
        self._client: Any = client
        self._opened: Any = None
        self._timeout = timeout
        # The rows of each listing that this run read (one request for each).
        self._data: dict[str, list[dict]] = {}

    @classmethod
    def over(cls, client: Any) -> FtlPageReader:
        """The old reader on a client that the caller opened and closes."""
        return cls(client)

    def __enter__(self) -> FtlPageReader:
        if self._client is None:
            from python.scrapers.ftl_auth import get_authed_ftl_client

            self._opened = (
                get_authed_ftl_client()
                if self._timeout is None
                else get_authed_ftl_client(timeout=self._timeout)
            )
            self._client = self._opened.__enter__()
        return self

    def __exit__(self, *exc: object) -> Any:
        if self._opened is None:
            return None
        opened, self._opened, self._client = self._opened, None, None
        return opened.__exit__(*exc)

    def tournament_events_list(self, url: str) -> tuple[list[dict], list[dict]]:
        from python.scrapers.ftl_auth import normalize_ftl_url
        from python.tools.scrape_ftl_event_urls import parse_event_schedule

        sched = self._client.get(normalize_ftl_url(url))
        sched.raise_for_status()
        return parse_event_schedule(sched.text, with_skips=True)

    def has_direct_elimination(self, uuid: str) -> bool:
        """G65 R2 (the user's rule of 4 Nov 2026): the content of the results
        page shows a pool-only round, never its name."""
        from python.scrapers import ftl

        page = self._client.get(f"{FTL_RESULTS}{uuid}")
        page.raise_for_status()
        return ftl.has_direct_elimination(page.text)

    def _rows(self, uuid: str) -> list[dict]:
        if uuid not in self._data:
            resp = self._client.get(f"{FTL_DATA}{uuid}")
            resp.raise_for_status()
            self._data[uuid] = list(resp.json())
        return self._data[uuid]

    def content(self, uuid: str) -> dict[str, Any]:
        """The content of one listing for the content validation (ADR-130 §2).
        The page lists the rounds of a listing, so a page with no direct
        elimination round is a pool round by the content of the page (the rule
        of 4 Nov 2026, ADR-076): its rows are not read, as before. For each
        other listing: each fencer that is not excluded, with or without a
        place. A page gives no field of the source, so it gives no hint."""
        from python.scrapers import ftl

        if not self.has_direct_elimination(uuid):
            return {"rows": [], "competitors": None, "hints": {}, "no_direct_elimination": True}
        rows = []
        for r in self._rows(uuid):
            if r.get("excluded"):
                continue
            name, mark = ftl._split_name_and_marker(str(r.get("name") or ""))
            text = str(r.get("place") or "").strip()
            rows.append(
                {
                    "name": name,
                    "place": ftl._parse_place(text),
                    "place_text": text,
                    "country": r.get("country") or None,
                    "age_mark": mark,
                }
            )
        return {"rows": rows, "competitors": None, "hints": {}}

    def results(self, uuid: str) -> Any:
        from python.scrapers import ftl

        return ftl.parse_json(self._rows(uuid), source_url=f"{FTL_RESULTS}{uuid}")

    def event_identity(self, url: str) -> Any:
        """The page of the event, with no part after "#", read as the page of
        any source (python/pipeline/source_identity.py)."""
        from python.pipeline import source_identity
        from python.scrapers.ftl_auth import normalize_ftl_url

        page = self._client.get(normalize_ftl_url(url.split("#")[0]))
        page.raise_for_status()
        return source_identity.read_source_identity(url, page.text)

    def listings(self, url: str) -> list[dict]:
        from python.scrapers.ftl_auth import normalize_ftl_url
        from python.tools.scrape_ftl_event_urls import schedule_rows

        sched = self._client.get(normalize_ftl_url(url))
        sched.raise_for_status()
        return schedule_rows(sched.text)

    def results_page(self, url: str) -> tuple[int, str] | None:
        """P1: the page as a browser gets it, with each redirect followed."""
        resp = self._client.get(url, follow_redirects=True)
        return resp.status_code, resp.text

    def results_page_metadata(self, url: str) -> dict | None:
        """P2: the date, the weapon and the title of one page."""
        from python.scrapers import ftl
        from python.scrapers.ftl_auth import normalize_ftl_url

        return ftl.fetch_ftl_event_metadata(normalize_ftl_url(url), self._client)

    def page_client(self) -> Any:
        """P3: the client of the old reader, for the pages of team matches."""
        return self._client


def read_errors() -> tuple[type[BaseException], ...]:
    """The errors of one read that a tool can skip and go on: an HTTP error of
    the old reader, a refusal of the FTL_API reader, a body that is no JSON."""
    import httpx

    from python.scrapers.ftl_api import FtlApiError

    return (httpx.HTTPError, FtlApiError, ValueError)


def read_result_rows(url: str) -> list[dict]:
    """The rows of one listing as {fencer_name, place, country}, through the
    reader of the run. The URL is a results page or its data URL. The parser
    of the pipeline (ftl.parse_json) owns each rule of a row: the place, the
    walkover, an excluded fencer, the age mark (ADR-065, ADR-080)."""
    from python.scrapers.ftl import extract_ftl_uuid

    listing = extract_ftl_uuid(url)
    if listing is None:
        raise ValueError(f"{url!r} has no FencingTimeLive ID: nothing was sent")
    with open_reader() as reader:
        parsed = reader.results(listing)
    return [
        {"fencer_name": r.fencer_name, "place": r.place, "country": r.fencer_country or ""}
        for r in parsed.results
    ]


def open_reader(env: Mapping[str, str] | None = None, *, timeout: float | None = None) -> Any:
    """The reader of this run, to use in a `with` block. `timeout` is for the
    pages of the old reader (a tool that reads many pages gives 30 seconds)."""
    if configured_source(env) == FINAL_RESULTS_API:
        from python.scrapers.ftl_api import open_api_reader

        return open_api_reader(env)
    return FtlPageReader(timeout=timeout)
