"""
FencingTimeLive (FTL) parser.

Supports two data sources:
- JSON API: /events/results/data/{EVENT_ID}
- CSV download: /events/results/download/{EVENT_ID}

Name format quirk: Some FTL tournaments (e.g., BVF) include age category
markers in names like "ATANASSOW 2 Aleksander". The parser strips these.
"""

from __future__ import annotations

import csv
import io
import re

from python.pipeline.vcat_marker import split_name_marker

# Pattern matches a standalone digit (age category) between surname and first name
# e.g., "ATANASSOW 2 Aleksander" → groups: ("ATANASSOW", "Aleksander")
_CATEGORY_RE = re.compile(r"^(\S+)\s+\d+\s+(.+)$")
# Pattern matches a "(N)" or "(VN)" suffix at the end ("PRZYKŁADOWSKA Anna (1)",
# "KORONA Przemyslaw (V2)"). FTL combined-pool events use this form to tag each
# fencer's V-cat; the lettered form is the Veteran Irish Open's (FTL.NAME.01).
_SUFFIX_CATEGORY_RE = re.compile(r"^(.+?)\s+\(V?(\d+)\)\s*$", re.IGNORECASE)


def _clean_name(raw_name: str) -> str:
    """Strip age category marker from FTL name format.

    Handles three forms:
      "ATANASSOW 2 Aleksander"     → "ATANASSOW Aleksander"   (mid-name)
      "PRZYKŁADOWSKA Anna (1)"      → "PRZYKŁADOWSKA Anna"      (suffix)
      "KORONA Przemyslaw (V2)"     → "KORONA Przemyslaw"       (lettered suffix)
      "ATANASSOW Aleksander"       → "ATANASSOW Aleksander"   (no marker)

    The marker itself is age-category info; for downstream matching we want
    the bare name. Birth-year-based V-cat assignment happens in
    python.pipeline.age_split, not from these markers.
    """
    raw = raw_name.strip()
    m = _CATEGORY_RE.match(raw)
    if m:
        return f"{m.group(1)} {m.group(2)}"
    m2 = _SUFFIX_CATEGORY_RE.match(raw)
    if m2:
        return m2.group(1).strip()
    return raw


def _parse_place(place_str: str) -> int | None:
    """Parse FTL place string, stripping tie indicator.

    "1" → 1, "3T" → 3, "52T" → 52, "DNS"/"DNF" → None, "" → None
    """
    digits = re.sub(r"[A-Za-z]", "", place_str or "").strip()
    if not digits:
        return None
    return int(digits)


def _is_walkover(rows: list[dict], key: str = "place") -> bool:
    """ADR-066, amended by ADR-130 §7: a walkover is one fencer whose place is
    empty. A lone fencer with a place text ("DNF", "DNS", "DNQ") did not finish
    and gets no result (the user, 16 Dec 2026: "DNF - did not finished. no
    result")."""
    return len(rows) == 1 and not str(rows[0].get(key) or "").strip()


def parse_ftl_json(data: list[dict]) -> list[dict]:
    """Parse FTL JSON API response into standardized result list.

    Args:
        data: List of dicts from /events/results/data/{EVENT_ID}

    Returns:
        List of dicts with keys: fencer_name, place, country

    ADR-066: walkover semantics. FTL emits `place: null` for "Finished"
    brackets where only one fencer registered (no fencing happened, no
    ranking computed). When the bracket has exactly one non-`excluded`
    entry, treat the missing place as place=1 (the lone competitor wins
    by default). Threshold gating then happens upstream via
    `int_min_participants_ppw` / `_evf`. ADR-130 §7: only an empty place is
    a walkover; a place text such as "DNF" is no result (`_is_walkover`).
    """
    non_excluded = [e for e in data if not e.get("excluded")]
    is_walkover = _is_walkover(non_excluded)
    results = []
    for entry in non_excluded:
        place = _parse_place(str(entry.get("place") or ""))
        if place is None:
            if is_walkover:
                place = 1
            else:
                continue
        results.append(
            {
                "fencer_name": _clean_name(entry["name"]),
                "place": place,
                "country": entry.get("country", ""),
            }
        )
    return results


# The marker convention has ONE owner (ADR-080 §1, amended 2026-09-12); this
# module reads it rather than restating it. The local pattern it replaces
# required a single-token surname (`^(\S+)`), which silently dropped the marker
# for a two-word surname and put that fencer in the wrong category split —
# ALONSO ESCOBAR Javier is a live PEW5-2026-2027 registrant, so this is not
# hypothetical. It also accepted any digit run; a V-category is 0-4 (ADR-010),
# and a "7" is not a marker to be honoured.


def parse_ftl_with_marker(data: list[dict]) -> list[dict]:
    """Parse FTL JSON preserving the per-fencer age-category marker.

    Returns rows with keys: fencer_name (cleaned), place, country, marker.
    `marker` is the integer digit found between surname and given name (e.g.
    '1' for V1, '2' for V2), or None when no marker is present. Combined-
    category re-split logic in python/tools/refix_combined_pools.py keys off
    this marker.
    """
    # ADR-066: walkover semantics — see parse_ftl_json above.
    non_excluded = [e for e in data if not e.get("excluded")]
    is_walkover = _is_walkover(non_excluded)
    results = []
    for entry in non_excluded:
        raw = entry["name"].strip()
        parts = split_name_marker(raw)
        if parts:
            surname, digit, given = parts
            cleaned = f"{surname} {given}"
            marker = int(digit)
        else:
            cleaned = raw
            marker = None
        place = _parse_place(str(entry.get("place") or ""))
        if place is None and is_walkover:
            place = 1
        results.append(
            {
                "fencer_name": cleaned,
                "place": place,
                "country": entry.get("country", ""),
                "marker": marker,
            }
        )
    return results


_FTL_RESULTS_URL_RE = re.compile(
    r"fencingtimelive\.com/(?:events/results(?:/data)?|tournaments/eventSchedule)/([0-9A-F]{32})",
    re.IGNORECASE,
)
_FTL_DATE_RE = re.compile(
    r"\b(January|February|March|April|May|June|July|"
    r"August|September|October|November|December)\s+"
    r"(\d{1,2}),?\s+(\d{4})\b"
)
_FTL_WEAPON_HINTS = {
    "SABRE": ("szabla", "sabre"),
    "FOIL": ("floret", "foil"),
    "EPEE": ("szpada", "epee", "épée", "epeé"),
}


def extract_ftl_uuid(url: str) -> str | None:
    """Extract the 32-char hex UUID from any FTL URL pattern."""
    m = _FTL_RESULTS_URL_RE.search(url or "")
    return m.group(1).upper() if m else None


_DE_ROUND_LINK = re.compile(r'href="[^"]*/tableaus/scores/', re.IGNORECASE)


def has_direct_elimination(html: str) -> bool:
    """True iff an FTL results page lists a direct-elimination round.

    FTL lists a listing's rounds as links: ``/pools/scores/{uuid}/{round}`` for
    a pool round and ``/tableaus/scores/{uuid}/{round}`` for a DE round. A page
    with no tableau round has no DE bouts: it is a pools-only round and never
    a result, whatever the listing is called (the user's rule of 4 Nov 2026;
    closing plan rev 5, G65 R2). The word alone, in a note or a title, is not a
    round. One rule for the domestic and the international route."""
    return _DE_ROUND_LINK.search(html) is not None


def fetch_ftl_event_metadata(url: str, http_client) -> dict | None:
    """Fetch an FTL `/events/results/{UUID}` page and extract:

    - `date`: ISO date string `YYYY-MM-DD` of the event.
    - `weapon`: 'EPEE' / 'FOIL' / 'SABRE' if recognised in the title.
    - `title`: the page <title> raw text.

    Returns None on fetch failure / 404 / no recognisable date. Caller is
    responsible for closing `http_client`. The function only does GET — no
    auth handshake — so the caller must pass an already-authed client.
    """
    import datetime

    uuid = extract_ftl_uuid(url)
    if not uuid:
        return None
    # Preserve the URL form: an eventSchedule UUID lives in a different space
    # from a results UUID, so rewriting eventSchedule → /events/results/ would
    # 302 to the login wall. Default to the results path for bare/unknown forms.
    if "/tournaments/eventschedule/" in (url or "").lower():
        page_url = f"https://www.fencingtimelive.com/tournaments/eventSchedule/{uuid}"
    else:
        page_url = f"https://www.fencingtimelive.com/events/results/{uuid}"
    try:
        r = http_client.get(page_url)
    except Exception:
        return None
    if r.status_code != 200:
        return None

    title_m = re.search(r"<title>([^<]+)</title>", r.text)
    title = title_m.group(1).strip() if title_m else ""

    date_m = _FTL_DATE_RE.search(r.text)
    if not date_m:
        return None
    month_name, day, year = date_m.groups()
    try:
        d = datetime.datetime.strptime(f"{month_name} {day} {year}", "%B %d %Y").date()
    except ValueError:
        return None

    title_low = title.lower()
    weapon: str | None = None
    for w, hints in _FTL_WEAPON_HINTS.items():
        if any(h in title_low for h in hints):
            weapon = w
            break

    return {
        "date": d.isoformat(),
        "weapon": weapon,
        "title": title,
    }


def parse_ftl_csv(csv_text: str) -> list[dict]:
    """Parse FTL CSV download into standardized result list.

    CSV columns: Place, Name, Club(s), Division, Country
    """
    results = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        results.append(
            {
                "fencer_name": _clean_name(row["Name"]),
                "place": _parse_place(row["Place"]),
                "country": row.get("Country", ""),
            }
        )
    return results


# =============================================================================
# IR factory functions (Phase 1 / part 2 — ADR-050)
#
# parse_json / parse_csv emit ParsedTournament. The legacy parse_ftl_*
# functions above remain for existing callers (audit_results.py,
# scrape_tournament.py) until Phase 6 collapses them.
# =============================================================================


def _detect_weapon_from_title(title: str | None) -> str | None:
    """Extract EPEE/FOIL/SABRE from the FTL page title, or None."""
    if not title:
        return None
    title_low = title.lower()
    for weapon, hints in _FTL_WEAPON_HINTS.items():
        if any(h in title_low for h in hints):
            return weapon
    return None


def _split_name_and_marker(raw: str) -> tuple[str, str | None]:
    """Split an FTL name into (cleaned_name, age_marker).

    Combined-pool FTL events tag each fencer's V-cat with a digit between
    surname and given name ("ATANASSOW 2 Aleksander") or in a parenthesised
    suffix ("PRZYKŁADOWSKA Anna (1)"). The IR keeps the marker as
    raw_age_marker (string); the cleaned name drops it for matching.
    """
    raw = raw.strip()
    parts = split_name_marker(raw)
    if parts:
        surname, digit, given = parts
        return f"{surname} {given}", digit
    # Suffix form like "PRZYKŁADOWSKA Anna (1)". Kept because it is what OUR OWN
    # exporter produced until 2026-09-12, so historical files still read back;
    # new files carry the mid-name form the canonical writer emits.
    m2 = _SUFFIX_CATEGORY_RE.match(raw)
    if m2:
        return m2.group(1).strip(), m2.group(2)
    return raw, None


def parse_json(
    data: list[dict],
    source_url: str | None = None,
    title: str | None = None,
):
    """Parse FTL JSON API response into a ParsedTournament.

    Each entry's stable `id` field (32-char hex) becomes the native
    source_row_id as ``f"ftl:{id}"``. Entries flagged ``excluded=True``
    are dropped at parse time.

    ADR-066: when a bracket has exactly one non-`excluded` entry and
    its place is null/empty, treat it as a walkover (place=1). Threshold
    gating then decides whether the bracket counts (per the season's
    `int_min_participants_ppw`/`_evf`).
    """
    from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind

    non_excluded = [e for e in data if not e.get("excluded")]
    is_walkover = _is_walkover(non_excluded)
    results: list[ParsedResult] = []
    for entry in non_excluded:
        # FTL emits empty/"DNS"/"DNF" `place` for fencers who didn't finish —
        # skip them; they don't contribute to scoring. Single-competitor
        # walkover is the one exception (see docstring).
        place = _parse_place(str(entry.get("place") or ""))
        if place is None:
            if is_walkover:
                place = 1
            else:
                continue

        cleaned_name, marker = _split_name_and_marker(entry["name"])
        country = entry.get("country") or None
        native_id = entry.get("id")

        results.append(
            ParsedResult(
                source_row_id=f"ftl:{native_id}"
                if native_id
                else _synthetic_for(len(results) + 1, place, cleaned_name),
                fencer_name=cleaned_name,
                place=place,
                fencer_country=country,
                raw_age_marker=marker,
            )
        )

    return ParsedTournament(
        source_kind=SourceKind.FTL,
        results=results,
        raw_pool_size=len(results),
        weapon=_detect_weapon_from_title(title),
        source_url=source_url,
    )


def parse_csv(
    csv_text: str,
    source_url: str | None = None,
    title: str | None = None,
):
    """Parse FTL CSV download into a ParsedTournament.

    CSV has no stable IDs, so each row gets a synthetic ID via
    ``make_synthetic_id(SourceKind.FTL, row_index, place, name)``.
    """
    from python.pipeline.ir import (
        ParsedResult,
        ParsedTournament,
        SourceKind,
        make_synthetic_id,
    )

    rows = list(csv.DictReader(io.StringIO(csv_text)))
    is_walkover = _is_walkover(rows, "Place")
    results: list[ParsedResult] = []
    for i, row in enumerate(rows, start=1):
        # FTL emits empty/"DNS"/"DNF" `place` for fencers who didn't finish —
        # skip them; they don't contribute to scoring. Single-competitor
        # walkover is the one exception (see parse_json / ADR-066).
        place = _parse_place(row["Place"])
        if place is None:
            if is_walkover:
                place = 1
            else:
                continue

        cleaned_name, marker = _split_name_and_marker(row["Name"])
        country = row.get("Country") or None

        results.append(
            ParsedResult(
                source_row_id=make_synthetic_id(
                    SourceKind.FTL,
                    row_index=i,
                    place=place,
                    name=cleaned_name,
                ),
                fencer_name=cleaned_name,
                place=place,
                fencer_country=country,
                raw_age_marker=marker,
            )
        )

    return ParsedTournament(
        source_kind=SourceKind.FTL,
        results=results,
        raw_pool_size=len(results),
        weapon=_detect_weapon_from_title(title),
        source_url=source_url,
    )


def _synthetic_for(row_index: int, place: int, name: str) -> str:
    """Synthetic-ID fallback for FTL JSON entries that somehow lack an `id` field."""
    from python.pipeline.ir import SourceKind, make_synthetic_id

    return make_synthetic_id(SourceKind.FTL, row_index=row_index, place=place, name=name)
