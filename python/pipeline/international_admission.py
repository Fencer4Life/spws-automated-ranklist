"""International admission — who an international result belongs to (ADR-106).

One module decides every row of an international event (PEW, MEW, MSW, PSW,
the IMEW and IMSW codes included), for every ingestion path: the Phase 5
pipeline (``s6_resolve_identity``), the plugin pipeline (``ResolveFencers``),
the Admin per-tournament scrape (``resolve_tournament_results``) and the daily
EVF sync. The rule, decided by the user on 2 October 2026:

1. **Identity.** SURNAME, first given name and age category: exactly one roster
   fencer whose surname and first given name equal the source's (Polish letters
   folded, a second given name dropped) and whose birth year fits the bracket's
   category — **and** who has a PPW or MPW result in any season. Stored,
   whatever country the source prints. Not a fuzzy score: a typo or another
   first name is not the same person.
2. **A row printed POL** (ADR-129, signed 15 December 2026) is matched in
   four steps, and the first step that gives exactly one fencer ends the
   search: exact identity (no SPWS start needed), a stored and unrevoked
   alias, exactly one registration of any event (the two name words
   reversed fit too), and the matcher's link when the alias checker says
   "same person" (the printed name is then the alias to write). No match is
   NEW: the ingest makes a fencer, from the registration when one fits, else
   from the source with an estimated birth year. A POL row is never PENDING.
   Its third value is the birth year when one is known (the source's, else
   the declared year of its one registration): a confirmed fencer then fits
   only with the same year (D10 A, "we always compare SURNAME Name BY").
3. **Rejected.** Every other row with no identity to an SPWS starter. It
   never makes a fencer.

At an FIE event (MSW, PSW, the IMSW code; amendment of 17 October 2026) a
national federation enters its fencers, so two things change: a row printed
POL that is exactly one roster fencer is stored without an SPWS start, and a
user-confirmed, unrevoked alias counts as identity. A merely recorded alias
does not: the stage-time flush records every pair it writes, the doubtful ones
too. EVF events are unchanged.

The federation the source printed is the result's evidence
(``tbl_result.txt_entered_for``), folded to three letters.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from python.matcher.fuzzy_match import (
    _birth_year_contradicts,  # pyright: ignore[reportPrivateUsage]
    birth_year_matches_category,
    canonicalize_scraped_name,
    find_best_match,
    fold_diacritics,
)
from python.pipeline import organizers as _organizers
from python.pipeline.name_classify import classify_alias_pair

# ADR-129 R17 (17 Dec 2026): the age category of a fencer. One category for a
# bracket of one age category, or for a row with an age mark. Two or more for
# a row with no age mark in a bracket that holds two or more: the birth year
# then fits when it fits one of them.
Category = str | Sequence[str] | None

STORED = "STORED"
PENDING = "PENDING"  # ADR-106 §2; since ADR-129 no row of admit() is PENDING
REJECTED = "REJECTED"
NEW = "NEW"  # ADR-129 §2: a row printed POL that no step matched

# The steps of ADR-129 §1, in order.
EXACT, ALIAS, REGISTRATION, FUZZY = "exact", "alias", "registration", "fuzzy"

# Why a row is not stored. None names a fencer, so a refusal's public summary
# counts them (ADR-119 G60 A).
NO_SPWS_START = "identity, no SPWS start"
TWO_FIT = "two roster fencers fit"
NO_MATCH = "no identity match"
REASONS = (TWO_FIT, NO_MATCH, NO_SPWS_START)

_FEDERATION_FOLD = {"PL": "POL"}
_FEDERATION = re.compile(r"[A-Z]{3}")

# The FIE's tournament types (MSW, the IMSW code included, and PSW, ADR-008),
# from the organizer registry (ADR-119 §2). Their entries come from the
# national federations, at most 4 per individual bracket.
FIE_TYPES = _organizers.fie_like_types()
FIE_MAX_PER_FEDERATION = 4


@dataclass(frozen=True)
class Admission:
    """One row's decision: the fencer stored (STORED), a new fencer to make
    (NEW, ADR-129 §2), or nobody (REJECTED).

    ``step`` is the step of ADR-129 §1 that decided a POL row (None for the
    rule of ADR-106 §1, and for a NEW row from the source). ``alias`` is the
    printed name to write as an alias after a fuzzy link. ``fencer`` is the
    data of a NEW row's registration: surname, first name, declared birth
    year and gender; None when the source gives them."""

    decision: str
    id_fencer: int | None
    confidence: float
    entered_for: str | None
    reason: str
    step: str | None = None
    alias: str | None = None
    fencer: dict | None = None
    # D10 A: the known birth year of the row, when the ingest must write it:
    # for a stored fencer whose own year is an estimate or unknown, and for a
    # NEW fencer of a row whose source gives the year.
    birth_year: int | None = None
    # D14 (15 Dec 2026): the year declared at registration, in the bracket's
    # category, replaces the confirmed year of the one fencer with this name.
    overwrites_confirmed: bool = False


def fold_federation(country: str | None) -> str | None:
    """The three-letter federation a source printed, upper case, PL → POL;
    None for an empty cell or anything that is not three letters (the
    stored ``txt_entered_for`` admits nothing else)."""
    code = (country or "").strip().upper()
    code = _FEDERATION_FOLD.get(code, code)
    return code if _FEDERATION.fullmatch(code) else None


def roster_nationality(country: str | None) -> str:
    """A new roster fencer's ``txt_nationality`` (FR-172): the source's
    three-letter code, PL folded to POL; POL when the source printed none or
    something that is not a code. The column admits three capitals only."""
    return fold_federation(country) or "POL"


def _words(text: str) -> list[str]:
    return fold_diacritics(canonicalize_scraped_name(text)).upper().split()


def _cats(category: Category) -> tuple[str, ...]:
    """The categories of ``category`` as a tuple; none for None."""
    if category is None:
        return ()
    return (category,) if isinstance(category, str) else tuple(category)


def _fits(birth_year: int | None, category: Category, season_end_year: int) -> bool:
    """The birth year fits the category of the fencer (one of them, when the
    bracket holds two or more and the row has no age mark, ADR-129 R17). EVF
    categories go by calendar year, so the year before the season's end year
    is accepted too (an autumn event). An unknown birth year cannot confirm
    the category."""
    if birth_year is None:
        return False
    return any(
        birth_year_matches_category(birth_year, c, y)
        for c in _cats(category)
        for y in (season_end_year, season_end_year - 1)
    )


def _contradicts(fencer: dict, category: Category, season_end_year: int) -> bool:
    """The confirmed birth year of the fencer puts him outside each category
    of ``category``. An unknown or estimated year contradicts nothing."""
    cats = _cats(category)
    if not cats:
        return False
    return all(_birth_year_contradicts(fencer, c, season_end_year) for c in cats)


_MARK = re.compile(r"[0-4]")


def mark_category(marker: object) -> str | None:
    """The age category of an age mark of the source ("2", "(2)"), or None."""
    if marker is None:
        return None
    found = _MARK.search(str(marker))
    return f"V{found.group(0)}" if found else None


def bracket_age_categories(parsed: Any) -> tuple[str, ...]:
    """ADR-129 R17: the age categories that a bracket holds, in order. They
    come from the age marks of its fencers, from its name when the name gives
    an age category, and from its own category. Two or more is the exception:
    the bracket then says nothing about the age of one fencer."""
    from python.tools.scrape_ftl_event_urls import name_facts

    held: set[str] = set()
    for r in getattr(parsed, "results", None) or []:
        mark = mark_category(getattr(r, "raw_age_marker", None))
        if mark:
            held.add(mark)
    name = getattr(parsed, "tournament_name", None)
    if name:
        facts = name_facts(str(name))
        if facts.names_a_category:
            held.update(facts.categories)
    own = getattr(parsed, "category_hint", None)
    if isinstance(own, str) and re.fullmatch(r"V[0-4]", own):
        held.add(own)
    return tuple(sorted(held))


def fencer_age_categories(row: Any, held: Sequence[str]) -> tuple[str, ...]:
    """ADR-129 R17: the age category of the fencer of a row. It is the age
    mark of the row. With no mark it is one of the categories that the bracket
    holds (``held``)."""
    mark = mark_category(getattr(row, "raw_age_marker", None))
    return (mark,) if mark else tuple(held)


def estimate_category(row: Any, held: Sequence[str]) -> str | None:
    """ADR-129 R18, sources 3 and 4: the category that gives the estimate of a
    birth year. It is the age mark of the row, else the category of a bracket
    that holds one age category. None: no data gives a birth year (source 5)."""
    mark = mark_category(getattr(row, "raw_age_marker", None))
    if mark:
        return mark
    return held[0] if len(held) == 1 else None


# ADR-129 R18: where the birth year of a new fencer comes from.
BY_ENTRY_LIST, BY_SOURCE, BY_AGE_MARK, BY_BRACKET, BY_NONE = (
    "entry list",
    "source",
    "age mark",
    "bracket",
    "none",
)


def no_data_fencers(listings: Mapping[str, Any]) -> list[tuple[dict, dict]]:
    """The new fencers of a run for whom no data gives a birth year (ADR-129
    R18, source 5), each with the record of its bracket. ``listings`` is the
    record of the run (``jsonb_listings``)."""
    return [
        (made, entry)
        for entry in listings.get("rounds") or []
        for made in (entry.get("identity") or {}).get("created") or []
        if made.get("birth_year_source") == BY_NONE
    ]


def birth_year_no_data_error(code: str, listings: Mapping[str, Any]) -> str | None:
    """ADR-129 R18, source 5: the error of a run for each new fencer whose
    birth year no data gives, or None. The user's rule of 17 Dec 2026: the
    message names each absent fact and has the link to the results of the
    bracket. The error stops nothing (D2 A): the run stored the result on a
    fencer with no birth year. The text names a fencer, so it goes to Telegram
    and to the run record, never to the public log."""
    blocks = []
    for made, entry in no_data_fencers(listings):
        who = f"{made.get('txt_surname')} {made.get('txt_first_name')}"
        held = ", ".join(made.get("bracket_categories") or [])
        # A bracket of one age category gives an estimate, so here it holds two
        # or more. A bracket with no age category at all gives none either.
        bracket = f"holds more than one age category ({held})" if held else "gives no age category"
        blocks.append(
            "\n".join(
                [
                    f"{code}: the birth year of {who} cannot be estimated. There is no data:",
                    "- no fencer of the fencer table has this name",
                    "- the entry list of the event has no registration with this name",
                    "- the name has no age mark in the source",
                    f'- the bracket "{entry.get("name")}" {bracket}',
                    f"Results of the bracket: {entry.get('url')}",
                    "The result is stored on a new fencer with no birth year. "
                    "Give the year in the view Fencers (Nowo zaczytani).",
                ]
            )
        )
    return "\n\n".join(blocks) if blocks else None


def _year_fits(
    fencer: dict,
    category: Category,
    season_end_year: int,
    row_year: int | None,
    *,
    unknown_ok: bool,
) -> bool:
    """The third value of identity (D10 A, signed 15 Dec 2026: "we always
    compare SURNAME Name BY"). With a known year of the row, a fencer with a
    confirmed birth year fits only when the two years are equal, and a fencer
    with an estimated year fits when that estimate is in the bracket's
    category. With no known year the category is the third value.

    ``unknown_ok`` is the rule of the alias and fuzzy steps (ADR-129 §1): an
    unknown or estimated year contradicts nothing. The exact step needs a
    year in the category."""
    by = fencer.get("int_birth_year")
    if row_year is None:
        if unknown_ok:
            return not _contradicts(fencer, category, season_end_year)
        return _fits(by, category, season_end_year)
    if by is None:
        return unknown_ok
    if fencer.get("bool_birth_year_estimated"):
        return _fits(by, category, season_end_year)
    return int(by) == row_year


def identity_matches(
    name: str,
    category: Category,
    season_end_year: int,
    roster: Iterable[dict],
    row_year: int | None = None,
) -> list[int]:
    """The roster fencers who are this source row: the same surname, the same
    first given name, and a birth year in the bracket's category. With
    ``row_year`` (a row printed POL whose birth year is known, D10 A) the
    third value is the year: see ``_year_fits``."""
    words = _words(name)
    hits: list[int] = []
    for f in roster:
        surname = _words(f.get("txt_surname") or "")
        first = _words(f.get("txt_first_name") or "")[:1]
        if not surname or not first:
            continue
        n = len(surname)
        if words[:n] != surname or words[n : n + 1] != first:
            continue
        if _year_fits(f, category, season_end_year, row_year, unknown_ok=False):
            hits.append(f["id_fencer"])
    return hits


def _alias_list(value: object) -> list[str]:
    """A fencer's alias column as a list of names (JSONB arrives as a list, a
    JSON string or nothing)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [a for a in value if isinstance(a, str)] if isinstance(value, list) else []


def alias_matches(
    name: str, category: Category, season_end_year: int, roster: Iterable[dict]
) -> list[int]:
    """The roster fencers one of whose user-confirmed, unrevoked aliases is
    this source row's name (whole words, Polish letters folded, a further
    given name in the source dropped), with a birth year in the bracket's
    category."""
    words = _words(name)
    hits: list[int] = []
    for f in roster:
        revoked = {tuple(_words(a)) for a in _alias_list(f.get("json_revoked_aliases"))}
        for alias in _alias_list(f.get("json_user_confirmed_aliases")):
            aw = _words(alias)
            if len(aw) < 2 or tuple(aw) in revoked or words[: len(aw)] != aw:
                continue
            if _fits(f.get("int_birth_year"), category, season_end_year):
                hits.append(f["id_fencer"])
            break
    return hits


def stored_alias_matches(
    name: str,
    category: Category,
    season_end_year: int,
    roster: Iterable[dict],
    row_year: int | None = None,
) -> list[int]:
    """ADR-129 §1 step 2: the roster fencers one of whose stored aliases
    (recorded or user-confirmed) is this source row's name, the alias not
    revoked, and whose birth year does not contradict the bracket's category
    (an unknown or estimated year contradicts nothing)."""
    words = _words(name)
    hits: list[int] = []
    for f in roster:
        revoked = {tuple(_words(a)) for a in _alias_list(f.get("json_revoked_aliases"))}
        stored = _alias_list(f.get("json_name_aliases")) + _alias_list(
            f.get("json_user_confirmed_aliases")
        )
        for alias in stored:
            aw = _words(alias)
            if len(aw) < 2 or tuple(aw) in revoked or words[: len(aw)] != aw:
                continue
            if _year_fits(f, category, season_end_year, row_year, unknown_ok=True):
                hits.append(f["id_fencer"])
            break
    return hits


def _first_up(text: str) -> str:
    """A first name as the roster writes it: each part capitalised."""
    return " ".join(w[:1].upper() + w[1:].lower() for w in text.split())


def registration_fit(
    name: str,
    category: Category,
    season_end_year: int,
    registrations: Iterable[dict],
    bracket_gender: str | None,
    row_year: int | None = None,
) -> tuple[int | None, dict | None]:
    """ADR-129 §1 step 3: the one person among the registrations of any event
    who is this source row. A registration fits when its surname and first
    given name (Polish letters folded; the two words reversed fit too, D9),
    its gender and a declared birth year in the bracket's category agree.

    Returns (id_fencer, None) when the fitting registrations link exactly one
    fencer; (None, data) when none links and they declare one birth year (one
    person registered for several events); (None, None) otherwise. ``data``
    is the new fencer's surname, first name, year and gender, in the order
    the source printed the name."""
    words = _words(name)
    linked: set[int] = set()
    years: set[int] = set()
    data: dict | None = None
    for r in registrations:
        surname, first = r.get("txt_surname") or "", r.get("txt_first_name") or ""
        sw, fw = _words(surname), _words(first)[:1]
        if not sw or not fw:
            continue
        straight = words[: len(sw)] == sw and words[len(sw) : len(sw) + 1] == fw
        rw, rf = _words(first), sw[:1]
        reversed_ = not straight and words[: len(rw)] == rw and words[len(rw) : len(rw) + 1] == rf
        if not (straight or reversed_):
            continue
        if bracket_gender is not None and r.get("enum_gender") != bracket_gender:
            continue
        by = r.get("int_birth_year")
        if by is None or not _fits(int(by), category, season_end_year):
            continue
        if row_year is not None and int(by) != row_year:
            continue  # D10 A: the source's year and the declared year are equal
        if r.get("id_fencer") is not None:
            linked.add(int(r["id_fencer"]))
            continue
        years.add(int(by))
        sur, fst = (first, surname) if reversed_ else (surname, first)
        data = {
            "txt_surname": sur.strip().upper(),
            "txt_first_name": _first_up(fst.strip()),
            "int_birth_year": int(by),
            "enum_gender": r.get("enum_gender"),
        }
    if len(linked) == 1:
        return next(iter(linked)), None
    if not linked and len(years) == 1:
        return None, data
    return None, None


def fuzzy_link(
    name: str,
    category: Category,
    season_end_year: int,
    roster: list[dict],
    bracket_gender: str | None,
    row_year: int | None = None,
) -> tuple[int | None, float]:
    """ADR-129 §1 step 4: the matcher's link (``find_best_match``), only when
    its status is AUTO_MATCHED (a score of 95 or more, a tie only when the
    category tells the fencers apart, a birth year that does not contradict),
    the gender of the fencer fits the bracket, and ``classify_alias_pair``
    says the same person. (id_fencer or None, the score)."""
    # ADR-129 R17: with two or more categories of the fencer, the matcher runs
    # for each of them, and the link needs one fencer over them all.
    linked: dict[int, float] = {}
    confidence = 0.0
    for one in _cats(category) or (None,):
        best = find_best_match(
            name,
            roster,
            age_category=one,
            season_end_year=season_end_year,
            bracket_gender=bracket_gender,
        )
        confidence = max(confidence, best.confidence)
        if best.id_fencer is None or best.status != "AUTO_MATCHED" or not best.matched_name:
            continue
        fencer = next((f for f in roster if f["id_fencer"] == best.id_fencer), {})
        gender = fencer.get("enum_gender")
        if bracket_gender is not None and gender is not None and gender != bracket_gender:
            continue
        if classify_alias_pair(name, best.matched_name)[0] != "✓":
            continue
        if not _year_fits(fencer, one, season_end_year, row_year, unknown_ok=True):
            continue
        linked[best.id_fencer] = best.confidence
    if len(linked) != 1:
        return None, confidence
    ((id_fencer, score),) = linked.items()
    return id_fencer, score


def is_fie_type(tournament_type: str | None) -> bool:
    """True for an FIE-like organizer's tournament type (MSW, PSW), read from
    the organizer registry at the call (ADR-119 §2)."""
    return _organizers.fie_like_type(tournament_type)


def admit(
    name: str,
    printed_country: str | None,
    *,
    category: Category,
    season_end_year: int,
    roster: list[dict],
    spws_starters: set[int] | frozenset[int],
    tournament_type: str | None = None,
    readings: tuple[str, ...] = (),
    registrations: Iterable[dict] = (),
    bracket_gender: str | None = None,
    row_birth_year: int | None = None,
) -> Admission:
    """Decide one international row (ADR-106 §1, and its FIE amendment).

    ``tournament_type`` is the event's type (the IMSW code derives to MSW).
    Without one the row is decided as at an EVF event, which never stores
    more than ADR-106 §1 does. ``readings`` are the "SURNAME First" readings
    of a row whose source repeats the name in both name cells (G41 A): every
    fencer one of them names counts as a fit, and the rule is otherwise the
    same, so exactly one fit is needed to store the row. A fencer found more
    than once (by identity and by alias, or by two readings) is one fit (G59).

    A row printed POL follows ADR-129 §1: ``registrations`` (of every event)
    and ``bracket_gender`` serve its steps 3 and 4, and it is never PENDING.
    Its third value is the birth year when one is known (D10 A):
    ``row_birth_year`` from the source, else the declared year of its one
    registration with no fencer link. A row of another country ignores it."""
    entered_for = fold_federation(printed_country)
    fie = is_fie_type(tournament_type)
    pol = entered_for == "POL"
    row_year = row_birth_year if pol else None
    registered: tuple[int | None, dict | None] | None = None
    declared = False
    if pol and row_year is None:
        registered = registration_fit(
            name, category, season_end_year, registrations, bracket_gender
        )
        if registered[1] is not None:
            row_year = registered[1]["int_birth_year"]
            declared = True
    hits: list[int] = []
    for text in (name, *readings):
        found = identity_matches(text, category, season_end_year, roster, row_year)
        if fie:
            found += alias_matches(text, category, season_end_year, roster)
        for h in found:
            if h not in hits:
                hits.append(h)
    overwrite = False
    if declared and not hits:
        hits, overwrite = _declared_over_confirmed(name, readings, roster)
    read = " (read past the name the source repeats in both name cells)" if readings else ""

    def year_of(fid: int) -> int | None:
        # D10 A and D14: the year that a stored POL row gives its fencer.
        if not pol:
            return None
        return row_year if overwrite else _year_to_write(roster, fid, row_year)

    if len(hits) == 1 and hits[0] in spws_starters:
        return Admission(
            STORED,
            hits[0],
            100.0,
            entered_for,
            f"identity, SPWS start{read}",
            birth_year=year_of(hits[0]),
            overwrites_confirmed=overwrite,
        )
    if fie and len(hits) == 1 and entered_for == "POL":
        return Admission(
            STORED,
            hits[0],
            100.0,
            entered_for,
            f"identity, entered by POL at an FIE event{read}",
            birth_year=year_of(hits[0]),
            overwrites_confirmed=overwrite,
        )
    if len(hits) == 1:
        reason = NO_SPWS_START
    elif len(hits) > 1:
        reason = TWO_FIT
    else:
        reason = NO_MATCH
    if pol:
        known = registered

        def registration() -> tuple[int | None, dict | None]:
            # Read only when a step needs it: a row that step 1 or 2 settles
            # with the year of the source reads no registration.
            if known is not None:
                return known
            return registration_fit(
                name, category, season_end_year, registrations, bracket_gender, row_year
            )

        return _admit_pol(
            name,
            hits,
            reason,
            category=category,
            season_end_year=season_end_year,
            roster=roster,
            registration=registration,
            bracket_gender=bracket_gender,
            readings=readings,
            row_year=row_year,
            overwrite=overwrite,
        )
    return Admission(REJECTED, None, 0.0, entered_for, reason)


def _declared_over_confirmed(
    name: str, readings: tuple[str, ...], roster: list[dict]
) -> tuple[list[int], bool]:
    """D14 (the user's rule of 15 Dec 2026): the declared year of the row's
    registration is in the bracket's category and fits no fencer. When exactly
    one fencer of the roster has the surname and first name, and his year is
    confirmed, he is the row and the declared year replaces his year. Two or
    more such fencers are namesakes: no year of a namesake is overwritten."""
    named: list[dict] = []
    for text in (name, *readings):
        words = _words(text)
        for f in roster:
            surname = _words(f.get("txt_surname") or "")
            first = _words(f.get("txt_first_name") or "")[:1]
            if not surname or not first:
                continue
            n = len(surname)
            if words[:n] == surname and words[n : n + 1] == first and f not in named:
                named.append(f)
    if len(named) != 1:
        return [], False
    f = named[0]
    if f.get("int_birth_year") is None or f.get("bool_birth_year_estimated"):
        return [], False
    return [f["id_fencer"]], True


def _year_to_write(roster: list[dict], id_fencer: int, row_year: int | None) -> int | None:
    """The known year of the row, for a stored fencer whose own year is an
    estimate or unknown (D10 A: he takes the year of the row); else None."""
    if row_year is None:
        return None
    f = next((f for f in roster if f["id_fencer"] == id_fencer), None)
    if f is None:
        return None
    if f.get("int_birth_year") is None or f.get("bool_birth_year_estimated"):
        return row_year
    return None


def _admit_pol(
    name: str,
    hits: list[int],
    reason: str,
    *,
    category: Category,
    season_end_year: int,
    roster: list[dict],
    registration: Callable[[], tuple[int | None, dict | None]],
    bracket_gender: str | None,
    readings: tuple[str, ...],
    row_year: int | None,
    overwrite: bool = False,
) -> Admission:
    """ADR-129 §1–§2 for a row printed POL that ADR-106 §1 did not store.
    ``hits`` are the fencers of step 1, ``registration`` gives step 3's answer
    (``registration_fit``) when a step asks, and ``row_year`` is the known
    birth year (D10 A)."""
    pol = "POL"

    def stored(fid: int, score: float, why: str, step: str, alias: str | None = None) -> Admission:
        return Admission(
            STORED,
            fid,
            score,
            pol,
            why,
            step,
            alias=alias,
            birth_year=row_year if overwrite else _year_to_write(roster, fid, row_year),
            overwrites_confirmed=overwrite,
        )

    if len(hits) == 1:
        return stored(hits[0], 100.0, "identity, printed POL", EXACT)
    if len(hits) > 1:
        # D11 A: namesakes who still fit after the three values. No name step
        # picks between them (an alias can be one fencer's own name without
        # its Polish letters). Only a registration that links one of them
        # decides; otherwise a new fencer.
        linked, _data = registration()
        if linked is not None and linked in hits:
            return stored(linked, 100.0, "registration, printed POL", REGISTRATION)
        return Admission(NEW, None, 0.0, pol, reason, birth_year=row_year)
    found: list[int] = []
    for text in (name, *readings):
        for h in stored_alias_matches(text, category, season_end_year, roster, row_year):
            if h not in found:
                found.append(h)
    if len(found) == 1:
        return stored(found[0], 100.0, "alias, printed POL", ALIAS)
    linked, data = registration()
    if linked is not None:
        return stored(linked, 100.0, "registration, printed POL", REGISTRATION)
    if data is not None:
        return Admission(
            NEW,
            None,
            100.0,
            pol,
            "a registration, no fencer",
            REGISTRATION,
            fencer=data,
            birth_year=data["int_birth_year"],
        )
    fid, score = fuzzy_link(name, category, season_end_year, roster, bracket_gender, row_year)
    if fid is not None:
        return stored(fid, score, "fuzzy link, printed POL", FUZZY, alias=name)
    return Admission(NEW, None, 0.0, pol, reason, birth_year=row_year)
