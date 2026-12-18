# ADR-100: A senior-field bracket is a tournament label, not a veteran category; matching for it is a third, stricter policy

**Status:** Accepted (drafted in [doc/plans/pzsz-senior-result-ingestion-2026-09-19.html](../plans/pzsz-senior-result-ingestion-2026-09-19.html) §03, signed off 2026-09-20). Implemented and verified on LOCAL: `enum_age_category.SENIOR`, `tbl_result`'s CHECK constraint, `tbl_pzsz_match_review` + its three RPCs (`supabase/migrations/20260920000001_add_senior_enum.sql`, `20260920000002_pzsz_senior_result_ingestion.sql`); `Flow.INGEST_PZSZ_SENIOR`, `ResolveFencers`'s `PZSZ_SENIOR` intake, `CommitPzszSenior`, `derive_tourn_type_from_event_code`'s PPS/MPS branches, `_organizer_for_event`'s PZSz recognition (`python/pipeline/engine/flows.py`, `rulebook.py`, `plugins/resolve_fencers.py`, `plugins/pzsz_commit.py`, `stages.py`, `db_connector.py`, `ingest_cli.py`). 1123 pgTAP assertions and 1284 pytest cases pass; a live LOCAL run against a real PZSz event (`PPS1e-2026-2027`) and a real veteran fencer confirms the whole chain end-to-end, including the approve/reject RPCs.
**Date:** 2026-09-20
**Amendment of 2026-12-18:** the database refuses an age category other than SENIOR in a tournament of the type PPS or MPS. It also refuses SENIOR in a tournament of each other type. The user signed the plan in chat on 2026-12-18 ("Sign, G1 G2 G3 = A"). Built on 2026-12-18; not released yet.
**Amended by:** [ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md) (2026-10-06 — a PZSz row is kept only on surname, first name and the birth year from the PZSz start list; the review queue is no longer written; promote replays PZSz runs). [ADR-103](103-spws-place-medal-engine-per-type.md) (a senior result also records K, m and b; PPS and MPS stay on EVF classic). [ADR-104](104-spws-evf-joined-engine-replaces-place-medal.md) (2026-09-30 — a senior result no longer records K, m and b; the review queue returns to five parameters).
**Extends:** [ADR-056](056-vcat-from-birthyear.md)'s revision (`enum_source_age_category` "trust the splitter" rule — reused unchanged, for a second, unrelated reason for divergence)
**Relates to:** [ADR-098](098-ranking-schema-v2-and-generalized-ranking-rpc.md) (PZSz results feed the `evf_fie`/`pzsz`-aggregating `evf_plus_total` once a season's Season Scoring Rules name a PZSz bucket — not yet true for the real active season), [ADR-099](099-ranking-publication-boundary.md) (no interaction: this ADR never touches ranking read paths), [ADR-036](036-prod-export-local-mirror.md) (not triggered here — this step's schema changes are pure `ALTER TYPE`/new-table, no seeded-row backfill)
**Source:** `supabase/migrations/20260920000001_add_senior_enum.sql`, `supabase/migrations/20260920000002_pzsz_senior_result_ingestion.sql`, `python/pipeline/engine/flows.py`, `python/pipeline/engine/rulebook.py`, `python/pipeline/plugins/resolve_fencers.py`, `python/pipeline/plugins/pzsz_commit.py`, `python/pipeline/stages.py`, `python/pipeline/db_connector.py`, `python/pipeline/ingest_cli.py`

## Amendment (2026-12-18) — the database refuses an age category in a PZSz senior tournament

**Source:** plan `doc/plans/pzsz-tournament-senior-only-guard-plan-2026-12-18.html` (rev 1, signed by the user in chat on 2026-12-18: "Sign, G1 G2 G3 = A"). The user chose the guard on the same day (D2 = A of the report `doc/plans/recompute-keeps-pzsz-senior-results-fix-report-2026-12-17.html`). Built test-first on 2026-12-18 on LOCAL. It is not released yet.

**Why.** On 2026-12-17 a recompute asked the database for five tournaments of the type PPS with the age categories V0, V1 and V2. The database wrote them, on CERT and on PROD ([ADR-072](072-cdc-recompute-debounce.md), amendment of 2026-12-17). The code is corrected. This amendment closes each other write path in the database. The words of the user:

> PPS are only SENIOR events. no V0 V1 should exist there.

**The rules.**

1. A tournament of a PZSz senior type (PPS, MPS) has the age category SENIOR and no other.
2. A tournament of each other type does not have the age category SENIOR.
3. The database refuses a write that breaks rule 1 or rule 2, on each write path. The error names the tournament, its type and its age category.
4. The list of the PZSz senior types of the database is equal to the roster route of the organizer registry. A test compares the two.

**The decision in one picture.** The picture shows the two questions and the four outcomes. It uses no code names. An amendment that makes it wrong redraws it or deletes it.

![Decision diagram of ADR-100, amendment of 2026-12-18: the database checks each write of a tournament row. First question: is the type a PZSz senior type, PPS or MPS? If yes, the second question is: is the age category SENIOR? Yes: the row is written. No: the row is refused, because a PZSz senior tournament is SENIOR only. If the type is a different type, the second question is the same: is the age category SENIOR? No: the row is written. Yes: the row is refused, because only a PZSz senior tournament is SENIOR. A refused write names the tournament, its type and its age category, and nothing is written.](../assets/diagrams/pzsz-tournament-senior-only-decision.svg)

How it is built: the handbook page [Ingestion](../handbook/subsystems/ingestion.html#pzsz-tournament-senior-only) shows a flow diagram and a sequence diagram of the code. They change with the code.

**The parts.** Migration `20261220000001_pzsz_tournament_is_senior_only.sql`.

- `fn_roster_tournament_types()` gives PPS and MPS. It is the one place of the list in the database.
- `fn_guard_tournament_senior_only()` and the trigger `trg_tournament_senior_only` refuse the row before each insert and before each change of the type or the age category. The form is the form of `trg_tournament_type_matches_code`.
- The migration checks the rows that exist first. It stops with the codes of the wrong rows, and it changes nothing, when one row breaks a rule.

The guard reads the tournament row only. It does not read a result, and it does not change `enum_source_age_category`.

**The sentence of rule 1:** `tournament PPS2e-V1-M-EPEE-2026-2027 has the type PPS and the age category V1: a PZSz senior tournament is SENIOR only (ADR-100)`.

**Tests.** RSEN.07 (pytest, CI) compares the type list of the newest migration with `organizers.roster_types()`. RSEN.08 (pytest, LOCAL database) reads the list and the trigger from the database. RSEN.09 to RSEN.15 are pgTAP (`supabase/tests/162_pzsz_tournament_senior_only.sql`, 9 assertions). RSEN.12 is the call of 2026-12-17 to `fn_find_or_create_tournament`.

**Fixtures.** Six fixture tournaments of three pgTAP files had the type PPS with an age category (`80_season_scoring_contract.sql`, `104_carry_stop_results.sql`, `147_planned_to_completed.sql`). Each is a SENIOR tournament now, and its result has the age category of the fencer on the row, as the ingest writes it. The 88 assertions of the three files did not change.

**Alternatives.** A CHECK constraint (G1 = B) has less code, but its error does not name the tournament or the rule in words. A guard of rule 1 only (G2 = B) leaves a SENIOR tournament of the type PPW possible. A result in such a tournament counts in no ranking with no error.

**Proof on LOCAL** (a copy of PROD, 2026-12-18). The call of 2026-12-17 for `PPS2e-2026-2027` was refused, and the table had 893 tournaments before and after. A birth-year save of a fencer with a PPS result put 22 events on the queue. The drain recomputed them, and the 6 senior tournaments with their 17 results were the same before and after. On CERT and on PROD a query of 2026-12-18 found 0 rows that break rule 1 or rule 2.

**Open.** One event that the drain cannot recompute stops the whole drain, and the stop repeats each 15 minutes (I24 of the plan). It gets its own plan (G3 = A).

## Amendment (2026-10-06 — ADR-111: surname, first name and birth year; nothing else)

[ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md) replaces this ADR's matching for a PZSz bracket. A row is kept only when exactly one fencer in the fencer table matches its surname, first name and birth year. The birth year is the year of the birth date on the PZSz start list, because FencingTimeLive carries none. Everything else is skipped: no fuzzy link, no alias, no review row and no fencer is created. The matcher is a new plugin, `AdmitPzszRoster`, started as a copy of the EVF admission; it replaces `ResolveFencers`' `PZSZ_SENIOR` intake in `Flow.INGEST_PZSZ_SENIOR`. `tbl_pzsz_match_review` and its approve and reject functions stay in place, unused. Storage is unchanged: one `SENIOR` tournament per weapon and gender, the whole field's N and the original place. When nobody matches, nothing is written and the event is closed. The reason: on 2026-10-06 Poznań (`PPS1s-2026-2027`) held two junior namesakes of our fencers KROCHMALSKI Jakub (born 1976) and NOWAK Marta (born 1979), and this ADR's matcher would have linked them.

## Amendment (2026-09-30 — K, m and b removed)

[ADR-104](104-spws-evf-joined-engine-replaces-place-medal.md) drops K, m and b with the place-and-medal engine: `CommitPzszSenior` no longer computes or writes them, `tbl_pzsz_match_review.int_below_count` is dropped, and `fn_queue_pzsz_match_review` returns to five parameters. PPS and MPS stay on `EVF_CLASSIC_V1_2025_2026`, scored on the full field and the original place, as this record decided.

## Amendment (2026-09-28 — K, m and b; PPS and MPS stay on EVF classic)

From 2026/2027 a senior result also records K = N, m = place and b, the fencers strictly below, computed by `CommitPzszSenior` from the full senior field; the review queue keeps b, so a later approval writes it with the result ([ADR-103](103-spws-place-medal-engine-per-type.md) §4). PPS and MPS are still scored by `EVF_CLASSIC_V1_2025_2026` on the full field and the original place, as this record decided: ADR-103 first put them on its new engine and was amended the same day to keep them on EVF classic. EVF classic does not read K, m and b; they are kept because the senior field itself is never stored.

## Context

PZSz national senior competitions (PPS, MPS) already exist on the calendar (PR #7, merged before this ADR) as childless events. Veterans enter them alongside much younger fencers in one undivided senior field — unlike every existing source this pipeline ingests, which already carries either a single V-category or a small number of them per physical pool. Design §07 requires the stored tournament to preserve the field's full size and each veteran's original place (the "34-of-107 invariant"), reuse the existing FTL parser rather than build a second one, and match conservatively: only an existing canonical fencer or an approved exact alias auto-links; anything else needs a human decision, and nothing is ever auto-created.

## Decision

### 1 · `SENIOR` is a tournament-level label; a CHECK constraint keeps it out of results

`enum_age_category` gains `SENIOR` (its own migration — a new enum value cannot be used in the transaction that adds it, the same split PPS/MPS's own enum values already needed). `tbl_result.enum_source_age_category` gets `CHECK (enum_source_age_category IS NULL OR enum_source_age_category <> 'SENIOR')`: the one column that already carries a per-row category override (ADR-056) cannot be used to publish a non-veteran category by mistake.

### 2 · `Flow.INGEST_PZSZ_SENIOR` — built from the same plugins, minus the ones that split a pool

`ParseSource → ValidateIR → ResolveEvent → ResolveFencers(intake="PZSZ_SENIOR") → ValidateCounts → CommitPzszSenior`. `DetectCombinedPool`/`SplitByAge`/`DetectJointPool`/`AssignFinalVcat` are dropped: nothing to split — a PZSz field never becomes several tournaments, it stays one `SENIOR` tournament per weapon/gender, and each row carries its own V-cat instead. `ValidateCounts` is reused unchanged — it already does the URL→data validation §07 item 2 requires, plus the now-fail-closed min-participants gate.

### 3 · `ResolveFencers` activates its dormant `intake` param for the first time

`rulebook.py` had passed `params={"intake": "DOMESTIC"}` into `INGEST_DOMESTIC`'s own `ResolveFencers` step since ADR-070, but nothing ever read it — only `ctx.params.get("scope")` was read (the dedup-sweep branch). `intake="PZSZ_SENIOR"` is the first real consumer: Phase A (exact/alias) is unchanged, since it is already exactly "an existing canonical fencer or an approved exact alias" (§07 item 4's own wording). Phase B changes: a fuzzy candidate below the auto-match threshold is tagged `PENDING` (a value `StageMatchResult.method`'s own docstring already anticipated but that no code path had ever produced) with the candidate riding along in `alternatives`, instead of being linked (domestic's own policy) or silently excluded (international's deferred policy). A genuine non-match (`best.id_fencer is None`) is `EXCLUDED`, same as elsewhere — a true non-match is not "uncertain," it is simply absent from this competition's veteran data.

### 4 · `CommitPzszSenior` — one tournament per (weapon, gender), full field size, original places

Groups matched rows by nothing (there is only one group): one `SENIOR` tournament per weapon/gender, `int_participant_count` set directly and unconditionally from `len(parsed.results)` — the full source field, known at parse time regardless of how matching turns out — via a new `db.set_tournament_participant_count`, not solely `fn_ingest_tournament_results`'s own `p_participant_count` override (which refuses an empty results array, and a bracket with zero initially auto-matched rows must still record its full size). `_row`'s existing default (`place=None` ⇒ the match's own `m.place`) already preserves original placement; `_rerank_places` — a per-V-cat-split concept — is never called. Each written row's `enum_source_age_category` is computed fresh from the matched fencer's own governed birth year and the season end year (`vcat_for_age`, the same helper `AssignFinalVcat` already uses elsewhere), independent of the tournament's `SENIOR` label. A `PENDING` match writes no `tbl_result` row — `id_fencer` is a real, NOT NULL foreign key, and a still-uncertain candidate is not yet known to be that person — it is queued via a new `db.queue_pzsz_match_review` instead.

### 5 · The review queue: a new table modeled on `tbl_registration_identity_override`, not `tbl_match_candidate`

`tbl_match_candidate` requires an already-committed `id_result` (NOT NULL) — it is a post-write correction/audit table, not a pre-write hold, and cannot represent "a candidate exists but nothing has been written yet." `tbl_pzsz_match_review` copies `tbl_registration_identity_override`'s already-proven shape instead: dedicated table, nullable candidate FK, `CHECK`-constrained `enum_status` (`PENDING`/`APPROVED`/`REJECTED`), decision timestamp, admin-only RLS, no anon policy. `fn_approve_pzsz_match_review` writes the ONE held row directly — never a call to `fn_ingest_tournament_results`, which deletes and rewrites the WHOLE tournament and would erase every already-committed row while re-deriving `int_participant_count` from the row count instead of leaving the full field size untouched. This step ships the table and its two decision RPCs, not a review screen — the same backend-first sequencing steps 4/5 already used for `fn_ranking_full`; an administrator resolves a pending row via direct RPC call today.

### 6 · `derive_tourn_type_from_event_code` and `_organizer_for_event` gain PPS/MPS recognition

`derive_tourn_type_from_event_code` parses the real PZSz code shape (`pzsz_calendar.py`'s own `plan_event_codes`: `PPS{round}[W|M]{efs}*`, round mandatory; `MPS[W|M]{efs}*`, no round) — mirroring the existing `PEW` branch's digit/suffix parsing. `_organizer_for_event` (`stages.py`) gains the same two prefixes → `"PZSz"`, closing a real gap: without it, a PZSz event fell through to `"UNKNOWN"`, which is not `"domestic"`, so `ResolveFencers`'s existing (pre-this-ADR) fallback would have silently taken the `EXCLUDED` branch for every row — the wrong one, since `EXCLUDED` drops a row with no review trail, and PZSz needs a genuine third outcome.

### 7 · Dispatch: organizer-based, and CLI scope deliberately narrower than `ingest_event_from_url`

`ingest_event_from_url`'s own round-discovery path (`parse_tournament_name`) decodes a bracket's weapon/gender/V-cat from its FTL name — a convention specific to how SPWS/EVF name brackets (e.g. "Weterani M V2"). A PZSz senior field carries no V-cat at all, and this session has no verified sample of PZSz's own FTL bracket-naming convention to decode instead of guessing at one. Rather than fabricate an unverified parser, a new, narrower entry point — `ingest_pzsz_senior_bracket_from_url(event_code, weapon, gender, url, season_end_year, db)` — takes weapon/gender as the caller's own (an admin action naming the specific bracket, the same shape the existing N15 Telegram `ingest` command already uses for a URL), reuses `ftl.parse_json` unchanged, and routes through `Flow.INGEST_PZSZ_SENIOR` via `_run_parsed_through_flow`, which gained an optional `flow` parameter (default `INGEST_DOMESTIC`, unchanged for every existing caller).

## Alternatives considered

1. **A second FTL parser specifically for PZSz.** Rejected: §07 item 1 requires reuse, and nothing about PZSz's FTL export differs from any other organizer's — the difference is entirely in what the pipeline does with the parsed IR afterward.
2. **Treating a PZSz event as "domestic" (auto-create unmatched) or "international" (silently exclude unmatched).** Rejected: both are real, tested behaviors for real reasons elsewhere, and neither matches §07's explicit "never auto-create... skip unmatched... uncertain enters review."
3. **Splitting a PZSz field into per-V-cat tournaments, matching every other ingestion path.** Rejected: this is precisely the case that would break the 34-of-107 invariant — a per-V-cat tournament can only report its own slice's N and would need `_rerank_places`, both explicitly against §07.
4. **Writing an uncertain match into `tbl_result` under a placeholder/best-guess `id_fencer`, tagged for later review.** Rejected: `tbl_result.id_fencer` is a real FK to a real person; a still-uncertain candidate is not yet known to be that person, and publishing it (even provisionally) into a ranking is a bigger, harder-to-undo mistake than the read simply not showing that competitor's row for a few days.
5. **Guessing PZSz's FTL bracket-naming convention to reuse `ingest_event_from_url`'s full round-discovery path.** Rejected as unverifiable: this session has no live PZSz FTL sample to confirm a naming pattern against, and the planning gate's own "verify before claim" rule forbids inventing one. Deferred, not designed around.

## Consequences

`fn_ranking_ppw`, `fn_ranking_kadra`, `fn_ranking_full`, `Flow.INGEST_DOMESTIC`'s own Rule, and every other existing ingestion path are untouched. A review-queue row with no UI to act on it is inert but visible via direct query/RPC. PZSz bracket discovery (turning an FTL event schedule into a list of weapon/gender rounds without guessing at V-cat) is left for whoever wires an operator-facing trigger onto `ingest_pzsz_senior_bracket_from_url` — a real, verified sample of a PZSz FTL bracket name is a prerequisite that did not exist this session. A future carry-over engine for PPS/MPS (explicitly deferred, begins disabled per ADR-098) will need its own ADR when it lands, since a `SENIOR`-to-`SENIOR` prior-event link crosses a different kind of tournament than every existing carry-over matcher assumes.

Two corrections made during implementation, not assumed at plan time:
- `fn_ingest_tournament_results` refuses an empty results array, so a bracket with zero initially auto-matched rows (everyone queued for review) would never get its `int_participant_count` set through that RPC's own override alone. Fixed by a new `db.set_tournament_participant_count`, called unconditionally before any row is written — live-verified: a synthetic 107-competitor bracket with only 1 exact match and 8 queued reviews correctly recorded `int_participant_count=107` from the start.
- "No historical scoring" (§07) is not an ingestion-time fail-closed gate — verified live that `fn_sync_scoring_type_config` (step 4) already projects PPS/MPS onto EVERY season, including the three real historical ones, at multiplier 1.0/threshold 1 (no season can even be constructed without it, since the projection fires from `tbl_scoring_config`'s own column default). The actual boundary is one layer up: a historical season's `json_ranking_rules` never names PPS/MPS in any bucket, so `fn_ranking_ppw`/`fn_ranking_kadra`'s legacy JSONB walk can never select a PZSz result into any published total even if one existed. `supabase/tests/81_pzsz_senior_ingestion.sql`'s `SS26.PZSZ.09` was rewritten during implementation to pin this actual fact against the real `SPWS-2023-2024` season rather than a synthetic "unconfigured" fixture that cannot be built.

**New:**

- `supabase/migrations/20260920000001_add_senior_enum.sql` — `enum_age_category` gains `SENIOR`.
- `supabase/migrations/20260920000002_pzsz_senior_result_ingestion.sql` — `tbl_pzsz_match_review`, `chk_result_source_vcat_not_senior`, `fn_queue_pzsz_match_review`, `fn_approve_pzsz_match_review`, `fn_reject_pzsz_match_review`.
- `python/pipeline/plugins/pzsz_commit.py` — `CommitPzszSenior`.
- `supabase/tests/81_pzsz_senior_ingestion.sql` — 13 new assertions (SS26.TYPE.06e-f, SS26.PZSZ.02/03/05/08/09).
- `python/tests/test_pzsz_ingestion.py` — 22 new pytest cases (the remaining SS26.PZSZ acceptance criteria — parser reuse, exact/alias matching, skip, no-auto-create — plus flow/DAG registration).
- Modified: `python/pipeline/engine/flows.py` (`Flow.INGEST_PZSZ_SENIOR`), `rulebook.py` (the new `Rule` + plugin registration), `plugins/resolve_fencers.py` (`PZSZ_SENIOR` intake), `stages.py` (`_organizer_for_event`), `db_connector.py` (`derive_tourn_type_from_event_code`'s PPS/MPS branches, `set_tournament_participant_count`, `queue_pzsz_match_review`), `ingest_cli.py` (`_run_parsed_through_flow`'s `flow` parameter, `ingest_pzsz_senior_bracket_from_url`), `supabase/tests/01_database_foundation.sql` (1.1d's pinned `enum_age_category` roster string, `+SENIOR`).

**Test impact.** pgTAP 1110 → 1123 assertions (13 new). pytest 1284 passing (22 new PZSz cases; whole suite re-run clean, no regressions). `ruff check`/`ruff format --check`: clean. `basedpyright`: 0 errors, 0 warnings, 0 notes (whole project). `postgrestools check` on both new migrations and the new test file: 0 findings (the `01_database_foundation.sql`/`81_pzsz_senior_ingestion.sql` `is()`/`ok()` "typecheck" errors postgrestools reports are a pre-existing, universal false-positive class affecting every pgTAP test file in this repo — confirmed by running an untouched file (`79_no_bracket_stubs.sql`) through the same check — not a regression.

**Verified on LOCAL (2026-09-20).** A live run against the real `PPS1e-2026-2027` event and a real veteran fencer (born 1972): committed one `SENIOR` tournament, `int_participant_count=107` from a 107-row synthetic field, the matched veteran's result at its original place (34, not renumbered), `enum_source_age_category='V2'` (age 55 at season end 2027) independent of the tournament's `SENIOR` label, and 8 fuzzy near-misses correctly queued to `tbl_pzsz_match_review` as `PENDING` rather than linked or dropped. `fn_approve_pzsz_match_review` and `fn_reject_pzsz_match_review` both exercised live: approval wrote the held row (original place 2, derived `V1`, `USER_CONFIRMED`) without touching `int_participant_count`; rejection wrote nothing and marked the row `REJECTED`.
