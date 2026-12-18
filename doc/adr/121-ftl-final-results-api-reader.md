# ADR-121: FencingTimeLive Is Read Through Its Final Results API, and a Weapon in the Results Joins the Event

**Status:** Accepted (the user signed plan rev 8 on 2026-11-28 and rev 9 on 2026-11-29, and decided Q21 B, I105, I106 and Q22 A on 2026-11-29). The words of each sign-off are in section 06 of the plan. Implemented test-first on branch `claude/ftl-results-api-reader`. Released on 2026-11-29 (main `4e612d7e`; CERT and PROD at that commit). Amended on 2026-11-29 (§7: a renamed event passes the gate and the apply; I129, I132), implemented test-first and released on 2026-11-29 (main `c1964271`; CERT and PROD at that commit). **Amended 2026-12-04 (FR-186):** the hours of an FTL event in the results sync (finding N1). Built test-first and released to CERT and PROD on 2026-12-04 (main `20bc90f2`, CI run 47290142620, Release run 47290495885). **Amended 2026-12-06 by [ADR-124](124-results-delay-of-fencingtimelive.md) (released to CERT and PROD on 2026-12-06, main `0a2e6ab3`):** the delay of FencingTimeLive (see the amendment of that date).

**Amendment of 2026-12-17 (§4):** the kept list has eight fields of each entry. The reader and the database function have the same list of fields. The user signed it with the fix plan in chat on 2026-12-17 ("Sign, D1 = A, D2 = A"). It is released to CERT and PROD on 2026-12-17 (main bc7e2af5, CI run 50158163947, Release run 50158712142).

**Date:** 2026-11-29

**Supersedes:** [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) G52 A (the route reads only the listings of the weapons of the event). §6 of this record replaces it. The rest of ADR-119 stands, with the amendments below.

**Amends:** [ADR-120](120-ftl-read-cap-and-reused-session.md) (§1, §3), [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) (§1, G44 A, §4), [ADR-108](108-promote-replays-verified-cert-ingestion.md) (§7, the plan, promote), [ADR-105](105-international-results-keep-source-bracket.md), [ADR-050](050-unified-ingestion-pipeline.md), [ADR-029](029-tournament-url-auto-population.md), [ADR-089](089-event-weapons-and-card-header.md), [ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md), [ADR-087](087-pzsz-senior-calendar-source.md) (§2), [ADR-081](081-cert-prod-event-reconciler.md), [ADR-075](075-staging-report-fragment-channel.md) (I115, I117). Each amended record has its own amendment section.

**Relates to:** [ADR-046](046-pew-weapon-suffix.md) (the code letters), [ADR-096](096-no-bracket-stubs-before-results.md) (`fn_rebuild_tournament_codes`), [ADR-043](043-evf-event-allocator.md) (the EVF sync and an event with results), [ADR-068](068-ftl-www-host-and-session-cache.md) (the old reader), [ADR-106](106-international-intake-by-identity-nationality-per-season.md) (a fencer out of our fencer table), [ADR-117](117-results-links-admin-only.md) (the stored URL text), [ADR-083](083-server-enforced-authorization.md) (closed to `anon` and `authenticated`), [ADR-036](036-prod-export-local-mirror.md) (the PROD seed export).

**Source:** `doc/plans/ftl-results-api-reader-2026-11-27.html` (rev 12), `python/scrapers/ftl_source.py`, `python/scrapers/ftl_api.py`, `python/pipeline/promotion/run_record.py`, `python/pipeline/promotion/cert_apply.py`, `python/pipeline/promotion/replay.py`, `python/pipeline/promotion/gate.py`, `python/pipeline/promotion/lifecycle.py`, `python/pipeline/promotion/close.py`, `python/pipeline/promotion/results_sync.py`, `python/pipeline/source_identity.py`, `python/pipeline/promote.py`, `supabase/migrations/20261129000001_ftl_api_ledger_and_kept_events_list.sql`

## Context

FencingTimeLive (FTL) refused the sign-in of the pipeline two times in November 2026. Since 4 Nov 2026 the switch `FTL_READS` is `off`, and no run reads an FTL page ([ADR-120](120-ftl-read-cap-and-reused-session.md)). On 27 Nov 2026 Fencing Time offered its paid Final Results API, and the user accepted it. The user, 28 Nov 2026: "the sccrape reader is OFF the API reader is on. the pipeline needs to work through the API do it!!"

Three tests with real data gave the facts (28 Nov 2026, 143 requests in all):

- **The IDs.** The ID in an FTL URL is the ID of the API, for an event and for a listing.
- **The result.** PPW1-2026-2027 through the API gives the result that CERT holds: 25 tournaments, 102 results, each place, each points value and each age category.
- **The names.** The API gives the surname in title case, and the page gives capital letters. The age mark of our seed form is in `last_name`, and the parser of the pipeline reads it (102 of 102).
- **The pool rounds.** The pool round of all participants of an SPWS event has `gender` = Mixed (3 of 3). The joint pool round of an EVF event has one fencer at place 3, and a direct elimination has two (6 of 6, 11 of 11).
- **A listing with no status Finished.** It is not in the response, and each request about it gets HTTP 403. Budapest 2026 (PEW3ef-2026-2027) has 9 such listings of 29. Thus 8 listings of épée are absent, although each is a complete bracket (I79).
- **A weapon that the event does not have.** Budapest has listings of sabre, and the event had the weapons épée and foil.
- **No person data.** The API gives no birth year, no age category and no key of a person.

These facts break two rules of the old design. A listing that is not final held its event open (ADR-119 G44 A), but the API does not show such a listing. A run read only the listings of the weapons of the event (ADR-119 G52 A). The user wants each weapon of the source (28 Nov 2026): "if there are Sabre events, it means we ingest Sabre as well, we do not skip a turnament we ingest everything".

## Decision

### 1 · One reader contract, two readers, and the FTL_API reader is in use

- `python/scrapers/ftl_source.py` holds the reader contract. Its operations are `tournament_events_list(url)`, `listings(url)`, `has_direct_elimination(uuid)`, `joined_listing_has_direct_elimination(uuid)`, `results(uuid)` and `event_identity(url)`. Each operation gives the internal schema (`python/pipeline/ir.py`) or the type `SourceIdentity`.
- Two readers implement the contract. The old reader reads the pages, as before. The FTL_API reader (`python/scrapers/ftl_api.py`) reads Get Tournament Events, Get Event Fencers, Get Event Results and Get Tournament by ID. The functions of before keep each rule of a row: `ftl.parse_json`, `vcat_marker.py` and the skip rules of `parse_event_schedule`.
- Each of the 18 places that read FTL reads through the contract (Q6 B). The guard test FTL.GUARD.01 proves that no file out of `python/scrapers/` opens the old reader.
- Three functions need a page. P1 checks a results page, P2 reads the date on one results page, and P3 reads the bout pages of team matches. With the FTL_API reader they send nothing: P1 gives "not checked", P2 gives no date, and P3 stops with a clear message.
- `ftl_source.configured_source()` gives `final_results_api`. On LOCAL, the variable `FTL_SOURCE=web_scrape` names the old reader for one run, and a run on GitHub Actions refuses that variable. No database row names the reader (Q11 B): a change of the reader is a release.
- The key and the base URL are the repository secrets `FTL_API_KEY` and `FTL_API_BASE`, and the `.env` file of a checkout on LOCAL. Nine steps of eight workflows get them. With no key, a run stops before its first request. An error names the request and the HTTP status only, and never the key, the base URL or a fencer.
- The old reader stays in the code, and `FTL_READS` stays `off`.

### 2 · A final listing, and the two ways of a pool round

- A listing of the response is final, because the API gives a listing only with the status Finished (03.4 of the plan). The user gave a different rule: "if the result list has number one result it means it is equal to FINISHED". That rule needs the results of a listing with no status, and the API refuses them.
- **SPWS:** an entry with `gender` = Mixed is the pool round of all participants, and the route skips it. The name rule of before agrees.
- **EVF:** the name of a joint pool round gives two or more age categories ("Vet-40-50" is V1 and V2, INTL.SCHED.05b). Its results have one fencer at place 3, and the route skips it (Q12 A). The route reads each listing of one age category.
- **PZSz and FIE:** the rules of before. No test with real data saw a pool round of these organizers.

### 3 · One form of the hash for the two readers

For one listing, the two readers give a different case of the surname and a different row ID. For a shared place, the sequence of the rows can differ too. Thus `run_record.py` has one canonical form (I88, the user: "so what? fix it."):

- **A listing:** its ID, its canonical name, the direct elimination flag, and each row. A row has the place, the canonical name of the fencer, the country, the excluded flag and the age mark. The rows are in the sequence of place, then name, with no row ID.
- **The Tournament Events List:** the ID and the canonical name of each kept entry and of each skipped entry. Each group is in the sequence of the ID, with no reason text.
- **A canonical name:** the case folded, one space between two words, and no apostrophe (`canonical_name`).

A real change still changes the hash: a place, a letter of a name, a country, a new row or a new entry.

### 4 · The requests

- The FTL_API reader draws each request from the ledger of ADR-120 §1, in its own column `int_api_requests`, before it sends the request. Its cap is 1200 requests a day (Q5 A). The old reader keeps its cap of 120.
- One second goes between two requests, and one run stops at 200 requests. The reader sends no cookie of a response with a later request.
- The document of the API asks for a minimum of 15 minutes between two requests for the Tournament Events List of one event. The reader never waits (Q2 B). It keeps the last response of each event with its time on CERT (`tbl_ftl_events_list`). While that response is younger than 15 minutes, the reader gives it again (Q17 A, the user: "A, keep it").
- The kept response is master data: eight fields of each entry, and no fencer. The fields are event_id, name, gender, finished, date, weapon, age and size. The field age is the age text of the entry, and the field size is its competitor count. The content validation of ADR-130 reads the two. The reader and the database function that keeps the list have the same list of fields, and a test compares the two lists. The table is on CERT only, and the PROD seed export never names it. (Amendment of 2026-12-17. The text until then: six fields of each entry.)

### 5 · A weapon of the event that is absent from the source

- The weapons of the event in `tbl_event` are the expectation (Q13 A). A weapon of the event with no listing that the run read acts as a listing that is not final. It holds the event IN_PROGRESS through the day after the end date. Then the event completes, and the daily close names the weapon. The name of the state is "absent from the source".
- The user, 29 Nov 2026: "this is an error state for us". Each CERT ingest that finds the state sends a Telegram error, also during the event (Q21 B). The daily close sends it each morning that it holds the event, and on the morning that it completes the event. The error gives the weapon, then the date: through which day the event waits, or that the event is COMPLETED without the weapon.
- The error stops nothing. The user, 29 Nov 2026: "send a Telegram error. let the admin look. but make sure you accept ALL data that comes regardless of what you expect". The ingest takes each listing that the source gives.
- The status rule stays as built (Q20 A). A fallback for the absent results is a separate plan, later.

### 6 · A weapon in the results that the event does not have

- The route reads each listing of the source (Q14 A). If a second event holds one of the same result URLs and names the weapon, the listing belongs to that event (`fn_events_sharing_a_link`). The stored URL text stays as a person entered it (Q19).
- Else the weapon joins the event (Q18 B, the user: "add sabre and change the event code to reflect it"). A code with the weapon letters of [ADR-046](046-pew-weapon-suffix.md) gets the letter in its sequence: PEW3ef-2026-2027 becomes PEW3efs-2026-2027. A code with no letters keeps its code, and only the weapons change ([ADR-089](089-event-weapons-and-card-header.md), amendment of 2026-10-06).
- The plan of the ingest gets a first operation, `set_event_weapons`: the event, the old code, the new code and the weapons. `fn_promote_event_apply` applies it through `fn_set_event_weapons`, on CERT in the ingest and on PROD when promote replays the run. The function writes the code and `arr_weapons` together and rebuilds the codes of the tournaments (`fn_rebuild_tournament_codes`, [ADR-096](096-no-bracket-stubs-before-results.md)). Thus pgTAP 71.5 stays true: the weapons agree with the letters of the code.
- `fn_set_event_weapons` refuses six cases: an event that does not exist, no weapons, a code that moved, and a code that the weapons do not give. It also refuses a weapon removed, and a new code that a second event or a record holds. A code of a second event stops the CERT ingest before a write, and Telegram names the two events.
- The EVF sync adds the weapons of the stored results of an event to the weapons that EVF publishes (I102). Without this, it wants the old code again, and for an event with results it stops ([ADR-043](043-evf-event-allocator.md)).
- With no override file of the new code, `load_for_event` takes the file of the old code.

### 7 · The code of the event after the change (Q22 A)

- `fn_set_event_weapons` gives the new code to each record of the event. These are the run records (`tbl_ingest_run`), the sightings (`tbl_listing_sighting`) and the row of the results sync (`tbl_results_sync_event`). The run keeps the change in `jsonb_listings.event_weapons`: the old code, the new code, the weapons and the added weapons.
- After the apply, the CERT ingest uses the new code. It gives the new code to the promote job and the outcome job of `ingest-event.yml` (output `event_code`).
- The gate reads the run on CERT by the new code, and PROD by the code that PROD holds. Promote finds the PROD event by the new code, else by an old code. The replay then gives PROD the new code.
- One rule gives the old codes of an event, the latest first (`run_record.old_codes_sql`, I110). A later CERT run before promote gives no new code, but an earlier run keeps the old one. With no old code, the gate and promote send no extra read to PROD.
- In the results sync the ingest is quiet. Thus the message of the sync gives the weapon, the old code and the new code (`cert_apply.change_text`). It has the text of a manual ingest.
- **(a)** When the event mirror gives a PROD event a new code, it also rebuilds the codes of its tournaments (`fn_mirror_events_to_prod`). **(b)** `promote.py --mode calendar` finds a PZSz event on PROD by its PZSz ID, as it finds an EVF event by its EVF calendar ID ([ADR-087](087-pzsz-senior-calendar-source.md) §2).
- The part `event` of the input fingerprint holds the code. The gate and the apply on PROD hash the event of PROD with the code that the CERT run hashed (`txt_input_event_code`). Thus a later CERT run before promote passes. The run that gave the new code also passes after the event mirror gave PROD the new code (amendment of 2026-11-29).

### 8 · An event with no weapons has each weapon (I105)

The user, 29 Nov 2026: "An event with no weapons means ALL WEAPONS." The one Python reader of the weapons of an event (`source_identity.event_weapons`) gives `arr_weapons`, else the letters of a PEW code, else EPEE, FOIL and SABRE. The column stays blank, and the site shows the event as before.

## Alternatives considered

1. **Keep the page reader, with a lower cap.** Rejected: FTL refused the sign-in two times under a cap (ADR-120), and Fencing Time offered the API for this use.
2. **A row on CERT that names the reader in use (Q4 A of rev 6).** The user rejected it on 28 Nov 2026 (Q11 B). No row can drift from the code, and a change of the reader is a release.
3. **A reader that waits 15 minutes (Q2 A).** Rejected (Q2 B). The user: "we agreed not to wait 15 minutes". The kept response serves the reads of those 15 minutes.
4. **Read the weapons of the event only (ADR-119 G52 A).** Rejected by the user on 28 Nov 2026: "we ingest everything". The second event on one FTL record, the cause of G52 A, gets its listings through `fn_events_sharing_a_link`.
5. **Add the weapon and keep the code (Q18 A).** The user chose Q18 B. The code must show its weapons, as pgTAP 71.5 checks.
6. **Each run record keeps the code that it opened with (Q22 B).** The example of 03.13 showed the fault. Promote and the gate read the run by its code. After the apply CERT holds only the new code, so promote of either code stops.
7. **Complete an event with an absent weapon in silence.** Rejected by the user: an absent weapon is an error state, and the admin gets a Telegram error.

## Consequences

- **New files:** `python/scrapers/ftl_source.py`, `python/scrapers/ftl_api.py`, the migration `20261129000001_ftl_api_ledger_and_kept_events_list.sql`, and pgTAP 142, 143 and 144.
- **New test files:** `test_ftl_api_reader.py`, `test_ftl_old_reader_record.py`, `test_route_domestic_api.py`, `test_admin_tools_api.py` and `test_review_tools_api.py`. Also `test_hand_tools_api.py`, `test_run_hashes.py`, `test_ftl_api_ledger_and_kept_list.py` and `test_event_header_weapons.py`.
- **The tests of the old reader** have the mark `old_reader`. They read through the old reader, as `FTL_SOURCE=web_scrape` does on LOCAL. FTLOLD.00 to FTLOLD.18 record the requests of the old reader at each of the 18 places, from saved pages.
- **The first comparison after the release.** A CERT run from before the release holds the old form of the hash. For an event that is open at the release, the first comparison says "changed". One more ingest and one more promote follow, and no result changes.
- **The doc/overrides file** `PEW3ef-2026-2027.yaml` goes into the release (I106). Each ingest of Budapest reads it, on CERT and on PROD.
- **Not tested with real data:** team data, an excluded fencer and a fencer with no place. No test ran a full ingest of a PZSz event or of an FIE event through the API.
- **Found by the LOCAL proof and fixed here** (plan rev 14, Q24 A). The message of the post-commit flow of an event was `event committed: []` (I115). The texts of the gate named CERT in a LOCAL run (I116). Git did not ignore the reports of an event in `doc/staging/` (I117). The amendments of ADR-075 and ADR-108 record the fixes.
- **Defects found and not fixed here:** `ingest_cli._ftl_has_direct_elimination` and `ingest_cli._FTL_DATA` have no user in the product code (I92). A branch of `check_event_sources` never runs after §8 (I109). Each removal waits for the word of the user.

## Open items

- **The 9 listings of Budapest with no status Finished (I79).** The user wrote to Fencing Time on 28 Nov 2026. If the reply changes what the API gives, a new revision of the plan takes it.
- **The fallback for the results of an absent weapon.** The user, 29 Nov 2026: "we will be implementing a fallback plan to overcome this API limitation". It is a separate plan.


## Amendment (2026-11-29, by ADR-122) — a listing without the status Finished, from a local file

[ADR-122](122-listings-from-local-files.md) amends §2. A listing without the status Finished is absent from the API. When the operator writes a local file of its final ranking, the run reads it beside the listings of the API. If the API gives the listing later, the API listing wins, and Telegram names the file (Q3 A).

## Amendment (2026-11-29, plan renamed-event-gate-mirror-dry-run-and-report) — a renamed event passes the gate and the apply

**Source:** `doc/plans/renamed-event-gate-mirror-dry-run-and-report-2026-11-29.html` rev 4, signed Q1 A and Q4 A.

On 2026-11-29 the gate stopped a later CERT run of `PEW3efs-2026-2027` on `input.event` (I129). Section 7 said that this case passes. It also said that the case of the mirror first stops one time. The part `event` of `fn_event_input_fingerprint` hashes the code, so the two cases had one cause. The apply on PROD compares the same part (I132).

- `fn_event_input_fingerprint(p_event_code, p_as_code DEFAULT NULL)`: with `p_as_code`, the part `event` hashes that code in place of the code of the row. Each other part stays as it was.
- The run record keeps the code that its input hashed, `tbl_ingest_run.txt_input_event_code`. For a run from before this amendment, that code is the old code of its own rename, else its event code (`run_record.input_event_code`).
- The gate reads PROD with that code when it differs from the code on PROD (`gate.prod_input_sql`). With no difference, the read is the same as before.
- The replay sends that code as the key `as_code` of `p_expected_inputs` (`replay.expected_inputs`). `fn_promote_event_apply` then hashes the event of PROD as that code. The function keeps its arguments, so an apply before the migration ignores the key.
- A different date, season, prior event or source override still stops the gate and the apply (INPUT.ASCODE.03).

pgTAP tests: INPUT.ASCODE.01–06 (`supabase/tests/145_input_fingerprint_as_code.sql`). pytest tests: GATE.RENAME.01–05 (`python/tests/test_event_header_weapons.py`). Migration: `supabase/migrations/20261129000002_renamed_event_input_and_mirror_dry_run.sql`.

## Amendment (2026-12-04, FR-186) — the hours of an FTL event in the results sync (finding N1)

**Source:** `doc/plans/results-sync-hourly-only-on-event-days-2026-12-02.html` rev 3, section 02 (fact T6) and Q6 A, signed by the user in chat on 4 December 2026 ("All as recommended").

The plan of this record, `doc/plans/ftl-results-api-reader-2026-11-27.html` (section 03.8 and Q3 A, signed on 28 November 2026), said:

> The results sync reads an event with a FencingTimeLive URL at 20:13 UTC on each day of the event. It reads one more time at 08:13 UTC on the day after the end date.

This record did not carry that rule, and the code did not have it: the select kept the four hours of [ADR-120](120-ftl-read-cap-and-reused-session.md) §3. The plan of FR-186 records this gap as finding N1 (4 December 2026), and the user chose one rule for all events instead (Q6 A).

- **The rule now.** An event read only from FencingTimeLive follows the cycles of every other event. These are the hourly cycles on a day with an event, and the morning cycle on every day ([ADR-119](119-partial-ingest-promote-and-organizer-registry.md) and ADR-120, amendments of 2026-12-04).
- **Replaced.** Q3 A of the plan: the evening read at 20:13 UTC and the morning read on the day after the end date.
- **Unchanged.** §1 and its cap of 1200 requests a day stay (Q7 A). The Tournament Events List stays on CERT for 15 minutes. Every other part of this record stays.
- **Release.** Built test-first and released to CERT and PROD on 2026-12-04 (main `20bc90f2`, CI run 47290142620, Release run 47290495885).

## Amendment (2026-12-05, plan fixes-after-munich-trial, D6 A) — the sentence about a person at the event is for FencingTimeLive only

**Source:** `doc/plans/fixes-after-munich-trial-staging-report-ophardt-reader-tools-2026-12-05.html` rev 3, signed by the user in chat on 5 December 2026 ("D3 B D4 B rest as recommeded go") (finding F4, decision D6 A).

The error of §5 has two sentences. The second is "A person at the event possibly did not mark its tournaments finished." That cause is true for FencingTimeLive only: its Final Results API gives a result only with the status Finished (§2). The three callers sent the two sentences for each results engine.

- **The rule now.** A run that read a FencingTimeLive link sends the two sentences, as before. A run that read no FencingTimeLive link sends one sentence: "{code}: the source gives no source bracket of {weapon}, a weapon of the event." The line with the date follows in each case. `lifecycle.reads_ftl` reads the sources of the run record. A run record with no sources is a run of the domestic route, which reads FencingTimeLive.
- **The three callers.** The CERT ingest (`cert_apply.absent_error`), the daily close (`close.Absent`) and the cycle line of the results sync.
- **Unchanged.** The time of the error, the status rule, and the rule that the error stops nothing.
- Tests: FINAL.WPN.13–14 (`python/tests/test_results_finality.py`, `python/tests/test_results_sync.py`).

## Amendment (2026-12-06, by ADR-124) — the delay of FencingTimeLive, an empty list, and the time of the error of §5

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` rev 5 (section 08), signed by the user in chat on 6 December 2026 ("I accept it. all decisions as recommended. proceed"). The user signed the text of ADR-124 in chat on 6 December 2026 ("Yes, sign ADR-124").

The Final Results API gives a tournament about 13 hours after its final (measured on 6 December 2026). The rule of FencingTime is 12 hours. A tournament in the delay is absent from the list, and the list gives no finish time.
- **§2, a final listing.** The reader contract gets the property `final_only`. The FTL_API reader gives final listings only, so an empty Tournament Events List is "nothing is final yet", not a wrong link. The old reader keeps its refusal of an empty page.
- **§5, the error of a weapon absent from the source.** For a run that read an engine with a delay, the error waits for the end of the safe delay window. The window ends at 14:00 Warsaw on the day after the end date. In the window, the CERT ingest, the cycle line and the daily close say that the event waits. The first cycle after the window sends the error one time. This replaces Q21 B for FencingTimeLive. A run of an engine with no delay sends the error as before.
- **Unchanged.** The status rule, the rule that the error stops nothing, the cap of 1200 requests and the 15 minutes of the kept list.

The rule is in [ADR-124](124-results-delay-of-fencingtimelive.md). Tests: DELAY.01 to DELAY.22 and READERS.01 (pytest), and pgTAP `supabase/tests/151_results_sync_delay.sql`.

<p><img src="../assets/diagrams/results-readers.svg" alt="Which reader reads which results link, and where each reader gives its output" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-ingest-sequence.svg" alt="The ingest of one event from its results links, as a sequence of calls" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-times.svg" alt="When a final bracket reaches the results sync, before and with ADR-124" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-1.svg" alt="The results sync on the day of a FencingTimeLive event" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-2.svg" alt="The results sync on the day after a FencingTimeLive event" style="max-width:100%"></p>

## Amendment (2026-12-17, by ADR-130) — the two rules of a pool round end, and the content decides

**Source:** [ADR-130](130-ingest-content-validation.md). The user signed plan `doc/plans/ingest-content-validation-plan-2026-12-16.html` rev 2 in chat on 2026-12-16 ("Sign as recommended") and the text of ADR-130 in chat on 2026-12-17 ("Sign ADR-130").

At the EVF circuit event of Łomianki (`PEW5efs-2026-2027`), the rule "`gender` = Mixed is a pool round" skipped 17 of 23 entries with results. 29 of the 35 entries had a field `gender` that disagrees with the name.

- **§2, superseded.** The SPWS rule (an entry with `gender` = Mixed) and the EVF rule (a name of two or more age categories with one fencer at place 3) end as rules.
- **§2, the rule now.** The run reads the fencers and the places of each final entry before it decides. An entry is a pool round when each of its fencers has a final place in a smaller entry of the same weapon and gender. The field `gender`, the field `weapon`, the field `age` and the name are hints. A hint that disagrees gives a warning.
- **§4, the requests.** Each run reads each final entry: one request for the list and two for each entry. The cap of 1,200 requests and the 15 minutes of the kept list are unchanged.
- **Unchanged.** §1, the status rule of §2, §3 and §5 to §8.

The rule is in [ADR-130](130-ingest-content-validation.md) §1 to §5. Tests: FTLAPI.05 (rewritten: the field `gender` is a hint) and FTLAPI.18 to FTLAPI.21, CV.C2 and CV.C3, INTL.CV. The tests of the two ended rules (FTLAPI.11, FTLSRC.05) are removed.

## Amendment (2026-12-17, plan kept-events-list-accepts-age-and-size) — the kept list has eight fields of each entry

**Source:** `doc/plans/kept-events-list-accepts-age-and-size-fix-plan-2026-12-17.html` rev 1, signed by the user in chat on 2026-12-17 ("Sign, D1 = A, D2 = A").

Release 1 of [ADR-130](130-ingest-content-validation.md) gave the reader two more fields of each entry: `age` and `size` (`KEPT_FIELDS` of `python/scrapers/ftl_api.py`). The function `fn_ftl_events_list_put` accepted the six fields of 2026-11-29 and refused the list. The first ingest after that release (`PEW5efs-2026-2027`, run 50113886910 of 2026-12-17) stopped when the reader gave the list to CERT. It sent one request and wrote nothing.

- **§4, the text now.** The kept response is master data: eight fields of each entry, and no fencer. The fields are event_id, name, gender, finished, date, weapon, age and size. The field age is the age text of the entry, and the field size is its competitor count. The content validation of ADR-130 reads the two. The reader and the database function that keeps the list have the same list of fields, and a test compares the two lists.
- **The function.** `fn_ftl_events_list_put` accepts the eight fields and refuses each other field. That guard keeps a fencer out of the kept list. Migration: `supabase/migrations/20261219000001_ftl_events_list_keeps_age_and_size.sql`.
- **One list in two places.** The list of fields is in the reader and in the function. FTLAPI.KEPT.08 reads the newest migration of the function and compares its list with `KEPT_FIELDS` (CI). FTLAPI.KEPT.09 gives the list that the reader makes to the function of the LOCAL database and reads it back. The pgTAP assertions 142.11, 142.11b and 142.11c hold the eight fields, a ninth field and the text of the refusal.
- **The message of a refused list.** `CertKeptLists` gives the sentence of the function (`FTL_EVENTS_LIST: …`) with the kind of the error. The sentence names fields only. For each other error the message has the kind only, as before (FTL.STORE.10, FTL.STORE.12).
- **Unchanged.** The 15 minutes, the table on CERT only, no fencer in the kept list, and §1 to §3 and §5 to §8.

**Released** to CERT and PROD on 2026-12-17 (main bc7e2af5, CI run 50158163947, Release run 50158712142). After the release, the function on CERT and the function on PROD accept the eight fields (read on 2026-12-17).

**Open, release 2 (signed D1 A and D2 A, own plan page):**

- The reader records the time of each request for the list on CERT before it sends the request.
- The refresh of an ingest stops while a fencer send is in progress.
