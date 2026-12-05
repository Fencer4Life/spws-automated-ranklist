"""
Phase 3 (ADR-050) interactive review CLI.

Per-event lifecycle for the operational rebuild (Phase 5). Walks events
one at a time, lets the operator pick the source-of-truth, runs the
unified pipeline, generates a 3-way diff, and decides commit / discard /
iterate.

Usage:
    python -m pipeline.review_cli <event_code>

Source-of-truth choices (per master plan):
  1  Use recorded URL (event.url_results)
  2  Paste different URL
  3  Paste local XML/CSV/JSON path
  4  EVF API (authoritative for EVF events — see project_evf_predominance.md)
  q  Skip this event

Cert_ref fallback choice [5] added in Phase 4 as just-another-parser
(no special status — engine still computes points like every other source).

Architectural decisions (Phase 3 design RFC, locked 2026-05-02):
  - Q4: separate module from ingest_cli (own arg surface, own concerns).
  - Q1: 5-surface override YAML loaded per event.
  - Q3: matcher config hot-reloaded at the start of each iteration.

Tests: python/tests/test_review_cli.py.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from python.pipeline.ir import ParsedTournament

from python.pipeline.commit_lifecycle import run_post_commit_hooks
from python.pipeline.db_connector import create_db_connector, derive_tourn_type_from_event_code
from python.pipeline.draft_store import DraftStore
from python.pipeline.notifications import TelegramNotifier
from python.pipeline.orchestrator import run_pipeline
from python.pipeline.overrides import load_for_event
from python.pipeline.three_way_diff import (
    build_diff,
    confidence_histogram,
    render_markdown,
    write_diff,
)
from python.pipeline.vcat_marker import extract_marker

# ===========================================================================
# Parity-payload extractor for the EVF API path
# ===========================================================================


def _extract_parity_payload(parsed) -> list[dict] | None:
    """Best-effort extract of EVF parity payload from a ParsedTournament.

    Returns list of {name, pos, points} dicts when the parsed IR came from
    the EVF API and exposed per-fencer EVF points alongside place. Returns
    None for non-EVF sources or when the IR doesn't carry score detail.

    The IR's ParsedResult shape (as of Phase 1) doesn't carry a `points`
    field directly, so EVF-side score extraction relies on the parser
    annotating its rows. If the EVF parser doesn't expose points yet,
    callers fall back to "no parity check this run" gracefully.
    """
    from python.pipeline.ir import SourceKind

    if parsed is None:
        return None
    if getattr(parsed, "source_kind", None) != SourceKind.EVF_API:
        return None
    payload: list[dict] = []
    for r in getattr(parsed, "results", []) or []:
        # Look for a vendor-set `points` attribute on ParsedResult; absent → skip
        pts = getattr(r, "points", None)
        if pts is None:
            continue
        payload.append(
            {
                "name": getattr(r, "fencer_name", ""),
                "pos": getattr(r, "place", 0),
                "points": float(pts),
            }
        )
    return payload or None


# ===========================================================================
# Source-of-truth choice + fetcher contract
# ===========================================================================


@dataclass(frozen=True)
class SourceChoice:
    """Operator's source-of-truth decision for one event."""

    kind: str  # "recorded" | "url" | "path" | "skip"
    value: str | None  # URL or path; None for skip


def _detect_source_kind_from_url(url: str) -> str:
    """Map a URL to a SourceKind label by hostname pattern.

    Recognized hostnames:
      fencingtimelive.com → FTL (JSON API endpoint expected by FTL parser)
      engarde-* / engarde / hemafencing → ENGARDE
      4fence.com / 4fence.world → FOURFENCE
      fencingworldwide.com / ophardt.online → OPHARDT_HTML
      dartagnan.org / dartagnan.com → DARTAGNAN
      veteransfencing.eu → EVF_API
    Falls back to FENCINGTIME_XML for *.xml file URLs.
    """
    u = (url or "").lower()
    if "fencingtimelive.com" in u or "fencingtime.com" in u:
        return "FTL"
    if "engarde" in u or "hemafencing" in u:
        return "ENGARDE"
    if "4fence" in u:
        return "FOURFENCE"
    if "fencingworldwide.com" in u or "ophardt" in u:
        return "OPHARDT_HTML"
    if "dartagnan" in u:
        return "DARTAGNAN"
    if "veteransfencing.eu" in u:
        return "EVF_API"
    if u.endswith(".xml"):
        return "FENCINGTIME_XML"
    return "FTL"  # default — most common live source


class Fetcher:
    """Default fetcher: dispatches URLs to the right scraper by hostname,
    paths to the file-import module by extension, and EVF events to the
    EVF API client.

    Production wiring covers all 9 sources from Phase 1's parser registry
    (8 vendors + cert_ref fallback). Tests inject a mock to avoid real I/O.
    """

    def __init__(self, http_client=None) -> None:
        # Lazy import + injectable httpx client for tests
        self._default = None
        if http_client is None:
            try:
                import httpx

                http_client = httpx.Client(timeout=30.0, follow_redirects=True)
                self._default = http_client
            except ImportError:  # pragma: no cover
                http_client = None
        self._http = http_client

    def _get(self, url: str) -> str:
        """HTTP GET → text body. Raises on non-2xx.

        B12 (closing plan rev 5): with the default client, a FencingTimeLive
        URL goes through the one gated client (ADR-120: the day's cap, the
        stored session, the client's name), never through a plain request."""
        if self._http is None:
            raise RuntimeError("Fetcher: no HTTP client available")
        if self._http is self._default and "fencingtimelive.com" in url:
            # Through the reader of the run: page-only function P1 (plan
            # ftl-results-api-reader-2026-11-27 rev 8, 03.2).
            from python.scrapers import ftl_source

            with ftl_source.open_reader() as reader:
                page = reader.results_page(_normalize_ftl_url(url) or url)
            if page is None:
                raise RuntimeError(
                    f"Fetcher: {url} is a page of FencingTimeLive, and the FTL_API reader "
                    "reads no page; nothing was sent"
                )
            status, text = page
            if status >= 400:
                raise RuntimeError(f"Fetcher: HTTP {status} for {url}")
            return text
        resp = self._http.get(url)
        resp.raise_for_status()
        return resp.text

    def fetch_url(self, url: str):
        """Fetch a URL and dispatch to the matching parser by hostname pattern."""
        kind = _detect_source_kind_from_url(url)
        if kind == "FTL" and self._http is self._default and "fencingtimelive.com" in url:
            # The URL names one listing: its results through the reader of the
            # run (plan ftl-results-api-reader-2026-11-27 rev 8, step 10). A
            # results page URL reads the results data too (I95).
            from python.scrapers import ftl_source
            from python.scrapers.ftl import extract_ftl_uuid

            listing = extract_ftl_uuid(url)
            if listing is not None:
                with ftl_source.open_reader() as reader:
                    return replace(reader.results(listing), source_url=url)
        if kind == "FTL":
            # FTL JSON API: results endpoint typically returns JSON list
            import json as _json

            from python.scrapers.ftl import parse_json

            text = self._get(url)
            try:
                data = _json.loads(text)
            except _json.JSONDecodeError:
                # Some FTL pages serve HTML instead of JSON; fall back
                from python.scrapers.fencingtime_xml import parse as _ft_xml_parse

                return _ft_xml_parse(text.encode("utf-8"), source_url=url)
            return parse_json(data, source_url=url)
        if kind == "ENGARDE":
            from python.scrapers.engarde import parse_html

            return parse_html(self._get(url), source_url=url)
        if kind == "FOURFENCE":
            from python.scrapers.fourfence import parse_html

            return parse_html(self._get(url), source_url=url)
        if kind == "OPHARDT_HTML":
            from python.scrapers.ophardt import parse_results

            return parse_results(self._get(url), source_url=url)
        if kind == "DARTAGNAN":
            from python.scrapers.dartagnan import parse_rankings

            return parse_rankings(self._get(url), source_url=url)
        if kind == "EVF_API":
            import json as _json

            from python.scrapers.evf_results import parse_results

            return parse_results(_json.loads(self._get(url)), source_url=url)
        if kind == "FENCINGTIME_XML":
            from python.scrapers.fencingtime_xml import parse as ft_xml_parse

            return ft_xml_parse(self._get(url).encode("utf-8"), source_url=url)
        raise ValueError(f"Fetcher.fetch_url: no parser for URL {url!r} (detected kind={kind})")

    def fetch_path(self, path: str):
        """Read a local file and dispatch to file_import / ft_xml by extension."""
        from pathlib import Path

        p = Path(path)
        data = p.read_bytes()
        if p.suffix.lower() == ".xml":
            from python.scrapers.fencingtime_xml import parse as ft_xml_parse

            return ft_xml_parse(data, source_url=f"file://{p}")
        from python.scrapers.file_import import parse as file_import_parse

        return file_import_parse(data, source_url=f"file://{p}", filename=p.name)

    def fetch_evf_api(self, event: dict):
        """Fetch tournament results for an event via the EVF API.

        The event dict must contain at minimum txt_code, dt_start, dt_end.
        Returns ParsedTournament IR built via python.scrapers.evf_results.
        EVF events are authoritative on the EVF site (see
        project_evf_predominance.md), so this is the high-value path for
        EVF event review.

        Phase 4: thin wrapper around python.scrapers.evf_results.parse_results
        once the operator-supplied EVF API endpoint URL is known. The actual
        EVF API endpoint URL must be on the event row (url_results) or
        synthesized from the event's id/date — operator's responsibility.
        """
        url = (event or {}).get("url_results")
        if not url:
            raise ValueError("Fetcher.fetch_evf_api: event has no url_results to fetch from")
        import json as _json

        from python.scrapers.evf_results import parse_results

        return parse_results(_json.loads(self._get(url)), source_url=url)

    def fetch_cert_ref(self, event_code: str, db) -> ParsedTournament:
        """Fetch cert_ref placements for an event and parse to IR.

        Phase 4 (ADR-050): operator picks `[5] cert_ref placements` when
        no live URL is available. Reads cert_ref via DbConnector RPC,
        hands to python.scrapers.cert_ref.parse.
        """
        from python.scrapers.cert_ref import parse as cert_ref_parse

        rows = (
            db.fetch_cert_rows_for_event(event_code)
            if hasattr(db, "fetch_cert_rows_for_event")
            else []
        )
        tournament = (
            db.fetch_cert_tournament_for_event(event_code)
            if hasattr(db, "fetch_cert_tournament_for_event")
            else None
        )
        return cert_ref_parse({"tournament": tournament or {}, "results": rows})

    # ------------------------------------------------------------------
    # Phase 5 — event-level fetch (multi-tournament expansion)
    # ------------------------------------------------------------------

    def fetch_event_url_with_skips(self, event_url: str) -> tuple[list, list[dict]]:
        """Phase 5 (ADR-057): same as fetch_event_url but ALSO returns the
        list of brackets the splitter skipped at parse time, so the runner
        can surface them in the per-event summary for operator verification.

        Returns: (parsed_list, skipped_list). skipped_list entries:
          {"weapon": str|None, "name": str, "url": str, "reason": str}
        """
        skipped: list[dict] = []
        if _is_ftl_event_schedule(event_url):
            from python.scrapers import ftl_source
            from python.tools.scrape_ftl_event_urls import parse_tournament_name

            FTL_DATA_PREFIX = "https://www.fencingtimelive.com/events/results/data/"
            results: list = []
            # _normalize_ftl_url is str | None -> str | None for callers that may
            # pass None; this caller's own signature guarantees a str, so the
            # `or` fallback here is unreachable in practice, not a real null case.
            event_url = _normalize_ftl_url(event_url) or event_url
            # Through the reader of the run (plan ftl-results-api-reader rev 8,
            # step 10): the Tournament Events List, then the results of each
            # kept listing.
            with ftl_source.open_reader() as reader:
                # The kept brackets and the splitter-rejected ones (Mixed / DE /
                # etc.) so we can surface them in the per-event summary.
                raw_entries, name_skips = reader.tournament_events_list(event_url)

                # Splitter-time name-pattern skips → record with weapon probe
                for sk in name_skips:
                    name_s = sk["name"]
                    upper = name_s.upper()
                    wpn = None
                    for k in (
                        "EPEE",
                        "FOIL",
                        "SABRE",
                        "SABER",
                        "FLORET",
                        "SZABLA",
                        "SZPADA",
                        "ÉPÉE",
                    ):
                        if k in upper:
                            wpn = {
                                "FLORET": "FOIL",
                                "SZABLA": "SABRE",
                                "SZPADA": "EPEE",
                                "ÉPÉE": "EPEE",
                                "SABER": "SABRE",
                            }.get(k, k)
                            break
                    skipped.append(
                        {
                            "weapon": wpn,
                            "name": name_s,
                            "url": f"{FTL_DATA_PREFIX}{sk['uuid']}",
                            "reason": sk.get("reason", "splitter skip"),
                        }
                    )

                for raw in raw_entries:
                    name = raw["name"]
                    per_url = f"{FTL_DATA_PREFIX}{raw['uuid']}"
                    # Bracket name was kept by parse_event_schedule; try to
                    # extract weapon/gender/V-cat. Returning None here means
                    # parse_tournament_name found the name unparseable.
                    parsed_name = parse_tournament_name(name)
                    if parsed_name is None:
                        skipped.append(
                            {
                                "weapon": None,
                                "name": name,
                                "url": per_url,
                                "reason": "unparseable bracket name",
                            }
                        )
                        continue
                    is_combined = isinstance(parsed_name, list)
                    if is_combined:
                        weapon, gender, _ = parsed_name[0]
                        category = None
                    else:
                        weapon, gender, category = parsed_name
                    per_parsed = replace(reader.results(raw["uuid"]), source_url=per_url)
                    # ADR-065 (2026-05-08): per-fencer V-cat marker check.
                    # When the bracket name parses to a single V-cat but
                    # the fencers' embedded markers span multiple V-cats
                    # (Polish operator dumped a joint pool into a misnamed
                    # single-V-cat bracket), downgrade to joint-pool so
                    # ADR-056's BY-derivation path routes each fencer to
                    # her actual V-cat.
                    has_conflict, marker_summary = _bracket_marker_conflict(per_parsed, category)
                    if has_conflict:
                        import sys as _sys

                        print(
                            f"   ⚠ bracket {name!r} mislabeled as {category}: "
                            f"per-fencer markers {marker_summary} "
                            f"→ downgrading to joint-pool",
                            file=_sys.stderr,
                        )
                        category = None
                    annotated = _annotate_parsed(
                        per_parsed,
                        weapon=weapon,
                        gender=gender,
                        age_category=category,
                        ftl_source_name=name,
                    )
                    results.append(annotated)
            return results, skipped
        from python.scrapers.engarde import engarde_tournament

        engarde = engarde_tournament(event_url)
        if engarde is not None:
            return self._fetch_engarde_tournament(*engarde)
        if _is_fourfence_event(event_url):
            return self._fetch_fourfence_event(event_url), skipped
        if _is_ophardt_tournament(event_url):
            return self._fetch_ophardt_tournament(event_url)
        if _is_dartagnan_index(event_url):
            return self._fetch_dartagnan_event(event_url)
        return [self.fetch_url(event_url)], skipped

    def _fetch_ophardt_tournament(self, event_url: str) -> tuple[list, list[dict]]:
        """An Ophardt tournament page (INTL.EVT.01): one bracket per individual
        competition of one weapon, gender and EVF age band, read from its
        results page. The page prints "dd.mm." only; the year comes from when
        the results page was transmitted, never from the URL (OPH.EVT.04).

        A title with two or more age bands has no category (OPH.EVT.05-06, the
        rule of FencingTimeLive in `international_sources._classify_ftl`). If
        its results page links no direct elimination table, it is the joint
        pool round, skipped with that reason. If the page links one, the
        bracket goes on with no category, and the route refuses the event."""
        import dataclasses as _dc

        from python.pipeline.international_sources import POOL_ROUND
        from python.scrapers.ophardt import (
            links_direct_elimination,
            parse_results,
            parse_tournament_competitions,
            resolve_day_month,
            transmission_date,
        )

        kept, skipped = parse_tournament_competitions(self._get(event_url), event_url)
        results: list = []
        for comp in kept:
            html = self._get(comp["url"])
            if comp["category"] is None and not links_direct_elimination(html, comp["id"]):
                skipped.append(
                    {
                        "weapon": comp["weapon"],
                        "name": comp["title"],
                        "url": comp["url"],
                        "reason": POOL_ROUND,
                    }
                )
                continue
            parsed = parse_results(html, source_url=comp["url"])
            if not parsed.results:
                skipped.append(
                    {
                        "weapon": comp["weapon"],
                        "name": comp["title"],
                        "url": comp["url"],
                        "reason": "no results",
                    }
                )
                continue
            anchor = transmission_date(html)
            parsed = _dc.replace(
                parsed,
                tournament_name=comp["title"],
                parsed_date=resolve_day_month(comp["day_month"], anchor) if anchor else None,
            )
            results.append(
                _annotate_parsed(
                    parsed,
                    weapon=comp["weapon"],
                    gender=comp["gender"],
                    age_category=comp["category"],
                    ftl_source_name=comp["title"],
                )
            )
        return results, skipped

    def _fetch_dartagnan_event(self, index_url: str) -> tuple[list, list[dict]]:
        """A d'Artagnan event index (DART.EVT.02): one bracket per
        single-category competition, read from its rankings page with the
        index's weapon, gender and category. The index itself is never read
        as a bracket; combined pool rounds come back as skipped."""
        import dataclasses as _dc

        from python.scrapers.dartagnan import list_dartagnan_competitions, parse_rankings

        kept, skipped = list_dartagnan_competitions(self._get(index_url), index_url)
        results: list = []
        for comp in kept:
            url = comp["rankings_url"]
            parsed = parse_rankings(self._get(url), source_url=url)
            if not parsed.results:
                skipped.append(
                    {
                        "weapon": comp["weapon"],
                        "name": comp["title"],
                        "url": url,
                        "reason": "no results",
                    }
                )
                continue
            results.append(
                _annotate_parsed(
                    _dc.replace(
                        parsed,
                        tournament_name=comp["title"],
                        weapon_note=comp.get("weapon_note"),
                        source_disagreements=[
                            *comp.get("disagreements", []),
                            *parsed.source_disagreements,
                        ],
                    ),
                    weapon=comp["weapon"],
                    gender=comp["gender"],
                    age_category=comp["category"],
                    ftl_source_name=comp["title"],
                )
            )
        return results, skipped

    def _fetch_fourfence_event(self, event_url: str) -> list:
        """A 4fence event (FOURFENCE.EVT.01): one bracket per weapon, gender and
        category whose final classification lists fencers. Each bracket reads
        its final classification and its last-four tableau, which names the
        second bronze medallist the classification prints without a place."""
        from python.scrapers.fourfence import parse_html
        from python.tools.populate_tournament_urls import generate_fourfence_urls

        results: list = []
        for bracket in generate_fourfence_urls(event_url):
            url = bracket["url"]
            parsed = parse_html(
                self._get(url),
                source_url=url,
                tab4_html=self._get(url.replace("f=clafinale", "f=tab4")),
            )
            if not parsed.results:
                continue
            results.append(
                _annotate_parsed(
                    parsed,
                    weapon=bracket["weapon"],
                    gender=bracket["gender"],
                    age_category=bracket["category"],
                    ftl_source_name=bracket["source_name"],
                )
            )
        return results

    def _fetch_engarde_tournament(self, org: str, event: str) -> tuple[list, list[dict]]:
        """An Engarde tournament (ENG.EVT): Engarde's competition list, then the
        classification page of each category final. Pool rounds, team events
        and competitions without one category come back as skipped brackets."""
        import dataclasses as _dc

        from python.scrapers.engarde import ENGARDE_LIST_URL, parse_competition_list, parse_html

        finals, not_finals = parse_competition_list(
            self._get(ENGARDE_LIST_URL.format(org=org, event=event)), org, event
        )
        results: list = []
        for comp in finals:
            per_parsed = parse_html(self._get(comp["url"]), source_url=comp["url"])
            per_parsed = _dc.replace(
                per_parsed,
                tournament_name=comp["title"],
                parsed_date=comp["date"],
                weapon_note=comp.get("weapon_note"),
                # SRC.CONS: the competition list's disagreements, then the page's.
                source_disagreements=[
                    *comp.get("disagreements", []),
                    *per_parsed.source_disagreements,
                ],
            )
            results.append(
                _annotate_parsed(
                    per_parsed,
                    weapon=comp["weapon"],
                    gender=comp["gender"],
                    age_category=comp["category"],
                    ftl_source_name=comp["title"],
                )
            )
        # A competition still running keeps its state, so the route knows the
        # event is not over (ADR-119 §1).
        skipped = [
            {
                "weapon": s["weapon"],
                "name": s["name"],
                "url": s["url"],
                "reason": s["reason"],
                **{k: s[k] for k in ("finished", "state") if k in s},
            }
            for s in not_finals
        ]
        return results, skipped

    def fetch_event_url(self, event_url: str) -> list[ParsedTournament]:
        """Expand an event-level URL into per-tournament ParsedTournament IRs.

        Phase 5 entry point. Always start from the event URL; first step is
        to determine the per-tournament URLs, then fetch + parse each.

        FTL eventSchedule URLs (`/tournaments/eventSchedule/<UUID>`) get
        expanded via `python.tools.scrape_ftl_event_urls.parse_event_schedule`
        + an authed FTL client (FTL pages require login since 2026-04).

        For non-FTL or single-tournament URLs, returns a list of length 1
        wrapping the existing fetch_url result, so callers don't have to
        special-case URL kinds.

        Raises:
            ValueError if the event URL produces zero parseable tournaments.
        """
        if _is_ftl_event_schedule(event_url):
            from python.scrapers import ftl_source
            from python.tools.scrape_ftl_event_urls import parse_tournament_name

            FTL_DATA_PREFIX = "https://www.fencingtimelive.com/events/results/data/"
            # See comment on the identical pattern in fetch_event_url_with_skips.
            event_url = _normalize_ftl_url(event_url) or event_url
            with ftl_source.open_reader() as reader:
                # 1. The kept listings of the Tournament Events List
                raw_entries, _skips = reader.tournament_events_list(event_url)

                # 2. Map names → (weapon, gender, category) and per-tournament URL.
                #    A tuple means a single-V-cat bracket — emit one IR with
                #    that category. A list means combined-pool ("all cats" or
                #    "v0v1v2") — emit ONE IR with category_hint=None and let
                #    Stage 4 (combined-pool split) handle the V-cat split via
                #    per-fencer marker. Emitting one IR per category here
                #    causes duplicate pipeline runs against identical data.
                results: list = []
                for raw in raw_entries:
                    parsed_name = parse_tournament_name(raw["name"])
                    if parsed_name is None:
                        continue
                    is_combined = isinstance(parsed_name, list)
                    if is_combined:
                        weapon, gender, _ = parsed_name[0]
                        category = None  # Stage 4 splits via marker
                    else:
                        weapon, gender, category = parsed_name

                    per_url = f"{FTL_DATA_PREFIX}{raw['uuid']}"

                    # 3. Fetch + parse each per-tournament results page
                    #    via the authed client (FTL JSON API endpoint)
                    per_parsed = replace(reader.results(raw["uuid"]), source_url=per_url)

                    annotated = _annotate_parsed(
                        per_parsed,
                        weapon=weapon,
                        gender=gender,
                        age_category=category,
                        ftl_source_name=raw["name"],
                    )
                    results.append(annotated)

                if not results:
                    raise ValueError(
                        f"fetch_event_url: zero parseable tournaments from "
                        f"FTL eventSchedule {event_url!r}"
                    )
                return results

        from python.scrapers.engarde import engarde_tournament

        if (
            engarde_tournament(event_url) is not None
            or _is_fourfence_event(event_url)
            or _is_ophardt_tournament(event_url)
            or _is_dartagnan_index(event_url)
        ):
            return self.fetch_event_url_with_skips(event_url)[0]
        # Non-FTL-eventSchedule URLs — single-tournament path
        return [self.fetch_url(event_url)]


def _is_fourfence_event(url: str) -> bool:
    """True iff `url` is a 4fence event page (its results folder), not one
    bracket's page (which carries the `f=` view parameter)."""
    return bool(url) and "4fence." in url and "/Risultati/" in url and "f=" not in url


def _is_ophardt_tournament(url: str) -> bool:
    """True iff `url` is an Ophardt tournament page (all its competitions),
    not one competition's results page (INTL.EVT.01-02). The pattern is in the
    reader module, so a tool that reads only that page needs no part of the
    pipeline (POPURL.OPH.03, WFDEPS.01)."""
    from python.scrapers.ophardt import is_tournament_url

    return is_tournament_url(url)


def _is_dartagnan_index(url: str) -> bool:
    """True iff `url` is a d'Artagnan event index, not a rankings page (DART.EVT.02)."""
    return bool(url) and "dartagnan" in url and re.split(r"[?#]", url)[0].endswith("/index.html")


def _is_ftl_event_schedule(url: str) -> bool:
    """True iff `url` is an FTL master event-schedule page (multi-tournament)."""
    return bool(url) and "fencingtimelive.com" in url and "/tournaments/eventSchedule/" in url


def _normalize_ftl_url(url: str | None) -> str | None:
    """Force `www.fencingtimelive.com` host on FTL URLs.

    Phase 5 follow-up: FTL's auth cookies are scoped to the
    `www.fencingtimelive.com` host. Hitting the bare-hostname form
    (`fencingtimelive.com/…`) produces a 200 + redirect to
    `/account/login` because the cookies don't apply, and our parsers
    silently see 0 brackets. Some seed URLs lack the `www.` prefix
    (e.g. GP2-2023-2024). Normalize at fetch time so a single-host
    cookie jar works regardless of seed shape.
    """
    if not url:
        return url
    return url.replace(
        "https://fencingtimelive.com/",
        "https://www.fencingtimelive.com/",
        1,
    ).replace(
        "http://fencingtimelive.com/",
        "https://www.fencingtimelive.com/",
        1,
    )


def _to_human_results_url(url: str | None) -> str | None:
    """Convert an FTL JSON-data results URL to its human-friendly results page.

    The pipeline FETCHES `/events/results/data/<UUID>` (JSON API) but stores
    `url_results` for users to click. `/data/` belongs in `txt_source_url_used`
    only — strip it for the human-facing field. Non-FTL URLs are passed through.
    """
    if not url:
        return url
    return url.replace(
        "/events/results/data/",
        "/events/results/",
    )


import re as _re  # noqa: E402  (deliberate local import near use)

# ---------------------------------------------------------------------------
# Polish FTL per-fencer V-cat markers
#
# Some Polish FTL operators encode the per-fencer V-cat in the fencer name
# string itself, between the surname and first name, in one of these formats:
#   - "(N)"   parenthesized digit:   "PĘCZEK (0) Sandra"      → 0
#   - " N "   bare digit:            "PRZYKŁADOWSKA  1 Anna"   → 1
#   - " (N) " parens with whitespace: "WASILCZUK (2) Beata"    → 2
# N is restricted to 0-4 (the valid V-cats; nothing else is meaningful).
#
# These markers are evidence that the organizer EXPLICITLY tagged each
# fencer's age category — they were not relying on the bracket name alone.
# When a bracket label says "V2" but the fencers have markers spanning
# multiple V-cats (e.g. one "(0)", three "1", three "2"), the bracket is
# misregistered: actually a joint pool that the organizer couldn't be
# bothered to set up correctly in FTL. Downstream we treat such brackets as
# joint-pool (BY-derivation per ADR-056).
# ---------------------------------------------------------------------------

# The marker convention has one owner — see python/pipeline/vcat_marker.py.


def _extract_vcat_marker(fencer_name: str) -> int | None:
    """Return the V-cat digit embedded in a fencer name, or None if absent.

    Examples:
      "PĘCZEK (0) Sandra"      → 0
      "PRZYKŁADOWSKA   1 Anna"  → 1
      "MITSKEVICH Dziyana"     → None  (no marker)
    """
    if not fencer_name:
        return None
    digit = extract_marker(fencer_name)
    return int(digit) if digit is not None else None


def _bracket_marker_conflict(parsed, bracket_vcat: str | None) -> tuple[bool, str]:
    """Inspect parsed.results for V-cat markers and detect bracket misregistration.

    Returns (has_conflict, summary):
      has_conflict=True when any fencer's marker disagrees with bracket_vcat.
      summary = short human-readable string of the marker distribution.

    Behaviour:
      - bracket_vcat=None (joint-pool already)        → (False, "joint")
      - no fencer has a marker                        → (False, "no markers")
      - all marker-bearing fencers agree              → (False, "consistent V{N}")
      - any marker-bearing fencer disagrees           → (True, "mixed: V0=a V1=b ...")
    """
    if bracket_vcat is None:
        return (False, "joint")
    results = getattr(parsed, "results", None) or []
    if not results:
        return (False, "no results")
    counts = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
    n_marked = 0
    for r in results:
        m = _extract_vcat_marker(getattr(r, "fencer_name", "") or "")
        if m is None:
            continue
        counts[m] += 1
        n_marked += 1
    if n_marked == 0:
        return (False, "no markers")
    expected = bracket_vcat[1:] if bracket_vcat.startswith("V") else bracket_vcat
    try:
        expected_n = int(expected)
    except (ValueError, TypeError):
        return (False, f"unparseable bracket V-cat {bracket_vcat!r}")
    nonzero = {k: v for k, v in counts.items() if v > 0}
    summary = " ".join(f"V{k}={v}" for k, v in sorted(nonzero.items()))
    has_conflict = any(k != expected_n for k in nonzero.keys())
    return (has_conflict, summary)


def _annotate_parsed(parsed, *, weapon, gender, age_category, ftl_source_name):
    """Stamp weapon/gender/category_hint onto a ParsedTournament IR.

    The eventSchedule splitter knows the V-cat / weapon / gender from the
    sub-tournament's display name; the per-tournament JSON API doesn't
    always echo them. We override here so Stage 7 URL→data validation
    sees the right values. (`age_category` from the splitter maps to the
    IR's `category_hint` field.)

    Mutates a shallow copy via dataclasses.replace when possible; falls
    back to attribute set when the IR isn't a dataclass.
    """
    # `parsed` is genuinely polymorphic across multiple Parsed* IR dataclass
    # shapes here, checked and mutated via runtime reflection — pyright can't
    # verify field names statically against a Protocol this dynamic.
    try:
        import dataclasses as _dc

        if _dc.is_dataclass(parsed):
            return _dc.replace(
                parsed,  # pyright: ignore[reportArgumentType]
                weapon=weapon,
                gender=gender,
                category_hint=age_category,
            )
    except Exception:
        pass
    parsed.weapon = weapon  # pyright: ignore[reportAttributeAccessIssue]
    parsed.gender = gender  # pyright: ignore[reportAttributeAccessIssue]
    parsed.category_hint = age_category  # pyright: ignore[reportAttributeAccessIssue]
    parsed._ftl_source_name = ftl_source_name  # pyright: ignore[reportAttributeAccessIssue]
    return parsed


# ===========================================================================
# ReviewSession — the per-event interactive lifecycle
# ===========================================================================


class ReviewSession:
    """Encapsulates one event's review iteration loop.

    Constructor takes injectable prompt + output callables so tests can
    drive the dialog without blocking on stdin.
    """

    def __init__(
        self,
        event_code: str,
        db: Any,
        draft_store: DraftStore,
        prompt: Callable[[str], str] = input,
        output: Callable[[str], None] = print,
        fetcher: Fetcher | None = None,
        season_end_year: int = 2026,
        notifier: Any | None = None,
    ) -> None:
        self.event_code = event_code
        self.db = db
        self.draft_store = draft_store
        self._prompt = prompt
        self._output = output
        self.fetcher = fetcher or Fetcher()
        self.season_end_year = season_end_year
        self.run_id: str | None = None  # set on first iteration
        self.notifier = notifier
        # Phase 4: parity payload captured if/when operator picks the EVF API
        # path; consumed by run_post_commit_hooks after commit.
        self._evf_parity_payload: list[dict] | None = None
        self._last_ctx: Any = None
        self._last_summary: dict = {}
        # Set by callers (e.g. ingest_cli.py, tests) to bypass live URL
        # reachability checking — see the URL validation gate below.
        self.skip_url_validation: bool = False

    # ---- Output helpers ----

    def _say(self, msg: str) -> None:
        self._output(msg)

    # ---- Stage 1: event summary ----

    def show_event_summary(self) -> dict | None:
        """Look up + display the event. Returns event dict or None if missing."""
        event = self.db.find_event_by_code(self.event_code)
        if event is None:
            self._say(f"⚠ Event not found: {self.event_code}")
            return None
        self._say(f"=== Event {event.get('txt_code')} — {event.get('txt_name', '')} ===")
        self._say(f"  Dates: {event.get('dt_start')} → {event.get('dt_end')}")
        self._say(f"  Status: {event.get('enum_status')}")
        self._say(f"  Recorded url_results: {event.get('url_results') or '_(none)_'}")
        return event

    # ---- Stage 2: source-of-truth choice ----

    def prompt_source_choice(self) -> SourceChoice:
        """Loop until operator picks a valid source. Returns SourceChoice."""
        while True:
            self._say("")
            self._say("Source of truth:")
            self._say("  [1] Use recorded URL")
            self._say("  [2] Paste a different URL")
            self._say("  [3] Paste a local file path (XML / CSV / JSON / XLSX)")
            self._say("  [4] EVF API (authoritative for EVF events)")
            self._say("  [5] cert_ref placements (no live URL — fallback to backup snapshot)")
            self._say("  [q] Skip this event")
            choice = self._prompt("> ").strip().lower()

            if choice == "q":
                return SourceChoice(kind="skip", value=None)
            if choice == "1":
                event = self.db.find_event_by_code(self.event_code)
                url = (event or {}).get("url_results")
                if not url:
                    self._say("⚠ Recorded URL is empty for this event. Pick another option.")
                    continue
                return SourceChoice(kind="recorded", value=url)
            if choice == "2":
                url = self._prompt("URL: ").strip()
                if not url:
                    self._say("⚠ Empty URL.")
                    continue
                return SourceChoice(kind="url", value=url)
            if choice == "3":
                path = self._prompt("Path: ").strip()
                if not path:
                    self._say("⚠ Empty path.")
                    continue
                return SourceChoice(kind="path", value=path)
            if choice == "4":
                # EVF API — value carries the event_code; fetcher resolves the rest
                return SourceChoice(kind="evf_api", value=self.event_code)
            if choice == "5":
                # cert_ref fallback — value carries the event_code
                return SourceChoice(kind="cert_ref", value=self.event_code)

            self._say(f"⚠ Invalid choice {choice!r}. Pick 1, 2, 3, 4, 5, or q.")

    # ---- Stage 3: fetch + parse ----

    def fetch_source(self, choice: SourceChoice):
        """Dispatch to the fetcher; returns ParsedTournament IR.

        Phase 4: when the operator picks the EVF API path, also capture the
        parity payload (per-fencer name/pos/points) for the post-commit
        parity gate. Other paths leave _evf_parity_payload = None.
        """
        if choice.kind in ("recorded", "url"):
            assert choice.value is not None, (
                f"SourceChoice(kind={choice.kind!r}) must carry a value"
            )
            parsed = self.fetcher.fetch_url(choice.value)
            # If the operator's URL happens to be the EVF API, the parsed IR
            # already came from python.scrapers.evf_results — extract a payload
            # for parity (best-effort, ignored when None).
            self._evf_parity_payload = _extract_parity_payload(parsed)
            return parsed
        if choice.kind == "path":
            assert choice.value is not None, (
                f"SourceChoice(kind={choice.kind!r}) must carry a value"
            )
            return self.fetcher.fetch_path(choice.value)
        if choice.kind == "evf_api":
            event = self.db.find_event_by_code(self.event_code)
            if event is None:
                raise ValueError(f"EVF API path: event {self.event_code} not found in DB")
            parsed = self.fetcher.fetch_evf_api(event)
            self._evf_parity_payload = _extract_parity_payload(parsed)
            return parsed
        if choice.kind == "cert_ref":
            return self.fetcher.fetch_cert_ref(self.event_code, self.db)
        raise ValueError(f"fetch_source called with unsupported kind: {choice.kind!r}")

    # ---- Stage 4: pipeline + drafts + diff ----

    def _summary_from_ctx(self, ctx) -> dict:
        """Build the matched/pending/auto_created/skipped counts for Telegram."""
        matched = sum(1 for m in ctx.matches if m.method == "AUTO_MATCHED")
        pending = sum(1 for m in ctx.matches if m.method == "PENDING")
        auto_created = sum(1 for m in ctx.matches if m.method == "AUTO_CREATED")
        skipped = sum(1 for m in ctx.matches if m.method == "EXCLUDED")
        return {
            "matched": matched,
            "pending": pending,
            "auto_created": auto_created,
            "skipped": skipped,
        }

    def run_iteration(self, parsed, staging_dir: Path | None = None):
        """Run one full pipeline iteration for the parsed IR.

        Loads overrides fresh (hot-reload), runs S1-S7, writes drafts,
        generates 3-way diff markdown to staging_dir.

        Returns:
          (PipelineContext, diff_path)
        """
        # Hot-reload overrides every iteration (operator may have edited mid-loop)
        overrides = load_for_event(self.event_code)

        ctx = run_pipeline(
            parsed=parsed,
            overrides=overrides,
            db=self.db,
            season_end_year=self.season_end_year,
            event_code=self.event_code,
        )
        self._last_ctx = ctx

        if ctx.halted:
            self._say(
                f"⚠ Pipeline halted at {ctx.halted_at_stage}: "
                f"{ctx.halt_reason.value if ctx.halt_reason else '?'} — {ctx.halt_detail}"
            )
            if self.notifier is not None:
                self.notifier.notify_stage_halt(
                    self.event_code,
                    ctx.halted_at_stage or "?",
                    ctx.halt_reason.value if ctx.halt_reason else "?",
                    ctx.halt_detail,
                )
            # Still write what we have to draft for inspection
            return ctx, self._write_diff(ctx, staging_dir, halted=True)

        # Mint or reuse run_id (resumability across iterations)
        if self.run_id is None:
            self.run_id = str(uuid.uuid4())

        # ADR-056 (Phase 5): build tournament_drafts from ctx.vcat_groups (one
        # per V-cat group, populated by s7_split_by_vcat) and link result_drafts
        # via the returned id_tournament_draft. Replaces the old placeholder-=0
        # path that prevented fn_commit_event_draft from migrating result rows.
        tournament_rows = self._build_tournament_draft_rows(ctx)

        # Phase 5 follow-up: VALIDATE every url_results before saving.
        # The validator fetches via the authed FTL client and rejects login
        # walls, HTTP errors, and the JSON data endpoint. Verdicts are
        # attached to the row dict (`_url_check`) so the runner can render
        # them in the summary; bad URLs do NOT block writing the draft —
        # the operator decides at sign-off whether to commit. (The check
        # is skipped when the caller passes self.skip_url_validation,
        # set by tests / offline mode.)
        if not self.skip_url_validation:
            self._validate_draft_urls(tournament_rows)

        tournament_ids = self.draft_store.write_tournament_drafts(
            tournaments=tournament_rows,
            run_id=self.run_id,
        )
        # Map vcat → id_tournament_draft for the result-row linkage
        vcats_in_order = [r["enum_age_category"] for r in tournament_rows]
        vcat_to_tournament_id = dict(zip(vcats_in_order, tournament_ids, strict=True))

        result_rows = self._build_result_draft_rows(ctx, vcat_to_tournament_id)
        if result_rows:
            self.draft_store.write_result_drafts(
                results=result_rows,
                run_id=self.run_id,
            )

        diff_path = self._write_diff(ctx, staging_dir, halted=False)
        return ctx, diff_path

    def _build_tournament_draft_rows(self, ctx) -> list[dict]:
        """Translate PipelineContext.vcat_groups into tbl_tournament_draft rows.

        ADR-056 (Phase 5): one row per V-cat group derived from matched
        fencers' birth years. `bool_joint_pool_split` is true iff the
        source bracket spanned ≥2 V-cats. Falls back to ctx.splits /
        category_hint when vcat_groups is empty (e.g. legacy callers).
        """
        event_id = (ctx.event or {}).get("id_event")
        rows = []

        international = self._international_category(ctx)
        if international is not None:
            # ADR-105: an international bracket is one source bracket. It is
            # filed whole under its own category, with N = the whole bracket the
            # parser recorded, never the Poles kept or a category re-derived
            # from their birth years.
            from python.pipeline.joined_brackets import BracketField

            row = self._draft_row_skeleton(ctx, event_id, international)
            row["bool_joint_pool_split"] = False
            row["int_participant_count"] = BracketField.source(
                (r.place for r in ctx.parsed.results), ctx.parsed.raw_pool_size
            ).size
            return [row]

        if getattr(ctx, "vcat_groups", None):
            # ADR-049 refinement: bool_joint_pool_split flags only the
            # OUTLIER V-cat children — i.e. groups whose V-cat differs from
            # the bracket's nominal V-cat (`category_hint`, parsed from the
            # bracket name). The dominant child (V-cat == nominal) keeps
            # FALSE so it remains a "clean" V-cat ranking.
            # Combined-pool brackets (no nominal V-cat → category_hint is
            # None) flag every child TRUE, since there is no single
            # anchor V-cat to be "the real one".
            nominal_vcat = getattr(ctx.parsed, "category_hint", None)
            for vcat in sorted(ctx.vcat_groups.keys()):
                if not ctx.vcat_groups[vcat]:
                    continue
                row = self._draft_row_skeleton(ctx, event_id, vcat)
                if nominal_vcat is None:
                    row["bool_joint_pool_split"] = ctx.is_joint_pool
                else:
                    row["bool_joint_pool_split"] = vcat != nominal_vcat
                # Phase 5 — int_participant_count = how many matched
                # fencers in this V-cat group. Required for
                # fn_calc_tournament_scores at commit. Joint-pool
                # siblings get re-summed to the full physical pool size
                # by the commit RPC (joint-pool branch).
                row["int_participant_count"] = len(ctx.vcat_groups[vcat])
                rows.append(row)
        elif ctx.is_combined_pool and ctx.splits:
            for vcat in sorted(ctx.splits.keys()):
                rows.append(self._draft_row_skeleton(ctx, event_id, vcat))
        else:
            rows.append(self._draft_row_skeleton(ctx, event_id, ctx.parsed.category_hint or "V1"))
        return rows

    @staticmethod
    def _international_category(ctx) -> str | None:
        """The source category of an international bracket, or None for a
        domestic one. An international bracket without a single V0-V4 source
        category is refused: no category is invented from a birth year
        (ADR-105)."""
        from python.pipeline.stages import _is_international_intake

        if not _is_international_intake(ctx.event):
            return None
        hint = getattr(ctx.parsed, "category_hint", None)
        if hint not in ("V0", "V1", "V2", "V3", "V4"):
            raise ValueError(
                f"International bracket {getattr(ctx.parsed, 'source_url', None)!r} has no single "
                f"source category (category_hint={hint!r}); its results are filed under the "
                "bracket's own category and none is derived from birth years (ADR-105). "
                "Check the bracket name the parser read."
            )
        return hint

    def _validate_draft_urls(self, tournament_rows: list[dict]) -> None:
        """Fetch every draft `url_results` and store the verdict on self.

        Phase 5 follow-up: catches the FTL login-wall problem (200 + login
        HTML) and the never-should-have-leaked `/events/results/data/<UUID>`
        format. Verdicts go into `self.url_check_results` keyed by
        txt_code (NOT into the row dict — Postgres would reject unknown
        columns on insert). Caching by URL avoids re-fetching when an
        outlier-V-cat draft shares a URL with its dominant-V-cat sibling.
        """
        from python.pipeline.url_reachability import URLCheckResult, check_results_url

        if not hasattr(self, "url_check_results"):
            self.url_check_results: dict[str, URLCheckResult] = {}
        cache: dict[str, URLCheckResult] = {}
        for row in tournament_rows:
            url = row.get("url_results")
            code = row.get("txt_code", "?")
            if url is None:
                continue
            if url in cache:
                verdict = cache[url]
            else:
                verdict = check_results_url(url)
                cache[url] = verdict
            self.url_check_results[code] = verdict
            try:
                self._say(
                    f"  url-check {code}: "
                    f"{'OK' if verdict.ok else verdict.reason}"
                    + (f" ({verdict.evidence})" if not verdict.ok and verdict.evidence else "")
                )
            except Exception:  # noqa: BLE001
                pass  # _say is best-effort logging only

    def _draft_row_skeleton(self, ctx, event_id, vcat) -> dict:
        # url_results is the human-friendly results page (what users see in a
        # browser); txt_source_url_used keeps the actual fetched endpoint
        # (e.g. FTL JSON `/events/results/data/<UUID>`) for the audit trail.
        # ADR-046: child code is `{parent_kind}-V{cat}-{gender}-{weapon}-{season}`.

        m = _re.match(r"^(.*)-(\d{4}-\d{4})$", self.event_code)
        if m:
            parent_kind, season = m.group(1), m.group(2)
        else:
            parent_kind, season = self.event_code, ""
        # ADR-34 (cross-gender scoring): when the parser couldn't determine
        # a single gender (e.g. FT XML with Sexe="X" and no Polish gender
        # keyword in AltName, like 'Szabla kat. 4'), default to 'M'. The
        # tbl_tournament.enum_gender column is NOT NULL ('M','F'), so we
        # must pick one — 'M' matches the veterans-event default. The
        # ranking layer (`fn_effective_gender`) reassigns any women's
        # points to the women's ranklist at query time.
        gender = ctx.parsed.gender or "M"
        # The type follows the event code (IMSW → MSW, PEW62efs → PEW). A fixed
        # PPW here typed re-ingested international tournaments PPW, and the
        # drilldown listed them as domestic (5.M2.4, TT.CODE).
        tourn_type = derive_tourn_type_from_event_code(self.event_code)
        if tourn_type is None:
            raise ValueError(f"event code {self.event_code} maps to no tournament type")
        return {
            "id_event": event_id,
            "txt_code": f"{parent_kind}-{vcat}-{gender}-{ctx.parsed.weapon}-{season}",
            "enum_type": tourn_type,
            "enum_weapon": ctx.parsed.weapon,
            "enum_gender": gender,
            "enum_age_category": vcat,
            "dt_tournament": ctx.parsed.parsed_date.isoformat() if ctx.parsed.parsed_date else None,
            "url_results": _to_human_results_url(ctx.parsed.source_url),
            "enum_parser_kind": ctx.parsed.source_kind.value,
            "txt_source_url_used": ctx.parsed.source_url,
        }

    def _build_result_draft_rows(
        self,
        ctx,
        vcat_to_tournament_id: dict[str, int] | None = None,
    ) -> list[dict]:
        """Translate vcat_groups → tbl_result_draft rows with proper linkage.

        ADR-056: each match in ctx.vcat_groups[V] gets the V's tournament_draft
        id assigned to id_tournament_draft (replaces the Phase-3 =0 placeholder
        that prevented fn_commit_event_draft from migrating result rows).

        Phase 5.5 (5.16) PENDING/EXCLUDED inclusion fix: previously, PENDING
        matches were silently dropped from draft writes, taking the result
        row with them — operator had nothing to triage. Now PENDING rows are
        written with `enum_match_method=NULL` so the UI can filter on
        "needs review". The matcher's best-guess id_fencer is preserved so
        the FencerAliasManager cascade RPC has a target to split-from.
        EXCLUDED (international non-POL per ADR-038) remains dropped — those
        rows are intentionally not part of SPWS scoring.
        """
        method_map = {
            "AUTO_MATCHED": "AUTO_MATCH",
            "USER_CONFIRMED": "USER_CONFIRMED",
            "AUTO_CREATED": "AUTO_CREATED",
            "BY_ESTIMATED": "BY_ESTIMATED",
        }
        rows: list[dict] = []
        international = self._international_category(ctx)
        if international is not None and vcat_to_tournament_id:
            # ADR-105: every linked Pole of an international bracket goes to its
            # one tournament at their source place, a Pole without a birth year
            # too (the BY split leaves them out of vcat_groups). A PENDING row
            # (ADR-106 §1, printed POL without an identity match) is written
            # with no match method: the Phase 5 runner refuses sign-off until
            # the event's override file resolves it. An international event
            # never creates a fencer.
            tournament_id = vcat_to_tournament_id.get(international)
            if tournament_id is None:
                return rows
            for m in ctx.matches:
                if m.method == "EXCLUDED":
                    continue  # dismissed by an override (match_method EXCLUDED)
                rows.append(
                    {
                        "id_fencer": m.id_fencer,
                        "id_tournament_draft": tournament_id,
                        "int_place": m.place,
                        "txt_scraped_name": m.scraped_name,
                        "num_match_confidence": m.confidence,
                        "enum_match_method": method_map.get(m.method),  # None for PENDING
                        "enum_source_age_category": international,
                        "txt_entered_for": m.entered_for,
                    }
                )
            return rows
        if not getattr(ctx, "vcat_groups", None) or not vcat_to_tournament_id:
            return rows
        # Source V-cat (5.18) — captured from parsed.category_hint, NOT from
        # the destination tournament's V-cat. The two diverge for wrong-match
        # rows that stage 7 misrouted (matched fencer's BY drives the
        # split). Persisted per row so the alias-modal's BY pre-fill can
        # use the source V-cat range, which is what the operator actually
        # wants. Joint-pool sources have category_hint=None — we leave the
        # column NULL so the modal shows no hint instead of a misleading one.
        source_vcat = getattr(ctx.parsed, "category_hint", None)
        for vcat, matches in ctx.vcat_groups.items():
            tournament_id = vcat_to_tournament_id.get(vcat)
            if tournament_id is None:
                continue
            for m in matches:
                if m.method == "EXCLUDED":
                    continue  # ADR-038 — international non-POL row, intentional drop
                rows.append(
                    {
                        "id_fencer": m.id_fencer,
                        "id_tournament_draft": tournament_id,
                        "int_place": m.place,
                        "txt_scraped_name": m.scraped_name,
                        "num_match_confidence": m.confidence,
                        "enum_match_method": method_map.get(m.method),  # None for PENDING
                        "enum_source_age_category": source_vcat,
                        "txt_entered_for": m.entered_for,
                    }
                )
        return rows

    def _write_diff(self, ctx, staging_dir: Path | None, *, halted: bool) -> Path:
        """Build + write the 3-way diff markdown for this iteration."""
        # Source rows from the parsed IR
        source_rows = [
            {"fencer_name": r.fencer_name, "place": r.place, "id_fencer": None}
            for r in ctx.parsed.results
        ]
        # CERT rows from cert_ref (stub returns [] in Phase 3)
        cert_rows = (
            self.db.fetch_cert_rows_for_event(self.event_code)
            if hasattr(self.db, "fetch_cert_rows_for_event")
            else []
        )
        # New LOCAL rows from ctx.matches
        new_rows = [
            {"fencer_name": m.scraped_name, "place": m.place, "id_fencer": m.id_fencer}
            for m in ctx.matches
        ]

        diff_rows = build_diff(source_rows, cert_rows, new_rows)
        hist = confidence_histogram(ctx.matches)
        notes = []
        if halted:
            notes.append(f"⚠ Pipeline HALTED at {ctx.halted_at_stage} — diff is incomplete.")
        md = render_markdown(self.event_code, diff_rows, hist, notes=notes)
        return write_diff(self.event_code, md, staging_dir=staging_dir)

    # ---- Stage 5: action prompt ----

    def prompt_action(self) -> str:
        """Loop until operator picks c/d/i. Returns 'commit'|'discard'|'iterate'."""
        while True:
            choice = self._prompt("Action: [c]ommit / [d]iscard / [i]terate > ").strip().lower()
            if choice in ("c", "commit"):
                return "commit"
            if choice in ("d", "discard"):
                return "discard"
            if choice in ("i", "iterate"):
                return "iterate"
            self._say(f"⚠ Invalid action {choice!r}. Pick c, d, or i.")

    # ---- Stage 6: commit / discard ----

    def commit(self) -> dict:
        if self.run_id is None:
            return {"error": "no run_id (no iteration ran)"}
        result = self.draft_store.commit(self.run_id)
        self._say(f"✅ Committed draft {self.run_id}: {result}")

        # Phase 4 (ADR-046, ADR-053) post-commit hooks: PEW cascade + parity gate +
        # combined Telegram batch. Only fires when we have a valid PipelineContext
        # (not the case on degraded paths where Stage 7 never ran).
        if self._last_ctx is not None and self._last_ctx.event is not None:
            summary = self._summary_from_ctx(self._last_ctx)
            self._last_summary = summary
            try:
                lifecycle = run_post_commit_hooks(
                    db=self.db,
                    ctx=self._last_ctx,
                    summary=summary,
                    evf_results=self._evf_parity_payload,
                    notifier=self.notifier,
                )
                if lifecycle.cascade_renamed_to:
                    self._say(
                        f"↻ PEW cascade rename: {self._last_ctx.event.get('txt_code')} "
                        f"→ {lifecycle.cascade_renamed_to} ({lifecycle.cascade_rows} rows)"
                    )
                if lifecycle.parity_ran and lifecycle.parity_passed:
                    self._say(
                        "✅ EVF parity passed — every result carries EVF's place and "
                        "points; nothing written"
                    )
                elif lifecycle.parity_ran and not lifecycle.parity_passed:
                    self._say(
                        f"🚨 EVF parity FAILED — stay ENGINE_COMPUTED. "
                        f"Notes: {lifecycle.parity_notes}"
                    )
                result.setdefault("post_commit", {})
                result["post_commit"] = {
                    "cascade_ran": lifecycle.cascade_ran,
                    "cascade_renamed_to": lifecycle.cascade_renamed_to,
                    "parity_ran": lifecycle.parity_ran,
                    "parity_passed": lifecycle.parity_passed,
                    "fencers_overwritten": lifecycle.fencers_overwritten,
                    "parity_notes": lifecycle.parity_notes,
                }
            except Exception as e:  # pragma: no cover — defensive
                self._say(f"⚠ Post-commit hooks raised: {e}")

        return result

    def discard(self) -> dict:
        if self.run_id is None:
            return {"discarded": 0}
        result = self.draft_store.discard(self.run_id)
        self._say(f"🗑  Discarded draft {self.run_id}: {result}")
        return result

    # ---- Top-level orchestration ----

    def run(self) -> str:
        """Walk the full per-event loop. Returns terminal state:
        'committed' | 'discarded' | 'skipped' | 'event_not_found'.
        """
        event = self.show_event_summary()
        if event is None:
            return "event_not_found"

        choice = self.prompt_source_choice()
        if choice.kind == "skip":
            self._say("Skipped.")
            return "skipped"

        parsed = self.fetch_source(choice)

        while True:
            ctx, diff_path = self.run_iteration(parsed)
            self._say(f"📄 3-way diff written to {diff_path}")
            action = self.prompt_action()
            if action == "commit":
                self.commit()
                return "committed"
            if action == "discard":
                self.discard()
                return "discarded"
            # iterate: loop again (overrides re-loaded next iteration)
            self._say("↻ Re-running pipeline (overrides + matcher config reloaded)…")


# ===========================================================================
# CLI entry point
# ===========================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 3 (ADR-050) interactive event review CLI")
    parser.add_argument("event_code", help="Event txt_code (e.g., PEW3-2025-2026)")
    parser.add_argument("--season-end-year", type=int, default=2026)
    args = parser.parse_args()

    db = create_db_connector()
    store = DraftStore(db)
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"),
        os.environ.get("TELEGRAM_CHAT_ID"),
    )

    session = ReviewSession(
        event_code=args.event_code,
        db=db,
        draft_store=store,
        season_end_year=args.season_end_year,
        notifier=notifier,
    )
    try:
        terminal_state = session.run()
        if terminal_state in ("event_not_found", "skipped"):
            sys.exit(2)
    except Exception as e:
        notifier.notify_pipeline_failure(f"review_cli {args.event_code}: {e}")
        raise


if __name__ == "__main__":
    main()
