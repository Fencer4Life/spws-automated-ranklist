"""
Is this source URL the event? — the URL-identity check for event result slots.

doc/plans/international-data-repair-batch-1-2026-10-01.html: before an event's
results are re-ingested from its organiser's pages, every URL in its result
slots (FR-98, `tbl_event.url_event..url_event_5`) must be that event. Three
things are compared with the event row:

  * date    — a date shown by the source lies within the event's dates,
              one day either side;
  * name    — the source names the event: its city (any alias in
              city_aliases.yaml), its country, a championship's own name
              ("World Championships" for MSW), or two distinctive words of the
              event's name. Organisers' pages often omit the city ("EVF
              Circuit in Poland", "BVF 6 Weapon International 2026"); when a
              page gives none of these, a person may confirm the name
              (`name_confirmed`), never the date or the weapons;
  * weapons — every weapon of the event is found at its sources, counted over
              all of them (an event split over one URL per day passes).

A source that shows no date, no weapon or no name cannot be checked and is
refused: the check fails closed. Stage 7 (url_validation.py) checks each
bracket against its tournament; it cannot catch a whole wrong event, because
Phase 5 stamps the event's own date on a bracket whose source has none.

Readers are per platform, from the HTML a URL serves:
  * FTL event schedule — <title>, "Month D, YYYY" day headings, bracket names;
  * Ophardt (fencingworldwide) — <h1>, "dd.mm." dates whose year comes from a
    competition's results page ("Last transmission: 02.05.2026"), passed as
    `competitions`; the number in the URL is Ophardt's season, not the year;
  * Engarde — `.tounament-title`; the page builds its competition list in
    JavaScript, so the dates, weapons and city come from the list it loads
    (getCompeForDisplay, passed as `competitions`); without it the page has
    no date and is refused;
  * anything else (4fence, d'Artagnan, ...) — <title> and the text, with the
    generic date and weapon patterns.

Tests: python/tests/test_source_identity.py (REPAIR.URL.01, REPAIR.URL.02, REPAIR.URL.03).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from bs4 import BeautifulSoup

from python.pipeline.weapon_words import find_weapons
from python.pipeline.weapon_words import fold as _fold


@dataclass(frozen=True)
class SourceIdentity:
    """What a source page says about itself."""

    url: str
    title: str
    text: str
    dates: frozenset[date]
    weapons: frozenset[str]


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_MONTHS: dict[str, int] = {}
for _num, _names in enumerate(
    [
        "january jan janvier januar gennaio enero stycznia januari",
        "february feb fevrier februar febbraio febrero lutego februari",
        "march mar mars marz marzo marca",
        "april apr avril aprile abril kwietnia",
        "may mai maggio mayo maja maj",
        "june jun juin juni giugno junio czerwca",
        "july jul juillet juli luglio julio lipca",
        "august aug aout agosto sierpnia augusti",
        "september sep sept septembre settembre septiembre wrzesnia",
        "october oct octobre oktober ottobre octubre pazdziernika",
        "november nov novembre noviembre listopada",
        "december dec decembre dezember dicembre diciembre grudnia",
    ],
    start=1,
):
    for _n in _names.split():
        _MONTHS[_n] = _num
_MONTH_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))

_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_NUMERIC = re.compile(r"\b(\d{1,2})([./])(\d{1,2})\2(\d{4})\b")
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}})\.?\s+({_MONTH_RE})\.?\s+(\d{{4}})\b")
_MONTH_DAY_YEAR = re.compile(rf"\b({_MONTH_RE})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b")
_DAY_MONTH_NO_YEAR = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(?!\d)")

_CODE_LETTERS = {"e": "EPEE", "f": "FOIL", "s": "SABRE"}


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str, url_year: int | None = None) -> set[date]:
    """Every date the text shows, in the formats the platforms use.

    A numeric dd/mm/yyyy is also read as mm/dd/yyyy when that is a valid date:
    the check compares against a known date, so the extra reading only matters
    when it falls within the event's days.
    """
    folded = _fold(text)
    found: set[date] = set()
    for y, m, d in _ISO.findall(folded):
        if (v := _safe_date(int(y), int(m), int(d))) is not None:
            found.add(v)
    for a, sep, b, y in _NUMERIC.findall(folded):
        if (v := _safe_date(int(y), int(b), int(a))) is not None:
            found.add(v)
        if sep == "/" and (v := _safe_date(int(y), int(a), int(b))) is not None:
            found.add(v)
    for d, mon, y in _DAY_MONTH_YEAR.findall(folded):
        if (v := _safe_date(int(y), _MONTHS[mon], int(d))) is not None:
            found.add(v)
    for mon, d, y in _MONTH_DAY_YEAR.findall(folded):
        if (v := _safe_date(int(y), _MONTHS[mon], int(d))) is not None:
            found.add(v)
    if url_year is not None:
        for d, m in _DAY_MONTH_NO_YEAR.findall(folded):
            if (v := _safe_date(url_year, int(m), int(d))) is not None:
                found.add(v)
    return found


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------


def _title_tag(soup: BeautifulSoup) -> str:
    return soup.title.get_text(strip=True) if soup.title else ""


def read_source_identity(url: str, html: str, competitions: str | None = None) -> SourceIdentity:
    """Read a source page's own name, dates and weapons, by platform.

    `competitions` is an Engarde tournament's competition list (the
    getCompeForDisplay XML its page loads); the page alone has no date.
    """
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    host = url.lower()

    if "fencingtimelive.com" in host and "/tournaments/eventschedule/" in host:
        from python.tools.scrape_ftl_event_urls import parse_event_schedule

        kept, skipped = parse_event_schedule(html, with_skips=True)
        names = " ".join(e["name"] for e in kept + skipped)
        return SourceIdentity(
            url=url,
            title=_title_tag(soup),
            text=text,
            dates=frozenset(find_dates(text)),
            weapons=frozenset(find_weapons(names)),
        )

    if "fencingworldwide.com" in host or "ophardt" in host:
        # The page prints "dd.mm." only, and the number in its URL is
        # Ophardt's season, not the year (Chania, 2 May 2026, is 32819-2025).
        # A results page, passed as `competitions`, fixes the year from when
        # its results were transmitted; without one the page has no date
        # (REPAIR.URL.03).
        from python.scrapers.ophardt import resolve_day_month, transmission_date

        anchor = transmission_date(competitions) if competitions else None
        dates: set[date] = set()
        if anchor is not None:
            # The anchor is one competition's; the event's other days fall
            # within the week after it, never in another edition.
            latest = anchor + timedelta(days=7)
            for d, m in _DAY_MONTH_NO_YEAR.findall(_fold(text)):
                try:
                    dates.add(resolve_day_month((int(d), int(m)), latest))
                except ValueError:
                    continue
        h1 = soup.find("h1")
        return SourceIdentity(
            url=url,
            title=h1.get_text(" ", strip=True) if h1 else _title_tag(soup),
            text=text,
            dates=frozenset(dates),
            weapons=frozenset(find_weapons(text)),
        )

    if "engarde" in host:
        t = soup.select_one(".tounament-title")
        dates, weapons, places = set(), set(), set()
        if competitions:
            from python.scrapers.engarde import competition_list_facts

            dates, weapons, places = competition_list_facts(competitions)
        return SourceIdentity(
            url=url,
            title=t.get_text(" ", strip=True) if t else _title_tag(soup),
            text=" ".join([text, *sorted(places)]),
            dates=frozenset(dates or find_dates(text)),
            weapons=frozenset(weapons or find_weapons(text)),
        )

    return SourceIdentity(
        url=url,
        title=_title_tag(soup),
        text=text,
        dates=frozenset(find_dates(f"{_title_tag(soup)} {text}")),
        weapons=frozenset(find_weapons(f"{_title_tag(soup)} {text}")),
    )


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------


def event_weapons(event: dict) -> set[str]:
    """The event's weapons: `arr_weapons`, else a PEW code's letters (ADR-046),
    else all three. The user, 29 Nov 2026: "An event with no weapons means ALL
    WEAPONS" (plan ftl-results-api-reader rev 11, I105). The column stays
    blank; this one reader gives each place of the pipeline the rule."""
    stored = event.get("arr_weapons") or []
    if stored:
        return {str(w).upper() for w in stored}
    m = re.match(r"PEW\d+([efs]+)-", str(event.get("txt_code") or ""))
    return {_CODE_LETTERS[c] for c in m.group(1)} if m else set(_CODE_LETTERS.values())


_WEAPON_LETTERS = {w: c for c, w in _CODE_LETTERS.items()}


def code_with_weapons(code: str, weapons) -> str:
    """The event code of ADR-046 for `weapons`, as fn_event_code_with_weapons
    gives it (plan ftl-results-api-reader rev 9, 03.11, Q18 B): a code whose
    first part ends with weapon letters gets the letters of the weapons, in
    alphabetical order (the rule of pgTAP 71.5); any other code stays (MSW,
    IMEW, PPW1)."""
    head, sep, rest = code.partition("-")
    m = re.fullmatch(r"(.*\d)[efs]+", head)
    if m is None:
        return code
    letters = sorted(
        {_WEAPON_LETTERS[str(w).upper()] for w in weapons if str(w).upper() in _WEAPON_LETTERS}
    )
    return f"{m.group(1)}{''.join(letters)}{sep}{rest}"


def header_change(event: dict, listings) -> dict | None:
    """The change of the event header that the listings read ask for (plan
    ftl-results-api-reader rev 9, 03.11, Q18 B), or None. A listing of a weapon
    that the event does not have and that no second event on one of the same
    result links names (step 14 already skipped those) is a weapon of the
    event: its weapons get it, and its code the letter (`code_with_weapons`).
    The user, 29 Nov 2026: "add sabre and change the event code to reflect
    it"."""
    # No weapons and no letters: all weapons (I105), so nothing is added.
    have = event_weapons(event)
    read = {
        str(r.get("weapon") or "").upper()
        for r in listings
        if str(r.get("weapon") or "").upper() in _WEAPON_LETTERS
    }
    added = sorted(read - have)
    if not added:
        return None
    weapons = sorted(have | read)
    old = str(event["txt_code"])
    return {
        "old_code": old,
        "new_code": code_with_weapons(old, weapons),
        "weapons": weapons,
        "added": added,
    }


def _as_date(v) -> date | None:
    if v is None or isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _city_names(city: str) -> set[str]:
    """The event's city and every alias of it, folded."""
    from python.pipeline.url_validation import _load_city_aliases

    folded = _fold(city)
    aliases = _load_city_aliases()
    canonical = aliases.get(folded, folded)
    return {folded, canonical} | {a for a, c in aliases.items() if c == canonical}


_COUNTRY_NAMES = [
    "poland polska pologne polen pol",
    "great britain|united kingdom|england|britain|british|gbr",
    "germany deutschland allemagne ger deu",
    "austria osterreich autriche aut",
    "bulgaria bulgarie bul bgr",
    "bahrain bahrein brn bhr",
    "france fra",
    "sweden sverige suede swe",
    "ireland eire irlande irl",
    "belgium belgique belgie belgien bel",
    "hungary magyarorszag hongrie ungarn hun",
    "spain espana espagne esp",
    "italy italia italie ita",
    "czechia|czech republic|cesko|cze",
    "netherlands|nederland|pays-bas|ned|nld",
    "switzerland suisse schweiz svizzera sui che",
    "portugal por",
    "croatia hrvatska cro hrv",
    "slovakia slovensko svk",
    "georgia sakartvelo geo",
]


def _country_names(country: str) -> set[str]:
    """Every name and code of the event's country, folded."""
    folded = _fold(country)
    for line in _COUNTRY_NAMES:
        names = line.split("|") if "|" in line else line.split()
        if folded in names:
            return set(names)
    return {folded} if folded else set()


_GENERIC_WORDS = {
    "evf",
    "circuit",
    "veterans",
    "veteran",
    "veteranen",
    "veterans'",
    "vet",
    "fencing",
    "international",
    "open",
    "tournament",
    "event",
    "cup",
    "coupe",
    "puchar",
    "the",
    "and",
    "of",
    "in",
    "des",
    "de",
    "du",
    "la",
    "le",
    "der",
    "die",
}


def _distinctive_words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{5,}", _fold(s)) if w not in _GENERIC_WORDS}


def _has_word(haystack: str, name: str) -> bool:
    return bool(name) and re.search(rf"\b{re.escape(name)}\b", haystack) is not None


def _names_the_event(event: dict, ident: SourceIdentity) -> bool:
    """Whether the source names the event: city, country, championship or name."""
    haystack = _fold(f"{ident.title} {ident.text}")
    city = str(event.get("txt_location") or "")
    if city and any(_has_word(haystack, n) for n in _city_names(city)):
        return True
    country = str(event.get("txt_country") or "")
    m = re.search(r"\(([A-Z]{3})\)", str(event.get("txt_name") or ""))
    countries = _country_names(country) | (_country_names(m.group(1)) if m else set())
    # The title only, and full names only: a results page lists every
    # fencer's country code, so "POL" is on any page with a Polish fencer.
    if any(_has_word(_fold(ident.title), n) for n in countries if len(n) > 3):
        return True
    from python.pipeline.db_connector import derive_tourn_type_from_event_code

    kind = derive_tourn_type_from_event_code(str(event.get("txt_code") or ""))
    title = _fold(ident.title)
    if "champion" in title and (
        (kind == "MSW" and "world" in title) or (kind == "MEW" and "europe" in title)
    ):
        return True
    return (
        len(_distinctive_words(str(event.get("txt_name") or "")) & _distinctive_words(ident.title))
        >= 2
    )


def check_event_sources(
    event: dict, idents: list[SourceIdentity], *, name_confirmed: bool = False
) -> dict[str, list[str]]:
    """Problems per URL, plus key "*" for the weapons counted over all URLs.

    An empty dict means every source is the event. `name_confirmed` means a
    person has confirmed that the sources are this event; the name is then not
    checked, the date and the weapons still are.
    """
    problems: dict[str, list[str]] = {}
    start = _as_date(event.get("dt_start"))
    end = _as_date(event.get("dt_end")) or start
    city = str(event.get("txt_location") or "")

    for ident in idents:
        own: list[str] = []
        if start is None:
            own.append("the event has no start date to compare")
        elif not ident.dates:
            own.append("the source shows no date")
        elif end is not None and not any(
            start - timedelta(days=1) <= d <= end + timedelta(days=1) for d in ident.dates
        ):
            shown = ", ".join(str(d) for d in sorted(ident.dates)[:4])
            own.append(f"the source is dated {shown}; the event is {start} to {end}")
        if not name_confirmed and not _names_the_event(event, ident):
            own.append(
                f"the source ({ident.title!r}) names neither {city or 'the city'}, "
                "its country nor the event"
            )
        if own:
            problems[ident.url] = own

    wanted = event_weapons(event)
    held = set().union(*(i.weapons for i in idents)) if idents else set()
    if not wanted:
        problems["*"] = ["the event has no weapons to compare"]
    elif missing := sorted(wanted - held):
        problems["*"] = [f"no source holds {', '.join(missing)}"]
    return problems
