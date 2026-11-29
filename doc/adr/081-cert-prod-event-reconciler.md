# ADR-081: CERT→PROD Event Reconciler

**Status:** Accepted (2026-07-11, shipped to CERT+PROD)
**Date:** 2026-07-11
**Source:** CERT→PROD calendar promotion (spec §; migrations `20260711000001`, `20260711000002`). Supersedes the calendar-delta half of ADR-026; amends ADR-028, ADR-039 (rev 3), ADR-077.
**Amended by:** [ADR-117](117-results-links-admin-only.md) (§3: the mirror carries no results slot, in CREATE or UPDATE).
**Amended by:** [ADR-121](121-ftl-final-results-api-reader.md) (a renamed event takes its tournaments with it).

## Context

The CERT→PROD calendar-promotion path (`python/pipeline/promote.py::promote_calendar` →
`fn_import_evf_events`, the ADR-026 amendment) was written as an **EVF special-case**
and carried three coupled defects, all from the same assumption — "this path only ever
sees EVF":

1. **Hardcoded organizer.** The function ran `SELECT id_organizer ... WHERE txt_code = 'SPWS'`
   once and stamped it on every promoted event — never verified. Confirmed live: 7 Samorin
   rows on PROD mis-tagged SPWS instead of EVF.
2. **Insert-or-refresh only, no DELETE.** It could introduce divergence from CERT but never
   remove it. When CERT's own dedup bug (ADR-039 rev 2 / migration `20260710000001`) minted 7
   Samorin duplicates and they were promoted, then CERT was collapsed back to 1, the 6 dead
   PROD rows had **no route to removal** and needed manual surgery.
3. **`PEW/MEW` code-prefix filter.** The only *incremental* CERT→PROD event path excluded
   domestic PPW/MPW — a domestic event added after season go-live could never reach PROD.

A fourth, upstream defect fed the duplicates in: `fn_allocate_evf_event_code`'s
location-matching Steps A/B are gated `IF v_loc_key <> ''`, so a venue-less future event
(blank location) skipped both and Step C minted a fresh code on every scrape.

The root realization: **"one-time bulk event copy" (season skeleton, ADR-077) and
"incremental delta" (calendar promote) are the same operation at two points in time** — a
reconcile of PROD's event set to CERT's. Written as one reconciler, both the organizer bug
and the duplicate accumulation disappear, and the domestic gap closes.

## Decision

Replace `fn_import_evf_events` with **`fn_mirror_events_to_prod(p_creates, p_updates,
p_deletes JSONB)`** — a full **Create / Update / Delete reconciler** over the *whole*
active-season event set, keyed on `txt_code`. `promote_calendar` becomes the diff engine.

### 1. Organizer-agnostic, verified from source

`id_organizer` is never hardcoded. `promote_calendar` reads each CERT event's real organizer
**code** and resolves it to a PROD id **by `txt_code`** (via the shared `_prod_code_to_id`,
the same helper `promote_season.py` uses — raw ids diverge across environments). The SQL
`RAISE`s if a code doesn't resolve — **fail loud, never guess**. Same rule for `id_prior_event`.

### 2. Whole-set diff, no code filter

`_read_cert_promotable_events` reads **all** active-season events (no `PEW/MEW` filter), joins
`tbl_organizer` for the code. Diff by `txt_code`: CERT∖PROD → CREATE, CERT∩PROD → UPDATE,
PROD∖CERT → DELETE.

### 3. Field-ownership split (UPDATE)

- **Source-owned identity** (`txt_name`, dates, location, country, `id_organizer`,
  `arr_weapons`, `id_evf_event`, `txt_evf_slug`) → overwrite from CERT (this is the mis-tag
  repair). Empty CERT values collapse to "keep current" via `NULLIF` — never write `''` into
  the uniquely-indexed `txt_evf_slug` (migration `20260711000002`, live-caught crash).
- **Admin-owned URL/fee/registration** fields → **fill-blank-only** (never clobber a hand
  entry — reuses the `fn_refresh_evf_event_urls` contract; `feedback_urls_admin_managed`).
- **`enum_status`, tournaments, results** → never touched (owned by the results lifecycle /
  `promote_event`).

### 4. Guarded DELETE

Delete a PROD event only if `enum_status = 'PLANNED'` **and** it has zero `tbl_result` rows
(empty tournaments dropped first, transactional). A results-bearing event absent from CERT is
returned in `delete_skipped` for investigation — **never erased**. Once an event has results
its status leaves PLANNED, so it is structurally untouchable here.

### 5. CREATE is childless

New events are created without tournament children (results-promotion creates tournaments on
demand; skeleton-promoted domestic events are already childless).

### 6. Active-season-mismatch guard

`promote_calendar` refuses when CERT and PROD are on **different** active seasons — comparing
CERT's new-season events against PROD's old-season set would misfile creates under the wrong
`id_season` and propose deleting PROD's entire outgoing season. This cross-season misfiling is
exactly how the 7 PROD Samorin duplicates (coded `-2026-2027`) came to sit under the
`2025-2026` season id. The active season is a live admin toggle, so this guard is essential.

### 7. Run log

Every reconcile writes a human-readable `.md` run log (like the per-event scrape log) to
`doc/staging/reconcile/{season}.{ts}Z.md` (committed by the workflow) + the CERT
`staging-reports` bucket. Column-agnostic: it diffs `to_jsonb(row)` minus env-local noise
(raw ids/timestamps, organizer→code), so URLs, fees, registration flags, and any future
column appear with no code change. Two sections — *Changes applied* (PROD before→after, real
changes only) and *Divergences NOT synced* (CERT vs PROD-after: admin-owned kept,
lifecycle status, or an UNMAPPED new column) — plus a Summary (RPC counts + convergence).

## Consequences

- **Self-healing:** the reconciler removes divergence from CERT, not just adds to it — the
  first live PROD run auto-deleted the 6→7 Samorin orphans and re-tagged the survivor EVF.
- **Domestic events** now reach PROD incrementally (no code filter).
- **Organizer mis-tag is structurally impossible** — no literal survives anywhere.
- **`fn_import_evf_events` retired.** `fn_promote_season_skeleton` slimmed to season +
  scoring_config only (ADR-077 amendment); event C/U/D is owned entirely by the reconciler.
- **Two rollout gotchas, both guarded + regression-tested:** the season mismatch (§6) and the
  `txt_evf_slug` `''`-vs-NULL unique-index crash (§3, migration `20260711000002`). The
  reconciler's single-transaction design meant the crash rolled PROD back cleanly — no data
  lost.
- Cost: the reconcile is season-scoped and reads the full event set on both sides plus two
  PROD snapshots for the run log; the tables are small (tens of rows).

Tests: pgTAP `51_prod_event_reconcile.sql` (51.1–51.8), `18` evf.56 (ingest pre-check);
pytest `test_promote.py`, `test_promote_season.py`, `test_reconcile_report.py`.

## See also

- **System explainer:** `doc/plans/evf-calendar-sync-how-it-works.html` — end-to-end
  walkthrough of how EVF calendar sync works now (architecture diagram, the `evf-sync.yml` scrape-then-mirror bracket, the reconciler's create/update/delete diff,
  the active-season guard, and the 2026-07-14 incident that hardened both). The mirror job
  itself is now the shared reusable workflow `promote-calendar.yml` (amendment 2026-10-22).

## Amendment (2026-08-28) — the reconciler carries the planning lifecycle

`fn_mirror_events_to_prod` held `enum_status` in its CREATE branch and never its UPDATE, so an event promoted as a skeleton stayed `CREATED` on PROD indefinitely — and the calendar hides `CREATED` rows. That left `PPW1-2026-2027` invisible on the public calendar while its registration was open with fourteen entrants.

The reconciler now carries `CREATED → PLANNED`, `CREATED → CANCELLED` and `PLANNED → CANCELLED`, and nothing else; the results lifecycle stays with `promote_event`. The same change carried the sixteen other event-level fields the UPDATE branch had been dropping. See [ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md) and [Event status lifecycle](../handbook/reference/event-status-lifecycle.html).

## Amendment (2026-08-29) — a prior-event link is released before it is reassigned

Carrying `id_prior_event` to PROD (20260828000009) tripped `idx_event_prior_unique`, which is `UNIQUE (id_season, id_prior_event) WHERE id_prior_event IS NOT NULL`: within a season only one event may claim a predecessor.

CERT had moved `PEW3fs-2025-2026` from `PEW6efs-2026-2027` to `PEW4fs-2026-2027` — a swap. The mirror applies updates row by row, so the new claimant hit the index while the previous holder still had it:

```
duplicate key value violates unique constraint "idx_event_prior_unique"
DETAIL: Key (id_season, id_prior_event)=(4, 66) already exists.
```

The same transient-collision class the code-rename staging already solves; it simply was not extended when `id_prior_event` began being carried. The pre-pass now releases a link **when another event in the same payload is claiming it** — narrow on purpose, because the UPDATE is `COALESCE(new, old)`, so clearing on a payload that merely says nothing would silently destroy a link PROD holds and CERT never mentioned. Pinned by 63.5.


## Amendment (2026-10-22) — one shared mirror, fired by every sync

The mirror was invoked by a GitHub Actions job copy-pasted into each sync: two in `evf-sync.yml` (a pre-scrape converge and a post-scrape one) and one in `pzsz-sync.yml`, each a ~70-line duplicate of the same `prod-write` / `queue: max` job. A CERT change therefore reached PROD only on the cron of whichever sync next ran its copy — a fee hand-set on CERT on 2026-10-21 sat unmirrored because that day's mirror had already run hours earlier.

The mirror job is now one reusable workflow, `.github/workflows/promote-calendar.yml` (`on: workflow_call`, with a `label` input for the reconcile-commit and failure-alert text). Every sync that writes `tbl_event` on CERT — `evf-sync.yml`, `pzsz-sync.yml`, and any future organizer sync — calls it with `uses:` immediately after its scrape, passing `secrets: inherit` and `permissions: contents: write`, so that sync's own calendar changes converge to PROD in the same run instead of waiting for another workflow's cron. The `prod-write` / `queue: max` concurrency lives once, inside the reusable job (a `uses:` caller cannot declare job-level concurrency), so it can no longer drift between copies. evf-sync's redundant pre-scrape call is dropped: the post-scrape call already runs on `!cancelled()`, so a failed scrape still promotes whatever is already on CERT.

Scope unchanged — the calendar only (`fn_mirror_events_to_prod`). Start lists reach PROD by hash replay in `promote_event` (ADR-108/112), so `pzsz-start-lists.yml` does not call this workflow. No change to the reconciler's diff, its field-ownership split, or the season guard.

**Source:** `doc/plans/shared-calendar-mirror-reuse-2026-10-22.html`, `.github/workflows/promote-calendar.yml`, `.github/workflows/evf-sync.yml`, `.github/workflows/pzsz-sync.yml`.

## Amendment (2026-10-25, ADR-117) — the mirror carries no results link

[ADR-117](117-results-links-admin-only.md): `fn_mirror_events_to_prod` and `promote.py --mode calendar` carry none of `url_event` … `url_event_5`. A CREATE lands with empty results slots, and an UPDATE leaves PROD's as they are. Results links are set in each environment's Admin, or reach PROD through promote's fill of an empty slot from the CERT run (ADR-108 §9, ADR-113). In §3 the admin-owned fill-blank tier keeps `url_invitation`, `url_registration`, the fee and the deadline. The calendar promotion still reads CERT's slots, for its divergence report only.

## Amendment (2026-10-25, [ADR-117](117-results-links-admin-only.md) D7 A) — a calendar page in PROD's letter gives way to CERT's

§3's fill-blank tier keeps one exception for `url_invitation`: when PROD holds a calendar page (a pzszerm.pl or veteransfencing.eu event page) and CERT holds a letter, the UPDATE replaces PROD's value. Any other PROD value stays and an empty one is filled, as before (migration `20261025000003`, pgTAP CALURL.23).

## Amendment (2026-10-31, [ADR-118](118-event-details-cert-to-prod-scraper-contract.md)) — CERT's newer details reach PROD

§3's split no longer applies to the nine event details: the name, dates, city, country, weapons, venue address, letter, the organizer's registration link, and the fee with its currency. The UPDATE compares when each side last wrote them (CERT's time arrives in the payload as `ts_details_set`; PROD's is the latest change a person made there, `fn_event_details_set_at`, so the mirror's own copies do not count; ADR-118 amendment F9). When CERT wrote later, PROD takes every one CERT holds; when PROD wrote later, PROD keeps its values and only an empty field is filled. A blank on CERT never clears PROD, our own `register.html?event=` link is never copied or replaced, and a calendar page on PROD still gives way to a letter (ADR-117 D7 A). The other fields keep §3 as amended. An event with nothing to change is no longer written: the UPDATE set `ts_updated` on every event on every run (ADR-118 F2). A payload without `ts_details_set` keeps the earlier rules.

## Amendment (2026-11-29, by ADR-121) — a renamed event takes its tournaments with it

When `fn_mirror_events_to_prod` gives a PROD event a new code, it also gives the new code to its tournaments (`fn_rebuild_tournament_codes`, ADR-096). Before, the tournaments kept the old code, and each later promote reached a different result fingerprint. [ADR-121](121-ftl-final-results-api-reader.md) §7 gives the cause: an ingest can give an event a new code, and the mirror can reach PROD before promote. An update that keeps the code leaves the tournaments (MIRROR.RENAME.01 to MIRROR.RENAME.04).

## Amendment (2026-11-29, plan renamed-event-gate-mirror-dry-run-and-report) — a real dry run, and the report by event ID

**Source:** `doc/plans/renamed-event-gate-mirror-dry-run-and-report-2026-11-29.html` rev 4, signed Q2 A.

- `fn_mirror_events_to_prod` takes a fourth argument, `p_dry_run` (default FALSE). It returns its counts and each changed event (`changed`): its ID, its code before and after, and the names of its changed fields. With `p_dry_run` TRUE, the function does each write, then raises `MIRROR_DRY_RUN_OK <result>`, and PostgreSQL rolls back each write. That is the way of `PROMOTE_DRY_RUN_OK` ([ADR-108](108-promote-replays-verified-cert-ingestion.md) §6).
- `promote.py --mode calendar --dry-run` prints the counts and each changed event with the names of its fields, never a value (I130). Before, it returned before it counted and printed zeros. A dry run writes no report. A dry run that returns in place of the raise stops with an error.
- The reconcile report compares PROD before and after by `id_event` (`reconcile_report.compute_changes_by_id`). A rename is one changed event, the field `txt_code` from the old code to the new code (I131). The divergences of CERT and PROD stay keyed by the code, because the IDs of the two environments are different.

pgTAP tests: MIRROR.DRY.01–04 (`supabase/tests/146_mirror_dry_run.sql`). pytest tests: MIRROR.DRY.05–07 (`python/tests/test_promote.py`) and RECON.RENAME.01–03 (`python/tests/test_reconcile_report.py`). Migration: `supabase/migrations/20261129000002_renamed_event_input_and_mirror_dry_run.sql`.
