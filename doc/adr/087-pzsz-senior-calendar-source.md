# ADR-087: PZSz as a fourth event source — Polish national senior events on the calendar

**Status:** Accepted (proposed 2026-09-03, accepted 2026-09-04). Implemented and released to CERT and PROD. Amended 2026-10-06 (the JavaScript check fails the run; the PZSz id reaches PROD), released and verified on PROD. Amended 2026-10-07 (the sync keeps the dates of an event that has started). Amended 2026-10-07 by [ADR-112](112-pzsz-start-lists-are-stored-inputs.md): the daily job also captures start lists, and the JavaScript check no longer blocks an ingest once a list is stored.
**Date:** 2026-09-03
**Amends:** [ADR-084](084-calendar-quarter-barrel-event-card.md) §F and §11 (`registryOf()` widens from three registries to four; a fourth hue enters the organizer channel; `PanelType` gains a fifth member)
**Relates to:** [ADR-046](046-pew-weapon-suffix.md) (the event-code shape this extends with a gender letter), [ADR-081](081-cert-prod-event-reconciler.md) (childless CREATE, field ownership, code-keyed reconcile), [ADR-028](028-evf-calendar-results-import.md) (the calendar-source precedent this deliberately does not generalise), [ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md) (the partially-published-season lesson applied before it bit), [ADR-083](083-server-enforced-authorization.md) (grants are table-level, so the new column needs none)
**Source:** `doc/plans/pzsz-kalendarz-seniorski-2026-09-03.html`, `supabase/migrations/20260903000001_pzsz_organizer_and_event_id.sql`, `python/scrapers/pzsz_calendar.py`, `python/scrapers/pzsz_sync.py`
**Amended by:** [ADR-117](117-results-links-admin-only.md) (§7: the create writes no results slot; the event page is not stored, and can be rebuilt from `id_pzsz_event`).
**Amended by:** [ADR-088](088-calendar-location-contract.md) (PZSz adopts the shared location contract and gains venue-title extraction from the komunikat's `Miejsce Zawodów` line, which §7 here read past and discarded; the city path is unchanged in output), [ADR-116](116-pzsz-calendar-browser-read-and-letter-passes.md) (§4: a headless browser engine reads past the JavaScript check, superseding the 2026-10-06 amendment's "the check fails the run"; §7: the letter is read for the venue address, fee and dates by four abstaining passes, not the single `Miejsce Zawodów` line; §9: the run processes each event and field independently and never stops part-way).
**Amended by:** [ADR-121](121-ftl-final-results-api-reader.md) (§2: promote finds a PZSz event on PROD by its PZSz ID, before the code).

## Context

Polish veterans also enter senior national competitions, fencing the same pools as
people half their age. The calendar carried SPWS (PPW/MPW), EVF (PEW) and FIE
(MEW/MSW/PSW) events and nothing at all from Polski Związek Szermierczy, the national
federation — so a veteran planning to test themselves at a senior national competition
had to look somewhere else entirely.

The goal is to encourage veterans into harder fields. That splits into two deliverables
and this ADR records the first only: **PZSz as a fourth organizer, its senior calendar
scraped, its events shown in their own hue.** Ingesting and scoring veteran results from
those events is deliberately deferred — see §7.

### The source, measured

`pzszerm.pl/zawody/kalendarium-zawodow/` is WordPress, server-rendered, no JavaScript.
Rows are `td.tab-row` cells: name (linked to `…/zawody/?id=NNNN`), age category, weapons,
season, start date, end date, location, attachments. Detail pages additionally carry a
full weapon × gender tournament breakdown, so nothing like `evf_calendar.py`'s
invitation-PDF weapon archaeology is needed.

Six PPS events were verified live on 3 September 2026 — two rounds, three weapons. A PPS
round is three separate competitions in three cities, unlike PPW where a round is one
weekend in one hall.

| PZSz id | Round | Weapon | City | Dates | Code |
| --- | --- | --- | --- | --- | --- |
| 4588 | I | sabre | Poznań | 03.10.2026 | `PPS1s-2026-2027` |
| 4581 | I | foil | Gdańsk | 24–25.10.2026 | `PPS1f-2026-2027` |
| 4596 | I | épée | Szczecin | 24–25.10.2026 | `PPS1e-2026-2027` |
| 4591 | II | sabre | Konin | 21.11.2026 | `PPS2s-2026-2027` |
| 4599 | II | épée | Warszawa | 21–22.11.2026 | `PPS2e-2026-2027` |
| 4585 | II | foil | Wrocław | 05–06.12.2026 | `PPS2f-2026-2027` |

MPS is unannounced rather than missed: the name-only MPS query returns 10 rows spanning
2021–2026, the newest being last season's. Rounds III and IV are likewise unpublished. A
partially-published season is therefore normal, and later rounds are picked up on
subsequent runs — this is the ADR-086 lesson applied before it bites, where an unannounced
EVF stub fail-closed a whole season scrape for nine days from 19 August 2026.

### The finding that shapes the whole scraper

**The listing caps at 70 rows, with no pagination, no error and no outward sign — and
different filters return entirely different 70-row windows.**

| Query | Rows | Verdict |
| --- | --- | --- |
| no filter | 70 | capped; descending, earliest 14.11.2026 — Sept/Oct 2026 invisible |
| `Kategorie_wiekowe = Seniorzy (S)` | 70 | capped |
| `Nazwa = Puchar Polski senior` | 70 | capped |
| `SezonAutocomplete = 2026/2027` | 70 | capped |
| `Nazwa` + `SezonAutocomplete` | 6 | complete |

Reading the obvious default view would have silently lost all three round I events. The
cap truncates from the bottom of a descending render, and its earliest row is 14.11.2026.

### Source data quality

Live rows carry an end date of **11.05.0251** (id 4307), the typo **mężćzyzn** (id 4412),
and inconsistent `Seniorów`/`seniorów` casing inside one series. Every one of these fails
silently if handled wrongly — no exception, no error, just wrong data on a calendar a
fencer plans around.

## Decision

### 1 · PZSz is a fourth organizer, inserted by migration

`tbl_organizer` rows exist only in the PROD seed dumps (`supabase/seed_prod_*.sql:14-16`);
no migration has ever inserted one. Two constraints decide the vehicle:

- Migrations run **before** the seed dump on CI and on `db reset`, so the insert must be
  idempotent and must survive the seed re-inserting the other three codes.
- `python/pipeline/promote.py` resolves `id_organizer` to PROD **by code** and produces a
  NULL for an unresolved code, which a NOT NULL column then rejects (ADR-081).

```sql
INSERT INTO tbl_organizer (txt_code, txt_name)
VALUES ('PZSz', 'Polski Związek Szermierczy')
ON CONFLICT (txt_code) DO NOTHING;
```

`idx_organizer_code` (`20250301000001_enums_tables_indexes.sql:169`) backs the
`ON CONFLICT`. **The ordering is a constraint, not tidiness:** PZSz must exist on CERT and
PROD before the first calendar promote runs, or that promote fails outright.

The name stays Polish. *Związek* has no clean English equivalent, and the sibling row
*Stowarzyszenie Polskich Weteranów Szermierki* is already stored untranslated.

### 2 · `tbl_event.id_pzsz_event` is the durable identity

An INTEGER column with a **per-season** partial unique index
(`idx_tbl_event_pzsz_season`), mirroring `idx_tbl_event_evf_calendar_season`. It earns its
place three times:

- **Stable identity.** PZSz names drift and carry live typos. An id survives a rename; a
  name-based match would create a duplicate event.
- **The re-check key.** The fill-when-available pass needs to know which detail page
  belongs to which of our rows.
- **Change detection.** A row whose id we hold but which vanishes from the listing is a
  cancellation or a re-key, and is surfaced rather than silently dropped.

Matching is **by source id first, by code only as a fallback**. That order is load-bearing:
a round moving from I to II changes the code, and a code-first match would read that as
*delete one event, create another*, taking any registrations with it. The code fallback
exists for the other direction — adopting a row an admin entered by hand rather than
duplicating it.

### 3 · Our season window decides membership; theirs is pagination

PZSz does not define seasons the way we do, so **their season label decides nothing**. An
event belongs to `SPWS-2026-2027` if and only if its dates fall inside our own
`tbl_season.dt_start … dt_end`.

`SezonAutocomplete` is demoted to what it actually is: a pagination key for getting under
the 70-row cap — worthless as semantics, load-bearing as access. The scraper reads our
active season, derives the PZSz keys the window touches (`{2025/2026, 2026/2027,
2027/2028}` for 2026-07-13 … 2027-07-15), fetches each series × key, unions on the PZSz
id, and date-filters against our window. Verified live:

```
'Puchar Polski senior'      2025/2026 → 13    'Mistrzostwa Polski senior' 2025/2026 →  1
'Puchar Polski senior'      2026/2027 →  6    'Mistrzostwa Polski senior' 2026/2027 →  0
'Puchar Polski senior'      2027/2028 →  0    'Mistrzostwa Polski senior' 2027/2028 →  0

union 20 rows  →  date-filtered to SPWS-2026-2027  →  6 events
```

Three measured properties make this safe. A season key PZSz does not have returns **zero**
rows, not the unfiltered 70 (confirmed against 2027/2028) — which is what lets the
candidate set run a year ahead of publication. `Nazwa` matches case-insensitively as a
substring, so the ASCII-safe `Puchar Polski senior` catches both casings while excluding
`juniorów`, and removes the percent-encoding trap where a raw `ó` returns zero. And
`Nazwa` alone is not sufficient — it returns the capped 70, so the season key is required
as pagination even though it is ignored as meaning.

The `pzsz_season` cell is still captured, purely as provenance.

### 4 · Any response of exactly the cap is presumed truncated and raises

`assert_not_truncated()` is the one assertion that stops this scraper failing quietly. It
raises at `len(rows) >= 70` rather than `== 70`, so a source that later raises its own cap
does not sail past it. The cost is a false alarm on the day a query legitimately returns
70 rows; the alternative cost is missing events on a calendar veterans plan around.

The cap is not currently biting — the narrowed query returns 6 rows this season and 13
last. A third narrowing axis is held in reserve: `Bronie[0]`, giving `Nazwa` × season ×
weapon at roughly five rows apiece.

**A last-seen-id cursor does not replace this.** The listing exposes no offset parameter;
the detail page of a future event carries only name, start date, city and organizing club
(verified on id 4588), so the fields we need exist only on the listing row; and ids are
creation order, not date order (id 4637 is July 2027, id 4661 is December 2026), so
`last + 1` would find only newly created rows and never revisit an edited one — a moved
date, a changed venue, a cancellation. For a calendar that is precisely the wrong failure
mode.

### 5 · Event codes follow ADR-046, with an uppercase gender letter

Round number, then lowercase weapon letters, then the season suffix. MPS carries no round
(`MPSefs-2026-2027`), because a championship is not a round of anything.

A PPS round is occasionally split by gender, and the two halves are **separate
competitions, not one event over two days** — verified on both seasons that show it. Round
IV épée 2025/2026 ran men in Gliwice 16–17.05 and women in Warszawa 17.05; the 2024/2025
equivalent ran men in Gliwice under PIAST GLIWICE and women in Warszawa under AZS AWF
WARSZAWA — different cities, different organizing clubs, six days apart. Both collide on
`PPS4e`.

The rule is an uppercase gender letter before the weapon letters: **`PPS4We` for women and
`PPS4Me` for men.**

**W, not the F this codebase would otherwise imply.** Event-code weapon letters are English
(`_WEAPON_LETTERS = {"EPEE": "e", "FOIL": "f", "SABRE": "s"}`) while the project's gender
letters are M/F (`enum_gender_type AS ENUM ('M','F')`, and tournament codes read
`MPW-V0-F-EPEE`). Following that convention here would give `PPS4Fe` — one case-fold from
`PPS4fe`, in a scheme whose trailing lowercase run *is* the weapon list. **F is foil.** So
the existing gender convention cannot be inherited, and W is the letter carrying no weapon
meaning. The Polish `K` would dodge the clash too, but sets a Polish gender letter against
English weapon letters inside one code.

Uppercase also keeps the gender letter clear of the lowercase weapon run, so
`weaponLetters()`'s trailing `/[efs]+$/` still resolves `E`, and `panelLabel()` degrades to
a readable `PPS4W` / `PPS4M` on the 48px tile. No announced 2026/2027 event exercises this,
so it ships with a fail-loud collision guard: two events resolving to one code raise
(`PzszCodeCollisionError`) rather than overwrite, mirroring `evf_calendar.py`'s
`CalendarIntegrityError`.

### 6 · Events are created childless — no tournament rows

`tbl_tournament.enum_age_category` is NOT NULL over V0..V4, and a senior bracket has no
honest value for it. That question belongs to the scoring deliverable, so this creates no
tournament rows at all.

This is a supported state, not a workaround. ADR-081 records that the reconciler's CREATE
is childless, and ADR-084 deliberately reads weapons from the code (`weaponLetters()`)
rather than from `arr_weapons`, precisely because that column cannot express "unknown" —
86 of 96 CERT rows sit on its all-three default. Tiles and cards therefore render weapons
correctly with zero tournaments present, verified on LOCAL.

### 7 · What PZSz publishes per event, and what it does not

Measured 3 September 2026 across seven live komunikat PDFs and all thirteen PPS detail
pages of the 2025/2026 season.

| Field | Column | Source | Availability | Verdict |
| --- | --- | --- | --- | --- |
| Invitation letter | `url_invitation` | detail page, *Komunikaty organizatora* | 13/13 | build |
| Venue city | `txt_location` | listing, *Miejsce* | 6/6 | build |
| Venue street address | `txt_venue_address` | komunikat PDF | 7/7 | build |
| Registration deadline | — | — | 0/7 | not published |
| Registration link | — | — | 0/7 | not published |

**The invitation is a fill-when-available loop.** Every PPS event of 2025/2026 carries a
komunikat; none of the six 2026/2027 events does yet — their detail pages read *Brak
komunikatów*. The letter is published closer to the event, so the field cannot be filled at
first scrape. Each daily run re-visits the detail page of every PZSz event in the active
season and fills the field the first time the section stops being empty. **Fill-blank-only:**
an admin-entered URL is never overwritten, matching the reconciler's existing field-ownership
split (ADR-081).

**The EVF PDF heuristic does not transfer.** `parse_event_detail_html()` finds an EVF
invitation by testing `href.lower().endswith(".pdf")`. The PZSz URL is
`/test/fileDownload.php?fileId=…` — an opaque download endpoint with no extension at all,
so that rule finds nothing. PZSz anchors on the labelled *Komunikaty organizatora* section
instead, which is a statement about what the section *is* rather than a guess about how a
file happens to be named.

**`url_registration` and `dt_registration_deadline` stay NULL, asserted rather than merely
unset.** All seven komunikaty resolve entry to *"zgodnie z regulaminem PZS"*, the
federation's standing regulations; the only concrete cutoff any of them states is
confirmation to the Technical Committee 45 minutes before the start, which is a check-in
rule at the venue. Zero of seven reference a registration host. Entry runs through the
licence system behind `pzszerm.pl/logowanie/` — club-mediated and login-walled. A non-empty
`url_registration` plus `dt_end` is what lights the tile's live-registration dot (ADR-084
§G), so a plausible-looking value would tell a veteran they can enter when they cannot. An
empty field states the truth.

The deadline harvest ships **off**, behind the same `HARVEST_DEADLINE` flag EVF uses, for
the same recorded reason: EVF measured a live yield of 0 in 13, PZSz measures 0 in 7.

### 8 · A fifth panel type and a fourth registry — amending ADR-084

`panelType()` switches on `txt_code`, not on `id_organizer`, so the hue hangs off the new
prefix rather than the foreign key. `/^(PPS|MPS)/` is matched **before** the `ppw`
fallback and **after** the `MPW` branch: PPS shares its first two letters with PPW and MPS
with MPW, so the branch must be specific enough not to swallow them and early enough to be
reached at all.

| Surface | Change |
| --- | --- |
| `PanelType` | gains `'pzs'` |
| `panelType()` | `/^(PPS|MPS)/` before the `ppw` fallback |
| `registryOf()` | return union widens to `'SPWS' \| 'EVF' \| 'FIE' \| 'PZSz'` |
| `EventCard.svelte` | `.card.pzs` (`--edge`), `.ccd.pzs` registry chip |
| `CalendarBarrel.svelte` | `.p.pzs`, `.p.soon.pzs`, `.crt.pzs` |

Existing edges are `#2e7d52` green (SPWS), `#1f6fb0` blue (EVF), `#b1791d` amber (FIE).
PZSz's own brand red is `#c72626`; the desaturated `#c05555` keeps the family coherent
while staying recognisably theirs.

These events are domestic, so `isInternationalEvent()` is **untouched** and they appear in
the default `ppw` scope — which is the point. A veteran should see them without hunting for
a toggle.

### 9 · A separate workflow, the same cron, and `queue: max` across `prod-write`

`.github/workflows/pzsz-sync.yml` runs at `'0 6 * * *'` *(since 2026-10-24 `'23 6 * * *'`, still with `evf-sync.yml`, off the start of the hour where GitHub delays scheduled runs; WFCRON.01)*, the same minute as
`evf-sync.yml`. **Not a job inside `evf-sync.yml`:** a job there shares one run identity —
a single red/green, one re-run button, one set of EVF-specific `workflow_dispatch` inputs.
Job-level independence would be real; run-level independence would not, and the run is what
an operator looks at.

The scrape job carries **no** concurrency group — it touches nothing on PROD, so it runs
genuinely in parallel with the EVF scrape. Only the promote joins `prod-write`, with
`if: ${{ !cancelled() }}`, which is not cosmetic: `evf-sync.yml` documents that without it
an upstream failure silently *skips* the promote, costing 13 unpromoted events on
14 July 2026.

**`queue: max` goes on every member of `prod-write`, not only the new job.** GitHub's
documented default is that only one job may be pending per group, and a newly queued job
*cancels* the already-pending one; `cancel-in-progress: false` does not cover this.
Protecting only the new job would leave it cancellable by the others, and cancelled is not
failed, so nothing would alert. The plan named four jobs; the group actually has eight
members, and all eight now carry the setting:

`evf-parity-sweep.yml::parity-sweep`, `evf-sync.yml::promote-calendar-pre`,
`evf-sync.yml::promote-calendar`, `ftl-seed.yml::deadline-sweep`,
`promote-season.yml` (workflow-level), `promote.yml` (workflow-level),
`pzsz-sync.yml::promote-calendar`, `recompute-drain-prod.yml::drain`.

*(2026-10-24: `ftl-seed.yml::deadline-sweep` is no longer a member; the workflow is deleted with the e-mail delivery — [ADR-080](080-clean-roster-ftl-seeding.md) amendment 2026-10-24.)*

If `queue: max` proves unavailable on this runner it fails as a workflow validation error
on the first run — loudly, immediately, cheap to detect. The fallback is a 15-minute
stagger (`45 5 * * *`), which costs nothing real.

**Same-minute scheduling is safe because the two promotes are mutually redundant by
construction.** `promote --mode calendar` is a whole-active-season create/update/delete
reconciler keyed on `txt_code` (ADR-081): it converges everything in CERT, not just the
rows the calling workflow scraped. If the PZSz promote fails, EVF's converges the PZSz rows
minutes later, and vice versa. CERT is the source of truth for the calendar and is never
left wrong by a promote failure.

## Alternatives considered

1. **Generalise `evf_calendar.py` to a second source.** Rejected: its 1536 lines are
   EVF-specific pathology — invitation-PDF weapon extraction, slug dedup, future-COMPLETED
   healing — none of which applies to a clean server-rendered HTML table. Generalising it
   now would drag all of that in for no benefit.
2. **Persist the highest PZSz id and start the next run at `id + 1`.** Rejected on three
   independent grounds, set out in §4: no offset parameter exists, detail pages lack the
   fields, and ids are creation order rather than date order.
3. **Trust `SezonAutocomplete` as the season.** Rejected: PZSz seasons are not ours, and
   boundary events would be filed wrongly in both directions. Demoted to pagination (§3).
4. **Reuse `python/tools/_backends.py` for Management API access.** Rejected: it is framed
   for one-shot operator tools and has no retry. A workflow running unattended on a cron
   needs the retry-on-429/503 that `evf_sync.py` already carried, so those helpers moved to
   `python/scrapers/_supabase.py` instead.
5. **Follow the project's M/F gender letters.** Rejected: `PPS4Fe` is one case-fold from
   `PPS4fe` in a scheme where the trailing lowercase run is the weapon list, and F is foil
   (§5).
6. **Point `url_registration` at the PZSz licence-system login.** Rejected: it would light
   the tile's live-registration dot and tell a veteran they can enter when entry is
   club-mediated (§7).
7. **Delete a CERT row when its PZSz id vanishes from the listing.** Rejected: a
   disappearance is a cancellation or a re-key, and a delete would take any registrations
   with it. Reported instead, for a human.
8. **Add a job to `evf-sync.yml` rather than a new workflow.** Rejected on run identity
   (§9).

## Consequences

**New files**

- `supabase/migrations/20260903000001_pzsz_organizer_and_event_id.sql`
- `supabase/tests/70_pzsz_organizer_and_event_id.sql` — plan-test-ID 70, 11 assertions
- `python/scrapers/pzsz_calendar.py` — pure parsing and planning
- `python/scrapers/pzsz_sync.py` — the CLI, with `--dry-run`
- `python/scrapers/_supabase.py` — shared Management API + Telegram access
- `python/tests/test_pzsz_calendar.py` — pzsz.1–pzsz.24
- `python/tests/test_pzsz_sync.py` — pzsz.25–pzsz.34
- `python/tests/fixtures/pzsz_*` — four listing responses, two detail pages, one komunikat PDF
- `.github/workflows/pzsz-sync.yml`

**Changed files**

- `python/scrapers/evf_sync.py` — `_management_query`, `_telegram` and `_get_active_season`
  moved to `_supabase.py`; behaviour-preserving, with the EVF tests unedited
- `frontend/src/lib/calendarMonths.ts`, `EventCard.svelte`, `CalendarBarrel.svelte` — §8
- six workflow files — `queue: max` (§9)

**One seam worth recording.** Moving `_get_active_season` out of `evf_sync.py` moved its
bare-name lookup of `_management_query` with it, silently redirecting the call away from
the name the EVF tests patch — nine tests failed by issuing a *real* HTTP request.
`_supabase._get_active_season` therefore takes an optional `query` callable, and `evf_sync`
keeps a three-line wrapper pinning it to its own module global. Any future extraction of a
patched helper faces the same hazard.

**Fixtures are committed and the tests never touch the network.** The six 2026/2027 events
carry no komunikat today and that will change, probably before this ships — which is the
whole point of the fill-when-available pass, but it also means the `no_komunikat` fixture
must stay a saved copy rather than be re-fetched.

**No change to the shared spine.** CERT, `promote.py` and PROD take none: the reconciler is
organizer-agnostic and keys on `txt_code`. `id_pzsz_event` is not carried to PROD, which is
correct — the enrichment pass runs against CERT.

**Defects found and deliberately not fixed here.** `PSW` was added to
`enum_tournament_type` and to the scoring function in March 2025 but never to the lifecycle
trigger (`20250301000003_lifecycle_triggers.sql:48-53`), so PSW tournaments carry a NULL
`num_multiplier` today. Real, unrelated, untouched — recorded so the scoring deliverable
starts from it rather than rediscovering it.

## Open items

1. **Scoring PPS/MPS results.** Out of scope by decision, not by omission. The rule as
   discussed is that results score with the raw senior placing — 12th of 120 is 12th of 120
   — with the ranklist capping how many count (best 1 or best 2, unsettled).
   `tbl_scoring_config.json_ranking_rules` is already shaped as `{"best": N, "types": [...]}`
   and needs no new machinery for the cap. A sixth `enum_tournament_type` is **not** a
   one-line change: three hardcoded `CASE enum_type` blocks resolve the multiplier and none
   has an `ELSE`. `enum_age_category` would need a `SENIOR` member, and
   `parse_tournament_name()` (`python/tools/scrape_ftl_event_urls.py:289`) maps a bracket
   named *Senior* to `V0`, which on a genuinely senior event silently mis-tags every
   bracket. **Recommendation:** sequence the season's planned scoring-formula change first,
   so PPS results are not scored under a formula about to be replaced.
   **Partially resolved 2026-09-19.** The recommended sequencing happened: the scoring
   formula change ([SS26 design](../plans/versioned-season-scoring-and-pzsz-ranking-design.html))
   landed first, and its dispatcher already resolves multipliers through
   `tbl_scoring_type_config` rather than the hardcoded `CASE` blocks this item warned
   about, so adding PPS/MPS there was a normal row, not the three-site edit described
   above. `enum_tournament_type` now carries `PPS` and `MPS`
   (`20260919000003_add_pps_mps_enum.sql`), each with its own Admin-configurable
   multiplier (`20260919000004_pps_mps_multipliers.sql`), and a PPS/MPS result scores
   end to end with it. Still open, unchanged from above: the `best`/`best 2` cap is
   unsettled, `enum_age_category` has no `SENIOR` member, `parse_tournament_name()`
   still mis-tags a *Senior* bracket as `V0`, and — new since this item was written —
   no ranking bucket selects PPS/MPS, so a scored result does not yet reach any
   published ranklist total. That is deliberate for now: offering a bucket before the
   SPWS/EVF+/Razem two-group redesign (design step 4) would show a wrong total.
2. **Whether PZSz hosts its own results.** Each tournament has a page at
   `/zawody/kalendarium-zawodow/turniej/?id=NNNNN` carrying tabs for *Lista startowa*,
   *Grupy*, *Ranking Grupowy*, *Tabela* and *Klasyfikacja końcowa*, with pool-sheet markup
   already present. The one sampled (id 10520) was empty, so this is a lead rather than a
   finding. **Recommendation:** measure coverage across completed events before designing
   the results path — if PZSz populates it, the scoring deliverable may not need
   FencingTimeLive for PPS and MPS at all.
3. **Backfill.** Current season only; no historical PZSz events are imported.
   **Recommendation:** leave it that way unless the scoring deliverable needs a baseline.
4. ~~**`queue: max` availability.**~~ **Resolved 2026-09-04.** The key is documented
   (`single` the default, `max` allowing up to 100 pending) and it is accepted by this
   runner: every `prod-write` job carrying it has since run clean — both promotes in
   `evf-sync.yml`, the new `pzsz-sync.yml` promote, and two full releases. One constraint
   the plan did not mention surfaced in the documentation and was checked before shipping:
   `queue: max` combined with `cancel-in-progress: true` is a workflow validation error.
   All eight members are on `cancel-in-progress: false`, so none is affected. The
   15-minute stagger fallback is not needed.

## Amendment (2026-10-06) — the JavaScript check fails the run; the PZSz id reaches PROD

Two defects surfaced while rehearsing [ADR-111](111-pzsz-results-admitted-by-surname-name-birth-year.md)
on LOCAL. The user added both to `doc/plans/pzsz-results-plugin-2026-10-06.html` §6 and
signed it off on 6 October 2026, with Q5 decided A.

### §4 gains a second refusal: pzszerm.pl's JavaScript check

pzszerm.pl sometimes answers with a JavaScript check page (`<p id="pzs-m">` and no table)
instead of the listing. `fetch_series` parsed that page as an empty listing. The sync then
read 0 events, reported all six as *no longer listed*, and the run ended green. This
happened on 30 September and on 3–6 October 2026 (runs 36708978089, 37117508293,
37198815901, 37312830202 and 37462676901).

- **Detection.** `refuse_js_check()` in `python/scrapers/pzsz_start_list.py` raises
  `PzszPageError` on the check page. The start-list reader of ADR-111 and the calendar
  listing fetch (`pzsz_calendar.fetch_series`) both call it, so the rule exists once.
- **What the sync does.**
  - It stops before any CERT write and reports nothing as no longer listed.
  - `main()` exits 1 with one Telegram message: *PZSz Calendar failed*, with the reason
    that pzszerm.pl answered with its JavaScript check and the instruction to run again
    later.
  - The promote job still runs (`if: ${{ !cancelled() }}`, §9) and reconciles PROD with
    CERT's unchanged calendar.
- **Enrichment.** Detail-page enrichment stays best-effort. It names the check page in its
  log and leaves the row unchanged.
- **Nothing tries to get past the check.** That means no cookie, no pixel request and no
  headless browser. Getting past bot detection is out of bounds; the answer is to fail and
  run again later.
- **Unchanged and tested.** The 70-row assertion of §4 is unchanged. Tests: pzsz.39–pzsz.43.

### §2's identity now reaches PROD

`promote.py --mode calendar` and `fn_mirror_events_to_prod` carried `id_evf_event`,
`id_evf_calendar_event` and `txt_evf_slug`, but not `id_pzsz_event`. None of PROD's PZSz
events held an id; `PPS1s-2026-2027` held 4588 on CERT. ADR-111's promote reads the start
lists through that id, and fell back to the CERT run's PZSz event.

- **The carry.** The CERT read and both payloads carry the column. Migration
  `20261006000003_prod_mirror_pzsz_identity.sql` redefines the mirror from its live body
  and adds it to the INSERT and the UPDATE.
- **Ownership (Q5 A).** The rule is the one `id_evf_event` follows. CERT's id wins when CERT
  sends one, and PROD keeps its own when CERT sends none. CERT owns the calendar identity,
  so a re-key on CERT reaches PROD.
- **The release step.** CERT's id can now overwrite PROD's, so the unique index
  `idx_tbl_event_pzsz_season` gets the release step the `id_prior_event` swap needed
  ([ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md)). Before the loops assign ids,
  an id that another element of the payload claims is cleared. "Another element" means an
  update naming a different `id_event`, or a create whose code PROD does not hold yet. A
  payload that says nothing releases nothing.
- **Tests.**
  - pgTAP 108.1–108.7: a create carries the id; an update fills an empty id; CERT's id
    wins; a silent payload keeps PROD's id; a swap in one batch; a create taking a held
    id; a skipped create taking nothing.
  - pytest PZSZ.CAL.01: the CERT read and both payloads.
- **Kept on purpose.** Promote's fallback to the CERT run's PZSz event stays, and is unused
  once the calendar carries the id.

## Amendment (2026-10-07) — the sync keeps the dates of an event that has started

`pzszerm.pl`'s listing prints Poznań (`PPS1s-2026-2027`, id 4588) as 3–3 October 2026, but
one of its two FencingTimeLive listings is dated the 4th. Under [ADR-108](108-promote-replays-verified-cert-ingestion.md)
§7 an event closes only once the end date has passed and is not earlier than its listings.
So an administrator corrected the end date to 4 October, on CERT and on PROD. `dt_end` is
one of the sync's source-owned fields (`SOURCE_OWNED_FIELDS` in
`python/scrapers/pzsz_sync.py`; §7 covers the fill-blank half), so the first run that got past pzszerm.pl's JavaScript
check would have set it back to the 3rd, and the calendar promotion would have copied that
to PROD.

**Decision (plan `doc/plans/pzsz-results-plugin-2026-10-06.html` §7, Q6 A, signed off
2026-10-07):**

- **The rule.** The sync stops changing `dt_start` and `dt_end` once an event has started,
  meaning CERT's start date is before today in Warsaw. A started event cannot be
  rescheduled; its dates are history, and an admin correction stands.
- **What still follows PZSz.** Future events follow every reschedule. An event starting
  today still follows. Every other source-owned field (code, name, location, country)
  still follows on a started event too.
- **"Today" is the lifecycle's.** `diff_against_cert` takes it as a required keyword, so the
  function stays pure; `sync_calendar` passes `warsaw_today()` from
  `python/pipeline/promotion/lifecycle.py`. The sync and the close therefore agree on the
  date.
- **The cost, accepted.** If PZSz corrects a typo in a past event's dates, the sync does not
  follow; Admin corrects it.
- **Alternatives rejected.**
  - Never shortening the end date would leave a future event that PZSz genuinely shortens
    wrong for good.
  - Correcting the date again before every ingest brings the race back each time the check
    clears.
- **Tests.**
  - pzsz.44: Poznań's corrected end date survives.
  - pzsz.45: a started event is still renamed.
  - pzsz.46: a future reschedule applies.
  - pzsz.47: an event starting today follows.
  - pzsz.48: `sync_calendar` judges by Warsaw's today.

  With the rule switched off, pzsz.44, .45 and .48 fail on the reset of the end date to the
  3rd.

## Amendment (2026-10-21) — browser-engine read, the letter in four passes, a run that never stops (ADR-116)

[ADR-116](116-pzsz-calendar-browser-read-and-letter-passes.md) rebuilds the calendar workflow and supersedes three decisions here:

- **§4 — the JavaScript check no longer fails the run.** The 2026-10-06 amendment made `refuse_js_check()` stop the run on the gate page. ADR-116 reads the listing, event and tournament pages with a headless browser engine (Python Playwright Chromium) that runs the page's own `pzs-m` script, so the gate is cleared the way a person's browser clears it — proven live on 21 October. The 70-row truncation guard is unchanged.
- **§7 — the letter is read, not just linked.** Where this section filled `url_invitation` and left the fee, street address and dates to an admin, ADR-116 reads the venue address, the individual złoty fee and the start and end dates from the komunikat in four passes that abstain rather than guess (the city is validated, never rewritten). The fill-blank-only rule for `url_invitation` and the fee stays; the city, address and dates are read every run while the event is ahead.
- **§9 — the run is per-event and never aborts.** The run works from our CERT list (future events only), decides each of six fields independently, writes with compare-and-set (`fn_pzsz_apply_event`), reports once in a single Telegram digest and sets its exit status last — red only for a genuine fatal.

Nothing else here changes: the organizer migration, `id_pzsz_event` identity, the season-window membership, the event-code shape and the childless-create rule all stand.

## Amendment (2026-10-25, ADR-117) — the create writes no results link

From the first commit (`034f41fa`, 3 September 2026) the create wrote the pzszerm.pl event page, `…/zawody/?id=<id>`, into `url_event`. No section of this ADR decided it. [ADR-117](117-results-links-admin-only.md) ends it: the create writes no results slot. The listing parser's key for the page is renamed `url_page`; the page is not stored, and can be rebuilt from `id_pzsz_event`. The letter keeps going to `url_invitation` under §7's fill rule. Results links are set in Admin.

## Amendment (2026-11-29, by ADR-121) — promote finds a PZSz event on PROD by its PZSz ID

§2 says: by source ID first, by code only as a fallback. `promote.py --mode calendar` carried `id_pzsz_event` to PROD, but it found the PROD event by its code. An ingest can now give a PZSz event a new code ([ADR-121](121-ftl-final-results-api-reader.md) §6). Keyed on the code, promote then created a second event on PROD. Now it finds the PROD event by the EVF calendar ID, then by the PZSz ID, then by the code (prom.5f). A PROD row that a CERT PZSz ID finds is never proposed for a delete.
