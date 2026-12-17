"""ResolveFencers — the merged, early identity plugin (ADR-070, design §5.1).

Folds the old Stage-0 (roster reconcile) ⊕ Stage-6 (fuzzy match) into ONE plugin
that owns *name → governed fencer* and runs FIRST of the core, before the split.
Its own per-row V-cat comes from `_row_authoritative_vcat` (category_hint /
per-fencer raw_age_marker / source BY) — NOT from `splits` — which is exactly why
it can run before `SplitByAge`.

Two phases (one plugin, all name→fencer logic in one place):
  PHASE A — exact, high precision: settle the roster. Post-fold exact match
            (ADR-003, ~0 false positives); on hit, reconcile a conflicting stored
            BY to the V-cat band midpoint (ADR-056).
  PHASE B — fuzzy, against the now-reconciled roster: link iff the matcher returns
            its calibrated AUTO_MATCHED status (or conf ≥ an explicit
            `auto_link_threshold` override); else CREATE a new fencer at the band
            midpoint. Asymmetric safety — create-over-uncertain-link; duplicates
            are swept by DEDUP_SWEEP (ADR-071, M5).

Reuses the existing helpers verbatim (`lookup_exact_with_readings`, `_row_authoritative_vcat`,
`vcat_for_age`, `find_best_match`, `estimate_birth_year`, `db.insert_fencer`,
`db.update_fencer_birth_year`) — no new domain logic, only a new orchestration.
effects: master_data — emits the change that drives self-healing recompute (ADR-072).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from python.matcher.fuzzy_match import find_best_match
from python.matcher.pipeline import estimate_birth_year
from python.pipeline.age_split import birth_year_to_vcat
from python.pipeline.core.contract import Context, PluginKind, Services
from python.pipeline.international_admission import (
    BY_AGE_MARK,
    BY_BRACKET,
    BY_ENTRY_LIST,
    BY_NONE,
    BY_SOURCE,
    NEW,
    bracket_age_categories,
    estimate_category,
    fold_federation,
    mark_category,
    roster_nationality,
)
from python.pipeline.overrides import resolve_fencer_keys
from python.pipeline.plugins.base import BasePlugin
from python.pipeline.plugins.bridge import get_pctx
from python.pipeline.stages import (
    _admit_international_rows,
    _admitted_match,
    _bracket_mixed_gender,
    _declared_for,
    _is_domestic,
    _is_international_intake,
    _row_authoritative_vcat,
    declared_birth_years,
    lookup_exact_with_readings,
    reconcile_fencer_birth_year,
    record_undecided,
    undecided_match,
)
from python.pipeline.types import StageMatchResult
from python.scrapers.name_cells import readings_for


class ResolveFencers(BasePlugin):
    name = "ResolveFencers"
    kind = PluginKind.MUTATOR
    reads = frozenset({"parsed", "event"})
    writes = frozenset({"matches"})
    effects = frozenset({"master_data"})

    def run(self, ctx: Context, svc: Services) -> None:
        if ctx.params.get("scope") == "whole_roster":
            self._sweep(ctx, svc)  # DEDUP_SWEEP (ADR-071) — same dedup logic, whole roster
            return
        pctx = get_pctx(ctx)
        assert pctx is not None, (
            "ResolveFencers.run: PipelineContext bridge not set up — "
            "ResolveFencers must run after ParseSource (ingest.py) calls ensure_pctx()"
        )
        db = svc.db
        domestic = _is_domestic(pctx.event)
        intake = ctx.params.get("intake")
        pzsz_senior = intake == "PZSZ_SENIOR"
        season_end = pctx.season_end_year
        parsed_gender = getattr(pctx.parsed, "gender", None)
        # PZSz senior brackets are gender-specific like domestic ones (ADR-064
        # applies the same way); only the deferred international path has no
        # bracket_gender signal.
        bracket_gender = parsed_gender if (domestic or pzsz_senior) else None
        auto_thresh = (svc.config or {}).get("auto_link_threshold")  # optional recalibration knob

        fencer_db = db.fetch_fencer_db()
        # P3.OV20: an override entry that names its fencer gets this
        # environment's id (fencer ids differ between LOCAL, CERT and PROD).
        pctx.overrides = resolve_fencer_keys(pctx.overrides, fencer_db)
        rows = [
            (_row_authoritative_vcat(pctx, r), r)
            for r in pctx.parsed.results
            if not getattr(r, "bool_excluded", False)
        ]
        # ADR-106 §1: an international event's rows are decided by identity and
        # never reach the exact or fuzzy phase, so no foreign name links or
        # creates a fencer. A row printed POL follows ADR-129: its own four
        # steps, else a new fencer. A row the override file names keeps its
        # override.
        if _is_international_intake(pctx.event):
            written_aliases: list[dict] = []
            self._finish(
                ctx,
                pctx,
                self._international(ctx, pctx, rows, db, fencer_db, season_end, written_aliases),
                written_aliases,
            )
            return

        matches: list[StageMatchResult] = []
        touched: dict[int, str] = {}
        remaining: list[tuple[str | None, Any]] = []
        # The birth years declared at registration for this event, the rule
        # Stage 0 already follows (ADR-056 amendment 2026-09-25; DECL.RF.01–05).
        # Empty for an event without registrations, so nothing changes there.
        declared = declared_birth_years(pctx, db)
        alias_writebacks: list[dict] = []  # G4: scraped→canonical pairs recorded as aliases

        # ---- PHASE A — exact match, then BY reconcile ----
        # Resolve exact/override identities FIRST (deferring reconcile), so the
        # bracket's gender mix is known before any BY calibration: a mixed-gender
        # bracket must not move anyone's BY (ADR-056 amend, Guard 2).
        override_at: dict[int, Any] = {}
        exact_at: dict[int, int] = {}
        undecided_at: dict[int, Any] = {}
        matched_ids: list[int] = []
        for idx, (vcat, r) in enumerate(rows):
            ovr = pctx.overrides.identity_for(r.fencer_name)
            if ovr is not None:
                override_at[idx] = ovr
                if ovr.id_fencer is not None:
                    matched_ids.append(ovr.id_fencer)
                continue
            # Namesakes are told apart by birth year; a two-category gap is a
            # data error (NAMESAKE.01–09). An undecided row never reaches the
            # fuzzy phase, which would create a fencer for it.
            lookup = lookup_exact_with_readings(
                r.fencer_name,
                readings_for(pctx.parsed, r),
                getattr(r, "fencer_country", None),
                fencer_db,
                vcat,
                season_end,
            )
            if lookup.id_fencer is not None:
                exact_at[idx] = lookup.id_fencer
                matched_ids.append(lookup.id_fencer)
            elif lookup.undecided:
                undecided_at[idx] = lookup
            else:
                remaining.append((vcat, r))

        bracket_mixed = _bracket_mixed_gender(matched_ids, fencer_db, parsed_gender)

        source = getattr(pctx.parsed.source_kind, "value", str(pctx.parsed.source_kind))
        for idx, (vcat, r) in enumerate(rows):
            if idx in override_at:
                matches.append(
                    self._from_override(r, override_at[idx], fencer_db, season_end, vcat)
                )
            elif idx in undecided_at:
                record_undecided(pctx, r.fencer_name, undecided_at[idx], vcat, season_end, source)
                matches.append(undecided_match(r, undecided_at[idx], vcat, season_end))
            elif idx in exact_at:
                gby = self._reconcile_by(
                    ctx,
                    db,
                    fencer_db,
                    exact_at[idx],
                    vcat,
                    season_end,
                    touched,
                    r,
                    bracket_mixed,
                    declared_birth_year=_declared_for(declared, r.fencer_name),
                )
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=exact_at[idx],
                        confidence=100.0,
                        method="AUTO_MATCHED",
                        governed_birth_year=gby,
                        notes="exact",
                    )
                )

        # ---- PHASE B — fuzzy link-or-create ----
        for vcat, r in remaining:
            best = find_best_match(
                r.fencer_name,
                fencer_db,
                age_category=vcat,
                season_end_year=season_end,
                bracket_gender=bracket_gender,
                auto_match_threshold=auto_thresh,
            )
            mm = pctx.overrides.match_method_for(r.fencer_name)
            if mm is not None:
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=best.id_fencer,
                        confidence=best.confidence,
                        method=mm.force_method,
                        governed_birth_year=self._gby_of(
                            fencer_db, best.id_fencer, vcat, season_end
                        ),
                        notes=f"match_method override: {mm.note or 'forced'}",
                    )
                )
                continue

            if best.id_fencer is not None and self._should_link(best, auto_thresh):
                # Unchanged (ADR-129 §5). No connector has update_fencer_aliases,
                # so this writes nothing on LOCAL, CERT or PROD; ADR-129 D4
                # gives the domestic route the alias write of the plan later.
                self._domestic_alias_writeback(db, best.id_fencer, r.fencer_name)
                alias_writebacks.append(
                    {
                        "scraped": r.fencer_name,
                        "id_fencer": best.id_fencer,
                        "canonical": best.matched_name,
                    }
                )
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=best.id_fencer,
                        confidence=best.confidence,
                        method="AUTO_MATCHED",
                        governed_birth_year=self._gby_of(
                            fencer_db, best.id_fencer, vcat, season_end
                        ),
                        notes="fuzzy-link",
                    )
                )
            elif pzsz_senior:
                # design §07 item 4: only an existing canonical fencer or an
                # approved exact alias auto-links (Phase A already covers
                # that). Anything else here is Phase B fuzzy territory --
                # never auto-created, never silently excluded. A found-but-
                # uncertain candidate is PENDING (queued for Admin review by
                # CommitPzszSenior, via `alternatives`); no candidate at all
                # is a genuine non-match, dropped exactly like EXCLUDED.
                if best.id_fencer is not None:
                    matches.append(
                        StageMatchResult(
                            scraped_name=r.fencer_name,
                            place=r.place,
                            id_fencer=None,
                            confidence=best.confidence,
                            method="PENDING",
                            alternatives=[
                                {
                                    "id_fencer": best.id_fencer,
                                    "name": best.matched_name,
                                    "confidence": best.confidence,
                                }
                            ],
                            notes="PZSz senior: uncertain match queued for review",
                        )
                    )
                else:
                    matches.append(
                        StageMatchResult(
                            scraped_name=r.fencer_name,
                            place=r.place,
                            id_fencer=None,
                            confidence=best.confidence,
                            method="EXCLUDED",
                            notes="PZSz senior: no candidate",
                        )
                    )
            elif domestic:
                new_id, gby = self._create(
                    db,
                    fencer_db,
                    r,
                    vcat,
                    season_end,
                    parsed_gender,
                    ctx,
                    best=best,
                    declared_by=_declared_for(declared, r.fencer_name),
                )
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=new_id,
                        confidence=best.confidence,
                        method="AUTO_CREATED",
                        governed_birth_year=gby,
                        notes="created (create-over-uncertain-link)",
                    )
                )
            else:  # international (deferred §12) — exclude
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=None,
                        confidence=best.confidence,
                        method="EXCLUDED",
                    )
                )

        self._finish(ctx, pctx, matches, alias_writebacks)

    def _international(
        self, ctx, pctx, rows, db, fencer_db, season_end, alias_writebacks
    ) -> list[StageMatchResult]:
        """ADR-106 §1: each row's admission, or its override. ADR-129: a NEW
        row makes its fencer, and a fuzzy link writes its alias."""
        matches: list[StageMatchResult] = []
        gender = getattr(pctx.parsed, "gender", None)
        deleted = _deleted_names(db)
        held = bracket_age_categories(pctx.parsed)
        for vcat, r, admission in _admit_international_rows(pctx, rows, fencer_db, db):
            if admission is not None and admission.decision == NEW and _is_deleted(r, deleted):
                # ADR-129 release 2 (C3, Q1 A): the administrator deleted this
                # fencer; the ingest does not make him again or store his row.
                matches.append(
                    StageMatchResult(
                        scraped_name=r.fencer_name,
                        place=r.place,
                        id_fencer=None,
                        confidence=0.0,
                        method="EXCLUDED",
                        notes="a deleted fencer (ADR-129 release 2)",
                        entered_for=admission.entered_for,
                    )
                )
                continue
            if admission is not None and admission.decision == NEW:
                matches.append(
                    self._create_admitted(
                        ctx, db, fencer_db, r, vcat, season_end, gender, admission, held
                    )
                )
                continue
            if admission is not None:
                if admission.birth_year is not None and admission.id_fencer is not None:
                    self._take_row_year(pctx, db, fencer_db, r, vcat, admission)
                if admission.alias is not None and admission.id_fencer is not None:
                    self._alias_writeback(db, admission.id_fencer, admission.alias)
                    alias_writebacks.append(
                        {"scraped": admission.alias, "id_fencer": admission.id_fencer}
                    )
                matches.append(_admitted_match(r, admission))
                continue
            entered_for = fold_federation(getattr(r, "fencer_country", None))
            ovr = pctx.overrides.identity_for(r.fencer_name)
            if ovr is not None:
                m = self._from_override(r, ovr, fencer_db, season_end, vcat)
                matches.append(replace(m, entered_for=entered_for))
                continue
            mm = pctx.overrides.match_method_for(r.fencer_name)
            best = find_best_match(
                r.fencer_name, fencer_db, age_category=vcat, season_end_year=season_end
            )
            matches.append(
                StageMatchResult(
                    scraped_name=r.fencer_name,
                    place=r.place,
                    id_fencer=best.id_fencer,
                    confidence=best.confidence,
                    method=mm.force_method if mm is not None else "EXCLUDED",
                    notes=f"match_method override: {mm.note or 'forced'}" if mm else "",
                    entered_for=entered_for,
                )
            )
        return matches

    @staticmethod
    def _take_row_year(pctx, db, fencer_db, r, vcat, admission) -> None:
        """D10 A: a stored fencer whose own birth year is an estimate or
        unknown takes the known year of the row, confirmed. D14: a declared
        year in the category replaces a confirmed year. One write, and the
        move is in the run's report (the gate reads it, ADR-108 §5)."""
        row = next((f for f in fencer_db if f["id_fencer"] == admission.id_fencer), None)
        if row is None:
            return
        old = row.get("int_birth_year")
        overwrite = bool(getattr(admission, "overwrites_confirmed", False))
        if old == admission.birth_year and not row.get("bool_birth_year_estimated"):
            return
        db.update_fencer_birth_year(admission.id_fencer, admission.birth_year, estimated=False)
        row["int_birth_year"] = admission.birth_year
        row["bool_birth_year_estimated"] = False
        source = getattr(pctx.parsed.source_kind, "value", str(pctx.parsed.source_kind))
        pctx.reconciled_fencers.append(
            {
                "id_fencer": admission.id_fencer,
                "scraped_name": r.fencer_name,
                "vcat": vcat,
                "old_birth_year": old,
                "new_birth_year": admission.birth_year,
                "was_confirmed": overwrite,
                # The gate's DECLARED anchor (promotion/gate.py) for a D14 move.
                "anchor": "declared at registration" if overwrite else "birth year of the row",
                "source": source,
            }
        )

    def _create_admitted(
        self, ctx, db, fencer_db, r, vcat, season_end, gender, admission, held=()
    ) -> StageMatchResult:
        """ADR-129 §2: the new fencer of a NEW row, stored for the row in the
        same write. The birth year has the order of ADR-129 R18 (the user,
        17 Dec 2026): the entry list (the declared year of the registration),
        the year that the source gives for the row, an estimate from the age
        mark of the row, an estimate from a bracket of one age category. With
        none of them the fencer has no birth year (D2 A: the run goes on, and
        cert_apply sends the error). ``held`` is the age categories that the
        bracket holds: no year comes from a bracket of two or more."""
        data = admission.fencer
        if data is not None:
            new_id, gby = self._create(
                db,
                fencer_db,
                r,
                vcat,
                season_end,
                data.get("enum_gender") or gender,
                ctx,
                declared_by=data["int_birth_year"],
                name=(data["txt_surname"], data["txt_first_name"]),
                declared_fits=True,
                by_source=BY_ENTRY_LIST,
            )
            notes = "new fencer (registration, ADR-129)"
        else:
            own = tuple(held) or ((vcat,) if vcat else ())
            estimate = estimate_category(r, own)
            if admission.birth_year is not None:
                source = BY_SOURCE
            elif estimate is None:
                source = BY_NONE
            elif mark_category(getattr(r, "raw_age_marker", None)):
                source = BY_AGE_MARK
            else:
                source = BY_BRACKET
            new_id, gby = self._create(
                db,
                fencer_db,
                r,
                vcat,
                season_end,
                gender if gender in ("M", "F") else None,
                ctx,
                # D10 A: the year that the source gives for the row is his year.
                declared_by=admission.birth_year,
                declared_fits=admission.birth_year is not None,
                estimate_from=(estimate,),
                by_source=source,
                bracket_categories=list(own),
            )
            notes = f"new fencer ({admission.reason}, ADR-129)"
        return StageMatchResult(
            scraped_name=r.fencer_name,
            place=r.place,
            id_fencer=new_id,
            confidence=admission.confidence,
            method="AUTO_CREATED",
            governed_birth_year=gby,
            notes=notes,
            entered_for=admission.entered_for,
        )

    def _finish(self, ctx, pctx, matches, alias_writebacks) -> None:
        pctx.matches = matches
        ctx.set("matches", matches)
        # ADR-075: serialize identity resolution to the staging report. The legacy
        # pctx still carries created/reconciled/conflicts (kept for the bridge), but
        # the report channel is the file's self-contained source of truth.
        self.report(
            ctx,
            "IDENTITY",
            matches=[
                {
                    "scraped_name": m.scraped_name,
                    "id_fencer": m.id_fencer,
                    "place": m.place,
                    "method": m.method,
                    "confidence": m.confidence,
                    "governed_birth_year": m.governed_birth_year,
                    "notes": getattr(m, "notes", None),
                    # I7 (ADR-129 plan): the federation the source printed.
                    "entered_for": getattr(m, "entered_for", None),
                }
                for m in matches
            ],
            created=list(pctx.created_fencers),
            reconciled=list(pctx.reconciled_fencers),
            conflicts=list(pctx.reconcile_conflicts),
            alias_writebacks=alias_writebacks,
        )

    # ------------------------------------------------------------------ #
    # DEDUP_SWEEP — whole-roster dedup (ADR-071), same primitive (fn_merge_fencers)
    # ------------------------------------------------------------------ #
    def _sweep(self, ctx: Context, svc: Services) -> None:
        from python.matcher.fuzzy_match import normalize_name
        from python.pipeline.stages import _norm_nat

        db = svc.db
        groups: dict[tuple, list[int]] = {}
        for f in db.fetch_fencer_db():
            key = (
                normalize_name(f.get("txt_surname") or "", use_diacritic_folding=True),
                normalize_name(f.get("txt_first_name") or "", use_diacritic_folding=True),
                _norm_nat(f.get("txt_nationality")),
            )
            groups.setdefault(key, []).append(f["id_fencer"])

        merged: list[tuple[int, int]] = []
        for ids in groups.values():
            if len(ids) > 1:
                survivor = min(ids)  # stable survivor choice
                for dup in sorted(ids):
                    if dup != survivor:
                        db.merge_fencers(survivor, dup)  # re-point + fold + enqueue both
                        merged.append((survivor, dup))
        ctx.data["_merged_pairs"] = merged  # for the Notify summary
        ctx.set("matches", [])  # whole-roster: no per-row matches

    # ------------------------------------------------------------------ #
    # policy
    # ------------------------------------------------------------------ #
    @staticmethod
    def _should_link(best, auto_thresh) -> bool:
        """Calibrated link policy. Default: the matcher's AUTO_MATCHED status
        (which already encodes the calibrated auto-threshold + ADR-064 gender
        filter + age tiebreak). An explicit numeric override recalibrates."""
        if auto_thresh is not None:
            return best.confidence >= auto_thresh
        return best.status == "AUTO_MATCHED"

    # ------------------------------------------------------------------ #
    # reuse of the Stage-0 reconcile / create primitives
    # ------------------------------------------------------------------ #
    def _reconcile_by(
        self,
        ctx,
        db,
        fencer_db,
        existing_id,
        vcat,
        season_end,
        touched,
        r,
        bracket_mixed=False,
        declared_birth_year=None,
    ) -> int | None:
        # Delegates to the single shared reconcile policy (not forked from s0),
        # with the year the fencer declared for this event (DECL.RF.04).
        return reconcile_fencer_birth_year(
            ctx.get("_legacy"),
            db,
            fencer_db,
            existing_id,
            vcat,
            season_end,
            touched,
            r.fencer_name,
            bracket_is_mixed_gender=bracket_mixed,
            declared_birth_year=declared_birth_year,
        )

    def _create(
        self,
        db,
        fencer_db,
        r,
        vcat,
        season_end,
        gender,
        ctx,
        best=None,
        declared_by=None,
        name: tuple[str, str] | None = None,
        declared_fits: bool = False,
        estimate_from: tuple[str | None] | None = None,
        by_source: str | None = None,
        bracket_categories: list[str] | None = None,
    ) -> tuple[int, int | None]:
        """A new fencer. ``name`` (surname, first name) replaces the parse of
        the printed name, and ``declared_fits`` says that the caller already
        checked the declared year against the bracket (ADR-129 §1 step 3,
        which accepts the year before the season's end year, EVF).

        ``estimate_from`` (ADR-129 R18) holds the category that gives the
        estimate of the birth year in place of ``vcat``: the age mark of the
        row, or a bracket of one age category, or None when no data gives a
        year. ``by_source`` says where the year comes from, and
        ``bracket_categories`` the age categories of the bracket: the run
        record keeps them for the error of a fencer with no data."""
        from python.matcher.fuzzy_match import parse_scraped_name

        surname, first_name = name or parse_scraped_name(r.fencer_name)
        nat = getattr(r, "fencer_country", None)
        # The year the fencer declared for this event, confirmed, when it fits
        # the bracket they fenced; otherwise the band midpoint, estimated, and
        # the disagreement is reported — the Stage 0 rule (DECL.RF.01–02).
        if declared_by is not None and (
            declared_fits or vcat is None or birth_year_to_vcat(declared_by, season_end) == vcat
        ):
            by, estimated = declared_by, False
        else:
            if declared_by is not None:
                source_kind = ctx.get("_legacy").parsed.source_kind
                ctx.get("_legacy").reconcile_conflicts.append(
                    {
                        "id_fencer": None,
                        "scraped_name": r.fencer_name,
                        "first_vcat": birth_year_to_vcat(declared_by, season_end),
                        "second_vcat": vcat,
                        "source": getattr(source_kind, "value", str(source_kind)),
                        "reason": "declared_vs_bracket",
                        "declared_birth_year": declared_by,
                    }
                )
            estimate = estimate_from[0] if estimate_from is not None else vcat
            by = estimate_birth_year(estimate, season_end) if estimate else None
            estimated = by is not None
        payload = {
            "txt_surname": surname,
            "txt_first_name": first_name,
            "int_birth_year": by,
            "bool_birth_year_estimated": estimated,
            "txt_nationality": roster_nationality(nat),
        }
        if gender:
            payload["enum_gender"] = gender
        new_id = db.insert_fencer(payload)
        fencer_db.append(
            {
                "id_fencer": new_id,
                "txt_surname": surname,
                "txt_first_name": first_name,
                "int_birth_year": by,
                "bool_birth_year_estimated": estimated,
                "txt_nationality": roster_nationality(nat),
                "enum_gender": gender,
                "json_name_aliases": [],
            }
        )
        # G5 (ADR-075): record the fuzzy near-miss the matcher rejected, so the
        # staging report can flag a creation that may actually be a duplicate.
        near_miss = None
        if best is not None and getattr(best, "matched_name", None) is not None:
            near_miss = {
                "id_fencer": best.id_fencer,
                "name": best.matched_name,
                "confidence": best.confidence,
            }
        ctx.get("_legacy").created_fencers.append(
            {
                "id_fencer": new_id,
                "scraped_name": r.fencer_name,
                "txt_surname": surname,
                "txt_first_name": first_name,
                "nationality": roster_nationality(nat),
                "vcat": vcat,
                "birth_year": by,
                "estimated": estimated,
                "near_miss": near_miss,
                # ADR-129 R18: where the year comes from ("none": no data).
                **({"birth_year_source": by_source} if by_source else {}),
                **({"bracket_categories": bracket_categories} if bracket_categories else {}),
            }
        )
        return new_id, by

    @staticmethod
    def _gby_of(fencer_db, id_fencer, vcat, season_end) -> int | None:
        row = next((f for f in fencer_db if f["id_fencer"] == id_fencer), None)
        if row is not None and row.get("int_birth_year") is not None:
            return row["int_birth_year"]
        return estimate_birth_year(vcat, season_end) if vcat else None

    def _from_override(self, r, ovr, fencer_db, season_end, vcat) -> StageMatchResult:
        if ovr.id_fencer is not None:
            return StageMatchResult(
                scraped_name=r.fencer_name,
                place=r.place,
                id_fencer=ovr.id_fencer,
                confidence=100.0,
                method="AUTO_MATCHED",
                governed_birth_year=self._gby_of(fencer_db, ovr.id_fencer, vcat, season_end),
                notes="identity override (link)",
            )
        return StageMatchResult(
            scraped_name=r.fencer_name,
            place=r.place,
            id_fencer=None,
            confidence=100.0,
            method="AUTO_CREATED",
            notes=f"identity override (create_fencer): {ovr.create_fencer}",
        )

    @staticmethod
    def _domestic_alias_writeback(db, id_fencer, scraped_name) -> None:
        """The domestic route's alias write, as before ADR-129: best effort,
        through update_fencer_aliases when the connector has it."""
        fn = getattr(db, "update_fencer_aliases", None)
        if callable(fn):
            try:
                fn(id_fencer, [scraped_name])
            except Exception:  # never block ingestion on an alias writeback
                pass

    @staticmethod
    def _alias_writeback(db, id_fencer, scraped_name) -> None:
        """Record the scraped spelling as an alias so the next run finds it
        (ADR-129 §1 step 4): ``add_fencer_alias``, which a recorded run keeps
        as a plan operation and the apply writes with
        fn_update_fencer_aliases. A connector without it writes nothing."""
        fn = getattr(db, "add_fencer_alias", None)
        if callable(fn):
            fn(id_fencer, scraped_name)


def _deleted_names(db) -> list[tuple[list[str], list[str]]]:
    """The surname words and the first name word of each kept delete decision
    (ADR-129 release 2). Polish letters folded, as the admission folds them."""
    from python.pipeline.international_admission import _words

    out: list[tuple[list[str], list[str]]] = []
    for d in db.fetch_deleted_fencers() or []:
        surname = _words(d.get("txt_surname") or "")
        first = _words(d.get("txt_first_name") or "")[:1]
        if surname and first:
            out.append((surname, first))
    return out


def _is_deleted(r, deleted: list[tuple[list[str], list[str]]]) -> bool:
    """The row has the surname and the first name of a deleted fencer."""
    from python.pipeline.international_admission import _words

    words = _words(r.fencer_name or "")
    return any(
        words[: len(surname)] == surname and words[len(surname) : len(surname) + 1] == first
        for surname, first in deleted
    )
