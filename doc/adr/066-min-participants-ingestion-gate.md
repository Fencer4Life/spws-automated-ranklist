# ADR-066: Min-participants threshold gates ingestion, not scoring

**Status:** Accepted (drafted 2026-05-10; amended 2026-10-02, see the amendment)
**Related:** ADR-018 (Rolling Score), ADR-046 (PEW weapon-letter suffix — naming-shape sibling), ADR-050 (unified ingestion pipeline), ADR-052 (URL→data validation)
**Phase:** 5 (operational rebuild)
**Amended by:** the 2026-10-02 amendment below: EVF events follow EVF's category rule, so the EVF minimum is 1.

## Context

`tbl_scoring_config.int_min_participants_ppw` (default 1) and `int_min_participants_evf` (default 5) have existed since the initial schema, surfaced through `fn_export_scoring_config` / `fn_import_scoring_config` and the admin UI's scoring-config editor. **No code consumed them.** They were declared-but-dead knobs.

The dead-knob status hit reality during Phase 5 active-season rebuild on 2026-05-10:

- FTL eventSchedule for `PPW2-2025-2026` listed 7 FOIL brackets, 6 of which had `1 competitor` (a single registrant, no actual fencing).
- FTL's `/events/results/data/<UUID>` JSON returns `place: null` for those brackets — no rounds were played, no ranking computed.
- `python/scrapers/ftl.py:parse_ftl_json` dropped every entry with unparseable place. Result: `n_results = 0` per bracket.
- The orchestrator's hardcoded `if n_results == 0: skip` then silently dropped the bracket entirely.

Per SPWS rules (operator confirmation 2026-05-10), **the lone competitor in a 1-competitor bracket DOES earn ranklist points** by walkover. Scoring engine (`fn_calc_tournament_scores`) already handles `v_n=1` correctly: place_pts = `int_mp_value` = 50, no DE bonus, gold podium = `3*1^(1/3) = 3` → ~9 final points. The bug was purely at ingestion: brackets never made it to the DB so the scoring engine never saw them.

The user requested the inclusion threshold be **driven by `int_min_participants_ppw`** so that a future config change (e.g. `=2` to exclude 1-competitor brackets) takes effect without code changes. This is the explicit decision to make the dead config knob load-bearing.

## Decision

**Tournaments with `n_competitors < threshold` are skipped at ingestion**, where `threshold` is `tbl_scoring_config.int_min_participants_{ppw,evf}` resolved per the event's `id_season` and per the tournament type. Strict less-than semantics:

| Config value | Behaviour |
|---|---|
| `1` (default) | All brackets included; walkover (single-competitor) brackets count |
| `2` | 1-competitor brackets dropped; ≥2 included |
| `5` (EVF default) | <5-competitor brackets dropped |

Type → column routing:

| Tournament type | Threshold column |
|---|---|
| PPW, MPW, PSW (domestic SPWS) | `int_min_participants_ppw` |
| PEW, MEW, MSW (international classification) | `int_min_participants_evf` |
| IMEW → MEW; DMEW → MPW; IMSW → MSW | (alternation pairs follow their non-prefixed sibling) |

Skipped brackets generate **NO** `tbl_tournament` row, **NO** `tbl_result` row, **NO** scoring side-effect. They appear in the per-event staging summary's *"Skipped — below min-participants threshold"* section with bracket name, weapon, gender, V-cat, n, threshold (in the reason string), and source URL — so the operator can verify the threshold is set correctly before sign-off.

### Walkover semantics in the FTL parser

A prerequisite for `threshold=1` to do the right thing: the FTL parser must actually emit a result row for a 1-competitor bracket. The FTL JSON `place: null` shape is interpreted as **walkover (place=1)** when (and only when) there is exactly one non-`excluded` entry. Multi-entry-with-all-null-places stays as today (truly unranked data, drop them). This rule lives in `parse_ftl_json` and `parse_ftl_with_marker` (`python/scrapers/ftl.py`).

### Implementation surface

1. **`python/scrapers/ftl.py`** — walkover patch in both `parse_ftl_json` and `parse_ftl_with_marker`.
2. **`python/pipeline/db_connector.py`** — three new functions:
   - `get_min_participants(db, id_season, tourn_type) -> int` — reads the column, defaults to 1 on missing config / unknown type.
   - `derive_tourn_type_from_event_code(event_code) -> str | None` — maps event txt_code prefix to a tournament-type token.
   - `gate_below_min_participants(db, id_season, tourn_type, n_results) -> (bool, str | None)` — returns `(True, "BELOW_MIN_PARTICIPANTS (n=X, min=Y)")` when below threshold, else `(False, None)`.
3. **`python/tools/recreate_active_season_2025_2026.py`** + **`python/tools/phase5_runner.py`** — replace the hardcoded `if n_results == 0:` skip with `gate_below_min_participants(...)`. Both runners reuse the same helper.
4. **`python/tools/phase5_runner.py:_multi_summary_md`** — adds the *"Skipped — below min-participants threshold"* section to the per-event .md output when at least one bracket was dropped by the gate.

## Alternatives considered

- **Apply the threshold at scoring time** (filter inside `fn_calc_tournament_scores`): Below-threshold tournaments would still get `tbl_tournament` + `tbl_result` rows. Rejected — drilldown views would show "zero-score" tournaments, polluting the UI, and the audit trail would suggest the tournament happened when it deliberately doesn't count.
- **Threshold per tournament type column** (`int_min_participants_pew`, `_mew`, etc.): finer-grained but five times the schema surface and matching frontend churn. The current 2-column shape (domestic + international) covers all 6 active types with the same routing rule as the multiplier columns.
- **Drop walkover semantics, require explicit place=1**: would dispatch to operator each time FTL emits a null-place bracket, defeating bulk ingestion. The walkover rule is unambiguous (n=1 ⇒ place=1) and the gate then decides whether to count it.
- **Hardcode `< 1` (drop only n=0 brackets)**: would solve today's bug but lock in the current "include everything" policy. Future seasons could not raise the threshold without code edits.

## Consequences

### Backwards-compatible

- Existing seasons all have `int_min_participants_ppw = 1` and `int_min_participants_evf = 5`. The gate's first activation drops nothing that wasn't already being dropped (FTL parser walkover patch is what restores the 1-competitor brackets — gate just keeps the door open).
- Existing scoring is untouched: `fn_calc_tournament_scores` already computes correctly for `v_n=1`.

### Operationally visible

- Per-event staging summaries gain a new section when brackets are skipped. Operator now sees `(bracket name, weapon, gender, V-cat, n, threshold, URL)` for every drop.
- Cron / daily orchestrator runs use the same gate.

### Schema unchanged

- No DDL change. Columns and view exposure already existed since `20250301000001_enums_tables_indexes.sql`.

### Re-ingestion required for active-season PPW2

- The active-season PPW2-2025-2026 had 6 FOIL + 2 SABRE single-competitor brackets dropped pre-ADR-066. After the walkover patch + gate, re-running the orchestrator restores them. This is operational, not destructive — the orchestrator is idempotent against the cleared draft tables.

## Amendment (2026-10-02) — EVF events follow EVF's category rule

EVF ranks every category of its events, however small, a single fencer included, and the association scores an EVF event by EVF's rules. Checked against EVF's results API (ADR-028): Jabłonna 2025 (EVF event 75) and Jabłonna 2026 (event 87) list and score categories of 1, 2, 3 and 4 fencers, and the points EVF awarded equal the plain EVF engine's at the category's own N and place.

The EVF minimum (`int_min_participants_evf`, PEW, MEW and MSW) is therefore 1 in every season. The seasons that had scored were revised through ADR-097's procedure on 2026-10-02 (LOCAL revisions 476–478; CERT and PROD with the repair batch), the unlocked 2026/27 through the ordinary configuration write, and 1 is the default for a new season (`20261002000006`, the season wizard's static default). The domestic minimum is unchanged at 1. The gate remains: a bracket with no fencer is still skipped, and the value stays a per-season setting the administrator can change.

Consequences:

- Eight Polish results the minimum of 5 had dropped come back at EVF's points: six at Jabłonna 2026 (category brackets of 2–4) and SOSNOWSKA Aniela's two at Jabłonna 2025, reversing that event's decision M A. The rest of the international repair batch is staged with the new value.
- Setting the value to 1 changes no stored score: the minimum is not a scoring input (LOCAL: 0 of 2,741 results moved when all 766 scored tournaments were rescored).
- ADR-097's revision could not run on a season holding a SCORED tournament without results; it now rescores only tournaments with results (`20261002000005`).
- Tests: pgTAP `CFG.EVFMIN.01` (`93_evf_minimum_default.sql`) and `REV.EMPTY.01–02` (`92_revision_skips_empty_tournaments.sql`); 1.14b expects 1; pytest `INTL.MIN.01` (`test_min_participants_helper.py`) and `EVF.PTS.01` (`test_compare_evf_points.py`, with the read-only `python/tools/compare_evf_points.py`); Vitest `WIZ.EVFMIN.01`.

Plan and evidence: [doc/plans/evf-events-follow-evf-category-rule-2026-10-02.html](../plans/evf-events-follow-evf-category-rule-2026-10-02.html).

## Tests

### pytest

- `test_ftl_walkover.py` (5.M3.1–5.M3.7): walkover semantics in both `parse_ftl_json` and `parse_ftl_with_marker`.
- `test_min_participants_helper.py` (5.M4.1–5.M6.7): helpers + gate + event-code type derivation.
- `test_min_participants_summary.py` (5.M7.1–5.M7.3): staging-summary section rendering.

### pgTAP

- `42_min_participants_threshold.sql` (5.M8.1–5.M8.4): schema invariants + JSONB round-trip via `fn_export_scoring_config`.

## Originating ADR / Rule

- Rule: `doc/rules/R013.md` — min-participant ingestion gate.

## Amendment (2026-12-17, by ADR-130) — the walkover of the FTL parser is for an empty place only

**Source:** [ADR-130](130-ingest-content-validation.md). The user signed plan `doc/plans/ingest-content-validation-plan-2026-12-16.html` rev 2 in chat on 2026-12-16 ("Sign as recommended") and the text of ADR-130 in chat on 2026-12-17 ("Sign ADR-130").

The FTL parser read the place texts "DNS" and "DNF" as no place, the same as an empty place. Thus a lone fencer with "DNF" got place 1. At Łomianki, 4 entries hold one fencer with "DNF". Each of the 4 fencers has a place in a different entry of the same weapon and gender. EVF gives each of them only that place. The user's rule of 2026-12-16: "DNF - did not finished. no result".

- **The rule now.** The parser gives place 1 to the one fencer of an entry only when the place of that fencer is empty. A lone fencer with the place text "DNF", "DNS" or "DNQ" gets no result, and the entry gives no tournament.
- **Unchanged.** The minimum of the participants, the gate, and the rule for an entry with two or more fencers and no place.

The rule is in [ADR-130](130-ingest-content-validation.md) §7. Tests: 5.M3.11 to 5.M3.14 (`python/tests/test_ftl_walkover.py`) and CV.WALK.01 to CV.WALK.04.
