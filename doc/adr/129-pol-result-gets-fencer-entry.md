# ADR-129: Each Result Printed POL at an International Event Gets a Fencer Table Entry

**Status:** Accepted. The user signed the decisions in chat on 2026-12-15 (D1 to D4, D6 to D9, the sequence of the events). In chat on 2026-12-15, the user signed this text ("Sign ADR-129"), answered A1 to A4 and signed D10 to D13. Release 1 (§1 to §4, with D10 to D12) is released to CERT and PROD on 2026-12-15 (main 237a6b3f). The user added D14 and approved the sheet of release 2 (S1 to S10, Q1 to Q3 as recommended) and I13 in chat on 2026-12-15. Release 2 (the view Fencers, D13, D14) is released to CERT and PROD on 2026-12-15 (main b07653e9).

**Release 3:** the user signed its plan in chat on 2026-12-15 ("Approve as recommended", D1 to D9, with the user's text "Nowo zaczytani"). The user signed the amendment "release 3" below in chat on 2026-12-15 ("Sign ADR-129"). Release 3 is built test-first. The user approved its sheet in chat on 2026-12-15 ("Approve the sheet": S1 to S4, F1 to F4, with the correction of R12). Release 3 is released to CERT and PROD on 2026-12-15 (main cc648021). A fix of R10 (the fourth condition: an alignment with PROD after the run) was signed by the user in chat on 2026-12-16 ("Sign as recommended", plan `doc/plans/fencer-waits-false-mark-fix-plan-2026-12-15.html`). The fix was built test-first and released to CERT and PROD on 2026-12-16 (main bc70dcbc, Release run 49729169408).

**Amendment of 2026-12-17 (R16 to R21):** the age of a fencer does not come from a bracket of two age categories. The birth year has an order of sources. The user signed its plan in chat on 2026-12-17 ("Sign, D2 = A"). The user signed the text of the amendment in chat on 2026-12-17 ("Sign both"). R22 records the build, and the user signed its reading F1 in chat on 2026-12-17 ("Sign F1 = A"). It is released to CERT and PROD on 2026-12-17 (main fe8e7cfe, CI run 50105540090, Release run 50106084711).

**Amendment of 2026-12-18 (R23 to R27):** the promote waits for the fencer sends. The last send of a run starts one ingest again, and the promote follows its passed gate. The user signed its plan in chat on 2026-12-18 ("Sign, D1-D5 = A"). The user signed the text in chat on 2026-12-19 ("Sign, release now"). Built test-first, and released to CERT and PROD on 2026-12-19 (main 9a16e69a, CI run 50482231789, Release run 50482462500).

**Date:** 2026-12-15

**Amends:** [ADR-106](106-international-intake-by-identity-nationality-per-season.md) §1 (a row printed POL is matched in four steps, and makes a fencer when nothing matches. It needs no SPWS start.), §2 (no row is PENDING and nothing stops a listing for identity), and Alternatives item 2 (reversed, with the answer below). [ADR-110](110-ranking-entry-by-roster.md) §1 (a third way into the fencer table).

**Relates to:** [ADR-093](093-registration-as-birth-year-source.md) (a registration is the source of a declared birth year), [ADR-056](056-vcat-from-birthyear.md) (the estimated birth year and its mark), [ADR-105](105-international-results-keep-source-bracket.md) (place and N come from the source bracket, unchanged), [ADR-108](108-promote-replays-verified-cert-ingestion.md) and [ADR-113](113-ingest-and-promote-carry-every-organizer.md) (promote replays the CERT run, new fencers included), [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3 (one write for each event, unchanged), [ADR-038](038-evf-intake-polish-only.md) (the old POL gate, already replaced by ADR-106).

**Source:** `doc/plans/pol-result-gets-pending-fencer-entry-plan-2026-12-15.html` (rev 9, decisions signed 2026-12-15)

## Context

On 2026-12-15 the CERT ingest of `PEW5efs-2026-2027` (EVF Circuit, Łomianki) failed. One row, `Jakimiak Sławomir`, V2 men's foil, place 14, printed POL, matched no fencer of the fencer table. ADR-106 §2 made it PENDING. `_refuse_international_pending` (`python/pipeline/plugins/ingest.py`) refused its listing, and the one write of ADR-119 §3 closed run 24 FAILED. The five other final brackets were not written either. Madrid (`PEW2efs-2026-2027`, run 9, 2026-11-01) failed the same way.

The same person stopped the Budapest ingest (`PEW3efs-2026-2027`) on 2026-11-28. The only route that ADR-106 §2 gives is an entry in the override file of one event. An EXCLUDED entry went into `doc/overrides/PEW3ef-2026-2027.yaml`, so his place 21 at Budapest is not stored, and the decision did not carry to Łomianki.

Evidence, 2026-12-15:

- He registered for Łomianki in our form: JAKIMIAK Sławomir, M, born 1973, foil, Wrocławianie, POL (`tbl_registration` 400). The international route never reads registrations: in `python/pipeline/plugins/resolve_fencers.py` a PEW event goes to `_international` before `declared_birth_years`.
- 16 registrations for Łomianki with country POL have no fencer link. 12 of them have Polish names.
- "Pending" had six meanings, and none was a fencer entry. The run record keeps `identity.pending` only for a run that fails. The Admin identity screen reads `vw_match_candidates`, which shows only written results. CERT has 0 PENDING candidates of 3,059.

The user's rules, 2026-12-15:

- "any POL result requires a fencer table entry for that fencer"
- "we enter the fencer to the fencer table with declared or estimated BY"
- "make sure we try hard to (fuzzy) match, and enter alias before we create a new fencer"
- "pending row will only confirm the BY, and possibly need reingest. but with D1 it will not stop the ingestion"

## Decision

### 1 · A row printed POL is matched in four steps

For an international event, a row whose source prints POL (folded, `fold_federation`) is matched in this sequence. The first step that gives exactly one fencer ends the search.

1. **Exact identity**, as ADR-106 §1: SURNAME, first given name, and a birth year in the category of the bracket.
2. **Alias.** The printed name is a stored alias of one fencer, and the alias is not revoked. The birth year of the fencer must not contradict the category.
3. **Registration.** The row fits exactly one registration of any event (D1c A). To fit, the folded surname, first given name and gender are equal. The declared birth year is in the category of the bracket. A row with its two name words reversed fits too (D9). If that registration has a fencer link, the row gets the fencer of the link.
4. **Fuzzy match.** `find_best_match` (`python/matcher/fuzzy_match.py`) gives one best fencer. The ingest links the row only if four conditions are true (D1b A):
   - The score is 95 or more, and no other fencer has the same score.
   - `classify_alias_pair` (`python/pipeline/name_classify.py`) gives "✓" (same person).
   - The birth year of the fencer does not contradict the category.
   - The gender fits the bracket.

   Then the ingest writes the printed name as an alias of the fencer. A later event finds him at step 2.

A matched row is stored. It needs no SPWS start (the rule that the FIE amendment of ADR-106 already applied to MSW and PSW now applies to each international event).

### 2 · When nothing matches, the row makes a fencer

The ingest enters a new fencer in the fencer table and stores the result for it, in the same write. The data comes from the registration of step 3 when one fits without a fencer link: name, gender, declared birth year, POL (amendment A1: the fencer table has no club column). Otherwise it comes from the source: the printed name and the gender of the bracket. The birth year is estimated from the category, with `bool_birth_year_estimated` set (ADR-056). Each international bracket has one category: a combined bracket is refused before anything is written (ADR-105). Promote makes the same fencer on PROD (ADR-108).

### 3 · PENDING is the estimate mark

A fencer with `bool_birth_year_estimated` set is PENDING: the admin confirms the year, or changes it, in the Admin UI (D7 A). A new fencer with a declared year is not PENDING. After a changed year, the admin can ingest the event again.

The Telegram message of each run names each new fencer and each fuzzy link. A new fencer is in the public ranking at once, as a new fencer of a domestic event is today (D2 A). The admin decides on PROD, after the promote. CERT takes the change with its next refresh (D3 A).

### 4 · No identity question stops a listing

`_refuse_international_pending` and the PENDING outcome of `admit` for a row printed POL go. A refused listing still closes the run FAILED for every other reason (ADR-119 §3, unchanged).

### 5 · What does not change

A row of another country is decided as in ADR-106 §1: exact identity to a fencer with an SPWS start, else not stored. It never makes a fencer and gets no fuzzy match. The domestic and PZSz routes do not change in this record (D4 A: the domestic route follows in a later release). Closed seasons are not ingested again (D6 A).

## The design in pictures

The decision in one picture: the row, the four match steps in their order, the outcomes, and what the administrator decides later. The picture uses no code names. An amendment that makes it wrong redraws it or deletes it.

![Decision diagram: a result row printed POL at an international event goes through four match steps in order: same surname, first name and birth year; a known alias; a registration for an event; a sure fuzzy match, which writes an alias. One fencer found: the result is stored for that fencer, and an estimated or no birth year takes the year of the row, as a declared year can. No fencer: a new fencer, and the result is stored. The birth year is the declared year, else an estimate from the age mark of the fencer, else an estimate from a bracket of one age category. With no data the fencer has no birth year, and the run gives an error. No fencer and the name of a deleted fencer: nothing is stored. A row of another country follows ADR-106. Later the administrator decides in the view Fencers on CERT, and each change goes to PROD.](../assets/diagrams/pol-result-gets-fencer-decision.svg)

How it is built: the handbook page [Identity and recompute](../handbook/subsystems/identity-and-recompute.html#pol-result-gets-fencer) shows two sequence diagrams of the code. One shows the ingest of an international bracket, the other "fencer to PROD". They change with the code.

## Alternatives considered

1. **ADR-106 Alternatives item 2, "create a fencer for any row printed POL"**, was rejected because FencingTimeLive publishes no birth year. It is answered here. The year comes from our registration when there is one (ADR-093). Otherwise it is an estimate with the mark, and the admin confirms it. The category of the bracket bounds the estimate.
2. **Skip a POL row with no fencer** (plan rev 2, D1). Rejected by the user on 2026-12-15: "not if this is a POL, polish fencer".
3. **A PENDING row that holds back only its own listing** (plan rev 2, D2). Not chosen: with §2 no row waits, so nothing is held back.
4. **Each fuzzy score of 95 or more links** (D1b B). Rejected: the matcher scores "GOLA Marcin" 95 against GOLA Maciej, two persons. `classify_alias_pair` refuses that pair.
5. **A new state for each new fencer until the admin accepts it** (D7 B). Rejected: a click and a migration for each new fencer with a declared year. The admin has nothing to check there.
6. **A new Admin screen for PENDING fencers.** Rejected by the user: the view "Fencers" has a tab for estimated birth years. That view becomes coherent instead (plan section 08, release 2).

## Consequences

- **Code.** `python/pipeline/international_admission.py` (the four steps, the registration and alias readers, no PENDING for POL), `python/pipeline/plugins/resolve_fencers.py` (the international route reads the registrations of each event. It uses the parts of the domestic route: `_should_link`, `_alias_writeback`, the Stage-0 create), `python/pipeline/plugins/ingest.py` (`_refuse_international_pending` goes), the run record (the folded country of each row), the report and the Telegram text.
- **Data.** A migration flips the registration of `PEW5efs-2026-2027` (`MICHAŁ` / `Tyczyński`, born 1993) to `TYCZYŃSKI` / `Michał` (D9). The EXCLUDED entry of `doc/overrides/PEW3ef-2026-2027.yaml` goes before Budapest is ingested again.
- **Tests.** New pytest IDs for the four steps, the new fencer, the alias write and the reversed name. ADM.ID.08 (a PENDING row blocks sign-off) and LOG.PRIV.04 (an international PENDING row refuses its listing) are amended: a row printed POL is never PENDING. ADM.ID.01–07 stay for rows of another country.
- **Events.** After the release: Madrid, then Budapest, then Łomianki are ingested again on CERT and promoted, each after a dry run that the user signs.
- **Not fixed here.** The domestic route (D4 A, later). The Admin UI changes C1 to C7 (release 2). Munich and MSW (D5, asked after the release).

## Amendment of 2026-12-15 — what the build found, and the user's decisions

The build of release 1 found four points, A1 to A4. The user answered each one in chat on 2026-12-15. The user signed the decisions D10 to D13 of the plan (rev 11): "other wise i sign all as recommended".

- **A1 · No club.** The fencer table has no club column, so a new fencer gets no club. The registration keeps its club. The user: "for now clubs are just a declaration at registration time. and there will be a separate enhancement to add the club table to the system. out of scope for now".
- **A2 · Always three values (D10 A).** The user: "we always compare SURNAME Name BY. always the 3 only then we do this Namesake stuff". The birth year of a row is the year that the source gives. Without one, it is the declared year of the one registration of the row that has no fencer link. With a known year, a fencer with a confirmed birth year fits only if the two years are equal. A fencer with an estimated year fits if that estimate is in the category of the bracket. He then gets the year of the row, confirmed. With no known year, the category is the third value. This holds for the steps exact, alias and fuzzy. A new fencer of a row with a year from the source gets that year, not an estimate.
- **A2 · Namesakes (D11 A).** When two or more fencers still fit after the three values, steps 2 and 4 do not run, because they compare names only. Only a registration that links one of the namesakes decides (step 3). Otherwise the row makes a new fencer, and the Telegram message names him.
- **A3 · The CERT gate (D12 A).** The check `identity.estimated_year` blocks the promote when a fencer of the event has an estimated birth year. A new fencer of §2 without a known year has an estimated year. He is not on PROD before the promote, so the admin cannot confirm the year there. At an international event, the estimated year of a fencer that the run created is now information that names him, not a block. Each other estimated year still blocks. The user: "this is fine".
- **A3 · From CERT to PROD (D13 A, release 2).** The refresh before each CERT ingest makes the fencers of CERT equal to the fencers of PROD (ADR-108 §2). A year confirmed only on CERT is thus lost. In release 2, each save of a fencer in the Admin UI on CERT starts the workflow "fencer to PROD". The start goes through the Edge Function `dispatch-workflow` (ADR-041). The workflow creates the fencer on PROD with the id of CERT, or updates him. It refuses if another person has the id or the name. A handbook page, the admin guide, describes the use case with its diagrams and the actions of the admin.
- **A4 · The alias write.** No database connector had `update_fencer_aliases`, so a fuzzy link of the plugin pipeline wrote no alias (on LOCAL, CERT or PROD). The recorded run now keeps the new plan operation `add_fencer_alias`, and `fn_promote_event_apply` writes it with `fn_update_fencer_aliases` (migration `20261215000001`). Step 4 uses the AUTO_MATCHED status of the matcher. That status needs a score of 95 or more and a birth year that does not contradict. A tie counts only when the category tells the fencers apart. The domestic route and the PZSz route do not change. The user: "Domestic is out of scope for now. as well as PZSz organized events".

## Amendment of 2026-12-15 — release 2: the view Fencers, and fencer to PROD

Sources: the plan (rev 12, D14), the sheet `doc/plans/fencers-view-release-2-sheet-2026-12-15.html` (rev 4, approved by the user in chat with "Approve as recommended"), and the report `doc/plans/results-outside-birth-year-category-prod-2026-12-15.html` (I13, approved with "Yes, into release 2").

### R1 · Where the administrator decides (D13 A replaces D3 A)

§3 says that the admin decides on PROD after the promote. That is no longer true. The administrator decides in the view Fencers of the Admin page on CERT. Each decision goes to PROD at once through the workflow `fencer-to-prod.yml`. Without it, the refresh before the next CERT ingest gives CERT the fencers of PROD again, and the decision is lost (ADR-108 §2).

### R2 · The declared year against a confirmed year (D14)

The user's rule of 2026-12-15 is about a birth year declared at registration, in the category of the bracket. It replaces the confirmed year of the one fencer with that name (`_declared_over_confirmed` in `python/pipeline/international_admission.py`). A declared year outside the category changes nothing, and no year of a namesake is replaced. A year from the source never replaces a confirmed year. At an international event the gate shows each replacement as information (`info.declaration_over_confirmed`), not as a block. A fencer with an SPWS start follows the same rule and D10 A, because most fencers that D14 meets have an SPWS start.

### R3 · The view Fencers

`FencerView.svelte` replaces the tabs of `App.svelte`. It opens on the first tab with work. The count of a tab is the estimated years, the missing years and the proposals (Q3 A).

The row of a fencer that an ingest made shows these items:

- the event, and the registrations of the fencer (`fn_fencer_registrations`)
- the name as two fields that a save writes (Q2 A, `fn_update_fencer_name`), and the old name becomes an alias
- the results that a new year moves to another category (C12, S10)
- the state of the send to PROD.

A merge (`fn_admin_merge_fencers`) and a delete (`fn_delete_ingest_fencer`) each open a confirm window. The window "Create a fencer" is the one form of a new fencer (`FencerFormFields.svelte`). The database function behind it now writes the accuracy of the year (`fn_split_fencer_from_alias`). "Transfer" of an alias opens the fencer search, not a browser prompt.

### R4 · A deleted fencer stays deleted (Q1 A)

A delete keeps a decision in `tbl_fencer_deleted` with the folded name. A row printed POL that would make a new fencer with that name is EXCLUDED instead (`_is_deleted` in `resolve_fencers.py`). The list of deleted fencers has the button "Pozwól utworzyć ponownie" (`fn_allow_deleted_fencer`). The take-back goes to PROD too (action ALLOW), because promote replays the CERT run against PROD, and PROD reads its own kept decisions.

### R5 · Fencer to PROD

`tbl_fencer_send` keeps the last send of each fencer: the action (SAVE, MERGE, DELETE, ALLOW), the state (SENDING, WRITTEN, REFUSED), the reason and the administrator. The Admin page writes no action and no payload. A save records only the id (`fn_record_fencer_save`). A merge, a delete and a take-back record their send inside their own function, with a payload that the database builds. "Wyślij na PROD ponownie" starts the recorded send again and keeps its action and payload (`fn_fencer_send_again`). Only the service role can call `fn_fencer_send_start`.

When a fencer row goes, for example in the refresh before a CERT ingest, its save or merge state goes too (`trg_fencer_send_forget`).

The Edge Function `dispatch-workflow` starts the workflow for a session with MFA. The workflow (`python/pipeline/promotion/fencer_to_prod.py`, the lane prod-write) calls `fn_fencer_to_prod` on PROD first as a dry run, then for the write.

PROD refuses a change for another person (`ID_OTHER_PERSON`, `MERGE_SURVIVOR_DIFFERS`, `MERGE_DUPLICATE_DIFFERS`) or for a name and year in use (`NAME_YEAR_EXISTS`). The refusal goes to the row and to Telegram. A save that makes a new fencer of PROD starts the CERT ingest again for each event of that fencer. The audit log of PROD names the administrator of CERT.

### R6 · The category check leaves out a SENIOR tournament (I13)

`vw_vcat_violation` listed 17 PZSz senior results on PROD as category violations. A SENIOR tournament has no V-category, so the view now leaves it out.

### R7 · The pictures

The decision diagram of this record is new, drawn from the decision and not from a plan revision. The two diagrams of the plan (rev 9) are not taken: they show the design before the build ("Admin UI · Fencers (today)"). The handbook page Identity and recompute shows the two sequence diagrams of the code. From this amendment on, each amendment redraws or deletes a picture of this record that it makes wrong.

### R8 · Consequences

- **Code.** Migration `20261216000001_fencer_admin_actions.sql`. The workflow `.github/workflows/fencer-to-prod.yml` and its place in the allowlist of `dispatch-workflow`. `fencer_to_prod.py`. `FencerView.svelte`, `FencerActionConfirm.svelte`, `FencerFormFields.svelte`, `src/lib/fencerAdmin.ts`. `CreateFencerModal.svelte` is removed.
- **Tests.** pgTAP `160_fencer_admin_actions.sql` (FADM.01 to FADM.57, 60 assertions). pytest FTP.01 to FTP.13 and ADM.POL.32 to ADM.POL.39. Vitest FADMUI.01 to FADMUI.48.
- **Not fixed here.** The domestic route (D4 A). The club table (A1). Munich and MSW (D5).

## Amendment of 2026-12-15 — release 3: a new fencer waits in the view Fencers

Source: `doc/plans/fencer-of-blocked-promote-to-prod-plan-2026-12-15.html` (rev 3, signed). The analysis is in `doc/plans/lomianki-promote-blocked-prior-event-analysis-2026-12-15.html`.

### R9 · What the first ingest of Łomianki showed

§2 says: "Promote makes the same fencer on PROD". Release 2 assumed that a promote follows each ingest. On 2026-12-15 the CERT run 27 of `PEW5efs-2026-2027` made one fencer. Then the gate blocked the promote for a reason that the fencer did not cause. The prior event of the event was different on CERT and on PROD. The result was two blocks that held each other:

- The fencer was only on CERT. The view Fencers did not show that he waited, because a declared birth year is a confirmed year.
- The next ingest started with the refresh. The refresh stopped, because a CERT fencer had no partner on PROD (ADR-108 §2).
- The refresh does not copy the prior event, so a new ingest could not clear the gate.

### R10 · The view Fencers lists each new fencer that waits (D3 A, D4, D5 A)

A fencer **waits** when these four conditions are true. A finished CERT run made him. The promote of that event did not apply. No send of him has the state WRITTEN. No refresh aligned CERT with PROD after his run ended. The browser cannot read PROD, so the records of CERT give the answer.

The fourth condition is the fix of 2026-12-16. A run from before the promote record (October 2026) has no promote outcome, so its fencers stayed marked as waiting although PROD had them. A real alignment writes the audit row `ALIGN_TO_PROD` only when each CERT fencer has a pair on PROD. A dry run and a stopped refresh write no row, and ADR-125 never moves the row out of the audit log. Thus an `ALIGN_TO_PROD` row newer than the end of the run proves that PROD has the fencers of the run.

The tab "Rok urodzenia" has a new count and a new filter, "Nowo zaczytani" (the user's text). The count of the tab includes them. The view starts on this filter when a fencer waits. The row shows the declared birth year. When the year is estimated, the row shows the category of the result. The row also shows the event and the place, and the mark "czeka na PROD".

The administrator checks the fencer and saves. The button has the text "Zapisz i wyślij na PROD". It does what a save does (R5): the write on CERT, the send record, the workflow "Fencer to PROD", and then the CERT ingest again. A merge and a delete stay as they are.

No part of the system sends a new fencer to PROD without a person (D5 A). The effect is known and accepted: while a fencer waits, each ingest stops in the refresh.

Telegram tells the administrator. After a CERT run that made fencers and whose promote does not follow, the message gives the count and names the view. When the refresh stops on a fencer that waits, the message says the same.

### R11 · What does not change (D6 A, D7 A)

A run whose gate passes: its promote takes the new fencer to PROD with no check, as §3 says. After the ingest again of R5, the administrator sends the promote.

### R12 · A plan made before the save is not replayed (D8 A, corrected by the build)

The plan had this decision (D8 A): the promote skips a new fencer that PROD has as the same person. The build found that this has no effect, so it is not built. The promote and the gate compare the fencers of PROD with the fencers that the CERT run started from (`PROMOTE_INPUT_CHANGED: roster`, the check `input.roster`). After a save, PROD has one more fencer. Thus a plan made before the save is refused before it reaches its operation `insert_fencer`.

The save already starts the CERT ingest again (R5). The new run finds the fencer by his name, and its plan has no `insert_fencer`. `fn_promote_event_apply` does not change. The user approved this correction with the sheet in chat on 2026-12-15 ("Approve the sheet", F1).

### R13 · The prior event (D2 A, D9 A)

The refresh fills an empty prior event of CERT from PROD, by event code, for each event of the season of the ingest. This is the rule of the result links (ADR-117, D2 A). If the two values are different, the refresh writes nothing and reports it. The event mirror from CERT to PROD (ADR-118) does not change.

For the check `input.event`, the gate names each field that differs, with the two values. The words "Refresh CERT from PROD" stay only for a field that the refresh copies.

### R14 · The pictures

The decision diagram of this record stays correct. Its last box says that the administrator decides in the view Fencers on CERT. The two sequence diagrams of the handbook page Identity and recompute change with the build. The ingest diagram gets the prior event in the refresh. The diagram "fencer to PROD" gets the list of the fencers that wait.

### R15 · Consequences

- **Data, done on 2026-12-15.** The prior event of `PEW5efs-2026-2027` and of `PEW12ef-2026-2027` on CERT now equals PROD's. The administrator set the first in the Admin page, and one SQL statement set the second.
- **Database.** Migration `20261217000001_new_fencer_waits_and_prior_event.sql`: `fn_fencers_made_by_ingest` also gives the wait and the results of the event. `fn_fill_event_prior_events` is new, for the refresh. `fn_event_input_fields` is new, for the gate.
- **Admin page.** `BirthYearReview.svelte`, `FencerView.svelte`, `fencerAdmin.ts`, the two locale files. The card of a new fencer with a known year no longer says that the year is an estimate.
- **Pipeline.** `refresh.py` fills the prior events and gives the reason of a stop on a fencer that waits. `gate.py` names the event fields. `cert_apply.py` sends the Telegram message of a blocked run with new fencers. No workflow file changes.
- **Tests.** pgTAP `161_new_fencer_waits.sql` (NFW.01 to NFW.16). Vitest FADMUI.50 to FADMUI.60. pytest PRIOR.01 to PRIOR.04, NFWT.01 to NFWT.03, GATE.EVENT.01 to GATE.EVENT.05 and ADM.POL.40.
- **Sheet.** `doc/plans/new-fencer-waits-release-3-sheet-2026-12-15.html`: the before and after pictures of the built view, for the user's approval before the push.

## Amendment of 2026-12-17 — the age of a fencer does not come from a bracket of two age categories

**Status of this amendment:** Accepted. The user signed its plan in chat on 2026-12-17 ("Sign, D2 = A": `doc/plans/person-of-a-row-not-by-entry-category-plan-2026-12-17.html`, rev 4), and this text in chat on 2026-12-17 ("Sign both"). It is released to CERT and PROD on 2026-12-17 (main fe8e7cfe, CI run 50105540090, Release run 50106084711).

### R16 · What the dry run of Łomianki showed

On 2026-12-17 the released code ran on LOCAL with the saved read of `PEW5efs-2026-2027`. It gave 22 tournaments and 110 results. It made 10 new fencers, and 3 of them are fencers that the fencer table holds:

| Result in the source | Entry | The fencer in the fencer table |
| --- | --- | --- |
| Wasilczuk Beata, place 3 of 6 | "V1-2 Women's foil direct" | 318, born 1971 (V2) |
| Jabłońska Ewa, place 6 of 6 | "V1-2 Women's foil direct" | 105, born 1971 (V2) |
| Irzyk Sabina, place 7 of 9 | "V1 Women's épée direct" | 103, born 1993 (V0) |

The cause is in §1 and §2 of this record. Each of the four steps needs a birth year that fits "the category of the bracket". §2 says that each international bracket has one category. [ADR-130](130-ingest-content-validation.md) §6 changed that: an entry with fencers of two age categories is stored as one tournament under the youngest category. A fencer of the older category then fits no step. The run made a new fencer and estimated the birth year 1982 from the category V1.

Each of the 3 fencers has an age mark in the source ("(2)", "(2)", "(0)") and a registration for the event with the correct year. The run used neither. The gate named each of the 3 as a possible duplicate and blocked the run. Nothing went to CERT or PROD.

EVF published each of the 3 results in the competition of the entry, with the same place, for the one known fencer (event number 96, read on 2026-12-17). The dry run agrees with EVF in each competition, place and N. Only the person of the 3 rows differs.

### R17 · A bracket of two age categories is the exception

The user's words of 2026-12-17:

> here we have a mixe categoty direct elimination. so there are V2 and V1 fencers.

> this is an exception from the general rule. rare but unfortunately occuring

> we should not be duplicating fencers by inventing their BY from a mixed age group bracket.

- **The general rule stays.** A bracket with one age category follows §1 and §2 as they are.
- **The exception has two signs.** The fencers of the bracket have the age marks of two or more categories. Or the name of the bracket gives two or more categories.
- **In the exception, the bracket says nothing about the age of one fencer.** The age category of a fencer is the age mark that the source gives for that fencer. With no age mark, it is one of the categories that the bracket holds.
- **Each step of §1 uses that category** in place of "the category of the bracket". The steps are the exact identity, the alias, the registration and the fuzzy match. Rule R2 (the declared year against a confirmed year, D14) uses it too.
- **The rule applies to each row.** The exact identity decides a row of another country ([ADR-106](106-international-intake-by-identity-nationality-per-season.md) §1), and that identity uses the same category.

### R18 · The order of the sources of a birth year

The user's words of 2026-12-17:

> on Turnaments where we are doing the registration for the event, we should have 99% of the fencers either in fencer table or the entry list this means BY is available. the 1% left are the late commers, which should be forbidden but we must support it. so only in such cases, we should estimate from: the age mark in the name if available if not from the age group of the bracket, if it is a single age group bracket, if not, we put an error, that the BY cannot be estimated, there is simply no data.. (no fencer table entry, no entry list data, no age group mark for the name, and the bracket is more than one age group.. put all this in the Error message along wiith a link to the bracket results URL)

The birth year of a row comes from the first source of this list that has it:

1. The fencer table: the fencer that the steps of §1 find.
2. The entry list of the event: the declared year of the registration.
3. An estimate from the age mark in the name, with `bool_birth_year_estimated` set.
4. An estimate from the age category of the bracket, only if the bracket holds one age category. The estimate has the same mark.
5. No birth year. The run gives an error.

The error of source 5 names each fact:

- No fencer of the fencer table has the name.
- The entry list has no registration with the name.
- The name has no age mark.
- The bracket holds more than one age category.

The error names the bracket and its categories, and it has the link to the results of the bracket.

The run sends the error and goes on (D2 A). It stores the result on a new fencer with no birth year. That fencer waits in the view Fencers under "Nowo zaczytani" for the year from the administrator. This follows the user's rule of 2026-11-29: an error for the administrator never stops a run and never drops data. The Telegram message and the run record have the full text. The public log of the job gives the count only.

This replaces one sentence of §2: "The birth year is estimated from the category". No birth year is estimated from a bracket of two or more age categories.

### R19 · What does not change

- The result stays in the tournament of the bracket, with the place, the N and the category of the bracket ([ADR-105](105-international-results-keep-source-bracket.md), [ADR-130](130-ingest-content-validation.md) §6). EVF publishes it the same way.
- A bracket with one age category: §1 and §2 as they are.
- No identity question stops a listing (§4). A new fencer is public at once, and the administrator decides in the view Fencers (R1).
- The gate check of a possible duplicate stays as it is.

[ADR-130](130-ingest-content-validation.md) §6 supersedes one sentence of §2: "Each international bracket has one category: a combined bracket is refused before anything is written".

### R20 · The pictures

The decision diagram of this record is redrawn in one box, "No fencer: a new fencer". It now gives the order of R18. The sequence diagram of the ingest on the handbook page Identity and recompute changes with the build.

### R21 · Consequences

- **Code, with the build.** `python/pipeline/stages.py` (`_admit_international_rows` gives the age category of the fencer to `admit`), `python/pipeline/international_admission.py` (`admit`, `registration_fit`), `python/pipeline/plugins/resolve_fencers.py` (the birth year of a new fencer, and the error of source 5). No migration.
- **Tests, RED first, with invented fencers.** A fencer with the mark of the older category in a bracket of two categories is the fencer of the table. A fencer with the mark of a younger category in a bracket with one category in its name is the fencer of the table. With no mark, a bracket of two categories accepts each of them. A namesake of a different category does not match. A late entry gets the estimate of the age mark, then of a bracket of one category, then the error with no birth year. The run with the error stores each result. The test event with the structure of Łomianki gives no new fencer that the table holds.
- **The proof.** A second dry run of Łomianki on LOCAL: 22 tournaments, 110 results, 7 new fencers, and no finding of the kind "identity".

### R22 · The build of 2026-12-17

**Status of R22:** Accepted. The user signed F1 in chat on 2026-12-17 ("Sign F1 = A"). R22 records the build of R16 to R21. It is released to CERT and PROD on 2026-12-17 (main fe8e7cfe, CI run 50105540090, Release run 50106084711).

The build is test-first: FAGE.01 to FAGE.20, with invented fencers. Two facts of the build are not in R21:

- **F1 · How "waits" is built.** R18 says that a fencer with no birth year waits in the view Fencers under "Nowo zaczytani". In this record, a fencer that waits is on CERT only (R9). The gate thus holds the promote of the event with the finding `identity.new_fencer_no_birth_year`. The run stores each result on CERT before that. When the administrator gives the year, the save sends the fencer to PROD and starts the ingest again (R9). The user did not select reading B: the fencer goes to PROD at once with no birth year, as an estimated year does (§3).
- **F2 · More code than R21 lists.** `python/pipeline/promotion/cert_apply.py` sends the error (`_send_birth_year_errors`). `python/pipeline/promotion/results_sync.py` puts the error in the line of a sync cycle, because the ingest of the sync is quiet. `python/pipeline/promotion/gate.py` has the finding of F1. The run record keeps the source of the year of each new fencer (`birth_year_source`) and the age categories of its bracket.

The proof of R21 is done: the second dry run of Łomianki on LOCAL of 2026-12-17 gives 22 tournaments and 110 results. It makes 7 new fencers, each with the year declared in the entry list. The gate passes. Each of the 87 rows that EVF published with the country POL has the same competition and place on LOCAL. The report is `doc/plans/lomianki-second-dry-run-2026-12-17.html`.

## Amendment of 2026-12-18 — the promote waits for the fencer sends

**Status of R23 to R27:** Accepted. The user signed the plan in chat on 2026-12-18 ("Sign, D1-D5 = A", `doc/plans/promote-waits-for-fencer-sends-plan-2026-12-18.html`). The user signed the text of this amendment in chat on 2026-12-19 ("Sign, release now"). Built test-first on 2026-12-18. Released to CERT and PROD on 2026-12-19 (main 9a16e69a, CI run 50482231789, Release run 50482462500). After the release, a query of CERT and PROD gave the same facts: no new fencer waits, no send is in progress, 382 fencers, and Łomianki has 22 tournaments and 110 results.

### R23 · One ingest again after the last new fencer, and the promote after its gate (D1 A, D2 A)

**What occurred on 2026-12-18.** The CERT run 30 of Łomianki (`PEW5efs-2026-2027`) made 7 new fencers. The administrator saved the 7 fencers between 07:10 and 07:13 UTC. The first send wrote PROD. Its Telegram line said "Then send promote", and six fencers still waited (I30).

Five jobs "Ingest again on CERT" stopped in the refresh, because other new fencers still waited. Each job turned red and sent a message (I26).

At 07:14 the administrator sent the promote. It replayed run 30, which was older than the sends. The gate refused it: the roster of PROD was different, and PROD used the ids 376 to 382. Then two jobs ingested the event again (runs 31 and 32), and one was sufficient (I27). The second promote at 07:31 applied run 32.

**The decision.** R5 and R11 change:

- A CERT run made a new fencer, and the send of that fencer writes PROD. The CERT ingest of the run starts again only when no other new fencer of the event still waits. A save that creates the fencer on PROD, a merge of him and a delete of him count the same. A merge or a delete of a fencer that PROD never had counts too (I31).
- Each earlier send sends one Telegram line that names the fencers that still wait. No line tells the administrator to send the promote (I30).
- When the gate of that ingest passes, the ingest starts the promote itself. The results sync does the same since ADR-119 §4. This replaces the last sentence of R11 ("the administrator sends the promote") and the Telegram line of step 13 of the plan of 2026-12-15, which nobody built (I32). The promote sends its own line when the event is on PROD.

The check of the administrator stays the save of each new fencer in "Nowo zaczytani". No part of the system sends a new fencer to PROD without a person (D5 A of release 3 does not change).

### R24 · The promote checks the fencer sends first (D3 A)

Before the gate, the promote reads three facts on CERT for the newest run of the event:

1. A new fencer of the event waits in "Nowo zaczytani".
2. A send of a fencer of the run has the state SENDING.
3. A fencer of the run went to PROD after the run started.

When one fact is true, the promote refuses at once and writes nothing. One sentence names the fencers and says what comes next. The promote of 07:14 on 2026-12-18 meets fact 3. An administrator can still send the promote by hand. The check applies to that promote too.

### R25 · The Telegram text and the record of a refused promote (D4 A, D5 A)

The alert of the pipeline goes to Telegram as plain text. A name with an underscore, such as the check name `fencer.id_taken`, broke the Markdown, and Telegram refused the first request (I29). The record of a refused promote on the CERT run keeps the lines of the refusal, the findings of the gate too (I28).

### R26 · The pictures

![Decision diagram: a send of a fencer is written on PROD. Did a CERT run that is not promoted make this fencer? No: no ingest again. Yes: does another new fencer of that run still wait? Yes: Telegram names the fencers that still wait, and no ingest starts. No: the CERT ingest of the event runs again, once. Does its gate pass? No: Telegram names the findings, and no promote starts. Yes: the promote starts by itself. An administrator can also send the promote. The promote first asks: are the fencer sends of the run done? No: refused at once, one sentence names the fencers, nothing is written. Yes: the gate, then the replay on PROD.](../assets/diagrams/promote-waits-for-fencer-sends-decision.svg)

The decision diagram of this record (`pol-result-gets-fencer-decision.svg`) stays correct: it ends with the decision of the administrator in the view Fencers. The handbook page Identity and recompute has the sequence diagram "Fencer to PROD", redrawn from the built code.

### R27 · Consequences

- **Code.** `python/pipeline/promotion/fencer_to_prod.py`: the subject of a send, the fencers that still wait (`waiting_fencers`) and the line of each send. `python/pipeline/promotion/replay.py`: the early check (`open_fencer_sends`, `_fencer_sends_done`, the kind `fencer_sends`) and the lines on the record. `python/scrapers/base.py`: plain text. No migration.
- **Workflows.** `fencer-to-prod.yml` gives `promote_after_gate` to `ingest-event.yml`. `ingest-event.yml` has this input and starts `promote.yml` after a passed gate. That promote is not quiet.
- **Tests, RED first, with invented fencers.** FTP.14 to FTP.19, PRWAIT.01 to PRWAIT.05, WFLANE.03 and TGFMT.01. SYNC.CYCLE.07 now reads the quiet input as an expression.
- **The proof on LOCAL.** A copy of PROD, an invented run with two invented fencers. The save of the first fencer named the second fencer, and started no ingest. The delete of the second fencer started one ingest. The check refused a promote of the old run with fact 3. A promote of the new run went to the gate.

## Open items

- **D5 · Munich (`PEW4fs-2026-2027`) and MSW (`MSW-2026-2027`).** Recommendation: a dry run of each after the release. An ingest again only if its list shows a POL row with a new link, fencer or result.
