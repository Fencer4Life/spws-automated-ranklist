# ADR-123: A Result Keeps Its Source Place, and the Fencers Table Refuses an Impossible Birth Year

**Status:** Accepted (the user signed plan rev 3 and this text in chat on 2026-12-02. The words are in the Context). Release 1 (§1 to §3) is built test-first on branch `claude/birth-year-range-and-move-report`, and released on 2026-12-02 (main `4cc10b3a`; CI run 46927133158 and Release run 46928579036 green; the triggers checked on CERT and PROD). Release 2 (§4 to §6) is signed, and its work is not started.

**Date:** 2026-12-02

**Amends:** [ADR-072](072-cdc-recompute-debounce.md) (the recompute reports each result that it files under another V-cat and checks the places), [ADR-049](049-joint-pool-split-flag.md) (the renumber of a category starts from the source places, release 2), [ADR-079](079-event-self-registration-identity.md) (the registration rule of the birth year also guards the fencers table).

**Relates to:** [ADR-056](056-vcat-from-birthyear.md) (the V-cat comes from the birth year), [ADR-093](093-registration-as-birth-year-source.md) §4 (a bound stops a typing error, not a chosen wrong year), [ADR-103](103-spws-place-medal-engine-per-type.md) (the module `PER_CATEGORY_RENUMBER`), [ADR-104](104-spws-evf-joined-engine-replaces-place-medal.md) §3 (the category order of the 2026/27 engine), [ADR-105](105-international-results-keep-source-bracket.md) (an international result keeps its source bracket and its own place).

**Source:** `doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html` (rev 3, signed), `doc/plans/recompute-keeps-fenced-order-on-vcat-move-pixel-sheet-2026-12-02.html` (approved), `supabase/migrations/20261202000001_fencer_birth_year_range.sql`, `python/pipeline/plugins/ingest.py`, `python/pipeline/recompute/worker.py`, `frontend/src/components/BirthYearReview.svelte`

## Context

Two incidents in 2026 had one cause: the recompute renumbers each category from the stored places alone, and nobody looked at the result.

**The recompute loses the order of a joint listing.** The recompute files each result under the V-cat of the governed birth year (`Commit._commit_recompute`, `python/pipeline/plugins/ingest.py`). Then `PerCategoryRenumber` renumbers each category from the stored places (`python/pipeline/joined_brackets/__init__.py`, `dense_rank`). A result stores no place of its source listing. 0 of 2,111 PPW and MPW results of 2023-2024 to 2026-2027 have `enum_source_age_category`, and `tbl_result` has no column for a source place (query of 2026-12-02). Thus a result that moves to another V-cat brings its old category place, and a result that returns loses the order of the others.

The renumber keeps a repeated place: the dense rank of 1, 1, 2, 3, 4, 5 is 1, 1, 2, 3, 4, 5.

- On 2026-07-14, the confirmation of one birth year (fencer 260) moved her from V0 to V1. In `PPW1-V1-F-EPEE-2024-2025` and in `MPW-V1-F-EPEE-2024-2025` she kept her V0 place 2 and tied with the V1 fencer who held place 2 (I8, I11). No message followed.
- On 2026-11-22, a signed-in administrator saved a birth year of `-1972` for fencer 164. The fencers table accepted it. The drain filed her result under V4 in a new tournament and renumbered the five other fencers of her tournament. On 2026-11-29, the correction of the year filed her result back with her old place 1. The tournament then held two results at place 1 (I10).
- The audit log holds 7 V-cat moves of a result inside one SPWS event, all on 2026-07-14: 4 domestic and 3 international. Two of the four domestic moves produce a repeated place.

**The 2026/27 engine does not have this defect.** Its places keep the place of the whole joined listing, and each tournament holds the category order (ADR-104 §3). 25 of 30 tournaments of 2026-2027 carry an order. The exposure is the EVF classic seasons: 487 PPW, MPW, PPS and MPS tournaments of 2023-2024 to 2025-2026. Three tournaments of 2025-2026 carry the joint-pool flag. Their results still count in the rolling ranking of 2026-2027.

**The fencers table has no range check on the birth year.** The registration table refuses a declared year outside the registration rule (ADR-079, amendment of 2026-11-21, FR-168). `tbl_fencer` has one check constraint, on the nationality, and `fn_update_fencer_birth_year` saves any integer. At least four code paths write a birth year through that function. They are the admin screen, `db_connector.py`, the registration edit of an administrator and the promote apply.

On 2026-12-02, PROD, CERT and LOCAL held no birth year outside the range of 2026/27 (1906 to 1997). The lowest year was 1929 and the highest was 1996.

**The two tournaments of I11 have a source.** On 2026-12-02, the FTL Final Results API gave the listing of the MPW event of June 2025: 19 entries, all finished. The listing of women's épée, categories 0 and 1, gave 6 results. The PPW1 listing is no longer online.

The user signed plan rev 3 on 2026-12-02 with the words "Q1 A, Q2 A, Q3 A" and "all as recommended. go". The user signed the text of this record the same day with the words "I Approve." The user decided Q5 (reuse the registration rule), Q6 (no tie at place 2, use the FTL API, and renumber PPW1) and Q10 (the user tells whether four more tournaments are correct) in their own words.

## Decision

### 1 · The fencers table refuses a birth year outside the registration range (release 1, FR-182)

The fencers table uses the rule of the registration table. The youngest allowed year is the later year of the newest season minus 30. The oldest allowed year is this year minus 120. The database computes both edges on every use with `fn_registration_birth_year_bounds(season end year, today)`. No edge is stored.

- **Two triggers.** `trg_fencer_birth_year_range_insert` checks an insert. `trg_fencer_birth_year_range_update` checks an update that changes `int_birth_year`. A stored year never blocks an unrelated update. Both call `fn_fencer_birth_year_range` (migration `20261202000001`). The function is `SECURITY DEFINER`, and its `EXECUTE` right is revoked from PUBLIC, `anon` and `authenticated`.
- **The season.** A fencer row has no season. The function uses the newest season, the one with the latest end date. That season is never younger than the season of any event, so this rule is never stricter than the registration rule. If no season exists, the trigger does not check.
- **NULL stays allowed.** Nine fencers have no birth year.
- **The refusal.** The error is `FENCER_BIRTH_YEAR_OUT_OF_RANGE: <year> outside <oldest>–<youngest>`, with the code `check_violation`.
- **The review screen of the administrator.** `BirthYearReview.svelte` uses `birthYearRange`, `inRange`, `cleanYearInput` and `isYearRefusal` of the registration form. The box keeps digits only, so a minus sign never reaches it. The save button stays off outside the range. A line below the box names the range. A refusal of the database shows the range, not the error code. `App.svelte` passes the later year of the newest season. The user approved the before and after pixel sheet on 2026-12-02. The box has the type text, so the hover arrows of a number box are gone (item I1 of the sheet).

### 2 · A recompute names each result that it files under another V-cat (release 1, FR-183)

`Commit._commit_recompute` compares the stored V-cat of each result with the V-cat of its governed birth year. It writes the list into `ctx["committed"]["moved"]`, with the name of the module in `ctx["committed"]["module"]`. The tournament codes come from `tbl_tournament.txt_code`.

`_default_run_recompute` in `python/pipeline/recompute/worker.py` sends one Telegram message for each SPWS event. The message names the fencer id, the place and both tournament codes, with a maximum of 15 lines. The repository and its job logs are public, so the job log holds counts only.

In release 1, a move into a category of another source bracket keeps today's rule: the places are renumbered as before. Only the message is new (Q3 A).

### 3 · A place check after each recompute (release 1, FR-183)

After a recompute of classic brackets (`PER_CATEGORY_RENUMBER`), `_check_places` reports each gap in the places of a tournament. It also reports each repeated place that the tournament did not have before the recompute. The worker reads the places before the flow and compares them after it.

- **Joined brackets and international brackets are not checked.** The 2026/27 engine keeps joined places (ADR-104 §3). An international result keeps its source place (ADR-105). Both can hold gaps and ties by design.
- **Neither report raises, blocks a write or changes a place.** This follows the rule of 2026-11-29: an expectation never drops or blocks data. The administrator gets a Telegram message.

### 4 · A result stores its source place and its source bracket (release 2, FR-184)

A migration adds two columns to `tbl_result`:

- `int_source_place`: the place that the results listing gives the fencer in the source bracket. The value is greater than 0. NULL is allowed.
- `txt_source_bracket`: the results URL of the source bracket, or the tournament code if the tournament has no URL. NULL is allowed.

The user signed both names in Q2 A. Tournament ids differ between the environments (771 on LOCAL, 699 on PROD and 1607 on CERT for the tournament of I7), so a tournament id cannot name a source bracket.

- A new migration replaces `fn_ingest_tournament_results`. It stores both values from each element of `p_results`. Migration `20260511000001` did the same for the source V-cat.
- `RowPlan` gets the source place. `_row` writes both values. `pzsz_commit.py` and `review_cli.py` write them too.
- The promote apply names no column of `tbl_result` and uses `jsonb_populate`, so both values travel with the row (RSRC.04).
- `export_seed.py` writes both columns.

### 5 · The recompute renumbers from the source places (release 2, FR-185)

`fetch_event_results` reads both columns, and `LoadCommitted` carries them. In the `PER_CATEGORY_RENUMBER` branch, a group of results with one source bracket and a source place for each result renumbers from the source places. Thus a result that leaves a V-cat and returns finds every place as it was. A result that only leaves lets the other places close up to 1 to K-1 in the same order.

A group with more than one source bracket, or with a result that has no source place, keeps today's rule. A Telegram message names the tournament and says that the places do not compare (Q3 A).

### 6 · A backfill from the current place and the current tournament (release 2)

`fn_backfill_source_place()` sets both values for each result of a tournament without the joint-pool flag (Q4 A). It uses the current place and the current tournament. It is idempotent. `seed_post_backfill.sql` calls it, because migrations run before the seed (amendment of ADR-036). The three tournaments of 2025-2026 with the joint-pool flag stay empty. Their recompute keeps today's rule and sends the message of §5.

The 2026/27 recompute and the international recompute do not change (RORD.06).

## Alternatives considered

1. **Keep the category order for the EVF classic seasons (Q2 B).** Not chosen. The user signed Q2 A on 2026-12-02. The plan of 2026-10-01 named both designs. A category order describes the whole joined listing in one string (ADR-104 §3). The source place belongs to one result and travels with it. Thus a move out and back needs no other row.
2. **No change, and repair each tournament by hand (Q2 C).** Rejected. The defect came back twice in 2026 (2026-07-14 and 2026-11-22), and each repair needs a person to see the damage first.
3. **A fixed range of 1900 to 2020 on the fencers table.** Dropped by the user on 2026-12-02 (Q5). The registration rule has a dynamic range that fits a human fencer, and one function decides both tables.
4. **A check in the admin screen only.** Rejected. At least four code paths write the birth year through `fn_update_fencer_birth_year`, and a screen check guards one of them. The screen check is added as the first layer, as the registration form does.
5. **Block the recompute when a move would repeat a place.** Rejected. The rule of 2026-11-29 says that an expectation never drops or blocks data. The administrator gets a Telegram message. Release 1 reports, and release 2 renumbers from the source.
6. **Read the source listings again for the three joint-pool tournaments (Q4 B).** Not chosen. The user never re-ingests a closed season. The FTL API reaches June 2025, so it can read them if the user changes that rule.

## Consequences

**New or changed in release 1.**

- Migration `20261202000001_fencer_birth_year_range.sql`: the function and the two triggers.
- `supabase/tests/149_fencer_birth_year_range.sql`: BYRANGE.01–05, with the edges computed from the clock and the newest season.
- `supabase/tests/09_rolling_score.sql`: the fixture season TST-ROOT is 1999-2000 and its fencer is born in 1946. The old fixture used a birth year of 1796, and the trigger refuses it.
- `python/pipeline/plugins/ingest.py`, `python/pipeline/recompute/worker.py`, `python/pipeline/db_connector.py`, `python/pipeline/types.py`, `python/pipeline/plugins/recompute.py`: the move report and the place check.
- `frontend/src/components/BirthYearReview.svelte`, `frontend/src/lib/birthYearRange.ts`, `frontend/src/App.svelte`.
- No workflow, no secret and no bot command changes. Release 1 changes no place and no score.

**Data repairs of 2026-12-02.** `MPW-V1-F-EPEE-2024-2025` is repaired on PROD from the FTL API result: fencer 127 goes from place 2 to place 3 (Q8 A). `PPW1-V1-F-EPEE-2024-2025` is renumbered on PROD: fencer 127 keeps place 2, fencer 260 gets 3, fencer 201 gets 4 and fencer 150 gets 5 (Q9 A). The CERT repair needs the second word of the user.

**Tests.**

- Release 1, pgTAP: BYRANGE.01–05 (file 149). The pgTAP total is 2020.
- Release 1, Vitest: BYRANGE.UI.01–03 (`BirthYearReview.test.ts`, `birthYearRange.test.ts`).
- Release 1, pytest: RORD.03, RORD.07 and RORD.08 (`python/tests/test_recompute_moves_and_places.py`).
- Release 2, pytest: RORD.01, RORD.02, RORD.04, RORD.05, RORD.06 and RORD.09.
- Release 2, pgTAP: RSRC.01–05. FR-184 and FR-185 enter the traceability matrix with release 2.

**Not fixed here.**

- Four more domestic tournaments of the EVF classic seasons hold a repeated place other than 3: `GP1-V0-M-EPEE-2023-2024` (place 4), `GP6-V0-M-EPEE-2023-2024` (place 6), `MPW-V1-M-EPEE-2023-2024` (place 10) and `PPW2-V1-M-EPEE-2024-2025` (place 8). A tie can be correct. Nothing changes until the user says (Q10).
- The three joint-pool tournaments of 2025-2026 have no source place after the backfill.
- A birth year that is wrong but inside the range passes the check. ADR-093 §4 says the same: a bound stops a typing error, not a chosen wrong year.

## Open items

1. **Q10.** The user says whether the four tournaments above are correct. Recommendation: the user tells. If a place is wrong, the user names the tournament, and a repair is planned like Q8. This item is open.
2. **The CERT repair of the two tournaments of I11.** It needs the second typed word of the user. This item is open.
3. **Release 2** (§4 to §6) is signed, and its work is not started. Its branch is `claude/results-keep-source-place`. It starts after release 1 is on PROD.
