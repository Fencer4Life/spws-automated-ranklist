# ADR-124: A Results Engine Can Give a Final Bracket Late — the Delay of FencingTimeLive

**Status:** Accepted (proposed 2026-12-06). The user signed the plan in chat on 2026-12-06: "I accept it. all decisions as recommended. proceed" (decisions D1 A to D11 A of plan rev 5). The user signed this text in chat on 2026-12-06: "Yes, sign ADR-124". Built test-first on branch `claude/ftl-results-delay-read-after-the-delay`. Released to CERT and PROD on 2026-12-06 (main `0a2e6ab3`, CI run 47644992898, Release run 47645173939). The live proof waits for the next day of a FencingTimeLive event.

**Date:** 2026-12-06

**Amends:** [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) (§1 the engine contract, §4 the results sync, FR-186), [ADR-120](120-ftl-read-cap-and-reused-session.md) (§3 the hours of an FTL event), [ADR-121](121-ftl-final-results-api-reader.md) (§2 a final listing, §5 the error of a weapon absent from the source: Q21 B for an engine with a delay). Each amended record has its own amendment section. Ten more records get an amendment with the diagrams of this record: [ADR-025](025-event-centric-ingestion-telegram.md), [ADR-108](108-promote-replays-verified-cert-ingestion.md), [ADR-113](113-ingest-and-promote-carry-every-organizer.md), [ADR-105](105-international-results-keep-source-bracket.md), [ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md), [ADR-112](112-pzsz-start-lists-are-stored-inputs.md), [ADR-122](122-listings-from-local-files.md), [ADR-050](050-unified-ingestion-pipeline.md), [ADR-028](028-evf-calendar-results-import.md), [ADR-067](067-structural-pool-only-skip-unified-xml-ingest.md).

**Relates to:** [ADR-108](108-promote-replays-verified-cert-ingestion.md) (§7 the lifecycle of an event and the daily close), [ADR-036](036-prod-export-local-mirror.md) (no new table), [ADR-083](083-server-enforced-authorization.md) (each function stays `service_role` only).

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` (rev 5), `doc/plans/results-readers-ftl-api-ophardt-engarde-4fence-2026-12-06.html` (rev 5), `python/pipeline/international_sources.py`, `python/pipeline/promotion/lifecycle.py`, `python/pipeline/promotion/results_sync.py`, `python/pipeline/promotion/cert_apply.py`, `python/pipeline/promotion/close.py`, `python/pipeline/promotion/replay.py`, `python/pipeline/ingest_cli.py`, `python/scrapers/ftl_api.py`, `python/scrapers/ftl_source.py`, `supabase/migrations/20261206000001_results_sync_delay.sql`

## Context

The Final Results API of FencingTimeLive gives a tournament only once it is final ([ADR-121](121-ftl-final-results-api-reader.md) §2). It does not give it at the final. The facts:

- **The rule of FencingTime.** A result comes 12 hours after the finish (its mail of 28 Nov 2026, request 2546). The mail is on the mailbox page, not in this repository.
- **The measurement.** PPS2f-2026-2027: the finals ended at 16:43 and 17:03 UTC on 5 Dec 2026. The Tournament Events List was empty in 14 checks to 05:36 UTC. At 06:06 UTC it had the two tournaments: a delay of about 13 hours.
- **For each tournament.** On 5 Dec at 23:20 UTC one event had 3 finished tournaments and 1 entry in its list.
- **No clock.** An entry of the list has no finish time. A tournament in the delay is absent from the list. The list does not show it with `finished` false.
- **One measurement.** It is of one event in one time zone.

The code before this record did three wrong things with the delay:

1. The SPWS route and the PZSz route refused an empty list as a wrong link (`_require_listings`, `python/pipeline/ingest_cli.py`). In a cycle of the results sync, the run failed, and the sync paused the event.
2. The results sync took the event from its first day (`in_window`, `python/pipeline/promotion/results_sync.py`). Each of the 13 cycles of that day read an empty list.
3. The error of a weapon absent from the source went out during the event (ADR-121 §5, Q21 B). A CERT ingest, a cycle and the daily close of 04:17 UTC sent it. The last tournaments were not in the list yet, so the error was false.

The plan of ADR-121 had a correct idea on 28 Nov 2026 (Q3 A: one read in the evening, one on the morning after the end date). FR-186 replaced it on 4 Dec 2026 (Q6 A), before anybody knew the delay.

## Decision

The diagrams of this section are the eight diagrams of the plan (D5 A). Each is a file in `doc/assets/diagrams/`, written from the signed pages. They show one architecture: the flow, the times and the sequences.

<p><img src="../assets/diagrams/results-readers.svg" alt="Diagram 1: which reader reads which results link, and where each reader gives its output" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-times.svg" alt="Diagram 2: when a final bracket reaches the results sync, before and with this record" style="max-width:100%"></p>

### 1 · The delay is a fact of the engine contract

`Engine` (`python/pipeline/international_sources.py`, line 139) gets a second fact: `delay_hours`, the hours after the final within which the engine possibly gives no final bracket yet. FencingTimeLive has 14 (D1 A: the measured 13 hours and one hour of margin). Each of the six other engines has 0. An engine has no delay until a measurement gives it one. The handbook engine table has the same number (DELAY.01, DELAY.02).

### 2 · The safe delay window

The safe delay window of an event ends `delay_hours` after the start of the day after its end date, on the clock of Warsaw (DELAY.03). For FencingTimeLive it ends at 14:00 Warsaw, in winter and in summer (`lifecycle.delay_window_end`, `lifecycle.in_delay_window`). The window starts at the end of the last day, not at the final. A final at 18:00 thus has 6 more hours of margin.

### 3 · An empty list is "nothing is final yet" (D3 A)

The reader contract (`python/scrapers/ftl_source.py`) gets the property `final_only`. The FTL_API reader has `final_only = True`: its list gives final listings only, and an empty list means that nothing is final yet. The run of the SPWS route and of the PZSz route goes on, and it finishes with "nothing is final yet" (DELAY.08, DELAY.09, DELAY.11). The old reader has `final_only = False`: its schedule page lists each tournament also before it finishes, so an empty page is still a wrong link (DELAY.10). An answer of an unknown form is an error that names the request only (`ftl_api.entries`, DELAY.15). Thus no unknown form reads as an empty list.

### 4 · The results sync takes the event from the day after its first day (D2 A)

`in_window(row, day, delay_hours)` starts one day later when each link of the event is of an engine with a delay (`delay_of`: the shortest delay of the links). A link with no delay gives 0. The select puts such an event in `Selection.delayed` on its first day. The morning line names it with the cause: "PPW2-2026-2027 (from tomorrow: FencingTimeLive gives a result up to 14 hours after the final.)". The count of FR-186 omits it. The sync always takes a manual code (DELAY.04 to DELAY.07).

<p><img src="../assets/diagrams/results-delay-sequence-day-1.svg" alt="Sequence diagram: the results sync on the day of a FencingTimeLive event" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-2.svg" alt="Sequence diagram: the results sync on the day after a FencingTimeLive event" style="max-width:100%"></p>

### 5 · The error of an absent weapon waits for the end of the window (D4 A)

This replaces Q21 B of ADR-121 §5 for a run that read an engine with a delay. One function decides: `lifecycle.absent_error_due(listings, dt_end, now)`. It uses the longest delay of the engines that the run read (`delay_hours_read`). A run with no sources is a run of the SPWS or PZSz route, which reads FencingTimeLive. The three callers ask it:

- **The CERT ingest** (`cert_apply._send_absent_error`). In the window it sends an `info` text: "{code}: the source gives no listing of {weapons} yet. FencingTimeLive gives a result up to 14 hours after the final, so the event waits for it to {date} 14:00 Warsaw." After the window it sends the error of before (DELAY.12).
- **The cycle line** of the results sync. In the window the line ends with "⏳" and the same text. The first cycle after the window sends the error one time, also when the compare is unchanged (DELAY.12, DELAY.13). A cycle is the first when the last cycle of the event came before the end of the window (`_error_after_window`, `SyncSql.last_cycle`).
- **The daily close** (`close.Absent.due`). It works at the time of the run (`close_events(now=…)`). The close of 04:17 UTC on the day after the end date says that the event waits, and sends no error. The close of the next morning completes the event and sends the error (DELAY.12, FINAL.WPN.09).

A run that read only engines with no delay sends the error at once, as before (DELAY.14). The error still stops nothing, and the status rule does not change.

### 6 · Each message of a wait names the cause (D10 A)

A run with nothing final names the delay and the day from which the sync reads the event (`cert_apply.nothing_final_text`):

> "nothing is final yet in {code}: nothing was written (run {n}). FencingTimeLive gives a result up to 14 hours after the final. The results sync reads the event from {day} on."

A manual ingest sends it to Telegram as `info`. For an international event, the text also names the one way to a result in the window:

> "A result before then needs a local file of the listing (ADR-122)."

The SPWS route and the PZSz route read no local file ([ADR-122](122-listings-from-local-files.md) §2). Thus their texts do not name it (DELAY.17).

### 7 · Each scheduled cycle writes its count (D7 A)

FR-186 wrote the count of the events that a cycle takes for the morning cycle only. Thus on a day with an event the bot started each hourly cycle to 20 UTC, also after the last event was COMPLETED. Now each scheduled cycle that starts writes the count with `fn_results_sync_morning_count`. A manual run, a manual code, a dry run and a cycle that ends at once write none (DELAY.18). The migration changes the comment of the function only.

### 8 · The morning line names an event with no result (D8 A)

The select lists each PLANNED event of the active season with a link and an end date 2 to 7 days before the day (`Selection.no_result`). The morning line ends with "no result after the end date: {code} (ended {date})". It reads nothing and writes nothing (DELAY.19, DELAY.20).

### 9 · A promote refused for a changed source does not pause the event the first time (D11 A)

Promote reads the results engine a second time ([ADR-108](108-promote-replays-verified-cert-ingestion.md)), and a tournament can come between the two reads. `PromoteRefused` gets a `kind`. The refusal for a changed source has the kind `source_changed`. Each other refusal has the kind of its check. The ledger entry keeps the kind (`fn_ingest_run_promote`).

In a cycle, the first refusal of the kind `source_changed` records the new verdict `source_changed`. It pauses nothing, and the line says "the next cycle reads the event again". A second refusal of that kind in the next cycle pauses the event as before (DELAY.21, DELAY.22). This amends ADR-119 §4.

<p><img src="../assets/diagrams/results-ingest-run-sequence.svg" alt="Sequence diagram: the command ingest, one recorded run that writes CERT" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-promote-sequence.svg" alt="Sequence diagram: the command promote, a second run that writes PROD" style="max-width:100%"></p>

### 10 · Two corrections of the ingest report of 5 Dec 2026

- **R2:** `ftl_api.entries` (§3).
- **R4:** the print of a failed recorded run says where the message is: on the run's row, in Telegram, both, or in no record (`ingest_cli.message_place`, DELAY.16). A failed read opens no run, and a run with no Telegram token sends nothing.

The handbook and the amendments of the related records also have the two other sequences of the readers: the URL path and the draft path.

<p><img src="../assets/diagrams/results-ingest-sequence.svg" alt="Sequence diagram: the ingest of one event from its results links" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-draft-sequence.svg" alt="Sequence diagram: the XML ingest, from the files to the draft and to the commit" style="max-width:100%"></p>

## Alternatives considered

1. **The cycles of the first day with a silent empty list.** Rejected. 13 reads of an empty list on each day of an event use the day's count of ADR-120 for nothing. The error of an absent weapon still needs a time.
2. **Get Tournament Medals as a clock.** It has no delay, but it gives the medals of each country, not the tournaments. Rejected as a rule. D9 A keeps it for one more measurement of the delay.
3. **Two fixed reads (Q3 A of 28 Nov 2026).** Rejected. FR-186 has one rule of cycles for each event (Q6 A). The window gives the same result with those cycles.
4. **The old reader of pages.** Rejected: `FTL_READS` is `off` ([ADR-120](120-ftl-read-cap-and-reused-session.md)).
5. **13 hours or 16 hours (D1 B, D1 C).** 13 has no margin. 16 moves the error two hours later for no measured cause.
6. **Wait for the answer of FencingTime.** The user wrote to FencingTime on 6 Dec 2026. The number of §1 is safe until the answer comes, and an answer changes one number in one release.

## Consequences

- The results of a FencingTimeLive event reach the site on the morning after, from the cycle of 09:13 Warsaw (10:13 in summer). That is true for an SPWS event too. For an international event, a local file of the listing gives an earlier result.
- A missing tournament gives one error at the first cycle after 14:00 Warsaw on the day after the end date.
- **New:** the verdict `source_changed` in `ck_results_sync_last_verdict`, the field `kind` of `tbl_ingest_run.jsonb_promote`, and the eight diagram files in `doc/assets/diagrams/`.
- **Changed tests:** FINAL.WPN.09, FINAL.WPN.12, SYNC.CYCLE.05, SYNC.CYCLE.20, SYNC.SEL.05, SYNC.DAY.03, SYNC.BOT.01 and SYNC.DEDUP.02 test the rules of this record now. Each docstring names this record.
- **New tests:** DELAY.01 to DELAY.22 and READERS.01 (pytest), and pgTAP `supabase/tests/151_results_sync_delay.sql`.
- **Limit:** a late outcome job can miss the one error after the window. The daily close of the next morning sends it.
- **No change:** the 15 minutes of the kept list, the cap of 1200 requests, `FTL_READS`, the Telegram bot and each workflow.

## Open items

- **D9 A: one more measurement of the delay.** At the next FencingTimeLive event, with Get Tournament Medals as the clock, 80 requests at most, on the user's word.
- **I13: the delay of the five engines with no measurement.** CERT has no sighting of Engarde, 4fence, Ophardt, d'Artagnan or the results of EVF. The first event of each engine gives the time.
- **The answer of FencingTime.** When it comes, the number of §1 changes in one release.
