"""
Phase 3 (ADR-050) shared dataclasses for the unified pipeline.

Single source of truth for the pipeline's data shape. Every stage in the
S1-S7 dispatcher reads/writes a PipelineContext; every override surface
is typed via Overrides; every halt is signalled via HaltError.

Architectural decisions (Phase 3 design RFC, 2026-05-02):
  - Procedural pipeline: stages are free functions that mutate ctx.
    PipelineContext is a typed @dataclass (not a class with methods).
  - Halt-by-exception: HaltError is raised by a stage; the dispatcher
    catches it, populates ctx.halted_at_stage + ctx.halt_reason, breaks
    the loop. Cleaner than every-stage `if ctx.halted: return` checks.
  - Overrides have 5 typed sections; missing sections default to empty
    so consumers can call ctx.overrides.identity safely without None checks.

Tests: python/tests/test_pipeline_stages.py exercises each stage's
read/write contract against a hand-built PipelineContext.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# ===========================================================================
# Halt signal
# ===========================================================================


class HaltReason(StrEnum):
    """Why a stage halted the pipeline. Reflected in ctx.halt_reason."""

    IR_INVALID = "IR_INVALID"
    EVENT_NOT_RESOLVED = "EVENT_NOT_RESOLVED"
    EVENT_AMBIGUOUS = "EVENT_AMBIGUOUS"
    SPLITTER_UNRESOLVED = "SPLITTER_UNRESOLVED"
    V0_PROHIBITED_ON_INTERNATIONAL = "V0_PROHIBITED_ON_INTERNATIONAL"
    COUNT_MISMATCH = "COUNT_MISMATCH"
    URL_DATA_MISMATCH = "URL_DATA_MISMATCH"
    OVERRIDE_INVALID = "OVERRIDE_INVALID"
    POOL_ROUND_DETECTED = "POOL_ROUND_DETECTED"  # Phase 5: structural pool-round detection
    PARTICIPANT_COUNT_MISMATCH = (
        "PARTICIPANT_COUNT_MISMATCH"  # ADR-069: post-commit URL count check
    )


class HaltError(Exception):
    """Raised by a stage to signal pipeline halt with a structured reason.

    The dispatcher catches it and writes the reason + stage name to ctx.
    Stages MUST raise this (not bare exceptions) for expected halts.
    Unexpected exceptions propagate as bugs.
    """

    def __init__(self, reason: HaltReason, detail: str) -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail


# ===========================================================================
# Override surfaces — typed shape, see doc/overrides/<event_code>.yaml
# ===========================================================================


@dataclass(frozen=True)
class IdentityOverride:
    """Single identity override entry: id_fencer (link), fencer (link by name,
    resolved against the run's roster), or create_fencer."""

    scraped_name: str
    id_fencer: int | None = None
    create_fencer: dict[str, Any] | None = None  # {surname, first_name, birth_year, nationality}
    # P3.OV19: {surname, first_name, birth_year?} — fencer ids differ between
    # LOCAL, CERT and PROD, so a committed file names the fencer instead;
    # overrides.resolve_fencer_keys fills id_fencer from the run's roster.
    fencer: dict[str, Any] | None = None


@dataclass(frozen=True)
class SplitterOverrides:
    """Per-event splitter hints for combined-pool resolution."""

    birth_year_overrides: dict[str, int] = field(default_factory=dict)  # scraped_name → birth_year
    vcat_overrides: dict[str, str] = field(default_factory=dict)  # scraped_name → V-cat

    def birth_year_for(self, scraped_name: str) -> int | None:
        """The birth year of an entry for a scraped name (case-insensitive exact
        match, as Overrides.identity_for). The two readers of FencingTimeLive
        give a surname in two cases (issue I77)."""
        return _by_name(self.birth_year_overrides, scraped_name)

    def vcat_for(self, scraped_name: str) -> str | None:
        """The V-cat of an entry for a scraped name (case-insensitive exact match)."""
        return _by_name(self.vcat_overrides, scraped_name)


def _by_name(entries: dict, scraped_name: str):
    target = scraped_name.upper()
    return next((v for k, v in entries.items() if k.upper() == target), None)


@dataclass(frozen=True)
class UrlOverride:
    """Per-event URL override for validation."""

    validation_url: str
    override_reason: str = ""


@dataclass(frozen=True)
class MatchMethodOverride:
    """Force a row's enum_match_method regardless of confidence score."""

    scraped_name: str
    force_method: str  # PENDING | AUTO_MATCHED | AUTO_CREATED | EXCLUDED
    note: str = ""


@dataclass(frozen=True)
class JointPoolOverride:
    """Force bool_joint_pool_split for a tournament + its siblings."""

    tournament_code: str
    siblings: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class Overrides:
    """Aggregate of all override surfaces for one event.

    All sections default to empty so downstream code can read them without
    None checks. Construct empty via `Overrides()` if no override file exists.
    """

    identity: list[IdentityOverride] = field(default_factory=list)
    splitter: SplitterOverrides = field(default_factory=SplitterOverrides)
    url: UrlOverride | None = None
    match_method: list[MatchMethodOverride] = field(default_factory=list)
    joint_pool: list[JointPoolOverride] = field(default_factory=list)

    def identity_for(self, scraped_name: str) -> IdentityOverride | None:
        """Find identity override for a scraped name (case-insensitive exact match)."""
        target = scraped_name.upper()
        for o in self.identity:
            if o.scraped_name.upper() == target:
                return o
        return None

    def match_method_for(self, scraped_name: str) -> MatchMethodOverride | None:
        target = scraped_name.upper()
        for o in self.match_method:
            if o.scraped_name.upper() == target:
                return o
        return None

    def joint_pool_for(self, tournament_code: str) -> JointPoolOverride | None:
        for o in self.joint_pool:
            if o.tournament_code == tournament_code:
                return o
        return None


# ===========================================================================
# PipelineContext — mutated by each stage S1-S7
# ===========================================================================


@dataclass
class StageMatchResult:
    """One identity-resolution result for a single scraped row.

    Populated by S6. The 3-way diff and commit code consume this.
    """

    scraped_name: str
    place: int
    id_fencer: int | None  # None if EXCLUDED
    confidence: float  # 0-100
    method: str  # AUTO_MATCHED | PENDING | AUTO_CREATED | EXCLUDED
    alternatives: list[dict] = field(default_factory=list)  # top-N candidates for ambiguous
    notes: str = ""  # operator-facing detail (override applied, V0 halt, etc.)
    governed_birth_year: int | None = None  # ADR-070: governed BY emitted by ResolveFencers
    # (reconciled for exact/fuzzy links, midpoint for
    # created). Consumed by DetectCombinedPool/SplitByAge.
    # RECOMPUTE_DOMESTIC (ADR-072, Step C): the source tournament's weapon /
    # gender / date, carried per row so Commit can re-partition by
    # (weapon, gender, governed-V-cat) — an event spans many weapon/gender
    # brackets, so V-cat alone is not enough. Unset (None) on INGEST, where the
    # single source's weapon/gender/date come from `parsed`.
    weapon: str | None = None
    gender: str | None = None
    tournament_date: Any = None
    # RECOMPUTE_DOMESTIC under JOINED_BRACKET_CATEGORY_PLACE (ADR-103 §4): the
    # stored joined N and the listing the row came from. N counts fencers never
    # stored, so recompute reads it back rather than recounting. Unset (None)
    # on INGEST.
    bracket_size: int | None = None
    bracket_key: str | None = None
    # ADR-104 §3: the listing's stored category order, one digit per place.
    # Recompute patches the digits of the places whose category moved. Unset
    # (None) on INGEST and under EVF classic.
    joined_order: str | None = None
    # ADR-105: the V-cat of the tournament the row is stored in. Recompute keeps
    # an international result there — its N is one source bracket's size, so it
    # is never re-partitioned into another. Unset (None) on INGEST.
    stored_vcat: str | None = None
    # FR-183: the code of the tournament the row is stored in. The move report
    # names it when a recompute files the row under another V-cat. It is read
    # only, never written. Unset (None) on INGEST.
    stored_tournament_code: str | None = None
    # RECOMPUTE_DOMESTIC: the row's stored provenance, written back verbatim
    # (NULLs included). A recompute has no source and no re-match, so it never
    # changes who a row is or how it was matched. Unset (None) on INGEST.
    stored_scraped_name: str | None = None
    stored_confidence: float | None = None
    stored_match_method: str | None = None
    # ADR-106 §3: the federation the source printed for this result (three
    # letters, PL → POL), or None; on a recompute, the stored value written back.
    entered_for: str | None = None


@dataclass
class PipelineContext:
    """State shared across pipeline stages S1-S7.

    Each stage reads what it needs and writes what it produces. Field
    annotations document the read/write contract. Stages SHOULD NOT
    add ad-hoc attributes outside this dataclass.

    Lifecycle:
      - Constructed by run_pipeline() with parsed + overrides + db.
      - Mutated by S1 → ... → S7 in order.
      - Returned to caller; caller reads halted_at_stage + matches + splits.
    """

    # Inputs (set at construction; read by all stages)
    parsed: Any  # ParsedTournament from python/pipeline/ir.py
    overrides: Overrides
    season_end_year: int
    event_code: str | None = None  # Phase 5: pre-known event code; S2 uses
    # find_event_by_code instead of date-based
    # active-season lookup. Avoids "active
    # season" assumption for historical re-ingest.

    # Stage 0 (ADR-050/056/010/038) — roster reconciliation outputs.
    # Populated by s0_reconcile_roster before the matcher; consumed by the
    # staging .md top blocks + Admin UI surfacing. Each dict carries enough
    # context to render a row without re-querying.
    created_fencers: list[dict] = field(default_factory=list)
    reconciled_fencers: list[dict] = field(default_factory=list)
    reconcile_conflicts: list[dict] = field(default_factory=list)

    # Stage outputs (written by the stage that owns them)
    event: dict | None = None  # S2 writes: {id_event, txt_code, organizer_hint, ...}
    is_combined_pool: bool = False  # S3 writes
    splits: dict[str, list] | None = None  # S4 writes: {V-cat: [ParsedResult, ...]}
    joint_pool_siblings: list[str] = field(default_factory=list)  # S5 writes (tournament_codes)
    matches: list[StageMatchResult] = field(default_factory=list)  # S6 writes
    # ADR-106 §1: rows of an international event the admission rejected (no
    # identity match to an SPWS starter, and not printed POL), as {name, place,
    # country, reason}. S6 and ResolveFencers write it; S7's count check and the
    # staging summary read it.
    rejected: list[dict] = field(default_factory=list)
    count_validation: dict | None = None  # S7 writes: {expected, actual, ok}
    url_validation: Any = None  # S7 writes: ValidationResult (Phase 4 ADR-052)
    pew_cascade_pending: bool = False  # S7 sets True on PEW weapon-mismatch (ADR-046)

    # ADR-056 (Phase 5) — V-cat split by post-match fencer birth year
    vcat_groups: dict = field(default_factory=dict)  # {V-cat: [StageMatchResult]}
    is_joint_pool: bool = False  # True iff vcat_groups has ≥2 V-cats
    unassigned_matches: list = field(default_factory=list)  # PENDING/UNMATCHED/BY-NULL
    is_pool_round: bool = False  # set true by s7_pool_round_check on mixed-gender brackets

    # Halt state (set by dispatcher when HaltError caught)
    halted_at_stage: str | None = None
    halt_reason: HaltReason | None = None
    halt_detail: str = ""

    # Diagnostic accumulator (any stage may append)
    warnings: list[str] = field(default_factory=list)

    @property
    def halted(self) -> bool:
        return self.halted_at_stage is not None
