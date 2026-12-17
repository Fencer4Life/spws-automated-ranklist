"""
Phase 3 (ADR-050) pipeline stages S1-S7.

Each stage is a free function `s_X(ctx: PipelineContext, db: DbConnector) -> None`
that mutates ctx. Halts are signalled via HaltError; the dispatcher
(orchestrator.run_pipeline) catches them and writes halt fields.

Stage roster:
  S1  IR validate                       → ctx.parsed sanity-checked
  S2  Resolve event by date             → ctx.event populated from DB
  S3  Detect combined-pool              → ctx.is_combined_pool set
  S4  Split via fn_age_categories_batch → ctx.splits populated
  S5  Detect joint-pool siblings        → ctx.joint_pool_siblings set
  S6  Resolve identity + V0/EVF check   → ctx.matches populated
  S7  Validate count + URL              → ctx.count_validation set

Tests: python/tests/test_pipeline_stages.py (per-stage isolated tests).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from python.matcher.fuzzy_match import find_best_match, normalize_name, parse_scraped_name
from python.matcher.pipeline import _VCAT_ORDER, estimate_birth_year, reconciled_birth_year
from python.pipeline.age_split import birth_year_to_vcat
from python.pipeline.international_admission import (
    REJECTED,
    STORED,
    admit,
    bracket_age_categories,
    fencer_age_categories,
    fold_federation,
    roster_nationality,
)
from python.pipeline.overrides import OverrideValidationError, resolve_fencer_keys
from python.pipeline.types import (
    HaltError,
    HaltReason,
    PipelineContext,
    StageMatchResult,
)
from python.scrapers.name_cells import readings_for

# Combined-pool detector: looks for ≥2 V-cat tokens in a single raw_age_marker
_VCAT_TOKEN = re.compile(r"v[0-4]", re.IGNORECASE)


# ===========================================================================
# Helpers
# ===========================================================================


def _organizer_for_event(event: dict | None) -> str:
    """The organizer of the event's code family (SPWS, PZSz, EVF, FIE, ...),
    from the organizer registry (ADR-119 §2), or "UNKNOWN". The IMEW, IMSW,
    PSW and DMEW codes have their true organizer, as PROD stores it."""
    from python.pipeline.organizers import organizer_of

    return organizer_of((event or {}).get("txt_code"))


def _is_domestic(event: dict | None) -> bool:
    """True if the event is SPWS-domestic (PPW/MPW). Used by S6 to decide
    AUTO_CREATED (domestic) vs EXCLUDED (international) for unmatched rows.
    """
    return _organizer_for_event(event) == "SPWS"


def _is_international_intake(event: dict | None) -> bool:
    """True if the event is on the international route: EVF's and the FIE's
    events (PEW, MEW, IMEW, MSW, IMSW, PSW) and any federation registered as
    international (ADR-105 §5.2, ADR-119 §2)."""
    from python.pipeline.organizers import INTERNATIONAL, route_of

    return route_of((event or {}).get("txt_code")) == INTERNATIONAL


class _Registrations:
    """The registrations of every event (ADR-129 §1 step 3), read once, on the
    first row that reaches step 3. A failed read stops the run: without it a
    registered Pole would become a second fencer."""

    def __init__(self, db: Any):
        self._db = db
        self._rows: list[dict] | None = None

    def __iter__(self) -> Iterator[dict]:
        if self._rows is None:
            self._rows = list(self._db.fetch_registrations_for_identity() or [])
        return iter(self._rows)


def _admit_international_rows(
    ctx: PipelineContext,
    rows: list[tuple[Any, Any]],
    fencer_db: list[dict],
    db: Any,
) -> Iterator[tuple[Any, Any, Any]]:
    """The (category, row, admission) triples of an event that go on to matching.

    ADR-106 §1: for an international event every row is decided once by
    ``international_admission.admit`` — stored by identity (SURNAME, first given
    name, age category, and an SPWS start), or rejected and recorded in
    ``ctx.rejected``. A row printed POL follows ADR-129 §1: stored by one of
    four steps, or NEW. A row the event's override file names (identity or
    match_method) is a person's decision and keeps its override path
    (admission None). Every other event keeps all rows, with no admission.

    The triples come one by one, so a fencer that the caller adds to
    ``fencer_db`` for one row is in the roster of the next row (ADR-129 §2:
    one person twice in one event is one fencer).

    ADR-129 R17 (17 Dec 2026): the admission gets the age category of the
    fencer, not of the bracket. It is the age mark of the row. With no mark it
    is one of the categories that the bracket holds. The category of the
    triple stays the category of the bracket, so the result is in its
    tournament.
    """
    if not _is_international_intake(ctx.event):
        yield from ((cat, r, None) for cat, r in rows)
        return
    from python.pipeline.db_connector import derive_tourn_type_from_event_code

    # The FIE amendment keys on the type: the IMSW code derives to MSW.
    ttype = derive_tourn_type_from_event_code((ctx.event or {}).get("txt_code") or "")
    starters = set(db.fetch_spws_starter_ids())
    registrations = _Registrations(db)
    gender = getattr(ctx.parsed, "gender", None)
    held = bracket_age_categories(ctx.parsed)
    for cat, r in rows:
        name = r.fencer_name
        if ctx.overrides.identity_for(name) or ctx.overrides.match_method_for(name):
            yield (cat, r, None)
            continue
        country = getattr(r, "fencer_country", None)
        who = fencer_age_categories(r, held)
        a = admit(
            name,
            country,
            category=(who[0] if len(who) == 1 else who) if who else cat,
            season_end_year=ctx.season_end_year,
            roster=fencer_db,
            spws_starters=starters,
            tournament_type=ttype,
            readings=readings_for(ctx.parsed, r),
            registrations=registrations,
            bracket_gender=gender if gender in ("M", "F") else None,
            row_birth_year=getattr(r, "birth_year", None),  # D10 A
        )
        if a.decision == REJECTED:
            ctx.rejected.append(
                {"name": name, "place": r.place, "country": country, "reason": a.reason}
            )
            continue
        yield (cat, r, a)


def _admitted_match(r: Any, a: Any) -> StageMatchResult:
    """The match an admission gives: stored is AUTO_MATCHED. A NEW row
    (ADR-129 §2) is PENDING here, for the Phase 5 path, which makes no
    fencer; ResolveFencers makes the fencer before it gets here."""
    return StageMatchResult(
        scraped_name=r.fencer_name,
        place=r.place,
        id_fencer=a.id_fencer,
        confidence=a.confidence,
        method="AUTO_MATCHED" if a.decision == STORED else "PENDING",
        notes=a.reason,
        entered_for=a.entered_for,
    )


# ===========================================================================
# S0 — Roster reconciliation (ADR-050 / ADR-056 / ADR-010 / ADR-038)
# ===========================================================================

# 2-letter → IOC 3-letter nationality folding. Only the bulk POL case actually
# matters for the high-precision dedup (a stored "PL" must not look different
# from a scraped "POL", or we would create a duplicate of an existing Pole).
# Foreign newcomers don't exact-name-collide, so an exhaustive table is moot.
_NAT_FOLD = {"PL": "POL"}

# FTL (N) age marker / category_hint digit → V-cat token.
_VCAT_DIGIT = re.compile(r"([0-4])")


def _norm_nat(nat: str | None) -> str | None:
    """Fold a nationality code to a comparable form (uppercase, PL→POL)."""
    if not nat:
        return None
    n = nat.strip().upper()
    return _NAT_FOLD.get(n, n)


def _row_authoritative_vcat(ctx: PipelineContext, r: Any) -> str | None:
    """The V-cat that authoritatively governs this result row.

    Precedence (per ADR-056 / Stage-0 plan):
      1. bracket `category_hint` — single-cat brackets carry the V-cat label.
      2. per-fencer FTL `(N)` `raw_age_marker` — combined pools mark each row.
      3. None — unmarked fencer in a combined pool (V-cat unknown).
    """
    ch = getattr(ctx.parsed, "category_hint", None)
    if isinstance(ch, str):
        m = _VCAT_DIGIT.search(ch)
        if m:
            return f"V{m.group(1)}"
    rm = getattr(r, "raw_age_marker", None)
    if rm is not None:
        m = _VCAT_DIGIT.search(str(rm))
        if m:
            return f"V{m.group(1)}"
    return None


def _exact_candidates(
    scraped_name: str,
    nationality: str | None,
    fencer_db: list[dict],
) -> list[dict]:
    """Every roster fencer the scraped name names exactly, in roster order.

    A fencer is named iff the normalized (surname, first_name) match exactly,
    OR the scraped full name equals one of their stored aliases. When both
    nationalities are known and differ (folded), the name match does not count
    (a foreign newcomer who collides on an exact Polish name is someone else);
    an alias is a confirmed equivalence, so nationality is not re-litigated for
    it. Diacritics are folded so BARAŃSKI == BARANSKI; this is the same
    normalization the fuzzy matcher uses, but here we require an EXACT post-fold
    equality, never a distance score.
    """
    s_sur, s_fst = parse_scraped_name(scraped_name)
    s_sur_n = normalize_name(s_sur, use_diacritic_folding=True)
    s_fst_n = normalize_name(s_fst, use_diacritic_folding=True)
    s_full_n = normalize_name(scraped_name, use_diacritic_folding=True)
    scraped_nat = _norm_nat(nationality)

    found: list[dict] = []
    seen: set[int] = set()
    for f in fencer_db:
        f_nat = _norm_nat(f.get("txt_nationality"))
        nat_conflict = scraped_nat is not None and f_nat is not None and scraped_nat != f_nat
        f_sur_n = normalize_name(f.get("txt_surname") or "", use_diacritic_folding=True)
        f_fst_n = normalize_name(f.get("txt_first_name") or "", use_diacritic_folding=True)
        named = f_sur_n == s_sur_n and f_fst_n == s_fst_n and not nat_conflict
        if not named:
            named = any(
                normalize_name(alias, use_diacritic_folding=True) == s_full_n
                for alias in f.get("json_name_aliases") or []
            )
        if named and f["id_fencer"] not in seen:
            seen.add(f["id_fencer"])
            found.append(f)
    return found


@dataclass(frozen=True)
class ExactLookup:
    """The exact-name step's answer for one row (NAMESAKE.01–09).

    `id_fencer` is the one fencer the row is; None with no `reason` means
    nobody on the roster has the name (a new person). `reason` is set when the
    row is undecided and must wait for a person:
      - "namesakes_undecided": several fencers have the name and the birth year
        does not single one out;
      - "category_gap": the only fencer with the name has a birth year two or
        more categories from the row's, which is a data error (decision D1 A,
        3 Oct 2026), never a correction to make.
    `namesakes` lists the fencers concerned.
    """

    id_fencer: int | None = None
    reason: str | None = None
    namesakes: tuple[dict, ...] = ()

    @property
    def undecided(self) -> bool:
        return self.reason is not None


def _category_gap(birth_year: int | None, vcat: str | None, season_end: int | None) -> int:
    """How many categories a stored birth year sits from `vcat` (0 when unknown)."""
    if birth_year is None or vcat not in _VCAT_ORDER or season_end is None:
        return 0
    stored = vcat_for_age(season_end - birth_year)
    if stored not in _VCAT_ORDER:
        return 0
    return abs(_VCAT_ORDER.index(vcat) - _VCAT_ORDER.index(stored))


def _lookup_exact_fencer(
    scraped_name: str,
    nationality: str | None,
    fencer_db: list[dict],
    vcat: str | None,
    season_end: int | None,
) -> ExactLookup:
    """HIGH-PRECISION identity — exact name, then the birth year.

    Several namesakes are told apart by birth year, as the fuzzy matcher's
    `find_best_match` already does: the row is the one whose birth year fits the
    row's category. A namesake with no birth year could fit, so he keeps the row
    undecided too. Software never picks between namesakes otherwise, and never
    the first one read: PROD holds KRAWCZYK Paweł 1954 and 1989 and MŁYNEK Janusz
    1951 and 1984, and on 1 Oct 2026 the first-read rule filed both V4 results
    under the young ones and rewrote their birth years.

    One fencer with the name is that fencer while his birth year sits at most
    one category from the row's (ADR-056 then moves it). Two or more categories
    is a data error: the row is undecided and nothing is written.
    """
    candidates = _exact_candidates(scraped_name, nationality, fencer_db)
    if not candidates:
        return ExactLookup()
    if len(candidates) > 1:
        if vcat is None or season_end is None:
            return ExactLookup(reason="namesakes_undecided", namesakes=tuple(candidates))
        possible = [
            f
            for f in candidates
            if f.get("int_birth_year") is None
            or birth_year_to_vcat(f["int_birth_year"], season_end) == vcat
        ]
        if len(possible) != 1 or possible[0].get("int_birth_year") is None:
            return ExactLookup(reason="namesakes_undecided", namesakes=tuple(candidates))
        return ExactLookup(id_fencer=possible[0]["id_fencer"])
    (only,) = candidates
    if _category_gap(only.get("int_birth_year"), vcat, season_end) >= 2:
        return ExactLookup(reason="category_gap", namesakes=(only,))
    return ExactLookup(id_fencer=only["id_fencer"])


def _find_exact_fencer(
    scraped_name: str,
    nationality: str | None,
    fencer_db: list[dict],
    vcat: str | None = None,
    season_end: int | None = None,
) -> int | None:
    """The one fencer `_lookup_exact_fencer` decides, or None (new or undecided)."""
    return _lookup_exact_fencer(scraped_name, nationality, fencer_db, vcat, season_end).id_fencer


def _namesake_brief(f: dict) -> dict:
    return {
        "id_fencer": f["id_fencer"],
        "name": f"{f.get('txt_surname') or ''} {f.get('txt_first_name') or ''}".strip(),
        "birth_year": f.get("int_birth_year"),
    }


def lookup_exact_with_readings(
    scraped_name: str,
    readings: tuple[str, ...],
    nationality: str | None,
    fencer_db: list[dict],
    vcat: str | None,
    season_end: int | None,
) -> ExactLookup:
    """The exact lookup of a row, read past repeated name cells (G41 A).

    The printed name is looked up as always. When it names nobody and the
    source repeated the name in both name cells, each reading is looked up by
    the same rule: exactly one fencer named by them is the row; namesakes the
    birth year cannot tell apart keep it undecided; anything else waits for a
    person ("source_exception"), so no fencer is ever created from a name the
    source printed twice."""
    lookup = _lookup_exact_fencer(scraped_name, nationality, fencer_db, vcat, season_end)
    if lookup.id_fencer is not None or lookup.undecided or not readings:
        return lookup
    found = [_lookup_exact_fencer(r, nationality, fencer_db, vcat, season_end) for r in readings]
    ids = {f.id_fencer for f in found if f.id_fencer is not None}
    undecided = [f for f in found if f.undecided]
    if len(ids) == 1 and not undecided:
        return ExactLookup(id_fencer=ids.pop())
    if undecided and not ids:
        return undecided[0]
    return ExactLookup(reason="source_exception")


def undecided_note(lookup: ExactLookup, vcat: str | None, season_end: int | None) -> str:
    """One line for the report and the refusal: why this row waits."""
    if lookup.reason == "source_exception":
        return (
            "the source repeats the name in both name cells, and no reading of it names "
            "exactly one fencer: a person decides (G41 A)"
        )
    years = ", ".join(str(f.get("int_birth_year") or "no birth year") for f in lookup.namesakes)
    if lookup.reason == "category_gap":
        (only,) = lookup.namesakes
        by = only.get("int_birth_year")
        stored = vcat_for_age(season_end - by) if by is not None and season_end else None
        return (
            f"the roster's only fencer of this name is born {by} ({stored}), the bracket is "
            f"{vcat}: two or more categories apart, a data error to correct"
        )
    return f"namesakes born {years}; the birth year does not decide which one fenced {vcat}"


def undecided_match(
    r: Any, lookup: ExactLookup, vcat: str | None, season_end: int | None
) -> StageMatchResult:
    """The PENDING row an undecided lookup becomes: no fencer, the namesakes as
    alternatives. Commit refuses a domestic listing that holds one."""
    return StageMatchResult(
        scraped_name=r.fencer_name,
        place=r.place,
        id_fencer=None,
        confidence=100.0,
        method="PENDING",
        alternatives=[_namesake_brief(f) for f in lookup.namesakes],
        notes=undecided_note(lookup, vcat, season_end),
    )


def record_undecided(
    pctx: PipelineContext,
    scraped_name: str,
    lookup: ExactLookup,
    vcat: str | None,
    season_end: int | None,
    source: str | None,
) -> None:
    """Report an undecided row; nothing is created or written for it."""
    pctx.reconcile_conflicts.append(
        {
            "id_fencer": None,
            "scraped_name": scraped_name,
            "first_vcat": None,
            "second_vcat": vcat,
            "source": source,
            "reason": lookup.reason,
            "namesakes": [_namesake_brief(f) for f in lookup.namesakes],
            "note": undecided_note(lookup, vcat, season_end),
        }
    )


def _bracket_mixed_gender(
    matched_ids: list[int], fencer_db: list[dict], bracket_gender: str | None
) -> bool:
    """A bracket is mixed-gender iff its fencers carry >1 distinct gender (ADR-056
    amend, 2026-06-27). Resolved fencers contribute their stored gender; unmatched
    rows are created/linked at the bracket's declared gender, so that is included
    when known. Mixed brackets are excluded from BY calibration (their V-cat label
    is routinely wrong at low-turnout cross-gender events)."""
    genders: set[str] = set()
    if bracket_gender in ("M", "F"):
        genders.add(bracket_gender)
    by_id = {f["id_fencer"]: f for f in fencer_db}
    for fid in matched_ids:
        g = (by_id.get(fid) or {}).get("enum_gender")
        if g in ("M", "F"):
            genders.add(g)
    return len(genders) > 1


def declared_birth_years(ctx: PipelineContext, db: Any) -> dict[tuple[str, str], int]:
    """This event's declared birth years, keyed by normalised (surname, first).

    A registration is the one moment the association hears a birth year from
    the fencer directly, and it outranks anything we inferred from a bracket
    label. Until 2026-09-25 the ingestion pipeline never read it: a new entrant
    was minted from a band midpoint — wrong by up to two years, which then
    decides their V-category — while their exact declared year sat one table
    away, for the very same event.

    Keys are normalised with the same diacritic-folding parse the scraped names
    go through (`_find_exact_fencer`), so both sides are compared on equal
    terms and MŁYNEK matches MLYNEK.

    **A name carrying more than one registration is dropped**, not resolved.
    PROD holds two live same-name pairs (KRAWCZYK Paweł, MŁYNEK Janusz — the
    latter with nineteen results), and a birth year written onto the wrong one
    of those is unrecoverable. Same rule as ADR-093's lookup: software never
    picks between namesakes.

    Empty for an event with no registrations, which is every historical event
    and every international one — so every caller keeps its old behaviour there.
    """
    try:
        rows = db.fetch_registration_birth_years(ctx.event_code)
    except Exception:
        # A registration lookup must never block an ingestion run. Falling back
        # to the band midpoint is exactly today's behaviour, so a failure here
        # costs precision, never correctness.
        return {}

    seen: dict[tuple[str, str], int] = {}
    ambiguous: set[tuple[str, str]] = set()
    for r in rows or []:
        by = r.get("int_birth_year")
        if by is None:
            continue
        key = (
            normalize_name(r.get("txt_surname") or "", use_diacritic_folding=True),
            normalize_name(r.get("txt_first_name") or "", use_diacritic_folding=True),
        )
        if key in seen and seen[key] != by:
            ambiguous.add(key)
        elif key not in seen:
            seen[key] = int(by)
    for key in ambiguous:
        seen.pop(key, None)
    return seen


def _declared_for(declared: dict[tuple[str, str], int] | None, scraped_name: str) -> int | None:
    """The declared year for a scraped name, or None."""
    if not declared:
        return None
    sur, fst = parse_scraped_name(scraped_name)
    return declared.get(
        (
            normalize_name(sur, use_diacritic_folding=True),
            normalize_name(fst, use_diacritic_folding=True),
        )
    )


def reconcile_fencer_birth_year(
    pctx: PipelineContext,
    db: Any,
    fencer_db: list[dict],
    existing_id: int,
    target_vcat: str | None,
    season_end: int,
    touched: dict[int, str],
    scraped_name: str,
    source: str | None = None,
    bracket_is_mixed_gender: bool = False,
    declared_birth_year: int | None = None,
) -> int | None:
    """Reconcile ONE matched fencer's stored birth year against a bracket V-cat.

    SINGLE source of truth shared by both ingestion pipelines — the legacy
    `s0_reconcile_roster` (Stage-0) and the current `ResolveFencers._reconcile_by`
    plugin both delegate here so the reconcile policy can never fork between them.

    Returns the governed birth year (the reconciled value on a correction, or the
    unchanged stored BY when consistent / not reconcilable). Mutates `pctx`
    (`reconciled_fencers` / `reconcile_conflicts`), the in-memory `fencer_db` row,
    and `touched`, and writes the corrected BY through `db.update_fencer_birth_year`.

    Policy (ADR-056 + 2026-06-27 amendment): the bracket V-cat is authoritative for a
    PROMOTION only; reconciliation is monotonic-upward and order-independent:

      - **Promotion** (bracket V-cat older than current): always anchors to the new
        band's youngest edge (minimal, cross-season-stable correction).
      - **Demotion** (bracket V-cat younger than current):
          · stored BY **Confirmed** → never auto-demote (Guard 1): logged conflict,
            BY untouched (admin-only — age is monotonic, a fencer can't get younger).
          · stored BY **Estimated** → corrects to the band midpoint (the bracket is
            now the only age signal → least-biased new-fencer estimate).
      - **Mixed-gender bracket** (Guard 2, `bracket_is_mixed_gender=True`): NEVER
        calibrates BY in either direction — low-turnout cross-gender brackets are
        routinely mislabelled, so they must not move anyone's BY.
    """
    row = next((f for f in fencer_db if f["id_fencer"] == existing_id), None)
    stored_by = row.get("int_birth_year") if row else None

    # ---- The declaration, before any bracket-derived rule ----------------
    # Everything below this block infers an age from a bracket LABEL. This
    # fencer told us their birth year themselves when they entered, and a
    # first-hand declaration outranks an inference — that is ADR-093's premise,
    # applied at the point where master data is actually written rather than
    # only in the registration form.
    #
    # It is written CONFIRMED, unlike every other branch here, because it is
    # not an estimate. That also re-arms Guard 1 for this fencer: the next
    # bracket that disagrees can no longer demote them silently.
    if declared_birth_year is not None and row is not None:
        declared_vcat = birth_year_to_vcat(declared_birth_year, season_end)
        if bracket_is_mixed_gender:
            # Guard 2 distrusts the BRACKET, and a declaration is not a
            # bracket. There is simply nothing here to cross-check against, so
            # the declaration stands on its own.
            pass
        elif target_vcat is not None and declared_vcat != target_vcat:
            # The fencer's own year and the category they actually fenced in
            # disagree. Take NEITHER — writing the declaration would bake a
            # mis-seeding into master data, and writing the midpoint would
            # overrule a person about their own birth year. ADR-056 Guard 2's
            # posture: an untrustworthy label calibrates nothing.
            pctx.reconcile_conflicts.append(
                {
                    "id_fencer": existing_id,
                    "scraped_name": scraped_name,
                    "first_vcat": declared_vcat,
                    "second_vcat": target_vcat,
                    "source": source,
                    "reason": "declared_vs_bracket",
                    "declared_birth_year": declared_birth_year,
                }
            )
            return stored_by
        was_confirmed = not bool(row.get("bool_birth_year_estimated"))
        if declared_birth_year == stored_by and was_confirmed:
            return stored_by  # already exactly this, confirmed — no write, no enqueue
        if was_confirmed and stored_by is not None and target_vcat is None:
            # ADR-079 §3's rule is that an ESTIMATED stored year yields to the
            # declaration and a KNOWN one does not. A confirmed year is only
            # overruled here because the declaration and the bracket agree —
            # two independent sources against one stored value. With no bracket
            # to corroborate, that majority does not exist, so the rule stands
            # and the disagreement goes to a human instead.
            pctx.reconcile_conflicts.append(
                {
                    "id_fencer": existing_id,
                    "scraped_name": scraped_name,
                    "first_vcat": declared_vcat,
                    "second_vcat": None,
                    "source": source,
                    "reason": "declared_vs_confirmed_uncorroborated",
                    "declared_birth_year": declared_birth_year,
                }
            )
            return stored_by
        db.update_fencer_birth_year(existing_id, declared_birth_year, estimated=False)
        row["int_birth_year"] = declared_birth_year
        row["bool_birth_year_estimated"] = False
        if target_vcat is not None:
            touched[existing_id] = target_vcat
        pctx.reconciled_fencers.append(
            {
                "id_fencer": existing_id,
                "scraped_name": scraped_name,
                "vcat": declared_vcat,
                "old_birth_year": stored_by,
                "new_birth_year": declared_birth_year,
                "was_confirmed": was_confirmed,
                "anchor": "declared at registration",
                "source": source,
            }
        )
        return declared_birth_year

    if target_vcat is None or stored_by is None:
        return stored_by  # no authoritative V-cat or no BY → nothing to reconcile
    assert row is not None  # stored_by is only non-None when row was truthy above

    current_vcat = vcat_for_age(season_end - stored_by)
    if current_vcat == target_vcat:
        return stored_by  # already consistent

    # Conflict. Guard against cross-bracket thrash within one run.
    if existing_id in touched and touched[existing_id] != target_vcat:
        pctx.reconcile_conflicts.append(
            {
                "id_fencer": existing_id,
                "scraped_name": scraped_name,
                "first_vcat": touched[existing_id],
                "second_vcat": target_vcat,
                "source": source,
            }
        )
        return stored_by

    # Guard 2 — mixed-gender brackets never calibrate BY (label untrustworthy).
    if bracket_is_mixed_gender:
        pctx.reconcile_conflicts.append(
            {
                "id_fencer": existing_id,
                "scraped_name": scraped_name,
                "first_vcat": current_vcat,
                "second_vcat": target_vcat,
                "source": source,
                "reason": "mixed_gender_bracket",
            }
        )
        return stored_by

    # Guard 1 — a CONFIRMED birth year is promote-only; never auto-demote.
    is_demotion = (
        target_vcat in _VCAT_ORDER
        and current_vcat in _VCAT_ORDER
        and _VCAT_ORDER.index(target_vcat) < _VCAT_ORDER.index(current_vcat)
    )
    if is_demotion and not bool(row.get("bool_birth_year_estimated")):
        pctx.reconcile_conflicts.append(
            {
                "id_fencer": existing_id,
                "scraped_name": scraped_name,
                "first_vcat": current_vcat,
                "second_vcat": target_vcat,
                "source": source,
                "reason": "confirmed_no_demote",
            }
        )
        return stored_by

    new_by = reconciled_birth_year(target_vcat, season_end, current_vcat=current_vcat)
    promoted = new_by != estimate_birth_year(target_vcat, season_end)
    was_confirmed = not bool(row.get("bool_birth_year_estimated"))
    db.update_fencer_birth_year(existing_id, new_by, estimated=True)
    if row is not None:
        row["int_birth_year"] = new_by
        row["bool_birth_year_estimated"] = True
    touched[existing_id] = target_vcat
    pctx.reconciled_fencers.append(
        {
            "id_fencer": existing_id,
            "scraped_name": scraped_name,
            "vcat": target_vcat,
            "old_birth_year": stored_by,
            "new_birth_year": new_by,
            "was_confirmed": was_confirmed,
            "anchor": "lower edge" if promoted else "band midpoint",
            "source": source,
        }
    )
    return new_by


def s0_reconcile_roster(ctx: PipelineContext, db: Any) -> None:
    """Stage 0 — reconcile the master roster against this bracket's rows.

    Runs FIRST, before the fuzzy matcher (s6), so that genuinely-new
    participants exist in master data (the matcher then exact-matches them
    instead of fuzzy-gluing them to the nearest existing name), and so that
    every fencer's stored birth year stays consistent with the V-cat of the
    brackets they actually competed in (ADR-010: ranking category is
    BY-derived, so a wrong/estimated BY files a result under the wrong
    ranking).

    Two mirror jobs per row, keyed on the row's authoritative V-cat:
      1. NEW fencer (high-precision exact dedup) → create with
         int_birth_year = band midpoint (NULL if V-cat unknown),
         bool_birth_year_estimated = TRUE.
      2. MATCHED fencer whose stored BY conflicts with the bracket V-cat →
         correct to the band midpoint. Estimated keeps the flag; CONFIRMED is
         overwritten AND downgraded to estimated (surfaced loudly).

    International events (PEW/MEW/MSW, ADR-038) are skipped entirely. Never
    halts; on any condition it can't act on, it leaves the row for downstream
    stages / admin. Idempotent: the exact check prevents re-creation and a
    BY already at its band midpoint produces no further conflict.
    """
    # ADR-038: skip international/EXCLUDED events. Derive organizer from the
    # admin-canonical event code (available at construction; ctx.event isn't
    # resolved until S2, keeping S0 source-agnostic).
    # Keyed on the route as well, so a federation registered as international
    # is skipped too (ADR-105, ADR-119 §2).
    event_ref = {"txt_code": ctx.event_code}
    if _organizer_for_event(event_ref) in ("EVF", "FIE") or _is_international_intake(event_ref):
        return

    season_end = ctx.season_end_year
    bracket_gender = getattr(ctx.parsed, "gender", None)
    source = getattr(ctx.parsed.source_kind, "value", str(ctx.parsed.source_kind))

    fencer_db = db.fetch_fencer_db()
    # This event's declared birth years, keyed by normalised name. Empty for
    # every historical and international event, so behaviour there is unchanged.
    declared = declared_birth_years(ctx, db)
    # Track per-run touches so a fencer appearing in two conflicting brackets
    # within one run is flagged once, not thrashed back and forth.
    touched: dict[int, str] = {}

    # Pre-pass: detect a mixed-gender bracket from the exact-matched fencers so the
    # reconcile below can skip BY calibration entirely (ADR-056 amend, Guard 2).
    pre_ids = [
        eid
        for r in ctx.parsed.results
        if not getattr(r, "bool_excluded", False)
        and (
            eid := _find_exact_fencer(
                r.fencer_name,
                getattr(r, "fencer_country", None),
                fencer_db,
                _row_authoritative_vcat(ctx, r),
                season_end,
            )
        )
        is not None
    ]
    bracket_mixed = _bracket_mixed_gender(pre_ids, fencer_db, bracket_gender)

    for r in ctx.parsed.results:
        if getattr(r, "bool_excluded", False):
            continue

        vcat = _row_authoritative_vcat(ctx, r)
        nat = getattr(r, "fencer_country", None)
        lookup = _lookup_exact_fencer(r.fencer_name, nat, fencer_db, vcat, season_end)
        if lookup.undecided:
            # Namesakes the birth year does not tell apart, or a two-category
            # gap: neither created nor moved. The matcher holds the row PENDING.
            record_undecided(ctx, r.fencer_name, lookup, vcat, season_end, source)
            continue
        existing_id = lookup.id_fencer

        if existing_id is None:
            # ---- Job 1: create the new participant ----
            surname, first_name = parse_scraped_name(r.fencer_name)
            # The declaration first. A midpoint is wrong by up to two years in
            # either direction and that error picks the fencer's V-category, so
            # inventing one while their own answer sits in tbl_registration for
            # this very event was never defensible. It is only taken when the
            # year it implies agrees with the bracket they actually fenced in —
            # otherwise the entry list and the results contradict each other,
            # and neither is good enough to mint an identity from.
            declared_by = _declared_for(declared, r.fencer_name)
            if declared_by is not None and (
                vcat is None or birth_year_to_vcat(declared_by, season_end) == vcat
            ):
                by, by_estimated = declared_by, False
            else:
                if declared_by is not None:
                    ctx.reconcile_conflicts.append(
                        {
                            "id_fencer": None,
                            "scraped_name": r.fencer_name,
                            "first_vcat": birth_year_to_vcat(declared_by, season_end),
                            "second_vcat": vcat,
                            "source": source,
                            "reason": "declared_vs_bracket",
                            "declared_birth_year": declared_by,
                        }
                    )
                by = estimate_birth_year(vcat, season_end) if vcat else None
                by_estimated = by is not None
            payload = {
                "txt_surname": surname,
                "txt_first_name": first_name,
                "int_birth_year": by,
                "bool_birth_year_estimated": by_estimated,
                "txt_nationality": roster_nationality(nat),
            }
            if bracket_gender:
                payload["enum_gender"] = bracket_gender
            new_id = db.insert_fencer(payload)
            # Make subsequent rows in this same bracket see the new fencer
            # (within-run idempotence + dedup).
            fencer_db.append(
                {
                    "id_fencer": new_id,
                    "txt_surname": surname,
                    "txt_first_name": first_name,
                    "int_birth_year": by,
                    "bool_birth_year_estimated": by_estimated,
                    "txt_nationality": roster_nationality(nat),
                    "enum_gender": bracket_gender,
                    "json_name_aliases": [],
                }
            )
            ctx.created_fencers.append(
                {
                    "id_fencer": new_id,
                    "scraped_name": r.fencer_name,
                    "txt_surname": surname,
                    "txt_first_name": first_name,
                    "nationality": roster_nationality(nat),
                    "vcat": vcat,
                    "birth_year": by,
                    "estimated": by_estimated,
                    "source": source,
                }
            )
            continue

        # ---- Job 2: reconcile a matched fencer's birth year (shared helper) ----
        reconcile_fencer_birth_year(
            ctx,
            db,
            fencer_db,
            existing_id,
            vcat,
            season_end,
            touched,
            r.fencer_name,
            source,
            bracket_is_mixed_gender=bracket_mixed,
            declared_birth_year=_declared_for(declared, r.fencer_name),
        )


# ===========================================================================
# S1 — IR validate
# ===========================================================================


def s1_validate_ir(ctx: PipelineContext, db: Any) -> None:
    """Validate the ParsedTournament IR has all required fields.

    Halts:
      - POOL_ROUND_DETECTED if the parser flagged the source as a
        pool-only qualifier (no DE — ELIMINACJE round). This check runs
        FIRST so we halt before complaining about missing date/weapon/
        gender on a file we're going to drop anyway.
      - IR_INVALID if results empty or required fields missing.
    """
    p = ctx.parsed
    # User instruction 2026-05-27: structural pool-only skip applies to
    # every source. The parser is responsible for setting the flag based
    # on data structure, never on names.
    if getattr(p, "is_pool_only_qualifier", False):
        ctx.is_pool_round = True
        raise HaltError(
            HaltReason.POOL_ROUND_DETECTED,
            "source has pool data but no DE/tableau — qualifier round, "
            "does not contribute to ranklist (skipping per ADR-067 / "
            "structural pool-only rule)",
        )
    if not p.results:
        raise HaltError(HaltReason.IR_INVALID, "ParsedTournament has no results")
    if p.parsed_date is None:
        raise HaltError(HaltReason.IR_INVALID, "ParsedTournament.parsed_date is required")
    if p.weapon is None:
        raise HaltError(HaltReason.IR_INVALID, "ParsedTournament.weapon is required")
    # gender=None is INTENTIONALLY allowed (user instruction 2026-05-27, ADR-34).
    # Some organizers publish brackets with no gender marker in AltName and
    # `Sexe="X"` (e.g. PPW5 'Szabla kat. 4'). Cross-gender / mixed tournaments
    # are legitimate; ADR-34 reassigns women's points to the women's ranklist
    # at query time via fn_effective_gender. The draft writer defaults the
    # stored gender to 'M' so the NOT NULL enum_gender column accepts the row;
    # the ranking-query layer does the right thing afterwards.


# ===========================================================================
# S2 — Resolve event by date
# ===========================================================================


def s2_resolve_event(ctx: PipelineContext, db: Any) -> None:
    """Resolve the event for this parse.

    Phase 5: prefer ctx.event_code (set by the operator-driven runner) and
    look up directly by code — avoids the active-season assumption that
    breaks historical re-ingest.

    Legacy path: if event_code is unset (older callers, file-import flows),
    fall back to find_event_by_date which still uses the active season.

    Halts: EVENT_NOT_RESOLVED if neither lookup finds the event.
    """
    event = None
    if ctx.event_code:
        event = db.find_event_by_code(ctx.event_code)
        if event is None:
            raise HaltError(
                HaltReason.EVENT_NOT_RESOLVED, f"No event found for txt_code={ctx.event_code!r}"
            )

        # Phase 5: resolve the season by event dates, not by the FK on the
        # event row (some historical events have wrong id_season). Find the
        # season whose date range contains BOTH event.dt_start and dt_end.
        # Exactly one match required; zero or many is a showstopper.
        if hasattr(db, "find_seasons_containing_dates"):
            ev_start = event.get("dt_start")
            ev_end = event.get("dt_end") or ev_start
            ev_start_s = str(ev_start)[:10] if ev_start else None
            ev_end_s = str(ev_end)[:10] if ev_end else None
            if ev_start_s and ev_end_s:
                seasons = db.find_seasons_containing_dates(ev_start_s, ev_end_s)
                if len(seasons) == 0:
                    raise HaltError(
                        HaltReason.EVENT_NOT_RESOLVED,
                        f"No season contains event dates "
                        f"{ev_start_s} – {ev_end_s} (event {ctx.event_code!r})",
                    )
                if len(seasons) > 1:
                    codes = ", ".join(s.get("txt_code", "?") for s in seasons)
                    raise HaltError(
                        HaltReason.EVENT_NOT_RESOLVED,
                        f"Multiple seasons contain event dates "
                        f"{ev_start_s} – {ev_end_s}: {codes} (showstopper — "
                        f"season ranges overlap)",
                    )
                season = seasons[0]
                from datetime import date as _date

                dt_end = season["dt_end"]
                if isinstance(dt_end, str):
                    try:
                        dt_end = _date.fromisoformat(dt_end[:10])
                    except ValueError:
                        dt_end = None
                if dt_end:
                    ctx.season_end_year = dt_end.year
                # Stamp resolved season on the event dict for downstream stages
                event["id_season"] = season["id_season"]
                event["txt_season_code"] = season.get("txt_code")
    else:
        date_str = ctx.parsed.parsed_date.isoformat()
        event = db.find_event_by_date(date_str)
        if event is None:
            raise HaltError(
                HaltReason.EVENT_NOT_RESOLVED,
                f"No event scheduled for date {date_str} in active season",
            )
    ctx.event = event


# ===========================================================================
# S3 — Detect combined-pool from raw_age_marker
# ===========================================================================


def s3_detect_combined_pool(ctx: PipelineContext, db: Any) -> None:
    """Set ctx.is_combined_pool=True if any row has ≥2 V-cat tokens in
    raw_age_marker (e.g., 'v0v1', 'v0v1v2v3').

    No halt — single-cat is the default.
    """
    for r in ctx.parsed.results:
        if r.raw_age_marker and len(_VCAT_TOKEN.findall(r.raw_age_marker)) >= 2:
            ctx.is_combined_pool = True
            return
    ctx.is_combined_pool = False


# ===========================================================================
# S4 — Split via fn_age_categories_batch
# ===========================================================================


def s4_split_via_batch(ctx: PipelineContext, db: Any) -> None:
    """For combined pools, resolve each fencer's V-cat in ONE batch RPC.

    Splitter overrides applied first:
      - vcat_overrides bypass the batch (operator declared the V-cat directly)
      - birth_year_overrides replace the row's birth_year before the batch call

    Halts: SPLITTER_UNRESOLVED if any fencer has no birth_year (and no
    vcat_override / birth_year_override to fill the gap).
    """
    if not ctx.is_combined_pool:
        return  # No-op for single-cat tournaments

    so = ctx.overrides.splitter
    splits: dict[str, list] = defaultdict(list)
    pending: list[tuple[Any, int]] = []  # (ParsedResult, effective_birth_year)
    unresolved: list[str] = []

    for r in ctx.parsed.results:
        # vcat override wins (no birth_year computation needed)
        vcat = so.vcat_for(r.fencer_name)
        if vcat is not None:
            splits[vcat].append(r)
            continue

        # birth_year override replaces row value
        by = so.birth_year_for(r.fencer_name)
        if by is None:
            by = r.birth_year
        if by is None:
            unresolved.append(r.fencer_name)
            continue

        pending.append((r, by))

    if unresolved:
        raise HaltError(
            HaltReason.SPLITTER_UNRESOLVED,
            f"Combined-pool fencers without birth_year (and no override): {unresolved}",
        )

    if pending:
        bys = [t[1] for t in pending]
        cat_map = db.call_age_categories_batch(bys, ctx.season_end_year)

        for r, by in pending:
            cat = cat_map.get(by)
            if cat is None:
                unresolved.append(f"{r.fencer_name} (birth_year={by} → under 30)")
            else:
                splits[cat].append(r)

        if unresolved:
            raise HaltError(
                HaltReason.SPLITTER_UNRESOLVED, f"Combined-pool fencers under 30: {unresolved}"
            )

    ctx.splits = dict(splits)


# ===========================================================================
# S5 — Detect joint-pool siblings (override-driven)
# ===========================================================================


def s5_detect_joint_pool(ctx: PipelineContext, db: Any) -> None:
    """Populate ctx.joint_pool_siblings from the joint_pool override section.

    Phase 3 scope: override-driven only. Auto-detection by url_results
    sibling-grouping is performed at commit time inside fn_commit_event_draft
    (Phase 2). This stage just surfaces the operator's force-flag intent so
    the diff renders the correct sibling grouping.
    """
    siblings: set[str] = set()
    for o in ctx.overrides.joint_pool:
        siblings.add(o.tournament_code)
        siblings.update(o.siblings)
    ctx.joint_pool_siblings = sorted(siblings)


# ===========================================================================
# S6 — Resolve identity + alias writeback + V0/EVF check
# ===========================================================================


def s6_resolve_identity(ctx: PipelineContext, db: Any) -> None:
    """Run identity resolution per row.

    Order of precedence:
      1. V0/EVF check (R005b) — halt before any matcher work if violated.
      2. Identity override → AUTO_MATCHED (link) or AUTO_CREATED (create_fencer).
      3. Match-method override → forces classification, runs matcher for id_fencer.
      4. Standard matcher path → AUTO_MATCHED / PENDING / AUTO_CREATED-or-EXCLUDED.

    Domestic vs international decision:
      - PPW/MPW → AUTO_CREATED on UNMATCHED (R006).
      - PEW/MEW/MSW → EXCLUDED on UNMATCHED.

    Halts: V0_PROHIBITED_ON_INTERNATIONAL on V0 + (EVF|FIE) per R005b.
    """
    organizer = _organizer_for_event(ctx.event)

    # Build (cat, ParsedResult) tuples — splits if combined, else category_hint.
    if ctx.is_combined_pool and ctx.splits is not None:
        rows = [(cat, r) for cat, results in ctx.splits.items() for r in results]
    else:
        cat = ctx.parsed.category_hint
        rows = [(cat, r) for r in ctx.parsed.results]

    # ADR-106 §1: an international event's rows are decided by identity before
    # anything else looks at them, the V0 check included; a rejected row is gone.
    fencer_db = db.fetch_fencer_db()
    try:
        ctx.overrides = resolve_fencer_keys(ctx.overrides, fencer_db)
    except OverrideValidationError as e:
        raise HaltError(HaltReason.OVERRIDE_INVALID, str(e)) from e
    triples = list(_admit_international_rows(ctx, rows, fencer_db, db))
    rows = [(cat, r) for cat, r, _a in triples]

    # V0/EVF check FIRST — halt before fetching fencer DB. Keyed on the route
    # too, so every international organizer's events are checked.
    if organizer in ("EVF", "FIE") or _is_international_intake(ctx.event):
        # Both predicates are False for a None event.
        assert ctx.event is not None
        for cat, r in rows:
            if cat == "V0":
                raise HaltError(
                    HaltReason.V0_PROHIBITED_ON_INTERNATIONAL,
                    f"V0 result in {organizer if organizer in ('EVF', 'FIE') else 'international'} "
                    f"event ({ctx.event.get('txt_code')!r}): "
                    f"{r.fencer_name} (R005b — fix upstream data, no override path)",
                )

    domestic = _is_domestic(ctx.event)
    entered = fold_federation if _is_international_intake(ctx.event) else (lambda _c: None)

    # ADR-064: asymmetric F-bracket filter — domestic events only. When
    # parsed.gender is 'F' on a SPWS-organized bracket, M-gender candidates
    # are dropped from the matcher's candidate set (federation rule: men
    # cannot legitimately appear in women's tournaments). bracket_gender
    # stays None for non-domestic events and for compound brackets where
    # parsed.gender hasn't been set yet (ADR-056 V-cat split happens at s7).
    parsed_gender = getattr(ctx.parsed, "gender", None)
    matcher_bracket_gender = parsed_gender if domestic else None

    matches: list[StageMatchResult] = []
    for cat, r, admission in triples:
        if admission is not None:
            matches.append(_admitted_match(r, admission))
            continue
        # Path 1: identity override
        ovr = ctx.overrides.identity_for(r.fencer_name)
        if ovr is not None:
            if ovr.id_fencer is not None:
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=ovr.id_fencer,
                        confidence=100.0,
                        method="AUTO_MATCHED",
                        notes="identity override (link)",
                        entered_for=entered(getattr(r, "fencer_country", None)),
                    )
                )
            else:
                # create_fencer: id_fencer left None — caller (commit RPC or
                # admin) must materialize the new fencer before insert.
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=None,
                        confidence=100.0,
                        method="AUTO_CREATED",
                        notes=f"identity override (create_fencer): {ovr.create_fencer}",
                    )
                )
            continue

        # Path 2: match-method override (still runs matcher to capture id_fencer)
        mm = ctx.overrides.match_method_for(r.fencer_name)
        if mm is not None:
            best = find_best_match(
                r.fencer_name,
                fencer_db,
                age_category=cat,
                season_end_year=ctx.season_end_year,
                bracket_gender=matcher_bracket_gender,
            )
            matches.append(
                StageMatchResult(
                    scraped_name=r.fencer_name,
                    place=r.place,
                    id_fencer=best.id_fencer,
                    confidence=best.confidence,
                    method=mm.force_method,
                    notes=f"match_method override: {mm.note or 'forced'}",
                    entered_for=entered(getattr(r, "fencer_country", None)),
                )
            )
            continue

        # Path 3a: a domestic row the exact step cannot decide waits — namesakes
        # the birth year does not tell apart, or a two-category gap. The matcher
        # below would accept an estimated year it cannot verify.
        if domestic:
            lookup = _lookup_exact_fencer(
                r.fencer_name,
                getattr(r, "fencer_country", None),
                fencer_db,
                cat,
                ctx.season_end_year,
            )
            if lookup.undecided:
                matches.append(undecided_match(r, lookup, cat, ctx.season_end_year))
                continue

        # Path 3: standard matcher
        best = find_best_match(
            r.fencer_name,
            fencer_db,
            age_category=cat,
            season_end_year=ctx.season_end_year,
            bracket_gender=matcher_bracket_gender,
        )
        method = best.status  # AUTO_MATCHED | PENDING | UNMATCHED
        if method == "UNMATCHED":
            method = "AUTO_CREATED" if domestic else "EXCLUDED"

        matches.append(
            StageMatchResult(
                scraped_name=r.fencer_name,
                place=r.place,
                id_fencer=best.id_fencer,
                confidence=best.confidence,
                method=method,
            )
        )

    ctx.matches = matches


# ===========================================================================
# S7 — Validate count + URL→data
# ===========================================================================


def s7_validate(ctx: PipelineContext, db: Any) -> None:
    """Validate result count + URL→data per-field comparison (Phase 4 ADR-052).

    Two sub-stages combined:

      a) Count: compare len(ctx.matches) to parsed.raw_pool_size.
         Halts COUNT_MISMATCH on diff > 1; off-by-one warns.

      b) URL→data: opportunistic per-field comparison between scraped
         metadata (ctx.parsed) and the canonical event row (ctx.event).
         Six halt-fields (date / weapon / gender / age category / country
         / city); name warns. PEW weapon-mismatch sets ctx.pew_cascade_pending
         instead of halting. Combined-pool sources skip age-category.
         Cert_ref source skips URL→data entirely (no URL to validate).
         Skipped when ctx.event is None (e.g. legacy / unit-test paths).
    """
    from python.pipeline.ir import SourceKind
    from python.pipeline.url_validation import (
        ScrapedMetadata,
        validate_metadata,
    )

    # ---- (a) Count validation ----
    # The rows the admission rejected were parsed too: the parse is complete
    # when matches + rejected account for the whole source bracket (ADR-106).
    expected = ctx.parsed.raw_pool_size
    actual = len(ctx.matches) + len(ctx.rejected)

    if expected is not None:
        diff = actual - expected
        if abs(diff) > 1:
            raise HaltError(
                HaltReason.COUNT_MISMATCH,
                f"Result count {actual} differs from raw_pool_size {expected} "
                f"by {diff:+d} — outside off-by-one tolerance",
            )
        if diff != 0:
            ctx.warnings.append(
                f"Count diff (within tolerance): actual={actual} vs expected={expected}"
            )

    ctx.count_validation = {"expected": expected, "actual": actual, "ok": True}

    # ---- (b) URL→data validation (ADR-052) ----
    if ctx.event is None:
        ctx.warnings.append("S7: no event resolved; URL→data validation skipped")
        return
    if ctx.parsed.source_kind == SourceKind.CERT_REF:
        # Cert_ref pulls from the snapshot table — no URL to cross-check.
        ctx.warnings.append("S7: cert_ref source — URL→data validation skipped")
        return

    scraped = ScrapedMetadata(
        parsed_date=ctx.parsed.parsed_date,
        weapon=ctx.parsed.weapon,
        gender=ctx.parsed.gender,
        age_category=ctx.parsed.category_hint,
        is_combined_pool=ctx.is_combined_pool,
        city=ctx.parsed.city,
        country=ctx.parsed.country,
        tournament_name=ctx.parsed.tournament_name,
    )
    val = validate_metadata(ctx.event, scraped)
    ctx.url_validation = val
    ctx.pew_cascade_pending = val.pew_cascade_pending

    for w in val.warns:
        ctx.warnings.append(f"S7 warn: {w.message}")

    if val.has_halt:
        summary = "; ".join(f"{f.field}: {f.message}" for f in val.halts)
        raise HaltError(HaltReason.URL_DATA_MISMATCH, summary)


# ===========================================================================
# ADR-056 — V-cat split by post-match fencer birth year (Phase 5)
# ===========================================================================


def vcat_for_age(age: int | None) -> str | None:
    """Map an age (years on the event year) to a V-cat enum value.

    < 40 → V0, 40-49 → V1, 50-59 → V2, 60-69 → V3, ≥ 70 → V4.
    Returns None for None / negative age.
    """
    if age is None or age < 0:
        return None
    if age < 40:
        return "V0"
    if age < 50:
        return "V1"
    if age < 60:
        return "V2"
    if age < 70:
        return "V3"
    return "V4"


def s7_split_by_vcat(ctx: PipelineContext, db: Any) -> None:
    """Group matched fencers by V-cat.

    ADR-056 (revised 2026-05-03): bracket-label V-cat overrides BY derivation
    for past tournaments. When `ctx.parsed.category_hint` is a single V-cat
    string (e.g. parsed from FTL `Vet Men's Saber` → V1), every matched
    fencer is grouped under that V-cat regardless of canonical BY+season_end
    math. The organizer's bracket placement is the source of truth for past
    tournament data; applying canonical BY-V-cat across a season boundary
    (a fencer turning 50 on event date but season end is next year) would
    retroactively move their result into a ranklist they never competed in.

    Joint-pool brackets (parsed name returns a list → `category_hint=None`)
    keep the BY-derivation path: each fencer's V-cat comes from
    `BY + ctx.season_end_year`. ADR-049's `bool_joint_pool_split` flags these.

    ADR-056 amend (2026-06-27): a **mixed-gender** bracket (>1 distinct
    matched-fencer gender) ALSO takes the BY-derivation path even when it carries
    a single category_hint. Its label is untrustworthy (low-turnout cross-gender
    event) and Guard 2 deliberately leaves such guests' BYs un-aligned to the
    label, so forcing the label here would file a guest under a V-cat that
    contradicts her BY (fn_assert_result_vcat would reject it). Single-GENDER
    label brackets keep label-wins — reconcile already aligned their BY and the
    GP1 regression depends on it. Gender itself is resolved at query time
    (ADR-034 fn_effective_gender), so no per-gender split is needed here.

    Inputs:  ctx.matches with id_fencer set on AUTO_MATCHED / AUTO_CREATED rows.
             ctx.parsed.category_hint — single V-cat str (bracket label) or None.
    Outputs: ctx.vcat_groups: {V-cat: [StageMatchResult]}
             ctx.is_joint_pool: True iff vcat_groups has ≥2 V-cats
             ctx.unassigned_matches: PENDING / UNMATCHED / null-BY rows for review

    Does not raise. Operator decides whether unassigned rows block commit.
    """
    bracket_vcat = getattr(ctx.parsed, "category_hint", None)

    groups: dict[str, list] = {}
    unassigned: list = []

    matched_ids = [m.id_fencer for m in ctx.matches if getattr(m, "id_fencer", None) is not None]
    mixed_gender = False
    if matched_ids and hasattr(db, "fetch_genders_batch"):
        gmap = db.fetch_genders_batch(matched_ids) or {}
        mixed_gender = len({g for g in gmap.values() if g in ("M", "F")}) > 1

    if isinstance(bracket_vcat, str) and bracket_vcat and not mixed_gender:
        # Single-V-cat bracket: every matched fencer goes to the bracket V-cat.
        # BY-unknown matched fencers are still placed in the bracket (organizer
        # already accepted them) — admin reviews BY mismatches via staging .md.
        for m in ctx.matches:
            if getattr(m, "id_fencer", None) is None:
                unassigned.append(m)
                continue
            groups.setdefault(bracket_vcat, []).append(m)
    else:
        # Joint-pool: BY-derivation per fencer (existing ADR-056 behaviour).
        # Reference year is season_end_year — V-cat = age at end of season.
        reference_year = ctx.season_end_year
        matched_ids = [
            m.id_fencer for m in ctx.matches if getattr(m, "id_fencer", None) is not None
        ]
        by_map: dict[int, int | None] = (
            db.fetch_birth_years_batch(matched_ids)
            if matched_ids and hasattr(db, "fetch_birth_years_batch")
            else {}
        )
        for m in ctx.matches:
            if m.id_fencer is None:
                unassigned.append(m)
                continue
            by = by_map.get(m.id_fencer)
            vcat = vcat_for_age(reference_year - by) if by is not None else None
            if vcat is None:
                unassigned.append(m)
                continue
            groups.setdefault(vcat, []).append(m)

    ctx.vcat_groups = groups
    ctx.unassigned_matches = unassigned
    ctx.is_joint_pool = len(groups) >= 2


# ===========================================================================
# Phase 5 — Pool-round structural detection (gender-distribution signal)
# ===========================================================================

# Minimum bracket size where the percentage rule is meaningful. Below this,
# tiny brackets pass regardless of gender mix (insufficient signal).
_POOL_CHECK_MIN_FENCERS = 4

# Pool round = "MASSIVE gender mix" per user 2026-05-02. ADR-034 allows
# a small number of cross-gender fencers in a real tournament (a woman
# competing in a men's bracket when there's no women's bracket); those
# get re-assigned at scoring time, the bracket is still a real tournament.
# Threshold combines absolute count + ratio so we don't flag ADR-034
# singletons-in-tiny-brackets nor a couple of cross-gender entries in a
# medium bracket.
_POOL_CHECK_MIN_MINORITY_COUNT = 3  # ≥3 cross-gender fencers (more than ADR-034 noise)
_POOL_CHECK_MIN_MINORITY_RATIO = 0.20  # ≥20% minority share (genuine mix)


def s7_pool_round_check(ctx: PipelineContext, db: Any) -> None:
    """Halt the bracket if its matched-fencer gender distribution looks
    like a pool round (M+F mixed) rather than a real per-gender tournament.

    Phase 5 (post-ADR-056 follow-up): the FTL splitter classifies brackets
    by display name, but pool rounds aren't always named recognizably.
    Real per-gender tournaments have near-pure gender distribution (single-
    fencer outliers tolerated). Pool rounds are deeply mixed.

    Halts: POOL_ROUND_DETECTED if minority-gender share ≥
    _POOL_CHECK_MIN_MINORITY_RATIO in a bracket of ≥
    _POOL_CHECK_MIN_FENCERS matched fencers.

    Also halts if the bracket's parsed gender disagrees with the
    matched-fencer majority gender (data error / misnamed bracket).

    No-op when:
      - Fewer than _POOL_CHECK_MIN_FENCERS matched fencers (insufficient signal).
      - No matched fencers carry id_fencer (all PENDING/UNMATCHED).
      - DB doesn't expose fetch_genders_batch (defensive — keeps tests green).
    """
    matched_ids = [m.id_fencer for m in ctx.matches if getattr(m, "id_fencer", None) is not None]
    if len(matched_ids) < _POOL_CHECK_MIN_FENCERS:
        return  # insufficient signal
    if not hasattr(db, "fetch_genders_batch"):
        return

    gender_map = db.fetch_genders_batch(matched_ids) or {}
    genders = [gender_map.get(i) for i in matched_ids]
    genders = [g for g in genders if g in ("M", "F")]
    if len(genders) < _POOL_CHECK_MIN_FENCERS:
        return

    n = len(genders)
    n_m = sum(1 for g in genders if g == "M")
    n_f = n - n_m
    minority = min(n_m, n_f)
    minority_ratio = minority / n

    # Mixed-gender pool round: ≥3 cross-gender fencers AND ≥20% minority share
    # (both must apply — ADR-034 allows up to ~2 cross-gender fencers in a
    # legit per-gender tournament; and 1-2 outliers in a tiny bracket can hit
    # 15-30% ratio without indicating a real pool round).
    if (
        minority >= _POOL_CHECK_MIN_MINORITY_COUNT
        and minority_ratio >= _POOL_CHECK_MIN_MINORITY_RATIO
    ):
        ctx.is_pool_round = True
        raise HaltError(
            HaltReason.POOL_ROUND_DETECTED,
            f"bracket has {n_m}M/{n_f}F (minority {minority_ratio:.0%}, "
            f"count {minority}) — looks like a pool round, not a per-gender "
            f"tournament; above ADR-034 cross-gender tolerance",
        )

    # Wrong-name bracket: parsed gender disagrees with majority
    parsed_gender = getattr(ctx.parsed, "gender", None)
    majority_gender = "M" if n_m >= n_f else "F"
    if parsed_gender and parsed_gender != majority_gender:
        ctx.is_pool_round = True
        raise HaltError(
            HaltReason.POOL_ROUND_DETECTED,
            f"bracket parsed as gender={parsed_gender!r} but matched-fencer "
            f"majority is {majority_gender!r} ({n_m}M/{n_f}F) — name/data mismatch",
        )
