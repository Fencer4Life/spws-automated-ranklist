# ADR-049: Joint-pool split flag on tbl_tournament

**Status:** Accepted; implemented LOCAL/CERT/PROD 2026-04-30. Backfill executed on all three, then retired 2026-10-01; ingester contract enforced by pytest.
**Date:** 2026-04-30
**Amended by:** [ADR-103](103-spws-place-medal-engine-per-type.md) (renumbering becomes the named module `PER_CATEGORY_RENUMBER`); [ADR-105](105-international-results-keep-source-bracket.md) (2026-10-01 — the per-category count and the bracket-relative place are domestic only); [ADR-123](123-results-keep-source-place.md) §4 to §6 (2026-12-02 — signed, release 2, not built: a result stores its source place, and the renumber of a category starts from it).
**Relates to:** ADR-024 (Combined Category Splitting), ADR-038 (per-cat field count), ADR-047 (V-cat invariant trigger), ADR-048 (Source-vs-DB audit). Supersedes the "Joint-pool reference field — also deferred" subsection of ADR-048.

## Amendment (2026-12-02 — the renumber of a category starts from the source places; signed, release 2, not built)

Plan `doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html` (rev 3, Q1 A, Q2 A, Q3 A and Q4 A, signed by the user in chat on 2026-12-02). The text is [ADR-123](123-results-keep-source-place.md) §4 to §6. **Release 2 has not started.** Until it lands, this ADR describes the code as it is.

**Why.** A joint-pool listing is split by V-cat at ingest, and a result keeps only its category place. A result that moves to another V-cat brings its old category place, and a result that returns loses the order of the others. On 2026-07-14, two tournaments of 2024-2025 held a repeated place 2 after one such move.

**What will change.**

1. `tbl_result` gets `int_source_place` and `txt_source_bracket`. The ingest writes both. A backfill sets both for each result of a tournament without the joint-pool flag, from the current place and the current tournament.
2. In the `PER_CATEGORY_RENUMBER` branch of the recompute, a group of one source bracket renumbers from the source places. A group of more than one source bracket, or with a result that has no source place, keeps the rule of this ADR, and a Telegram message names the tournament.
3. The three joint-pool tournaments of 2025-2026 stay empty and keep the rule of this ADR.

**What stays.** The per-V-cat count and the bracket-relative place, as the amendments of 2026-06-04 and 2026-06-27 define them.

## Amendment (2026-10-01 — the count and place rules are domestic only)

The 2026-06-04 per-category count and the 2026-06-27 bracket-relative place hold for domestic events, where every fencer is stored. They never apply to an international tournament, which holds only its Polish rows ([ADR-105](105-international-results-keep-source-bracket.md)). `fn_commit_event_draft` now recounts a joint-pool sibling only when its type is PPW or MPW (migration `20261001000002_international_field_size.sql`), and an international bracket is filed by `SOURCE_FIELD_PLACE`, never by `PER_CATEGORY_RENUMBER`.

The 2026-06-27 amendment's scope note says international results "never reach" `Commit`. That held for ingestion only. `RECOMPUTE_DOMESTIC` loaded every result of an event and renumbered international brackets too, which kept re-damaging them on CERT and PROD until ADR-105.

## Amendment (2026-10-01 — the backfill function is retired)

`fn_backfill_joint_pool_split()` is dropped by migration `supabase/migrations/20261001000001_retire_fn_backfill_joint_pool_split.sql`. It was a one-shot remediation: it ran on LOCAL, CERT and PROD on 2026-04-30 and nothing has called it since. The commit path keeps its own per-commit copy of the flag and count logic in `fn_commit_event_draft`, and the 2026-06-13 count fix (`20260613000001_adr049_data_fix_ppw345_counts.sql`) was written as a scoped data migration because a global run was already unsafe.

A global run is now wrong in two ways:

- **International fields (ADR-038).** An international tournament's N is the whole field, not the Polish rows we hold. Step 2 sets N to our row count.
- **2026/27 joined brackets ([ADR-104](104-spws-evf-joined-engine-replaces-place-medal.md)).** A joined bracket keeps N as the whole bracket, and `chk_tournament_joined_order` ties N to the length of `txt_joined_order`. `fn_commit_event_draft` skips such tournaments (`txt_joined_order IS NULL`). The backfill had no such guard: step 2 sets N to one category's count, and the statement aborts on the CHECK.

**What changes:**

- The function no longer exists. The 2026-06-04 amendment's "or by re-running `fn_backfill_joint_pool_split` (count only)" no longer applies. A wrong count on an old joint pool is corrected by re-scrape or by a scoped data migration, as on 2026-06-13.
- The original migration `20260430000004` stays in history. A fresh bootstrap creates the function and then drops it.
- `bool_joint_pool_split`, its partial index and the commit-path logic are unchanged.

**Tests:** `supabase/tests/25_joint_pool_split.sql` goes from 7 to 3 assertions. 25.1 (column shape) and 25.2 (partial index) are unchanged. 25.3 now asserts the function is absent. 25.4–25.7, which ran the backfill globally, are removed: on a database holding 2026/27 joined brackets they aborted on the CHECK (plan `doc/plans/pgtap-2026-27-data-2026-10-01.html`). The commit-path count stays covered by 27.27. pgTAP total 1183 → 1179.

## Amendment (2026-09-28 — renumbering is a named module)

[ADR-103](103-spws-place-medal-engine-per-type.md) moves the per-category split and dense renumbering (`_rerank_places`) unchanged into `python/pipeline/joined_brackets/` as the module `PER_CATEGORY_RENUMBER`, paired with EVF classic. It runs only for tournament types on that engine. Types on the new engine use `JOINED_BRACKET_CATEGORY_PLACE`, which keeps the joined place and the joined N.

## Context

A "joint pool" is a competition that physically runs N veteran fencers in one shared pool but is RANKED per V-cat. Each V-cat slice must be a separate `tbl_tournament` row because scoring and ranklists are per V-cat. Two related bugs surfaced 2026-04-30:

1. **PPW4 women epee** — V0 + V1 ran as one 7-fencer pool; both rows had the same `url_results`. The splitter ran but `int_participant_count` on each row stored the V-cat slice (4 and 3) instead of the full pool (7). Gabriela KAMIŃSKA's V1 ranking points came out 96.35 instead of 97.22.
2. **PPW5 women epee** — V0/V1/V2/V4 ran as one 11-fencer pool, but the source published separate FTL URLs per V-cat slice. The splitter never ran (no shared-URL signal) and counts were V-cat-slice only.

Pre-this-ADR there was no explicit schema relationship saying "these sibling rows are the same physical pool." Pool membership had to be inferred from URL equality — works for case 1, fails for case 2.

## Decision

### Schema

`tbl_tournament.bool_joint_pool_split BOOLEAN NOT NULL DEFAULT FALSE`

- TRUE on every sibling row that is one V-cat slice of a physically combined pool.
- Siblings are identified by the tuple `(id_event, enum_weapon, enum_gender, url_results)` — all four equal across all members of the pool.
- `int_participant_count` on every sibling = full physical pool size (sum of `tbl_result` rows across all siblings of that pool).
- All siblings are equal — there is no parent row, no FK, no asymmetry.

Partial index `idx_tbl_tournament_joint_split` on `(id_event, enum_weapon, enum_gender) WHERE bool_joint_pool_split = TRUE`.

Migration: `supabase/migrations/20260430000003_joint_pool_split.sql`.

### Ingester contract (`scrape_tournament.py`)

When `len(siblings) > 1` (joint pool):

1. After the V-cat split, every sibling whose bucket is empty is **DELETEd** (admin-registration mistake — admin pasted the URL on a row that has zero fencers in the actual source). A Telegram alert is sent per delete.
2. Each remaining sibling has the same `url_results` (already true at this stage — that's how siblings were identified) and is PATCHed to `bool_joint_pool_split = TRUE`.
3. `fn_ingest_tournament_results` is called per remaining sibling with `p_participant_count = len(parsed_rows)` (the full physical pool size, from the single source scrape).

When `len(siblings) == 1` (solo tournament): legacy behaviour unchanged — `p_participant_count = len(bucket_rows)` (which equals `len(parsed_rows)` modulo unresolveds).

The pure decision logic lives in [`plan_joint_pool_actions`](../../python/tools/scrape_tournament.py) so it is unit-testable independently of the HTTP layer.

### Backfill function (one-shot remediation)

`fn_backfill_joint_pool_split()` flips the flag and recomputes the count on pre-existing PPW4-class rows that share `url_results` with a sibling under the same `(id_event, enum_weapon, enum_gender)`. Idempotent — the WHERE clauses skip rows already in the target state. Migration: `supabase/migrations/20260430000004_fn_backfill_joint_pool_split.sql`.

PPW5-class rows (per-V-cat URLs, single physical pool) cannot be detected from existing DB state. They will be fixed naturally on the from-scratch re-scrape, where the ingester contract above sets the flag directly.

## Alternatives considered

- **Self-referential FK** (`id_joint_pool_parent INT REFERENCES tbl_tournament`). Drafted and applied to LOCAL earlier in the same session; reverted. Reasons rejected: introduces parent/child asymmetry where none exists in the domain (every V-cat slice is equally a "child" of the physical pool); arbitrary "lowest id_tournament wins" tie-break; more complex backfill (requires regex on scraped names for marker detection); harder admin UI (which row is the parent?).
- **Separate join table** `tbl_joint_pool (id_pool, id_tournament)`. Rejected as overkill — every tournament sits in at most one joint pool, so a 1-N relationship encoded with a flag + the existing `url_results` column is sufficient.
- **Inferring joint-ness at query time from `url_results` equality alone** (no flag). Rejected: the flag is a positive intent signal recorded by the ingester at write time, distinguishing a real joint pool from a coincidental URL collision. It also simplifies admin UI predicates.
- **Keep empty siblings of a joint pool** (Option B in the implementation discussion). Rejected: the row is a registration-time mistake (admin pasted the URL on a V-cat with zero entrants in the actual source); leaving it pollutes the calendar and ranklists with an empty sub-tournament. Auto-delete is the cleaner invariant ("every sibling has fencers").

## Consequences

- **Backfill ran 2026-04-30 on all three envs.** 86 PPW4-class joint-pool groups detected on each, 206 sibling rows flagged TRUE, 186 `int_participant_count` values rewritten on CERT/PROD (LOCAL was already at 0 net rewrites because the rejected FK-design backfill had already done the count fix earlier the same day). 206 affected tournaments re-scored on each via `fn_calc_tournament_scores`. Gabriela's PPW4-V1-F-EPEE-2025-2026 row: N=7, points=97.22 on LOCAL, CERT, PROD.
- **PPW5-class is NOT fixed by the backfill** — those rows will be corrected on the from-scratch re-scrape next.
- **Empty-sibling auto-delete** is a behaviour change relative to the prior ingester. It is gated on `len(siblings) > 1` so solo tournaments are never affected. The Telegram alert per deletion ensures admin is notified.
- **Admin UI** can surface a single read-only "joint pool" badge per tournament row from the boolean. No parent/child navigation needed.
- **Scoring engine** (`fn_calc_tournament_scores`) is unchanged — it consumes `int_participant_count`, which is now correct on every sibling.
- **The deferred "joint-pool reference field" subsection of ADR-048 is superseded** by this ADR; the FK design proposed there is rejected.

## Tests

- pgTAP `25_joint_pool_split.sql` — 7 tests:
  - 25.1 column shape
  - 25.2 partial index
  - 25.3 backfill function exists
  - 25.4 siblings flagged
  - 25.5 counts rewritten to full pool size
  - 25.6 standalone with unique URL untouched
  - 25.7 backfill is idempotent
- pytest `test_scrape_tournament_joint_pool.py` — 4 tests:
  - 26.1 plan: joint, both buckets non-empty → flag both, delete none
  - 26.2 plan: joint, V2 bucket empty → V2 in to_delete, V0/V1 in to_flag
  - 26.3 plan: solo → is_joint=False, no actions
  - 26.4 main(): full integration on joint pool with empty sibling — DELETE on V2, PATCH `bool_joint_pool_split=TRUE` on V0/V1, POST `p_participant_count = len(parsed_rows)` on each non-empty sibling

Coverage updates: pgTAP totals +7; pytest totals +4 (354 passing, 9 skipped).

## Amendment 2026-06-04 — count is per-V-cat, not full pool

**Status:** Accepted (supersedes the count clause of the original Decision).
**Relates to:** ADR-024 (Combined Category Splitting — per-category tournaments
with independent placement), ADR-069 (participant-count URL validator).

The original Decision set `int_participant_count` on every joint-pool sibling to
the **full physical pool size** (sum of `tbl_result` rows across all siblings
sharing one `url_results`). This is **reversed**: each V-cat sibling now stores
its **own** result count.

**Rationale (domain, SPWS):** each V-cat is ranked and scored on its own field
size, even when fencers physically share one pool. Counting the combined pool
inflated `int_participant_count` and over-credited ranking points (e.g.
`PPW3-V0-M-FOIL` and `PPW3-V1-M-FOIL` shared a 3-fencer pool and were both
stored as 3; correct is 2 and 1). This is consistent with ADR-024, which
already mandates separate per-category tournaments with independent re-ranking;
the full-pool count was the outlier.

**What changes:**
- `bool_joint_pool_split` is retained as an **informational badge only** — it
  still flags siblings that share a `url_results`, but no longer drives the
  count.
- The count recompute in `fn_commit_event_draft` and the Step-2 recompute in
  `fn_backfill_joint_pool_split` both switch from `GROUP BY url_results` (sum)
  to `GROUP BY id_tournament` (each sibling's own result count). Migration
  `20260604000001_adr049_amend_per_vcat_count.sql`.
- The legacy `scrape_tournament.py` ingester contract (step 3) now passes
  `p_participant_count = len(bucket_rows)` (per-V-cat slice) for joint pools too.

**Scoring consequence:** joint-pool tournaments (the 14 combined-pool groups in
PPW3/PPW4/PPW5) get smaller field sizes → fewer ranking points. `int_participant_count`
is corrected on those events by re-scrape (also repairs result-row contamination)
or by re-running `fn_backfill_joint_pool_split` (count only).

**Tests:** 25.5 now asserts per-V-cat `[4, 3]` (was `[7, 7]`); new 27.27 asserts
`fn_commit_event_draft` writes per-V-cat counts on joint siblings; 26.4 (pytest)
asserts the ingester posts per-V-cat slice sizes. The pgTAP invariant
`int_participant_count == own result count` for joint rows is the durable guard.

## Amendment 2026-06-27 — place is bracket-relative (the numerator twin of the count fix)

**Status:** Accepted.
**Relates to:** ADR-014/022 (delete-reimport / single-RPC commit), ADR-073 (plugin
pipeline — the `Commit` mutator).

The 2026-06-04 amendment made `int_participant_count` (the field-size
**denominator**) per-V-cat. Its twin — the **place numerator** — was left
unfixed: when a combined pool is split per V-cat, each fencer's **whole-pool
finishing place** was stored in the slice's `tbl_result.int_place` while the
count was the slice size. Result: nonsensical drilldown fractions (`4/3`, `7/3`)
**and** silent point loss — the scoring engine zeroes any
`int_place > int_participant_count` (`02_scoring_engine.sql` 2.1c/2.3), so every
fencer in a slice whose whole-pool place exceeded the slice size scored **0**
(e.g. PPW4-V1-F-EPEE: places `{1,3,5,6}` with N=4 → the 5th/6th-placed fencers
zeroed; first place survives only because `1 ≤ N` always holds).

**Root cause:** the legacy splitter (`python/pipeline/age_split.py`) reranked each
slice to `1..N`; the NEW plugin pipeline's `Commit` mutator (ADR-073) dropped that
step when it replaced the splitter, and the 2026-06-04 count amendment then made
the mismatch actively wrong (smaller N below the whole-pool places). `int_place`
in `tbl_result` is **bracket-relative** by contract — each V-cat slice is its own
`tbl_tournament` — so the slice must be renumbered.

**Decision:** the `Commit` mutator reranks each V-cat slice to bracket-relative
places `1..N` before persisting — **dense rank** by original place, so a genuine
shared place inside a slice stays tied with no gaps (`{1,4,4,7}→{1,2,2,3}`).
Applied in both the ingest loop and the `RECOMPUTE_DOMESTIC` self-heal loop, so
re-running an event repairs stored places. Helper `_rerank_places` +
`Commit._row(..., place=)` override in `python/pipeline/plugins/ingest.py`.

**Scope:** domestic only — `Commit` runs in the `INGEST_DOMESTIC` /
`RECOMPUTE_DOMESTIC` flows only; international (PEW/MEW/MSW, deferred §12) never
reaches it and keeps genuine international placings, where `place > N → 0` is
intended (the SPWS fencers placed beyond the ingested count). No gating needed —
the flow routing isolates the two `int_place` semantics.

**Data repair:** `PPW4-2025-2026` + `PPW5-2025-2026` self-healed via
`RECOMPUTE_DOMESTIC` (LOCAL) — 0 rows remain with `place > N`, the previously
zeroed fencers restored (PPW4-V1-F-EPEE now `1,2,3,4` with last place = 1.00
floor). The 22 other domestic `place > N` brackets are **not** this bug
(`bool_joint_pool_split = FALSE`): participant-count errors with already-contiguous
places, or genuine ties — left for separate investigation (see the tracked
PPW3/4/5 DATA-fix item).

**Tests:** pytest `test_commit_persist.py` N7.9–N7.12 — ingest reranks to `1..N`,
ties preserved, EXCLUDED rows skipped before numbering, RECOMPUTE self-heals. **No
pgTAP change** — the scoring contract (`02_scoring_engine.sql` 2.1c last-place =
1pt / 2.3 place > N → 0) already pins the behaviour; this fix feeds it correct
places. pytest 958→962.
