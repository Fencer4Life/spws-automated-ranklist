# ADR-131: The Participation List of an Event Is a Stored Input of the Revenue Report

**Status:** Accepted. The user signed the draft with plan `doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html` rev 2 in chat on 2026-12-19 ("Sign"). The user signed D1 = A and D2 = A of the facts page `doc/plans/participation-list-source-facts-2026-12-19.html` on 2026-12-19 ("D1 = A, store them as DNS", "D2 = A"). Built test-first on 2026-12-19 (release 2, FR-196). Released to CERT and PROD on 2026-12-19 (main 72616bcc). The fixes of I10 and I11 (main 3defdaad) and of I13 (main ac5f32ed) were released on the same day.
**Date:** 2026-12-19
**Amends:** [ADR-108](108-promote-replays-verified-cert-ingestion.md) (one more record operation of the apply, and the refresh reads the registration switch of PROD), [ADR-130](130-ingest-content-validation.md) (the content keeps the excluded rows and the fencers with no result row apart), [ADR-078](078-gdpr-data-handling.md) (one more row of the inventory)
**Relates to:** [ADR-079](079-event-self-registration-identity.md) (the entries and the revenue forecast of FR-176), [ADR-106](106-international-intake-by-identity-nationality-per-season.md) (a result of a fencer of another federation is stored only in special cases), [ADR-083](083-server-enforced-authorization.md) (no right for a visitor)
**Source:** `supabase/migrations/20261223000001_event_participant.sql`, `python/pipeline/participation_list.py`

## Context

The association organizes about 10 events in a season and collects one fee for each fencer by the count of weapons. The revenue forecast of FR-176 counts the entries. No part of the system knew who took part.

A result row needs a place, and ADR-106 stores a result of a fencer of another federation only in special cases. Thus the results cannot answer the question. The ingest reads each fencer of each source entry for the content validation of ADR-130, and then it dropped the rows.

The read of 19 Dec 2026 (the facts page) found no `excluded` row in PEW5efs-2026-2027 or PPW1-2026-2027. It found a field that the plan did not know: each fencer of the Fencing Time API has a status, `CheckedIn` or `Scratched`. 29 people of the two events have no result row in their weapon.

## Decision

![Decision diagram of ADR-131: a run of an event reads its source. First question: is our registration on, on PROD? The switch of PROD decides. No: no list, and the run record says so. Yes: one pair for each fencer and weapon; the pool rounds and the brackets give one pair. For each pair: an excluded row gives the mark EXCLUDED, not counted. Else a place in an entry gives no mark, counted. Else DNF or DNQ gives that mark, counted. Else the mark is DNS, not counted, also for a fencer of the source with no result row. The list replaces the list of the event on CERT, then by promote on PROD.](../assets/diagrams/participation-list-decision.svg)

### 1 · One pair for each fencer and weapon

The ingest stores one row for each pair of fencer and weapon of an event. The key of a pair is the folded name, the country and the weapon, so the pool rounds and the brackets give one pair. The user, 19 Dec 2026: "we take each name the API gives and count (fencer, weapon) pairs eliminating duplicates".

### 2 · The mark of a pair

- A pair with an excluded row has the mark EXCLUDED and is not counted. The user: "do not count such positions neither for Revenue nor for Refund".
- Else a pair with a place in an entry has no mark and is counted.
- Else a pair with DNF or DNQ has that mark and is counted.
- Else the pair has the mark DNS and is not counted. This includes a fencer of the source with no result row in any entry of the weapon (D1 A).

### 3 · What a row holds

A row holds the name as the API gives it, the country, the gender, the age category and the mark. It holds no fencer link and no birth year. The gender comes from an entry that names one.

The age category comes from the own age mark of a row first. Fencing Time puts the mark in the name, for example „(V0)”, and the ingest removes it from the name. Else it comes from a bracket of one category, else from a pool round of one category (fix I13, 19 Dec 2026). A pool of V0 and V1 can have the name of one category, „V1 Men’s épée”.

A row also holds the Fencing Time status of the pair (rev 4 of the plan, signed 19 Dec 2026). The status is Scratched if a row of the pair with no result has the status Scratched. This is true also when the pair is counted, because the fencer fenced in a different entry of the weapon. The status is CheckedIn if the pair has the mark DNS and a checked-in row. Else the status is empty. The user, 19 Dec 2026: "make sure the revenue report provides a list of all fencers with Scratched FTL result status".

### 4 · Only an event with our registration on PROD

Only an event with the registration switch on, on PROD, gets a list. The user, 19 Dec 2026: "only an event with our registration turned on PROD, regardless what CERT has".

The switch of CERT is off by design (migration `20260902000002`). Thus the refresh reads the switch of PROD and keeps it as a fact of CERT. It writes no switch (D2 A). With no fact, as on PROD and on the LOCAL mirror, the switch of the event decides.

### 5 · The write is one record operation of the plan

The write is one operation of the plan of the run. The apply runs it on CERT and on PROD, also on a skip, and it changes no result.

### 6 · The reader, and what the list does not change

The only reader is the revenue report of release 3, through its functions for the key holder and for a signed-in administrator. A visitor reads no row. The list changes no result, no fencer and no ranklist. It stays with no limit of time. Only the Fencing Time API route makes it.

## Alternatives considered

1. **Use the results.** Rejected: a result has no row for DNF, DNQ or most fencers of other federations.
2. **Keep the rows in the run record.** Rejected: the run record is on CERT, and the report reads PROD. A record of a run is not a table that a function can read with a key.
3. **Link each pair to a fencer.** Rejected by the user: the list counts money, and a link adds identity rules that the count does not need.
4. **Read the source when the report opens.** Rejected: each open costs paid requests, and the answer can change after the event.
5. **Copy the switch of PROD to CERT** (the signed rev 2 of the plan). Rejected by D2 A. The switch of CERT is off by design. The account trigger refuses it for an event with no account on CERT.
6. **Count a checked-in fencer with no result** (D1 B). Rejected: a check-in is no proof of a payment.

## Consequences

- The database holds the name and the country of fencers of other federations. ADR-078 has a row for it, marked for the review by counsel.
- Two persons with the same name and country in one weapon are one pair.
- A different spelling in the API and in the entry puts one person in two lists. The totals stay correct.
- An event that uses a different results engine has no list and no actual report.
- The LOCAL rehearsal of 19 Dec 2026 used a copy of PROD. PEW5efs-2026-2027 gets 254 pairs: 239 counted and 15 DNS. The 110 results and the result fingerprint stay the same. The second rehearsal, after rev 4, gives 20 pairs with the status Scratched. 7 of them are counted, because the fencer fenced in a different category of the weapon. 13 have the mark DNS. 2 pairs have the status CheckedIn.
- Tests: PLIST.01–45. The pgTAP file is `165_event_participant.sql`. The pytest files are `test_participation_list.py`, `test_ingest_participation.py`, `test_promotion_refresh.py`, `test_content_reader.py` and `test_content_validation.py`.
- The handbook pages Ingestion and Security posture describe the built code.
- I10: the first CERT ingest after the release (run 50515447415, 19 Dec 2026) found it. The read of the switch of PROD named its column `on_prod`. The Management transport takes the column `j`, so the refresh step stopped with `KeyError: 'j'` and no ingest ran. Two reads of the LOCAL mirror had the same error. The fix names each column `j`, and PLIST.41 tests each read and write through the transport.
- I13: the user found it on 19 Dec 2026. Rule 6 took the category of the pool „V1 Men’s épée” before the own age mark. Thus 8 V0 fencers of Łomianki had a pair with V1. The fix reads the own age mark first (PLIST.43–45, plan `doc/plans/actual-revenue-name-match-fix-plan-2026-12-19.html` rev 3, signed "Sign rev 3"). Released on 2026-12-19 (main ac5f32ed).
- I11, found by the fix of I10: the LOCAL mirror did not read the Fencing Time status of a pair. The fix reads it, and PLIST.42 tests that the mirror reads each field of the write.

## Open items

1. **I9.** The LOCAL rehearsal of this release found it. This release does not cause it. Rule C3 of ADR-130 refuses each of the 17 entries of PPW1-2026-2027. Each bracket has one fencer at place 3. Thus the ingest again of PPW1 cannot run. PPW2-2026-2027 can stop in the same way. Recommendation: its own plan before 30 Jan 2027.
