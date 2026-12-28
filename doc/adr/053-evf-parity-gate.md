# ADR-053: EVF backup-source + parity gate + EVF_PUBLISHED promotion lifecycle

**Status:** Accepted (amended 2026-10-25 — the daily sweep and the review's post-commit gate are read-only parity checks: they report and promote and annotate nothing; see the amendment. Amended 2026-12-27: the daily check stops for a settled event)
**Date:** 2026-05-02
**Relates to:** ADR-028 (EVF calendar/results import — amended), ADR-038 (EVF intake POL-only — affirmed and clarified), ADR-050 (unified ingestion pipeline — complemented), ADR-052 (URL→data validation — runs at Stage 7, complementary)

## Context

The scoring engine implements EVF's algorithm and is battle-proven across years of operation — engine output for EVF-organized events agrees with EVF's published rankings within rounding. Two structurally different cross-check situations exist:

- **SPWS-organized events.** No external authority exists. Engine output is the only output. Errors can only be caught by user observation.
- **EVF-organized events.** EVF publishes authoritative results via the EVF API. Engine output is verifiable against EVF's numbers.
- **FIE-organized events.** International events; no FIE-side API equivalent. Engine output is final, like SPWS.

For EVF events specifically, the temporal availability of authoritative data matters: in the days/weeks immediately following a tournament, only vendor systems (FTL/Engarde/Ophardt/etc.) have results; the EVF API has nothing. Once EVF publishes, EVF data becomes authoritative — at which point we want **100% alignment** between our DB and EVF's published numbers, not just engine-computed equivalence.

The architectural decision required is: how does an event transition from "engine-computed (provisional)" to "EVF-aligned (authoritative)" once EVF publishes, and how do we verify that transition is safe.

## Decision

Two orthogonal axes track an event's data state:

- **`tbl_event.enum_status`** — operational state. Existing axis. `CREATED → PLANNED → IN_PROGRESS → SCORED → COMPLETED`. At commit, every event regardless of organizer transitions to `COMPLETED`.
- **`tbl_event.txt_source_status` (NEW)** — data-provenance state. Two values:
  - `ENGINE_COMPUTED` — points in `tbl_result` are output of our scoring engine.
  - `EVF_PUBLISHED` — points have been overwritten with EVF's authoritative published numbers.

### Status × organizer invariant (enforced at DB level)

| Organizer | Allowed `txt_source_status` values |
|---|---|
| `SPWS` | `{ENGINE_COMPUTED}` only |
| `FIE` | `{ENGINE_COMPUTED}` only |
| `EVF` | `{ENGINE_COMPUTED, EVF_PUBLISHED}` |

Enforced via CHECK constraint on `tbl_event` referencing `txt_organizer`. Violations are write-time errors, not test-time discoveries.

### Parity gate

EVF-organized events get a parity check **automatically** post-commit. Two trigger paths:

1. **In-pipeline (synchronous):** if EVF API has data at commit time, parity runs in the same pipeline pass. Single combined Telegram notification.
2. **Cron sweep (asynchronous):** daily cron `python -m pipeline.evf_parity_sweep` walks `tbl_event` rows where `txt_organizer = 'EVF' AND txt_source_status = 'ENGINE_COMPUTED'`, probes EVF API per event, runs parity for those with fresh data.

Three sub-checks per event:

1. **POL count** — `count(tbl_result rows for event)` equals POL-fencer count from EVF API per-category page.
2. **Placements** — for each POL fencer, `tbl_result.int_place` equals EVF API's `Pos` for that fencer (absolute position in field, foreigners ahead included as gaps in our place sequence).
3. **Score within ±0.5** — for each POL fencer, `tbl_result.num_final_score` (engine output) is within ±0.5 of EVF API's `Points` for that fencer.

Tolerance ±0.5 = the half-point of displayable scoring precision; covers float-arithmetic differences between our engine and EVF's. **Exact equality is not required** because both engines may round differently in their final output.

### On parity PASS — auto-promotion

No operator confirmation. Pipeline performs:

1. UPDATE each `tbl_result.num_final_score` to EVF API's `Points` value verbatim (also `num_place_pts` / `num_de_bonus` / `num_podium_bonus` if EVF exposes them).
2. UPDATE `tbl_event.txt_source_status = 'EVF_PUBLISHED'`.
3. Audit log row recording the engine-vs-EVF deltas.
4. Telegram notification: `✅ {event_code} promoted to EVF_PUBLISHED`.

Engine output is not preserved. The audit log captures the diff. If a future investigation needs the engine's pre-promotion values, they're recoverable from the audit log.

### On parity FAIL

No state mutation beyond annotation:

1. SET `tbl_event.txt_parity_notes` with a structured failure summary (which sub-check, which fencers, deltas).
2. `txt_source_status` stays `ENGINE_COMPUTED`.
3. Telegram notification: `🚨 {event_code} parity FAIL` with all failing fencers listed.
4. Operator investigates via review CLI; can re-ingest from a different source, edit the override YAML, fix data, then retry parity.

### EVF API empty for an event

Some EVF events have no API data available — older events, events EVF never imported, technical issues. Cron behavior:

- For 30 days post-commit: cron retries parity check daily.
- Day 31: SET `tbl_event.txt_parity_notes = 'EVF API empty after 30 days; presumed unavailable'`. Cron stops retrying for that event. Telegram notification: `ℹ️ {event_code} — EVF API empty after 30 days`.
- Operator can manually re-trigger parity check if data later appears (review CLI action).

### Operator-initiated parity check

Review CLI gets a new action `[parity]` allowing operator to force a parity check on demand for any EVF event in `ENGINE_COMPUTED` state. Useful during Phase 5 rebuild walk where operator wants immediate verification rather than waiting for cron.

## Alternatives considered

### Alt 1 — EVF API as the canonical source for EVF events; vendor URL fallback only

Rejected. Vendor URLs carry richer roster information (clubs, given-name spelling) and are the live record of the day-of-event. EVF API is a downstream copy, sometimes incomplete for older events. Forcing EVF API as canonical loses vendor data and breaks the cross-source verification model.

### Alt 2 — Vendor URL canonical; EVF API for parity only (never the source)

Rejected as too rigid. Some events have clean EVF API data and vendor URLs that have rotted (404, paywalled, restructured). Operator must be allowed to choose EVF API as source when needed; the parity gate then becomes a self-check (still useful for catching engine drift).

### Alt 3 — Operator chooses source per event; auto-parity gate post-commit regardless

**Selected.** The review CLI's `[1]/[2]/[3]/[4]/[5]` source menu (already shipped in Phase 3) preserves operator flexibility. Parity gate fires automatically for EVF events post-commit; its meaning depends on which source was used, but the gate logic is uniform.

### Alt 4 — Operator-confirmed promotion (manual click after parity pass)

Rejected. Parity passing within ±0.5 is itself the verification; requiring an additional human click is theatre. Audit log + Telegram give visibility without requiring operator action.

### Alt 5 — Single-axis status enum encoding both operational and provenance state

Rejected. Mixing `enum_status` (operational lifecycle) with parity outcome creates "what does SCORED mean again" ambiguity six months out. Two orthogonal axes with clean per-axis semantics is sustainable.

### Alt 6 — Score-parity as exact equality rather than ±0.5

Rejected. Engine and EVF arithmetic may differ in last-decimal rounding. Exact equality would false-fail on rounding alone. ±0.5 is well below the displayable half-point and far below any score difference that would matter for ranking.

## Consequences

### Schema changes

New migration `2026MMDD_evf_parity_lifecycle.sql`:

- Add `tbl_event.txt_source_status` column. Default `'ENGINE_COMPUTED'`. NOT NULL.
- Add `tbl_event.txt_parity_notes` column. Nullable text.
- CHECK constraint:
  ```sql
  CHECK (
    (txt_organizer IN ('SPWS','FIE') AND txt_source_status = 'ENGINE_COMPUTED')
    OR (txt_organizer = 'EVF' AND txt_source_status IN ('ENGINE_COMPUTED','EVF_PUBLISHED'))
  )
  ```
- Backfill: existing rows get `txt_source_status = 'ENGINE_COMPUTED'`. EVF events promoted to `EVF_PUBLISHED` only when re-ingested via Phase 5 rebuild walk + parity-pass.

### New Python modules

- `python/pipeline/evf_parity.py` — parity-gate logic. Three sub-checks, returns `ParityResult`.
- `python/pipeline/evf_parity_sweep.py` — cron entry point. Walks pending events, runs parity per event.

### Existing code touched

- `python/pipeline/orchestrator.py` — post-commit hook calls `evf_parity` synchronously when source is EVF API or vendor URL with EVF event organizer.
- `python/pipeline/notifications.py` — three new message templates: parity-pass, parity-fail, EVF-empty.
- `python/pipeline/review_cli.py` — new `[parity]` action.

### Cron registration

Daily run via GitHub Actions workflow (or internal scheduler if one exists). Workflow file: `.github/workflows/evf_parity_sweep.yml`. Runs `python -m pipeline.evf_parity_sweep` at 04:00 UTC.

### Test coverage

- pgTAP — parity PASS path (promotes), parity FAIL path (annotates), CHECK constraint rejects invalid status×organizer combinations.
- pytest — `evf_parity` unit tests with mocked EVF API (3 sub-checks individually + integration), `evf_parity_sweep` cron logic with mocked DB.
- vitest — UI changes are minimal; existing event-row display surfaces `txt_source_status` and `txt_parity_notes` (added to `EventManager.svelte` or equivalent).

### Notifications

Telegram notifications fire on every state transition:
- 📨 Routine commit (every event)
- ✅ Promotion to `EVF_PUBLISHED` (parity pass)
- 🚨 Parity FAIL (with all failing fencers listed)
- ℹ️ EVF API empty after 30 days
- 📊 Daily cron sweep summary

Single channel, English, plain text with emoji severity prefix, within-event batching (commit + parity in same pipeline run = one message).

### Audit trail

Every promotion, FAIL annotation, and EVF-empty annotation produces an audit log row in the existing audit table. Schema TBD if a new column is needed; otherwise existing audit infrastructure suffices.

## Out of scope

- **FIE parity gate.** No FIE API exists; FIE events stay `ENGINE_COMPUTED` permanently. No automatic verification possible.
- **Manual force-promotion to `EVF_PUBLISHED`.** Operators with DB access can update the column directly with audit; no UI affordance for this. By design — parity should be the only path.
- **Bulk parity sweep across multiple events in one operation.** Cron is per-event, daily. No "run parity on all events now" RPC; if needed later, can be added.
- **Re-running parity after the 30-day annotation.** Operator must explicitly trigger via review CLI `[parity]` action; no auto-retry.
- **Carrying engine-computed values forward after EVF promotion.** Engine output is replaced by EVF values verbatim. Audit log preserves the deltas for forensic recovery.

## Amendment (2026-10-25) — the daily sweep is a read-only parity check

The sweep's fetch read each event's `url_event`, the organiser's page, as EVF results JSON. The parse failed, the fetch returned no rows, and nothing was ever compared: every run sampled from 1 August to 24 October 2026 came back empty and promoted nothing. Making it promote as designed would overwrite PROD scores outside promote, against [ADR-113](113-ingest-and-promote-carry-every-organizer.md) §8 (no other writer of results), and promote would then refuse that event. An EVF event is scored by EVF's rules ([ADR-066](066-min-participants-ingestion-gate.md) amendment of 2026-10-02), so a PROD result carries EVF's N and points when PROD holds what EVF published; a difference is a finding to correct through ingest and promote, not a value to overwrite. The user answered P5 on the W2 sign-off sheet (`doc/plans/github-actions-w2-sign-off-2026-10-25.html`) with A on 25 October 2026.

- **What it reads.** The events are selected as before (`fn_evf_events_pending_parity`: EVF events at `ENGINE_COMPUTED` that ended within `max_age_days` or are still to come). PROD's results come through `compare_evf_points.read_committed`: weapon, gender, category, N, place, surname and points per result. EVF's come through its results API with `EvfApiClient`, the client `evf-sync` reads with: `discover_season_events` lists the EVF events once per run, and each of our events is paired with the EVF event dated from three days before its start to three days after its end; when two or more fit, the ones sharing a weapon with the results PROD holds are kept (see the pairing bullet below). The reader is `compare_evf_points.read_evf` and not `scrape_event_results`, because it also carries each competition's field size, which `scrape_event_results` drops.
- **What it compares.** `compare_with_evf` (EVF.PTS.01): each PROD result against EVF's row of the same weapon, gender, category, place and surname, Polish letters folded; N equal, points within 0.01. A Polish result EVF lists that PROD does not hold is not reported: the identity intake ([ADR-106](106-international-intake-by-identity-nationality-per-season.md)) decides whom PROD holds.
- **What it reports.** One Telegram message per event with a difference, naming each one; one summary per run: the events looked at, matching, differing, with nothing from EVF yet, without results on PROD, differing only because EVF counts a fencer it lists without a place, not paired (two EVF events in reach that share its weapons) and unread. An event `evf_empty_stop_days` after its end with nothing from EVF is named in the summary.
- **What it writes.** Nothing: no promotion to `EVF_PUBLISHED`, no `txt_parity_notes`, no audit row. The database functions for those writes stay; the sweep no longer calls them. An EVF event's `txt_source_status` therefore stays `ENGINE_COMPUTED`.
- **Lane and colour.** It stays in `prod-write`, so it never reads PROD while a promote or the PROD drain is part-way through. A run is red only when a read fails.
- **Superseded here:** for the daily sweep, the promotion on PASS, the annotation on FAIL, the 30-day EVF-empty annotation and their audit rows. [ADR-060](060-evf-parity-delta-md.md)'s delta report, proposed for the sweep, was never built; the check reports on Telegram only.
- **The review's post-commit gate reports too** (R1 A on `doc/plans/w2-follow-up-2026-10-25.html`, the same day). When an operator commits an event read from EVF's API in `review_cli`, `commit_lifecycle.run_post_commit_hooks` still runs `check_parity` and reports the outcome on Telegram and in the review, but overwrites no score, sets no `EVF_PUBLISHED` and writes no `txt_parity_notes`. The batch ingest never reaches that path. Nothing sets `EVF_PUBLISHED` any more; the value and its database functions stay. Tests: pytest REVCHK.01–04 (`test_commit_lifecycle.py`, `test_notifications.py`) replace P4.CL.3–4.
- **Pairing by dates and weapons; EVF's fencers without a place** (P7 A on `doc/plans/evf-closed-events-differences-2026-10-25.html`, the same day). A read of every closed EVF event against EVF found three ways the first pairing reported a false difference. EVF dates a championship by its last day: Plovdiv 2025 (28 May–1 Jun) is EVF event 67, dated 1 June, four days after our start, and all 48 results match once paired. EVF held an épée and a sabre event on 6 April 2024 (62 and 63); the start date alone cannot tell PEW13e from PEW14s. And EVF lists a fencer who did not finish at place 9999 and counts him in N (Dublin 2026, RUSEV; Criterium 2026, FOUILLARD), where N counts placed fencers only ([ADR-105](105-international-results-keep-source-bracket.md); the rule of 2 October 2026), so the points differ by EVF's count alone; at the Criterium that one fencer makes EVF's table 64, worth a 10-point round to every loser in the 32. The check now pairs an event with the EVF event dated from three days before its start to three days after its end and, when two or more fit, keeps those sharing a weapon with the results PROD holds; still two or more are named and not compared. In a bracket where EVF lists a fencer without a place, EVF's N becomes its number of placed fencers; a result whose N then agrees and whose points still differ is named in the summary as EVF's count (`differ only because EVF counts an unplaced fencer`), not as a difference of ours. A fencer the organiser prints without a place and EVF places (4fence, decision W A of 2 October 2026) still shows as a difference: the check reads EVF only.
- **Tests.** pytest EVFCHK.01–07 (`python/tests/test_evf_parity_sweep.py`) replace P4.SW.1–6; EVFCHK.07 also covers `read_committed` for an event that has no tournament yet. EVFCHK.08–10 pin the pairing by dates and by weapon and EVF's fencers without a place.

## Amendment (2026-12-17, by ADR-130) — the daily check compares in two directions

**Source:** [ADR-130](130-ingest-content-validation.md). The user signed plan `doc/plans/ingest-content-validation-plan-2026-12-16.html` rev 2 in chat on 2026-12-16 ("Sign as recommended") and the text of ADR-130 in chat on 2026-12-17 ("Sign ADR-130").

- **Superseded.** One sentence of the amendment of 2026-10-25: "A Polish result EVF lists that PROD does not hold is not reported". Its reason was that the identity intake decides whom PROD holds. Since [ADR-129](129-pol-result-gets-fencer-entry.md), each row printed POL gets a fencer and a result, so such a row is a lost result. At Łomianki the check was silent about 14 EVF competitions and 54 EVF rows with the country POL.
- **The second direction.** The check also reports each EVF competition of the event that has no tournament on PROD with the same N. It also reports each EVF row with the country POL that has no result on PROD.
- **Unchanged.** The first direction, the pairing by dates and weapons, and the rule for a fencer that EVF lists without a place. The check sends one Telegram message for an event with a difference, and it writes nothing. A run is red only when a read fails.

The rule is in [ADR-130](130-ingest-content-validation.md) §9. Tests: EVFCHK.12 to EVFCHK.18 (`python/tests/test_evf_parity_sweep.py`).

A reading of the build, signed by the user on 2026-12-17 (ADR-130, reading R5, "Sign, G1 = B"): the check reports an EVF competition only when it has a row printed POL. The reason is that the ingest stores no source bracket without a fencer of ours. An event that is over and has no result on PROD is compared too.

## Amendment (2026-12-27) — the daily check stops for a settled event

**Source:** the user signed plan `doc/plans/evf-parity-check-stops-for-settled-events-plan-2026-12-27.html` in chat on 2026-12-27 ("Sign, with R24, R25 and R26 as proposed"), after three plan reviews.

**Context.** The daily check had no memory. It compared each event with results on each day for 60 days, and it reported a known difference on each day. At Łomianki, 13 results of category V0 were such a difference, because EVF has no category V0. A request to EVF on each day also gave a red run when EVF blocked the runner.

**Decision.**

![Decision diagram: when the EVF parity check compares an event, when it stops, and when it tells the admin](../assets/diagrams/evf-parity-check-decision.svg)

- **Memory.** The check keeps one check record file for each event, `doc/staging/evf-parity/<season code>/<event code>.json`. The record holds an outcome (`not_compared`, `matched`, `differs`, `accepted`) and a fingerprint of the PROD results that the check compared.
- **Settled event.** An event is settled when its outcome is `matched` or `accepted` and PROD holds the results of the record. The check does not compare a settled event.
- **Acceptance.** The admin accepts the differences of one message with the Telegram reply `accept`. The fingerprint in the message makes sure that an old message never accepts a new difference. The reply `reopen` starts a new comparison.
- **Scope.** An event is in scope for 21 days after its end. New results on PROD and `reopen` give 21 more days.
- **Sequence.** The record files go to `main` first, then the messages go out.
- **Blocked run.** The first run that EVF blocks is green. A second blocked run in a row is red.
- **Season.** The check deletes the record files of a season when a different season is active and no event of the old season is in scope.
- **Unchanged.** The check writes nothing on PROD. The pairing and the two directions of the comparison stay.

**Superseded here.** Four rules of the amendment of 2026-10-25 end for the daily workflow:

- the scope of `max_age_days` with future events included
- the daily summary
- the notice of `evf_empty_stop_days`
- the red run at the first block by EVF

A run of the program with no `--records` keeps the four rules.

**Alternatives.**

- The state in the database of PROD, with the old value `EVF_PUBLISHED`. Not chosen: the check becomes a writer on PROD and needs a migration.
- One GitHub issue for each difference. Not chosen: a public page cannot name a fencer.
- A rule for category V0 in the code. Not chosen: one acceptance has the same result with no second mechanism.

**Consequences.** A workflow that only read now pushes files to `main`, with `[skip ci]` and below `doc/`, so nothing deploys (ADR-094). The files are public and hold no name and no result. A correction that EVF makes after a match gets no new comparison without `reopen`.

How it works: [EVF parity check](../handbook/subsystems/evf_parity_sweep.html). Requirement FR-207. Tests: EVFCHK.19 to EVFCHK.61, GAS.REPLY.01 to GAS.REPLY.06.
