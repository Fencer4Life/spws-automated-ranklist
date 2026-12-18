# ADR-072: Master-data-change-triggered idempotent recompute (CDC queue + debounce)

**Status:** Accepted (implemented 2026-06-15, NEW pipeline build M1–M5). Design in
[archive/legacy-2026-07/ingestion_pipeline_NEW_design.md](../archive/legacy-2026-07/ingestion_pipeline_NEW_design.md) §6 / §8. **Implemented** — see [development_history](../archive/legacy-2026-07/development_history.md). Amended 2026-11-22 by FR-172 (accepted: signed off by the user in chat on 2026-11-22; see the Amendment of that date). Amended 2026-12-02 by [ADR-123](123-results-keep-source-place.md) §2 and §3 (accepted: signed off by the user in chat on 2026-12-02; see the Amendment of that date).
**Date:** 2026-06-14
**Relates to:** ADR-014 (delete + re-import), ADR-022 (atomic commit), ADR-056 (V-cat from BY),
ADR-070 (identity) / ADR-071 (dedup) — the change *sources*; ADR-041 (edge-function dispatch),
ADR-074 (no-halt recompute). This ADR builds the **self-healing** half of the pipeline.
**Amended by:** [ADR-105](105-international-results-keep-source-bracket.md) (2026-10-01 — an international result stays in its stored tournament with its N and place); the 2026-10-01 provenance amendment below (a recompute writes the stored name, confidence and method back verbatim); [ADR-123](123-results-keep-source-place.md) §2 and §3 (2026-12-02 — a recompute names each result that it files under another V-cat, and checks the places).

**Amendment of 2026-12-17:** a recompute keeps each result of a PZSz senior event in its tournament. The user ordered the fix in chat on 2026-12-17 ("create a fix for this. NOW", "TDD!"). The user signed the text of the amendment in chat on 2026-12-18 ("Sign, release now"). It is released to CERT and PROD on 2026-12-18 (main 70584f1a, CI run 50234514022, Release run 50234871860).

## Context

Birth years will be wrong on first ingest and corrected repeatedly during cleanup; merges (ADR-071) move
results between fencers. A correction must propagate to the live ranking **automatically**, or
"self-healing" is just a slogan. Critically, a V-cat change is structurally a **re-bracketing**, not
merely a re-score — a fencer's result *relocates* between an event's V-cat brackets (e.g. V2 → V3).

## Decision

A master-data change auto-triggers **`RECOMPUTE_DOMESTIC`**, which re-derives V-cats and re-scores the
affected event(s) **from stored, FK-linked results — no source fetch, no re-match**
(`LoadCommitted → AssignFinalVcat → ValidateCounts → Commit`).

- **Event-granular (not tournament-granular).** The recompute unit is the *event*: a single bracket cannot
  absorb a relocation because the moving result is stored under its **OLD** bracket. `LoadCommitted` loads
  *all* of an event's brackets; `Commit` re-partitions results by derived V-cat (creating/dropping bracket
  rows), recounts (honouring stored joint-pool flags, ADR-049), and re-scores.
- **CDC trigger, column-aware.** `trg_fencer_change_enqueue` enqueues the affected `id_event`s into
  `tbl_recompute_queue` on **BY / merge / nationality** changes; **name/alias edits enqueue nothing**
  (the FK is durable).
- **Debounced worker.** Edits land in `tbl_fencer` immediately and bump a watermark; the worker drains
  only when quiet ≥ `DEBOUNCE_WINDOW`, dedups by `id_event`, and recomputes each affected event **once**
  against the fully-corrected roster.
- **Convergent (fixpoint).** `Commit` declares `effects: live` (not `master_data`), so a recompute never
  re-fires the trigger; a change-gated trigger + idempotent recompute ⇒ the loop settles.
- **Source retention (BR-13).** `ParseSource` persists `source_artifact_path` so a dead-URL event can be
  *re-ingested* (a fresh-ingest flow with `source=retained`) — this is distinct from recompute, which
  never touches source.

## Alternatives considered

- **Tournament-granular recompute.** Rejected: cannot absorb a cross-bracket relocation — the destination
  bracket has no stored copy of the moving result.
- **Full re-ingest on every edit.** Rejected: needless source fetch + re-match; recompute works from
  durable FK-linked rows (ADR-003) and is cheaper and deterministic.
- **Synchronous recompute on every edit (no debounce).** Rejected: a `DEDUP_SWEEP` touching many fencers
  would re-score the same event dozens of times; debounce coalesces to one rerun per event.
- **LISTEN/NOTIFY daemon vs pg_cron drain.** pg_cron recommended first (simpler, reuses ADR-041 dispatch);
  LISTEN/NOTIFY is a latency knob (design §11).

## Consequences

- Corrections heal the ranking with **no operator action**; `DEDUP_SWEEP` (ADR-071) + recompute is a
  closed, convergent loop.
- New DB objects: `tbl_recompute_queue`, `trg_fencer_change_enqueue`, `fn_enqueue_affected_events`, and a
  debounced `python/pipeline/recompute/worker.py`.
- `ValidateCounts` on recompute is **no-halt** (ADR-074): a relocation that drops a bracket below min
  auto-drops it and the heal still completes — a correction is never blockable.
- **Scheduler realization (Step C, 2026-06-16).** The drain runs as a **GitHub Actions cron**
  (`recompute-drain.yml`, every 15 min against CERT, `python -m python.pipeline.recompute.worker
  --drain`) — the repo's established scheduler pattern (cf. `evf-sync.yml`) — rather than the
  pg_cron→Edge-Function sketch above. This drops the pg_cron / edge-runtime dependency (neither is
  enabled on LOCAL); the worker's 120 s `DEBOUNCE_WINDOW` does the coalescing the cron cadence does not.
  LOCAL stays manual. pg_cron / LISTEN-NOTIFY remain available as a later latency knob (design §11).
- **RECOMPUTE write-back partition key (Step C).** `Commit` re-persists by **(weapon, gender,
  governed-V-cat)**, not V-cat alone — an event spans many weapon/gender brackets — and **clears** a
  bracket a relocation empties. The recompute reader (`fetch_event_results`) reads the V-cat / weapon /
  gender off `tbl_tournament` (where they live), not `tbl_result`.

## Tests (implemented — design §10, RED first)

trigger fires only on real change + enqueues the correct events (pgTAP); debounce / claim / coalesce;
recompute-twice == once (idempotence); a boundary-crossing BY change re-partitions to the correct bracket;
recompute-to-quiescence.

## Amendment (2026-06-26) — deterministic CLAIMED recovery (no time heuristic)

The `PENDING → CLAIMED → DONE` lifecycle had no recovery for a worker killed **mid-drain**:
`claim_recompute_batch` only looked at PENDING, so rows already flipped to CLAIMED were
stranded forever (invisible to the next run and the cron). This bit live — a drain killed
during the SAMECKA-NACZYŃSKA repair left 39 rows stuck CLAIMED.

A first fix added a 10-minute `STALE_CLAIM_SECONDS` timeout; it was rejected as a fragile
heuristic (a legitimate recompute running longer would be double-claimed) and an unwanted
permanent "guess whether the worker died" mechanism.

**Decision (deterministic):** CERT drains are **serialized** — the `recompute-drain`
workflow's `cert-recompute` concurrency group (`cancel-in-progress: false`) plus the
worker's 120s debounce mean **one drain at a time**. Under that single-writer model, any
row still CLAIMED when a new drain *starts* is provably an orphan from a worker that died
mid-run — no live worker owns it. So `claim_recompute_batch` now claims **every not-DONE
row (PENDING AND CLAIMED)** in one CLAIMED flip — deterministic crash recovery, no clock.
Claiming straight to CLAIMED (never resetting to PENDING) keeps the one-PENDING-per-event
partial unique index safe even when a fresh PENDING coexists with an orphaned CLAIMED for
the same event; recompute is idempotent, so the queue converges to DONE.

Verified live: re-draining CERT reclaimed the 39 stranded rows (20 distinct events
recomputed) → queue all DONE. Test: `python/tests/test_db_connector.py`
(`test_claim_recompute_batch_reclaims_orphaned_claimed`).

## Amendment (2026-07-14) — extend the scheduled drain to PROD

**Context.** Every prior drain of this loop ran against CERT only (Step C, 2026-06-16); PROD
carried the trigger and the queue table (same schema, same migrations) but nothing ever
invoked the worker there — `recompute-drain.yml`'s own header says so: "CERT only. LOCAL
stays manual." That gap was survivable while master-data corrections originated on CERT and
reached PROD only through the normal event/results promotion path (environments doc,
promotion-contracts table — no "fencer master data" row). The organizer master-list birth-year
reconciliation (`doc/plans/fencer-birth-year-master-list-2026-07.html`) changes that: it writes
`int_birth_year` corrections directly to `tbl_fencer` on LOCAL, CERT, **and** PROD in one
migration, per the organizer's explicit ask, rather than staging the correction on CERT and
waiting for a later promotion cycle to carry it over. One correction in that batch
(SAMECKA-NACZYŃSKA Martyna, BY 1986→1985) genuinely re-brackets a past season
(SPWS-2024-2025, V0→V1) — a real `RECOMPUTE_DOMESTIC` case, not a formality — so a PROD queue
entry that never drains is no longer a theoretical gap; see the investigation record,
[`doc/audits/prod-recompute-drain-gap-2026-07-14.html`](../audits/prod-recompute-drain-gap-2026-07-14.html).

**Decision.** Add `recompute-drain-prod.yml`, structurally identical to `recompute-drain.yml`
(same 15-minute cron, same `--drain` worker invocation, same manual-dispatch `debounce` input,
same Telegram-on-failure step) but pointed at `secrets.SUPABASE_PROD_URL` /
`secrets.SUPABASE_PROD_SERVICE_ROLE_KEY` (both already-provisioned secrets — no new credential).
CERT's dedicated job, cadence and concurrency group are untouched.

- **Concurrency group is `prod-write`, not a new `prod-recompute` group.** CERT's job owns its
  own `cert-recompute` group because nothing else writes to CERT on a schedule that would
  collide with it. PROD is different: `promote-season.yml`, `evf-sync.yml` and `promote.yml`
  already share one group, `prod-write`, precisely so season/calendar/event-result promotion
  never runs concurrently with itself. The recompute drain is one more PROD writer and joins
  the same group — a dedicated group would let a recompute run mid-write during a season or
  results promotion touching the same rows, which `prod-write` exists to prevent.
- **No new escalation path needed.** A below-minimum-bracket auto-drop during recompute
  (ADR-074, no-halt) already surfaces via the `POST_COMMIT` reactor's `ON_LOSS` Telegram
  escalation whenever `RECOMPUTE_DOMESTIC` reaches `Commit` — this fires identically regardless
  of which environment's database the flow ran against, so PROD gets the same "a bracket was
  dropped" alert CERT already gets, with no additional code.
- **Same cadence, same debounce.** 15-minute cron, worker's existing 120s `DEBOUNCE_WINDOW` —
  consistent with CERT rather than inventing a different rhythm for PROD.

**Alternatives considered.**
- **Hold PROD's queue undrained, rely on a human to notice.** Rejected: defeats the entire
  point of "self-healing" for the one environment operators and the public actually see;
  already-known to bite (this exact batch has a real re-bracket, not a hypothetical one).
- **A dedicated `prod-recompute` concurrency group, mirroring CERT's `cert-recompute`.**
  Rejected: PROD already has a shared-writer serialization point (`prod-write`); a second,
  independent group would not actually prevent a recompute from racing a live promotion job,
  since two different concurrency groups run concurrently with each other by definition.
- **Fold PROD's drain into the existing `recompute-drain.yml` as a second job in the same
  file.** Considered for brevity; rejected in favor of a separate file to keep one
  workflow = one concurrency domain = one catalog row, matching how `promote.yml` /
  `promote-season.yml` / `evf-sync.yml` are already split rather than combined.

**Consequences.**
- PROD is now a second automated drain target; LOCAL remains manual, unchanged.
- New workflow `recompute-drain-prod.yml`, cataloged in
  [workflow catalog](../handbook/reference/workflow-catalog.html) and
  [operator runbooks](../handbook/operations/operator-runbooks.html).
- No new secrets, no schema change, no new pgTAP surface — this amendment is entirely a
  scheduling/operational change reusing existing, already-tested mechanics.
- Direct-to-PROD master-data edits (rather than CERT-then-promote) are now operationally
  supported by the self-heal loop, not just schema-permitted — worth naming so future sessions
  don't assume the CERT-centric framing in the original 2026-06-14 Decision is still the whole
  story.

## Amendment (2026-10-01) — a recompute keeps an international result where it is stored ([ADR-105](105-international-results-keep-source-bracket.md))

The Decision's "re-partitions results by derived V-cat … recounts" holds for domestic events only. An international result (PEW, MEW, MSW, PSW) stays in the tournament it is stored in, with its stored N and place, and is only re-scored:

- the stored tournament is the source bracket the fencer fenced, and a corrected birth year does not change which bracket that was;
- one tournament holds one source bracket's N, so a moved place would be compared with the wrong N;
- the recompute writes the stored bracket's category as `enum_source_age_category`, so `fn_assert_result_vcat` trusts the bracket ([ADR-056](056-vcat-from-birthyear.md) revision) instead of rejecting the write and halting the drain.

`LoadCommitted` carries the stored category (`StageMatchResult.stored_vcat`). `Commit._plan_source_recompute` refuses a tournament whose rows do not share one stored N. Tests INTL.RECOMP.01–04 (`python/tests/test_international_field.py`). Before this, every drain on CERT and PROD renumbered international brackets and recounted them to the Polish head-count.

## Amendment (2026-10-01) — a recompute writes each result's stored provenance back verbatim

"No source fetch, no re-match" now holds for the row's identity provenance too. `RECOMPUTE_DOMESTIC` deletes and re-inserts each result through `fn_ingest_tournament_results`. It used to rebuild the row from the fencer id alone, so every recompute:

- stored the fencer id as `txt_scraped_name`;
- reset `enum_match_method` to `AUTO_MATCH`;
- set `num_match_confidence` to 100.

On 2026-10-01, 2,610 of 2,811 CERT results and 2,661 of 2,811 PROD results carried their own fencer id as their scraped name. Neither environment holds a single `USER_CONFIRMED` or `AUTO_CREATED` result.

**Decision.** The recompute writes back the stored provenance verbatim, NULLs included. It sends no match status, so a match candidate's status follows the stored method:

- `fetch_event_results` reads `txt_scraped_name`, `num_match_confidence` and `enum_match_method`;
- `LoadCommitted` carries them (`stored_scraped_name`, `stored_confidence`, `stored_match_method`);
- `Commit._recompute_row` writes them.

Migration `20261001000003_recompute_keeps_provenance.sql` makes the RPC keep what it is handed:

- an explicit `"num_confidence": null` stays NULL, while an absent key still means 100;
- a row without a scraped name gets no `tbl_match_candidate` row, because its name is NOT NULL.

**What was lost.** No score, place or identity link: `id_fencer` was never touched. Lost are the scraped names and the record of manual confirmations. The admin Identity Manager shows numbers where names belong. The originals exist only in the sources, so they return only when an event is re-ingested. Alias write-back is unaffected, because it reads drafts at sign-off.

**Tests.** pytest RECOMP.PROV.01–05 (`python/tests/test_recompute_provenance.py`). pgTAP RECOMP.PROV.RPC.01–05 (`supabase/tests/87_recompute_provenance.sql`). N9.6 (`python/tests/test_recompute_persist.py`) had pinned the old shape and is amended.

## Amendment (2026-10-03) — the CERT drain joins `cert-write` (ADR-108)

[ADR-108](108-promote-replays-verified-cert-ingestion.md) §9 adds two CERT writers that must not interleave with a recompute: the master-data refresh from PROD, and the CERT ingestion.

- The refresh drains CERT's queue to empty before any ingestion starts. A recompute running during the ingestion would leave CERT's committed result mixing two states, and the promote gate compares exactly that result.
- So `recompute-drain.yml` leaves its own `cert-recompute` group and joins **`cert-write`** with the refresh and `ingest-event.yml` target `cert`. This is the reasoning this ADR's PROD amendment applied to `prod-write`: one shared group per environment's writers.
- PROD's drain stays in `prod-write`, which the daily close (`event-close.yml`) also joins.
- Promote waits for the PROD drain after its apply and compares the affected events with CERT's.

Implemented 2026-10-03 (ADR-108 build step 12): `recompute-drain.yml` and `ingest-event.yml` are in `cert-write`. Because promote holds `prod-write`, it drains PROD's queue itself with the same worker after its apply rather than wait for the drain workflow queued behind it.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3) — the CERT drain runs inside the ingest job

The CERT ingest now ends with its own drain, as promote does on PROD. After the apply has committed and the run has closed, the job drains CERT's recompute queue to empty with the same worker (`drain_recompute_queue`, at most `MAX_DRAIN_ROUNDS` rounds), and only then runs the gate, which compares exactly that state. The ingest holds `cert-write`, so it does not wait for `recompute-drain.yml`, which stays in `cert-write` for queue items any other writer leaves. Tests: CERTAPPLY.05.

## Amendment (2026-11-01, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §4) — the drains of a sync cycle

A cycle of the results sync drains CERT's queue inside its ingest job, as §3's amendment placed it, and PROD's inside the called promote. A quiet cycle writes nothing, so it queues nothing.


## Amendment (2026-11-22, FR-172) — a nationality change queues no recompute

Plan `doc/plans/roster-nationality-from-evf-2026-11-22.html` (rev 3, N8 A, signed by the user in chat on 2026-11-22). It supersedes the Decision's „BY / merge / **nationality**” for the column trigger: `fn_fencer_change_enqueue` queues a fencer's events on a birth-year change only.

**Why.** Nothing that scores, places or ranks reads `tbl_fencer.txt_nationality`; its readers are Stage 0's name match, promote's identity copy and the EVF parity check. A recompute scores every result of an event again with the scoring code as it stands today, whatever its season (`plugins/recompute.py`), so the 25 nationality changes of FR-172 would have rescored 51 events of closed seasons on PROD (2023/24: 16, 2024/25: 16, 2025/26: 19) and 3 of 2026/27, to no purpose. A locked season's scores change only through the privileged, audited revision ([ADR-097](097-scoring-governance-lock-and-privileged-revision.md)).

**What stays.** A birth-year change and a merge still queue (they move results between categories). Test 44.8 is amended: a nationality change queues nothing (RNAT.08, migration `20261122000002_roster_nationality_from_evf.sql`).

## Amendment (2026-12-02, FR-183) — a recompute names each result that it files under another V-cat, and checks the places

Plan `doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html` (rev 3, release 1, signed by the user in chat on 2026-12-02). The text is [ADR-123](123-results-keep-source-place.md) §2 and §3.

**Why.** The recompute files each result under the V-cat of the governed birth year and renumbers each category from the stored places. On 2026-07-14 and on 2026-11-22 it moved results to another V-cat, and nobody saw it. Two tournaments held a repeated place until 2026-12-02.

**What changes.**

1. `Commit._commit_recompute` lists each result whose stored V-cat differs from the V-cat of its governed birth year. `_default_run_recompute` sends one Telegram message for each SPWS event: the fencer id, the place and both tournament codes, with a maximum of 15 lines. The job log holds counts only, because the repository and its logs are public.
2. After a recompute of classic brackets (`PER_CATEGORY_RENUMBER`), `_check_places` reports each gap in the places and each repeated place that the tournament did not have before. It skips joined brackets (ADR-104 §3) and international brackets (ADR-105).
3. Neither report raises, blocks a write or changes a place (the rule of 2026-11-29). Tests: RORD.03, RORD.07, RORD.08 (`python/tests/test_recompute_moves_and_places.py`).

**What stays.** The queue, the debounce and the drain are unchanged. The recompute still renumbers from the stored places until release 2 of ADR-123 stores the source place.

## Amendment (2026-12-17) — a recompute keeps each result of a PZSz senior event in its tournament

**Source:** the incident of 2026-12-17 and its report `doc/plans/recompute-keeps-pzsz-senior-results-fix-report-2026-12-17.html`. The user ordered the fix in chat on 2026-12-17 ("create a fix for this. NOW", "TDD!") and signed this amendment in chat on 2026-12-18 ("Sign, release now").

**What occurred.** On 2026-12-17 five birth years were saved on CERT and on PROD. The trigger put each event of the five fencers on the queue. One of them has a result at the senior event `PPS2e-2026-2027`. The drain ran `RECOMPUTE_DOMESTIC` for that event too.

The write step filed each result under the age category of the fencer, as for a PPW event. It made five tournaments (V0, V1, V2), moved the nine results out of the two SENIOR tournaments and gave them the places 1 to N. CERT had that state from 17:31 UTC and PROD from 19:29 UTC. Both were set back from the audit log at 21:38 UTC.

**The cause.** The choice of the module knew two kinds of tournament types: international, and each other type. The types PPS and MPS of the roster route (PZSz) were in the second kind, with PPW and MPW.

**The rule now.**

1. Only a domestic type (PPW, MPW) is filed by age category in a recompute.
2. A result of a roster type (PPS, MPS) stays in its SENIOR tournament. Its place and N stay as stored. This is the rule of an international result ([ADR-105](105-international-results-keep-source-bracket.md)).
3. The recompute writes the age category of the fencer on the row (`enum_source_age_category`). It reads the birth year, as the ingest of a PZSz senior event does ([ADR-100](100-pzsz-senior-result-ingestion.md)). So a new birth year changes that category and the score, and nothing else.
4. The joined module never files a roster type.

**Code.** `roster_types()` is in `python/pipeline/organizers.py`. `ROSTER_TYPES`, `SOURCE_FIELD_TYPES` and `module_for` are in `python/pipeline/joined_brackets/__init__.py`. `Commit._commit_recompute` is in `python/pipeline/plugins/ingest.py`. Tests: RSEN.01 to RSEN.06 (`python/tests/test_recompute_keeps_senior_results.py`). RSEN.03 reads the organizer registry, so a new organizer cannot get the category module with no decision.

**Proof on LOCAL.** A birth-year save of a fencer with a result at `PPS2e-2026-2027` put 22 events on the queue. The drain recomputed the 22 events. The 6 senior tournaments and their 17 results were the same before and after.

**Release.** The fix is released to CERT and PROD on 2026-12-18 (main 70584f1a, CI run 50234514022, Release run 50234871860). After the release a query on CERT and on PROD showed 6 PZSz tournaments, each SENIOR, with 17 results, and an empty queue.

**Open.** A guard of the database that refuses an age category in a tournament of the type PPS or MPS. The user chose it on 2026-12-18 (D2 = A of the report) and signed its plan `doc/plans/pzsz-tournament-senior-only-guard-plan-2026-12-18.html` on the same day. The guard is the amendment of 2026-12-18 of [ADR-100](100-pzsz-senior-result-ingestion.md). It is built and not released yet.
