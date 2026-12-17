"""
Scrape FencingTimeLive event schedule pages to extract tournament result URLs.

Parses event schedule HTML to discover individual tournament links, maps them
to our tournament code format (e.g., PPW2-V2-M-EPEE-2025-2026), and outputs
SQL UPDATE statements for tbl_tournament.url_results.

Usage:
    python -m python.tools.scrape_ftl_event_urls
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, overload

from bs4 import BeautifulSoup

# ── Tournament name → DB enum mappings (Polish + English) ──────────────────

WEAPON_MAP: dict[str, str] = {
    # Polish
    "FLORET": "FOIL",
    "SZABLA": "SABRE",
    "SZPADA": "EPEE",
    # English
    "FOIL": "FOIL",
    "SABRE": "SABRE",
    "SABER": "SABRE",
    "EPEE": "EPEE",
    "ÉPÉE": "EPEE",
}

GENDER_FEMALE = re.compile(r"KOBIET[AYE]?|WOMEN'?S?", re.IGNORECASE)
# Polish has two plural cases for "men" used in fencing-bracket naming:
#   MĘŻCZYZN    — genitive plural ("of men"), used with "kategoria N"
#   MĘŻCZYŹNI   — nominative plural ("the men"), used with "Vn" V-cat suffix
# `[ZŹ]` allows either Z (genitive root) or Ź (nominative root, with acute);
# `[IY]?` handles the optional plural-ending suffix. Plan test 5.22.1/5.22.2.
GENDER_MALE = re.compile(r"MĘŻCZY[ZŹ]N[IY]?|MEN'?S?", re.IGNORECASE)
# Plan test 5.22.3 — `GRUPY ZBIORCZE` (Polish: "collective groups") is a
# pool-round indicator used by some SPWS organizers in lieu of `MIKST`.
MIKST_PATTERN = re.compile(
    r"\bMIKS(?:T)?\b|\bMIXED\b|\bGRUPY\s+ZBIORCZE\b",
    re.IGNORECASE,
)
# Skip DE (Direct Elimination) sub-events, amateur, junior/cadet/U-age events.
# NOT skipping "Senior" — for some FTL events Senior = V0 (heuristic mapping
# below). Per user feedback 2026-05-02: case-specific, treat as V0.
SKIP_PATTERNS = re.compile(
    # English-only `Cat N DE` form: a digit-category followed by DE is the
    # old FTL final-elimination sub-event (the parent `Cat N` bracket is
    # the real result). Skip it. Does NOT match the Polish `DE kat. N`
    # form (DE precedes the digit), nor `Szpada Kobiet DE` (no preceding
    # digit). Those Polish forms are the actual scored brackets and must
    # be kept.
    r"\b(?:cat(?:egory)?\.?)\s*\d\s*DE\b|"
    r"AMATOR|TURNIEJ\b.*AMATOR|ELIMINACJ|"
    # Youth/junior tiers — never veterans. JUNIORZY/JUNIORKI Polish forms,
    # CADET/KADET, MŁODZIK (junior in Polish), and U-N brackets (U-9
    # through U-20). The U regex matches both `U10` and `U-10` shapes.
    r"\bJUNIOR(?:ZY|KI|EM|ÓW)?\b|"
    r"\bCADET\b|\bKADET\b|"
    r"\bMŁODZI[KCZ]?\b|"
    r"\bU-?\d+\b|"
    # Team brackets list teams, not individual places (ADR-105; see _TEAM_RE).
    r"\b(?:TEAM|DRU[ŻZ]YN\w*|[ÉE]QUIPE\w*|MANNSCHAFT\w*)\b",
    re.IGNORECASE,
)
SENIOR_PATTERN = re.compile(r"\bSENIOR\b", re.IGNORECASE)

# N13.1 — accurate, per-reason classification for skipped schedule entries. The old
# code lumped all of these under one `SKIP_PATTERNS` reason string ("DE / amateur /
# junior / U-age"), which mislabels e.g. an ELIMINACJE round (a pools-only qualifier).
# Each sub-pattern carries its TRUE reason so the staging/automation report is honest.
_QUALIFIER_RE = re.compile(r"ELIMINACJ", re.IGNORECASE)
_AMATEUR_RE = re.compile(r"AMATOR", re.IGNORECASE)
_DE_SUBEVENT_RE = re.compile(r"\b(?:cat(?:egory)?\.?)\s*\d\s*DE\b", re.IGNORECASE)
_JUNIOR_RE = re.compile(
    r"\bJUNIOR(?:ZY|KI|EM|ÓW)?\b|\bCADET\b|\bKADET\b|\bMŁODZI[KCZ]?\b|\bU-?\d+\b",
    re.IGNORECASE,
)
# A team bracket lists teams, not individual places, so it is never an
# individual result. FTL's MSW Manama 2025 schedule lists "Vet Team …" next to
# every "Vet-40 …" bracket; both parsed as V1 and were merged (ADR-105).
_TEAM_RE = re.compile(r"\b(?:TEAM|DRU[ŻZ]YN\w*|[ÉE]QUIPE\w*|MANNSCHAFT\w*)\b", re.IGNORECASE)


def _skip_reason(name: str) -> str | None:
    """The specific, truthful reason this schedule entry is name-skipped (N13.1),
    or None if it is not skipped. Union of these == MIKST_PATTERN ∪ SKIP_PATTERNS,
    so the kept/skipped partition is unchanged — only the reasons are now accurate."""
    if MIKST_PATTERN.search(name):
        return "mixed-gender pool (not a per-gender tournament)"
    if _QUALIFIER_RE.search(name):
        return "qualification / eliminations pool (pools-only — no DE)"
    if _AMATEUR_RE.search(name):
        return "amateur event (not scored)"
    if _DE_SUBEVENT_RE.search(name):
        return "DE sub-event (the parent bracket is the result)"
    if _JUNIOR_RE.search(name):
        return "junior / age-restricted (non-veteran)"
    if _TEAM_RE.search(name):
        return "team event (not an individual result)"
    return None


# Plan test 5.21.x — guest-event bracket detection.
# FTL event-schedule pages occasionally list brackets from a *different*
# competition that happens to be hosted on the same day at the same venue
# (e.g. "Akademickie Mistrzostwa Warszawy i Mazowsza" alongside PPW4-2024).
# Those brackets parse as weapon+gender so the rest of the pipeline ingests
# them as if they were PPW sub-tournaments; fencers who competed in BOTH
# events end up with duplicate result-rows (uq_result_fencer_tournament
# blocks commit). Guard: a real SPWS bracket name's first significant token
# is always one of WEAPON / GENDER / V-cat-marker words below. Anything else
# is a guest event — skip with a reason.
SPWS_BRACKET_FIRST_TOKEN = re.compile(
    r"^\s*(?:"
    # Polish weapons
    r"SZPADA|FLORET|SZABLA|"
    # English weapons (Épée handled via accent-insensitive prefix)
    r"EPEE|ÉPÉE|FOIL|SABRE|SABER|"
    # Gender-first English ("Men's Foil…") and gender-first Polish
    r"MEN(?:'S|S)?|WOMEN(?:'S|S)?|"
    r"KOBIET[AYĘ]?|MĘŻCZYZN[IY]?|"
    # Veteran / age-tier / format markers that may lead the bracket name;
    # category first ("V2 Szpada Mężczyzn", EVF Circuit Jabłonna 2025)
    r"V[0-4]|VET(?:ERAN[IY]?)?|SENIOR|MIXED|MIKST|"
    r"CAT(?:EGORY)?|KATEGORI[AĘ]"
    r")\b",
    re.IGNORECASE,
)

# FTL English veteran-category convention: "Vet-50" → V2, "Vet-60" → V3,
# "Vet-70" → V4, "Vet-40" → V1; bare "Vet" without number = combined-pool
# (all V-cats present; Stage 4 splits by per-fencer marker).
VET_AGE_RE = re.compile(r"\bVet[-\s]?(\d{2})\b", re.IGNORECASE)
# Two ages: "Vet-40-50", "Vet 60-70". The listing joins the age categories from
# the first age to the second.
VET_AGE_RANGE_RE = re.compile(r"\bVet[-\s]?(\d{2})\s*-\s*(\d{2})\b", re.IGNORECASE)
VET_BARE_RE = re.compile(r"\bVet\b", re.IGNORECASE)
# `Vet-ABC` (and any `Vet-<alpha>` suffix that isn't an age) is a combined-
# V-cat veterans bracket: A/B/C designate categories, NOT a specific age.
# Treat as a multi-V-cat pool — Stage 4 / s7_split_by_vcat assigns each
# fencer's V-cat from birth year.
VET_ALPHA_RE = re.compile(r"\bVet[-\s]?([A-Za-z]{2,})\b", re.IGNORECASE)
# "V3-4", "V0-4", "V2 – V4": two category marks with a dash between them. The
# second digit ends the word, so "V2-2026" is not a range.
V_RANGE_RE = re.compile(r"\bV\s*([0-4])\s*[-–]\s*V?\s*([0-4])\b", re.IGNORECASE)


def _vet_age_to_vcat(age_str: str) -> str | None:
    """Map FTL veteran age threshold to SPWS V-cat enum.

    "40" → V1, "50" → V2, "60" → V3, "70"/"80"+ → V4. Returns None if the
    threshold doesn't fit any known bucket.
    """
    try:
        n = int(age_str)
    except ValueError:
        return None
    if 40 <= n < 50:
        return "V1"
    if 50 <= n < 60:
        return "V2"
    if 60 <= n < 70:
        return "V3"
    if n >= 70:
        return "V4"
    return None


FTL_RESULTS_BASE = "https://www.fencingtimelive.com/events/results"


# ── Parsing functions ──────────────────────────────────────────────────────


@overload
def parse_event_schedule(html: str, *, with_skips: Literal[False] = False) -> list[dict]: ...
@overload
def parse_event_schedule(
    html: str, *, with_skips: Literal[True]
) -> tuple[list[dict], list[dict]]: ...
def parse_event_schedule(html: str, *, with_skips: bool = False):
    """Extract tournament links from an FTL event schedule page.

    Every entry also carries ``finished`` (its schedule row says Finished, ADR-108
    §7) and ``day`` (the ISO date of the heading it is listed under, or None).

    Default mode (`with_skips=False`): returns list of dicts ``{uuid, name}``
    for brackets that pass the skip filters (Mixed/MIKST, DE, amateur, etc.).
    Backward-compatible with existing callers (`scrape_all`, etc.).

    With `with_skips=True`: returns ``(kept, skipped)`` where each entry in
    `skipped` is ``{uuid, name, reason}``. Used by Phase 5 runner so the
    operator can verify pool-round detection in the staging summary.

    The page gives the rows (`schedule_rows`) and the skip rules decide
    (`classify_schedule`); the FTL_API reader gives its rows to the same rules
    (python/scrapers/ftl_api.py).
    """
    kept, skipped = classify_schedule(schedule_rows(html))
    if with_skips:
        return kept, skipped
    return kept


def schedule_rows(html: str) -> list[dict]:
    """The rows of an FTL event schedule page, in page order: ``{uuid, name,
    finished, day}`` for every entry, before any skip rule."""
    soup = BeautifulSoup(html, "html.parser")
    links = soup.find_all("a", href=lambda h: bool(h) and "/events/view/" in h)
    return [
        {
            "uuid": str(link["href"]).split("/events/view/")[-1],
            "name": link.get_text(strip=True),
            # ADR-108 §7: whether the row says Finished, and the day it is listed on.
            "finished": _row_finished(link),
            "day": _row_day(link),
        }
        for link in links
    ]


def classify_schedule(rows: Iterable[Mapping[str, Any]]) -> tuple[list[dict], list[dict]]:
    """The skip rules of a Tournament Events List: ``(kept, skipped)`` from its
    rows, whatever reader gave them. A skipped entry carries its ``reason``."""
    kept: list[dict] = []
    skipped: list[dict] = []
    for row in rows:
        uuid, name = row["uuid"], row["name"]
        finished, day = row["finished"], row["day"]
        reason = _skip_reason(name)
        if reason:
            skipped.append(
                {"uuid": uuid, "name": name, "reason": reason, "finished": finished, "day": day}
            )
            continue
        if not SPWS_BRACKET_FIRST_TOKEN.match(name):
            # 5.21 — guest event hosted on the same FTL schedule page;
            # see comment on SPWS_BRACKET_FIRST_TOKEN above.
            skipped.append(
                {
                    "uuid": uuid,
                    "name": name,
                    "reason": "guest event (non-SPWS bracket name)",
                    "finished": finished,
                    "day": day,
                }
            )
            continue
        twin = next((e for e in kept if e["uuid"] == uuid), None)
        if twin is not None:
            # A bracket fenced over two days is listed twice, "(Day 1)" and
            # "(Day 2)", with one link (EMW Plovdiv 2025): one link is one
            # bracket, read once (INTL.SCHED.04). The first day holds the pools
            # and the last day the direct elimination, so the row of its last
            # listed day says whether it is final (G65 R1, closing plan rev 5);
            # it is listed on that day. A row without a readable day counts as
            # later than the rows before it.
            later = twin["day"] is None or day is None or day >= twin["day"]
            if later:
                twin["finished"] = finished
            twin["day"] = max(filter(None, (twin["day"], day)), default=None)
            continue
        kept.append({"uuid": uuid, "name": name, "finished": finished, "day": day})
    return kept, skipped


def _row_finished(link) -> bool:
    """A schedule row is final when its status cell says Finished (FTL shows a
    green check and "Finished at 1:06 PM"); any other status is not."""
    row = link.find_parent("tr")
    if row is None:
        return False
    cells = row.find_all("td")
    if not cells:
        return False
    status = cells[-1]
    return (
        "Finished" in status.get_text(" ", strip=True)
        or status.find("i", class_="fa-check") is not None
    )


def _row_day(link) -> str | None:
    """The day a row is listed on: the date heading above its table
    ("Saturday October 25, 2025"), as an ISO date, or None."""
    heading = link.find_previous("h5")
    if heading is None:
        return None
    text = " ".join(heading.get_text(" ", strip=True).split())
    try:
        return datetime.strptime(text, "%A %B %d, %Y").date().isoformat()
    except ValueError:
        return None


# A pool round is never recognised by its name: whether a listing is a pool
# round is decided by the content of its results page, which lists its rounds
# (`python.scrapers.ftl.has_direct_elimination`; G65 R2, closing plan rev 5).


def parse_tournament_name(
    name: str,
) -> tuple[str, str, str] | list[tuple[str, str, str]] | None:
    """Parse a tournament name (Polish or English) into (weapon, gender, category).

    Returns:
        - tuple (weapon, gender, category) for single-category tournaments
        - list of tuples for combined categories ("Category 3 and 4")
        - None for MIKST/mixed, DE sub-events, or unparseable names
    """
    upper = name.upper()

    # Skip MIKST
    if MIKST_PATTERN.search(upper):
        return None

    # Skip DE sub-events
    if SKIP_PATTERNS.search(name):
        return None

    # Extract weapon (try longest match first to avoid "EPEE" matching inside "ÉPÉE")
    weapon = None
    for keyword, db_enum in sorted(WEAPON_MAP.items(), key=lambda x: -len(x[0])):
        if keyword in upper:
            weapon = db_enum
            break
    if weapon is None:
        return None

    # Extract gender — check WOMEN before MEN to avoid "MEN" matching inside "WOMEN"
    if GENDER_FEMALE.search(name):
        gender = "F"
    elif GENDER_MALE.search(name):
        gender = "M"
    else:
        # ADR-34 + ADR-067: a bracket with a weapon but no gender keyword
        # (the FT XML `Sexe="X"` case, e.g. Polish 'Szabla kat. 4' /
        # 'Szabla kat. 0') defaults to 'M' — exactly like the XML draft
        # writer (review_cli `gender = ctx.parsed.gender or "M"`).
        # fn_effective_gender reassigns any women to the women's ranklist at
        # query time. Weapon is confirmed above and guest-event names are
        # already filtered upstream (SPWS_BRACKET_FIRST_TOKEN), so returning
        # None here would silently drop a real scored bracket — which is why
        # the URL path previously lost PPW5 V0/V4 sabre.
        gender = "M"

    # Check for combined categories: "Category 3 and 4", "Cat 3 and 4", "Cat 3/4",
    # "Category 3 & 4" (INTL.SCHED.05: BVF names combined pools "Cat 3 and 4").
    # A comma is not a separator here: domestic "kat. 3, 4" keeps its reading.
    combined_match = re.search(
        r"\b(?:Category|Cat|kat)\.?\s*(\d)\s*(?:and|&|\+|/)\s*(\d)", name, re.IGNORECASE
    )
    if combined_match:
        cats = [f"V{combined_match.group(1)}", f"V{combined_match.group(2)}"]
        return [(weapon, gender, c) for c in cats]

    # DE-with-range: Polish `kat.0-2`, `kat. 3-4`, `kat 1-3`; English `Cat 1-3`.
    # Inclusive range. Common SPWS form for Floret/Szabla DE that combines
    # low-density V-cats.
    range_match = re.search(r"\b(?:Category|Cat|kat)\.?\s*(\d)\s*-\s*(\d)", name, re.IGNORECASE)
    if range_match:
        a, b = int(range_match.group(1)), int(range_match.group(2))
        lo, hi = min(a, b), max(a, b)
        if 0 <= lo <= 4 and 0 <= hi <= 4:
            return [(weapon, gender, f"V{i}") for i in range(lo, hi + 1)]

    # A range of two category marks: "V3-4", "V0-4", "V2 – V4" (ADR-130 §6).
    # Read as its first mark, "V1-2 Women's foil direct" was V1 by accident.
    v_range = V_RANGE_RE.search(name)
    if v_range:
        lo, hi = sorted(int(g) for g in v_range.groups())
        if lo != hi:
            return [(weapon, gender, f"V{i}") for i in range(lo, hi + 1)]

    # Check for "v0v1v2" style combined categories (e.g., "FLORET MĘŻCZYZN v0v1v2")
    v_combined = re.findall(r"v([0-4])", name, re.IGNORECASE)
    if len(v_combined) >= 2:
        return [(weapon, gender, f"V{d}") for d in v_combined]

    # Single v-prefixed digit (e.g., "SZPADA MĘŻCZYZN v2")
    if len(v_combined) == 1:
        return (weapon, gender, f"V{v_combined[0]}")

    # Two ages are the age categories between them: "Vet-40-50" is V1 and V2,
    # "Vet-40-70" is V1 to V4 (the user, 28 Nov 2026; INTL.SCHED.05b). At an EVF
    # event this is the joint pool round, and each age category has its own
    # listing. Read as its first age, it took the code of "Vet-40 Mens Foil"
    # (Budapest 2026).
    vet_range_match = VET_AGE_RANGE_RE.search(name)
    if vet_range_match:
        first, last = sorted(int(g) for g in vet_range_match.groups())
        cats = [_vet_age_to_vcat(str(age)) for age in range(first, last + 1, 10)]
        if len(cats) >= 2 and all(cats):
            return [(weapon, gender, c) for c in cats if c]

    # FTL English veteran convention: "Vet-50" / "Vet-60" / "Vet-70" / "Vet-40"
    vet_age_match = VET_AGE_RE.search(name)
    if vet_age_match:
        vcat = _vet_age_to_vcat(vet_age_match.group(1))
        if vcat:
            return (weapon, gender, vcat)

    # "Senior" → V0 (per user feedback 2026-05-02: case-specific, this dataset
    # uses Senior as the under-40 / V0 bucket).
    if SENIOR_PATTERN.search(name):
        return (weapon, gender, "V0")

    # `Vet-ABC` etc. — combined-V-cat veterans bracket where A/B/C are
    # category labels (not ages). Treat as a combined pool spanning all
    # five V-cats; Stage 4 / s7_split_by_vcat assigns each fencer's V-cat
    # from their birth year. Per user feedback 2026-05-02.
    if VET_ALPHA_RE.search(name):
        return [(weapon, gender, f"V{i}") for i in range(5)]

    # Bare "Vet [Gender] [Weapon]" (no age suffix) = V1, the base veteran
    # category (40-49). Pool rounds are emitted as "Mixed [Weapon]" not
    # "Vet [Gender]…", and the Mixed branch is skipped above via MIKST_PATTERN.
    if VET_BARE_RE.search(name):
        return (weapon, gender, "V1")

    # Extract category digit (0-4) as standalone word
    # Handle letter "O" as digit 0 (common FTL typo: "MĘŻCZYZN O WETERANI")
    cat_match = re.search(r"\b([0-4])\b", name)
    if cat_match:
        category = f"V{cat_match.group(1)}"
    elif re.search(r"\b[Oo]\b", name) and not re.search(r"\b[0-4]\b", name):
        # Standalone letter O likely means 0
        category = "V0"
    else:
        # No category specified — weapon + gender only → all V0-V4
        return [(weapon, gender, f"V{i}") for i in range(5)]

    return (weapon, gender, category)


@dataclass(frozen=True)
class NameFacts:
    """What the name of an entry says, for the content validation (ADR-130).
    `gender_word` is None for a name with no gender word: `parse_tournament_name`
    then gives "M" (ADR-067), and the validation must not take that for a fact.
    `names_a_category` is False when the name gives no age category, and the
    reader then gives each of the five. `parsed` is False for a name that
    `parse_tournament_name` does not read."""

    weapon: str | None
    gender_word: str | None
    categories: tuple[str, ...]
    names_a_category: bool
    parsed: bool


def name_facts(name: str) -> NameFacts:
    upper = name.upper()
    weapon = next(
        (
            db_enum
            for keyword, db_enum in sorted(WEAPON_MAP.items(), key=lambda x: -len(x[0]))
            if keyword in upper
        ),
        None,
    )
    if MIKST_PATTERN.search(name):
        gender_word = None
    elif GENDER_FEMALE.search(name):
        gender_word = "F"
    elif GENDER_MALE.search(name):
        gender_word = "M"
    else:
        gender_word = None
    parsed = parse_tournament_name(name)
    if parsed is None:
        return NameFacts(weapon, gender_word, (), False, False)
    categories = tuple(t[2] for t in parsed) if isinstance(parsed, list) else (parsed[2],)
    explicit = len(categories) < 5 or bool(
        V_RANGE_RE.search(name)
        or re.search(r"\b(?:Category|Cat|kat)\.?\s*\d\s*-\s*\d", name, re.IGNORECASE)
        or len(re.findall(r"v([0-4])", name, re.IGNORECASE)) >= 5
        or VET_AGE_RANGE_RE.search(name)
    )
    return NameFacts(weapon, gender_word, categories, explicit, True)


def build_tournament_code(
    event_prefix: str, weapon: str, gender: str, category: str, season: str
) -> str:
    """Build tournament code: PPW2-V2-M-EPEE-2025-2026."""
    return f"{event_prefix}-{category}-{gender}-{weapon}-{season}"


def build_result_url(uuid: str) -> str:
    """Build FTL results URL from UUID."""
    return f"{FTL_RESULTS_BASE}/{uuid}"


# ── CLI: scrape live pages and output SQL ──────────────────────────────────

EVENT_URLS: dict[str, str] = {
    "PPW2": "https://fencingtimelive.com/tournaments/eventSchedule/BC4FAB2F4A5E466DAA8FC46EB73E50F6",
    "PPW3": "https://fencingtimelive.com/tournaments/eventSchedule/D099355BC4334343949BD91172023B49",
    "PPW4": "https://fencingtimelive.com/tournaments/eventSchedule/D586C1250E8C41D3BB9B9E5772CB998F",
}

SEASON = "2025-2026"


def scrape_all() -> list[dict[str, str]]:
    """Read the Tournament Events List of each event, through the reader of the
    run (plan ftl-results-api-reader-2026-11-27 rev 8, step 11, place 15), and
    return tournament URL mappings."""
    from python.scrapers import ftl_source

    mappings = []
    with ftl_source.open_reader() as reader:
        for event_prefix, url in EVENT_URLS.items():
            print(f"Reading {event_prefix}: {url}", file=sys.stderr)
            tournaments, _skipped = reader.tournament_events_list(url)
            for t in tournaments:
                parsed = parse_tournament_name(t["name"])
                if parsed is None:
                    print(f"  SKIP: {t['name']}", file=sys.stderr)
                    continue
                # Handle combined categories (list of tuples) and single (tuple)
                entries = parsed if isinstance(parsed, list) else [parsed]
                for weapon, gender, category in entries:
                    code = build_tournament_code(event_prefix, weapon, gender, category, SEASON)
                    result_url = build_result_url(t["uuid"])
                    mappings.append(
                        {
                            "tournament_code": code,
                            "url_results": result_url,
                            "ftl_name": t["name"],
                        }
                    )
                    print(f"  {code} → {t['uuid']}", file=sys.stderr)

    return mappings


def generate_sql(mappings: list[dict[str, str]]) -> str:
    """Generate SQL UPDATE statements for tournament URLs."""
    lines = [
        "-- Phase 3: Populate tournament result URLs (scraped from FTL event schedule pages)",
        "-- PPW2/PPW3/PPW4 only; PPW1 (Opole) has no FTL event page.",
    ]
    for m in sorted(mappings, key=lambda x: x["tournament_code"]):
        lines.append(
            f"UPDATE tbl_tournament SET url_results = '{m['url_results']}'\n"
            f"WHERE txt_code = '{m['tournament_code']}';"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    mappings = scrape_all()
    print(f"\n-- {len(mappings)} tournament URLs scraped\n", file=sys.stderr)
    print(generate_sql(mappings))
