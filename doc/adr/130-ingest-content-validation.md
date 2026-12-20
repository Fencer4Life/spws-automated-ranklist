# ADR-130: The Content of a Source Decides What an Entry Is — the Content Validation of the Ingest

**Status:** Accepted. The user signed the plan in chat on 2026-12-16 ("Sign as recommended": D1 A, D2 A, D3 A, D4b A, D5 A, D6 A, D7 A, D8 A, D9 A). The user decided D4 in chat on 2026-12-16 with the words "DNF - did not finished. no result". The user signed this text in chat on 2026-12-17 ("Sign ADR-130"), with the place texts "DNS" and "DNQ" of a lone fencer as no result (§7). Release 1 was built test-first and released to CERT and PROD on 2026-12-17 (main a8d53ae5, CI run 50001409995, Release run 50001860941). The user signed two corrections of fact (K1, K2) and five readings of the build (R1 to R5) in chat on 2026-12-17 ("Sign, G1 = B").

**Correction K3 of 2026-12-17:** release 1 needed a migration for the kept Tournament Events List and did not have it. The user signed the correction in chat on 2026-12-17 ("Sign, D1 = A, D2 = A"). The fix is released to CERT and PROD on 2026-12-17 (main bc7e2af5, CI run 50158163947, Release run 50158712142).

**Amendment of 2026-12-17:** the age of a fencer in an entry with two age categories. The user signed it in chat on 2026-12-17 ("Sign both"). It is released to CERT and PROD on 2026-12-17 (main fe8e7cfe, CI run 50105540090, Release run 50106084711).

**Amendment of 2026-12-20:** one rule for each organizer, and the count at place 3 as a rule of EVF only (fix of issue I9). The user signed it in chat on 2026-12-20 ("Sign, D8 = A") with plan `doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html` rev 9, and decision D9 of rev 10 on the same day ("Sign, D9 = A"). It is released to CERT and PROD on 2026-12-20 (main 651bd265, CI run 50616146222, Release run 50616414294).

**Date:** 2026-12-16

**Supersedes:** [ADR-121](121-ftl-final-results-api-reader.md) §2, the two rules of a pool round (SPWS: the field `gender` = Mixed. EVF: a name of two or more age categories with one fencer at place 3). The other parts of §2 and §1, §3 to §8 are untouched. [ADR-053](053-evf-parity-gate.md), one sentence of its amendment of 2026-10-25: "A Polish result EVF lists that PROD does not hold is not reported".

**Amends:** [ADR-105](105-international-results-keep-source-bracket.md) (amendment of 2026-11-29: the content finds a joint pool round. §5.3: the route stores a FencingTimeLive entry with results whose name gives two age categories), [ADR-066](066-min-participants-ingestion-gate.md) (the walkover of the FTL parser: only an empty place), [ADR-053](053-evf-parity-gate.md) (the daily check compares in two directions), [ADR-120](120-ftl-read-cap-and-reused-session.md) §1 and §2 (the sign-in ended), [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) (G68 B: this record is the reading that G68 B waited for).

**Relates to:** [ADR-129](129-pol-result-gets-fencer-entry.md) (each row printed POL gets a fencer, so a check of "each POL row has a result" is possible), [ADR-124](124-results-delay-of-fencingtimelive.md) (an entry can be final late, so a pool round can wait for its direct elimination), [ADR-108](108-promote-replays-verified-cert-ingestion.md) (the run record, the gate and the promote, which read the new report), [ADR-113](113-ingest-and-promote-carry-every-organizer.md) (one route for each organizer), [ADR-047](047-vcat-invariant-trigger-and-splitter-consolidation.md) (the ranking counts a result in the fencer's category by birth year, unchanged), [ADR-076](076-pool-round-discard-and-listing-keep-rule.md) and [ADR-122](122-listings-from-local-files.md) (the page rule of a local file, unchanged in release 1), [ADR-028](028-evf-calendar-results-import.md) (the reader of EVF's results API).

**Source:** `doc/plans/ingest-content-validation-plan-2026-12-16.html` (rev 2, signed 2026-12-16). Evidence: `doc/plans/lomianki-event-summary-2026-12-16.html`.

## Context

The ingest of the EVF circuit event of Łomianki (`PEW5efs-2026-2027`, 12 and 13 December 2026) kept 6 of 23 entries with results. It gave no error and no warning. The promote sent the 6 tournaments to PROD, and the event got the status COMPLETED.

What the records show:

- **The rule that decided.** The FTL_API reader calls an entry "pool round only" when its field `gender` says "Mixed" (`python/scrapers/ftl_api.py:71`, `has_direct_elimination` at line 420). The route skips such an entry and does not read its results (`python/pipeline/international_sources.py`, `_de_only` at line 481, called by `_classify_ftl` at line 507).
- **The rule was for SPWS events.** The user gave it on 2026-11-28 with the words that it is "SPWS specific" and that EVF tournaments "do not have it". The build applied it on the international route too. That was a defect of the build.
- **The fields were wrong at the source.** The schedule of the event has 35 entries. 29 have a field `gender` that disagrees with the name. 14 have a field `weapon` that disagrees with the name. 22 have an empty field `age`. For example, "V3 Men's épée direct" has `gender` "Mixed" and `weapon` "Foil", and its results are a direct elimination of 23 fencers.
- **Nothing checked the result.** No check compared the fencers of the source with the fencers of the stored result. The run record names 29 skipped entries, each with the reason of a pool round.
- **The second source saw nothing.** The daily EVF check compares each PROD result with EVF's row. It does not report an EVF competition that PROD does not hold. That was a decision of 2026-10-25 ([ADR-053](053-evf-parity-gate.md)): "the identity intake decides whom PROD holds".

The content of the 35 entries, read through the FTL_API reader on 2026-12-16, gives a clear picture:

| Kind, from the fencers and the places | Entries |
| --- | --- |
| Holds results | 23 |
| Pool round: each fencer has a final place in a smaller entry of the same weapon and gender | 8 |
| One fencer with the place "DNF" | 4 |

EVF published the event on 2026-12-16 (event number 96 of EVF's results API, 20 competitions, 226 results). The 20 competitions are 20 of the 23 entries with results, with the same fencers and the same count. 226 of 226 results have the same place in the two sources. The other 3 entries with results are the entries of V0, and EVF has no category V0. None of the 8 pool rounds and none of the 4 entries of one fencer is an EVF competition.

Two more facts of the event need a rule:

- **Entries with the age marks of two categories.** The organizer wrote the age category of each fencer after the last name. 5 entries with results hold fencers of two categories. 3 of them have a name that gives two categories, for example "V1-2 Women's foil direct" (one fencer of V1, five of V2). The name reader of today takes the first category of such a name, by accident and with no rule. It refuses only a name that lists the categories apart, such as "V0 V1". EVF published each of the 5 as one competition, under the youngest category that the name gives.
- **A lone fencer with "DNF".** The FTL parser gives place 1 to the one fencer of an entry when that fencer has no place (`python/scrapers/ftl.py`, the walkover of [ADR-066](066-min-participants-ingestion-gate.md)). The parser reads "DNF" as no place. Each of the 4 fencers has a place in a different entry of the same weapon and gender. EVF gives each of them only that place.

## Decision

### 1 · The content decides, on each route (D1 A)

The content of an entry is its fencers and their places. The content decides what the entry is. A field of the source and the name of the entry are hints.

This holds for each route, international and domestic. The rule "the field `gender` = Mixed is a pool round" ends as a rule. The field stays as a hint of §5.

### 2 · The run reads each entry before it decides

The run reads the fencers and the results of each final entry of the source. No entry is skipped before the run reads it. A read that fails stops the run.

The cost for FencingTimeLive is one request for the list and two requests for each entry. Łomianki costs 71 requests. The cap of the reader is 1,200 requests for each day ([ADR-121](121-ftl-final-results-api-reader.md) §4, unchanged).

### 3 · The kind of an entry (D2 A)

Each entry has one of three kinds:

- **No place.** No fencer of the entry has a place. The entry gives no result (§7).
- **Pool round.** Each fencer of the entry has a final place in a smaller entry of the same weapon and gender. The run does not store a pool round. The report gives the proof: the count of the fencers, and the entries that hold their final places.
- **Results.** Each other entry holds results, and the run keeps it.

The place pattern is the second sign. An entry with results and 4 or more placed fencers has two fencers at place 3. A pool round has one. If the second sign disagrees with the kind, that is a finding. For an entry with fewer than 4 placed fencers, the second sign says nothing.

While the event is not over, an entry with the pool pattern and no smaller entry waits. Its direct elimination can be not final yet ([ADR-124](124-results-delay-of-fencingtimelive.md)). It is a finding only after the end of the event.

### 4 · No fencer is lost, and no fencer has two results

- Each fencer with a place in the source has a final place in a kept entry of the same weapon and gender.
- No fencer has a final place in two kept entries of the same weapon and gender.
- The count of the results of an entry agrees with the competitor count of the source. Each difference is a fencer with no place.

Each failure is a finding. The checks compare only entries of the same weapon and gender, so a fencer who fences two weapons has no effect.

### 5 · A hint that disagrees gives a warning

The hints are the fields `gender`, `weapon` and `age`, and the weapon and the gender in the name. The validation compares each hint with the content and with the other hints. A hint that disagrees gives a warning for the administrator. A warning never stops a run.

### 6 · An entry with the age marks of two categories (D3 A)

An entry with results is one tournament, also when its fencers have the age marks of two categories:

- The category of the tournament is the youngest category that the name of the entry gives.
- Each fencer keeps the place and the N of the entry ([ADR-105](105-international-results-keep-source-bracket.md) §1).
- Each result keeps the category of the entry as its source label ([ADR-105](105-international-results-keep-source-bracket.md) §3).
- The ranking counts each result in the fencer's own category by birth year, as today ([ADR-047](047-vcat-invariant-trigger-and-splitter-consolidation.md)).
- The report names each fencer whose age mark differs from the category of the entry.

This is what EVF published for each of the 5 entries of Łomianki. It is also option A of decision C3 of `doc/plans/international-combined-brackets-2026-11-02.html`, which was open. This record closes C3.

A source can give no age marks while the name gives two categories. Then the kind of §3 still decides. A pool round is not stored, and an entry with results gets the youngest category of its name.

### 7 · "DNF" gives no result (D4, D4b A)

A fencer with the place text "DNF" has no place and gets no result. An entry whose only fencer has "DNF" gives no tournament. The report gives the reason.

The place texts "DNS" and "DNQ" give the same outcome. [ADR-105](105-international-results-keep-source-bracket.md) lists the three texts together, and the user confirmed this reading with the signature of this record.

The walkover of [ADR-066](066-min-participants-ingestion-gate.md) stays for one case only: the entry has one fencer, and the place of that fencer is empty. The validation reports each such entry.

### 8 · A finding stops the run before a write (D5 A)

- The validation runs before the write of an event. A finding stops the run, and nothing is written for the event.
- The run record keeps the report: each entry, its facts, its kind, each finding and each warning. A run that stops is a failed run with its report.
- The Telegram message of the run gives the summary and names each finding.
- The gate of the promote reads the report. It refuses a run with an open finding.
- After the write, a last check compares the write with the read. Each kept entry has one tournament. N equals the placed fencers of the entry. Each row printed POL has a result ([ADR-129](129-pol-result-gets-fencer-entry.md)). A difference is a finding, and the gate refuses the promote.
- The administrator answers a finding with the source choices of the event in the event form of Admin, which exist (skip a link, process a link). Then the administrator sends the ingest again.

### 9 · The daily EVF check compares in two directions (D9 A)

The daily EVF check keeps its first direction: each PROD result against EVF's row. It gets a second direction:

- Each EVF competition of the event has a tournament on PROD with the same N.
- Each EVF row with the country POL has a result on PROD.

The check sends one Telegram message for an event with a difference. It reads only, as today. It runs after EVF publishes the event, which can be days after the ingest. Thus it is a second source, not a gate of the ingest.

### 10 · The sign-in to FencingTimeLive ended (D6 A)

On 2026-12-16 the user ordered the removal of each stored e-mail and password pair of FencingTimeLive. The pairs are deleted from the secrets of the repository and from the local environment file.

- The sign-in function refuses each call. No variable turns it on.
- The workflows lose the lines of the two secrets.
- Each read of FencingTimeLive goes through the FTL_API reader.
- The parsers of a results page stay, because the local files and the tests use them ([ADR-122](122-listings-from-local-files.md)).

### 11 · The releases, and the events that are ingested already (D8 A, D7 A)

- **Release 1:** the validation for FencingTimeLive, on the international route and on the domestic route. The second direction of the daily EVF check. The end of the sign-in.
- **Release 2:** each other results engine gives the same content to the same validation: EVF's results API, Ophardt, Engarde, 4Fence, d'Artagnan and the local files. Until release 2, the rule of [ADR-105](105-international-results-keep-source-bracket.md) for an Ophardt title with two age bands is unchanged.
- **After release 1:** the validation reads each event of season 2026-2027 that has a FencingTimeLive link. It reads only, and the user gets a report.

### 12 · What does not change

- The place and the N of an international result come from the source ([ADR-105](105-international-results-keep-source-bracket.md)).
- The status rule of a final entry, the cap of 1,200 requests and the 15 minutes of the kept list ([ADR-121](121-ftl-final-results-api-reader.md), [ADR-124](124-results-delay-of-fencingtimelive.md)).
- One write for each event, and the promote that replays the CERT run ([ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3, [ADR-108](108-promote-replays-verified-cert-ingestion.md)).
- The stored link text of an event.

## The design in pictures

The decision in one picture: what the run reads, how the content gives the kind of an entry, the cross-checks, and the two outcomes. The picture uses no code names. An amendment that makes it wrong redraws it or deletes it.

![Decision diagram: the run reads the fencers and the places of each entry of the source before it decides. A field of the source and a name are hints, and a hint that disagrees gives a warning only. An entry where no fencer has a place gives no result, and DNF gives no result. An entry where each fencer has a final place in a smaller entry of the same weapon and gender is a pool round and is not stored. Each other entry holds results and the run keeps it. The cross-checks ask if each fencer with a place is in one kept entry and in one only, if the place pattern and the count agree, and if the age marks agree with the entry. A finding stops the run before a write. With no finding, each kept entry becomes one tournament with its place, its N and the youngest category that its name gives. The promote reads the report. After EVF publishes, the daily EVF check compares PROD and EVF in two directions.](../assets/diagrams/content-validation-decision.svg)

How it is built: the handbook page of the ingestion ([Ingestion](../handbook/subsystems/ingestion.html)) has the implementation diagram of one recorded run, drawn from the built code. The plan has the flow diagram and the sequence diagram of the design.

## Alternatives considered

1. **The content rule on the international route only (D1 B).** Rejected. A wrong field at an SPWS event has the same effect as at Łomianki. One rule for each event is simpler to test.
2. **The place pattern only (D2 B).** Rejected. The pattern says nothing for an entry with fewer than 4 placed fencers. Łomianki has 5 such entries with results.
3. **Stop at each entry with the marks of two categories (D3 B).** Rejected. Each EVF circuit event can have such an entry, and EVF's own result shows the answer.
4. **Each fencer to the tournament of the own age mark (D3 C).** Rejected. We then store a tournament that EVF does not have, with a place and an N of a different entry.
5. **Place 1 for a lone fencer with "DNF" (D4 B).** Rejected by the user's rule. The fencer also gets two results for one competition, and §4 fails.
6. **Write the entries with no finding, and block the promote (D5 B).** Rejected. CERT then holds a part of an event that looks complete.
7. **Delete the page reader and the sign-in code (D6 B).** Not now. It is a larger change with its own plan, and it waits for the user's word.
8. **No report of an EVF result that PROD does not hold.** This was the rule of [ADR-053](053-evf-parity-gate.md) since 2026-10-25, with the reason that the identity intake decides whom PROD holds. The reason is gone. Since [ADR-129](129-pol-result-gets-fencer-entry.md), each row printed POL gets a fencer and a result. An EVF row with the country POL that PROD does not hold is thus a lost result. At Łomianki the check was silent about 14 competitions and 54 such rows.
9. **Read EVF's results API as the source of an EVF event.** Not chosen. EVF publishes days after the event, and it has no category V0. It stays the second source.

## Consequences

- **New code, release 1:** one module for the content validation, `python/pipeline/content_validation.py`. The ingest, the daily close, the results sync and the plan of the promote use it. The international route calls it from the classifier of the FencingTimeLive list (`_classify_ftl` of `python/pipeline/international_sources.py`). The domestic route calls it from the read of `python/pipeline/ingest_cli.py`. No migration for the report: the report is a part of the run record (`jsonb_listings.content_validation`). The kept Tournament Events List needed a migration, and release 1 did not have it (correction K3).
- **Changed code, release 1:** the FTL_API reader gives the content of each entry. The run record, the gate of the promote and the Telegram message get the report. The FTL parser gives place 1 to a lone fencer only for an empty place. The daily EVF check gets the second direction. The sign-in function refuses each call, and 8 workflow files lose the lines of the two secrets.
- **Tests, RED first:** a test event with the structure of Łomianki (35 entries, invented names, `python/tests/content_event.py`), and one test group for each check:
  - The validation: CV.C2 to CV.C8, CV.OVR, CV.WALK, CV.EVT and CV.REC.
  - The name and the reader: NAME.RANGE, NAME.FACTS, and FTLAPI.18 to FTLAPI.21.
  - The routes and the run: INTL.CV, DOM.CV and RUN.CV.
  - The gate and the promote: GATE.CV and PROMOTE.CV.
  - The walkover: 5.M3.11 to 5.M3.14.
  - The second direction of the daily EVF check: EVFCHK.12 to EVFCHK.18.
  - The sign-in: FTLAUTH.END.
- **Tests that pin a superseded rule change with it:**
  - FTLAPI.05 (the field `gender`).
  - INTL.API.01, INTL.API.02 and INTL.API.05 (a name of two categories). INTL.SCHED.05b stays, because it tests the name reader only.
  - The walkover tests 5.M3.1 to 5.M3.7, where they use "DNF".
  - EVFCHK.01 to EVFCHK.10, for the second direction.
- **Records to amend in the same change:** ADR-121, ADR-105, ADR-066, ADR-053, ADR-120 and ADR-119 each get an amendment section with a link to this record. The handbook page of the ingestion says today: "For an SPWS event, a pool round is an entry with gender = Mixed". That sentence changes.
- **More requests.** Each run reads each entry. The build measures the cost of an event day with hourly cycles.
- **Łomianki.** After release 1: a dry run with a report, the user's sign-off, the ingest on CERT, the save of the new fencers, the promote. Then PROD is compared with CERT and with the 20 competitions of EVF.
- **Defects found and not fixed here:**
  - The event row of Łomianki has no EVF event number, and its EVF slug names a different place. The daily EVF check finds the EVF event by its date, so it works without them.
  - EVF's host gave its bot-verification page to the workflow of the daily EVF check on 13 and 16 December 2026. The reader refuses that page and does not go around it. On such a day the check does not run.
  - For 4 results of Łomianki on PROD, the birth year of our fencer table differs from EVF's. No difference changes an age category. EVF's birth date is not a fact for each fencer: 15 of 226 dates are "1986-12-31".

## Corrections and readings of the build (2026-12-17)

The build of release 1 found two wrong sentences of fact in this record, and five points where the text needs a reading. The user gets them on the build report `doc/plans/ingest-content-validation-build-report-2026-12-17.html`. **The user signed the corrections K1 and K2 and the readings R1 to R5 in chat on 2026-12-17 ("Sign, G1 = B"), each as recommended.**

**Corrections of fact (the signed decisions are unchanged):**

- **K1, the Context.** The signed text said of an entry whose name gives two categories: "The route of today refuses such an entry." That was wrong. The name reader took the first category of a name such as "V1-2", by accident and with no rule. It refused only a name that lists the categories apart, such as "V0 V1". The text of the Context is corrected.
- **K2, §8.** The signed text said that the administrator answers a finding "with the override file of the event". No such file is the mechanism of today. The mechanism that exists is the source choices of the event in the event form of Admin (skip a link, process a link). The text of §8 is corrected.
- **K3, the Consequences (signed by the user in chat on 2026-12-17 ("Sign, D1 = A, D2 = A")).** Release 1 said "no migration". That was wrong. Since release 1 the reader keeps the fields age and size of each entry, and the function fn_ftl_events_list_put accepted six fields. The first ingest after the release (Łomianki, run 50113886910 of 2026-12-17) stopped when the reader gave the list to CERT. It wrote nothing. The fix has the migration 20261219000001. The amendment of 2026-12-17 of [ADR-121](121-ftl-final-results-api-reader.md) §4 has the rule. The reader and the function have the same list of eight fields. A test compares the two lists (FTLAPI.KEPT.08, FTLAPI.KEPT.09). The fix was built test-first and is released to CERT and PROD on 2026-12-17 (main bc7e2af5, CI run 50158163947, Release run 50158712142).

**Readings of the build (signed 2026-12-17):**

- **R1, which entries the run reads (§2).** The text says "each final entry". The build reads each final entry that can hold individual veteran results. It does not read a team entry, a junior entry, an amateur entry or an entry of a guest event. It also does not read an entry of a weapon that belongs to a second event. The reason: such an entry gives no result on any route, and each read costs two requests. Signed: keep.
- **R2, the weapon and the gender of an entry (§3, §4).** The checks compare entries "of the same weapon and gender". The build takes the weapon and the gender from the name of the entry. At Łomianki the field `gender` was wrong on 29 of the 35 entries, and the field `weapon` on 14. A name with no gender word agrees with each gender. An entry with results whose name gives no weapon is a finding. Signed: keep.
- **R3, the competitor count (§4).** The text says that each failure is a finding. The build gives a finding for a kept entry only. For an entry that the run does not store, a different count is a warning. The reason: two pool rounds of Łomianki have a competitor count of one more than their rows (36 and 35, 31 and 30), and nothing of them is stored. Signed: keep.
- **R4, the domestic route (§4, §6).** The check "no fencer has a final place in two kept entries" and the age marks of §6 apply to the international route only. On the domestic route, the keep rule of [ADR-076](076-pool-round-discard-and-listing-keep-rule.md) decides which entries a fencer keeps, and the age category comes from the birth year. Signed: keep.
- **R5, the second direction (§9).** The text says "each EVF competition of the event has a tournament on PROD". The build reports an EVF competition only when it has a row printed POL. The reason: the ingest stores no source bracket without a fencer of ours, so such a competition is not on PROD by rule. An event that is over and has no result on PROD is compared too. Signed: keep.

## Amendment (2026-12-17) — a bracket of two age categories says nothing about the age of one fencer

**Status of this amendment:** Accepted. The user signed its plan in chat on 2026-12-17 ("Sign, D2 = A": `doc/plans/person-of-a-row-not-by-entry-category-plan-2026-12-17.html`, rev 4), and this text in chat on 2026-12-17 ("Sign both"). It is released to CERT and PROD on 2026-12-17 (main fe8e7cfe, CI run 50105540090, Release run 50106084711).

The dry run of Łomianki with release 1 made 3 fencers a second time. §6 gives an entry with two age categories the youngest category. The admission of [ADR-129](129-pol-result-gets-fencer-entry.md) then read that category as the age of each fencer of the entry.

- **§6, unchanged.** The entry is one tournament under the youngest category that its name gives. Each fencer keeps the place and the N of the entry. EVF published each of the 5 such entries of Łomianki in this way.
- **§6, added.** The category of the tournament is not the age category of a fencer. In such an entry the age category of a fencer is the age mark of the row. With no mark, it is one of the categories that the entry holds. The rule and the order of the sources of a birth year are in [ADR-129](129-pol-result-gets-fencer-entry.md), R17 and R18.
- **The sign of such an entry.** The validation of §6 has it already: the age marks of the fencers of the entry, and the categories of the name.
- **The report.** It names each fencer whose age mark differs from the category of the entry, as today.

## Open items

1. **The EVF event number of an event row.** Decision C2 of 2026-11-03 said that the EVF calendar sync stores it. The row of Łomianki has none. Recommendation: its own small fix after release 1, because the daily EVF check does not need the number.
2. **The page reader and the sign-in code (D6 B).** They stay in the code and can do nothing. Recommendation: delete them with their own plan, on the user's word.

## Amendment (2026-12-19, FR-196) — the content keeps the excluded rows and the fencers with no result row apart

**Source:** `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 2, release 2 (signed by the user in chat on 19 Dec 2026, "Sign"), and D1 = A and D2 = A of `doc/plans/participation-list-source-facts-2026-12-19.html` (signed 19 Dec 2026). [ADR-131](131-participation-list-of-an-event.md) gives the decision. The user signed this amendment on 19 Dec 2026 ("Sign rev 4 and the three amendments").

- **§2, the content of an entry.** The FTL_API reader gives two more lists of an entry. The first list has the rows that the source marks excluded. The second list has the fencers of the source with no result row, with their status (`CheckedIn` or `Scratched`). The reader asks no new request: the fencer list is one of its two requests already. The rows of the validation do not change, and an excluded row stays out of them.
- **§3, the entry.** `Entry` has the fields `excluded_rows` and `no_result_rows`. No verdict reads them (PLIST.14).
- **The reader of the two lists** is the participation list of ADR-131.

Tests: PLIST.13 (`python/tests/test_content_reader.py`) and PLIST.14 (`python/tests/test_content_validation.py`).

## Amendment (2026-12-20) — one rule for each organizer, and place 3 is a rule of EVF only

**Source:** plan `doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html` rev 9, with the draft of this amendment in its section 06. The user signed the plan in chat on 2026-12-20 with the words "Sign, D8 = A". The user gave each rule in chat on the same day. The user signed decision D9 of rev 10 on the same day with the words "Sign, D9 = A".

**Status of this amendment:** Accepted. It is released to CERT and PROD on 2026-12-20 (main 651bd265, CI run 50616146222, Release run 50616414294). The release has no migration. The first run with the rule was the ingest of PPW1-2026-2027 on CERT (run 50617113267). The run read 17 entries: 14 with results and 3 pool rounds. It had no finding. The promote run 50617613390 wrote the same rows to PROD.

**Cause (issue I9).** The second sign of §3 expects two fencers at place 3 in each entry with results. A PPW or MPW event of SPWS has a bout for place 3, so its entries have one fencer at place 3. The LOCAL ingest again of PPW1-2026-2027 on 19 Dec 2026 stopped: the validation gave a finding for each of the 17 entries. These are the 14 entries with results, and the 3 pool rounds that rule C2 did not prove. The name reader also gives the gender of women to a name with „kobiet i mężczyzn”. Thus rule C2 compared the pool round only with the entries of women, and it did not prove the pool round.

**Decision.** The organizer of the SPWS event gives the rule of the content validation. Each organizer has one row in one table of rules.

| Organizer | How the run knows a pool round | Fencers at place 3 of an entry with results |
| --- | --- | --- |
| EVF | §3, unchanged: each fencer has a final place in a smaller entry of the same weapon and gender. | Two. One is a finding (§3, unchanged). |
| SPWS | The pool round of a weapon holds all fencers of the weapon. | The count says nothing: a bout for place 3. |
| PZSz | No pool round exists. | The count says nothing. |
| FIE | No pool round exists. | The count says nothing. |

- **The count at place 3 is a rule of EVF only** (the user, 2026-12-20: the count at place 3 decides nothing for PZSz and FIE, and "it is EVF specific"). PPS has no bout for place 3. At MPS a bronze medal match can occur, but sometimes two fencers get a bronze medal. The MSW of FIE has no bronze medal match for now.
- **SPWS, the pool round (D1 A).** An SPWS event has one pool round for each weapon, with women and men, each age category and all fencers of the weapon. An entry is a pool round when it holds each fencer with a place of two or more smaller entries of its weapon. The rule reads the fencers and the weapon. It does not read the gender field or the gender word of the name, because a human error is possible there. With one other entry only, or with an entry of the same fencers, the name must also have a pool sign.
- **SPWS, a pool sign (D4 A).** A name has a pool sign when it gives no age category, or when it has a word for both genders („kobiet i mężczyzn”, „mixed”, or a synonym). A sign is not the answer: the fencers give the answer.
- **SPWS, an entry alone in its weapon (D9 A, D4 A).** An SPWS event has a pool round for each weapon, so a complete source never has a lone entry in a weapon. An entry alone in its weapon thus waits while the event is open, as a listing that is not final, with each name. The run writes no pool places. After the end of the event, such an entry is a finding when its name has a pool sign, and it holds results if not.
- **SPWS, a fencer of the pool round with no bracket (D5 B).** Such a fencer normally has a DNF row in a bracket. If the fencer has no row in a different entry of the weapon, the run goes on and the fencer gets no result. The entry stays a pool round, and the report has a warning with the count.
- **PZSz and FIE, no pool round.** The user, 20 Dec 2026: "PZSz - there are no pool only rounds", "FIE - no pool only rounds are allowed in FIE rules". An entry that the fencers prove as a pool round disagrees with this rule. It is a finding C2, and the run stops before a write.
- **The organizer of an event (D2 A, D8 A).** The run takes the organizer of the event row, else the organizer of the family of the event code. An event always has an organizer: the column `tbl_event.id_organizer` is NOT NULL (CV.ORG.01). An event record with no organizer stops the run before a read of the content of an entry, and before a write (CV.ORG.02). The run reads the Tournament Events List first. An organizer with no row in the table of rules gets the rule of EVF, the strictest rule. The report then has a warning that names the organizer. Łomianki (PEW5efs-2026-2027) has the organizer EVF, so it keeps the rule of EVF.
- **No check for two pool rounds of one weapon (D3, removed by the user).** That case is against the SPWS competition formula, and FencingTimeLive does not post an error round.

![Decision diagram of the amendment of 20 Dec 2026: the organizer of the event gives the rule of the content validation. For EVF, an entry is a pool round when each fencer has a final place in a smaller entry, and an entry with results has two fencers at place 3. For SPWS, the pool round of a weapon holds all fencers of the weapon, a fencer of the pool round with no row in a bracket gets no result, an entry alone in its weapon waits while the event is open, and the count at place 3 says nothing. For PZSz and FIE no pool round exists, an entry that the fencers prove as a pool round is a finding, and the count at place 3 says nothing. An organizer with no rule gets the rule of EVF and a warning.](../assets/diagrams/content-validation-organizer-rules.svg)

The diagram of "The design in pictures" shows the rule of EVF. This diagram shows the rule of each organizer.

**Consequences.**

- `python/pipeline/content_validation.py` has the table `ORGANIZER_RULES` and the function `_spws_kinds`. `validate` gets the code of the organizer. `python/pipeline/international_sources.py` has `organizer_of_event`, and `python/pipeline/ingest_cli.py` gives the code of the event and the organizer of its route.
- Tests CV.C3.05–17 and CV.ORG.02 (pytest), CV.ORG.01 (pgTAP). CV.C3.17 has a pgTAP assertion too: each organizer of `tbl_organizer` is in the list of the table of rules. Two tests of the domestic route changed with the rule: DOM.CV.03 and DOM.CV.04. They now take the wait and the finding from the rule of a lone entry, not from the count at place 3. CV.C3.18 and DOM.CV.05 test the wait of a lone entry that names an age category (D9 A). The fixtures of 24 older tests have one bracket for each weapon and no pool round. Their runs now tell the content validation that the event is over (`LONE_BRACKETS_ARE_FINAL` in three test files).
- LOCAL rehearsal of 20 Dec 2026. PPW1-2026-2027: 17 entries read, 14 with results, 3 pool rounds, no finding, the gate passed, and the 102 results did not change. PEW5efs-2026-2027: 35 entries read, 23 with results, 8 pool rounds, 4 with no place, as before the change.
- The answer „process” of the administrator is not necessary for a PPW or MPW event. It stays for an event of EVF.
- The fix has no migration, and it changes no stored row.
- The review of 20 Dec 2026 found issue I17: the first build kept a lone pool round that names an age category as results on the event day. D9 A closes it: such an entry waits.
- On the event day, the bracket of a weapon is kept when the source also has the pool round of that weapon. If FencingTimeLive posts a bracket before the pool round, that bracket waits until the pool round or a second bracket is in the source.
