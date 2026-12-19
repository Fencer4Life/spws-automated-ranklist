# ADR-108: Promote Replays a Verified CERT Ingestion on PROD; CERT Starts From PROD's Master Data With Identical Fencer Ids

**Status:** Accepted (2026-10-03; signed off with the plan, and decision P6 taken the same day). Amended 2026-10-06 by [ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md): one route to PROD for every organizer — ingest for CERT, promote for PROD — and promote replays PZSz runs. Amended 2026-10-07 by [ADR-112](112-pzsz-start-lists-are-stored-inputs.md): promote replays one more recorded input, the PZSz start lists, read from CERT by the run record's hashes. Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md): EVF and FIE events are on the route too, and `ingest` runs the refresh from PROD itself (§2, §9). Amended 2026-12-08 by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md): five readers use the audit log, and the alignment does not change the archive files.
**Date:** 2026-10-03
**Supersedes:** [ADR-026](026-cert-prod-promotion.md) — the per-event mode (`promote.py --mode event`): the row copy, the per-tournament "continue on failure", the forced `COMPLETED` and the seed export inside the promote job. The calendar mode (amendment 2026-04-20) is untouched.
**Amends:** [ADR-025](025-event-centric-ingestion-telegram.md) (N15: `ingest … prod` is refused for a domestic event; `promote` and `complete` take an exact event code), [ADR-036](036-prod-export-local-mirror.md) (the seed carries PROD's fencer ids; CERT's master data is refreshed from PROD), [ADR-042](042-carryover-engine-dispatcher.md) and [ADR-018](018-rolling-score.md) (the FK engine stops a carry on results, per weapon and gender), [ADR-072](072-cdc-recompute-debounce.md) (the CERT drain joins the new `cert-write` group), [ADR-077](077-event-lifecycle-season-skeletons.md) (§1: who sets IN_PROGRESS and COMPLETED, and when; §5: results are replayed, not copied, and fencer ids are identical)
**Relates to:** [ADR-037](037-derived-display-status-awaiting-results.md) (a new edition replaces the carry only once it has data), [ADR-047](047-vcat-invariant-trigger-and-splitter-consolidation.md) (the V-category trigger the renumbering keeps satisfied), [ADR-055](055-ingest-traceability.md) (ingest history, which the run record does not replace), [ADR-056](056-vcat-from-birthyear.md) and [ADR-093](093-registration-as-birth-year-source.md) (the identity rules the gate enforces), [ADR-074](074-no-halt-fault-resolution.md) and [ADR-075](075-staging-report-fragment-channel.md) (CERT still commits automatically, and the staging report stays informational), [ADR-083](083-server-enforced-authorization.md) (grants for the new table and functions), [ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md) (field tiers: `url_event` is fill-blank), [ADR-097](097-scoring-governance-lock-and-privileged-revision.md) (the season lock rolls back with a failed apply), [ADR-104](104-spws-evf-joined-engine-replaces-place-medal.md) (joined-bracket order is replayed and checked), [ADR-105](105-international-results-keep-source-bracket.md) (international events keep the Phase 5 runner on each environment)
**Source:** `doc/plans/promote-verified-replay-2026-10-03.html`

## Context

PPW1 2026/27 was the first domestic event of the season to reach the promote step, and promote could not carry it safely. `python/pipeline/promote.py` copies CERT's rows to PROD, and it has five defects:

1. **It sends CERT's fencer ids.** `read_cert_event` (line 71) selects `r.id_fencer` (line 123), and `write_prod_results` passes it to PROD's `fn_ingest_tournament_results`. On 3 October 2026, **344 of the 367 fencers had different ids on CERT and PROD**; only 19 matched. The same fencer is 37 on CERT and 38 on PROD.
2. **It creates no fencers.** A fencer the CERT ingestion created does not exist on PROD.
3. **It drops the joined-bracket order.** It never passes `p_joined_order`, which ADR-104 §3 needs.
4. **It continues after a failure.** A failing tournament is appended to `errors` (line 287) and the loop carries on. Nothing is rolled back.
5. **It always sets COMPLETED** (lines 289–303), whether or not the fencing is over. It finds the event with `LIKE '<prefix>%'` in the active season only (line 91).

Three further facts shaped the decision:

- **Birth years are corrected on PROD.** Registrations on PROD declare birth years (ADR-093), so after any registration period CERT's roster is stale. On 3 October, 10 birth years differed between CERT and PROD, all on unique names and each by four years or less.
- **LOCAL numbers fencers its own way.** The seed export drops `id_fencer` (`python/pipeline/export_seed.py` lines 29 and 82) and points each result at its fencer through a name and birth-year lookup (`fencer_lookup`, line 161). LOCAL held 373 fencers with ids up to 971.
- **Nothing serialises CERT's writers.** `ingest-event.yml` belongs to no concurrency group and accepts `target: prod`, so a direct PROD ingest can overlap the PROD drain and a promote, both of which are in `prod-write`.

Build step 1 of the plan (3 October) added four findings:

- **FTL marks each listing as finished.** The organiser's schedule shows a green check and "Finished at …" per listing; the results data JSON carries no status.
- **The renumbering cannot be a plain update.** All six foreign keys to `tbl_fencer` are `ON UPDATE NO ACTION` and not deferrable. Two of them (`tbl_fencer_nationality`, `tbl_registration_identity_override`) cascade on delete. `tbl_result_draft.id_fencer` has no foreign key, and `tbl_audit_log` holds fencer ids in `id_row` and in JSON (on CERT: 1,408 fencer rows and 40,526 result rows).
- **The FK carry-over engine counts two editions at once.** Season 2026/27 runs `EVENT_FK_MATCHING` on all three environments. `vw_eligible_event` counts the new edition from IN_PROGRESS on, and keeps carrying the previous edition until the new one is SCORED or COMPLETED. So while an event is IN_PROGRESS, a fencer who fenced both editions has both results counted. Today's promote jumps straight to COMPLETED, which hid this on PROD. On PROD, 13 of the 14 dated 2026/27 events start inside their previous edition's 366-day window. ADR-018's amendment of 2026-06-26 had already moved the older engine to a results-based stop, "regardless of lifecycle status", and recorded the FK engine as "a known boundary divergence if ever activated".
- **No automated test reads CERT data.** Playwright runs against a LOCAL build; the Release CERT job checks schema and security only. CERT's only data of its own is 8 test registrations on PPW1-2026-2027.

## Decision

### 1 · Promote copies nothing

Promote checks two things: that CERT and PROD started from the same inputs, and that CERT's committed result holds no open issue. It then **runs the same ingestion on PROD** and writes the result **in one transaction that rolls itself back** if the result differs from CERT's. A domestic event's results reach PROD only this way.

The sequence for every domestic event is:

| Step | Where | What |
|---|---|---|
| 0 · Refresh | PROD → CERT | Master data and the event's registrations; identical fencer ids (§2, §3) |
| 1 · Ingest | CERT | `ingest-event.yml` target `cert`, plus a run record (§4) |
| 2 · Gate | CERT | Blocking issues and preconditions (§5) |
| 3 · Promote | PROD | Plan, compare, apply in one transaction (§6) |
| 4 · Lifecycle | CERT and PROD | IN_PROGRESS or COMPLETED by one rule (§7) |

### 2 · Every CERT ingestion starts with a master-data refresh from PROD

The refresh reads PROD over a read-only connection (`default_transaction_read_only`) and writes CERT only. It covers the **whole roster**: surname, first name, birth year and its estimated flag, gender, nationality and aliases.

For the event being ingested, PROD's registrations replace CERT's. Copied: surname, first name, gender, declared birth year, weapons, FTL name, club and `id_fencer`. **Not copied:** e-mail hash, edit token and consent stamp, which the ingestion does not read (data minimisation). CERT's copy follows PROD's retention, and any future registration purge runs only after the event is COMPLETED on PROD.

CERT's recompute queue then drains to empty, and only then may the CERT ingestion start.

The refresh also compares, without copying:

- the schema fingerprints;
- the season's scoring settings, engines and lock state;
- the event row as the ingestion reads it;
- the commit of the override file.

Any difference refuses. An **input fingerprint**, a hash of these inputs normalised by identity and never by id, is recorded for both environments.

Every refresh first runs dry and lists every change. The first refresh, and any later refresh that renumbers a fencer, waits for the administrator's sign-off.

*Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md) §7:* `ingest-event.yml` runs the refresh before every CERT ingest, with `--auto`. It applies a refresh that renumbers nobody and leaves nobody unpaired; any other refresh stops before its first write and Telegram reports it, so a renumbering still waits for the sign-off.

### 3 · Fencer ids are identical on LOCAL, CERT and PROD

The administrator's rule: **the fencer id is the same everywhere, and nothing is guessed.**

**Matching**, per folded surname and first name:

| Case | Result |
|---|---|
| One fencer of that name on each side | The same person; PROD's values win |
| Namesakes on either side | Paired only by an equal confirmed birth year |
| Only on PROD | Created on CERT with PROD's id |
| Only on CERT | Deleted when nothing refers to it |
| Anything left unpaired | The refresh stops before writing and lists it; the administrator decides in `doc/overrides/fencer-alignment.yaml` |

**Renumbering** is done by `fn_align_fencers_to(pairs, prod_roster)` in one transaction, in two phases, with plain statements and no trigger switched off:

1. Each moving fencer is copied to a temporary negative id, without aliases, because the alias-uniqueness trigger would refuse a second holder.
2. Every reference moves to the copy: the six foreign keys found from the catalogue, plus the listed soft references (`tbl_result_draft.id_fencer`; `tbl_audit_log.id_row` of fencer rows and `id_fencer` in result rows' values).
3. The old row is deleted. References always move first, because two of them cascade on delete.
4. The same steps repeat from the temporary id to PROD's id.

During the move each row keeps CERT's own birth year, so the V-category trigger (ADR-047) is satisfied as before. The function checks that trigger's condition before writing and lists any result that would fail it: on 3 October none on CERT or PROD, and 3 on LOCAL.

After the move, PROD's values are copied onto each pair with ordinary updates, so a moved birth year queues recomputes through `trg_fencer_change_enqueue`, exactly as a correction on PROD does. The id sequence is set to PROD's.

**Before commit,** CERT's roster (id, names, birth year, confirmed flag, gender) must equal PROD's exactly, and each person must hold the same number of results as before. Any difference raises. One audit row records the whole old-to-new map.

A test fails when a column whose name contains `fencer` appears that is on neither the foreign-key list nor the soft-reference list.

**New fencers.** CERT stays the sole allocator of new ids (ADR-077 §5). A fencer the CERT ingestion creates keeps that id on PROD, and the promote apply refuses if the id is taken there.

**LOCAL.** The seed export keeps PROD's `id_fencer` and writes every reference with the id itself. The seed load renumbers the fencers that data migrations created during a fresh bootstrap, using the same `fn_align_fencers_to`, and then sets the sequence. `scripts/mirror-prod-local.sh` and the CI bootstrap compare LOCAL's roster with PROD's, id for id, and fail on any difference.

### 4 · The CERT run record

`ingest-event.yml` with target `cert` writes a row to a new `tbl_ingest_run` (service role only, ADR-083). The row holds:

- the event code, the environment and the git commit that ran;
- the schema fingerprint and the input fingerprint;
- a hash of each source listing as parsed;
- the result fingerprint from `fn_event_result_fingerprint`;
- the master-data changes (fencers created, birth years moved, aliases added);
- the gate outcome.

The fingerprint is computed by one canonical SQL function and never by Python, so formatting cannot differ between the two sides.

**Implemented 2026-10-03 (build step 6).** Migration `20261003000014_ingest_run.sql`; `python/pipeline/promotion/run_record.py`; `ingest_cli --record-run`, which `ingest-event.yml` passes for target `cert`.

- `fn_ingest_run_open` writes the row before the ingestion writes anything. It holds the input fingerprint and the roster as the run found it (`fn_roster_snapshot`), plus the event URL the run ingests and the season end year. A run of the same event and environment still `RUNNING` becomes `ABANDONED`.
- `fn_ingest_run_finish` closes the row `FINISHED` with its listings. `fn_ingest_run_fail` closes it `FAILED` with the error. Both record the master-data changes since the row opened.
- `fn_event_input_fingerprint` returns one hash, plus one part per input:
  - `schema`: `fn_schema_fingerprint`, the query of `scripts/schema-fingerprint.sh`;
  - `roster`: every column the refresh copies, by person, never by id;
  - `registrations`: the columns the refresh copies, with the fencer link as that fencer's name and birth year;
  - `season`: dates, engines by code, and the scoring and per-type settings. The EVF toggles and the default ranking mode are display switches, not scoring settings.
  - `lock`;
  - `event`: code, dates, season, previous edition, and the admin's skip/process choices. Not the URL, which promote writes.
- `fn_roster_changes` lists the fencers created (with the id each got), the fencers deleted, the birth years moved, the aliases added, and any other column that changed.
- The listing hashes are the one part computed in Python, because the listings are parsed there (`listing_sha256`, `schedule_sha256`). Promote recomputes them with the same functions.
- `txt_result_fingerprint` and `jsonb_gate` stay empty until build steps 9 and 7.

### 5 · The CERT gate

Three kinds of issue block promote. Each one is fixed at its source, CERT is re-ingested, and the gate runs again; there is no acknowledge step.

| Kind | Blocking checks |
|---|---|
| **Identity** | A listing refused for namesakes the birth year does not decide, or for a two-category gap; any PENDING row; a 2026/27 domestic participant whose birth year is still an estimate; a declared year that contradicts the bracket fenced (`declared_vs_bracket`); a confirmed year moved by the bracket alone; a new fencer the alias checker's typo rule (NAME.CLS) would call an existing one |
| **Scoring** | A result without a score or its components; not exactly one active scoring revision, or a 2026/27 result not stamped with it; a stored score the engine's preview does not reproduce (the SS26.PARITY contract, for every result of the event); a tournament whose type does not match its code (TT.CODE.06) |
| **Joined bracket** | A listing refused for a repeated place or a place without a category; N or a place different from the source; siblings of one joined listing that disagree on N or on the category order; an order whose length is not N, or whose digit does not match the stored fencer's category |

**Preconditions** are always required:

- the run finished and every kept listing committed;
- CERT's queue drained for every event the run touched;
- PROD's input fingerprint still equals the one recorded. Every part is compared except the season lock, which refuses only when PROD is locked and CERT was not: the season's first scored result locks it, so CERT locked with PROD unlocked is the expected state for a season's first event (G1 A, 2026-10-03);
- the schemas are equal;
- every fencer the run created has an id that is still free on PROD.

**Information only:** a loose name similarity; a one-category move that follows a declaration; and the ADR-104 §7 joining check, because the results are correct as fenced.

ADR-074 is unchanged: CERT commits automatically. The gate blocks only the PROD write.

**Implemented 2026-10-03 (build step 7).** `python/pipeline/promotion/gate.py` (`evaluate`, `run_gate`, a CLI); migration `20261003000016_promote_gate.sql`.

- `fn_promote_gate_checks(event, fencer ids)` reads the target's committed state:
  - estimated birth years;
  - PENDING match candidates;
  - results without a score or a component;
  - the active revision and its stamp;
  - the SS26.PARITY preview for every scored result;
  - TT.CODE.06;
  - sibling N and order, and order digits;
  - the queue for the event and for every event where a fencer the run touched has a result;
  - the birth years each named fencer's results allow (`fn_fencer_fitting_birth_years`);
  - the joining check;
  - the stored tournaments.
- An order whose length is not N cannot be stored (`chk_tournament_joined_order`), so the gate does not look for one.
- The run record carries what the gate reads from the run. Each listing keeps its source rows and its identity report: fencers created with their nearest existing name, reconciled years with their anchor, conflicts, and PENDING rows. A refused listing ends the run with a `ListingRefused` naming its kind, `identity` or `joined_bracket`. It is still a `ValueError`.
- The gate reads PROD through a read-only transport only. It writes nothing but its outcome, on the run row (`fn_ingest_run_gate`).
- **The duplicate check applies the birth year.** A new fencer the typo rule calls an existing one blocks unless two different confirmed birth years tell them apart, which is then information. On PPW1, PERKOWSKI Maciej (declared 1984) and SĘKOWSKI Maciej (#263, 1981) are such a pair.
- **G2 A (decided 2026-10-03).** A declaration that overwrites a confirmed year stands only when the fencer's results allow no other year (`fn_fencer_fitting_birth_years`), which is information. Any other such overwrite blocks as an identity issue, and the year is decided by name on PROD. There is no second rule to switch to.
- On LOCAL, after a refresh from PROD and a recorded PPW1 run, the gate against PROD found no identity, scoring or joined-bracket issue. The only findings were the schema and registrations parts, both waiting on PROD's deploy of the same migrations.

### 6 · Promote on PROD

1. **Trigger.** `promote <exact code>` from Telegram, or `gh workflow run promote.yml -f event_code=…`, dispatches `promote.yml` in `prod-write`. The event is found by its exact code; a prefix is answered with the matching exact codes.
2. **Exact code.** The job checks out the commit the CERT run recorded, not `main`.
3. **Re-check.** Every gate check and precondition runs again. PROD's event must be one of:
   - PLANNED;
   - IN_PROGRESS holding exactly the previous promoted run (day 2 of a multi-day event);
   - COMPLETED, for a CERT run newer than the last promote (a correction).
4. **Source unchanged.** Each listing is fetched and hashed; a hash different from the CERT run's refuses before anything is written.
5. **Plan.** The `INGEST_DOMESTIC` flow runs against PROD with a recording connector. It reads PROD and records every write; reads of its own writes are answered from the record.
6. **Compare.** With identical ids, the plan must equal CERT's result fingerprint and master-data changes, id for id. A difference refuses with a diff table, and nothing has been written.
7. **Dry apply.** `fn_promote_event_apply(plan, expected_fingerprint, p_dry_run => true)` makes every write, scores, computes PROD's fingerprint and always raises at the end.
8. **Apply.** The same function with `p_dry_run => false` runs in one transaction. It locks the participants' fencer rows and the event row, and recomputes the input fingerprint inside the transaction. Any difference from CERT raises, and PostgreSQL undoes everything: new fencers, birth years, aliases, results, scores, the season's first scoring revision and its lock (ADR-097, with no privileged unlock), and the queued recomputes.
9. **URL.** Inside the apply, PROD's `url_event` takes CERT's value when it is blank and is left alone when equal. A different non-blank value refuses, following ADR-086's fill-blank tier.
10. **Status.** The status follows §7, inside the same transaction.
11. **After commit.** The joining check runs and the report goes to Storage and Telegram, labelled PROD. Promote waits for the PROD drain and compares the affected events with CERT. A difference here cannot be rolled back, so it is reported loudly.
12. **Idempotent.** When PROD already equals CERT's fingerprint, the apply is skipped and only the remaining steps run.
13. **Seed export** is its own job after promote, with a rebase and retry. Its failure alerts but does not mark the promote failed.

The apply runs over a direct database connection with its own `statement_timeout`, not through the Management API.

**Amended 2026-10-03 (decision B, the administrator's).** The apply is one call of PROD's service-role API (`SUPABASE_PROD_URL` with `SUPABASE_PROD_SERVICE_ROLE_KEY`, the pair the ingestion and the PROD drain already use), not a direct connection: no repository secret holds the database password, and the administrator chose not to add one. The call is still one transaction, because `fn_promote_event_apply` is one function call. Its time limit is the API's: calls inherit the `authenticator` role's `statement_timeout` and `lock_timeout` of 8 s (the same on LOCAL and PROD, read 3 Oct; `service_role` sets none). A call cut off by them is cancelled and rolled back, so promote refuses with nothing written. The full PPW1 2026/27 apply (58 writes, 102 results scored) ran within that limit through LOCAL's API in build step 9's acceptance. A direct connection (option A) remains the way out for an event too large for the limit.

**Plan mode implemented 2026-10-03 (build step 8).** `python/pipeline/promotion/plan.py`:

- The `RecordingConnector` gives the domestic driver (`_ingest_event_rounds`, INGEST_DOMESTIC per listing) the connector's surface. Reads go to PROD; every write is recorded as an operation: `insert_fencer`, `update_fencer_birth_year`, `find_or_create_tournament`, `ingest_results`, `set_event_url_event`, `set_event_ingest_sources`.
- A read of the run's own writes is answered from the record: the roster with created fencers and moved birth years, the batch reads, the event's URL and sources. A tournament PROD has keeps its id; a new one gets a negative placeholder the apply replaces.
- A new fencer takes the CERT run's id for the same surname and first name. `PlanRefused` stops the plan, with nothing written, for a fencer the CERT run did not create, a CERT id PROD already uses, a different non-blank PROD URL (ADR-086's fill-blank tier), an international event, or a write a domestic ingestion never makes (merge, clear, participant count, joining check).
- `plan_event` runs the driver with `post_run=False`: the staging report, the joining check and Telegram run after the apply. The plan carries every listing's hash (`ListingLog`) for the source check.
- `apply_plan` is the reference apply through the ordinary connector. It is not atomic and runs in tests and on LOCAL only; `fn_promote_event_apply` (build step 9) applies the same operations in one transaction.
- Acceptance, 2026-10-03, on LOCAL refreshed from PROD (`promotion/plan_check.py`, one event per reset): **PPW1 2026/27 planned and applied equals its live run** (25 tournaments, 102 results, 373 fencers, the 6 new fencers with identical ids, one birth-year move). Past scored events of a closed season are never re-ingested, so they are not acceptance input: in the next season the year categories are computed from has shifted (the season's later year), and an ingestion run in the active season on a previous season's event would have to be aware of that change.

**Apply implemented 2026-10-03 (build step 9).** Migration `20261003000017_promote_apply.sql`:

- `fn_event_result_document(event)` is what an ingestion left for an event: the event's URL, every tournament, every result with its score, and the participants' roster rows, by codes and fencer ids, without generated ids or timestamps. `fn_event_result_fingerprint(event)` is its SHA-256. `fn_ingest_run_close` records it on a FINISHED run.
- `fn_promote_event_apply(event, plan, expected fingerprint, expected inputs, prior fingerprint, status, dry run)`:
  - skips the writes when PROD already holds the expected fingerprint;
  - otherwise requires PROD to hold no result for the event (no prior named) or exactly the prior fingerprint;
  - locks the event row and the participants' rows, then compares the input parts with the CERT run's (the lock refuses only when PROD is locked and CERT was not);
  - steps a COMPLETED event to IN_PROGRESS, applies the operations in order (a CERT id PROD uses, a tournament that moved, a different non-blank URL or an unknown operation refuses), and compares the result fingerprint;
  - sets the requested status, IN_PROGRESS or COMPLETED, through the transition validator, never writing an unchanged status;
  - on a dry run raises `PROMOTE_DRY_RUN_OK <fingerprint>`; after a real apply with new fencers moves the fencer sequence past their ids.
- Every refusal is an exception, so nothing the apply wrote survives it. pgTAP APPLY.01–11 (`103_promote_apply.sql`).
- Acceptance, 2026-10-03, on LOCAL refreshed from PROD (`plan_check plan --apply sql`): **PPW1 2026/27 planned, dry-run and applied through `fn_promote_event_apply` equals its live run**, fingerprint for fingerprint and row for row (58 writes; 25 tournaments, 102 results, 373 fencers).

**Wiring implemented 2026-10-03 (build step 12).** `python/pipeline/promotion/replay.py`:

- **The order.** The exact code (a prefix is answered with the active season's codes it starts); the latest CERT run, whose commit must be the one checked out; the gate again, reading CERT and PROD only; what PROD holds; the plan against PROD; the source check (the schedule's hash and every listing's hash against the run's); the master-data check (created fencers by id and name, birth-year moves by id, year and estimate flag, against the run's; a write that leaves PROD's value is not a move); the plan's status, which must exist; the dry apply, whose `PROMOTE_DRY_RUN_OK` must carry the run's result fingerprint; the apply.
- **What PROD may hold.** Nothing; the result of an earlier FINISHED CERT run of the event, which becomes the apply's prior fingerprint (day 2, or a correction after COMPLETED); or this run's result, which the apply skips. Anything else refuses: results no recorded CERT run produced are never overwritten.
- **The API (decision B).** The dry run and the apply are each one call of the target's service-role API (`ApiApplier`; LOCAL's API for the rehearsal). A database error is certain: PostgreSQL rolled the call back, and promote refuses with nothing written; a statement or lock timeout says so and names the way out. A call that ends without an answer is uncertain: promote reads PROD again, counts the apply as committed when PROD holds the run's result, and otherwise refuses and says to run promote again, which skips what PROD already holds. The plan reads PROD through the same API with the recording connector; the gate and the comparisons read through the Management API inside read-only transactions, and LOCAL in a read-only session (`default_transaction_read_only`). `SUPABASE_URL` must be the target's API.
- **After the commit.** The staging report goes to PROD's Storage and to Telegram (reason "promoted to PROD"), the joining check runs, and PROD's recompute queue drains to empty. Promote holds `prod-write`, and the drain workflow is a member of it, so a queued drain would wait for promote; promote therefore drains with the same worker (`drain_recompute_queue`, no debounce) instead of waiting. Every drained event and the promoted one are then compared with CERT by result fingerprint; a difference is sent to Telegram and the job exits 2. The seed job still runs, because the apply has committed.
- **`promote.yml`.** Job `resolve` (read only) finds the run's commit, refuses a commit that is not on main or predates the replay, and passes the exact code on. Job `promote`, in `prod-write` with `queue: max`, checks that commit out and runs the replay (`dry_run` input: plan, compare and dry apply only). Job `seed` exports PROD's seed after an applied promote, rebasing and retrying its push; it alerts on failure and does not fail the workflow. `promote.py --mode event` hands off to the replay; the per-result copy (`read_cert_event`, `write_prod_tournament`, `write_prod_results`, `promote_event`) and its tests are retired.
- **Exact codes elsewhere.** The CERT staging report's hint reads `promote <exact code>`; the GAS `promote` text and `/help` name an exact code; the GAS `ingest` command refuses `prod` and names promote.
- **§9.** `ingest-event.yml` refuses `target: prod` (every event it accepts is domestic: ADR-105 refuses an international one), always records the run, and joins `cert-write`; `recompute-drain.yml` leaves `cert-recompute` for `cert-write`.
- **Tests.** pytest `test_promotion_replay.py` (PROMO.REPLAY.01–25, 27–28; 13 mutants caught) and `test_promote.py` (PROMO.REPLAY.26). On LOCAL the readers ran read-only, a write was refused by PostgreSQL, and the apply's dry run on PPW1 2026/27 through LOCAL's API raised `PROMOTE_DRY_RUN_OK` with the event's fingerprint in 0.04 s and left it PLANNED. On PROD, read only: `service_role` may execute `fn_promote_event_apply`, and the PROD drain's runs of 3 Oct used the same API and key.

**First promote 2026-10-03 (build step 13).** PPW1 2026/27: CERT rolled back, refreshed from PROD and re-ingested as recorded run 1; the gate passed. A rehearsal with LOCAL standing in for PROD and a dry run on PROD came first; then `promote.yml` replayed the run on PROD at 19:49 UTC, 57 writes in one transaction, status COMPLETED. PROD equals CERT by result fingerprint, and the public calendar and ranking agree. Record: `doc/plans/promote-rehearsal-2026-10-03.html`.

### 7 · Event lifecycle: COMPLETED once everything is final and the end date has passed

| State of the event | Status on CERT and PROD |
|---|---|
| Some scheduled individual listings final and committed, others not | IN_PROGRESS |
| Every listing final and committed, but the end date has not passed (the last day included) | IN_PROGRESS |
| Every listing final and committed, and today in Warsaw is later than the end date | COMPLETED |
| Promote refused or rolled back | unchanged |

- **What counts as final.** A listing is final only when its schedule row says Finished. Pools-only rounds and team rounds are excluded. A listing that is not final is skipped, listed, and keeps the event IN_PROGRESS.
- **Why the end date matters.** Organisers sometimes add a tournament the next day, so every listing being in does not prove the fencing is over.
- **Who sets the status.** The same rule runs on CERT and PROD. SCORED is never set by automation.
- **The daily close.** `event-close.yml` runs in `prod-write`. For each domestic event still IN_PROGRESS whose end date has passed, it re-reads the schedule:
  - If everything is committed on both environments and nothing new was published, it sets COMPLETED on CERT and then on PROD.
  - If not, it changes nothing and sends a Telegram message.
  - It is idempotent, and a failure alerts.
- **The manual close.** The Telegram `complete` command stays as a manual close, takes an exact code, and does not check the end date.

**Implemented 2026-10-03 (build step 11).**

- **Finished.** `parse_event_schedule` gives every listing `finished` (its schedule row says Finished; a listing shown on two days needs both rows) and `day` (the date heading above it). The domestic ingestion moves a listing that is not final to the schedule's skips, with the reason "not final"; the run record, promote's source check and the admin accordion all show it, and the run record keeps the latest listing day.
- **The rule.** `python/pipeline/promotion/lifecycle.py`: COMPLETED when every listing is final and read, none is dated after the end date, and today in Warsaw is later than the end date; otherwise IN_PROGRESS. A run that committed nothing leaves the status alone (ADR-037). Writes go through the validator's pairs: PLANNED steps through IN_PROGRESS, and an unchanged status is not written.
- **Who applies it.** Every domestic ingestion through `ingest_event_from_url` (CERT and LOCAL) ends by applying it. `plan_event` carries it as the plan's status, which promote passes to `fn_promote_event_apply` and `apply_plan` sets.
- **The daily close.** `python/pipeline/promotion/close.py`, run by `.github/workflows/event-close.yml` at 04:00 UTC in `prod-write`: each domestic event of the active season IN_PROGRESS on CERT or PROD with its end date passed is completed on CERT and then PROD when every listing is final and none is dated after the end date, the schedule hashes as the latest finished CERT run read it, that run read every listing, and both environments hold its result fingerprint. Otherwise it writes nothing and sends one Telegram message per event saying what to do. An environment already COMPLETED is not written again; a failure raises and the workflow alerts. A manual run is a dry run unless unticked.
- **The manual close.** `fn_complete_event` takes an exact code and refuses a prefix or an unknown code, listing the active season's codes that start with it (migration `20261003000019`; the parameter keeps the name `p_prefix` for the deployed GAS).
- **The calendar card** shows results links for an IN_PROGRESS event as well as a COMPLETED one.
- **Tests.** pytest `test_promotion_lifecycle.py` (PROMO.LIFE.01–17); pgTAP `105_complete_event_exact_code.sql` (COMPLETE.01–06); Vitest EC.65.

### 8 · A carry stops on results, per weapon and gender (decision P6 A)

The `EVENT_FK_MATCHING` ranking functions stop carrying the previous edition for a weapon and gender as soon as the linked current edition has a scored result for that weapon and gender and itself counts (any status `vw_eligible_event` counts: IN_PROGRESS, SCORED or COMPLETED). A COMPLETED or SCORED current edition stops every carry from its previous edition, as today. The stop applies to every linked event, whatever its type (decided 3 October 2026): the link means the new edition replaces the old one ([ADR-018](018-rolling-score.md) §3, §7). Implemented in `supabase/migrations/20261003000018_carry_stop_results.sql`; tests `supabase/tests/104_carry_stop_results.sql`, CARRY.RS.01–11.

This is the rule ADR-018 set for the older engine on 2026-06-26, and it closes the divergence that ADR-018 recorded. There is no double count while an event is IN_PROGRESS, and no empty slot for a weapon fenced on a later day. The view alone cannot see weapons, so the change covers the four FK functions, which read the view together.

### 9 · Who may write, and when

- **`cert-write`:** the refresh, the CERT ingest and the CERT recompute drain. The drain leaves `cert-recompute`. *(2026-10-24: both member jobs set `queue: max`, as every `prod-write` member does, so a waiting ingest is never cancelled by the next drain; `python/tests/test_workflow_lanes.py` WFLANE.01.)*
- **`prod-write`:** promote, the PROD drain, the daily close and the existing calendar and season promotions.
- **`ingest-event.yml`** refuses `target: prod` for a domestic event. International events keep the Phase 5 runner on each environment (ADR-105), and promote refuses them by name.

*Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md):* `ingest-event.yml` refuses `target: prod` for every event, and nothing refuses an international event: ingest and promote carry SPWS, PZSz, EVF and FIE events. The Phase 5 runner is kept for LOCAL work and past-season repairs. The refresh joins the ingest job, inside `cert-write`.

## Alternatives considered

1. **Keep copying rows and translate ids by name at promote time.** Rejected. CERT's identity decisions would still be copied without being re-derived on PROD, master-data drift between the environments would land silently, and nothing would prove that PROD's inputs equal CERT's.
2. **A live ingestion on PROD with a write journal and an undo step (plan option P3 B).** Rejected. PROD would show a partial event while the job runs, and undoing the season lock would need the privileged unlock that ADR-097 forbids.
3. **Stage into the draft tables and commit in one transaction (P3 C).** Rejected. That covers results only; new fencers and birth years would still be written live, before any comparison.
4. **Match CERT to PROD at each refresh but leave the ids different.** Rejected by the administrator's rule. Every consumer of an id would need a translation, and LOCAL tests would keep running against a differently numbered roster.
5. **Make the foreign keys `ON UPDATE CASCADE` and renumber with plain updates.** Rejected. It changes PROD's schema to serve CERT's maintenance, and an accidental id update on PROD would then cascade silently instead of failing. The copy-and-move renumbering needs no schema change.
6. **Refresh only the event's participants.** Rejected. Admin edits and merges made on PROD elsewhere in the roster would be missed. The whole roster is about 370 rows.
7. **COMPLETED as soon as every listing is in.** Rejected, because organisers add tournaments the next day (§7).
8. **Stop the carry at event level (P6 B), or set SCORED while partial (P6 C).** Rejected. Both leave an empty slot overnight for a weapon fenced on a later day, and C would have automation set SCORED.

## Open items

1. **Decided 2026-10-03 (G1 A), recorded in §5.** How §5 compares the season lock. The season's first scored result locks it (`fn_ensure_active_scoring_revision`). So the ingestion of a season's first event changes the lock on CERT, and any later CERT re-run of that event starts locked while PROD is not. On 3 October 2026 the 2026/27 season was locked on CERT and unlocked on PROD. Compared literally, "lock state equal" refuses every re-ingested first event of a season. The run record therefore keeps the lock as a part of its own. **Recommendation:** compare the scoring settings and engines value by value, and refuse on the lock only when PROD is locked and CERT is not. That case means PROD scored results CERT never had.

2. **Decided 2026-10-03 (G2 A), recorded in §5.** A declaration against a confirmed birth year. D5 moves a confirmed year to a declared one whenever the declaration fits the bracket. **A (chosen):** that overwrite stands only when the fencer's results allow no other year; any other case blocks promote as an identity issue, and the year is decided by name. B, not chosen: the declaration wins and the gate reports it.

## Consequences

**New code:**

- `python/pipeline/promotion/` with `identity.py`, `refresh.py`, `gate.py`, `lifecycle.py` and the recording connector;
- migrations for `fn_align_fencers_to`, `tbl_ingest_run`, `fn_event_result_fingerprint`, `fn_promote_event_apply` and the results-based carry stop;
- `.github/workflows/event-close.yml` and the `cert-write` group.

**Rewritten:**

- `promote.py --mode event`;
- `promote.yml`, which takes an exact code and moves the seed export to its own job;
- `ingest-event.yml`, which refuses a domestic PROD target;
- `export_seed.py`, which keeps fencer ids;
- the GAS `promote` and `complete` commands and `/help`.

**Behaviour change on the calendar.** `EventCard.svelte:330` shows result links only for COMPLETED. Because promote no longer sets COMPLETED at once, the card also shows them for IN_PROGRESS when a results URL exists. This keeps today's visible behaviour on the evening of an event.

**Tests, written RED first:**

- `PROMO.ID.*`, `PROMO.REFRESH.*`, `PROMO.SEED.*`, `PROMO.RUN.*`, `PROMO.GATE.*`, `PROMO.PLAN.*` (including "plan, then apply, equals a live run" on PPW1 2026/27 on LOCAL; past scored events of a closed season are never re-ingested), `PROMO.APPLY.*` (atomicity, lock and queue rollback, dry run persists nothing, URL rule, status pairs, idempotence) and `PROMO.LIFE.*`;
- pgTAP for the renumbering and for the carry stop, whose first test reproduces the double count. The existing `94_carryover_without_successor.sql` (CARRY.NS.01–07) must stay green.

**Operations:**

- The first CERT alignment renumbers about 344 fencers. It is rehearsed on LOCAL, preceded by a backup artifact with a tested restore, run dry, and applied only after sign-off.
- After it, a full CERT-against-PROD results comparison by id, across all seasons, resolves every difference before the first promote.
- The end-to-end rehearsal is `promote --prod-target local`.

**PPW1 2026/27** reaches PROD only through this promote, after that rehearsal.

**Audit history is re-pointed** to the new ids. Nothing reads the audit log back: nine functions write it and none reads it. (This sentence is not correct now: see the amendment of 2026-12-08 by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md).) The one alignment audit row keeps the map.

**Not changed:**

- the calendar mode of `promote.py`;
- international ingestion;
- the staging report's informational role;
- `EVENT_CODE_MATCHING` seasons.

**Found and deliberately not fixed here:**

- `evf_sync._heal_future_completed` carries a stale comment claiming the validator forbids leaving COMPLETED; it is corrected in the lifecycle build step.
- LOCAL's 3 results that fail the V-category condition are LOCAL data, and they disappear with the seed reload that keeps PROD's ids.

## Amendment (2026-10-06) — ingest for CERT, promote for PROD, for every organizer

[ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md) makes this ADR's route the only route to PROD, for every organizer. `ingest <code>` runs the ingestion on CERT. `promote <code>` runs the same ingestion on PROD — the same flow and the same plugins — and applies it only when the result equals the verified CERT run. `ingest <code> prod` stays refused for every event.

- **PPW:** unchanged.
- **PZSz:** from ADR-111 on. `plan_event` picks the flow from the event's organizer, and the run record also keeps the hash of the PZSz start lists it read.
- **EVF:** moves onto this route in the plan after ADR-111. Today its results reach each environment through runs of their own.

*Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md):* EVF is on the route, and FIE with it. The EVF sync writes no result; it tells the operator to send `ingest` and then `promote`.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §1) — final is the engine's answer

§7's "a listing is final only when its schedule row says Finished" still holds for FTL. Every results engine now answers whether a bracket is final. Engarde answers with its competition's state. For an engine that says nothing (4fence, Ophardt, d'Artagnan, EVF's results API, a single results page), the live CERT ingest takes a bracket once its content has been unchanged for 60 minutes or the end date has passed; promote's plan takes exactly the content the CERT run took; the daily close takes what is published. Every not-final skip starts "not final" and keeps the event IN_PROGRESS, and FTL's text is unchanged because recorded runs hash it. Tests: FINAL.01–08, ENGINE.01–03.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3) — one apply on both sides

The CERT ingest becomes the plan and one `fn_promote_event_apply`, the path promote takes on PROD. Signed with the build sheet ("R2.1 C, B1–B10 as written") and the rehearsal's gaps ("G15–G17 all A", "G18 A").

- **§4, the run record.** A recorded run opens after the read and after a given link is saved, so a read failure opens no run and writes nothing. `fn_ingest_run_open` also records the prior the run starts from, `txt_prior_fingerprint`: CERT's own result fingerprint, or NULL while the event holds no result. The result fingerprint is the one the apply reached. `jsonb_gate` is written by the gate inside the ingest job. `jsonb_promote` holds promote's outcome (§6).
- **§5, the gate.** It also runs at the end of the ingest job, after CERT's queue has drained, with CERT writable and PROD read-only. Its findings go to Telegram, and the job log carries the verdict and the counts, never a name. A blocked gate ends the job red. Promote still runs it again.
- **§6, promote.** `fn_promote_event_apply` changes in three places. (a) With no expected fingerprint it computes and returns the result, and never skips; the CERT ingest calls it so. (b) It deletes the event's tournaments the plan does not name, with their results and match candidates, and refuses a plan that names none while the event holds results. (c) A skip still writes the event's record (result slots 2–5 under their tier, and the listings read), and the fingerprint is compared after a skip too. What PROD may hold gains one case: the run's recorded prior, so an event that a recompute moved on both sides is still promoted. Every attempt that reached a CERT run is recorded on its row (`fn_ingest_run_promote`): applied, skipped or refused, the fingerprint, the reason, the Actions run and the database's time. A dry run and `--prod-target local` record nothing. The daily close quotes the entry.
- **§9, who may write.** `--replace` together with `--record-run` is refused before anything is read, and `ingest-event.yml` no longer passes it: the apply replaces. The CERT drain runs inside the ingest job, within `cert-write` ([ADR-072](072-cdc-recompute-debounce.md), amendment of the same day).
- **The acceptance.** `plan_check recorded` checks the recorded path against a live run. `plan_check plan` gives a PZSz event its stored start lists, and its SQL apply names the prior. Rehearsed on LOCAL on PPW1, MSW and PPS1e of 2026/27, every result equal to the live run.
- **Tests.** CERTAPPLY.01–13, APPLY.REPLACE.01–08, APPLY.RESERVE.01–02, LEDGER.01–05, RUN.PRIOR.01–04, PROMO.REPLAY.32–33, PROMO.PLAN.14–15; migrations `20261031000004` and `20261031000005`.

## Amendment (2026-11-01, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §4) — the results sync holds no lane

§9's lanes are unchanged in membership. `results-sync.yml` holds no lane of its own: its cycle job calls `ingest-event.yml` in mode `sync`, whose ingest job keeps `cert-write` with `queue: max`, and that workflow's promote job calls `promote.yml`, whose promote job keeps `prod-write` with `queue: max`. A called workflow's job keeps its own concurrency block, so a cycle waits in the same queue as a manual ingest or promote (WFLANE.01–02). The cycles run one event at a time (`max-parallel: 1`).

## Amendment (2026-11-29, by ADR-121) — one form of the hash, a change of the event header, and the code that PROD holds

[ADR-121](121-ftl-final-results-api-reader.md) changes three parts of this record.

- §4: the hash of a listing and of the Tournament Events List has one canonical form for the two readers of FencingTimeLive (`run_record.canonical_name`). A run that gave the event a new code keeps the change in `jsonb_listings.event_weapons`.
- §6: the plan can start with the operation `set_event_weapons`, and the replay applies it on PROD (`fn_set_event_weapons`). Promote finds the PROD event by the code of CERT, else by an old code that a CERT run keeps (`run_record.old_codes_sql`).
- §5: the gate reads the run on CERT by the code of CERT, and PROD by the code that PROD holds. Each text of the gate names the environment of the run, LOCAL or CERT (I116). The advice of a LOCAL run names `./scripts/reset-dev.sh` in place of the refresh of CERT.

The rule of §1 stands: promote copies nothing, and it uses no ID of the other database.


## Amendment (2026-11-29, by ADR-122) — promote reads the same local files

[ADR-122](122-listings-from-local-files.md) lets a recorded run read a listing from a local file in `local-inputs/ftl/` of the checkout. §6 stands: the replay reads the same files through the same route, and `source_differences` compares the hash of each file listing as it compares a listing of the API. A file that is absent or changed is a difference, and promote stops (LFILE.PROMOTE.01–03). Thus promote of such an event starts on the computer that holds the files, with `python -m python.pipeline.promotion.replay`, the command of `promote.yml`. The apply carries the URL text of each file listing in `url_results` (LFILE.PROMOTE.04).

## Amendment (2026-11-29, plan renamed-event-gate-mirror-dry-run-and-report) — the input of a renamed event

**Source:** `doc/plans/renamed-event-gate-mirror-dry-run-and-report-2026-11-29.html` rev 4, signed Q1 A and Q4 A.

- §4: `fn_event_input_fingerprint` takes a second argument, `p_as_code`. With it, the part `event` hashes that code in place of the code of the row. The run record keeps the code that its input hashed (`txt_input_event_code`), because `fn_set_event_weapons` moves `txt_event_code` to the new code.
- §5: the gate hashes the event of PROD as the code that the run hashed, when that code differs from the code on PROD.
- §6: the replay sends that code as the key `as_code` of `p_expected_inputs`, and the apply hashes the event of PROD as that code.

[ADR-121](121-ftl-final-results-api-reader.md) §7 and its amendment of 2026-11-29 give the cause (I129, I132). Each other rule of §4 to §6 stands.

## Amendment (2026-11-29, I139) — the apply closes a PLANNED event in one write

**Source:** `doc/plans/event-status-planned-to-completed-2026-11-29.html` rev 3, signed Q1 A to Q5 A. [ADR-077](077-event-lifecycle-season-skeletons.md), amendment of 2026-11-29, gives the change of the transition validator.

- §6: the apply sets COMPLETED on a PLANNED event in one write. Before the change, the validator refused the pair. Thus an event of which the rule kept nobody of ours stayed PLANNED, because the apply wrote no result and so no IN_PROGRESS (`PPS2s-2026-2027`, CERT run record 19).
- §7, "Implemented": the validator's pairs now include PLANNED → COMPLETED, and `lifecycle.steps()` gives one write. PLANNED no longer steps through IN_PROGRESS.
- Each other rule of §6 and §7 stands. The apply still sets IN_PROGRESS on a COMPLETED event before it writes a correction. A plan with no tournament for an event that holds results still raises `PROMOTE_PLAN_EMPTY`.

Tests: pgTAP STATUS.PC.01–04 (`147_planned_to_completed.sql`). Pytest: PROMO.LIFE.10 and PROMO.LIFE.12.

## Amendment (2026-12-05, plan fixes-after-munich-trial, D7 A) — `plan_check` gives the plan the sources and the content of the run, and `gate --no-record` writes nothing on LOCAL

**Source:** `doc/plans/fixes-after-munich-trial-staging-report-ophardt-reader-tools-2026-12-05.html` rev 3, signed by the user in chat on 5 December 2026 ("D3 B D4 B rest as recommeded go") (findings F6 and F8, decision D7 A).

- **`plan_check` (F6).** The plan half called `plan_event` with no sources and no content. For an engine with no finished signal, promote's plan takes a source bracket when the CERT run took the same content ([ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §1). With no content, no source bracket was final. `plan_check live` now saves the result slots and URLs that its run read, and the key and the hash of each source bracket. `plan_check plan` gives them to `plan_event`, as `replay` gives the record of the CERT run. A state file of an earlier version has none, and the plan half works as before. Tests: PLANCHK.01–02 (`python/tests/test_promotion_plan.py`, `python/tests/test_route_international.py`).
- **The gate switch (F8).** `gate --target local --no-record` made a LOCAL transport that writes. Thus the read-only call wrote the gate record of the run. The switch now makes the LOCAL transport read-only, as it makes the CERT transport. Test: GATE.LOCAL.01 (`python/tests/test_promotion_gate.py`).
- **The rehearsal of promote.** `replay --prod-target local` reads the run from CERT (§6). Thus the LOCAL rehearsal of promote comes after the CERT run. The Operator Runbooks page of the handbook says so.
- **Unchanged.** `replay`, the apply and the checks of the gate.

## Amendment (2026-12-06, by ADR-124) — the run record, the gate, promote and the daily close in the diagrams of ADR-124

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` rev 5 (section 08), signed by the user in chat on 6 December 2026 ("I accept it. all decisions as recommended. proceed"). The user signed the text of ADR-124 in chat on 6 December 2026 ("Yes, sign ADR-124").

The daily close works at the time of its run. In the safe delay window of FencingTimeLive it says that the event waits. It sends the error of a weapon absent from the source on the next morning. A refusal of promote has a kind, and the ledger keeps it. [ADR-124](124-results-delay-of-fencingtimelive.md) has the rule of the delay and its eight diagrams. These are the diagrams of this record:

<p><img src="../assets/diagrams/results-times.svg" alt="When a final bracket reaches the results sync, before and with ADR-124" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-1.svg" alt="The results sync on the day of a FencingTimeLive event" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-2.svg" alt="The results sync on the day after a FencingTimeLive event" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-ingest-run-sequence.svg" alt="The command ingest: one recorded run that writes CERT" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-promote-sequence.svg" alt="The command promote: a second run that writes PROD" style="max-width:100%"></p>

## Amendment (2026-12-08, by [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md)) — the audit log has readers, and old machine rows are in files

The section on the alignment says: "Nothing reads the audit log back: nine functions write it and none reads it." That sentence was not correct on 8 Dec 2026 (issue I1 of the plan).

Five readers use the audit log: `fn_calendar_apply_fields`, `fn_event_details_set_at`, `fn_clear_calendar_results_links`, `fn_align_fencers_to` and `_details_set_sql` of `python/pipeline/promote.py`. They read protected rows, which stay in the table ([ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md) §3).

The alignment still gives each audit row of the table the new fencer ID. It does not change the archive files. A file can thus hold an old fencer ID of CERT. The one ALIGN_TO_PROD audit row keeps the map of old and new IDs, and it is a protected row.

Before 8 Dec 2026 the alignment wrote old audit rows 190,917 times on CERT. That left 132 MB of free space. After ADR-125 the table holds few old rows, so a later alignment leaves little free space.

## Amendment (2026-12-19, FR-198) — the plan links the entries of the event

**Source:** `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 3, release 4, section 08 (signed by the user in chat on 19 Dec 2026, "Sign rev 3"). The ADR-079 amendment of the same date gives the rule of the link. The user signed this amendment on 19 Dec 2026 ("Sign, D1 = A"). Build report `doc/plans/ingest-links-entry-to-fencer-build-report-2026-12-19.html`.

- **§6, one more operation.** For an event with entries, the run records `link_event_registrations {op, id_event}` after the results. The operation names no entry, because `fn_replace_event_registrations` gives the CERT entries new ids, and the entry ids of CERT and PROD differ. The apply checks the event and calls `fn_link_event_registrations` on its own database. Its answer gives the count of linked entries (key `linked`), and the job log of the ingest and of promote names it. An event with no entry gets no operation, so its plan stays as before.
- **§6, the skip.** The operation runs on a skip too, with the record operations of the event. Thus PROD gets the links when it already holds the results of the run.
- **§4, a second promote of one run.** The part `registrations` of the input fingerprint holds the fencer of each entry. The first promote compares PROD's open entries with the open entries that the CERT run read, and it passes. After the first promote, PROD's entries hold their fencers. A second promote of the same run then stops with `PROMOTE_INPUT_CHANGED: registrations`. The way out is the way of each changed input: ingest again, then promote the new run. The ingest again copies PROD's linked entries to CERT first.
- **§4, the run record keeps the count (D1 A).** Before a CERT run closes, `fn_ingest_run_set_linked` writes the count of the apply. The column is `tbl_ingest_run.int_linked_entries`. The promote ledger `jsonb_promote` keeps the key `linked`, and a refusal keeps none. The staging report has the line "Entries linked to their fencer (FR-198)".
- **Unchanged.** The gate compares the input that the run recorded with PROD. It does not compare the current entries of CERT. The result fingerprint holds no entry.

Tests:

- pgTAP ENTLINK.05 (`164_link_event_registrations.sql`): the first run links the entries through the plan, a skip links them, and a plan for a different event stops.
- pgTAP and pytest ENTLINK.10: the count in the answer and the job log.
- pgTAP ENTLINK.11 and pytest ENTLINK.12: the run record, the ledger and the staging report.
- Pytest ENTLINK.07 (`python/tests/test_link_event_registrations.py`) and EVENT_HEADER_04 (`python/tests/test_event_header_weapons.py`): the recorder writes the operation, and `apply_plan` applies it.

## Amendment (2026-12-19, FR-196) — the participation list is a record operation, and the refresh reads the switch of PROD

**Source:** `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 2, release 2 (signed by the user in chat on 19 Dec 2026, "Sign"), and D1 = A and D2 = A of `doc/plans/participation-list-source-facts-2026-12-19.html` (signed 19 Dec 2026). [ADR-131](131-participation-list-of-an-event.md) gives the decision. The user signed this amendment on 19 Dec 2026 ("Sign rev 4 and the three amendments").

- **§6, one more record operation.** For an event with our registration on PROD, the run records `replace_event_participants {op, id_event, rows}` after the results. The apply writes the participation list of the event with `fn_replace_event_participants`, on CERT and on PROD. The operation runs on a skip too. Thus the ingest again of a completed event writes the list and changes no result.
- **§2, the refresh reads one more fact of PROD.** In its read-only transaction, the refresh reads the registration switch of the event on PROD. It writes that switch as a fact of the target (`fn_set_event_registration_on_prod`, table `tbl_event_registration_on_prod`). It writes no switch: the switch of CERT is off by design (migration `20260902000002`).
- **§9, the LOCAL mirror.** The mirror copies the participation list of each PROD event, with the entries.
- **Unchanged.** The input fingerprint and the result fingerprint hold no row of the list. The gate does not read it.

Tests: pgTAP PLIST.25–28 (`165_event_participant.sql`), pytest PLIST.15–17, 31–33 and 37.
