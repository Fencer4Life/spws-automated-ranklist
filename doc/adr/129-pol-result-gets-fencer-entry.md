# ADR-129: Each Result Printed POL at an International Event Gets a Fencer Table Entry

**Status:** Accepted. The user signed the decisions in chat on 2026-12-15 (D1 to D4, D6 to D9, the sequence of the events). The user signed this text in chat on 2026-12-15 with the words "Sign ADR-129". The user answered the amendment A1 to A4 and signed D10 to D13 in chat on 2026-12-15. Release 1 (§1 to §4, with D10 to D12) is built test-first, and release 2 (the Admin UI, D13) is not started. Nothing is released.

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

## Open items

- **D5 · Munich (`PEW4fs-2026-2027`) and MSW (`MSW-2026-2027`).** Recommendation: a dry run of each after the release. An ingest again only if its list shows a POL row with a new link, fencer or result.
