# ADR-080: Clean-Roster FTL Seeding

**Status:** Accepted (mix-all export implemented. §5's e-mail delivery to the organizer is WITHDRAWN — never commissioned, never ran on any environment, and unreachable because the association holds no registered sending identity; see the 2026-09-25 amendment. The capability-gated download page is the only organizer handoff. Per-bracket DE export and scrape-back wiring remain deferred — see spec §5.2. Amended 2026-09-12: marker moves mid-name, §3's combined-bracket prediction dropped, §4's naming replaced, roster file and club added, public download page. Built 2026-09-12: the marker owner, the new naming, the maximal DE split, the public projection, the roster file and the download page (capability-gated, multi-event, bilingual); the club remains pending. See the amendment and ADR-093. Amended 2026-09-13: §(h)'s draft slug corrected to the one actually published; the token's full lifecycle moves to ADR-095. §(f)'s club now built too — `tbl_registration.txt_club`, migration `20260913000001` — narrower than originally predicted: registration-declared only, no scrape-harvest wiring; closes ADR-079 open item 2. Amended 2026-09-14: §2's `<Tireur>` element order is now alphabetical by surname under Polish collation in every generated file; `Classement` keeps the interleave seed. Amended 2026-09-24: the club is withdrawn and seeding tiers on the true rank. Amended 2026-09-26: inside a tier the order is ranking points, not the fixed category sequence, which becomes the tie-break; the amendment states the whole algorithm and carries the Regulamin wording. Amended 2026-09-25: §5's e-mail delivery withdrawn as never commissioned; the Python generator is retained but unused and unmaintained. Amended 2026-10-18 (ADR-115): fencers sharing a place share a seed tier, in the ranking's row order, in both generators. Amended 2026-10-24: §5's e-mail delivery is removed from the tree, and tests NOMAIL.01–07 fail if any outbound e-mail path returns; seed generation and the download page are unchanged; `ts_ftl_sent` and `txt_organizer_email` are retired, not dropped. Amended 2026-11-21: the surname goes into every file without its title; every name without a title is written byte for byte as before. Amended 2026-11-22 (FR-174, signed off 2026-11-22): an event EVF organises is seeded by the EVF ranking, every other event by ours as before. Amended 2026-11-30 (FR-177, signed off by the user 2026-11-30): an EVF event's files carry the event's name as `Championnat`, and its download page and the two text files of its ZIP carry a block for an EVF event; §1's „cross-check only” sentence about the marker is corrected. Amended 2026-12-01 (FR-181, the user signed it on 2026-12-01): only a PPW or MPW event gets the POOLS-MIXED file. Amended 2026-12-02 (FR-180, part B1, the user signed it on 2026-12-02): each DE file carries the code of its age category as its root `Categorie`. The POOLS-MIXED file and the pick-list keep `V` until part B2.)
**Date:** 2026-07-04
**Source:** Event Registration & Clean-Roster Seeding subsystem (spec §5.2); ADR-078, ADR-079

## Context

"FTL" is **Fencing Time** (results at fencingtimelive.com), the software the
organizer runs. A domestic SPWS event is run as, per weapon, one **mix-all pool
round** (two pool rounds, all competitors together — the `ELIMINACJE` file) feeding
per-category **DE brackets** seeded from the final pool table. The DE brackets are
what we scrape and rank. Today the scraped results expose only
`name · place · country` (plus an FTL-internal per-entry id) — **no birth date, no
gender, no stable key** — so the only scrape-back join key is the **name**, and
bracket naming/category-combining is wildly inconsistent between events (a co-equal
cause of the ~90 % automation ceiling).

Registration (ADR-079) lets us **generate the event's competition set ourselves**
with clean, exact, unique names — closing the loop so scrape-back is an exact-name
match and the operator no longer hand-names 27 brackets differently each event.

Verified empirically (2026-07-03, FTL v4.5.4, real PZS files in
`doc/external_files/`): the native format is **FIE-XML** `<BaseCompetitionIndividuelle>`
— the FIE-standard interchange XML that FTL imports — (one file = one competition),
and a round-trip test confirmed our per-fencer
category marker and synthetic birthdate survive import → pools → DE → export.

## Decision

Generate **FIE-XML seed files** (the FIE-standard XML imported by FTL) from all
**declared** registrations (this system does not track payment completion digitally —
see ADR-079 §4) and deliver them to the organizer on demand.

### 1. Seed format

- One `<BaseCompetitionIndividuelle>` XML **per competition**: the mix-all pool per
  weapon + one per gender×category DE bracket (single or predicted-combined).
- `<Tireur>` attributes: `Nom`, `Prenom`, `Sexe`, `Nation="POL"`, `ID`, `Classement`
  (seed). `Club` is the declared value when given (amendment (f), 2026-09-13), else
  `""` — the field was never collected before that date. `Licence=""` (not
  collected). `Lateralite` omitted (FTL accepts import without it).
- **Canonical name form:** `Nom` = surname in **UPPERCASE**, `Prenom` = given name in
  **Title case** (e.g. `Nom="KOWALSKI" Prenom="Jan (2)"`) — the same casing used in the
  entry list and the ranklist; normalised on export (fixes legacy all-caps given names).
- **Omit `DateNaissance`.** With a birth date present, FTL infers/enforces an age
  category; without it FTL leaves the age unset for the operator. The authoritative
  BY lives only in our DB (ADR-079); the seed carries none.
- **Per-fencer category marker `(N)`** (digit 0–4) appended to `Prenom` → renders
  and scrapes back as `NOM Prenom (N)`; `python/scrapers/ftl.py` already strips it.
  **Gender is NOT in the marker** — it is the structural `Sexe` attribute and the
  bracket itself; the K/M prefix idea is dropped. Since DOB is omitted, `(N)` is the
  operator's only visible category cue when splitting the mix-all pool (gender read
  from FTL's `Sexe` column). The marker is a cross-check only — ingestion splits by
  the authoritative declared BY (`age_split.py`), so it is not load-bearing.

### 2. Mix-all pool seeding — interleave ("snake by rank") across the 10 sub-rankings

The mix-all pool file lists every competitor of one weapon (both genders, all
categories). The seeding order — written to `Classement` (1..N); **no longer the
`<Tireur>` element order**, see the 2026-09-14 amendment below — is a
**round-robin by rank position** across the ten domestic sub-rankings, in this
**fixed** order:

`FV0, FV1, FV2, FV3, FV4, MV0, MV1, MV2, MV3, MV4`

Exact algorithm:

```
seed = 1
for r in 1, 2, 3, …:                       # rank position within each sub-ranking
    for sub in [FV0,FV1,FV2,FV3,FV4,MV0,MV1,MV2,MV3,MV4]:   # this fixed order
        if sub has a fencer at rank r:      # empty / exhausted sub-rankings skipped
            emit(fencer, Classement = seed)
            seed = seed + 1
```

In words: lay down the **1st-placed** fencer of every live sub-ranking (all five
women's categories first, then all five men's), then every **2nd-placed** fencer,
and so on until all ten sub-rankings are exhausted — so category leaders are spread
evenly across the pool seeding. The standings are the current-season domestic
ranking `fn_ranking_ppw(weapon, gender, category, season)`, joined to `tbl_fencer`
for the **canonical name** (§1) + birth year (birth year is used only to compute the
`(N)` marker; it is **not** emitted as `DateNaissance`).

Worked example — EPEE, season 2025-2026, real LOCAL data, first seeds:

| Seed (`Classement`) | Sub-ranking | Fencer (canonical + `(N)`) |
|---|---|---|
| 1 | FV0 #1 | `PĘCZEK Sandra (0)` |
| 2 | FV1 #1 | `KAMIŃSKA Gabriela (1)` |
| 3 | FV2 #1 | `WASILCZUK Beata (2)` |
| 4 | FV4 #1 | `BORKOWSKA Halina (4)`  ← FV3 empty, **skipped** |
| 5 | MV0 #1 | `SPŁAWA-NEYMAN Maciej (0)` |
| 6–9 | MV1…MV4 #1 | first-placed men of each category |
| 10 | FV0 #2 | `SZMAJDZIŃSKA Katarzyna (0)` |
| 11 | FV1 #2 | `SAMECKA-NACZYŃSKA Martyna (1)` |

Validated end-to-end on LOCAL: the EPEE mix-all resolves to **119 fencers, 0 NULL
birth years, FV3 (empty) correctly skipped**.

#### Amendment (2026-09-14) — element order is alphabetical; `Classement` is the seed

The seeding rule above is unchanged. What changes is the order the records are
**written** in: every generated file — mix-all, DE and roster alike — now lists
its `<Tireur>` elements alphabetically by surname, then given name, under Polish
collation. `Classement` and `ID` keep the seed the interleave assigned, so in a
sorted file the `Classement` values read out of sequence.

**Why.** The only check anyone performs on the raw XML is *"is everyone here?"*,
and a seeded list cannot be scanned for a name. On 2026-09-13 that produced a
false defect report against the PPW1 épée file — 53 of 53 entries were present
and correct. The entry list on screen was given the same alphabetical order for
the same reason (`EntryList.svelte`).

**Why this is safe.** In the FIE format the seed is the `Classement` attribute,
not the element's position. Fencing Time's own exports demonstrate it:
`doc/external_files/FTL_SRC/F-DzieciExport.xml` runs `Classement` 1, 5, 4, 29, 47
down the document. The cost is stated plainly rather than hidden — a reader can
no longer see the seeding by reading top to bottom, and must look at
`Classement` or at Fencing Time after import, which displays it properly.

**Collation.** Polish alphabetical (`… l ł m n ń o ó …  z ź ż`), implemented as an
explicit weight table in **both** exporters — `polishSortKey` in
`frontend/src/lib/ftlSeedExport.ts` and `polish_sort_key` in
`python/pipeline/ftl_seed_export.py`. Not `Intl.Collator`, which has no Python
equivalent, and not a Postgres `COLLATE`, because the Python exporter reads
`tbl_registration` directly and never calls `fn_ftl_export_entries`. The two
implementations are asserted byte for byte against each other, so the ordering
rule has to agree by construction rather than by two libraries happening to
match. A plain code-point sort is rejected: it files Ł, Ń, Ó, Ś, Ź and Ż after Z.

Non-letters weigh less than any letter (so `SPŁAWA-NEYMAN` precedes `SPŁAWACZ`)
and an unrecognised letter sorts after the whole Polish alphabet. Both sorts are
stable, so identical names keep seed order and the file stays reproducible
between two downloads of the same entry list.

Applies to `mixall_tireurs` / `mixallTireurs`, the single function every file
kind passes through. No migration: `fn_ftl_export_entries` and `fn_ftl_roster`
are untouched.

#### Implementation note — population vs ordering (2026-07-05)

The 119-fencer validation above used the **full season ranking** as the population
(a pre-registration proof: registration data did not yet exist). In production the
**population is the event's declared registrations** (`tbl_registration`, every row,
no payment gate — ADR-079 §4 / user 2026-07-04: *"the correct list of names which
declared intent to participate"*); the ranking supplies only the **ordering** inside
each sub-ranking. So a registrant who is matched + ranked seeds in `fn_ranking_ppw`
rank order; an unranked registrant (a brand-new fencer, or matched-but-never-scored)
appends after the ranked ones, ordered by registration timestamp (`ts_created`) for
a deterministic result. The `(N)` marker is derived from the registration's
**declared** birth year (read-only invariant), not `tbl_fencer`'s. Built as
`ftl_seed_export.assemble_mixall_subrankings` + `build_event_mixall_files` (pure) and
`ftl_seed_export_db.FtlSeedExporter` (Supabase glue).

**Reference artefacts — DO NOT LOSE.** The validated, ready-to-import example files
live in the repo at:
- `doc/external_files/FTL_SRC/SPWS_ppw_epee_mixall.xml` — with `Categorie="V"`;
- `doc/external_files/FTL_SRC/SPWS_ppw_epee_mixall_noCat.xml` — `Categorie` omitted;
- `doc/external_files/FTL_SRC/SPWS_ppw_epee_mixall_noBY.xml` — **the chosen variant**
  (no `DateNaissance`, §1), 119 `<Tireur>` in the interleave order above.

The round-trip that proved the `(N)` marker + synthetic birthdate survive import →
pools → DE → export is captured in `doc/external_files/FTL_OUT/` (FTL v4.5.4). The
generator is the `fn_ranking_ppw` + `tbl_fencer` join implementing the algorithm
above.

### 3. Predicted combined DE brackets (T = 4)

Per weapon × gender (**genders never merged**), order V0→V4, skip empties,
accumulate left-to-right; close a bracket once its running count ≥ **T = 4**; fold a
trailing sub-T bracket into the previous one. Yields adjacent, ascending combined
brackets matching the organizers' observed conventions (`v0v1`, `v3v4`). Combining
is ultimately an on-the-day decision, so predictions may be overridden — but
ingestion splits *any* combined bracket by BY regardless (`split_combined_results`,
ADR-024), so a wrong prediction is self-correcting.

### 4. File naming

`<season>_<eventcode>_<weapon>_<scope>.xml` — `<weapon>` = `E|F|S` (FIE `Arme`);
`<scope>` = `mixall` (both genders, all cats) or `<G>-<cat>` for a DE bracket
(`M-V2`, combined `M-V0V1`, `F-V3V4`). Root `ID` = the filename stem. Examples:
`SPWS-2025-2026_PPW5_E_mixall.xml`, `SPWS-2025-2026_PPW5_E_M-V0V1.xml`.

### 5. Delivery — on-demand email to the organizer

> **WITHDRAWN (2026-09-25). Nothing in this section describes behaviour that exists.**
> It was never commissioned: the association holds no registered sending identity, so the
> project cannot send e-mail. Zero of 103 events carry `ts_ftl_sent` on either CERT or
> PROD, `ftl-seed.yml` has never been dispatched, and every scheduled run was skipped.
> The organizer handoff is the capability-gated download page in amendment (h).
> Retained below as the record of a decision taken, not as a specification.

`tbl_event.txt_organizer_email` holds the address (from the invitation letter,
admin-entered). A single action **`send_seed_to_organizer(event)`** — generate-at-
send from all **declared** registrations (no payment gate — see ADR-079 §4) → email
the zip → stamp `ts_ftl_sent` — is fired by three triggers (DRY, one implementation):

| Trigger | Actor | Notes |
|---|---|---|
| Manual button in `EventManager.svelte` ("Organizator" section) | Admin only (GoTrue+MFA; fn REVOKEd from `anon`) | re-sendable any time |
| Cron when `dt_registration_deadline` passes | System | closing roster; reuses daily-cron infra |
| Telegram `send <EVENT_CODE> participants` (doc/gas/Code.gs) | Allowlisted user (≈ admin) | phone-friendly day-of trigger; renamed from an earlier `/seed` draft to avoid colliding with the existing DB-backup `export-seed` command |

**Generate-at-send** (never a pre-stored attachment) keeps every send fresh despite
late/day-of entries. The roster is personal data sent to a recipient (organizer),
recorded in the ADR-078 ROPA.

**Implemented delivery contract (2026-07-13).** `ftl-seed.yml` invokes
`python.pipeline.ftl_feed_seed_send`, builds the current mix-all bundle entirely in
memory, and sends it as the SPWS Gmail account over `SMTP_SSL` to
`smtp.gmail.com:465` with certificate and hostname verification. It stamps
`ts_ftl_sent` through service-role-only `fn_mark_ftl_sent` only after SMTP accepts
the recipient. SMTP failure therefore never stamps. If SMTP succeeds but the stamp
fails, the run fails visibly and a retry may duplicate the message: delivery is
deliberately **at-least-once**, not exactly-once. Manual UI/Telegram triggers are
explicit re-sends; the daily sweep selects only unstamped, live events whose cutoff
has passed and skips empty bundles. The scheduled PROD job ships disabled and runs
only when repository variable `ENABLE_FTL_DEADLINE_SEND=true` after the CERT pilot.

<svg viewBox="0 0 760 190" role="img" aria-label="FTL organizer delivery flow" style="width:100%;height:auto;color:var(--ink,#17202a)">
  <defs><marker id="ftl-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="var(--accent,#b64b32)"/></marker></defs>
  <g fill="var(--surface,#fff)" stroke="var(--line,#cad0d8)" stroke-width="2">
    <rect x="10" y="18" width="135" height="42" rx="9"/><rect x="10" y="74" width="135" height="42" rx="9"/><rect x="10" y="130" width="135" height="42" rx="9"/>
    <rect x="205" y="62" width="145" height="66" rx="9"/><rect x="410" y="62" width="145" height="66" rx="9"/><rect x="615" y="62" width="135" height="66" rx="9"/>
  </g>
  <g fill="currentColor" font-family="system-ui,sans-serif" font-size="13" text-anchor="middle">
    <text x="77" y="44">Admin button</text><text x="77" y="100">Telegram command</text><text x="77" y="156">Gated daily sweep</text>
    <text x="277" y="88">ftl-seed.yml</text><text x="277" y="108">CERT / PROD</text>
    <text x="482" y="83">Fresh in-memory ZIP</text><text x="482" y="103">Gmail SMTP_SSL</text><text x="482" y="119">then success stamp</text>
    <text x="682" y="88">Organizer inbox</text><text x="682" y="108">+ Telegram status</text>
  </g>
  <g fill="none" stroke="var(--accent,#b64b32)" stroke-width="2" marker-end="url(#ftl-arrow)"><path d="M145 39 L205 82"/><path d="M145 95 L205 95"/><path d="M145 151 L205 108"/><path d="M350 95 L410 95"/><path d="M555 95 L615 95"/></g>
</svg>

Credentials remain server-side in GitHub Actions secrets. The Gmail App Password is
independently revocable but is still a high-value account credential: never log or
persist it, and rotate it on suspected exposure. This solves organizer delivery
only; ADR-079's public OTP-email problem is a distinct, higher-volume capability and
remains out of scope.

**UI constraint (add-only).** The manual button + the new event fields
(`txt_organizer_email`, `ts_ftl_sent`, fee tiers, `url_entry_list`,
`bool_use_spws_registration`) are added to the existing `EventManager.svelte` (the
Event Edit Form) as an **isolated new section** — no existing field, binding, RPC
call, or layout is altered, reordered, or removed; existing `vitest` + `svelte-check`
stay green before and after.

### 6. Ingestion (unchanged writers)

Scrape-back matches the exact seeded name → the registration's declared BY →
existing reconciliation (ADR-079 §1). Per-category DE brackets give final places
directly; the mix-all pool is pools-only and not ranked.

## Consequences

- The seed exporter is a **new** `python/pipeline` module — `export_seed.py` is the
  unrelated ADR-036 whole-database backup exporter (confirmed 2026-07-04; also owns the
  `export-seed` Telegram command, hence the FTL-seed Telegram trigger is named
  `send <code> participants` instead). Reuses `age_split.py` splitting (`split_combined_results`,
  `birth_year_to_vcat`) and `fuzzy_match.py`'s `canonicalize_scraped_name`.
- Standardised naming removes the free-text bracket-parsing failure class; clean
  round-trip removes BY estimation for registered fencers.
- Roll out **pilot-first** (one upcoming PPW, validate register→seed→FTL→scrape→
  ranklist) before enabling the season; per-event `bool_use_spws_registration`
  allows event-by-event migration off competit.pl.
- Delivery is intentionally at-least-once. An SMTP-accepted/stamp-failed run can
  duplicate on retry; exact-once delivery would require a durable attempt/lease
  model and is not justified for the current one-recipient operational volume.

## Amendment (2026-09-12 — the organizer downloads the files; marker moves mid-name)

Accepted with the plan `doc/plans/ftl-xml-export-2026-09-12.html`. **Implementation
status: only the identity block is built** (see [ADR-093](093-registration-as-birth-year-source.md));
items (a) to (f) below are decided and not yet implemented, and this section is a record
of the decision, not a description of the system. §§1, 2, 5 and 6 stand — the FIE-XML
format, the snake interleave, organizer delivery and the ingestion writers are unchanged.

### (a) Context correction — the scrape does expose a club

§Context states the scraped results expose *"only `name · place · country`"*. That is
wrong, and has been since it was written. The Fencing Time results JSON returns
`clubs`, `club1` and `club2` per fencer; `parse_ftl_json` simply never reads them
(verified against live FTL, 2026-09-12). Nothing downstream depended on the false
claim, so no behaviour changes — but the sentence was load-bearing in argument, because
it was part of why the name is the only join key.

### (b) The V-category marker moves mid-name

ADR-065's marker is kept as the age digit only — gender still travels as the FIE `Sexe`
attribute — but its position changes to **mid-name**: `Nom="KAMIŃSKA (1)"`,
`Prenom="Gabriela"`. This is not a preference. All 20 events of MPW 2026 use that form
in the wild, including per-category brackets where the digit is redundant, and MPW 2026
ingested cleanly through our own pipeline: 20 FTL events to 28 per-category tournaments
with counts matching the scraped marker distribution exactly, and **zero rows in
`tbl_fencer` containing a digit or a parenthesis** — no marker has ever leaked into a
stored name.

The four places that currently know the convention — `python/scrapers/ftl.py:98`,
`python/pipeline/review_cli.py:544`, `python/matcher/fuzzy_match.py:83` and
`ftl_seed_export.format_prenom_with_marker` — become importers from a single owner,
`python/pipeline/vcat_marker.py`. That consolidation is a **pure refactor**: if a test
changes behaviour, the refactor is wrong. The regexes are deliberately **not** widened.

### (c) §3's predicted combined brackets are dropped

§3 predicted the combined DE brackets the organizer would build and generated files to
match. That prediction is abandoned. We emit the **maximal split** — one DE file per
gender × age category actually present — and the manual tells the organizer to combine
freely using Fencing Time's own *Combine Events*, because we re-split by birth year on
scrape-back regardless. Predicting a human's combining decision was a guess we had no
need to make.

*Not yet confirmed:* that the organizer accepts one file per gender × category rather
than the brackets they build by hand. The manual says it out loud; nobody has agreed to
it.

### (d) §4's file naming is replaced

§4's scheme is superseded by names that state event, weapon, phase, gender and category
range, ASCII and English in the filename, Polish in the in-file `TitreLong`:

```
PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml
PPW1-2026-2027_EPEE_DE_MEN_V2.xml
PPW1-2026-2027_EPEE_ROSTER_all-known-epee-fencers.xml
```

The reason is legibility under a real failure: MPW 2026's foil mix-all is named
*"Floret Mężczyzn V3, V4"* while actually holding 25 fencers spanning V0–V4 including
the women. A file that reads as a category it does not contain is how a bracket gets
imported into the wrong event.

### (e) A roster file per weapon, and how it is suppressed

Built 2026-09-12 as `fn_ftl_roster(p_id_event, p_weapon, p_token)`, migration
`20260912000005`, tests pgTAP 77. A third file kind: every fencer with any result in that weapon, full history, all
nationalities — imported as a pick-list so a fencer who turns up unannounced is
**ticked in rather than typed** (Fencing Time 4.7 Guide p.145, *Event Competitors →
Import from XML*). Typing is how a duplicate identity is born.

Suppression is keyed on the **fencer**, not the name: always suppress any `id_fencer` a
registration for this event and weapon already points at, and suppress by name only
when an unmatched registration bears that name **and exactly one fencer does too**. The
naive rule — exclude any fencer whose name matches a registration, ignoring birth year
— would hide the 19-result MŁYNEK Janusz from the roster because a *different* Janusz
registered, which is precisely the person the organizer might need to tick in.

### (f) Club, and the public download page

> **WITHDRAWN 2026-09-24 — see the amendment at the end of this record.** The club is no
> longer published in the seed files. What follows is the decision as it stood.

**Built 2026-09-13, migration `20260913000001_registration_club.sql`** — narrower
than this section originally predicted. The club is asked at registration, per
event, and emitted only when given: `tbl_registration.txt_club`, populated by both
`fn_create_registration` and `fn_update_registration`, trimmed to NULL when blank by
the same trigger that trims the two name columns, and returned by
`fn_ftl_export_entries` to the token-gated organizer export — never by
`vw_registration_entry_list` or `fn_ftl_roster`, so the public roster still never
sees it. See [ADR-078](078-gdpr-data-handling.md) §1 for the GDPR inventory entry
and the `CONSENT_VERSION` `v1.0` → `v1.1` bump this required.

**Not built, and out of scope for this amendment:** this section originally also
predicted the club being "harvested on scrape into `tbl_fencer.txt_club`
(overwrite on non-null, storing `club1`)" — a second, independent source that
would pre-fill a returning fencer's club from FTL results. That scrape-harvest
path was never wired up; PROD holds 0 fencers with a club on `tbl_fencer` as of
2026-09-13, and `tbl_fencer.txt_club` remains a distinct column from
`tbl_registration.txt_club`, never synchronised with it. A future session could
revisit pre-filling from the scrape, but every 2026-09-13 registrant declares
their club fresh.

Delivery gains a public page on weteraniszermierki.pl, treated like `/znajdz-zawody/`
and **not** a menu item (ADR-090), from which the organizer downloads the files
directly, with a PL and EN manual beside it. §5's on-demand email to the organizer is
unchanged and remains the delivery path until that page exists.

*Not yet confirmed:* that the WordPress page carries a new custom element as cleanly as
`<spws-calendar>` did. The pattern is proven, but this element is the first to expose a
`lang` attribute.

### (g) How the browser gets the data, and what it is not given

Built 2026-09-12. The download page is public and static-hosted, so the XML is generated
in the browser and its data comes from one new function, migration
`20260912000004_ftl_export_entries.sql`:

```
fn_ftl_export_entries(p_id_event INT, p_token UUID)
  RETURNS TABLE (txt_surname, txt_first_name, enum_gender,
                 enum_age_category, enum_weapon, int_order, txt_club)
```

(`txt_club` added 2026-09-13 by amendment (f) above; the original 2026-09-12 shape
had six columns and no club.)

One row per registration × declared weapon. It is `SECURITY DEFINER` because it has to
be — `tbl_registration`'s RLS admits only `authenticated`, and that is correct, since
the table carries the declared birth year and the `uuid_edit_token` that authorises an
edit. What it publishes is the columns `vw_registration_entry_list` already serves
anonymously, plus one integer — plus, since 2026-09-13, the declared club, which the
public view does **not** serve.

**That integer is the design.** The obvious projection would return `id_fencer` and let
the page call `fn_ranking_ppw` per sub-ranking to sort — 22 round trips at PPW1, and 22
chances to render a half-ordered file. Returning the already-resolved seed position
instead means one call, and the join key never leaves the database, so the public
surface never names a person by database identity. No birth year, no `id_fencer`, no
`id_registration`, no edit token, no e-mail hash; test 76.4 asserts their absence from
the function's own signature so a later widening cannot happen quietly, and 52.7 carries
the anon-allowlist justification.

The seed order comes from the **rolling** ranking, via `fn_ftl_export_use_rolling` — the
SQL twin of `frontend/src/lib/rolling.ts` (ADR-018/021): live or upcoming season ranks on
carry-over, a finished season on its own results. This is not a refinement. PPW1 is the
first event of SPWS-2026-2027, so the season has no results of its own: measured on the
PROD mirror on 2026-09-12, `fn_ranking_ppw('EPEE','M','V2', 4, false)` returns 0 rows and
`true` returns 22. Without carry-over the mix-all file would have seeded the entire field
in the order people happened to fill in the form, and looked perfectly correct doing it.

The generator itself now exists twice on purpose: `python/pipeline/ftl_seed_export.py`
for the e-mail path of §5, and `frontend/src/lib/ftlSeedExport.ts` for the page. The
duplication is deliberate — static hosting cannot run the Python — and is held honest by
`frontend/tests/ftlSeedExport.test.ts`, which asserts the generated XML **byte for byte**
against ElementTree's real output, attribute order and the space before `/>` included.
"Structurally equivalent" is not a property Fencing Time has been shown to accept; the
validated reference files in `doc/external_files/FTL_SRC/` are.

`<spws-ftl-export>` is registered in `frontend/src/main.ce.ts` and reachable immediately
at `register.html?view=export&event=<code>` (add `&lang=en`), which rides on the existing
page because the credential-injection step only knows about files already in the CE build
input. The WordPress page of (f) mounts the same element.

Also built: a dependency-free stored-ZIP writer (`frontend/src/lib/zip.ts`). PPW1 produces
25 files and a browser will not start 25 downloads. Verified on 2026-09-12 by opening a
bundle it produced with Python's `zipfile` — `testzip()` returned `None` and the Polish
names survived.

### (h) The page is one page, protected by a capability, and shows only live events

Built 2026-09-12, after review of (g)'s first version. Four things were wrong with it, and
each fix is a decision worth recording.

**It was one page per event.** The association always has more than one event taking
entries — two on the day this was written — and the page depended on whoever sent the link
having picked the right event code. `fn_ftl_export_events(p_token)` now lists every event
with at least one registration whose end date has not passed, and the page renders one card
per event. There is **no grace period**: the seed files set a competition up, and once it
has been fenced there is nothing left to seed.

**It had no access control at all.** ADR-090 §3 settled that administration stays on GitHub
Pages and that a sign-in modal is not reachable from a public page on the association's
site, so a login here would reverse a decision taken a week earlier. The surface is
protected by a **capability** instead — `/pliki-startowe/?k=<uuid>`, held in
`tbl_ftl_export_token` and checked *inside* all three functions. The check is in Postgres
and not in the page because the bundle is public, so a check in JavaScript would be
decoration.

Be precise about what the token defends, because it is easy to overrate: every name,
gender, weapon and age category this page shows is **already public** through
`vw_registration_entry_list`, and the ranking positions come from `fn_ranking_ppw`, which
anon has always been able to call. The token keeps an organizer-only tool off four hundred
fencers' screens, and it gives us something to rotate when a link goes astray — one
`UPDATE`. It is not the reason birth years are safe; that is the projection's column list.
An absent, unknown or revoked token returns **no rows rather than raising**: a stale link
should look empty, not broken, and an error would confirm to a prober that they had found a
real endpoint. The page's empty line is therefore worded to be true whether the cause is a
dead token or a genuinely empty calendar.

**The files were built on page load, not on download.** The page fetched once, generated
every XML into memory, and the button only serialised what was already there. A page opened
at 08:00 and used at 10:00 handed over the 08:00 entry list with nothing on screen to say
so, and the Polish copy ("powstają na bieżąco") concealed it rather than stating it. Both
download paths now re-read first — one call, ~30 ms for a full event — and the page shows
the moment the list it holds was taken.

**Twenty-eight rows buried the instruction.** The file list is now one collapsed section
per weapon whose header carries the summary ("eliminacje mix + 9 tabel DE + baza zawodników
(181)"), so the page opens as three lines and the eight-step instruction is immediately
visible. That instruction — Import Events (p. 22), Combine Events (p. 22), the marker, the
morning Re-Import (p. 144), the walk-up via Event Competitors → Import from XML (p. 145) —
is the deliverable, and the first version had replaced it with a four-word table column.

It also travels **inside the archive**, one self-contained file per language
(`INSTRUKCJA.txt`, `INSTRUCTIONS.txt`), each carrying the file list and all eight steps.
The page is read at a desk days before; the archive is opened at the venue, often without
usable wifi, which is exactly when the question gets asked. Both languages always go,
whatever the page was set to, because the person who downloads the files is frequently not
the person who runs the software.

Two smaller notes on this surface. The **example name in the instruction is invented** —
`PRZYKŁADOWSKA (1) Anna`. The first draft used a real fencer entered for a live event, and
this text is published; `Kowalski`, `Kowalska` and `Nowak` were all checked and rejected
too, because in an association of 367 people the stock placeholders are real members. And
the in-file `TitreLong` stays **Polish even in the English interface**: it is the string
Fencing Time displays, and `_detect_weapon_from_title` reads the weapon back out of it
(`python/scrapers/ftl.py:248`), so its language is load-bearing in both directions.

*The club of (f) was pending as of 2026-09-12; built 2026-09-13, migration
`20260913000001_registration_club.sql`.* Nothing else from this amendment remains
pending.

## References

- ADR-078 (GDPR / organizer recipient), ADR-079 (registration/identity), ADR-024
  (combined-category splitting), ADR-056 (BY→V-cat), ADR-065 (FTL marker), ADR-066
  (min-participants/walkover), ADR-027/036 (seed export), ADR-030 (registration URL).

## Amendment (2026-09-13 — slug correction; full token lifecycle moved to ADR-095)

§(h) cited the capability link as `/pliki-startowe/?k=<uuid>`. That slug was drafted but
never published. The page that actually shipped on 2026-09-13 carries the slug
`pliki-zasilajace-xml-ftl` instead (confirmed with the association after a spelling
correction to the working title), at `https://weteraniszermierki.pl/pliki-zasilajace-xml-ftl/`
— WordPress page id 13505, published over XML-RPC via the new `scripts/wp_publish_page.py`,
not added to any WP menu, matching (f) and (h)'s "capability-link-only" intent unchanged.

§(h)'s closing line — "the capability... gives us something to rotate when a link goes
astray — one `UPDATE`" — understated the operation. **[ADR-095](095-ftl-export-token-lifecycle.md)**
is now the canonical, detailed reference for finding the current link, minting a token for a
new organizer, and rotating or revoking one; nothing here is superseded, only extended.

## Amendment (2026-09-24) — the club is withdrawn, and seeding tiers on the true rank

Two corrections from importing the PPW1 2026 files into Fencing Time.

### The club (reverses amendment (f), 2026-09-13)

Amendment (f) carried a declared club into the seed files. Eleven days later, 41 of
PPW1's 90 registrations had supplied one and the free text was already unusable: a single
Poznań club arrived as `Warta Muszkieterowie Poznań`, `WARTA-MUSZKIETEROWIE POZNAŃ` and
`Warta Muszkieter Poznań`; `KSz` and `KSZ Warszawianka` were the same club; `FundAkcja`
and `Fundakcja Szczecin` likewise; and there was a `KS KARABELA Wawrszawa`, a
`Dragon Lodz` and a `KKS Krakow` with the diacritics dropped. A free-text field filled in
by ninety different people is not a club roster, and merging it into results afterwards
costs more than it saves.

`fn_ftl_export_entries` stops publishing `txt_club` (seven columns back to six) and both
generators emit `Club=""` again — the **attribute** stays, because the validated FIE
reference files carry it and it was empty before (f) existed.

Collection is a separate question and deliberately unchanged here.
`tbl_registration.txt_club`, `fn_create_registration`'s parameter and the form field stay
for now, because the RODO panel the fencer agreed to (`CONSENT_VERSION` v1.1) names the
club: retiring the field is a consent change, and it is not one to make two days before
an event with registration still open. pgTAP 78.1-78.6 keep asserting collection; 78.7
now asserts that publication has stopped.

### Seeding tiers on the true rank, not the position among entrants

§2's interleave laid down "every sub-ranking's first-placed fencer, then every
second-placed". The projection was handing it a dense `ROW_NUMBER()` over the fencers who
*entered*, which is not the same thing. EPEE FV0's entrants held true ranks 4, 5 and 7 —
ranks 1-3 stayed at home — and were renumbered 1, 2, 3, so a genuine fourth place was
seeded ahead of every real category winner.

The rule is that absent ranks are simply omitted **for that category**: the true number
one leads, and a true fourth is laid down with the other fourth places. The projection
publishes the true rank, `NULL` when the fencer holds no points at all; `int_order`
survives only to keep the unranked tail deterministic without publishing `ts_created`;
and every unranked fencer now follows every ranked one instead of being interleaved as
though holding the next position.

The category a fencer is seeded in also comes from `tbl_fencer` now rather than the
declaration, because that is what `fn_ranking_ppw` ranks on (ADR-010) — see
[ADR-093](093-registration-as-birth-year-source.md)'s 2026-09-24 amendment, which makes
the two agree by construction.

Migration `20260924000001_ftl_export_true_rank.sql`. Tests: pgTAP 76.4b-d,
`test_ftl_seed_export.py` (the interleave tiers, unranked last, tied ranks stable),
`test_ftl_seed_orchestration.py` (the true rank reaches the interleave), and
`ftlSeedExport.test.ts` X8.8/X8.8b/X8.8c in the twin.

## Amendment (2026-09-26) — a seed tier is ordered by points, not by category

§2 fixed the order inside a tier as the sequence `FV0, FV1, FV2, FV3, FV4, MV0, MV1,
MV2, MV3, MV4`. A woman therefore took the first seed of **every** tier because `F`
sorts before `M`, and V0 led the women because `0` sorts before `1`. Neither was
earned — alphabetical order standing in for merit, on the file the organizer imports.
Measured on PPW1-2026-2027 épée, tier 1 opened with KAMIŃSKA on 363.20 while SĘKOWSKI
sat fifth on 435.96.

**Within a tier, entries are now ordered by ranking points, descending, across all ten
sub-rankings.** The fixed order is not deleted: it becomes the tie-break.

### The algorithm, end to end

Recorded here in full because this is the page the Regulamin quotes, and because the
rule now has three layers — the original interleave, the true-rank tiering of
2026-09-24, and this.

1. **Population.** Every registration that declared this weapon. No payment gate. One
   row per registration × declared weapon, so a fencer entered for épée and foil is
   seeded independently in each.
2. **Sub-ranking.** Each entrant lands in one of ten sub-rankings — `{F,M} × {V0..V4}`
   — resolved from `tbl_fencer.int_birth_year` against the target season's end year for
   a matched registration, falling back to the declared year only for an unmatched one.
   The same source `fn_ranking_ppw` ranks on, which is what stops a fencer being looked
   up in a sub-ranking they are not in.
3. **True rank.** Position in that whole sub-ranking, counting fencers who did not
   enter; `NULL` when the fencer holds no points. **Not** the position among entrants —
   compacting entrants to a dense `1..N` is what once seeded a genuine fourth place
   first (2026-09-24).
4. **Tiers.** Pass 1 lays down every true rank 1, pass 2 every true rank 2, and so on.
   An empty tier consumes no seed numbers, so a sub-ranking first appears at its lowest
   real rank.
5. **Order within a tier.** Ranking points, descending, across all ten sub-rankings.
   Ties resolve by the fixed order `FV0..FV4, MV0..MV4`, then by `int_order`
   (alphabetical). The sort is **total** — `fn_ranking_ppw` gives two fencers on the
   same score the same rank, so ties are real, and two downloads of one entry list that
   disagreed could not be reconciled against the organizer's software.
6. **The tail.** Every entrant holding no points follows all ranked entrants, in the
   fixed sub-ranking order then alphabetically. They have no points to sort on.
7. **The number.** Seed positions are numbered `1..N` with no gaps and written to the
   `Classement` attribute of each `<Tireur>`. The file's *rows* stay alphabetical by
   surname (amendment 2026-09-14), so row order is not seed order and reading the file
   top to bottom does not show the seeding.

### Consequences

The points come from `fn_ftl_export_entries`, which gains `num_rank_points`
(migration `20260926000001`). It publishes nothing new: `fn_ranking_ppw` is
anon-EXECUTEable under ADR-083's allowlist, so every one of these numbers is already
public. No consent question, no allowlist change. Because the projection's OUT columns
change, the migration DROPs and recreates the function, which makes its `REVOKE`/`GRANT`
block load-bearing rather than decorative.

**The order within a tier is now field-sensitive, and that is worth stating plainly.**
The active engine scales the base by field size on purpose —
`B(N) = min(mpValue, baseSlope × log2(max(2, N)))` — so a win in a larger sub-ranking
outranks a win in a smaller one. Épée ranked-field sizes at the time of writing: FV4 2,
FV0 7, FV1 7, FV2 11, MV4 11, MV3 14, MV0 22, MV1 22, MV2 23. Tier 1 of PPW1 becomes
SĘKOWSKI, KRZEMIŃSKI, JENDRYŚ, KAMIŃSKA, WASILCZUK, SPŁAWA-NEYMAN, BORKOWSKA — the
arbitrariness is gone, and larger fields lead. BORKOWSKA moves from third to seventh on
a field of two rather than on her fencing. This is the ranking's own scoring rule
applied to seeding, and it was accepted knowingly.

Tests: `test_ftl_seed_export.py` (a tier ordered by points; equal points falling back
to the fixed order; points never deciding *which* tier; the unranked tail unchanged),
`ftlSeedExport.test.ts` X8.8d/X8.8e/X8.8f in the twin, and pgTAP 76.4e/f/g for the
column. Byte-for-byte XML equality between the two generators is what keeps them honest.

### Regulamin — treść po polsku

Kept here verbatim so the regulation and the code are amended in one place.

> **Kolejność rozstawienia w turniejach rozgrywanych we wspólnej puli (mixed)**
>
> Numer rozstawienia ustalany jest według trzech zasad.
>
> **1. Miejsce w rankingu.** Dla każdego zgłoszonego zawodnika system odczytuje jego
> miejsce we właściwym rankingu SPWS — osobnym dla każdej broni, płci i kategorii
> wiekowej (V0–V4). Jest to miejsce rzeczywiste: jeżeli trzy pierwsze osoby z danej
> kategorii nie zgłosiły się na zawody, zawodnik czwarty pozostaje czwartym, a nie
> staje się pierwszym.
>
> **2. Kroki.** Rozstawienie układane jest krokami. W pierwszym kroku umieszczani są
> wszyscy zawodnicy zajmujący w swoich rankingach miejsce pierwsze, w drugim kroku —
> wszyscy zajmujący miejsce drugie, w trzecim kroku — wszyscy zajmujący miejsce
> trzecie, i tak dalej. Krok, w którym nikt nie startuje, nie zajmuje żadnego numeru.
>
> **3. Kolejność w obrębie kroku.** Decyduje liczba punktów rankingowych — od
> najwyższej do najniższej, niezależnie od płci i kategorii wiekowej. Przy równej
> liczbie punktów rozstrzyga ustalona kolejność kategorii (FV0–FV4, następnie
> MV0–MV4), a w dalszej kolejności kolejność alfabetyczna.
>
> **Zawodnicy bez punktów rankingowych** otrzymują numery na końcu listy, po wszystkich
> zawodnikach sklasyfikowanych.
>
> Liczba punktów rankingowych zależy również od liczebności rankingu, w którym zawodnik
> jest sklasyfikowany — zwycięstwo w liczniejszej stawce jest punktowane wyżej.
>
> Numer rozstawienia zapisywany jest w pliku XML w atrybucie `Classement`. Wiersze w
> pliku uporządkowane są alfabetycznie według nazwiska, dlatego kolejność wierszy nie
> odpowiada kolejności rozstawienia.

## Amendment (2026-09-25) — §5's e-mail delivery was never commissioned, and is withdrawn

§5 describes an on-demand e-mail of the seed bundle to the organizer, and its
"Implemented delivery contract (2026-07-13)" paragraph reads as a live capability.
It is not one, and it never was. **The association holds no registered sending
identity for outbound mail, so the project cannot send e-mail at all.** The
delivery half of §5 was built and then abandoned at that obstacle; it was never
commissioned on any environment.

The evidence is unambiguous, measured 2026-09-25:

| Check | Result |
|---|---|
| `ftl-seed.yml` scheduled runs | every one `skipped` — `ENABLE_FTL_DEADLINE_SEND` was never set |
| `ftl-seed.yml` manual dispatches | none, ever |
| Events with `ts_ftl_sent` on PROD | 0 of 103 |
| Events with `ts_ftl_sent` on CERT | 0 of 103 |

Since the stamp is written only after SMTP accepts the recipient, zero stamps
across both cloud environments is proof that no bundle has ever been delivered.
The "CERT pilot pending" in this ADR's status was never a schedule; it was the
point at which the work stopped.

**What is withdrawn.** §5's three triggers, the generate-at-send contract, the
at-least-once delivery semantics, `ts_ftl_sent` as a record of delivery, and the
`ENABLE_FTL_DEADLINE_SEND` rollout gate. None of it describes behaviour that
exists. The ADR-078 ROPA entry for "roster sent to organizer" describes a
transfer that has never occurred.

**What replaces it.** Amendment (h) of 2026-09-12 already introduced the pull-side
route — the capability-gated page from which the organizer downloads their own
files — and that is now the **only** handoff. It has no dependency on e-mail. It
is the path in service, and the one documented in the handbook.

**What remains in the tree, unused.** `.github/workflows/ftl-seed.yml`,
`python/pipeline/ftl_feed_seed_send.py`, `python/pipeline/ftl_seed_export_db.py`,
the pure generator `python/pipeline/ftl_seed_export.py`, and the service-role
`fn_mark_ftl_sent`. They are retained rather than deleted, but they are **not a
second supported path**, and their behaviour is not maintained against the
browser generator. Two defects found on 2026-09-25 illustrate the cost of
treating them as live: the Python generator discarded `total_score` and so never
applied this ADR's points ordering, and it never passes `p_rolling` to
`fn_ranking_ppw`, which for the first event of a season empties the ranking
entirely and seeds the whole field in registration order. The first was repaired;
**the second is left unfixed deliberately**, because the path is abandoned.

**Consequence for the twins.** This ADR has spoken of the Python generator and
its TypeScript twin as though an automated check held them equal. No such check
exists — the two suites are independent, nothing compares their output, and the
identical Polish alphabet in both files agrees, as `ftlSeedExport.ts` puts it,
"by construction". With delivery withdrawn this no longer matters operationally,
because `frontend/src/lib/ftlSeedExport.ts` is the only generator that runs; it
is recorded here so that nobody reinstates the Python path believing a gate
protects it.

**Sending e-mail remains unavailable project-wide.** Any future feature that
depends on outbound mail — delivery, notification or confirmation — is blocked by
the same obstacle and must not be planned as though the capability exists.

## Amendment (2026-10-03) — the Telegram `send` command is removed

The bot no longer offers `send <EVENT_CODE> participants`. §5's delivery was withdrawn on 2026-09-25, so the command could only start a workflow that has never run. The bot's source is `scripts/gas_email_ingestion.js`; the `doc/gas/Code.gs` copy named in §5's trigger table is gone. `ftl-seed.yml` and its admin-UI trigger are unchanged.

## Amendment (2026-10-18) — a shared place is one seed tier, in the ranking's row order

[ADR-115](115-equal-totals-share-a-place.md) makes equal totals share a place: two fencers on the same total are both 16th of their sub-ranking. The 2026-09-24 tiering already assumed this ("a tier may hold more than one entry per bucket"). It is now true, so the two fencers are laid down in the same tier, and no tier is left empty because of them.

Inside a tier the order is still ranking points, then the fixed `FV0..MV4` sequence (2026-09-26). The final tie-break, list order, is now the ranking's own row order, which is alphabetical inside a shared place. It is no longer registration time. Registration time orders only the unranked tail. The user chose this on 2026-10-18 so that a seed file reads the way the ranking does.

- **The organiser download.** `fn_ftl_export_entries` takes `fn_ranking_ppw` `WITH ORDINALITY` and orders a rank by it before registration time. The TypeScript generator reads `int_rank` and `int_order` from it and is unchanged.
- **The Python generator.** It is retained, though its e-mail delivery has never run (2026-09-25). It took the tier from the fencer's position in the ranking list, which splits a shared place into two tiers. It now carries `fn_ranking_ppw`'s rank: `fetch_weapon_rankings` returns it, and `assemble_mixall_subrankings` takes it as `ranks`.

Both generators seed the same tied case identically. Tests: RANK.TIE.07 in `supabase/tests/111_equal_totals_share_place.sql`, `python/tests/test_ftl_seed_orchestration.py` and `frontend/tests/ftlSeedExport.test.ts`.

## Amendment (2026-10-24) — the e-mail delivery is removed from the tree

**Context.** The 2026-09-25 amendment withdrew §5's e-mail delivery as never commissioned, but kept its code "retained, unused". That half-state left a workflow that queued a skipped run every day (101 by 24 October), a "send to organizer" button in the admin event form, and an allowlisted dispatch route to the workflow. The association holds no registered sending identity, and the user decided on 2026-10-24 that seed files will never be e-mailed. Measured that day on CERT and PROD alike: 104 events, none with `ts_ftl_sent`, none with `txt_organizer_email`; the repository holds no `SPWS_GMAIL_*` secret and no `ENABLE_FTL_DEADLINE_SEND` variable.

**Decision.** The delivery is removed:

- `.github/workflows/ftl-seed.yml` (the manual send and the daily deadline sweep);
- `python/pipeline/ftl_feed_seed_send.py`, and `DbConnector.mark_ftl_sent` and `DbConnector.list_ftl_delivery_candidates`;
- `fn_mark_ftl_sent`, dropped by migration `20261024000001_remove_ftl_seed_email_delivery.sql`;
- in `EventManager.svelte`, the send button, the "last sent" line and the organizer e-mail input, with their six locale keys;
- `ftl-seed.yml` in the `dispatch-workflow` allowlist.

Tests NOMAIL.01–07 fail if any of it, or any other outbound e-mail code, returns: `python/tests/test_no_outbound_email.py` (no delivery workflow, no mail credential or SMTP in a workflow, no `smtplib` / `email.message` / `email.mime` import outside the tests, no delivery workflow in the allowlist, no Apps Script mail call, no front-end route to it), `frontend/tests/EventManager.test.ts` (NOMAIL.05) and `supabase/tests/49_registration_schema.sql` (NOMAIL.06–07: the stamp function is gone and no function writes `ts_ftl_sent`).

**Unchanged and in service.** Seed generation (§1–§4 and amendments (b)–(h)) and the organizer download page reached by the capability link (amendment (h), [ADR-095](095-ftl-export-token-lifecycle.md)), which remains the only handoff. `python/pipeline/ftl_seed_export.py`, `python/pipeline/ftl_seed_export_db.py`, `python/pipeline/vcat_marker.py`, `frontend/src/lib/ftlSeedExport.ts`, `frontend/src/lib/zip.ts`, `frontend/src/lib/exportArchive.ts`, `FtlExport.svelte`, `FtlExportElement.svelte`, `tbl_ftl_export_token`, `fn_ftl_export_*`, `fn_ftl_roster` and their tests are byte-identical before and after this change. The Python generator stays although the deleted sender was its only runtime caller: X8.14 holds the browser's XML writer to a captured `build_fie_xml` output, and `FR125.RT.01` — moved unchanged from the deleted sender tests, where it was `FTLDEL-PY-07` — proves a generated marker name round-trips through the results matcher.

**Retired, not dropped.** `tbl_event.ts_ftl_sent` and `tbl_event.txt_organizer_email` remain as columns, empty everywhere, with column comments that say so. No code reads or writes them; `fn_update_event` still accepts `p_txt_organizer_email` and its `NULL` default leaves the column unchanged (`FR121.ORGMAIL.01`). They stay because the seed dump every LOCAL and CI bootstrap loads names them and `vw_calendar`, which the registration form reads, selects them. Dropping them belongs with a future seed regeneration.

**Alternatives considered.**

1. *Keep the code unused (the 2026-09-25 state).* Rejected: it kept dead triggers live — a daily scheduled run, a button that dispatches a workflow which can only fail, and a dispatch route.
2. *Drop the two columns now.* Rejected: it rebuilds the view the registration form reads and breaks the seed bootstrap until the dump is regenerated, for no functional gain.

**Consequences.** Any organizer handoff by e-mail, or any other outbound mail, needs a new ADR first, and the NOMAIL tests name this amendment. The FR-131 row of the RTM is marked removed. [ADR-086](086-evf-weapon-evidence-ladder-strict-skip.md) and [ADR-087](087-pzsz-senior-calendar-source.md) carry pointers where they name the removed code. Plan: `doc/plans/ftl-seed-email-removal-2026-10-24.html`.

## Amendment (2026-11-21) — the surname goes into the file without its title

**Context.** A fencer may write a title with the surname, the Austrian and Hungarian way; since the [ADR-079](079-event-self-registration-identity.md) amendment of 2026-11-21 the registration stores it in front of the surname in one written form ("Dr. KOVÁCS"). Written into `Nom` as it stands, the organizer's software would sort and match the fencer under D.

**Decision.** `toCanonicalName` (`frontend/src/lib/ftlSeedExport.ts`) and `to_canonical_name` (`python/pipeline/ftl_seed_export.py`) leave a title written with the surname out of the file's surname. The title list is the registration's (dr, ddr, prof, ing, mag, mgr, dipl-ing, doc). Every name without a title is written exactly as before, byte for byte, so the scrape-back round-trip of §6 is unchanged.

**Consequences.** The organizer's software sorts and matches a titled fencer by the surname; the title is not carried into results. Tests: RFNAME.27 in Vitest (`ftlSeedExport.test.ts`) and pytest (`test_ftl_seed_export.py`). FR-167.

## Amendment (2026-11-21, release 3) — Nation comes from the entry

**Context.** Every Tireur was written with `Nation="POL"`. Since the [ADR-079](079-event-self-registration-identity.md) amendment of 2026-11-21 (release 3) an entry declares its country, so a foreign entrant no longer needs correcting by hand in the organizer's software.

**Decision.** A Tireur's `Nation` is the entry's declared code; an entry without one writes POL, so the files of Polish entrants do not change by one byte. `Federation` stays POL: the organizer is SPWS. `fn_ftl_export_entries` returns `txt_country`; `buildFieXml` (`frontend/src/lib/ftlSeedExport.ts`) and `build_fie_xml` (`python/pipeline/ftl_seed_export.py`) stay twins and assert the same mixed-list literal.

**Consequences.** Every file built for an entry without a country is byte-identical to before. Tests: RFCTRY.22 (pgTAP), RFCTRY.24–26 in Vitest (`ftlSeedExport.test.ts`) and pytest (`test_ftl_seed_export.py`). FR-169.

## Amendment (2026-11-22, FR-174) — the seed follows the organiser's ranking

**Status:** Accepted (signed off by the user 2026-11-22, with the picture sheet `doc/plans/seed-source-line-pixel-sheet-2026-11-22.html`). Plan `doc/plans/seeding-by-organiser-ranking-2026-11-22.html` (rev 1, signed in chat 2026-11-22, Q1–Q3 as recommended); the business decisions T1–T10 are in `doc/plans/evf-seeding-for-evf-events-brainstorm-2026-11-22.html` (rev 3).

**Context.** Every seed file was ordered by our ranking (`fn_ranking_ppw`), whoever organised the event. An event EVF organises is seeded by the organiser by the EVF ranking, and most of its foreign entrants hold no place on ours, so they fell into the unranked tail in the order they entered. Measured on the read of 21 Nov 2026: of Łomianki's (PEW5efs-2026-2027) 119 weapon starts, 95 hold a place on the EVF list of their weapon, gender and category; 20 are not on the EVF ranking, 3 are under 40 (EVF ranks 40 and over) and 1 is ranked in another category. The EVF read saw every place and points and threw them away.

**Decision.**

1. One database rule, `fn_event_seed_ranks(event)`, gives each start (entry × weapon) its place, points and seed order in the organiser's ranking. EVF organises: the place on the EVF list of the start's weapon, gender and category, of the one ranked fencer of the entry's name (titles, case and diacritics folded, as everywhere in registration). Two namesakes on the list, a place only in another category, or another gender give no place; a V0 start has none. Anyone else organises: our ranking, exactly as before (rank, then the ranking's own row order inside a shared place, ADR-115).
2. The EVF seed order inside a shared place is EVF's points, then the folded name. On the read of 21 Nov every shared place had equal points.
3. `fn_ftl_export_entries` reads its place and points from that rule, so the files keep their order rule (ranked first in seed order, then the rest in the order they entered) and the builders (`ftlSeedExport.ts`, `ftl_seed_export.py`) are untouched. It also returns which ranking (`EVF`, `SPWS`) and when the EVF places were read; the download page shows „Rozstawienie według rankingu EVF, stan na …” for an EVF event and nothing new for any other.
4. The seed is looked up whenever it is read, never stored on an entry: an entry made after the last read is seeded at once.
5. The Python generator's database glue (`FtlSeedExporter`) refuses an event EVF organises (I29): it reads our ranking only, and keeping a second copy of the EVF rule in step was not worth it for a path only tests call.

**Alternatives considered.**

1. Copying the seed number onto each entry at every read — rejected: an entry made after the read (above all after the read the day before the event) would have none, and an edited entry would keep an old one.
2. Taking a place from the neighbouring category's list when the year of birth and EVF's category disagree — rejected: a place on another list is not comparable.
3. Teaching the Python generator the EVF rule — rejected (I29, Q2): a second implementation to keep in step for a path nothing runs.

**Consequences.** New: migration `20261122000006_evf_ranking_places_and_seed_ranks.sql` (`tbl_evf_ranking_place`, `fn_replace_evf_ranking_places`, `fn_evf_ranking_read_due`, `fn_event_seed_ranks`, `fn_ftl_export_entries` with two columns added); `supabase/tests/139_evf_seed_ranks.sql` (EVFSEED.01–16). Changed: `FtlExport.svelte` (one line), `ftlSeedExport.ts` (two optional fields), both locale files, `ftl_seed_export_db.py` (the refusal). Every file built for an event of ours is byte-identical to before, and test 76 passes unedited. The picture sheet `doc/plans/seed-source-line-pixel-sheet-2026-11-22.html` shows the download page of an event of ours pixel-identical to main. How the places are read is the [ADR-079](079-event-self-registration-identity.md) amendment of the same day. FR-174.

## Amendment (2026-11-30, FR-177) — an EVF event's files carry its name, and its page and ZIP say what an EVF event needs

**Status:** Accepted (the user signed this text in chat on 2026-11-30, „Sign all four”). The user signed the decisions in the plan `doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html` (rev 2, signed in chat 2026-11-30: Q1 A, Q3 D with P1 B, P2 A, Q4 A). Picture sheet `doc/plans/evf-block-pixel-sheet-2026-11-30.html` (approved in chat 2026-11-30, S1 A, S2 A). Brainstorm: `doc/plans/ftl-seed-files-evf-lomianki-brief-and-brainstorm-2026-11-30.html` (rev 2).

**Context.** Since FR-174, the EVF ranking gives the seed of an EVF event. But the files and the instructions of an EVF event stayed those of an event of ours, and the root of each file said `Championnat="SPWS"`. The page and the two text files of the ZIP did not name the ranking of the seed numbers (I152). They also did not explain V0 at an EVF event, or the files for one full competition for each gender and category. PEW5efs-2026-2027 (Łomianki, 12–13 Dec 2026), which PROD names „EVF Circuit – II Puchar Polski Weteranów”, is the first EVF event with our registration.

**Decision.**

1. **`Championnat` is the name of the event (Q3 D, P1 B, P2 A).** For an EVF event, the root attribute `Championnat` of each file is the event's name, `tbl_event.txt_name`. The page gets the name from `fn_ftl_export_events`. Each other event, and an EVF event with an empty name, keeps `SPWS`. The title (`TitreLong`) does not change. The page decides from the rows of the fresh read (`txt_ranking` = `EVF`). Both builders take an optional `championnat`, and an empty value gives `SPWS`: `buildFieXml` and `buildEventSeedFiles` (`frontend/src/lib/ftlSeedExport.ts`), `build_fie_xml` (`python/pipeline/ftl_seed_export.py`). The two twins assert one literal with Polish letters and a dash. No migration.
2. **The block for an EVF event (Q1 A, Q4 A).** The download page shows one block below the line of the EVF ranking. `INSTRUKCJA.txt` and `INSTRUCTIONS.txt` carry the same block after the intro. The block has three paragraphs. The first says which files to import for each of two formats. Format 1: mixed pools, then one DE for each gender and category. Format 2: one full competition for each gender and category, with the DE files only. The second paragraph says where the seed numbers come from, with the date of the EVF read. The third says what V0 means. One function, `evfBlock` (`frontend/src/lib/exportArchive.ts`), gives the words to the page and to the two text files. Before the first EVF read, the second paragraph is the page's line that says so (S2 A). The words are those of section 05 of the plan. Its two sentences about the pick-list come with release 2.
3. **The marker (I150).** §1 says that the marker is „a cross-check only”. It also says that ingestion splits by the declared birth year. That is out of date. Ingest takes the category of a row from the competition's category hint first. If there is no hint, it takes the row's `(N)` marker (`_row_authoritative_vcat`, `python/pipeline/stages.py:165`). Thus step 4 of the instructions („Nie usuwaj cyfry z nazwiska”) is correct. This amendment corrects the description only, and no code changes.

**Alternatives considered.**

1. A new field of the event for the `Championnat` text — rejected by P1 B. The event has a name already, and an edit of the name changes the next download.
2. A `Championnat` from the code, „EVF circuit / SPWS 2PPW” (the first text of Q3 D) — replaced by P1 B.
3. A second set of files for the second format — rejected by Q1 A. One set of files serves both formats, and the block says which files to import.
4. On the page, no second paragraph before the first read (S2 B) — rejected. The page and the text files then differ, in a rare state.

**Consequences.** Each file and both text files of an event of ours stay as before, byte for byte (EVFFILE.03 and EVFFILE.09 hold a golden from main `5eb26084`). The picture sheet shows the page of an event of ours pixel-identical to main in four views. Changed: `ftlSeedExport.ts`, `ftl_seed_export.py`, `exportArchive.ts` (new `formatReadDate` and `evfBlock`, and `ArchiveMeta` with `seedRanking` and `rankingRead`), `FtlExport.svelte` (the block, the `Championnat` and `freshRead`), both locale files (four keys). No test shows how Fencing Time reads a long `Championnat` with Polish letters, so the user imports the files one time after the release (plan §07). Tests for FR-177: EVFFILE.01–11 (Vitest `exportArchive.test.ts`, `FtlExport.test.ts`, `ftlSeedExport.test.ts`, pytest `test_ftl_seed_export.py`).

## Amendment (2026-12-01, FR-181) — the POOLS-MIXED file only at a PPW or MPW event

**Status:** Accepted (the user signed this text in chat on 2026-12-01, „Sign off step C”). The user gave the rule in chat on 2026-12-01: „so basically POOLS-MIXED exist only for PPW MPW events”. The user signed the decision as step C of the plan `doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html` (rev 8, „Signed, write tests”). Picture sheet: `doc/plans/pools-mixed-ppw-mpw-picture-sheet-2026-12-01.html` (approved in chat on 2026-12-01 with the same words, S1 A and S2 A).

**Context.** Since the amendments of 2026-09-12, the export makes one POOLS-MIXED file (the mix-all pool of §2) for each weapon with entries, for each event. The organizer of the event is not part of that decision. Only a PPW or an MPW event fences a round of pools only, with all categories together and no direct elimination. SPWS is the only organizer with such a round.

An event of EVF, PZSz or FIE has a different formula. Its categories can fence together, but each competition has its own pools and its own direct elimination (the user, 2026-12-01). Thus release 1 of FR-177 gives PEW5efs-2026-2027 (Łomianki) POOLS-MIXED files. Decision 2 of the amendment of 2026-11-30 tells its organizer when to import them (I183 of the plan).

**Decision.**

1. **The rule reads the event code.** A set has a POOLS-MIXED file only if the event code starts with `PPW` or `MPW`. Capital and small letters count the same. The code names the organizer: PPW and MPW mean SPWS, PEW and MEW mean EVF (the user, 2026-12-01). The SPWS codes GP and VFC of 2023-2024 get no POOLS-MIXED file. One function holds the rule in each builder: `eventHasPoolsMixed` (`frontend/src/lib/ftlSeedExport.ts`) and `event_has_pools_mixed` (`python/pipeline/ftl_seed_export.py`). `buildEventSeedFiles` and `build_event_seed_files` call it. The DE files, the pick-list and each file name do not change. No migration.
2. **The page and the ZIP follow the rule.** For an event with no POOLS-MIXED file, the summary line of each weapon does not name one (`ftl_sum_line_nomix_*`). Step 2 also does not name one (`ftl_step2_b_nomix`). Step 2 then says that each DE file is one competition with its own pools and its own elimination. A PPW or MPW event keeps the texts of before.
3. **The EVF block changes (amends decision 2 of 2026-11-30).** Its first paragraph (`ftl_evf_formats`) no longer gives two formats. It says that each DE file is one competition with its own pools and its own elimination. It also says that two categories that fence together combine their files, as step 3 says. The second and the third paragraph do not change.

**Alternatives considered.**

1. Read the organizer from `tbl_event.id_organizer` — rejected. The builders already get the event code, and the user said that the code names the organizer. Thus the page needs no new field from `fn_ftl_export_events`, and the release needs no migration. MIXORG.05 ties the rule on the code to `tbl_organizer` on LOCAL.
2. Keep the POOLS-MIXED file, and let the EVF block say when to skip it — rejected by the user's rule. That was decision 2 of 2026-11-30. An EVF event never fences such a round.
3. A POOLS-MIXED file for each SPWS event, GP and VFC too — rejected. The rule of the user names PPW and MPW only.

**Consequences.** The files and the two text files of a PPW or MPW event stay as before, byte for byte (EVFFILE.03). An event of EVF, PZSz or FIE loses its POOLS-MIXED files, and each other file stays as before, byte for byte (EVFFILE.08, EVFFILE.09, MIXORG.02). Changed: `ftlSeedExport.ts`, `ftl_seed_export.py`, `exportArchive.ts`, `FtlExport.svelte`, and both locale files (the key of step 2, the new text of the EVF block, and the plural keys of the summary line).

The summary line of a weapon now writes the count of DE tables in the plural of each language (I187, the user's choice S2 A of 2026-12-01). The keys `ftl_sum_line_one`, `_few` and `_many`, and `ftl_sum_line_nomix_one`, `_few` and `_many`, replace two keys. `pluralKey` moved from `SeasonRulesModal.svelte` to `frontend/src/lib/locale.svelte.ts`, and both pages use it (FTLSUM.01–03). Thus the page of a PPW event changes in its summary lines only.

Six tests change on purpose. EVFFILE.01, EVFFILE.02, EVFFILE.04 and EVFFILE.05 hold the new EVF text. EVFFILE.08 and EVFFILE.09 expect no POOLS-MIXED file for a PEW code. The Python exporter `FtlSeedExporter.build_bundle` already refuses an EVF event (EVFSEED.25), and its PPW path keeps the file. Tests for FR-181: MIXORG.01–07 (Vitest `ftlSeedExport.test.ts`, `FtlExport.test.ts` and `exportArchive.test.ts`, pytest `test_ftl_seed_export.py`, and `test_pipeline_integration.py` on LOCAL).

## Amendment (2026-12-02, FR-180, part B1) — each DE file gives Fencing Time its age category

**Status:** Accepted (the user signed this text in chat on 2026-12-02, „Signed, run preflight”). The user chose part B1 in chat on 2026-12-02, with these words:

> „implement Categorie values V40 V50 V60 V70 for V0 send V0 it will produce Senior age category but start with TESTS TDD remember”

Plan `doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html` (rev 18, Q11 A). Probe kit: `doc/plans/ft-age-probe-kit/` and its guide `doc/plans/ft-age-probe-kit-guide-2026-12-01.html`.

**Context.** Since §1, each file of the export has the root `Categorie="V"`. The user imported such files on 2026-12-01, and Fencing Time showed the age category Vet-50 for each event (plan, section 02). Our ingest takes the SPWS age category from the name that Fencing Time gives the event. Thus a V1 file that shows Vet-50 comes back as V2.

The user imported 37 probe files into one test tournament on 2026-12-01 (plan, section 08A). Only the root `Categorie` changed the age category. The import window showed these results:

1. `V40` gives Vet-40, `V50` gives Vet-50, `V60` gives Vet-60 and `V70` gives Vet-70.
2. `V0` to `V4`, `S`, `V80`, an empty value and no attribute each give Senior. The names of Fencing Time, for example `Vet-40`, also give Senior. A name of Fencing Time is not a code.
3. Fencing Time reads neither the root `ID` nor the title `TitreLong` for the age category (file 37).
4. The code also chooses the point list of the event (I182 of the plan). `V` and `V50` give FIE Veteran A. `V60` gives FIE Veteran B, and `V70` gives FIE Veteran C. Each other code gives FIE Senior.

The ingest reads Senior as V0 and Vet-40 to Vet-70 as V1 to V4 (`parse_tournament_name`, `python/tools/scrape_ftl_event_urls.py`).

**Decision.**

1. **Each DE file carries the code of its age category.** A DE file of V0 gets `V0` as its root `Categorie`. V1 gets `V40`, V2 gets `V50`, V3 gets `V60`, and V4 gets `V70`. This is the same at each event. One table holds the codes in each builder: `FT_AGE_CATEGORY_CODE` in `frontend/src/lib/ftlSeedExport.ts` and in `python/pipeline/ftl_seed_export.py`. `buildFieXml` and `build_fie_xml` take the code as an input. With no code, they write `V`.
2. **The V0 file gets `V0`.** The user chose `V0` on 2026-12-02. This replaces `S` of the user's answer Q7 A of 2026-12-01. Both codes give Senior.
3. **The POOLS-MIXED file and the pick-list keep `Categorie="V"` and `Sexe="M"` until part B2.** Part B2 of the plan decides their values, the custom name of each event and the text of step 2. It waits for the rest of the probe and for a second small kit. The organizer imports the pick-list by a different route (step 6, Import from XML), and the probe did not test that route (I190 of the plan).
4. **§1 stays.** The files carry no `DateNaissance`. The reference files of §2 keep `Categorie="V"`, because they are mix-all files.

**Alternatives considered.**

1. `S` for the V0 file (the user's answer Q7 A of 2026-12-01) — replaced by the user's choice of `V0` on 2026-12-02. Both give Senior, the same point list and the same name in the ingest.
2. The names of Fencing Time, for example `Vet-40`, as the value — rejected. The probe showed that they give Senior.
3. The ages in the title, as in the files of an FIE championship — rejected. Fencing Time did not read the title (file 37).
4. `VET`, `VABC` or `GV` for a DE file — rejected. Each gives a combined category, and the ingest reads `Vet` and `Grand Vet` as V1 (I181 of the plan).
5. One change for all of step B, after the rest of the probe — rejected by the user's choice Q11 A. The entries of PEW5efs-2026-2027 (Łomianki) close on 2026-12-07, and its organizer imports DE files only (FR-181).

**Consequences.** Each DE file of each event changes in its root `Categorie` only. Each other file stays as before, byte for byte. The download page and the two text files of the ZIP do not change, and no migration is necessary.

Fencing Time now gives the V0 file and the V1 file the point list FIE Senior. The V2 file gets FIE Veteran A, the V3 file FIE Veteran B and the V4 file FIE Veteran C. The V0 file and the V1 file of one weapon and gender hold different fencers. Question Q8 of the plan stays open for a PPW or MPW event, where the POOLS-MIXED file keeps FIE Veteran A.

Two tests change on purpose: EVFFILE.08 and EVFFILE.09 expect `V40` and `V50` in the roots of their two DE files. Tests for FR-180, part B1: FTAGE.01 and FTAGE.06 (Vitest `ftlSeedExport.test.ts`), and FTAGE.05 and FTAGE.06 (pytest `test_ftl_seed_export.py`). FTAGE.05 reads the name that Fencing Time gives each DE file back through the ingest. FR-180 has the status Partial until part B2.

## Amendment (2026-12-20, FR-199) — the club of an entry is a club of the club table, and the seed files carry it

**Status:** Accepted (the user signed this text in chat on 2026-12-20: „Sign both”). The user signed the plan and its draft decision in chat on 2026-12-20: „rebase from main and begin development. I sign the plan”. The review session released release 1 to CERT and PROD on 2026-12-20 (main `a8d5f49a`, Release run 50668887708). The first Release run (50663428025) stopped in `deploy-cert`: `scripts/apply-migrations.sh` could not send the data migration of 614 KB as one argument. PR 30 fixed the script. PROD did not change before the fix. Releases 2 and 3 are not built.

Plan `doc/plans/club-in-registration-form-plan-2026-12-20.html` (rev 4). Brainstorm page `doc/plans/club-in-registration-form-brainstorm-2026-12-20.html` (rev 8).

**Context.** Amendment (f) of 2026-09-13 put the club text of an entry into the seed files. The amendment of 2026-09-24 withdrew it: 41 of 90 entries of one event had a club text, and one club arrived in three spellings. The cause was the free text.

The user asked on 2026-12-20 for the club in the registration form again, from a table of clubs: „I envision a preset CLub name table”. The user gave these limits:

- The club is optional. A club that is not in the table gives an entry with no club.
- The club is the club of one entry, for one event: „we do not want to enter the pandora box of changing clubs from an Event to Event”.
- The ranklist and the results get no club.

PROD had 326 entries on 2026-12-20. 233 had a club text, in 176 spellings. The fencer table had no club (0 of 382 rows).

The Final Results API gives the club of a fencer in the field `club1` (read of the event PEW3efs-2026-2027 on 2026-12-20). That event had 94 club values. The longest had 33 characters, and letters with accents were correct.

**Decision.**

The decision diagram shows which value the attribute `Club` of a fencer gets in a seed file.

![Decision diagram of the ADR-080 amendment of 20 Dec 2026: which value the attribute Club of a fencer gets in a seed file. First question: does the entry have a club of the club table? No: Club is empty. Yes: second question: does the entry have the consent version v1.5 or later? No: Club is empty. Yes: third question: does the club have a Latin short name? Yes: Club is the Latin short name. No: Club is the short name.](../assets/diagrams/club-of-an-entry-decision.svg)

1. **The seed files carry the club of an entry again.** This reverses the withdrawal of 2026-09-24 for a club of the club table. The cause of the withdrawal does not apply: a club of a table has one spelling.
2. **The club is a club of the club table `tbl_fencing_club`.** The club box of the form accepts only a club of its list. A text with no pick becomes empty, and the entry keeps no club text (rule R9 of FR-199).
3. **A club has a short name and can have a long name.** The short name is the club value: the form shows it after a pick, and the seed files carry it. The long name is a guide in the list. The user, 2026-12-20: „the short one stays as Club value, the long one is only shown as a subtitle during auto complete, like a guide”.
4. **A short name has 45 characters at most.** The user set this limit on 2026-12-20. The longest club name that we read in a Fencing Time event has 33 characters. A longer name is not proven there.
5. **A short name abbreviates the common words.** The user, 2026-12-20: „the way to get to the short name is you get all common stuff and abbreviate it”. „Associazione Sportiva Dilettantistica” becomes „ASD”, „Club Sportiv” becomes „CS”, „Klub Sportowy” becomes „KS”.
6. **A club with a different alphabet has a Latin name too.** The search finds the club by each of the two names. The seed files get the Latin short name.
7. **An entry gives its club only with the consent version `v1.5` or later.** The club line of the consent screen changed to „Klub — do plików startowych, publicznych wyników zawodów i podpowiedzi w formularzu zgłoszeń”, and the version moved from `v1.4` to `v1.5`. The merge review of 2026-12-20 added the name list of the form to the line (the user: „Send, Q1 Q2 = A”); the version v1.5 was not released, so it stays v1.5. The comparison reads the two numbers of a version (`fn_consent_version_at_least`).
8. **The source of the club table is the club list file** `supabase/club_list/fencing_clubs.csv`. A tool writes a data migration from the file (`python/tools/build_club_migration.py`). A club has the ID of the file, so LOCAL, CERT and PROD have the same ID for the same club. The table has no admin screen. No release deletes a club: a wrong club gets `bool_active = FALSE`.
9. **The results and the ranklist get no club.** The ingest stores no club. In release 2, the ingest compares the club names of the results with the club table and sends one Telegram message for each event, with the names that the table does not have.
10. **The public entry list has no club**, as before (ADR-078).
11. **The column `tbl_registration.txt_club` stays until release 3.** No function writes it since release 1. Release 3 removes it, after the user sees the texts that have no club.

**The design in pictures.**

The flow diagram shows each part that holds or moves the club.

![Flow diagram: the club goes from the club list file to the club table, to the club search function, to the registration form, to the entry, to the export function, to the FTL download page, to the seed files, to Fencing Time and to the FTL results site. The admin edit of an entry writes the club ID too. The ingest reads the results and the known club names, sends a Telegram message to the admin for an unknown name, and gives only places to the results and the ranklist, which store no club.](../assets/diagrams/club-of-an-entry-flow.svg)

The first sequence diagram shows one entry with a club, from the form to Fencing Time.

![Sequence diagram: the fencer types 2 letters in the registration form. The form searches the club table and gets 8 clubs at most. The fencer selects one club, agrees and saves. The form writes the entry with the club ID. Before the event, the organizer clicks download on the FTL download page. The page reads the entries with their club names, builds the XML with Club equal to the short name and gives a ZIP file. The organizer imports the files into Fencing Time.](../assets/diagrams/club-of-an-entry-sequence.svg)

The second sequence diagram shows release 2: the ingest finds a club name that the club table does not have.

![Sequence diagram: an ingest starts. The ingest reads the final results from the FencingTime API and gets result rows, each with the field club1. The ingest asks the database which club names are unknown. If a name is unknown, the ingest sends one Telegram message to the admin with the unknown clubs of the event. Then the ingest writes the results without a club.](../assets/diagrams/club-unknown-in-results-sequence.svg)

The user approved the before and after sheet `doc/plans/club-in-registration-form-sheet-2026-12-20.html` in chat on 2026-12-20 („Approve all”, items S1 to S8). The three pictures are from that sheet. The event, the fencer and the clubs of the pictures are invented.

The club list, two letters after the fencer starts to type.

<p><a href="assets/adr-080-club-list.png"><img src="assets/adr-080-club-list.png" alt="The registration form. The fencer typed ks in the club box. A list of four clubs is open below the box. Each line has the short name in bold, and the long name and the town below it. A club of a different country shows its country code. The last line says: Nie widzisz swojego klubu? Zostaw pole puste." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

A text with no pick.

<p><a href="assets/adr-080-club-not-picked.png"><img src="assets/adr-080-club-not-picked.png" alt="The registration form. The club box is empty, and a yellow line below it says: Klub można tylko wybrać z listy." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

The consent screen with the new club line (item 7). The sheet approved the screen with the first text of the line. The picture was taken again after the merge review, on 2026-12-20, from the code of the branch.

<p><a href="assets/adr-080-club-consent.png"><img src="assets/adr-080-club-consent.png" alt="The consent screen. The club line says: Klub — do plików startowych, publicznych wyników zawodów i podpowiedzi w formularzu zgłoszeń." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

The sheet has no picture of the admin edit of an entry. Its club box is the same component (test CLUB.29).

**Alternatives considered.**

1. Free text, cleaned before each download — rejected. This is the error of September 2026, with a correction pass before each event.
2. One club for each fencer, in the fencer table — rejected. The user does not want a club that follows a fencer from event to event.
3. A club box that also keeps a typed text for a club that is not in the list — rejected by the user on 2026-12-20: „D2 NO. put B. we will learn when the new club comes from ingestion”.
4. A short name without the common words („Lame Friulane”) — rejected by the user on 2026-12-20. The abbreviation stays in the name („CS LAME FRIULANE ASD”).
5. A limit of 30 or 33 characters for the short name — replaced by the user's limit of 45 on 2026-12-20.
6. An admin screen for the club table — not built. A change of the club list file has a commit and a test, and it reaches each environment with the same ID.
7. The club in the public entry list — not built. The user named Fencing Time and the FTL results site only.

**Consequences.**

- New: `tbl_fencing_club`, `fn_fencing_club_suggestions`, `fn_consent_version_at_least`, the column `tbl_registration.id_club`, the component `frontend/src/components/ClubSuggest.svelte`, the club list file and its tool. Migrations `20261226000001` to `20261226000004`.
- Changed: `fn_create_registration`, `fn_update_registration` and `fn_update_registration_as_admin` get `p_id_club` and store no club text. `fn_ftl_export_entries` gives the column `txt_club`. `fn_registration_name_suggestions` gives the club of the newest entry of a person, and only from an entry with consent `v1.5` or later. `fn_replace_event_registrations` and `fn_event_input_fingerprint` carry the club ID.
- The two builders write `Club="short name"`. An entry with no club keeps `Club=""`, so its bytes do not change. The pick-list file has no club.
- The consent version never goes to CERT (ADR-108 §2). Thus a seed file from CERT has no club. The organizer's files come from PROD.
- An entry of before release 1 has an old consent version. Its club does not go into a seed file until the fencer saves the entry again in the new form.
- Tests: CLUB.01 to CLUB.35 (RTM, FR-199). The tests 78.1 to 78.7 and 76.4b now prove that no path stores or publishes the old club text.
- The visitor-facing function `fn_fencing_club_suggestions` is on the allowlist of pgTAP 52.7 and of `scripts/check-security-posture.sh`.

**Open items.**

1. Closed: the user approved the before and after sheet on 2026-12-20. A picture of the admin edit is absent.
2. The connection of the 233 old club texts to clubs (decision D5 of the plan, test CLUB.19). It needs a list that the user signs.
3. 61 clubs of the club list file have no short name within the limit. A person gives each a short name.
4. The letter „Ł” in Fencing Time is not proven. The user imports one seed file after release 1.
5. Release 2 (the Telegram message) and release 3 (the removal of `txt_club`).
