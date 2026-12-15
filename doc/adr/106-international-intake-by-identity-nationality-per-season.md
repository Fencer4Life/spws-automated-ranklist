# ADR-106: International Results Are Admitted by Identity and SPWS Participation; Nationality Is Recorded per Season and Fixed for the Season

**Status:** Accepted (2026-10-02: every decision made by the user in chat: the admission rule, identity as SURNAME, first name and age category, decision B, the nationality model N with the season lock, P A and O1 A). Implemented on LOCAL 2026-10-02 (migration `20261003000001_identity_intake_season_nationality.sql`); O2–O4 remain open. Amended 2026-10-03: the stated reason for accepting the year before the season's end year is corrected (see Amendment). Amended 2026-10-17 (accepted by the user in chat the same day): at an FIE event (MSW, PSW) a row printed POL that is exactly one roster fencer is stored without an SPWS start, and a user-confirmed alias counts as identity (see Amendment of 2026-10-17; decision 3 as revised by D9 A the same day). Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md): the paths that store an international row are `ingest` and `promote`; the EVF sync stores none (§2). Amended 2026-11-22 by FR-172 (accepted: signed off by the user in chat on 2026-11-22; see the Amendment of that date). Amended 2026-11-30 (I161, accepted: signed off by the user in chat on 2026-11-30): N5's roster step runs after each read of the EVF ranking, which since FR-174 is not monthly. Amended 2026-12-05 (D17–D19, accepted: signed off by the user in chat on 2026-12-05): the tests of FR-172 name no stored fencer (see the Amendment of that date). **Amended 2026-12-15 by [ADR-129](129-pol-result-gets-fencer-entry.md) (accepted, not released):** §1 and §2 change for a row printed POL. It is matched in four steps, and with no match the ingest makes a new fencer. A POL row is never PENDING.
**Date:** 2026-10-02
**Supersedes:** [ADR-038](038-evf-intake-polish-only.md) — the country gate before matching (Decision, points 2 and 4) and its rejection of alternative 1. Its other consequences stand: an international event never auto-creates a fencer, and a foreign row never reaches the identity queue.
**Amends:** [ADR-105](105-international-results-keep-source-bracket.md) §1.1 and §5.1 (only POL rows reach the matcher → the three-step admission below; N and the place are unchanged)
**Relates to:** [ADR-020](020-seed-generator-domestic-auto-create.md) (international unmatched rows are never created — unchanged), [ADR-103](103-spws-place-medal-engine-per-type.md) §6 (the ranking entry gate stays on 2026/27 only; superseded 2026-10-04 by [ADR-110](110-ranking-entry-by-roster.md): this ADR's intake rule is now the ranking entry), [ADR-056](056-vcat-from-birthyear.md) (Stage 0's dedup still reads `tbl_fencer.txt_nationality`), [ADR-072](072-cdc-recompute-debounce.md) and [ADR-093](093-registration-as-birth-year-source.md) (a nationality edit enqueues a recompute; the season nationality enqueues none), [ADR-036](036-prod-export-local-mirror.md) (the export and the local mirror carry the new table), [ADR-035](035-fencers-view-tabs.md) (UC16's deferred nationality editing becomes the season-nationality editor), [ADR-050](050-unified-ingestion-pipeline.md) (the override file)
**Source:** `doc/plans/international-intake-identity-and-nationality-brainstorm-2026-10-02.html`

## Context

ADR-038 admits an international row only when its source prints POL, before any matching; ADR-105 kept that gate on every path. Three findings of 2 October 2026 show the gate decides on the wrong fact.

**The gate depends on a column some organisers do not print.** The Budapest Cup 2025 prints a Club column where its other brackets print Country (V1 men's épée, V4 women's foil, V4 men's sabre). BOBUSIA Jarosław, 16 SPWS results, placed 5th of 33 and was dismissed: the parser read his club as his country. Fixing the parser leaves the country blank, and a blank country is dismissed too (fail-closed). On 2 October a per-event override file was built to name him, one fencer at a time.

**Our ranklist has foreign fencers, and the gate keeps their international results out.** They fence SPWS events and are stored with the default nationality PL: LYNCH Pat, MURRAY Claire, MCGINNITY Marie (IRL at EVF), WHITLEY Gary (USA, 8 SPWS results), GOLD Oleg and GERTSMAN Alex (ISR), KUZMICHOVA Svitlana and PRAHA-TSAREHRADSKA Nadiia (UKR), LEAHEY John (GBR), KORONA Radosław (NED), ALCSER Norbert (HUN), KULKA Dawid (5 SPWS results, IRL at EVF). Their EVF results are dismissed because they enter for their own federation.

**Nationality is not tracked.** `tbl_fencer.txt_nationality` holds one value, `NOT NULL DEFAULT 'PL'`; on LOCAL 347 fencers are PL, 17 POL and one each CRC, BLR and LTU. Every pipeline writes the printed country or PL (`python/pipeline/stages.py:578`, `python/pipeline/plugins/resolve_fencers.py:344`). The Admin UI only displays it. It cannot say that KULKA fences PPW for a Polish club and entered EVF Budapest, Madrid and Liège 2025/26 for Ireland, and a fencer may represent a different federation from one season to the next.

**Four paths apply four versions of the rule** (code at `d9dcf512`). `stages._keep_pol_rows` (`python/pipeline/stages.py:89`) gates `s6_resolve_identity` (`:878`) and `ResolveFencers` (`python/pipeline/plugins/resolve_fencers.py:81`). `resolve_tournament_results` has its own copy (`python/matcher/pipeline.py:207`), used by the Admin per-tournament scrape and the legacy orchestrator. The daily EVF sync matches EVF's rows against the roster with any fuzzy score of 85 or more, with no birth-year and no SPWS check (`python/scrapers/evf_sync.py:805`, `:826`).

**Measured on LOCAL** (the international events that stage from an organiser source, every row staged with the country gate off, drafts discarded): the gate stores 361 Polish identity matches. The rule below stores 485: 130 more rows, belonging to 24 roster fencers who have an SPWS start (21 of them exactly one). 16 rows go to PENDING, and 2 identity matches are rejected (KOLLAR Gabriel, SVK, who has no SPWS start).

## Decision

### 1 · An international row is admitted in three steps

For an international event (tournament type PEW, MEW, MSW or PSW, the IMEW and IMSW codes included), each row of the source is decided once, in this order:

1. **Identity: SURNAME, first name and age category** (the user, 2 October). Exactly one roster fencer has the source's surname and first given name, and a birth year that fits the bracket's category. Polish letters are folded and a second given name in the source is dropped. A compound surname counts as one surname. The year before the season's end year is accepted, because EVF categories go by calendar year and an autumn event falls in it. **And** that fencer has at least one stored result in a tournament typed PPW or MPW, in any season (the GP tournaments of 2023/24 are typed PPW). The row is stored and linked. The country the source prints does not matter.

   Identity is an exact comparison, not a fuzzy score. A one-letter typo ("KOWALSKI Pjotr") or another first name ("GOLA Marcin" against GOLA Maciej, which the matcher scores 95) is not the same person. An unknown birth year cannot confirm the category. Two roster fencers who both fit are not an identity. Name aliases are not used.
2. **Fallback.** Otherwise, if the source prints POL, the row is PENDING. It carries a candidate when there is one: the identity fencer without an SPWS start, or else the matcher's best guess. It is never stored automatically. **A PENDING row blocks the event's sign-off** (decision P A). It is written to the draft with no match method. The Phase 5 runner refuses to commit while one remains and lists it in the staging summary. A person resolves it in the event's override file `doc/overrides/<event>.yaml`: an identity entry (scraped name → `id_fencer`) or a `match_method` entry EXCLUDED, then re-stages. The entry names the fencer by surname, first name and birth year (`fencer:`), resolved against the roster of the environment the run reads, because fencer ids differ between LOCAL, CERT and PROD. An identity entry also links a rejected row whose first name is printed in another form (LYNCH Pat printed "LYNCH Patrick"; decision Q1 A of 2 October: one entry per event, no rule change), and at sign-off it confirms the pair, which is written as the fencer's alias. The Admin scrape, the legacy orchestrator and the EVF sync report a PENDING row and store nothing for it.
3. **Rejected.** Everything else is dismissed and listed in the staging summary. It never becomes PENDING, and no fencer is created (ADR-020).

Domestic events are unchanged. Past seasons stay ungated: the ranking entry gate of ADR-103 §6 stays on 2026/27 only, and SPWS participation is enforced at intake.

### 2 · One admission module, called by every path

`python/pipeline/international_admission.py` decides a row (`admit`) and returns the decision (stored, PENDING or rejected), the fencer, the confidence, the folded federation and the reason. It takes the scraped name and printed country, the bracket's category, the season's end year, the roster, and the set of fencers with an SPWS start. Each run reads that set once from the target environment through `fn_spws_starter_ids()`. `s6_resolve_identity` and `ResolveFencers` call it through one shared helper, `stages._admit_international_rows`. `resolve_tournament_results` calls it for the Admin scrape and the legacy orchestrator, and the EVF sync calls it too. Each path keeps its own plumbing. A call for an international tournament without the starter set is an error, never a fallback to the country. `stages._keep_pol_rows` is removed, and the EVF sync's fuzzy-85 match is replaced.

*Amended 2026-10-17 by [ADR-113](113-ingest-and-promote-carry-every-organizer.md):* `ingest` and `promote` now store international rows, through `ResolveFencers` in `Flow.INGEST_INTERNATIONAL`. The EVF sync stores none: it compares EVF's results with CERT and tells the operator to ingest.

### 3 · Nationality is recorded per season, and fixed for the season

A fencer may represent different federations in different seasons, but **not within a season**. The first start recorded with a nationality fixes it until the end of that season; he may change it from the next season.

- **The fact per season.** `tbl_fencer_nationality` holds one row per fencer and season: `id_fencer`, `id_season`, `txt_country` (a three-letter federation code), the result that fixed it, and its source (a result, or an admin entry). The key is `(id_fencer, id_season)`, so a season has exactly one nationality and different seasons may differ.
- **The evidence per result.** `tbl_result.txt_entered_for` (and `tbl_result_draft.txt_entered_for`) keeps the federation the source printed for that result, or NULL. The value is folded to three letters (PL → POL), and an empty cell or anything that is not three letters is NULL. A CHECK admits three capital letters only. It is written on every stored international result. The commit, the ingest function and a recompute carry it, and the CERT → PROD promotion copies it.
- **What fixes it.** The earliest-dated stored result of the season that carries `txt_entered_for`; a tie goes to the lower `id_result`. The ingestion order does not matter, so a re-ingest gives the same answer. A start in the same season that prints another federation does not change it. It is listed in `vw_fencer_nationality_conflict` for review.
- **Who writes it.** An AFTER trigger on `tbl_result` (`trg_result_season_nationality`) recomputes the fencer's season whenever a result with a federation is stored, moved or deleted. Every path is covered: the draft commit, the event replace, the ingest function, the seed load. With no evidence left, the season row goes. An admin entry (`enum_source` ADMIN) is kept as entered; until O2 is built, only `service_role` writes one. Authenticated users read the table and the view; anon reads neither.
- **What it is not.** Domestic pages print no federation, so a season with no international start has no nationality recorded. The season nationality is not read by the admission (§1), the scoring or the ranking, and a change to it enqueues no recompute.
- `tbl_fencer.txt_nationality` stays as it is for now: Stage 0's dedup reads it (ADR-056). Its retirement is open (below).

## Alternatives considered

1. **Keep the country gate and name the exceptions in a per-event override file** (built on 2 October as a `nationality` section of `doc/overrides/<event>.yaml`, in the unpushed commit `33913e74`). Rejected: the rule would then depend on what each organiser prints, every page without a country needs a hand-written file, and the foreign fencers of our ranklist stay out although they fence SPWS events. Decision O1 A removed the section, its Budapest file and P3.OV16–18. The Engarde parser's heading fix (ENG.NAT.01–02) stays.
2. **Identity alone, against any roster entry.** Rejected: 56 roster fencers on LOCAL have no SPWS start. A foreign fencer enters our ranklist only through SPWS participation (KOLLAR Gabriel's two results).
3. **Enforce SPWS participation at ranking time, for every season**, by switching the entry gate on for 2024/25 and 2025/26 too. Rejected by the user (decision B): it removes 9 and 20 fencers from the rankings of those closed seasons. The intake enforces it instead.
4. **ADR-038's rejected alternative 1, keep an AUTO_MATCHED row whatever its country**, was rejected because a name collision across nationalities would link a foreign fencer to a Pole. It is answered here: an identity match now needs the exact surname, the exact first given name and a birth year that fits the category, two namesakes who both fit are not an identity, and the fencer must have an SPWS start. The 130 newly admitted rows measured on LOCAL all belong to 24 roster fencers with SPWS results. What remains possible is a foreign namesake, with a fitting birth year, of one of our SPWS starters; none appeared in the 18 events. ADR-038's other concern, foreign rows flooding the identity queue, cannot recur: only a row printed POL can become PENDING.
5. **Nationality as validity periods** (a federation from one season until it changes). Rejected: one value per season under the season lock is simpler, and correcting one season would split a period.
6. **Nationality derived from the results alone**, a view over the printed federations. Rejected as the record: there is no stored fact to review or correct. The per-result column is kept as the evidence.
7. **Several nationalities per season with one marked chosen** (the first sketch, 2 October). Superseded by the season lock: a season has exactly one.
8. **Identity as the matcher's AUTO_MATCHED** (a fuzzy score of 95 or more with a fitting birth year; the first draft of this ADR). Rejected by the user ("SURNAME, Name, Age category"): the matcher scores "GOLA Marcin" 95 against GOLA Maciej, and a typo of the first name 95 too. The matcher still supplies the PENDING candidate.

## Consequences

- **Code.** The new admission module and its tests; the paths call it; `stages._keep_pol_rows` and the EVF sync's own match go. Per bracket, the staging summary lists the source N, the highest place, the rows stored, how many of them were not printed POL, the PENDING rows and the rejected rows. Below the table it lists every PENDING row with its candidate and the override file that resolves it. Sign-off refuses any draft row without a match method, with or without a fencer. INTL.POL.01–06, the matcher's 4.15–4.18 and 4.61–4.68, and P3.S6.7 are amended: the country no longer gates, and a foreign namesake without an SPWS start is still rejected.
- **Schema.** Migration `20261003000001_identity_intake_season_nationality.sql` adds `tbl_result.txt_entered_for`, `tbl_result_draft.txt_entered_for`, `tbl_fencer_nationality`, its trigger and recompute function, `vw_fencer_nationality_conflict` and `fn_spws_starter_ids()`. It re-creates `fn_commit_event_draft` and `fn_ingest_tournament_results` to carry the column. Grants follow ADR-083 (deny by default). The seed export is schema-driven for `tbl_result`, so it carries the column. `tbl_fencer_nationality` is not exported: the trigger rebuilds it when the seed loads (ADR-036).
- **Data (2 October).** Of the 18 international events of 2024/25 and 2025/26 on the list, 14 stage from an organiser source. Munich 2025 and Chania have only the EVF archive page, Salzburg's d'Artagnan event page is not expanded into brackets, and Munich 2024 is refused for its combined brackets and a duplicated code (ADR-105). Under the exact rule the 14 hold 424 results against 347 stored, with 18 PENDING rows; 16 rejected rows had the surname of an SPWS starter, most of them a first name in another form. The user decided the first-name question (Q1 A: one identity entry per event) and signed off 11 events. They are committed on LOCAL with 419 results, every one carrying its printed federation where the source has a country, and 199 season nationalities with no conflict. The two Criteriums and Faches wait for sign-off. CERT and PROD follow the LOCAL commit, event by event, machine-checked against it.
- **Tests.** ADM.ID.01–07 and ADM.ID.10 (pytest: the three steps, the four paths, exact identity), ADM.ID.08 (PENDING listed and blocking sign-off), ADM.ID.09 (pgTAP: `fn_spws_starter_ids`), ADM.ID.11 (an override identity entry confirms its alias pair at sign-off), ADM.ID.12 and P3.OV19–20 (an entry names its fencer, resolved per environment). NAT.SEASON.01–06 (pgTAP: one row per fencer and season, the earliest start fixes it, a later conflict does not change it, deletion recomputes, an admin entry is kept, grants). NAT.EVID.01 (the fold), NAT.EVID.02–03 (pgTAP: draft commit and ingest function carry the column), NAT.EVID.04 (the promotion copies it).
- **Found and not fixed here.** LEAHEY John's birth year: our 1976 puts him in V1 for 2024/25, but EVF placed him in V2, so his three 2024/25 results fail the identity check and are rejected until the birth year is corrected. `tbl_fencer.txt_nationality` reads PL for the foreign fencers above. LEAHEY's stored results carry the scraped name "167". The roster spells one fencer "ANNA-LISE Mion", in reversed order.

## Open items

O1 (the override file's nationality section) and P (how a PENDING row is resolved) were decided A on 2 October; see Alternative 1 and §1.

- **O2 · An admin correction of a recorded nationality.** The season lock binds the fencer, not our data: a season nationality fixed from a wrong source needs a way to be corrected. Recommendation: an admin may correct it with a stated reason, recorded as an admin entry and audited.
- **O3 · What the season nationality decides beyond the record.** Recommendation: shown on the fencer's view; eligibility for Poland's team in a season (chosen nationality POL) belongs to the national-team selection work.
- **O4 · Retiring `tbl_fencer.txt_nationality`.** Recommendation: once the re-staging has filled the season table, Stage 0's dedup reads the latest season nationality, and the column's PL default goes.

## Amendment (2026-10-03) — why the year before the season's end year is accepted

**Decided by the user on 2026-10-03**, with [ADR-047](047-vcat-invariant-trigger-and-splitter-consolidation.md)'s amendment of the same day (V2 A on `doc/plans/category-check-seven-results-2026-10-03.html`).

§1 accepts, for identity, a birth year that fits the bracket's category in the year before the season's end year, "because EVF categories go by calendar year and an autumn event falls in it". The rule stands; its stated reason was too broad. The stored results show two practices:

- **The EVF circuit followed the season's end year in autumn 2025.** KORONA Przemysław and KROCHMALSKI Jakub, born 1976, fenced V2 at the EVF circuit events of 20 September and 1 November 2025, and at every other 2025/26 event.
- **The World Championships followed the event's calendar year.** At the championships of 12–16 November 2025, the same two fencers were in V1, at 49 in 2025.

The accepted year therefore covers events that count age by their own calendar year, as the World Championships did. The category check now accepts the same year for a result carrying its source's label (ADR-047 amendment), so the identity rule and the check agree.

## Amendment (2026-10-17) — FIE events: a fencer entered by Poland counts without an SPWS start

**Accepted by the user in chat on 2026-10-17**, with decisions D1–D8 as recommended on `doc/plans/adr-106-amendment-fie-worlds-and-tbilisi-ingest-2026-10-17.html`. The user's words: if someone represents Poland at a World Championships, in a veteran category, and we have them in the database, their result counts toward their record, without a PPW or MPW entry and without a push from an operator. Relates to [ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md), which already admits a PZSz result for a fencer in the fencer table without an SPWS start, and to [ADR-110](110-ranking-entry-by-roster.md) §2, which then ranks the fencer.

### Context

At an FIE event each national federation enters its own fencers, at most 4 per individual bracket. At the Tbilisi World Championships (9–17 October 2026, FTL schedule `CD17BF3AC4CC47BC800AB3D2A503099C`), no federation had more than 4 in any of the 24 individual brackets, and all 1,386 rows printed a federation. A row printed POL at an FIE event is a fencer the Polish federation entered. Under §1 such a fencer with no PPW or MPW result is PENDING, and at Tbilisi that held back SZUMIELEWICZ Paweł (2nd of 62, Foil M V1) and KOSZYK Agnieszka (12th of 45, Sabre W V1). Both are in the fencer table, added by administrator migrations (`20260729000001`, `20260719000001`). A completeness check of the same 1,386 rows found four SPWS starters rejected only because FIE prints their first name in another form, which our roster already records as their alias: KÁRMÁN Irén ("KARMAN Iren"), LYNCH Pat ("LYNCH Patrick"), GERTSMAN Alex ("GERTSMAN Alexandr") and UIJTING Henk. It also found one whose roster row was reversed ("ANNA-LISE Mion", recorded under Consequences above as found and not fixed).

### Decision

1. **Scope.** Tournament types MSW and PSW, the FIE's, including the IMSW code, which derives to MSW (D1 A). PEW, MEW and IMEW (EVF) keep §1 unchanged.
2. **A row printed POL is stored by identity alone.** At an FIE event, a row printed POL that is exactly one roster fencer by §1's identity (surname, first given name, a birth year fitting the category in the season's end year or the year before) is stored, whether or not the fencer has a PPW or MPW result.
3. **A user-confirmed alias counts (D3 A, revised by D9 A).** At an FIE event, identity also accepts a user-confirmed alias (`tbl_fencer.json_user_confirmed_aliases`, less `json_revoked_aliases`), whole words with Polish letters folded, in place of the canonical surname and first name. The birth year must still fit, and a row not printed POL still needs an SPWS start. A merely recorded alias (`json_name_aliases`) does not count: the Phase 5 stage-time flush records every pair it writes, the doubtful ones too, so recording is no evidence that a person decided the pair. D9 A was confirmed by the user in chat on 2026-10-17, after staging Tbilisi on LOCAL stopped at sign-off on two pairs that were only recorded.
4. **Everything else as §1.** A POL row that is not exactly one roster fencer is PENDING, and no fencer is created (ADR-020; D2 A). A row not printed POL needs an SPWS start. The rest is rejected.
5. **At most 4 per federation (D5 A).** The Phase 5 staging summary flags an FIE bracket in which one federation has more than 4 rows, as a likely parse error. It still stages the bracket.
6. **A person's link is recorded as confirmed (D9 A).** Every alias pair that a signed-off override file links (an identity entry naming that fencer) is a decision a person made. At Phase 5 sign-off each such pair is recorded as the fencer's user-confirmed alias, so a later FIE event matches the name without an override file. Migration `20261017000002_confirm_override_aliases.sql` does the same once for the pairs in the override files signed off before this amendment.

### Alternatives considered

1. **An override entry per event for each such fencer.** Rejected: an operator would have to push every one, which is what the user ruled out.
2. **Create a fencer for any row printed POL.** Rejected: FTL publishes no birth year, so the veteran category cannot be confirmed, and ADR-020 and ADR-110 forbid an international result creating a fencer. A Pole not in the fencer table is added by an administrator with a confirmed birth year, and the event is re-staged.
3. **Drop the SPWS-start condition at every international event, EVF included.** Rejected: not asked for. EVF entries are not made by federations, and the printed country proved unreliable there (Context, the Budapest Cup). This amendment trusts POL only where a federation entered the fencer. A page that prints no country falls back to §1.
4. **Choose the rule by organizer rather than tournament type.** Not chosen. Every caller of `admit()` has the type, while the organizer is not to hand there, and `_organizer_for_event` reports the IMSW code as UNKNOWN (ADR-105 §5.2). The FIE runs exactly MSW and PSW (ADR-008).

### Consequences

- **Code.** `python/pipeline/international_admission.py` gains `FIE_TYPES` (`:55`), `alias_matches` (`:127`, reading `json_user_confirmed_aliases`) and `is_fie_type` (`:148`). `admit()` (`:153`) takes `tournament_type`, and without one decides as at an EVF event, so a caller that names no type never stores more than §1. `stages._admit_international_rows` (`python/pipeline/stages.py:92`) derives the type from the event code, and `resolve_tournament_results` (`python/matcher/pipeline.py:223`) passes its own. The EVF sync (`python/scrapers/evf_sync.py:897`) handles EVF types only and is unchanged. `_format_international_section` (`python/tools/phase5_runner.py:1851`) adds the 4-per-federation flag. `fetch_fencer_db` (`python/pipeline/db_connector.py:26`) selects `json_user_confirmed_aliases` and `json_revoked_aliases`, and `confirm_fencer_alias` (`:54`) calls `fn_confirm_fencer_alias`. `_confirm_override_linked_pairs` (`python/tools/phase5_runner.py:230`) runs at sign-off (`:505`), after the ✓ pairs are written.
- **Tests.** ADM.FIE.01–09, 11 and 12 (`python/tests/test_international_admission.py`) and ADM.FIE.10 (`python/tests/test_international_intake.py`). ADM.FIE.07 and 08 pin D9 A: a user-confirmed alias counts, and a recorded-only or revoked one does not. ADM_ID_04 stays: at an EVF event a POL row without an SPWS start is PENDING. INTL.INV.02's IMSW bracket of 58 rows printed ITA now carries the flag.
- **Data.** Migration `20261017000001_fencer_name_fixes_mion_uijting.sql` corrects "ANNA-LISE Mion" to MION Annalise and "UIJTING Henh" to UIJTING Henk, and keeps each old form as an alias. It is keyed by name and birth year, because ids differ per environment. Migration `20261017000002_confirm_override_aliases.sql` records 12 alias pairs from signed-off override files as user-confirmed (GERTSMAN, GINZERY, KAMIŃSKA, KARMAN ×2, KORONA ×4, KUZMICHOVA, LYNCH, MCQUEEN). It is keyed the same way, skips a pair that is already confirmed, revoked or the fencer's own name, and changes no result. The key in `doc/overrides/IMEW-2024-2025.yaml` now names UIJTING Henk.
- **Tbilisi 2026.** Under this rule the 24 individual brackets give 65 results: 52 printed POL from 50 fencers, and 13 from 12 SPWS starters entered for other federations. These figures come from a read-only dry run on LOCAL on 2026-10-17. Points come from the active season's scoring configuration.
- **Related records corrected.** ADR-110's Context and §1 now say that an administrator may also add a fencer. ADR-018's Ranking entry line now follows ADR-110.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §2) — the FIE types come from the organizer registry

`FIE_TYPES` in `international_admission.py` is the set of tournament types of the organizers `python/pipeline/organizers.py` marks `fie_like`: MSW and PSW, unchanged. A federation added later is admitted under the FIE amendment by setting its flag in the registry. Tests: ROUTE.ORG.06.

## Amendment (2026-11-01, plan G41 A) — a name the source repeats in both name cells is read as an exception

Signed by the user in chat on 2026-11-01 ("All as recommended", G37–G46 of `doc/plans/partial-ingest-promote-results-sync-2026-10-31.html`).

### Context

Engarde, d'Artagnan, 4fence and FencingTime XML print a fencer's name in two cells, a surname cell and a first-name cell, which each parser joins. At PEW Madrid 2026 the organiser keyed one Polish fencer's whole name, given name first, into both cells (in the shape "ANNA KOWALSKA" / "Anna Kowalska"). Joined, the printed name began with a given name, so §1's rule named nobody and the row was PENDING; the first live results-sync cycle stopped on it (ADR-119, amendment of 2026-11-01). Every row of the ten Engarde events of the last 30 months was read on 2026-11-01: 2,735 of 2,740 keep the norm (one cell holds the surname, the other the given names, and neither repeats the other). Five break it, all keyed by one organiser, in two shapes: the whole name in both cells, or in the first-name cell ("KOWALSKA" / "Anna Kowalska"). A particle that a compound surname and a second given name share ("DE …" / "… De …") is the norm.

### Decision

- **The norm, checked before the cells are joined.** The four parsers check every row (`python/scrapers/name_cells.py`): a row where every word of one cell is in the other is a *source exception*. It keeps its printed name, so a listing's hash is unchanged, and its bracket records it (`ParsedTournament.source_exceptions`) with the readings the whole name allows: its words split once into a surname and the first given name, the surname before or after.
- **The same rule reads it.** Every roster fencer that the printed name or one of its readings names is a fit (`admit(readings=…)`). Exactly one fit with an SPWS start, or entered by POL at an FIE event, stores the row; anything else leaves it as before: PENDING when printed POL, rejected otherwise. A domestic exact lookup reads the readings the same way (`lookup_exact_with_readings`), and one that names nobody waits for a person (`source_exception`), so no fencer is ever created from a name the source printed twice.
- **Every exception is shown.** Each is listed by bracket, place, printed name and readings under "Source exceptions" in the staging report and kept on the run record's listing. The public log counts them per bracket and names no one (ADR-119 D12).
- **An exception stays an exception.** A bracket where more than one row breaks the norm, and more than one row in ten, has changed its layout: it is refused as not understood (`SourceNotUnderstood`), never read by guesswork. Its message names the bracket and the counts, so a pause may show it. One exception alone never trips it: Madrid 2026's TABLE EPEE MALE 4 holds one in seven rows.

### Alternatives considered

1. **An override entry by hand for each such row** (G40 A). Rejected: it puts the next one on a person's desk during the event, and the data shows the shape is an organiser's slip with one reading that the identity rule can decide.
2. **The norm as "the cells share no word".** Rejected on the data: a particle shared by a compound surname and a second given name is a normal row, and that test would have called it an exception.
3. **A per-row field for the readings.** Rejected: a listing's hash covers every field of every row, so a new field would make every CERT run recorded before the change unpromotable.

### Consequences

- New: `python/scrapers/name_cells.py`; `python/tests/test_name_cells.py` (NAME.CELLS.01–07); `python/tests/fixtures/engarde/name_cells_ten_events.json` (each final's places, printed federations and name cells of the ten events; no birth year).
- Changed: `ir.py` (`ParsedTournament.source_exceptions`); `scrapers/engarde.py`, `dartagnan.py`, `fourfence.py`, `fencingtime_xml.py`; `international_admission.admit`; `stages.py` (`_admit_international_rows`, `lookup_exact_with_readings`, the `source_exception` note); `plugins/resolve_fencers.py`; `plugins/staging_formatter.py`; `promotion/run_record.py`; `ingest_cli.py` (`source_exception_notes`, `exception_lines`); `promotion/results_sync.public_error`. Updated: ir.3 (`test_ir.py`).
- Proof on the source, read-only against LOCAL on 2026-11-01: Madrid 2026 plans through, its women's épée V2 place 11 to the one fencer of that surname and first name with an SPWS start; the event's two foreign exception rows are not stored; the nine earlier Engarde events plan exactly as before.

## Amendment (2026-11-01, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) plan G59 A) — a fencer found twice is one fit

Signed by the user in chat on 2026-11-01 ("All as recommended", G59–G61 of `doc/plans/partial-ingest-promote-results-sync-2026-10-31.html`).

At an FIE event a row is matched by identity and by a user-confirmed alias (the amendment of 2026-10-17). When the alias is the printed name without Polish letters, both routes find the same fencer. Since the readings of the previous amendment, `admit` counted that fencer twice and the row read "two roster fencers fit". The first source re-read refused Tbilisi 2026 and IMSW 2025 for it, and nothing was written. **The rule, restated:** a fit is a fencer, not a match. Each fencer counts once, however many of the printed name, its readings, identity and alias name them; two different fencers who fit are still two. Tests: IDENTITY.ONCE.01–04 (`python/tests/test_identity_counted_once.py`). Released 2026-11-01 (main `b65deadb`); the source re-read after it reads both events equal.


## Amendment (2026-11-22, FR-172) — the roster's nationality: one spelling, kept to the EVF ranking

Plan `doc/plans/roster-nationality-from-evf-2026-11-22.html` (rev 3; N1–N9 signed by the user in chat on 2026-11-22, „All as recommended”, after the user's own marks on N3 and N4). The plan holds names and stays out of the repository. This amendment records the decisions; the user signed it off in chat on 2026-11-22.

### Context

Measured read-only on PROD on 22 November 2026, against the 2,680 fencers of the EVF ranking (FR-171): 373 roster fencers; 123 match exactly one ranked fencer (folded name, same gender, an EVF category that the fencer's birth year gives). **20 of them held PL** in `tbl_fencer.txt_nationality` where EVF names another country. PL was there only as the column's default: their own stored results print EVF's country 145 times and POL never. The column also held the same country twice: PL for 346 fencers, POL for 23 (I14). The EVF parity check, `fn_event_results_for_parity`, counted `'PL'` only, so the 23 were left out of it (I26). Four fencers had no certain match (two namesakes on the ranking; two whose EVF category disagrees with their birth year) and EVF gives one as OTH. For one fencer the season table (§3) holds another country (NED) than EVF for 2025/26 and 2024/25, fixed by the results that printed it.

### Decision

- **One spelling.** `tbl_fencer.txt_nationality` holds a three-letter code, POL for Poland (N2): every PL became POL, the column defaults to POL, and the column admits nothing else (`CHECK (txt_nationality ~ '^[A-Z]{3}$')`, N9). Every path that creates a fencer writes the source's code folded the same way (`international_admission.roster_nationality`: PL becomes POL, an empty or unreadable value becomes POL): Stage 0, `resolve_fencers`, the orchestrator, the Phase 5 seed increments, promote's plan, and `fn_split_fencer_from_alias`. The parity check reads POL (I26).
- **The 20 take EVF's country** (N1); the four uncertain fencers take POL and the OTH one USA, as the user marked them (N4). Migration `20261122000002_roster_nationality_from_evf.sql` names each fencer's id and the value it holds (PL), so CERT and PROD, which hold the same 25 rows, change alike and a fresh database changes nothing.
- **The season table** (N3, N7): for the one fencer, 2024/25 and 2025/26 are an administrator's POL (`enum_source = 'ADMIN'`), which the results trigger keeps as entered. Every other season row stays as the results fixed it.
- **Kept to the ranking monthly** (N5): after `evf-ranking-sync.yml` reads the ranking, each environment's roster is compared with it (`python/tools/unify_roster_nationality.py`). A fencer with a birth year who matches exactly one ranked fencer of the same gender, in an EVF category the birth year gives in the active season or the one before, takes EVF's country when it is a fencing code (never OTH); each write names the fencer's id and current value; every change is reported on Telegram. The workflow runs CERT and then PROD in their write lanes, `cert-write` and `prod-write`, since it now writes `tbl_fencer`.
- **The column stays** (N6, O4): it is now right and kept right. O4 stays open: retiring it in favour of the season table is its own decision.
- **A nationality change rescores nothing** (N8): see [ADR-072](072-cdc-recompute-debounce.md)'s amendment of the same date.

### Alternatives considered

1. **Leave the 20 as PL** (N1 B). Rejected: Stage 0 refuses a name match when a result prints another country than the stored one, so every result these fencers fence abroad stays unmatched for a reason that is only a default.
2. **Fix I26 only and keep both spellings** (N2 B). Rejected: every reader would have to fold PL and POL forever, and a new writer can bring the mix back; the database rule stops that (N9).
3. **Take EVF's country for the uncertain** (N4 B). Rejected by the user's marks: their namesakes on the ranking are other fencers.
4. **A report only, nothing written monthly** (N5 B). Rejected: the roster would drift again between reports, and the rule changes only unique, certain matches.

### Consequences

- New: migration `20261122000002_roster_nationality_from_evf.sql`; `python/tools/unify_roster_nationality.py`; `supabase/tests/136_roster_nationality.sql` (RNAT.01–07); `python/tests/test_roster_nationality.py` (RNAT.09–16).
- Changed: `international_admission.py` (`roster_nationality`), `stages.py`, `plugins/resolve_fencers.py`, `orchestrator.py`, `promotion/plan.py`, `tools/phase5_runner.py`, `tools/extract_evf_given_names.py` (the roster step, `--env`), `export_seed.py` (an administrator's season row is exported; the results rebuild the others), `.github/workflows/evf-ranking-sync.yml` (two jobs), the LOCAL seed (`seed_prod_2026-11-17.sql`, as the migration), and 24 pgTAP files whose fixtures inserted fencers as PL.
- Proof: the rule run read-only against PROD before the migration proposed exactly the 20 of N1; the LOCAL rehearsal of the migration left POL 348, the 25 codes and the two administrator rows, and queued no recompute.

## Amendment (2026-11-30, I161) — N5 runs after each read, not monthly

**Status:** Accepted (the user signed this text in chat on 2026-11-30, „Sign all four”). It corrects one word and decides nothing new.

N5 above says „Kept to the ranking monthly”. Since the [ADR-079](079-event-self-registration-identity.md) amendment of 2026-11-22 (FR-174), the read of the EVF ranking runs when a read is due, and not monthly. N5's rule does not change: the roster step runs after each read, in each environment. Since the ADR-079 amendment of 2026-11-30 (FR-179), the country fill of the entries of each current EVF event runs after the roster step. Plan `doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html` (I161).

## Amendment (2026-12-05, D17–D19) — the tests of FR-172 name no stored fencer

**Status:** Accepted (the user signed D17 A, D18 A and D19 A in chat on 2026-12-05: „A for all three”). It changes tests only. The decisions above do not change.

On 2026-12-05 the test RNAT.16 failed on the seed of PROD. An administrator changed one season nationality on PROD on 2026-12-01, and the test held the old value as a constant. The user objected: „why is the country of a given fencer in the test”. RNAT.06 and RNAT.07 had the same defect. In a new database the migration of 2026-11-22 changes nothing, so the two tests compared the seed of PROD with constants.

- The amendment retires RNAT.06. The test held 25 stored fencers with their codes, and it tested no rule. RNAT.03 keeps the rule of the code.
- RNAT.07 writes its own fencer. An administrator row with POL stays when a result prints NED, and when a refresh runs.
- RNAT.16 uses invented rows. It checks the form of the administrator block of the seed. It also runs the full export with two invented administrator rows.

Thus `supabase/tests/136_roster_nationality.sql` holds RNAT.01–05 and RNAT.07. The proof of the migration of 2026-11-22 stays its LOCAL rehearsal and its release (Consequences of the Amendment of 2026-11-22). Plan: `doc/plans/fixes-after-munich-trial-release-1-build-report-2026-12-05.html`, section 00.
