"""
Discover and populate tournament result URLs from event pages (ADR-029).

Supports five platforms:
- FencingTimeLive (FTL): the Tournament Events List, through the reader of the run
- Engarde: XML API for competition listing
- 4Fence: deterministic URL generation from parameters
- d'Artagnan: the event index page
- Ophardt (fencingworldwide.com): the tournament page (POPURL.OPH, ADR-073 N14)

Usage:
    python -m python.tools.populate_tournament_urls --event-code PP4-2025-2026 [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET

from python.scrapers.base import detect_platform
from python.scrapers.engarde import ENGARDE_COMPETITION_BASE as ENGARDE_BASE
from python.scrapers.engarde import ENGARDE_WEAPON_MAP
from python.scrapers.engarde import parse_engarde_category as _parse_engarde_category
from python.scrapers.engarde import parse_engarde_gender as _parse_engarde_gender
from python.tools.scrape_ftl_event_urls import (
    build_result_url,
    parse_event_schedule,
    parse_tournament_name,
)

# ── FTL Discovery ────────────────────────────────────────────────────────


def _discover_ftl(html: str) -> list[dict]:
    """Discover tournament URLs from FTL event schedule HTML."""
    return _ftl_urls(parse_event_schedule(html))


def _ftl_urls(tournaments: list[dict]) -> list[dict]:
    """The URL of each tournament of the kept listings of a Tournament Events
    List, with its weapon, gender and category from the name of the listing."""
    results = []
    for t in tournaments:
        parsed = parse_tournament_name(t["name"])
        if parsed is None:
            continue
        entries = parsed if isinstance(parsed, list) else [parsed]
        for weapon, gender, category in entries:
            results.append(
                {
                    "weapon": weapon,
                    "gender": gender,
                    "category": category,
                    "url": build_result_url(t["uuid"]),
                    "source_name": t["name"],
                }
            )
    return results


# ── Engarde Discovery (XML API) ──────────────────────────────────────────


def parse_engarde_competitions_xml(xml_text: str, org: str, event: str) -> list[dict]:
    """Parse Engarde getCompeForDisplay XML into tournament URL list.

    Filters out TABLE/DE entries (t_ prefix in slug) and non-individual events.
    """
    root = ET.fromstring(xml_text)
    results = []
    for comp in root.findall("comp"):
        slug = comp.get("compe", "")
        # Skip TABLE/DE sub-events
        if slug.startswith("t_"):
            continue
        # Skip non-individual
        if comp.get("estindividuelle") == "0":
            continue
        # Skip non-completed (Poules, empty, etc.)
        etat = comp.get("etat", "")
        if etat != "completed":
            continue

        arme = comp.get("arme", "")
        sexe = comp.get("sexe", "")
        titre = ""
        titre_el = comp.find("titre")
        if titre_el is not None and titre_el.text:
            titre = titre_el.text

        weapon = ENGARDE_WEAPON_MAP.get(arme)
        gender = _parse_engarde_gender(sexe, titre)
        if not weapon or not gender:
            continue

        categories = _parse_engarde_category(slug, titre)
        if not categories:
            continue

        url = f"{ENGARDE_BASE}/{org}/{event}/{slug}/clasfinal.htm"
        for cat in categories:
            results.append(
                {
                    "weapon": weapon,
                    "gender": gender,
                    "category": cat,
                    "url": url,
                    "source_name": titre,
                    "slug": slug,
                }
            )

    return results


# ── 4Fence Discovery (deterministic generation) ─────────────────────────

FOURFENCE_WEAPON_MAP = {
    "EPEE": "SP",
    "FOIL": "F",
    "SABRE": "SC",
}
FOURFENCE_CATEGORY_MAP = {
    "V0": "5",
    "V1": "6",
    "V2": "7",
    "V3": "8",
    "V4": "9",
}


def discover_dartagnan_tournament_urls(index_html: str, index_url: str) -> list[dict]:
    """Discover Dartagnan per-category rankings URLs from an event index page.

    Returns [{weapon, gender, category, url, source_name}, ...].
    Combined rounds (V1/V2 Runde, etc.) are skipped by the underlying parser.
    """
    from python.scrapers.dartagnan import parse_dartagnan_event_index

    competitions = parse_dartagnan_event_index(index_html, index_url)
    results = []
    for c in competitions:
        results.append(
            {
                "weapon": c["weapon"],
                "gender": c["gender"],
                "category": c["category"],
                "url": c["rankings_url"],
                "source_name": f"{c['weapon']} {c['gender']} {c['category']} ({c['id']})",
            }
        )
    return results


def discover_ophardt_tournament_urls(tournament_html: str, tournament_url: str) -> list[dict]:
    """Discover the results URL of each source bracket of an Ophardt
    tournament page (POPURL.OPH.01-02, ADR-073 N14).

    Returns [{weapon, gender, category, url, source_name}, ...], read with the
    parser that the ingest route uses. A team title and an age band outside
    EVF give no URL. A title with two or more age bands gives none too: it
    names no single category (the joint pool round, or the direct elimination
    of the younger category with one older fencer).
    """
    from python.scrapers.ophardt import parse_tournament_competitions

    kept, _skipped = parse_tournament_competitions(tournament_html, tournament_url)
    return [
        {
            "weapon": c["weapon"],
            "gender": c["gender"],
            "category": c["category"],
            "url": c["url"],
            "source_name": c["title"],
        }
        for c in kept
        if c["category"] is not None
    ]


def generate_fourfence_urls(base_url: str) -> list[dict]:
    """Generate all possible 4Fence tournament result URLs from base path.

    4Fence URLs are deterministic: base + query params for weapon/gender/category.
    """
    # Ensure base URL ends with /
    if not base_url.endswith("/"):
        base_url += "/"

    results = []
    for weapon, w_code in FOURFENCE_WEAPON_MAP.items():
        for gender in ("M", "F"):
            for category, c_code in FOURFENCE_CATEGORY_MAP.items():
                url = f"{base_url}index.php?a={w_code}&s={gender}&c={c_code}&f=clafinale"
                results.append(
                    {
                        "weapon": weapon,
                        "gender": gender,
                        "category": category,
                        "url": url,
                        "source_name": f"{weapon} {gender} {category}",
                    }
                )
    return results


# ── URL matching ─────────────────────────────────────────────────────────


def match_urls_to_tournaments(
    discovered: list[dict],
    tournaments: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Match discovered URLs to DB tournament records by weapon+gender+category.

    Returns (matched, unmatched) where matched includes id_tournament + url.
    """
    # Build lookup: (weapon, gender, category) → tournament
    lookup: dict[tuple, dict] = {}
    for t in tournaments:
        key = (t["enum_weapon"], t["enum_gender"], t["enum_age_category"])
        lookup[key] = t

    matched = []
    unmatched = []
    for d in discovered:
        key = (d["weapon"], d["gender"], d["category"])
        if key in lookup:
            t = lookup[key]
            matched.append(
                {
                    "id_tournament": t["id_tournament"],
                    "url": d["url"],
                    "weapon": d["weapon"],
                    "gender": d["gender"],
                    "category": d["category"],
                    "source_name": d.get("source_name", ""),
                    "existing_url": t.get("url_results"),
                }
            )
        else:
            unmatched.append(d)

    return matched, unmatched


# ── Top-level discovery dispatcher ───────────────────────────────────────


def discover_tournament_urls_from_html(html_or_xml: str, platform: str, **kwargs) -> list[dict]:
    """Discover tournament URLs from page content (for testing without HTTP).

    Args:
        html_or_xml: Page content (HTML for FTL, XML for Engarde)
        platform: 'ftl', 'engarde', or 'fourfence'
        **kwargs: Platform-specific args (org/event for Engarde, base_url for 4Fence)
    """
    if platform == "ftl":
        return _discover_ftl(html_or_xml)
    elif platform == "engarde":
        return parse_engarde_competitions_xml(
            html_or_xml,
            org=kwargs.get("org", ""),
            event=kwargs.get("event", ""),
        )
    elif platform == "fourfence":
        return generate_fourfence_urls(kwargs.get("base_url", html_or_xml))
    elif platform == "dartagnan":
        return discover_dartagnan_tournament_urls(
            html_or_xml, index_url=kwargs.get("index_url", "")
        )
    elif platform == "ophardt":
        return discover_ophardt_tournament_urls(
            html_or_xml, kwargs.get("tournament_url", "https://www.fencingworldwide.com/")
        )
    else:
        raise ValueError(f"Unknown platform: {platform}")


def discover_tournament_urls_for_event(event: dict) -> list[dict]:
    """Iterate event-level URL slots (ADR-040) and merge per-(weapon,gender,
    category) results. First occurrence wins; collisions logged as warnings.

    `event` is a dict with keys ``url_event`` and ``url_event_2..5`` (any of
    which may be NULL/empty). Calls ``discover_tournament_urls`` once per
    non-empty slot, in slot order.
    """
    slots = [
        event.get("url_event"),
        event.get("url_event_2"),
        event.get("url_event_3"),
        event.get("url_event_4"),
        event.get("url_event_5"),
    ]
    seen: set[tuple[str | None, str | None, str | None]] = set()
    merged: list[dict] = []
    for slot_url in slots:
        if slot_url is None:
            continue
        url = str(slot_url).strip()
        if not url:
            continue
        results = discover_tournament_urls(url)
        for r in results:
            key = (r.get("weapon"), r.get("gender"), r.get("category"))
            if key in seen:
                print(
                    f"WARN: duplicate (weapon,gender,category)={key} from {url} "
                    f"— keeping first occurrence",
                    file=sys.stderr,
                )
                continue
            seen.add(key)
            merged.append(r)
    return merged


def discover_tournament_urls(event_url: str) -> list[dict]:
    """Fetch event page and discover tournament result URLs.

    Requires network access — use discover_tournament_urls_from_html for testing.
    """
    import httpx

    # N14 (ADR-073), POPURL.OPH.03: an Ophardt (fencingworldwide.com) tournament
    # page lists each competition, read with the parser of the ingest route. A
    # link of one results page names no weapon, gender or category.
    if "fencingworldwide.com" in event_url.lower() or "ophardt" in event_url.lower():
        from python.scrapers.ophardt import is_tournament_url

        if not is_tournament_url(event_url):
            raise ValueError(
                f"The Ophardt link is not a tournament page (/{{lang}}/{{id}}-{{season}}/"
                f"tournament/): {event_url}"
            )
        resp = httpx.get(event_url, follow_redirects=True, timeout=30)
        resp.raise_for_status()
        return discover_ophardt_tournament_urls(resp.text, event_url)

    platform = detect_platform(event_url)

    if platform == "ftl":
        # Through the reader of the run (python/scrapers/ftl_source.py; plan
        # ftl-results-api-reader-2026-11-27 rev 8, step 9, URLS.API.*).
        from python.scrapers import ftl_source

        with ftl_source.open_reader() as reader:
            kept, _skipped = reader.tournament_events_list(event_url)
        return _ftl_urls(kept)

    elif platform == "engarde":
        # Extract org and event from URL: /tournament/{org}/{event}
        parts = event_url.rstrip("/").split("/")
        org = parts[-2]
        event = parts[-1]
        api_url = (
            f"https://engarde-service.com/prog/getCompeForDisplay.php"
            f"?option=competition&organism={org}&event={event}"
            f"&lang=en&nrows=50&page=no&orderby=competitions_tournament"
            f"&order=ASC&large=E&show_test=0&cache=1"
        )
        resp = httpx.get(api_url, timeout=15)
        resp.raise_for_status()
        return parse_engarde_competitions_xml(resp.text, org=org, event=event)

    elif platform == "fourfence":
        return generate_fourfence_urls(event_url)

    elif platform == "dartagnan":
        resp = httpx.get(event_url, follow_redirects=True, timeout=15)
        resp.raise_for_status()
        return discover_dartagnan_tournament_urls(resp.text, index_url=event_url)

    else:
        raise ValueError(f"Unsupported platform: {event_url}")


# ── CLI ──────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Populate tournament result URLs from event page")
    parser.add_argument("--event-code", required=True, help="Event code (e.g., PP4-2025-2026)")
    parser.add_argument("--supabase-url", default=None, help="Supabase URL")
    parser.add_argument("--supabase-key", default=None, help="Supabase service role key")
    parser.add_argument("--dry-run", action="store_true", help="Preview only, don't update DB")
    args = parser.parse_args()

    import os

    supabase_url = args.supabase_url or os.environ.get("SUPABASE_URL", "http://127.0.0.1:54321")
    supabase_key = args.supabase_key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

    import httpx

    # 1. Fetch event from DB (all 5 URL slots — ADR-040)
    headers = {"apikey": supabase_key, "Authorization": f"Bearer {supabase_key}"}
    resp = httpx.get(
        f"{supabase_url}/rest/v1/tbl_event?txt_code=eq.{args.event_code}"
        f"&select=id_event,txt_code,url_event,url_event_2,url_event_3,url_event_4,url_event_5",
        headers=headers,
        timeout=10,
    )
    resp.raise_for_status()
    events = resp.json()
    if not events:
        print(f"ERROR: Event '{args.event_code}' not found", file=sys.stderr)
        sys.exit(1)
    event = events[0]
    slot_urls = [
        event.get(k)
        for k in ("url_event", "url_event_2", "url_event_3", "url_event_4", "url_event_5")
        if event.get(k)
    ]
    if not slot_urls:
        print(f"ERROR: Event '{args.event_code}' has no result-platform URLs", file=sys.stderr)
        sys.exit(1)

    print(
        f"Event: {event['txt_code']} → {len(slot_urls)} URL slot(s): " + ", ".join(slot_urls),
        file=sys.stderr,
    )

    # 2. Discover tournament URLs across all slots
    discovered = discover_tournament_urls_for_event(event)
    print(f"Discovered {len(discovered)} tournament URLs", file=sys.stderr)

    # 3. Fetch tournaments from DB
    resp = httpx.get(
        f"{supabase_url}/rest/v1/tbl_tournament?id_event=eq.{event['id_event']}"
        f"&select=id_tournament,txt_code,enum_weapon,enum_gender,enum_age_category,url_results",
        headers=headers,
        timeout=10,
    )
    resp.raise_for_status()
    tournaments = resp.json()
    print(f"DB has {len(tournaments)} tournaments for this event", file=sys.stderr)

    # 4. Match
    matched, unmatched = match_urls_to_tournaments(discovered, tournaments)

    # 5. Report
    new_urls = [m for m in matched if not m.get("existing_url")]
    existing = [m for m in matched if m.get("existing_url")]

    print("\nResults:", file=sys.stderr)
    print(
        f"  Matched: {len(matched)} ({len(new_urls)} new, {len(existing)} already had URL)",
        file=sys.stderr,
    )
    print(f"  Unmatched (no DB tournament): {len(unmatched)}", file=sys.stderr)

    for m in new_urls:
        print(f"  NEW: {m['weapon']} {m['gender']} {m['category']} → {m['url']}", file=sys.stderr)
    for m in existing:
        print(
            f"  SKIP: {m['weapon']} {m['gender']} {m['category']} (already has URL)",
            file=sys.stderr,
        )
    for u in unmatched:
        print(
            f"  MISS: {u['weapon']} {u['gender']} {u['category']} — {u.get('source_name', '')}",
            file=sys.stderr,
        )

    if args.dry_run:
        print("\nDRY RUN — no DB updates", file=sys.stderr)
        return

    # 6. Update DB
    updated = 0
    for m in new_urls:
        resp = httpx.patch(
            f"{supabase_url}/rest/v1/tbl_tournament?id_tournament=eq.{m['id_tournament']}",
            json={"url_results": m["url"]},
            headers={**headers, "Content-Type": "application/json", "Prefer": "return=minimal"},
            timeout=10,
        )
        if resp.status_code in (200, 204):
            updated += 1
        else:
            print(
                f"  FAIL: {m['weapon']} {m['gender']} {m['category']} — HTTP {resp.status_code}",
                file=sys.stderr,
            )

    print(f"\nUpdated {updated}/{len(new_urls)} tournament URLs", file=sys.stderr)


if __name__ == "__main__":
    main()
