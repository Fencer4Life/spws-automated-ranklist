"""INGEST_DOMESTIC forward plugins — thin wrappers over `stages.py` (ADR-073/074).

Each class is one concern. They delegate to the existing stage functions on the
shared `_legacy` PipelineContext (see `bridge.py`) and translate former halts to
non-blocking `ctx.fault`s (see `remediation.py`). The M2 plugin order matches the
final design §6.4; to keep byte-parity with today's `run_pipeline`, `ResolveFencers`
runs the s0→s3→s4→s6 cluster on the shared pctx, and `DetectCombinedPool`/
`SplitByAge` then mirror the already-computed pctx fields. M3 inlines this and
switches the split to read governed BY.
"""

from __future__ import annotations

import logging
from collections import Counter

from python.pipeline.core.contract import Context, ListingRefused, PluginKind, Services
from python.pipeline.ir import SourceKind
from python.pipeline.joined_brackets import (
    PER_CATEGORY_RENUMBER,
    SOURCE_FIELD_PLACE,
    BracketField,
    CategoryPlan,
    JoinedBracketModule,
    RowPlan,
    module_for,
    patch_order,
)
from python.pipeline.plugins.base import BasePlugin
from python.pipeline.plugins.bridge import ensure_pctx, get_pctx, run_stage
from python.pipeline.stages import vcat_for_age

# N14 (ADR-073): tbl_tournament.url_results is populated during commit ONLY from
# viewable WEB results pages. XML / EVF-API sources never write it (the EVF API
# URL is a JSON endpoint, not a page; url_event stays admin-managed). A local
# file of a listing that the Final Results API does not give carries the URL of
# its results page, the evidence of its rows (the user, 29 Nov 2026; plan
# budapest-listings-from-screenshots rev 2, I119). A file with a file:// path or
# no URL writes nothing.
_WEB_SOURCE_KINDS = frozenset(
    {
        SourceKind.FTL,
        SourceKind.ENGARDE,
        SourceKind.FOURFENCE,
        SourceKind.DARTAGNAN,
        SourceKind.OPHARDT_HTML,
        SourceKind.FILE_IMPORT,
    }
)


def _url_results_for(parsed) -> str | None:
    """The results-page URL to persist for this parsed source, or None to preserve
    the existing value (non-web source, or no http source_url)."""
    src = getattr(parsed, "source_url", None)
    if (
        src
        and str(src).startswith("http")
        and getattr(parsed, "source_kind", None) in _WEB_SOURCE_KINDS
    ):
        return str(src)
    return None


# ---------------------------------------------------------------------------
# Source
# ---------------------------------------------------------------------------


class ParseSource(BasePlugin):
    """Produce the initial Context: parse the source IR + build the bridge pctx.

    M2 takes the parsed IR + admin context from `svc.config` (a dict). Live
    PARSERS dispatch + `source_artifact_path` retention is M4 (BR-13).
    """

    name = "ParseSource"
    kind = PluginKind.SOURCE
    writes = frozenset({"parsed"})

    def run(self, ctx: Context, svc: Services) -> None:
        cfg = svc.config or {}
        parsed = cfg.get("parsed")
        if parsed is None:
            from python.pipeline.core.contract import Abort

            raise Abort(plugin=self.name, detail="no parsed IR provided (svc.config['parsed'])")
        # BR-13 (ADR-072): retain the source artifact path so a dead-URL event
        # can be re-ingested from retained bytes (source="retained").
        artifact = cfg.get("source_artifact_path")
        if artifact is not None and getattr(parsed, "source_artifact_path", None) is None:
            parsed.source_artifact_path = artifact
        ensure_pctx(
            ctx,
            parsed=parsed,
            overrides=cfg.get("overrides"),
            season_end_year=cfg.get("season_end_year"),
            event_code=cfg.get("event_code"),
        )
        ctx.set("parsed", parsed)
        # ADR-075: serialize this source's contribution to the staging report.
        self.report(
            ctx,
            "SOURCE",
            weapon=getattr(parsed, "weapon", None),
            gender=getattr(parsed, "gender", None),
            category_hint=getattr(parsed, "category_hint", None),
            date=_iso_date(getattr(parsed, "parsed_date", None)),
            n_rows=len(getattr(parsed, "results", []) or []),
            source_url=getattr(parsed, "source_url", None),
            tournament_name=getattr(parsed, "tournament_name", None),
            season_end_year=cfg.get("season_end_year"),
        )


# ---------------------------------------------------------------------------
# Gates / transforms
# ---------------------------------------------------------------------------


class ValidateIR(BasePlugin):
    name = "ValidateIR"
    kind = PluginKind.GATE
    reads = frozenset({"parsed"})

    def run(self, ctx: Context, svc: Services) -> None:
        from python.pipeline.core.contract import FaultKind

        run_stage(ctx, "s1_validate_ir", svc.db)
        self.report(ctx, "VALIDATION", check="ir", ok=not ctx.faults_of(FaultKind.IR_INVALID))


class ResolveEvent(BasePlugin):
    name = "ResolveEvent"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"parsed"})
    writes = frozenset({"event"})

    def run(self, ctx: Context, svc: Services) -> None:
        run_stage(ctx, "s2_resolve_event", svc.db)  # EVENT_NOT_RESOLVED -> Abort
        pctx = get_pctx(ctx)
        if pctx is not None and pctx.event is not None:
            ctx.set("event", pctx.event)
            ev = pctx.event
            self.report(
                ctx,
                "EVENT",
                id_event=ev.get("id_event"),
                txt_code=ev.get("txt_code"),
                txt_name=ev.get("txt_name"),
                dt_start=str(ev["dt_start"]) if ev.get("dt_start") else None,
            )


# ResolveFencers (the merged, early identity plugin) lives in resolve_fencers.py.


def _governed_vcats(matches, season_end) -> dict:
    """Group matched rows by the V-cat derived from their GOVERNED birth year
    (ADR-070/056). The governed BY is emitted by ResolveFencers per row."""
    groups: dict[str, list] = {}
    for m in matches:
        by = getattr(m, "governed_birth_year", None)
        vcat = vcat_for_age(season_end - by) if by is not None else None
        if vcat is not None:
            groups.setdefault(vcat, []).append(m)
    return groups


class DetectCombinedPool(BasePlugin):
    """Detect a combined (multi-V-cat) pool from the GOVERNED birth-year spread
    of the resolved roster (ADR-024/070) — robust even when the source omitted
    age markers, since the fencers' governed BYs are known."""

    name = "DetectCombinedPool"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"matches"})
    writes = frozenset({"combined"})

    def run(self, ctx: Context, svc: Services) -> None:
        pctx = get_pctx(ctx)
        season_end = pctx.season_end_year if pctx else None
        matches = ctx.get("matches") or []
        combined = season_end is not None and len(_governed_vcats(matches, season_end)) >= 2
        ctx.set("combined", combined)
        if pctx is not None:
            pctx.is_combined_pool = combined
        self.report(ctx, "STRUCTURE", combined=combined)


class SplitByAge(BasePlugin):
    """Group the resolved rows by GOVERNED birth year (ADR-070). Replaces the
    old splitter's reliance on scraped birth years / the batch RPC."""

    name = "SplitByAge"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"matches", "combined"})
    writes = frozenset({"splits"})

    def applies(self, ctx: Context) -> bool:
        return bool(ctx.get("combined"))

    def run(self, ctx: Context, svc: Services) -> None:
        pctx = get_pctx(ctx)
        season_end = pctx.season_end_year if pctx else None
        matches = ctx.get("matches") or []
        splits = _governed_vcats(matches, season_end) if season_end is not None else {}
        ctx.set("splits", splits)
        if pctx is not None:
            pctx.splits = splits
        self.report(ctx, "STRUCTURE", splits={k: len(v) for k, v in splits.items()})


class DetectJointPool(BasePlugin):
    name = "DetectJointPool"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"event", "matches"})
    writes = frozenset({"joint_pool"})

    def run(self, ctx: Context, svc: Services) -> None:
        run_stage(ctx, "s5_detect_joint_pool", svc.db)
        pctx = get_pctx(ctx)
        if pctx is not None:
            sibs = list(pctx.joint_pool_siblings)
            ctx.set("joint_pool", sibs)
            self.report(ctx, "STRUCTURE", joint_pool_siblings=sibs)


class ValidateCounts(BasePlugin):
    """Count + URL→data (s7), plus the min-participants gate (ADR-066) that the
    NEW pipeline pulls into ingestion. Below-min -> ctx.fault(BELOW_MIN) ->
    drop_bracket (ADR-074); count/URL mismatch -> fault(accept_parsed)."""

    name = "ValidateCounts"
    kind = PluginKind.GATE
    reads = frozenset({"matches", "event"})

    def run(self, ctx: Context, svc: Services) -> None:
        pctx = get_pctx(ctx)
        # s7_validate compares against the source parse (count + URL→data). On
        # RECOMPUTE there is no source (parsed=None), so skip it; the min-
        # participants gate still runs against the loaded matches (ADR-072).
        has_source = (
            pctx is not None
            and getattr(pctx, "parsed", None) is not None
            and getattr(pctx.parsed, "results", None)
        )
        if has_source:
            run_stage(ctx, "s7_validate", svc.db)  # COUNT_MISMATCH / URL_DATA_MISMATCH -> fault
        self._check_min_participants(ctx, svc)
        from python.pipeline.core.contract import FaultKind

        self.report(
            ctx,
            "VALIDATION",
            check="count",
            below_min=bool(ctx.faults_of(FaultKind.BELOW_MIN)),
            count_mismatch=bool(ctx.faults_of(FaultKind.COUNT_MISMATCH)),
            detail=getattr(pctx, "count_validation", None) if pctx else None,
        )

    def _check_min_participants(self, ctx: Context, svc: Services) -> None:
        from python.pipeline.core.contract import FaultKind

        pctx = get_pctx(ctx)
        if pctx is None:
            return
        n = sum(1 for m in pctx.matches if getattr(m, "id_fencer", None) is not None) or len(
            pctx.matches
        )
        cfg = svc.config or {}
        threshold = cfg.get("min_participants", self._default_min(pctx))
        if threshold and n < threshold:
            ctx.fault(FaultKind.BELOW_MIN, f"{n}<{threshold} participants")

    @staticmethod
    def _default_min(pctx) -> int:
        # Domestic PPW/MPW default = 1 (international default 5 is deferred §12).
        return 1


class DetectPoolRound(BasePlugin):
    name = "DetectPoolRound"
    kind = PluginKind.GATE
    reads = frozenset({"matches"})

    def run(self, ctx: Context, svc: Services) -> None:
        from python.pipeline.core.contract import FaultKind

        run_stage(ctx, "s7_pool_round_check", svc.db)  # POOL_ROUND_DETECTED -> fault
        prs = ctx.faults_of(FaultKind.POOL_ROUND)
        pctx = get_pctx(ctx)
        parsed = getattr(pctx, "parsed", None) if pctx else None
        # G3 (ADR-075): carry the bracket name + reason + URL so the staging report
        # can list it under "present but omitted from processing".
        self.report(
            ctx,
            "VALIDATION",
            check="pool_round",
            is_pool_round=bool(prs),
            name=getattr(parsed, "tournament_name", None) if parsed else None,
            weapon=getattr(parsed, "weapon", None) if parsed else None,
            url=getattr(parsed, "source_url", None) if parsed else None,
            reason=prs[-1].detail if prs else None,
        )


class AssignFinalVcat(BasePlugin):
    name = "AssignFinalVcat"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"matches"})
    writes = frozenset({"final_vcats"})

    def run(self, ctx: Context, svc: Services) -> None:
        run_stage(ctx, "s7_split_by_vcat", svc.db)
        pctx = get_pctx(ctx)
        if pctx is not None:
            fv = dict(pctx.vcat_groups)
            ctx.set("final_vcats", fv)
            self.report(ctx, "STRUCTURE", final_vcats={k: len(v) for k, v in fv.items()})


_SOURCE_CATEGORIES = ("V0", "V1", "V2", "V3", "V4")


class AssignSourceVcat(BasePlugin):
    """File every row of an international bracket under the bracket's own
    category (ADR-105 with the ADR-056 revision): the stored tournament is the
    bracket the fencer fenced, whatever category his birth year gives in our
    season. A bracket without one V0-V4 source category is refused; no
    category is derived from birth years (ADR-105 §5.3). ADR-113."""

    name = "AssignSourceVcat"
    kind = PluginKind.TRANSFORM
    reads = frozenset({"matches"})
    writes = frozenset({"final_vcats"})

    def run(self, ctx: Context, svc: Services) -> None:
        pctx = get_pctx(ctx)
        parsed = getattr(pctx, "parsed", None) if pctx is not None else None
        hint = getattr(parsed, "category_hint", None)
        if hint not in _SOURCE_CATEGORIES:
            raise ValueError(
                f"International bracket {getattr(parsed, 'source_url', None)!r} has no single "
                f"source category (category_hint={hint!r}); its results are filed under the "
                "bracket's own category and none is derived from birth years (ADR-105)."
            )
        matches = list(ctx.get("matches") or [])
        fv = {hint: matches}
        if pctx is not None:
            pctx.vcat_groups = fv
        ctx.set("final_vcats", fv)
        self.report(ctx, "STRUCTURE", final_vcats={hint: len(matches)})


class Commit(BasePlugin):
    """Atomic delete-old + insert + score -> live, per V-cat bracket (ADR-014/022).

    For each V-cat in `final_vcats` it resolves/creates the bracket's tournament
    (`db.find_or_create_tournament`) and calls the existing atomic RPC
    `fn_ingest_tournament_results` via `db.ingest_results(tournament_id, rows,
    participant_count)`. The RPC deletes-then-inserts that tournament's rows and
    re-scores it in one transaction, so re-running the flow is idempotent (BR-6).

    How a joined listing is filed is decided by the joined-bracket module paired
    with the engine of the tournament's type (ADR-103 §4, `joined_brackets`):
    under EVF classic each V-cat slice is renumbered 1..K and scored on its own
    row count (ADR-049 amendment 2026-06-04); under the joined module every
    slice keeps the joined place and the joined N, and every slice's tournament
    receives the listing's category order (ADR-104 §3). The order is built, and
    a listing that cannot be scored refused, before anything is written.

    Skips entirely when an inline remediation marked the artifact unrankable
    (`_skip_commit`). RECOMPUTE_DOMESTIC has no source parse and no per-bracket
    weapon/gender/date yet (LoadCommitted flattens them away); its live write-back
    is deferred to Step C, so on `parsed=None` Commit records a non-skipped,
    deferred commit and returns without touching the DB.
    """

    name = "Commit"
    kind = PluginKind.MUTATOR
    reads = frozenset({"matches", "final_vcats", "event"})
    writes = frozenset({"committed"})
    effects = frozenset({"live"})

    # StageMatchResult.method (new provenance vocabulary) -> the legacy
    # enum_match_status string fn_ingest_tournament_results casts. These are
    # the rows a rule or a person linked, and the only rows written: PENDING
    # waits for a person, and EXCLUDED, which may carry a fuzzy candidate's id,
    # is no status the RPC can store (G50 A).
    _METHOD_TO_STATUS = {
        "AUTO_MATCHED": "AUTO_MATCHED",
        "AUTO_CREATED": "NEW_FENCER",
        "USER_CONFIRMED": "APPROVED",
    }

    def run(self, ctx: Context, svc: Services) -> None:
        if ctx.get("_skip_commit"):
            committed = {
                "skipped": True,
                "dropped": list(ctx.get("_dropped_brackets", [])),
            }
            ctx.set("committed", committed)
            self.report(ctx, "COMMIT", **committed)
            return
        pctx = get_pctx(ctx)
        db = svc.db
        event = ctx.get("event") or (pctx.event if pctx else None)
        final_vcats = ctx.get("final_vcats")
        if final_vcats is None:
            final_vcats = dict(pctx.vcat_groups) if pctx and pctx.vcat_groups else {}

        parsed = getattr(pctx, "parsed", None) if pctx else None
        if parsed is None:
            # RECOMPUTE_DOMESTIC — no source parse: re-partition the loaded rows
            # by (weapon, gender, governed-V-cat) and re-write each bracket.
            self._commit_recompute(ctx, svc, pctx, event)
            return

        assert event is not None, (
            "Commit.run: no event on ctx or pctx — must run after ResolveEvent"
        )
        event_id = event["id_event"]
        weapon = parsed.weapon
        # Fully-mixed (Sexe="X") brackets parse to gender=None; enum_gender is NOT
        # NULL, so default to 'M' here (mirrors the legacy draft writer). Women's
        # results are reassigned to the women's ranklist at query time via ADR-034
        # fn_effective_gender, so the stored gender is not the source of truth.
        gender = parsed.gender or "M"
        date = _iso_date(parsed.parsed_date)
        ttype = self._tournament_type(pctx, event)

        # Overlap-clobber fix (ADR-075-adjacent): the from-URL keep-rule hands this
        # listing the exact age-categories it OWNS via `commit_cats`. Categories not
        # in the set are owned by a more-specific listing (or a chosen alternative) —
        # this listing must NOT write them (else it clobbers via delete-reimport).
        # Absent (file/XML path) ⇒ write everything, unchanged. The from-URL flow
        # passes it via `svc.config` (the orchestrator resets ctx.params per step);
        # ctx.params is the direct-call fallback (unit tests).
        commit_cats = (svc.config or {}).get("commit_cats")
        if commit_cats is None:
            commit_cats = ctx.params.get("commit_cats")

        # N14 (ADR-073): persist the tournament's results-page URL from the parsed
        # WEB source so the fencer Drilldown links work without a separate populate
        # dispatch. None for XML/EVF/file → fn_find_or_create_tournament preserves.
        url_results = _url_results_for(parsed)

        module = self._module(db, event, ttype)
        # The whole listing, matched or not: its size is the joined N. An
        # international bracket's N is the size the parser recorded for the
        # whole source bracket, which no POL filter can shrink (ADR-105).
        if module.name == SOURCE_FIELD_PLACE:
            field = BracketField.source(
                (r.place for r in parsed.results), getattr(parsed, "raw_pool_size", None)
            )
        else:
            field = BracketField.from_places(r.place for r in parsed.results)
        # NAMESAKE.07: a domestic row the identity step could not decide —
        # namesakes the birth year does not tell apart, or a two-category gap —
        # waits for a person. The listing is refused before any write, never
        # written without him.
        if module.name != SOURCE_FIELD_PLACE:
            self._refuse_domestic_pending(ctx, pctx, final_vcats, commit_cats, weapon, gender)

        # ADR-104 §§3-4: every categorised fencer, written or not, gives the
        # order; a listed place with no category, or a repeated place in a
        # joined listing, is refused here, before any write.
        order = module.listing_order(
            [(m.place, vcat) for vcat, members in final_vcats.items() for m in members],
            [r.place for r in parsed.results],
        )

        # ADR-106 §1: a PENDING row is a person's decision, never written. The
        # listing is refused as the domestic one is (G37 A), so a recorded run
        # logs its kind and listing only (D12).
        if module.name == SOURCE_FIELD_PLACE:
            self._refuse_international_pending(pctx, final_vcats, weapon, gender)

        written: list[dict] = []
        held: list[str] = []
        for vcat in sorted(final_vcats.keys()):
            members = final_vcats[vcat]
            kept = [
                m
                for m in members
                if getattr(m, "id_fencer", None) is not None
                and getattr(m, "method", None) in self._METHOD_TO_STATUS
            ]
            if not kept:
                continue
            plan = module.plan_category([m.place for m in kept], [m.place for m in members], field)
            rows = self._source_category_rows(
                [self._row(m, r) for m, r in zip(kept, plan.rows, strict=True)],
                module.name,
                vcat,
            )
            if commit_cats is not None and vcat not in commit_cats:
                held.append(vcat)  # set aside — owned by another listing
                continue
            tournament_id = db.find_or_create_tournament(
                event_id, weapon, gender, vcat, date, ttype, url_results=url_results
            )
            db.ingest_results(tournament_id, rows, **self._write_args(plan, order))
            written.append(
                {
                    "vcat": vcat,
                    "weapon": weapon,
                    "gender": gender,
                    "id_tournament": tournament_id,
                    "n": plan.participant_count,
                }
            )

        ctx.set(
            "committed",
            {
                "skipped": False,
                "persisted": True,
                "tournaments": written,
                "vcat_groups": sorted(final_vcats.keys()),
                "held": held,
                # `live.committed` is the signal the PostCommit reactor observes
                # (Step D); recorded here as intent until that chaining is wired.
                "emitted": "live.committed",
            },
        )
        self.report(ctx, "COMMIT", **ctx.get("committed"))

    def _commit_recompute(self, ctx: Context, svc: Services, pctx, event) -> None:
        """Re-persist a recomputed event (ADR-072, Step C).

        Groups the loaded matches by (weapon, gender, governed-V-cat) — an event
        spans many weapon/gender brackets, so V-cat alone would merge weapons —
        resolves each bracket's tournament and re-writes it via the atomic RPC
        (delete-old + insert + score), then CLEARS any pre-existing bracket the
        re-partition emptied (a birth-year relocation moved its only fencer out).
        """
        db = svc.db
        event_id = event["id_event"]
        season_end = pctx.season_end_year if pctx else None
        existing = self._existing_tournaments(db, event_id)
        # Legacy event codes (pre-ADR-046, e.g. 2023-2024 season "GP{N}") don't
        # match any derivable prefix, and tbl_event carries no enum_type column
        # for _tournament_type's own fallback to read -- so when derivation
        # fails, recover the type from a tournament this event already has
        # rather than pass ttype=None into tbl_tournament's NOT NULL column.
        ttype = self._tournament_type(pctx, event) or self._existing_type(existing)
        matches = ctx.get("matches") or []
        module = self._module(db, event, ttype)

        groups: dict[tuple, list] = {}
        for m in matches:
            if getattr(m, "id_fencer", None) is None:
                continue
            if module.name == SOURCE_FIELD_PLACE:
                # ADR-105: an international result stays in the tournament it is
                # stored in. Its N is one source bracket's size, and a tournament
                # cannot hold two source brackets, so it is never re-partitioned.
                vcat = getattr(m, "stored_vcat", None)
            else:
                by = getattr(m, "governed_birth_year", None)
                vcat = vcat_for_age(season_end - by) if (by is not None and season_end) else None
            if vcat is None:
                continue
            groups.setdefault((m.weapon, m.gender, vcat), []).append(m)

        written: list[dict] = []
        written_ids: set = set()
        moves: list[dict] = []
        for (weapon, gender, vcat), rows_m in groups.items():
            # FR-183: a result whose stored V-cat differs from the V-cat of its
            # governed birth year changes bracket in this write. Listed here,
            # named after the writes (the target bracket may be new).
            for m in rows_m:
                stored = getattr(m, "stored_vcat", None)
                if stored is not None and stored != vcat:
                    moves.append(
                        {
                            "id_fencer": m.id_fencer,
                            "place": m.place,
                            "weapon": weapon,
                            "gender": gender,
                            "from_vcat": stored,
                            "to_vcat": vcat,
                            "from_tournament": getattr(m, "stored_tournament_code", None),
                        }
                    )
            # Re-running the pipeline must SELF-HEAL stored places. Under EVF
            # classic each (weapon, gender, V-cat) bracket is renumbered 1..N
            # (ADR-049 amend / ADR-014/022); under the 2026/2027 engine the
            # joined place and N are kept and the order's digits follow the
            # new V-cats (ADR-104 §3).
            order = None
            if module.name == PER_CATEGORY_RENUMBER:
                plan = module.plan_category(
                    [m.place for m in rows_m], [], BracketField.from_places(())
                )
            elif module.name == SOURCE_FIELD_PLACE:
                plan = self._plan_source_recompute(module, rows_m, (weapon, gender, vcat))
            else:
                plan, order = self._plan_joined_recompute(
                    module, rows_m, groups, (weapon, gender, vcat)
                )
            rows = [self._recompute_row(m, r) for m, r in zip(rows_m, plan.rows, strict=True)]
            if module.name == SOURCE_FIELD_PLACE:
                # ADR-105 with the ADR-056 revision: the stored tournament is the
                # source bracket the fencer fenced, so it is written as the row's
                # source category and the V-cat guard trusts it over the BY.
                for row in rows:
                    row["enum_source_age_category"] = vcat
            date = _iso_date(rows_m[0].tournament_date)
            tournament_id = db.find_or_create_tournament(
                event_id, weapon, gender, vcat, date, ttype
            )
            db.ingest_results(tournament_id, rows, **self._write_args(plan, order))
            written.append(
                {
                    "vcat": vcat,
                    "weapon": weapon,
                    "gender": gender,
                    "id_tournament": tournament_id,
                    "n": plan.participant_count,
                }
            )
            written_ids.add(tournament_id)

        # Drop: clear pre-existing brackets the re-partition no longer fills.
        cleared: list[int] = []
        rewritten_keys = {(w, g, v) for (w, g, v) in groups}
        for t in existing:
            key = (t.get("enum_weapon"), t.get("enum_gender"), t.get("enum_age_category"))
            if t.get("id_tournament") not in written_ids and key not in rewritten_keys:
                if hasattr(db, "clear_tournament_results"):
                    db.clear_tournament_results(t["id_tournament"])
                    cleared.append(t["id_tournament"])

        ctx.set(
            "committed",
            {
                "skipped": False,
                "persisted": True,
                "mode": "recompute",
                "tournaments": written,
                "cleared": cleared,
                # FR-183: the results this write filed under another V-cat, and
                # the module that filed them. The worker reports both; neither
                # changes a place or blocks a write.
                "moved": self._moved_report(db, event_id, moves),
                "module": module.name,
                "emitted": "live.committed",
            },
        )
        self.report(ctx, "COMMIT", **ctx.get("committed"))

    @staticmethod
    def _moved_report(db, event_id, moves: list[dict]) -> list[dict]:
        """FR-183: the moves of one recompute, each with the code of the
        tournament it left and of the tournament it entered.

        The entered tournament may have been created by this write, so its code
        is read after the writes. A failed read names no code; it never stops
        the write or the report (the rule of 29 Nov 2026).
        """
        if not moves:
            return []
        codes: dict[tuple, str | None] = {}
        try:
            for t in Commit._existing_tournaments(db, event_id):
                key = (t.get("enum_weapon"), t.get("enum_gender"), t.get("enum_age_category"))
                codes[key] = t.get("txt_code")
        except Exception:
            logging.getLogger(__name__).warning(
                "FR-183 move report: tournament codes of event %s not read", event_id, exc_info=True
            )
        report = [
            {**mv, "to_tournament": codes.get((mv["weapon"], mv["gender"], mv["to_vcat"]))}
            for mv in moves
        ]
        report.sort(
            key=lambda r: (
                str(r["weapon"]),
                str(r["gender"]),
                str(r["from_vcat"]),
                r["place"] or 0,
                r["id_fencer"],
            )
        )
        return report

    @staticmethod
    def _refuse_domestic_pending(ctx, pctx, final_vcats, commit_cats, weapon, gender) -> None:
        """Raise when this listing holds a PENDING row it would write (NAMESAKE.07).

        A row counts when its category is one this listing owns, or when it has
        no category at all (the order could not be written without it either).
        The message names each fencer, why he waits and his namesakes, and how
        to resolve it, so the operator never needs the log to act.
        """
        vcat_of = {id(m): v for v, members in (final_vcats or {}).items() for m in members}
        matches = ctx.get("matches")
        if matches is None:
            matches = list(pctx.matches) if pctx and pctx.matches else []
        held = [
            m
            for m in matches
            if getattr(m, "method", None) == "PENDING"
            and (
                vcat_of.get(id(m)) is None
                or commit_cats is None
                or vcat_of.get(id(m)) in commit_cats
            )
        ]
        if not held:
            return
        code = (pctx.event or {}).get("txt_code") if pctx else None
        lines = []
        for m in held:
            namesakes = ", ".join(
                f"{a.get('name') or 'id ' + str(a.get('id_fencer'))} "
                f"(id {a.get('id_fencer')}, born {a.get('birth_year') or '?'})"
                for a in getattr(m, "alternatives", None) or []
            )
            note = getattr(m, "notes", None) or "unresolved identity"
            lines.append(
                f"{m.scraped_name} (place {m.place}): {note}"
                + (f" — roster: {namesakes}" if namesakes else "")
            )
        raise ListingRefused(
            "identity",
            f"{weapon} {gender} listing not written: "
            + "; ".join(lines)
            + ". Correct the roster birth year, or add an identity entry with the fencer's "
            f"birth year to doc/overrides/{code or '<event code>'}.yaml, then run the ingest again.",
            public=f"{len(held)} row(s) fit no single roster fencer",
        )

    @staticmethod
    def _refuse_international_pending(pctx, final_vcats, weapon, gender) -> None:
        """G37 A: an international listing with a PENDING row is refused with
        ListingRefused("identity"). The message names each row and the fix: an
        identity entry in the event's override file, or match_method EXCLUDED
        with a note; at an FIE event a Pole missing from the roster is added
        first (ADR-106 §1 and its FIE amendment). Its public summary counts the
        rows and the admission's reasons, which name no one (G60 A)."""
        from python.pipeline.db_connector import derive_tourn_type_from_event_code
        from python.pipeline.international_admission import REASONS, is_fie_type

        held = [
            m
            for members in final_vcats.values()
            for m in members
            if getattr(m, "method", None) == "PENDING"
        ]
        if not held:
            return
        code = (pctx.event or {}).get("txt_code") if pctx else None
        rows = "; ".join(
            f"{m.scraped_name} (place {m.place}): {getattr(m, 'notes', None) or 'no identity match'}"
            for m in held
        )
        fix = (
            f"Add an identity entry for each row to doc/overrides/{code or '<event code>'}.yaml "
            "(the fencer and the birth year), or match_method: EXCLUDED with a note, "
            "then run the ingest again."
        )
        if is_fie_type(derive_tourn_type_from_event_code(code or "")):
            fix += " A Pole missing from the roster is added first (the add-fencer route)."
        reasons = Counter(
            note if note in REASONS else "another reason"
            for note in (getattr(m, "notes", None) or "no identity match" for m in held)
        )
        tally = ", ".join(f"{r}: {n}" for r, n in reasons.most_common())
        raise ListingRefused(
            "identity",
            f"{weapon} {gender} listing not written: {rows}. {fix}",
            public=f"{len(held)} row(s) fit no single roster fencer ({tally})",
        )

    @staticmethod
    def _module(db, event, ttype) -> JoinedBracketModule:
        """The joined-bracket module of the engine assigned to this type in the
        event's season (ADR-103 §4). Fails closed: `fn_get_type_engine` raises
        when nothing is assigned, and `module_for` refuses an unknown engine."""
        engine = db.get_type_engine((event or {}).get("id_season"), ttype)
        return module_for(engine, ttype)

    @staticmethod
    def _write_args(plan: CategoryPlan, order: str | None) -> dict:
        """The RPC's keyword arguments: the order only under the joined module,
        so a classic write is the call it always was."""
        args: dict = {"participant_count": plan.participant_count}
        if order is not None:
            args["joined_order"] = order
        return args

    @staticmethod
    def _plan_source_recompute(module, rows_m, key) -> CategoryPlan:
        """Recompute one international tournament (ADR-105): the stored N and
        the stored places are written back unchanged, so only the score moves.
        Its rows share one stored tournament, so they share one stored N."""
        weapon, gender, vcat = key
        sizes = {m.bracket_size for m in rows_m}
        if len(sizes) != 1 or None in sizes:
            raise ValueError(
                f"International {weapon}/{gender}/{vcat} has no single stored N "
                f"({sorted(str(s) for s in sizes)}); recompute never recounts it. "
                "Re-ingest the event from its source."
            )
        field = BracketField.stored(size=sizes.pop(), places=[m.place for m in rows_m])
        places = [m.place for m in rows_m]
        return module.plan_category(places, places, field)

    @staticmethod
    def _plan_joined_recompute(module, rows_m, groups, key) -> tuple[CategoryPlan, str]:
        """Recompute one category tournament under the joined module.

        Its rows must come from ONE joined bracket: two listings' places and N
        are not comparable. N is read back as stored, and so is the order,
        whose digits are then patched to every stored fencer's current
        category; places never stored keep theirs (ADR-104 §3).
        """
        weapon, gender, vcat = key
        brackets = {(m.bracket_key, m.bracket_size, m.joined_order) for m in rows_m}
        if len(brackets) != 1:
            raise ValueError(
                f"Recompute would merge two joined brackets into {weapon}/{gender}/{vcat}: "
                f"{sorted(str(b) for b in brackets)}. Their places and N are not comparable."
            )
        bracket = next(iter(brackets))
        bracket_key, size, stored_order = bracket
        if stored_order is None:
            raise ValueError(
                f"{weapon}/{gender}/{vcat} has no stored category order; the joined engine "
                "cannot rescore it. Re-ingest the listing."
            )
        placed = [
            (m.place, v)
            for (w, g, v), ms in groups.items()
            if (w, g) == (weapon, gender)
            for m in ms
            if (m.bracket_key, m.bracket_size, m.joined_order) == bracket
        ]
        field = BracketField.stored(size=size or 0, places=[p for p, _ in placed])
        plan = module.plan_category([m.place for m in rows_m], [m.place for m in rows_m], field)
        return plan, patch_order(stored_order, placed)

    @staticmethod
    def _existing_tournaments(db, event_id) -> list:
        fn = getattr(db, "fetch_event_tournaments", None)
        if not callable(fn):
            return []
        res = fn(event_id)
        return res if isinstance(res, list) else []

    @staticmethod
    def _existing_type(existing: list) -> str | None:
        """Recompute-only fallback for `_tournament_type`: when an event's code
        doesn't derive a type (legacy pre-ADR-046 codes, e.g. 2023-2024 season
        "GP{N}"), `tbl_event` has no `enum_type` column for `_tournament_type`'s
        own fallback to read -- but every tournament already committed under an
        event shares one type, so read it off any existing row instead of
        passing `None` into `tbl_tournament`'s `NOT NULL enum_type` column."""
        for t in existing:
            if t.get("enum_type"):
                return t["enum_type"]
        return None

    @staticmethod
    def _source_category_rows(rows: list[dict], module_name: str, vcat: str) -> list[dict]:
        """An international bracket's rows carry the bracket's category as
        their source category (ADR-105 with the ADR-056 revision), so the
        V-category guard trusts it over a birth year that points elsewhere.
        Other modules' rows are returned as they are. ROUTE.FLOW.04."""
        if module_name != SOURCE_FIELD_PLACE:
            return rows
        return [{**row, "enum_source_age_category": vcat} for row in rows]

    def _row(self, m, plan: RowPlan) -> dict:
        # `plan.place` is what the module decided to store: the bracket-relative
        # rank 1..K under PER_CATEGORY_RENUMBER (a split slice must not keep its
        # whole-pool place — ADR-049 amend / ADR-014/022), the joined place under
        # JOINED_BRACKET_CATEGORY_PLACE.
        return {
            "id_fencer": m.id_fencer,
            "int_place": plan.place,
            "txt_scraped_name": m.scraped_name,
            "num_confidence": m.confidence,
            "enum_match_status": self._METHOD_TO_STATUS.get(m.method, m.method),
            "txt_entered_for": m.entered_for,
        }

    @staticmethod
    def _recompute_row(m, plan: RowPlan) -> dict:
        """A recomputed row: the module's place, and the provenance stored on
        the row written back verbatim, NULLs included. The keys are always
        present, so the RPC keeps a NULL rather than defaulting it; no match
        status is sent, so the candidate's status follows the stored method."""
        return {
            "id_fencer": m.id_fencer,
            "int_place": plan.place,
            "txt_scraped_name": m.stored_scraped_name,
            "num_confidence": m.stored_confidence,
            "enum_match_method": m.stored_match_method,
            "txt_entered_for": m.entered_for,
        }

    @staticmethod
    def _tournament_type(pctx, event) -> str | None:
        from python.pipeline.db_connector import derive_tourn_type_from_event_code

        code = (pctx.event_code if pctx else None) or (event or {}).get("txt_code")
        derived = derive_tourn_type_from_event_code(code) if code else None
        return derived or (event or {}).get("enum_type")


def _iso_date(d) -> str | None:
    """Normalize a parsed date to the PostgreSQL ISO `YYYY-MM-DD` the RPC expects.
    Handles a `datetime.date`, an ISO string, or a `DD.MM.YYYY` source string."""
    if d is None:
        return None
    if hasattr(d, "isoformat"):
        return d.isoformat()
    from datetime import datetime

    try:
        return datetime.strptime(str(d), "%d.%m.%Y").strftime("%Y-%m-%d")
    except ValueError:
        return str(d)
