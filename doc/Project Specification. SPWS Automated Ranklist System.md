# Project Specification: SPWS Automated Ranklist System

## 1. Problem Statement
The Stowarzyszenie Polskich Weteranów Szermierki (SPWS) currently manages its complex, multi-layered ranking system (PPW Ranking, Kadra Ranking) using manual Excel spreadsheets and VBA macros. This legacy approach presents several critical challenges:
* **High Operational Overhead:** Administrators must manually trigger macros, resolve fencer identities, and copy-paste results after every tournament.
* **Mathematical Limitations:** Excel struggles to efficiently calculate dynamic, rolling timeframes (e.g., "Best 4 of 5 results in the last 12 months"), forcing the organization to rely on rigid "analogous tournament" season mappings.
* **Poor Web Integration:** Displaying Excel data on the official WordPress CMS is clunky, hard to style, and not responsive for mobile users.
* **Risk of Data Loss/Corruption:** Storing canonical national sports data in individual spreadsheet files creates a single point of failure and version control issues.

## 2. Goal & Vision
To engineer a platform-independent, fully automated data pipeline and ranking engine. The system will ingest tournament results from external web platforms, perform algorithmic identity resolution, execute complex ranking mathematics at the database level, and seamlessly expose a "Live" ranklist via a decoupled Web Component on the SPWS website.

## 3. Core Use Cases

### 3.1 Data Ingestion & Scoring

> ⚠ ADR-050 (Phase 6) drops `tbl_match_candidate`; provenance moves to `tbl_result.{txt_scraped_name, num_match_confidence, enum_match_method}`. UC3/UC4 acceptance criteria below describe the pre-rebuild model.

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC1** | 1 | **System (Scraper)** | **Automated Data Ingestion:** System polls specified FencingTimeLive / Engarde / 4Fence URLs, extracts placement data, and standardizes the output. One tournament is imported at a time, within one event at a time. | (a) Scraper produces a standardized result set (fencer name, place, participant count) for a given tournament URL. (b) Raw results inserted into `tbl_result` with `num_final_score = NULL`. (c) `tbl_tournament.enum_import_status` set to `IMPORTED`. (d) On failure, GitHub Actions workflow posts alert to Telegram and logs error details. |
| **UC2** | 1 | **Admin** | **Manual Result Upload:** When results are only available as PDF/email or from an unsupported platform, admin uploads results via CSV or manual entry form. | (a) Admin uploads a CSV file or enters results manually via the Admin UI. (b) Rows are inserted into `tbl_result` identically to UC1 output. (c) `tbl_tournament.enum_import_status` set to `IMPORTED`. |
| **UC3** | 1 | **System (Matcher)** | **Identity Resolution:** System compares scraped names to the Master Fencer Table using RapidFuzz. Behavior depends on tournament type. **PPW/MPW (domestic):** all results always enter the ranklist — confident matches are auto-linked, uncertain matches are provisionally linked, and completely unmatched fencers are auto-created in the master data with an estimated birth year. **PEW/MEW (international):** only results for fencers already in the master data are imported — confident and uncertain matches are linked, but completely unmatched fencers are skipped entirely. **Duplicate name disambiguation:** When multiple fencers share the same surname+first_name (e.g., KRAWCZYK Paweł born 1954 vs 1989), the tournament's `enum_age_category` is used as a tiebreaker — the fencer whose `int_birth_year` falls within the category's age range is selected. If disambiguation fails (neither or both candidates fit the category, or birth years are NULL), the match is forced to `PENDING` for admin review regardless of name confidence score. | (a) Each imported name is compared against `tbl_fencer` + `json_name_aliases`. (b) Match ≥ 95 → `tbl_result.id_fencer` set automatically, `tbl_match_candidate` row created with `enum_status = 'AUTO_MATCHED'`. (c) Match 50–94 → `tbl_result.id_fencer` provisionally set to best match, `tbl_match_candidate` row with status `PENDING` (flagged for admin review in UC4). (d) Match < 50 and **PPW/MPW** → new fencer auto-created in `tbl_fencer` with `bool_birth_year_estimated = TRUE` (birth year estimated from youngest boundary of tournament age category), `tbl_result.id_fencer` linked, `tbl_match_candidate` status `NEW_FENCER`. (e) Match < 50 and **PEW/MEW** → result skipped entirely (not imported into `tbl_result`). (f) **Duplicate tiebreaker:** When multiple fencers tie at the same name-match score, the system checks `birth_year_matches_category(int_birth_year, enum_age_category, tournament_year)` — exactly one match → disambiguated; zero or 2+ matches → forced `PENDING`. |
| **UC4** | 1 | **Admin** | **Manual Identity Review:** Admin views flagged fencer identities from UC3 and clicks to approve a suggested match, correct a provisional link, create a new fencer record, or dismiss. For PPW/MPW, provisionally linked and auto-created fencers are already scored — admin corrections trigger a re-link. | (a) Admin UI shows all `PENDING` / `NEW_FENCER` rows from `tbl_match_candidate`. (b) Admin can approve (confirms provisional `id_fencer` link), re-link (corrects to a different fencer), create new fencer, or dismiss. (c) Approved/re-linked rows update `tbl_result.id_fencer`. (d) `tbl_match_candidate.enum_status` updated to `APPROVED` / `NEW_FENCER` / `DISMISSED`. (e) Auto-created fencers with `bool_birth_year_estimated = TRUE` are flagged for admin to verify and correct the birth year. |
| **UC5** | 1 | **System (Scoring)** | **Score Calculation:** After results are imported and identities resolved, the scoring engine (`fn_calc_tournament_scores`) computes all point components using the active `tbl_scoring_config` parameters and stores them in `tbl_result`. This is an explicit step — not automatic on insert. | (a) All four point columns (`num_place_pts`, `num_de_bonus`, `num_podium_bonus`, `num_final_score`) populated for every result row in the tournament. (b) `ts_points_calc` set to `NOW()`. (c) `tbl_tournament.enum_import_status` set to `SCORED`. (d) Multiplier sourced from `tbl_scoring_config` (not from `tbl_tournament.num_multiplier`). |

### 3.2 Season & Configuration Management

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC7** | 1 | **Admin** | **Season Setup:** Admin creates a new season (start date, end date, code like "2025-2026") and its associated scoring configuration (`tbl_scoring_config`), defining all formula parameters, best-of counts, multipliers, and minimum participant thresholds. | (a) `tbl_season` row created with `txt_code`, `dt_start`, `dt_end`. (b) Corresponding `tbl_scoring_config` row created with all defaults. (c) Only one season can have `bool_active = TRUE` at a time (enforced by partial unique index). |
| **UC8** | 1 | **Admin** | **Season Calendar — Add Event:** Admin adds an event to the season (e.g., "European Veterans Championship — Thionville"). An event groups multiple tournaments under a single organizer, location, and date range. | (a) `tbl_event` row created with `id_season`, `id_organizer`, `txt_name`, `dt_start`, `dt_end`. (b) `enum_status` defaults to `PLANNED`. |
| **UC9** | 1 | **Admin** | **Season Calendar — Add Tournament to Event:** Admin adds individual tournament entries within an event (e.g., "Men Epee V2" at the Thionville event), specifying weapon, gender, age category, tournament type (PPW/MPW/PEW/MEW/MSW), and the results URL. | (a) `tbl_tournament` row created with season-scoped `txt_code` (e.g., `PPW1-V2-M-EPEE-2025`). (b) `enum_import_status` defaults to `PLANNED`. (c) `num_multiplier` auto-populated from `tbl_scoring_config` based on `enum_type`. |
| **UC10** | 1 | **Admin** | **Tournament Lifecycle Management:** Admin updates tournament/event status as it progresses: PLANNED → SCHEDULED → IN_PROGRESS → COMPLETED. Date and location changes are tracked. Cancellation is supported. | (a) Status transitions follow the defined lifecycle (§9.7). (b) Invalid transitions rejected with error message. (c) Date/location changes logged in `tbl_audit_log`. |
| **UC11** | 1 | **Admin** | **Scoring Config Tuning:** Admin modifies scoring parameters for the active season (e.g., changing `int_ppw_best_count` from 4 to 3 during POC). Changes apply to future scoring runs only — already-calculated scores are not automatically affected (§9.5 principle). | (a) Admin can edit any `tbl_scoring_config` field via Admin UI or `fn_import_scoring_config`. (b) `ts_updated` reflects the change time. (c) Existing `num_final_score` values are NOT automatically recalculated. |

### 3.3 Public-Facing

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC12** | 1 | **End User (Fencer)** | **Public Ranklist Browsing:** User views the live ranklist, filtering by Weapon (epee/foil/sabre), Gender (M/F), Age Category (V0–V4), and Season. | (a) Web Component loads ranking data from PostgREST API. (b) Four filter dropdowns: weapon, gender, category, season. (c) Table shows rank, fencer name, total score, tournament breakdown columns. (d) Default view: active season, sorted by total descending. |
| **UC13** | 1 | **End User (Fencer)** | **Audit/Drill-down View:** User clicks on their total score to view a transparent breakdown of which tournaments, DE wins, and multipliers contributed to their rank. | (a) Click on a fencer row expands or navigates to detail view. (b) Detail shows each tournament: name, date, place, N, place points, DE bonus, podium bonus, multiplier, final score. (c) Data sourced from `vw_score`. |
| **UC14** | 2 | **End User (Fencer)** | **Historical Season View:** User selects a past season to view the archived final rankings for that season. | (a) Season selector dropdown populated from `tbl_season`. (b) Selecting a past season loads its frozen ranking snapshot. (c) Current season shows live calculated rankings. |

### 3.4 Data Corrections & Maintenance

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC16** | 2 | **Admin** | **Fencer Master Table Update:** Admin adds a new fencer, corrects a name/alias, or merges duplicate records. Previously unmatched results are then re-processed by the identity matcher to link them to the correct `id_fencer`. | (a) Admin can add/edit fencers and their `json_name_aliases`. (b) Merge operation re-points all `tbl_result.id_fencer` references from the duplicate to the canonical fencer. (c) Unmatched `tbl_match_candidate` rows are re-evaluated against updated Master Table. |
| **UC17** | 2 | **Admin** | **Reprocessing:** Admin triggers a bulk re-import of a tournament's data (e.g., after a scraper fix or Master Table update). The system re-runs identity resolution and optionally re-scores. Superseded by UC23 for the transactional re-import workflow — see [ADR-014](adr/014-delete-reimport-strategy.md). | (a) Admin selects a tournament and triggers "Re-import". (b) Existing `tbl_result` rows for that tournament are deleted and re-imported in a single transaction. (c) Identity resolution re-runs. (d) Scoring re-runs. (e) On failure, transaction rolls back (old data preserved). |

### 3.5 Scoring Configuration Workflow

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC18** | 1 | **Admin / Developer** | **Export Scoring Config as JSON:** Admin exports the active season's scoring configuration to a local JSON file via `fn_export_scoring_config` (called via Python helper or Supabase SQL editor). The JSON file can be edited in any text editor and version-controlled in Git. See §8.6.3 for the SQL function and §8.6.4 for the Python helper. | (a) `fn_export_scoring_config(id_season)` returns a valid JSON object containing all 17 parameters (16 typed columns + `json_extra`) plus `id_season` and `season_code` metadata. (b) Python helper `calibrate_config.py export` writes the JSON to a local file. (c) Exported JSON is human-readable (indented, named keys matching §8.6.1). (d) Export is idempotent — repeated calls return the same data if config unchanged. |
| **UC19** | 1 | **Admin / Developer** | **Import Scoring Config from JSON:** Admin imports a locally-edited JSON config file back into the database via `fn_import_scoring_config` (called via Python helper or Supabase SQL editor). The function validates and upserts the config, updating `ts_updated`. See §8.6.3. | (a) `fn_import_scoring_config(json)` upserts all 16 typed columns + `json_extra` into `tbl_scoring_config`. (b) `ts_updated` is set to `NOW()`. (c) Missing JSON keys use existing DB values (partial update supported). (d) Invalid types (e.g., string for `mp_value`) raise a clear error. (e) Python helper `calibrate_config.py import` reads a local file and calls the RPC. |
| **UC20** | 1 | **Admin / Developer** | **Calibration — Compare Scoring Output vs Excel:** Developer runs the comparison script (`calibrate_compare.py`) to verify that the database scoring output matches the reference Excel spreadsheet row-by-row. Mismatches are reported with fencer name, tournament, expected vs actual values, and the diff. See §8.6.4–§8.6.5. | (a) Script loads Excel reference data and DB scores for the same season. (b) Each fencer × tournament score is compared within a configurable tolerance (default 0.01). (c) Mismatches printed as structured output (fencer, tournament, excel value, db value, diff). (d) Zero mismatches prints a success message. (e) Missing fencers or scores are reported separately. |

### 3.6 MVP UI & Admin Workflow

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC21** | 2 | **End User (Fencer)** | **Calendar View:** User browses events in a vertical chronological list, filtering by season and past/future/all. Each event shows date, name, location, and tournament count. | (a) Vertical scrollable list of events, ordered chronologically. (b) Season filter dropdown. (c) Past/future/all toggle. (d) Each event card shows date, name, location, and number of tournaments. (e) Mobile-friendly layout (≥ 375 px). (f) Accessible as `<spws-calendar>` custom element. |
| **UC22** | 2 | **Admin** | **Admin CRUD:** Admin creates, edits, and deletes seasons, events, and tournaments via an authenticated web UI ([ADR-016](adr/016-supabase-auth-totp-mfa.md)). Replaces Supabase Dashboard as the admin interface. **Two import paths:** event-level batch import (multi-select modal using event URL) and tournament-level single import (using tournament's own URL or file upload). Both support URL scraping and file upload (Excel/JSON/CSV). Manual tournament creation supported via "+ Dodaj turniej". | (a) Admin authentication via Supabase Auth (email + password) with mandatory TOTP MFA ([ADR-016](adr/016-supabase-auth-totp-mfa.md)). Write functions REVOKE'd from `anon`; require `authenticated` JWT. Multiple admins supported. 59-minute inactivity timeout. (b) Season CRUD with automatic `tbl_scoring_config` creation. (c) Event CRUD with 4 new fields (`txt_country`, `txt_venue_address`, `url_invitation`, `num_entry_fee`). (d) Tournament CRUD nested under events, including manual creation. (e) Delete cascades to child records (event → tournaments → results). (f) All changes logged in `tbl_audit_log`. (g) Event-level import: modal with tournament checklist, multi-select, uses event URL. (h) Tournament-level import: modal for single tournament, editable URL field or file upload. (i) File import supports .xlsx, .xls, .json, .csv formats. |
| **UC23** | 2 | **Admin** | **Tournament Re-import:** Admin triggers a re-import for a tournament via either the event-level batch import modal or the tournament-level single import modal. The system deletes existing results and re-imports from the source URL or uploaded file in a single database transaction ([ADR-014](adr/014-delete-reimport-strategy.md)). | (a) Admin triggers re-import for a specific tournament (event-level or tournament-level). (b) Existing `tbl_result` and `tbl_match_candidate` rows deleted. (c) Scraper re-runs for the tournament's `url_results`, or results parsed from uploaded file. (d) Identity resolution re-runs for new results. (e) Scoring engine re-runs. (f) On failure, transaction rolls back — original data preserved. (g) REIMPORT status tag shown in import modal when tournament has existing results. |

### 3.7 Automated Pipeline & Operations

| ID | Phase | Actor | Action / Description | Acceptance Criteria |
| :- | :---- | :---- | :------------------- | :------------------ |
| **UC24** | 3 | **System (Pipeline)** | **Orchestrated Results Ingestion:** System receives FTL XML files (via email or upload), parses metadata, splits combined categories by DOB, resolves fencer identities via fuzzy matching, and ingests results atomically. | (a) FTL XML parsed: weapon, gender, category, date extracted. (b) Combined categories (v0v1, v0v1v2) split by birth year with re-ranking. (c) Fencer identities resolved: auto-match ≥85%, PENDING 50–84%, auto-create domestic <50%. (d) `fn_ingest_tournament_results` atomic: delete old + insert new + score in single transaction. (e) Telegram notification with summary counts. |
| **UC25** | 3 | **System (Scraper)** | **EVF Calendar + Results Import:** System scrapes veteransfencing.eu for PEW/MEW event calendar and individual results via JSON API. Creates events and tournaments automatically. | (a) Calendar HTML scraped (past + future pages), deduplicated by date proximity + fuzzy name. (b) JSON API at `api.veteransfencing.eu/fe` queried for individual results. (c) Events and tournaments auto-created via `fn_import_evf_events`. (d) Polish fencers matched against SPWS fencer DB with diacritic folding. (e) Cron every 3 days via `evf-sync.yml`. |
| **UC26** | 3 | **Admin / Organizer** | **Email-Based Result Submission:** Tournament organizer sends .zip of XML result files to `spws.weterani@gmail.com`. GAS extracts, uploads to Supabase Storage, triggers ingestion pipeline. | (a) GAS polls Gmail every 5 minutes for unread attachments (.zip or .xml). (b) Files uploaded to Supabase Storage `staging/` bucket. (c) GitHub Actions `ingest.yml` triggered automatically. (d) Processed emails marked read + labelled PROCESSED. (e) Telegram notification on file receipt. |
| **UC27** | 3 | **Admin** | **Telegram Admin Command Interface:** Admin manages the system via 20+ Telegram bot commands for lifecycle, review, storage, season, PROD, URL operations, and emergency controls. | (a) Bot polls `getUpdates` every 5 minutes. (b) Only authorized chat ID accepted. (c) Lifecycle: status, complete, rollback, delete, promote. (d) Review: results, pending, missing. (e) PROD: status-prod, results-prod, evf-status-prod. (f) URLs: populate-urls, populate-urls-prod, t-scrape. (g) Emergency: pause, resume. (h) HTML-formatted responses. (i) `delete <prefix>` is stricter than `rollback` — removes the `tbl_event` row too (FR-95, ADR-025 amendment 2026-04-21). |
| **UC28** | 3 | **Admin** | **CERT → PROD Promotion:** Admin promotes validated event data from CERT to PROD via Telegram command or Admin UI. Per-tournament transfer with `url_results` carry. | (a) Reads event + tournaments + results from CERT via Management API. (b) Creates/finds tournaments on PROD via `fn_find_or_create_tournament`. (c) Ingests results on PROD via `fn_ingest_tournament_results`. (d) Copies `url_results` to PROD tournaments. (e) Per-tournament error recovery — one failure doesn't block others. (f) Telegram summary on completion. |
| **UC29** | 3 | **System** | **Season Data Snapshot Export:** On event completion or rollback, system exports full-season seed SQL files from CERT and commits to git repository. | (a) Exports `tbl_fencer` + per-category result files + event metadata. (b) Name-based fencer lookups (survives `db reset`). (c) Overwrites existing seed files (no duplicates). (d) Auto-commits to git with `[skip ci]` flag. (e) Triggered by `complete`, `rollback`, or `export-seed` commands. |
| **UC30** | 3 | **Admin** | **Tournament URL Auto-Population:** Admin triggers URL discovery from event page. System detects platform (FTL/Engarde/4Fence), discovers competition URLs, and populates `url_results` on matching tournaments. | (a) FTL: scrape event schedule HTML for `/events/view/{UUID}` links. (b) Engarde: XML API at `/prog/getCompeForDisplay.php`, multilingual (EN/ES/HU). (c) 4Fence: deterministic URL generation from weapon/gender/category params. (d) Matched to DB tournaments by weapon+gender+category. (e) Supports CERT and PROD targets. (f) Admin UI ⬇ button or Telegram `populate-urls`. |
| **UC31** | 3 | **Admin** | **Tournament Admin CRUD (Event Accordion):** Admin creates, edits, and deletes tournaments via inline forms in the Event Admin accordion. Includes code editing, URL management, status updates, and result import. | (a) Inline edit form: txt_code, url_results, import_status, status_reason. (b) Inline create form: weapon, gender, category, type, url. (c) Delete with confirmation dialog. (d) Import ⬇ button triggers `scrape-tournament.yml` via GitHub Actions API. (e) Event ⬇ button triggers `populate-urls.yml`. (f) Translated tooltips on all buttons (PL + EN). |

## 4. Solution Assumptions

### Business & Operational Assumptions
* **Scope:** The ranking system is strictly limited to Polish Veterans Fencing Association tournament participants.
* **Data Availability:** The "Master Fencer Table" (list of active Polish veterans and their birth dates) will be provided and maintained by SPWS admins.
* **Human-in-the-Loop:** While the goal is 95% automation, an SPWS administrator will periodically review the 5% of unmatched/misspelled names.

### Target Platforms

The system must scrape tournament results from the following platforms:

| Platform | URL | Notes |
|----------|-----|-------|
| FencingTimeLive | https://fencingtimelive.com | Primary platform for many SPWS domestic tournaments |
| Engarde Service | https://engarde-service.com | Widely used in European veterans fencing |
| 4Fence | https://www.4fence.it | Italian platform, used by some EVF events |

> **Starting point:** Existing VBA macros (from the legacy Excel system) contain working parsing logic for these platforms. These macros will be translated into Python as the basis for the scraper scripts, preserving proven field-mapping and edge-case handling while modernizing the implementation.

### Technical Assumptions
* **Scraping Feasibility:** Target platforms (FencingTimeLive, Engarde, 4Fence) will not implement aggressive anti-bot measures (like Captchas) that block basic Python HTTP requests.
* **Scraper Versioning:** External platforms will change their HTML structure or API responses over time. When a scraper breaks due to a format change, a **new version** of the parsing script must be created to handle the updated format. Old scraper versions are retained for re-processing historical data if needed. The automated alerting system (GitHub Actions pipeline, §9.5) will notify admins immediately when an import fails, triggering the development of the new scraper version.
* **Cloud Constraints:** The system will operate comfortably within the Supabase Free Tier limits (500MB DB storage, sufficient API requests), Github.
* **CMS Independence:** The WordPress site allows the embedding of custom `<script>` tags and HTML custom elements (Web Components). WordPress CMS may be changed in a future iteration to an alternative solution. Therefore the Automated Ranklist System must be independent, separate, and ready to be ported to another site.

## 5. High-Level Architecture
The system utilizes a **Decoupled (Headless) Micro-Frontend Architecture**.

1.  **Ingestion Layer:** Python scripts running on scheduled serverless functions (e.g., GitHub Actions).
2.  **Database & Logic Layer:** PostgreSQL (Supabase) serving as the single source of truth. A scoring engine function computes points at import time and stores them alongside raw results. SQL Views aggregate stored points into rankings.
3.  **API Layer:** PostgREST automatically exposes the SQL Views as secure, read-only JSON endpoints.
4.  **Presentation Layer:** A Svelte or React application compiled into a framework-agnostic Web Component utilizing a Shadow DOM to prevent CSS bleeding from the host CMS.

<figure style="margin:2.4rem 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:22px 0 10px;">
<a href="handbook/assets/system-architecture.svg"><img src="handbook/assets/system-architecture.svg" width="1040" height="730" style="display:block;width:100%;height:auto;" alt="SPWS system chart: results from eight competition platforms and two calendars flow through Python ingestion into PostgreSQL, the single source of truth, and out through PostgREST to the Svelte app and web components; admins and operators control it through MFA-protected RPCs and workflows; a live clean-roster loop seeds the organizer's Fencing Time from public registrations; LOCAL, CERT and PROD tiers."></a>
<figcaption style="font-size:.82rem;color:var(--muted);margin-top:.7rem;">Figure §5 — what the system does. Navy is the data plane, amber the trusted control plane (admin console and operator workflows), coral the clean-roster loop: registration and the seed download run in service, and ≥ 99 % auto-resolution is the target. The chart has one source, <code>doc/handbook/assets/system-architecture.svg</code>, shared with the handbook.</figcaption>
</figure>

> ⚠ Architecture is in flux during the active rebuild — see ADR-050 (Phase 6 of `/Users/aleks/.claude/plans/now-we-have-a-precious-wren.md`). Notably: `tbl_match_candidate` is dropped; provenance moves to `tbl_result.{txt_scraped_name, num_match_confidence, enum_match_method}`. The pipeline is being unified across 8 source mouths (XML, FTL, Engarde, 4Fence, Dartagnan, EVF API, CSV/XLSX/JSON, Ophardt) into a normalized intermediate representation with stages 0-11.

**Data flow (steady-state):** External fencing platforms → Python parsers (GitHub Actions) → fuzzy-match → atomic ingest into Supabase Postgres → SQL scoring engine writes computed points → SQL views → PostgREST exposes JSON → Web Components consume via HTTP → render in WordPress + localhost. Admin operations flow Admin UI → Supabase RPCs (auth-gated) → DB.

For the full data-flow diagram (steady-state and rebuild-active), parser registry, matcher contract, and infrastructure breakdown, see [doc/claude/architecture.md](claude/architecture.md).

**Clean-roster FTL seeding (target design).** For domestic SPWS events the architecture is designed to close the ingestion loop at its source: the system seeds the organizer's Fencing Time (FTL) software with proper participant data as **FIE-XML seed files (imported by FTL)**, generated from the event's declared registrations — eliminating manual master-data manipulation on the organizer's side. The organizer imports these files, runs the tournament with minimal manual correction (only genuinely new fencers are typed in on the day of the event), and afterward results are scraped back to the ranklist from FTL's dedicated result URL. Because the seeded names round-trip byte-identically on scrape-back, master-data resolution among registered fencers is expected to reach **≥99 %** without manual review. This is a committed target design under active rollout — see §5.2 below for mechanics and phase status and [ADR-080](adr/080-clean-roster-ftl-seeding.md) for the seeding decision.

### 5.1 Architecture Decision Log

Architecture decisions are catalogued in **Appendix C § Architecture Decisions**. ADR files live at [`doc/adr/`](adr/).

### 5.2 Event Registration & Clean-Roster Seeding (in progress — Phases 1–2 and organizer delivery done; export partial; scrape-back wiring pending)

**Purpose.** Raise the **domestic auto-resolution rate** — the share of scraped domestic (PPW/MPW/GP) result rows that resolve to the correct `tbl_fencer` row **without manual review** — from ~90 % toward ~99 %, by having fencers self-declare an authoritative birth year before the event and seeding the organizer's Fencing Time (FTL) software with canonical names that round-trip byte-identically on scrape-back.

**Root cause addressed.** Birth-year data in `tbl_fencer` is unreliable (two people may share a name with different BY). BY is today *estimated backwards* from the scraped bracket (`bool_birth_year_estimated = TRUE`), and that estimation drives the manual-review load.

**In scope.** Domestic PPW/MPW/GP self-registration; a bilingual (PL/EN) public form + public entry list; generation of FTL FIE-XML seed files from every declared registration; on-demand delivery to the organizer.
**Out of scope.** International events (PEW/MEW/MSW); a card-payment gateway (payment is display-only bank transfer); tracking whether the transfer completes (checked in person by the organizer at the venue, before the competition starts — not a software gate, corrected 2026-07-04); automated migration off competit.pl; any write to `tbl_fencer` / results / ranking from the form.

**Actors.** Fencer (self-registers), Admin (configures the event, triggers/oversees delivery, reviews quarantined conflicts), Organizer (receives the seed, runs FTL, verifies payment in person at the venue), System (deadline cron, Telegram command).

**Definitions.**
- **Registration** — one fencer's declared entry to one event: identity + weapon/category selections, held in the ephemeral `tbl_registration`. No payment-status field — see Out of scope.
- **Canonical name** — SURNAME in **UPPERCASE**, given name in **Title case** (e.g. `KOWALSKI Jan`); the required form of every name in the seed, the entry list, and the ranklist.
- **`(N)` marker** — the age-category digit (0–4) appended to the given name in the seed so it survives scrape-back.
- **Mix-all pool** — the per-weapon `ELIMINACJE` competition (all genders/categories fence pools together); seeding only, not ranked.
- **DE bracket** — a per weapon × gender × category (single or predicted-combined) direct-elimination competition; the source of ranked places.
- **Seed** — the set of FIE-XML files (one mix-all + one per DE bracket) generated for an event.

**Invariants (testable).**
- The registration subsystem performs **no** write to `tbl_fencer`, results, or ranking; it writes only `tbl_registration` and generates seed files. The declared BY is consumed *at ingestion*, replacing estimation.
- A **confirmed** birth year (`bool_birth_year_estimated = FALSE`) is never overwritten by a self-service registration.
- Every declared registration enters the seed and the entry list — there is no payment gate; payment completion is a venue-level, in-person check, not tracked by this system.
- Every name emitted (seed, entry list, ranklist) is in **canonical** form.

**Success criteria.** Among **registered** fencers, ≥ 99 % of scraped result rows auto-resolve without manual review (exact-name match to the registration record); the overall domestic auto-resolution rate rises toward ~99 % as registration adoption increases.

Design detail: ADR-078 (GDPR), ADR-079 (registration/identity, read-only invariant + Model B identity + impersonation bounding), ADR-080 (seeding). New `tbl_event` fields: `url_entry_list`, `txt_organizer_email`, `ts_ftl_sent`, `num_entry_fee_2w`, `num_entry_fee_3w`, `bool_use_spws_registration` (`txt_organizer_email` and `ts_ftl_sent` retired, not dropped, on 2026-10-24 — ADR-080 amendment). New table `tbl_registration` (ephemeral, RLS-gated). UI mockups: `doc/mockups/registration_*.html`. FRs: FR-120–FR-131 (RTM).

**Status (2026-07-13).** Phase 1 (DB schema) and Phase 2 (public registration UI) are **done**: the standalone shareable page `frontend/register.html` renders `<spws-registration>`/`<spws-entry-list>` (identity → exact-match routing → RODO consent → payment; D8 mobile-first, D10 expiry-gated both client- and server-side) and the admin `EventManager`/`CalendarView` integration (FR-130). Phase 3 (FTL seed export) remains **partial**: pure logic + mix-all DB orchestration are done and the mix-all-only bundle is the first delivery release; per-bracket DE seed files remain deferred until a validated reference format exists. Phase 4 (`send_seed_to_organizer`, e-mail delivery to the organizer) was withdrawn on 2026-09-25 as never commissioned and **removed from the tree on 2026-10-24** (ADR-080 amendment; FR-131 removed): the workflow, the sender, the stamp function and the admin button are gone, and tests NOMAIL.01–07 fail if an outbound e-mail path returns. The organizer downloads the seed files from the capability-link page (FR-136); the system sends no e-mail. Phase 5 scrape-back registration wiring is not started.

## 6. Implementation Phasing & Solution Approach

Development phases POC, MVP, and Go-to-PROD are preserved in the archived [development history](archive/legacy-2026-07/development_history.md). Present behavior is documented in the [developer handbook](handbook/index.html); completed rebuild plans are historical evidence, not implementation authority.

<!-- §6 historical detail moved to archive/legacy-2026-07/development_history.md. -->

## 7. Future Enhancements

- **National Team Builder:** An algorithmic tool that suggests legal 4-person team lineups optimizing for total points while strictly adhering to the EVF age-balance rules (requiring specific ratios of Cat 2 and Cat 4 fencers).

- **API Caching:** Implement stale-while-revalidate caching on PostgREST API calls. Historical rankings rarely change, so caching reduces Supabase free-tier load and ensures instant UI loads.

- **Historical Snapshots:** At end-of-season, save a static JSON snapshot of the final rankings, preserving history immutably before the new season begins.

## 8. Detailed Scoring Mathematics

> **Scoring method:** Originally developed by **British Veterans Fencing (BVF)** and adopted by the **European Veterans Fencing (EVF)** ranking system. The same method is used by the Polish Veterans Fencing Association (SPWS) for domestic and international rankings.
> These formulas are faithfully reproduced by the scoring engine (`fn_calc_tournament_scores`). Each tournament type is scored by the engine assigned to it for the season (§8.1.4): EVF classic (§8.1.1–§8.1.3) or, from SPWS-2026-2027, the SPWS joined-bracket engine (§8.1.5).

### 8.1 Per-Tournament Score Components

Under **EVF classic** (`EVF_CLASSIC_V1_2025_2026`), a fencer's total points at a single tournament are the sum of three independent components:

$$\text{Total} = \text{PlacePoints} + \text{DE\_Bonus} + \text{PodiumBonus}$$

#### 8.1.1 Place Points (Log Formula)

$$\text{PlacePoints} = MP - (MP - 1) \times \frac{\log(place)}{\log(N)}$$

| Symbol | Meaning | Default |
|--------|---------|---------|
| $MP$ | Maximum points (awarded to 1st place) | 50 |
| $place$ | Fencer's final placement (1-based) | — |
| $N$ | Total number of participants in the tournament | — |

**Edge cases:**
- If $N = 1$: the single fencer receives $MP = 50$ points (special case bypassing the formula).
- If $place > N$: the fencer receives no points (empty string / excluded).

> **Note:** The spec previously contained a typographical error with a double-log: $\log(\log(place))$. The correct formula from the Excel uses a single $\log(place)$.

#### 8.1.2 DE (Direct Elimination) Round Bonus

The number of DE rounds a fencer survived is computed as:

$$\text{DE\_rounds} = \lfloor \log_2(N) \rfloor - \lceil \log_2(place) \rceil + c$$

Where the correction factor $c$:
- $c = 0$ if $N$ is an exact power of 2 (i.e., $N \in \{1, 2, 4, 8, 16, 32, 64, 128, 256\}$)
- $c = 1$ otherwise

The bonus per DE round won is a **fixed value of 10 points**, matching the SPWS Excel scoring parameter `Bonus za rundę = 10`:

$$\text{DE\_Bonus} = \text{DE\_rounds} \times 10$$

#### 8.1.3 Podium Bonus

Only the top 3 finishers receive a podium bonus. The bonus is **not** a fixed number of
points: it scales with the size of the field, so that a podium in a large competition is
worth more than the same podium in a small one.

$$\text{PodiumBonus} = c \times 3 \times \sqrt[3]{N}$$

| Place | $c$ | Podium Bonus |
|-------|-----|-------------|
| 1st   | 3   | $9 \times \sqrt[3]{N}$ |
| 2nd   | 2   | $6 \times \sqrt[3]{N}$ |
| 3rd   | 1   | $3 \times \sqrt[3]{N}$ |
| 4th+  | 0   | 0 |

The multipliers $c$ are the configurable parameters `int_podium_gold`, `int_podium_silver`
and `int_podium_bronze` (§8.6.1); the $3 \times \sqrt[3]{N}$ term is fixed in the engine.

> **Source:** the EVF scoring spreadsheet `points-calculation-vn2.xlsx` published alongside
> *EVF Ranking System v6* (2023-09-25) computes the bonus as `=3*N^(1/3)` and multiplies it
> by 3, 2 and 1 for the first three places. The implementation matches it exactly —
> see `supabase/migrations/20250305000002_jsonb_ranking_rules.sql:107`.

#### 8.1.4 Engine per Tournament Type

The engine is assigned per tournament type and season (`tbl_scoring_type_config.id_scoring_engine`; NULL means the season's engine) and is governed by the scoring lock like every other scoring field. SPWS-2026-2027: the season default, PPW and MPW → `SPWS_EVF_JOINED_V1_2026_2027`; PPS, MPS, PEW, MEW, MSW and PSW → `EVF_CLASSIC_V1_2025_2026`. Earlier seasons are EVF classic throughout. A released strategy is immutable; a formula change is a new engine version. [ADR-103](adr/103-spws-place-medal-engine-per-type.md), [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md).

#### 8.1.5 SPWS Joined-Bracket Engine (2026/2027)

`SPWS_EVF_JOINED_V1_2026_2027` scores by the size $N$ of the whole bracket, fenced as one listing, and by whether two or more categories fenced in it (a joined bracket):

| Bracket | Points before the multiplier | Method |
|---------|------------------------------|--------|
| $N \le 3$ (a meeting) | $N - place + 1$ | `TABLE` |
| one category, $N \ge 4$; or any bracket, $N \ge 16$ | EVF classic (§8.1.1–§8.1.3) on the place and $N$ | `EVF_CLASSIC` |
| joined, $4 \le N \le 15$ | $\text{EVF} + \text{premium}(d)$, then capped | `EVF_JOINED` |

$d$ is the fencer's category minus the youngest category of the bracket, in category steps (an absent category in between counts). $\text{premium}(d) = \max(\text{EVF} \times (1 + 0.05\,d),\ \text{EVF} + d) - \text{EVF}$, which is 0 for the youngest category. The cap: nobody scores more than the fencer directly ahead, of any category, minus 1 point — $\text{capped}(p) = \min(\text{raw}(p), \text{capped}(p-1) - 1)$ from first place down, on unrounded values, over the `EVF_JOINED` rows (`fn_score_joined_bracket`). The meeting up to 3, the premium up to 15, 5% per step and the 1-point cap are engine constants, not settings; only the type multiplier (§8.4) applies on top of the capped value.

Each category tournament of a listing stores the listing's category order, one digit per place (`tbl_tournament.txt_joined_order`, 0 = V0 … 4 = V4), and the writer scores the whole bracket from it. Every component is stored rounded to two decimals — the EVF parts, `num_joined_premium`, `num_cap_reduction` (a positive amount) and `int_category_steps` $d$ — with −1 where the method does not use it, together with the method; the final score is rounded once, $\text{ROUND}(\text{capped} \times multiplier, 2)$. How categories are joined into brackets is the scoring table's § 2; every bracket is scored as fenced, and a mismatch with § 2 is reported, never refused (FR-145).

### 8.2 Tournament Multipliers

Tournament types and their multipliers are defined in §8.4 Tournament Type Taxonomy.

### 8.3 Ranking Aggregation Rules

There are **two distinct ranking sheets** with different aggregation logic:

#### 8.3.1 PPW Ranking (Domestic Ranking — "Ranking" sheet)

Considers up to 6 domestic tournament slots: PPW1–PPW5 + MPW.

A season typically has **5 PPW rounds** and **1 MPW** (National Championship). The aggregation uses a configurable "best-of" rule (see §9.3):

$$\text{PPW\_Total} = \text{best } K \text{ of PPW1…PPW5} + \text{MPW (if MPW ≥ worst-included PPW, else replaced by next-best PPW)}$$

Where $K$ = `int_ppw_best_count` from `tbl_scoring_config` (default 4).

**Drop logic (configurable):** The system selects the best $K$ PPW scores. It then checks whether the MPW score exceeds the lowest of those $K$ selected PPW scores. If yes, MPW is added to the total. If no, the MPW is dropped and the $(K+1)$-th best PPW is used instead — effectively best $(K+1)$ of all PPW rounds.

**Example:**
- PPW scores: 89, 102, 76, 55, 92 → best 4 = 102, 92, 89, 76 (drop 55)
- MPW: 36 → 36 < 76 (worst included PPW) → MPW dropped, take 5th PPW (55) instead
- Total = 102 + 92 + 89 + 76 + 55 = **414**

Alternatively, if MPW were 80:
- 80 ≥ 76 → MPW included
- Total = 102 + 92 + 89 + 76 + 80 = **439**

#### 8.3.2 Kadra Ranking (National Team Selection — "Kadra" sheet)

Combines domestic and international results:

$$\text{Kadra\_Total} = \text{PPW\_Total} + \text{best } J \text{ of (PEW + MEW + MSW [+ PSW]) scores}$$

Where $J$ is defined in `json_ranking_rules` (default 3; see §8.6.6) and the international pool contains all results of types PEW, MEW, MSW, and — when applicable — PSW.

**International pool:** Results from PEW, MEW, MSW, and PSW are pooled together. The system selects the best $J$ scores from the combined pool, ranked by `num_final_score` descending. Because each tournament type's multiplier is already embedded in `num_final_score` at calculation time (MEW × 2.0, MSW × 2.0, PSW × 2.0, PEW × 1.0), a single high MEW or MSW score naturally ranks above lower PEW scores — no separate conditional-drop algorithm is needed.

**MEW frequency:** The European Veterans Championship (MEW) occurs every **odd-numbered** year. In even years, no MEW result exists — only PEW (and MSW/PSW if applicable) contribute to the pool.

**Example (MEW and PEW results both available):**
- PEW scores (after × 1.0 multiplier): 95, 88, 72
- MEW score (after × 2.0 multiplier): 144
- Combined pool, sorted: 144, 95, 88, 72
- Best 3 selected: 144 + 95 + 88 = **327**

**Example (PEW results only, no MEW/MSW/PSW):**
- Best 3 PEW: 95 + 88 + 72 = **255**

> **Legacy behavior (SPWS-2023-2024):** When `json_ranking_rules` is `NULL`, the system uses the original separate-bucket algorithm: best $J$ PEW scores + conditional MEW drop (MEW is dropped and replaced by the $(J+1)$-th PEW if MEW < worst included PEW). This path is preserved for historical seasons and not used for SPWS-2024-2025 onwards. See §8.6.6.

### 8.4 Tournament Type Taxonomy

The Excel reveals a structured tournament classification not fully documented previously. Multipliers apply to the **total** tournament score — the sum of the engine's components (§8.1). All multipliers are configurable via `tbl_scoring_config` — PPW and PEW default to 1.0 but are stored as explicit columns to allow future adjustment without code changes.

| Code | Full Name | Type | Multiplier | Config Column | Count per Season |
|------|-----------|------|-----------|---------------|-----------------|
| PPW1–PPW5 | Puchar Polski Weteranów (rounds I–V) | Domestic Cup | **1.0** | `num_ppw_multiplier` | 5 (typical) |
| MPW | Mistrzostwa Polski Weteranów | National Championship | **1.2** | `num_mpw_multiplier` | 1 |
| PEW1–PEW12 | International EVF circuit events | International | **1.0** | `num_pew_multiplier` | variable, up to ~12 |
| MEW | Mistrzostwa Europy Weteranów (European Veterans Championship) | International | **2.0** | `num_mew_multiplier` | 0 or 1 (odd years only) |
| MSW | Mistrzostwa Świata Weteranów (FIE Veterans World Championships) | International | **2.0** | `num_msw_multiplier` | 1 (yearly, Oct/Nov) |
| PSW | Puchar Świata Weteranów (FIE Veterans World Cup) | International | **2.0** | `num_psw_multiplier` | variable — not yet held; future |
| PPS / MPS | Puchar / Mistrzostwa Polski Seniorów (PZSz senior field, from 2026/2027) | Domestic senior | **1.0** | `num_pps_multiplier` / `num_mps_multiplier` | variable / 1 |

> MSW and PSW are included in the international ranking pool via `json_ranking_rules` (§8.6.6); see [ADR-008](adr/008-psw-msw-international-pool.md) for rationale.

> **Note:** Earlier Excel sheets used "PP" as a tab name for some PPW rounds — this was merely a naming inconsistency in the spreadsheet. PP and PPW are the same tournament type. The system uses only **PPW** as the canonical code.

> **MSW vs PSW:** MSW (Mistrzostwa Świata — World Championships) is a single annual FIE event held Oct/Nov. PSW (Puchar Świata — World Cup) is a FIE circuit series that had not yet occurred as of the 2025-26 season. Both types are in `enum_tournament_type` and both use multiplier 2.0. PSW results are included in the international ranking pool via `json_ranking_rules` the moment they are added to that season's config file (§8.6.6).

### 8.5 Additional Implementation Requirements (from Excel analysis)

1. **Minimum-participant threshold (international only):** When a PEW/MEW/MSW/PSW tournament has fewer than the configured minimum number of participants (default: 5), its results are imported but flagged with `enum_import_status = 'REJECTED'` and a reason text. Rejected tournaments are excluded from ranking views. PPW/MPW domestic tournaments have a configurable minimum (default: 1 via `int_min_participants_ppw`).

2. **Cross-category participation and point carryover:** A fencer's age category (home category) is determined by the **season end year**: `age = EXTRACT(YEAR FROM tbl_season.dt_end) - int_birth_year`. When a fencer ages into a new category (e.g., V2 → V3), their home category is fixed for the entire season. Results from tournaments whose `enum_age_category` differs from the fencer's home category are marked `txt_cross_cat = 'k1'` in `tbl_result`. **Cross-category results count toward the fencer's home category ranking**, not the tournament's category. This means a V3 fencer who competed in V2 tournaments earlier in the season (or before category update) has those V2 results appear in the V3 ranking. The ranking function `fn_ranking_ppw` uses `fn_age_category(birth_year, season_end_year)` to compute each fencer's home category. Fencers with NULL birth year fall back to the tournament's `enum_age_category`. The `enum_fencer_age_category` column on `tbl_result` records the fencer's home category for auditing.

3. **Tournament-type-based intake rules:** Result intake behavior differs by tournament type:
   - **PPW/MPW (domestic):** All results **always** enter the ranklist. If a scraped fencer name is not found in the master data (`tbl_fencer`), the system auto-creates a new fencer record with: (i) name parsed from the scraped result, (ii) birth year estimated from the tournament's age category using the youngest boundary (e.g., V2 in 2024 → birth year 1974), (iii) `bool_birth_year_estimated = TRUE` flag so admin can verify later. Points are always awarded. PENDING matches (50–94% confidence) are provisionally linked to the best match candidate and scored immediately; admin can correct the link later.
   - **PEW/MEW (international):** Only results for fencers **already in the master data** are imported. Confident matches (≥95%) and PENDING matches (50–94%, provisionally linked) are imported and scored. Completely unmatched fencers (<50% confidence) are **skipped entirely** — their results are not inserted into `tbl_result`. This ensures non-Polish international fencers do not pollute the domestic ranking.
   - **Birth-year estimation:** youngest-boundary computation per age category — see canonical table at §9.1.1a.

4. **Fencer name format:** Names in the Excel follow `SURNAME FirstName` format (e.g., "ATANASSOW Aleksander"). The identity resolution system must handle this format consistently.

5. **Duplicate name disambiguation:** The SPWS master data contains fencers who share the same surname and first name but are different people (e.g., KRAWCZYK Paweł born 1954 vs 1989; MŁYNEK Janusz born 1951 vs 1984). When a scraped name matches multiple fencers with the same score, the tournament's `enum_age_category` is used as a tiebreaker:
   - The system checks each tied candidate's `int_birth_year` against the category's age range (`birth_year_matches_category(birth_year, category, season_end_year)`).
   - **Age ranges:** See §9.1.1a for V0–V4 bracket definitions.
   - If **exactly one** candidate's birth year falls within the range → that fencer is selected (disambiguated).
   - If **zero or multiple** candidates fit (or birth years are NULL) → match is forced to `PENDING` for admin review, regardless of name-match confidence score.
   - This mechanism is applied transparently by `find_best_match()` when `age_category` and `season_end_year` parameters are provided.

6. **Reprocessing after Master Table updates:** When a new fencer is added to the Master Fencer Table (or a name alias is corrected), the system must support re-importing / reprocessing previously ingested tournament data so that the newly recognized fencer's results are linked and their ranking recalculated.

7. **Domestic-participation requirement:** A fencer must have at least one scored domestic result (PPW or MPW) with `total_score > 0` to appear in any ranking view. Fencers who only participated in international tournaments (PEW/MEW/MSW/PSW) are excluded from both `fn_ranking_ppw` and `fn_ranking_kadra` output. Their results remain in `tbl_result` for audit purposes.

### 8.6 Scoring Configuration: What, Why, and How

Every number in the scoring formulas (§8.1–§8.3) that isn't derived from live data (`int_place`, `int_participant_count`) is a **tunable parameter** stored in `tbl_scoring_config`. This section documents what each parameter controls, why configuration matters, and how the hybrid table + JSON workflow enables rapid calibration during POC.

#### 8.6.1 Parameter Inventory

| # | DB Column | Controls | Default | Formula Reference |
|---|-----------|----------|---------|-------------------|
| 1 | `int_mp_value` | Ceiling of the place-points formula ($MP$) | 50 | $MP - (MP-1) \times \frac{\log(place)}{\log(N)}$ (§8.1.1) |
| 2 | `int_podium_gold` | 1st-place multiplier of the podium bonus | 3 | $3 \times 3\sqrt[3]{N}$ (§8.1.3) |
| 3 | `int_podium_silver` | 2nd-place multiplier of the podium bonus | 2 | $2 \times 3\sqrt[3]{N}$ (§8.1.3) |
| 4 | `int_podium_bronze` | 3rd-place multiplier of the podium bonus | 1 | $1 \times 3\sqrt[3]{N}$ (§8.1.3) |
| 5 | `num_ppw_multiplier` | Domestic cup score multiplier | 1.0 | Total × 1.0 (§8.2) |
| 6 | `int_ppw_best_count` | How many of ~5 PPW rounds count ($K$) | 4 | best $K$ of PPW1–PPW5 (§8.3.1) |
| 7 | `int_ppw_total_rounds` | Expected PPW events in season | 5 | Validation / UI hint |
| 8 | `num_mpw_multiplier` | National championship score multiplier | 1.2 | Total × 1.2 (§8.2) |
| 9 | `bool_mpw_droppable` | Can MPW be replaced by next-best PPW? | TRUE | Conditional drop logic (§8.3.1) |
| 10 | `num_pew_multiplier` | International EVF circuit score multiplier | 1.0 | Total × 1.0 (§8.2) |
| 11 | `int_pew_best_count` | How many international PEW rounds count ($J$) | 3 | best $J$ of PEW scores (§8.3.2) |
| 12 | `num_mew_multiplier` | European championship score multiplier | 2.0 | Total × 2.0 (§8.2) |
| 13 | `bool_mew_droppable` | Can MEW be replaced by next-best PEW? | TRUE | Conditional drop logic (§8.3.2) |
| 14 | `num_msw_multiplier` | World Championships score multiplier | 2.0 | Total × 2.0 (§8.2) |
| 15 | `num_psw_multiplier` | World Cup score multiplier | 2.0 | Total × 2.0 (§8.2) — PSW (§8.4) |
| 16 | `int_min_participants_evf` | Minimum $N$ for PEW/MEW/MSW to count | 1 (EVF ranks every category; ADR-066 amendment 2026-10-02) | Eligibility filter (§8.5) |
| 17 | `int_min_participants_ppw` | Minimum $N$ for PPW/MPW to count | 1 | Eligibility filter (§8.5) |
| 18 | `json_ranking_rules` | JSONB per-season bucket rules | NULL | NULL = legacy K/J logic; populated = JSONB-driven pool logic. See §8.6.6. |
| 19 | `json_extra` | Overflow JSONB for future parameters | `{}` | Phase 3 Kadra tier thresholds, etc. Distinct from `json_ranking_rules`. |

**Complexity note:** The individual parameters are simple numbers and booleans. The complexity arises from three factors:
1. **Per-season versioning** — Season 2024-25 might use $K=4$, while 2025-26 switches to $K=3$.
2. **Parameter interaction** — Changing `int_mp_value` from 50→100 doubles place points without affecting DE bonus, shifting the ratio of place-to-bonus contribution.
3. **Calibration against the spreadsheet** — During POC, output must match the existing Excel row-by-row. Fast iteration is essential: change a value → re-run scoring → compare → repeat.

#### 8.6.2 Hybrid Configuration Approach (Table + JSON Export/Import)

The system uses a **hybrid** approach: production truth lives in `tbl_scoring_config` (typed columns, FK to season, RLS-protected), while local editing is enabled via `fn_export_scoring_config` / `fn_import_scoring_config` SQL functions that convert the row to/from JSON.

> For the full rationale (why not pure JSON, why not pure DB table), see [ADR-001](adr/001-hybrid-scoring-config.md).

#### 8.6.3 Export/Import SQL Functions

> **Implementation:** `fn_export_scoring_config(p_id_season)` returns the full config as JSONB. `fn_import_scoring_config(p_config)` validates and upserts with partial update support (missing JSON keys preserve existing DB values via COALESCE). See `supabase/migrations/` for the authoritative SQL.

#### 8.6.4 Python Calibration Helpers

> **Implementation:** `python/calibration/calibrate_config.py` (export/import via Supabase RPC) and `python/calibration/calibrate_compare.py` (row-by-row comparison against reference Excel). See those files for the authoritative code.

#### 8.6.5 Calibration Workflow (POC)

The typical calibration loop during Phase 1 development:

```
1. Export current config:
   python calibrate_config.py export --season 1

2. Edit scoring_config.json in VS Code
   (e.g., change mp_value from 50 to 60)

3. Import updated config:
   python calibrate_config.py import

4. Re-score a tournament:
   -- via Supabase SQL editor or Admin UI
   SELECT fn_calc_tournament_scores(<tournament_id>);

5. Compare against Excel:
   python calibrate_compare.py --season 1 --excel reference/SZPADA-2-2024-2025.xlsx

6. If mismatches → adjust config and repeat from step 2
   If all match → config is calibrated ✅
```

> **Tip:** Most parameters are independent. If PlacePoints are off, tweak `int_mp_value`. If podium bonuses are off, tweak `int_podium_gold/silver/bronze`. The DE bonus is a fixed 10 pts per round — it is not configurable. The only interplay is in the aggregation rules (best-of, drop logic) which affect ranking totals, not individual tournament scores.

#### 8.6.6 Per-Season Ranking Rules (`json_ranking_rules`)

Starting from SPWS-2024-2025, the **structural logic** of how tournament results are grouped and counted in the ranking is expressed as a JSONB value in `tbl_scoring_config.json_ranking_rules`.

When `json_ranking_rules` is `NULL` (as for SPWS-2023-2024), the system falls back to the legacy hardcoded K/J logic described in §8.3.1–§8.3.2. All seasons from SPWS-2024-2025 onwards carry an explicit JSONB value.

##### Format

```json
{
  "domestic": [
    {"types": ["PPW"], "best": 4},
    {"types": ["MPW"], "always": true}
  ],
  "international": [
    {"types": ["PPW"], "best": 4},
    {"types": ["MPW"], "always": true},
    {"types": ["PEW", "MEW", "MSW"], "best": 3}
  ]
}
```

The top-level keys `"domestic"` and `"international"` correspond to `fn_ranking_ppw` and `fn_ranking_kadra` respectively. Each value is an ordered array of **buckets** — groups of tournament types with a selection rule.

**Bucket fields:**

| Field | Type | Required | Meaning |
|-------|------|----------|---------|
| `types` | string array | yes | Tournament type codes from `enum_tournament_type` — e.g. `["PPW"]`, `["PEW","MEW","MSW"]` |
| `best` | integer | one of `best`/`always` | Take the top N results (by `num_final_score` DESC) from this bucket per fencer |
| `always` | boolean | one of `best`/`always` | Include **all** results of these types regardless of score — equivalent to `best = ∞` |

**Ranking entry (`entry_types`, SPWS-2026-2027 onwards):** an optional top-level array of tournament types, `["PPW", "MPW"]` for 2026/2027. When present, `fn_ranking_full` admits a fencer only with a result of one of those types in the ranking's window — the ranked season, plus the previous season when rolling — in any weapon; an admitted fencer scores from every bucket as usual. When absent, nobody is gated. [ADR-103](adr/103-spws-place-medal-engine-per-type.md) §6.

Each fencer's ranking total = sum of selected scores across all buckets. Multipliers are already embedded in `num_final_score` at tournament-score-calculation time — they do not appear in the bucket rules. When multiple tournament types are listed in the same bucket (e.g. `["PEW","MEW","MSW"]`), results from all listed types compete together and the top N are selected from the combined pool.

##### Where Rules Are Stored on Disk

Each season that uses JSONB rules has a dedicated config file co-located with its tournament data:

```
supabase/data/
  2023_24/
      v2_m_epee.sql          ← no season_config.sql → json_ranking_rules = NULL (legacy)
  2024_25/
      season_config.sql      ← sets json_ranking_rules for SPWS-2024-2025
      v2_m_epee.sql
  2025_26/
      season_config.sql      ← sets json_ranking_rules for SPWS-2025-2026
      v2_m_epee.sql
```

These files are loaded automatically via the `data/**/*.sql` glob in `supabase/config.toml` every time `supabase db reset` runs. Alphabetically, `season_config.sql` loads before `v2_m_epee.sql` (`s` < `v`), ensuring the config is set before tournament data is inserted.

##### How to Change Counting Rules

**Option A — Change rules before a database reset (typical for local dev):**

1. Open `supabase/data/{season_folder}/season_config.sql`.
2. Edit the `json_ranking_rules` JSONB value. For example, to reduce the international pool to best 2:
   ```sql
   {"types": ["PEW", "MEW", "MSW"], "best": 2}
   ```
3. Run `supabase db reset` — the new rules apply immediately to all ranking queries.
4. Commit `season_config.sql` — the change is version-controlled alongside the season's tournament data.

**Option B — Change rules on a live/running database (no reset):**

Execute in the Supabase SQL editor or via `fn_import_scoring_config`:

```sql
UPDATE tbl_scoring_config
SET json_ranking_rules = '{
  "domestic": [
    {"types": ["PPW"], "best": 4},
    {"types": ["MPW"], "always": true}
  ],
  "international": [
    {"types": ["PPW"], "best": 4},
    {"types": ["MPW"], "always": true},
    {"types": ["PEW", "MEW", "MSW"], "best": 3}
  ]
}'::JSONB
WHERE id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2025-2026');
```

Then **also update the disk file** (`season_config.sql`) to keep it in sync for the next reset.

**Option C — Add a new tournament type to the international pool (e.g. PSW):**

No schema migration required — add the type code to the `types` array in `season_config.sql`:

```sql
{"types": ["PEW", "MEW", "MSW", "PSW"], "best": 3}
```

This takes effect the next time `supabase db reset` runs (or immediately via Option B). PSW results that were already scored will be included automatically — the pool query reads `num_final_score` from whichever types are listed in `types`.

**Option D — Change the number of best results to count:**

Edit the `"best"` value in the relevant bucket. For example, to count best 4 from the international pool instead of 3:
```json
{"types": ["PEW", "MEW", "MSW"], "best": 4}
```

**Option E — Make a tournament type always count (no drop):**

Replace `"best"` with `"always": true`:
```json
{"types": ["MPW"], "always": true}
```

##### Notes on Historical Seasons

`json_ranking_rules` is a regular column — there is no automatic lock preventing edits to historical seasons. By convention:
- Historical seasons (e.g. SPWS-2023-2024) have `json_ranking_rules = NULL`, relying on the legacy code path.
- No `season_config.sql` file is created for historical seasons unless rules need to change.
- Any rule change to a completed historical season retroactively changes the published ranking — this must be deliberate and communicated to stakeholders.

##### How Ranking Functions Consume Rules

At query time, `fn_ranking_ppw` and `fn_ranking_kadra` read `json_ranking_rules` from `tbl_scoring_config` for the requested season. A dual code path handles both legacy (`NULL`) and JSONB-driven seasons. No redeployment is required when rules change.

> For the full rationale, dual code path details, and consequences, see [ADR-006](adr/006-jsonb-ranking-rules.md).

##### Season Code Path Summary

| Season | `json_ranking_rules` | Code Path | Notes |
|--------|---------------------|-----------|-------|
| SPWS-2023-2024 | `NULL` | Legacy (K/J/droppable) | Historical season; no `season_config.sql` |
| SPWS-2024-2025+ | JSONB value | JSONB bucket selection | `season_config.sql` sets rules per season |

## 9. Database Schema Design

The schema must store enough raw data to compute **both** the PPW Ranking and the Kadra Ranking from a single set of tables, using SQL Views for each ranking perspective.

### 9.0 Full Database Overview

> ⚠ ADR-050 (Phase 6) drops `tbl_match_candidate`; provenance moves to `tbl_result.{txt_scraped_name, num_match_confidence, enum_match_method}`. The ER diagrams in §9.0 and §9.2 still depict the pre-rebuild table.

```mermaid
erDiagram
    tbl_season ||--|| tbl_scoring_config : "has config"
    tbl_season ||--o{ tbl_event : "contains"
    tbl_organizer ||--o{ tbl_event : "organizes"
    tbl_event ||--o{ tbl_tournament : "groups"
    tbl_tournament ||--o{ tbl_result : "contains"
    tbl_fencer ||--o{ tbl_result : "has results"
    tbl_result ||--o{ tbl_match_candidate : "scraped names"
    tbl_fencer ||--o{ tbl_match_candidate : "candidate match"

    tbl_season {
        SERIAL id_season PK
        TEXT txt_code UK
        DATE dt_start
        DATE dt_end
    }
    tbl_scoring_config {
        SERIAL id_config PK
        INT id_season FK
        INT int_mp_value
        INT int_ppw_best_count
        INT int_pew_best_count
        NUMERIC num_ppw_multiplier
        NUMERIC num_mpw_multiplier
        NUMERIC num_pew_multiplier
        NUMERIC num_mew_multiplier
        NUMERIC num_msw_multiplier
        NUMERIC num_psw_multiplier
        BOOLEAN bool_mpw_droppable
        BOOLEAN bool_mew_droppable
        JSONB json_ranking_rules "NULL=legacy, non-NULL=JSONB buckets"
    }
    tbl_organizer {
        SERIAL id_organizer PK
        TEXT txt_code UK
        TEXT txt_name
    }
    tbl_event {
        SERIAL id_event PK
        INT id_season FK
        INT id_organizer FK
        TEXT txt_code UK
        TEXT txt_name
        TEXT txt_location
        DATE dt_start
        DATE dt_end
        enum_event_status enum_status
        TEXT txt_country "e.g. France, Poland (M8)"
        TEXT txt_venue_address "Full venue address (M8)"
        TEXT url_invitation "Link to invitation PDF/page (M8)"
        NUMERIC num_entry_fee "Entry fee amount (M8)"
    }
    tbl_tournament {
        SERIAL id_tournament PK
        INT id_event FK
        TEXT txt_code UK
        TEXT txt_name
        enum_tournament_type enum_type "PPW MPW PEW MEW MSW PSW"
        NUMERIC num_multiplier "Denormalized cache from scoring config"
        enum_weapon_type enum_weapon
        enum_gender_type enum_gender
        enum_age_category enum_age_category
        INT int_participant_count
        DATE dt_tournament
        TEXT url_results
        enum_import_status enum_import_status
        TEXT txt_import_status_reason
    }
    tbl_fencer {
        SERIAL id_fencer PK
        TEXT txt_surname
        TEXT txt_first_name
        SMALLINT int_birth_year
        BOOLEAN bool_birth_year_estimated
        JSONB json_name_aliases
    }
    tbl_result {
        SERIAL id_result PK
        INT id_fencer FK "NULLABLE — NULL before identity resolution"
        INT id_tournament FK
        INT int_place
        TEXT txt_scraped_name "Original scraped name"
        enum_age_category enum_fencer_age_category
        TEXT txt_cross_cat "Cross-category marker"
        NUMERIC num_place_pts
        NUMERIC num_de_bonus
        NUMERIC num_podium_bonus
        NUMERIC num_final_score
        TIMESTAMPTZ ts_points_calc
    }
    tbl_match_candidate {
        SERIAL id_match PK
        INT id_result FK
        INT id_fencer FK
        TEXT txt_scraped_name
        NUMERIC num_confidence
        enum_match_status enum_status
        TEXT txt_admin_note
    }
    tbl_audit_log {
        SERIAL id_log PK
        TEXT txt_table_name
        INT id_row
        TEXT txt_action
        JSONB jsonb_old_values
        JSONB jsonb_new_values
        TIMESTAMPTZ ts_created
    }
```

### 9.1 Naming Convention

#### Artefact prefixes

All database artefacts carry a **prefix** that identifies their type at a glance:

| Prefix | Artefact type | Example |
|--------|--------------|---------|
| `tbl_` | Table | `tbl_fencer` |
| `vw_`  | View | `vw_score` |
| `idx_` | Index | `idx_result_fencer` |
| `fn_`  | Function | `fn_calc_place_points` |
| `trg_` | Trigger | `trg_result_updated` |

Table names are **singular** (the row represents one entity).

#### Column prefixes

Every column name carries a **type prefix** so the data type is immediately visible in queries, API payloads, and code:

| Prefix | Data type | Examples |
|--------|-----------|---------|
| `id_`  | Primary key / foreign key (integer) | `id_fencer`, `id_tournament` |
| `txt_` | Text / varchar | `txt_surname`, `txt_code` |
| `int_` | Integer | `int_place`, `int_participant_count` |
| `num_` | Numeric / decimal | `num_multiplier`, `num_place_pts` |
| `dt_`  | Date | `dt_start`, `dt_tournament` |
| `ts_`  | Timestamp with time zone | `ts_created`, `ts_updated` |
| `url_` | URL (stored as text, semantic prefix) | `url_results` |
| `bool_`| Boolean | `bool_active` |
| `enum_`| Enum value | `enum_type`, `enum_weapon` |
| `json_`| JSONB (structured data) | `json_name_aliases`, `json_extra` |
| `jsonb_`| JSONB (audit/diff payloads) | `jsonb_old_values`, `jsonb_new_values` |

Column names use `snake_case` after the prefix. The `id_` prefix is used for **both** the table's own PK (`id_fencer` in `tbl_fencer`) and for foreign keys referencing it (`id_fencer` in `tbl_result`), making join columns immediately obvious.

#### 9.1.1 Enum Type Definitions

All enum columns use PostgreSQL `CREATE TYPE` enums for type safety:

- **Tournament classification:** `enum_weapon_type` (EPEE, FOIL, SABRE), `enum_gender_type` (M, F), `enum_tournament_type` (PPW, MPW, PEW, MEW, MSW, PSW), `enum_age_category` (V0, V1, V2, V3, V4)
- **Lifecycle statuses:** `enum_event_status` (PLANNED, SCHEDULED, CHANGED, IN_PROGRESS, COMPLETED, CANCELLED), `enum_import_status` (PLANNED, PENDING, IMPORTED, SCORED, REJECTED), `enum_match_status` (PENDING, AUTO_MATCHED, APPROVED, NEW_FENCER, DISMISSED, UNMATCHED)

> **Implementation:** See `supabase/migrations/` for the CREATE TYPE statements.

#### 9.1.1a Age Category Brackets (Canonical)

Age category is computed relative to the **season end year** `Y` (`EXTRACT(YEAR FROM tbl_season.dt_end)`). A fencer enters a category if they turn the minimum age during that year. The single SQL implementation is `fn_age_category(birth_year, season_end_year)` (see ADR-010).

| Category | Age Range | Birth-Year Range (season end year `Y`) | Estimated Birth Year (youngest boundary) |
|----------|-----------|----------------------------------------|------------------------------------------|
| **V0** | 30–39 | `Y−39` … `Y−30` | `Y−30` |
| **V1** | 40–49 | `Y−49` … `Y−40` | `Y−40` |
| **V2** | 50–59 | `Y−59` … `Y−50` | `Y−50` |
| **V3** | 60–69 | `Y−69` … `Y−60` | `Y−60` |
| **V4** | 70+ | ≤ `Y−70` | `Y−70` |

> The "Estimated Birth Year" column is used by the auto-create flow (§8.5 #3) when a domestic PPW/MPW result has no master-data match — birth year is estimated from the youngest boundary so the fencer remains eligible across the season.

This canonical table is referenced from §8.5 #3 (intake rules) and §9.1.3 (tournament code convention).

#### 9.1.2 Event Code Convention

Events use the pattern `<TYPE><N>-<LOCATION>-<YEAR>`:

| Component | Description | Examples |
|-----------|-------------|---------|
| `<TYPE>` | Tournament type prefix (PPW, PEW, MEW, MSW) | `PPW1`, `MEW`, `PEW3` |
| `<N>` | Round number (omitted for one-off championships) | `1`–`5` for PPW, `1`–`12` for PEW |
| `<LOCATION>` | City name (uppercase, no diacritics) | `KRAKOW`, `THIONVILLE` |
| `<YEAR>` | Calendar year of the event | `2025` |

**Examples:** `PPW1-KRAKOW-2025`, `MEW-THIONVILLE-2025`, `PEW3-TAUBERBISCHOFSHEIM-2025`

#### 9.1.3 Tournament Code Convention

Tournaments use the pattern `<TYPE><N>-<AGE_CAT>-<GENDER>-<WEAPON>-<YEAR>`:

| Component | Description | Examples |
|-----------|-------------|---------|
| `<TYPE><N>` | Same as event code | `PPW1`, `MPW`, `PEW3` |
| `<AGE_CAT>` | Age category enum value | `V0`, `V1`, `V2`, `V3`, `V4` |
| `<GENDER>` | Gender code | `M`, `F` |
| `<WEAPON>` | Weapon type (uppercase) | `EPEE`, `FOIL`, `SABRE` |
| `<YEAR>` | Calendar year | `2025` |

**Examples:** `PPW1-V2-M-EPEE-2025`, `MPW-V1-F-SABRE-2025`, `MEW-V3-M-FOIL-2025`

> **Note:** `enum_age_category` values (V0–V4) correspond to age brackets defined canonically in §9.1.1a. The `enum_age_category` columns on `tbl_tournament` and `tbl_result` use this enum type.

### 9.2 Core Tables

```mermaid
erDiagram
    tbl_fencer {
        SERIAL id_fencer PK "Master Fencer Table"
        TEXT txt_surname "NOT NULL"
        TEXT txt_first_name "NOT NULL"
        SMALLINT int_birth_year "Birth year — sufficient for age-category assignment (age = season_end_year - birth_year)"
        BOOLEAN bool_birth_year_estimated "DEFAULT FALSE — TRUE when birth year was estimated from tournament age category (youngest boundary)"
        TEXT txt_club
        TEXT txt_nationality "DEFAULT 'PL'"
        JSONB json_name_aliases "Alternative spellings/transliterations for identity matching"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_organizer {
        SERIAL id_organizer PK
        TEXT txt_code UK "SPWS, EVF, FIE, PZSz"
        TEXT txt_name "Full organization name"
        TIMESTAMPTZ ts_created
    }

    tbl_event {
        SERIAL id_event PK
        TEXT txt_code UK "Season-scoped, e.g. PPW1-KRAKOW-2025, MEW-THIONVILLE-2025"
        TEXT txt_name "e.g. European Fencing Championships Veterans 2023"
        INT id_season FK "→ tbl_season"
        INT id_organizer FK "→ tbl_organizer"
        TEXT txt_location "e.g. Thionville, France"
        TEXT txt_country "e.g. France, Poland (MVP)"
        TEXT txt_venue_address "Full venue address (MVP)"
        TEXT url_invitation "Link to invitation PDF/page (MVP)"
        NUMERIC num_entry_fee "Entry fee amount (MVP)"
        DATE dt_start "First day of the event"
        DATE dt_end "Last day of the event"
        TEXT url_event "Link to event page"
        enum_event_status enum_status "PLANNED, SCHEDULED, CHANGED, IN_PROGRESS, COMPLETED, CANCELLED"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_tournament {
        SERIAL id_tournament PK
        INT id_event FK "→ tbl_event"
        TEXT txt_code UK "Season-scoped, e.g. PPW1-V2-M-EPEE-2025"
        TEXT txt_name "e.g. I Puchar Polski Weteranów"
        enum_tournament_type enum_type "PPW, MPW, PEW, MEW, MSW, PSW"
        NUMERIC num_multiplier "Denormalized from tbl_scoring_config; read-only cache"
        DATE dt_tournament "Specific competition day"
        INT int_participant_count "N for formula"
        enum_weapon_type enum_weapon "EPEE, FOIL, SABRE"
        enum_gender_type enum_gender "M, F"
        enum_age_category enum_age_category "V0, V1, V2, V3, V4"
        TEXT url_results "Link to external results page"
        enum_import_status enum_import_status "PLANNED, PENDING, IMPORTED, SCORED, REJECTED"
        TEXT txt_import_status_reason "e.g. Below minimum participant threshold"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_result {
        SERIAL id_result PK
        INT id_fencer FK "→ tbl_fencer (NULLABLE — NULL before identity resolution)"
        INT id_tournament FK "→ tbl_tournament"
        INT int_place "NOT NULL"
        TEXT txt_scraped_name "Original name from scraper"
        enum_age_category enum_fencer_age_category "Fencer's season category (V0-V4)"
        TEXT txt_cross_cat "k1 if tournament category ≠ fencer category"
        NUMERIC num_place_pts "Place points (log formula)"
        NUMERIC num_de_bonus "DE-round bonus"
        NUMERIC num_podium_bonus "Podium bonus"
        NUMERIC num_final_score "Total × multiplier"
        TIMESTAMPTZ ts_points_calc "When scoring engine ran"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_match_candidate {
        SERIAL id_match PK
        INT id_result FK "→ tbl_result"
        TEXT txt_scraped_name "Raw name from source"
        INT id_fencer FK "→ tbl_fencer (nullable)"
        NUMERIC num_confidence "RapidFuzz similarity score 0-100"
        enum_match_status enum_status "PENDING, AUTO_MATCHED, APPROVED, NEW_FENCER, DISMISSED, UNMATCHED"
        TEXT txt_admin_note "Optional admin note"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_audit_log {
        SERIAL id_log PK
        TEXT txt_table_name "e.g. tbl_result, tbl_fencer"
        INT id_row "PK of affected row"
        TEXT txt_action "INSERT, UPDATE, DELETE"
        JSONB jsonb_old_values "Previous state (NULL for INSERT)"
        JSONB jsonb_new_values "New state (NULL for DELETE)"
        TEXT txt_admin_user "Supabase auth user id"
        TIMESTAMPTZ ts_created
    }

    tbl_fencer ||--o{ tbl_result : "has results"
    tbl_fencer ||--o{ tbl_match_candidate : "candidate match"
    tbl_result ||--o{ tbl_match_candidate : "scraped names"
    tbl_tournament ||--o{ tbl_result : "contains results"
    tbl_season ||--o{ tbl_event : "contains events"
    tbl_organizer ||--o{ tbl_event : "organizes"
    tbl_event ||--o{ tbl_tournament : "groups tournaments"
```

**Audit log trigger (`fn_audit_log`):**

A generic `AFTER UPDATE OR DELETE` trigger function is attached to `tbl_event`, `tbl_tournament`, `tbl_result`, `tbl_fencer`, and `tbl_season`. The PK column name is passed as `TG_ARGV[0]` (e.g., `'id_event'`), and the PK value is extracted dynamically via `to_jsonb(OLD)->>pk_col`. This avoids referencing table-specific columns in the function body (PostgreSQL evaluates all `CASE` branches, so `OLD.id_event` would fail when the trigger fires on `tbl_result`). The `txt_admin_user` is populated from `current_setting('request.jwt.claims')::JSONB->>'sub'`.

**Unique constraints:**
- `UNIQUE(id_fencer, id_tournament)` on `tbl_result` — one result per fencer per tournament.
- `UNIQUE(id_result, txt_scraped_name)` on `tbl_match_candidate` — one match candidate per scraped name per result.

> **Global uniqueness assumption:** The `txt_code` columns on `tbl_event`, `tbl_tournament`, `tbl_organizer`, and `tbl_season` are enforced as **globally unique** (not just per-season). This simplifies lookups and URL routing — a code like `PPW1-V2-M-EPEE-2025` unambiguously identifies one tournament across the entire database. The year suffix in the code convention naturally prevents cross-season collisions.

> **`num_multiplier` cache column:** The `tbl_tournament.num_multiplier` column is a **denormalized read-only cache** populated automatically by a `BEFORE INSERT` trigger (`fn_auto_populate_multiplier`) at tournament creation time (UC9). The trigger resolves the season via the event FK, looks up `tbl_scoring_config`, and applies a `CASE` on `enum_type` to set the appropriate multiplier (`num_ppw_multiplier`, `num_mpw_multiplier`, `num_pew_multiplier`, `num_mew_multiplier`, `num_msw_multiplier`, or `num_psw_multiplier`). The scoring engine does **not** use this column — it always reads the authoritative multiplier from `tbl_scoring_config` via a `CASE` on `enum_type` (see UC5(d) and §9.5.2).

**Stored point columns in `tbl_result`:**

| Column | Description |
|--------|-------------|
| `num_place_pts` | Place points from the log formula: $MP − (MP−1) × \log(place)/\log(N)$ |
| `num_de_bonus` | DE-round bonus: $DE\_rounds × 10$ (fixed 10 pts/round; see §8.1.2) |
| `num_podium_bonus` | Podium bonus: $\{3,2,1\} × bonus\_per\_round$ for gold/silver/bronze (see §8.1.3) |
| `num_final_score` | `(num_place_pts + num_de_bonus + num_podium_bonus) × multiplier` |
| `ts_points_calc` | Timestamp of when points were calculated — the scoring snapshot |

These columns are populated by the **scoring engine** immediately after tournament data is imported (see §9.5). The participant count $N$ used in all formulas is `tbl_tournament.int_participant_count` — accessed via JOIN through the `id_tournament` FK on `tbl_result`, not recounted from result rows.

**Key indexes:**

| Index | Columns | Notes |
|-------|---------|-------|
| `idx_result_fencer` | `tbl_result (id_fencer)` | FK lookup |
| `idx_result_tournament` | `tbl_result (id_tournament)` | FK lookup |
| `idx_result_fencer_tourn` | `tbl_result (id_fencer, id_tournament)` | Backs UNIQUE |
| `idx_tournament_event` | `tbl_tournament (id_event)` | FK lookup |
| `idx_tournament_code` | `tbl_tournament (txt_code)` | Backs UNIQUE |
| `idx_event_code` | `tbl_event (txt_code)` | Backs UNIQUE |
| `idx_event_season` | `tbl_event (id_season)` | Season filtering |
| `idx_event_organizer` | `tbl_event (id_organizer)` | FK lookup |
| `idx_fencer_name` | `tbl_fencer (txt_surname, txt_first_name)` | Name search |
| `idx_organizer_code` | `tbl_organizer (txt_code)` | Backs UNIQUE |
| `idx_match_result` | `tbl_match_candidate (id_result)` | FK lookup |
| `idx_match_fencer` | `tbl_match_candidate (id_fencer)` | FK lookup |
| `idx_match_status` | `tbl_match_candidate (enum_status)` | Filter PENDING for admin queue |
| `idx_audit_table_row` | `tbl_audit_log (txt_table_name, id_row)` | Audit trail lookup |
| `idx_audit_created` | `tbl_audit_log (ts_created)` | Chronological audit queries |
| `excl_season_date_overlap` | `tbl_season USING gist (daterange(dt_start, dt_end, '[]'))` | Exclusion — no two seasons share a day (ADR-031) |
| `idx_scoring_config_season` | `tbl_scoring_config (id_season)` | Backs UNIQUE (one config per season) |
| `idx_season_code` | `tbl_season (txt_code)` | Backs UNIQUE |

The exclusion constraint `excl_season_date_overlap` keeps season dates from overlapping. The active season is not stored: `fn_active_season_id()` derives it from the dates on every read, and `bool_active(tbl_season)` exposes it as `s.bool_active` (ADR-031, amended 2026-10-06).

### 9.2.1 Authentication & Row-Level Security

The system uses **Supabase Auth** (free built-in) with **Row-Level Security (RLS)** policies:

| Role | Access | Details |
|------|--------|---------|
| **anon** (public) | `SELECT` on public tables and ranking views | `tbl_season`, `tbl_scoring_config`, `tbl_fencer`, `tbl_organizer`, `tbl_event`, `tbl_tournament`, `tbl_result`, and ranking views (`vw_score`, `vw_ranking_ppw`, `vw_ranking_kadra`). No access to `tbl_match_candidate` or `tbl_audit_log`. |
| **authenticated** (admin) | Full CRUD on all tables | Season setup, fencer management, match candidate review, result corrections. |
| **service_role** | Full access (bypasses RLS) | Used by GitHub Actions ingestion pipeline. API key stored as GH Actions secret. |

**RLS policy pattern:**

RLS is enabled on all 9 tables. Public (anon) tables get a `FOR SELECT USING (true)` policy. Authenticated admin policies use `FOR ALL` with both `USING` and `WITH CHECK` clauses. The `tbl_match_candidate` and `tbl_audit_log` tables are not publicly readable (admin-only data). Audit log is read-only for admin (writes are via SECURITY DEFINER triggers only).

> **Implementation:** See `supabase/migrations/` for the RLS policy definitions.

> **Design note:** See [ADR-016](adr/016-supabase-auth-totp-mfa.md) for the Supabase Auth + TOTP MFA decision (supersedes [ADR-004](adr/004-single-admin-account.md)). Admin access requires email + password + 6-digit TOTP code. Write functions are REVOKE'd from `anon`/`PUBLIC` and GRANT'd to `authenticated` only. Multiple admins supported — each with independent credentials and MFA enrollment. 59-minute inactivity timeout; no token refresh logic.

### 9.3 Season & Scoring Configuration

```mermaid
erDiagram
    tbl_season {
        SERIAL id_season PK
        TEXT txt_code UK "SPWS 2024-2025"
        DATE dt_start "2024/08/01"
        DATE dt_end "2025/07/15"
        BOOLEAN bool_active "computed on read from the dates, not stored (ADR-031)"
        TIMESTAMPTZ ts_created
    }

    tbl_scoring_config {
        SERIAL id_config PK
        INT id_season FK "→ tbl_season (one config per season, UNIQUE)"
        INT int_mp_value "DEFAULT 50 — max place points"
        INT int_podium_gold "DEFAULT 3 — gold podium multiplier"
        INT int_podium_silver "DEFAULT 2 — silver podium multiplier"
        INT int_podium_bronze "DEFAULT 1 — bronze podium multiplier"
        NUMERIC num_ppw_multiplier "DEFAULT 1.0 — domestic cup multiplier"
        INT int_ppw_best_count "DEFAULT 4 — best K of PPW rounds to sum"
        INT int_ppw_total_rounds "DEFAULT 5 — total PPW rounds in season"
        NUMERIC num_mpw_multiplier "DEFAULT 1.2"
        BOOLEAN bool_mpw_droppable "DEFAULT TRUE — drop MPW if worse than worst included PPW"
        NUMERIC num_pew_multiplier "DEFAULT 1.0 — international circuit multiplier"
        INT int_pew_best_count "DEFAULT 3 — best J of PEW events"
        NUMERIC num_mew_multiplier "DEFAULT 2.0"
        BOOLEAN bool_mew_droppable "DEFAULT TRUE — drop MEW if worse than worst included PEW"
        NUMERIC num_msw_multiplier "DEFAULT 2.0 — world championship multiplier"
        NUMERIC num_psw_multiplier "DEFAULT 2.0 — FIE world cup multiplier"
        INT int_min_participants_evf "DEFAULT 1 — minimum N for PEW/MEW/MSW import"
        INT int_min_participants_ppw "DEFAULT 1 — minimum N for PPW/MPW import"
        JSONB json_ranking_rules "NULL=legacy K/J/droppable, non-NULL=JSONB bucket rules (§8.6.6)"
        JSONB json_extra "Overflow for future parameters"
        TIMESTAMPTZ ts_created
        TIMESTAMPTZ ts_updated
    }

    tbl_season ||--|| tbl_scoring_config : "has config"
```

> **Auto-creation:** When a new `tbl_season` row is inserted, an `AFTER INSERT` trigger (`fn_auto_create_scoring_config`) automatically creates a corresponding `tbl_scoring_config` row with all default values. This ensures every season always has a scoring configuration, preventing orphan seasons without config.

> **Hybrid Configuration (Table + JSON Export/Import):** The database table is the single source of truth; local JSON editing enables rapid calibration. See §8.6.2 for rationale, §8.6.3–§8.6.5 for SQL functions and Python helpers. Use cases: UC18 (export), UC19 (import), UC20 (calibration comparison).

> **Age-category assignment:** Computed via `fn_age_category(birth_year, season_end_year)` — see §9.1.1a for bracket definitions. Example: season SPWS-2024-2025 (`dt_end = 2025-07-15`), fencer born 1975 turns 50 in 2025 → V2. Birth year alone is sufficient — no full birth date needed. Fencers with NULL birth year fall back to the tournament's `enum_age_category` in ranking functions.
>
> **EVF eligibility rules (from EVF Handbook):** To be eligible for EVF Veterans competitions, a fencer must hold the citizenship of the country they represent. If a fencer holds dual citizenship, they may fence for either country but must choose one per season. Additionally, a fencer must have resided in the country they represent for at least 12 months prior to the competition, unless granted an exemption by the EVF Executive Committee. National federations are responsible for verifying passport and residency documentation.

### 9.4 SQL Views (Ranking Aggregation)

The views now **read pre-computed point values** from `tbl_result` rather than deriving them. This makes the SQL simpler and guarantees rankings reflect the officially recorded scores.

**`vw_score`** — denormalised convenience view:
- Joins `tbl_result` with `tbl_tournament`, `tbl_event`, `tbl_season`, and `tbl_fencer`
- Exposes `id_season`, `txt_season_code`, fencer name, tournament name/date, weapon, gender, age category, all four point columns, and `ts_points_calc`
- One row per fencer per tournament — the primary data source for the UI drill-down
- `id_season` enables client-side or server-side filtering by season

**`fn_ranking_ppw`** — PPW Ranking (§8.3.1):
- **Parameters:** `p_weapon`, `p_gender`, `p_category`, `p_season` (defaults to active season), `p_rolling BOOLEAN DEFAULT FALSE` (ADR-018)
- **Category filtering by fencer, not tournament:** Uses `fn_age_category(birth_year, season_end_year)` for cross-category carryover (see §8.5 item 2). NULL birth year falls back to tournament category.
- **Returns:** `(rank, id_fencer, fencer_name, ppw_score, mpw_score, total_score, bool_has_carryover)`
- **Legacy path** (`json_ranking_rules` IS NULL): Best $K$ PPW + conditional MPW drop (§8.3.1)
- **JSONB path** (`json_ranking_rules` non-NULL): Bucket-based selection from `json_ranking_rules->'domestic'` (§8.6.6)
- **Rolling mode** (`p_rolling = TRUE`): Eligible results CTE expanded to UNION previous-season results for positions that are declared but not yet completed in the active season. Position extracted via `fn_event_position(txt_code)`. Category crossing uses current season's end year. `bool_has_carryover = TRUE` when any carried-over scores contributed to the fencer's total.

**`fn_ranking_kadra`** — Kadra Ranking (§8.3.2):
- **Parameters:** same as `fn_ranking_ppw` (including `p_rolling`)
- **Excludes V0:** V0 is a domestic SPWS category with no EVF international equivalent — returns empty for V0.
- **Returns:** `(rank, id_fencer, fencer_name, ppw_total, pew_total, total_score, bool_has_carryover)`
- **Legacy path** (`json_ranking_rules` IS NULL): Calls `fn_ranking_ppw` for domestic totals + best $J$ PEW + conditional MEW drop
- **JSONB path** (`json_ranking_rules` non-NULL): Fully self-contained — processes `json_ranking_rules->'international'` buckets without calling `fn_ranking_ppw`. Domestic-type buckets (PPW/MPW) → `ppw_total`; international-type buckets (PEW/MEW/MSW/PSW) → `pew_total`
- **Rolling mode** (`p_rolling = TRUE`): Same carry-over logic as `fn_ranking_ppw`, applied to both domestic AND international positions (PEW, MEW, MSW).
- Orders by grand total descending

**`fn_fencer_scores_rolling`** — Rolling Drilldown Data (ADR-018):
- **Parameters:** `p_fencer`, `p_weapon`, `p_gender`, `p_category`, `p_season`
- **Returns:** `ScoreRow` columns + `bool_carried_over BOOLEAN` + `txt_source_season_code TEXT`
- Current-season scores: `bool_carried_over = FALSE`
- Previous-season scores where position is declared but not completed: `bool_carried_over = TRUE`, `txt_source_season_code = previous season code`
- Previous-season scores where position has no counterpart in active season: **excluded entirely**
- Same `declared_positions` / `completed_positions` logic as the ranking functions

**`fn_event_position`** — Position Helper (ADR-018):
- **Parameters:** `p_code TEXT`
- **Returns:** `TEXT` — `split_part(p_code, '-', 1)` (e.g., `PP1`, `MPW`, `PEW1`)

> **Implementation note — view parameterization:** Since PostgreSQL views cannot accept parameters, the ranking views will be implemented as **security-definer functions** (e.g., `fn_ranking_ppw(p_weapon, p_gender, p_category)`) that return table types. These are exposed via PostgREST as RPC endpoints and called by the Web Component with the user's filter selections. The `vw_score` view remains a standard view (no parameters needed — the UI filters client-side for drill-down).

**Web Component filter UI:** The ranklist page exposes 4 dropdown filters and a ranking mode toggle:
1. **Season:** Populated from `tbl_season`; defaults to the active season (`bool_active`, computed from the season dates — ADR-031). Placed in the header row.
2. **PPW/Kadra toggle:** Two-way radio switch controlling ranking mode. PPW (default) shows domestic rankings only; Kadra shows combined domestic + international. V0 category disables Kadra (grayed out — no EVF equivalent).
3. **Weapon:** Epee, Foil, Sabre
4. **Gender:** Male, Female
5. **Age Category:** V0–V4 (see §9.1.1a for brackets)

Changing any filter or the toggle triggers a new RPC call to refresh the ranking table.

**ODS Export:** A print button [⎙] on both the main ranking view and the drill-down modal exports the current content as an Open Document Format (.ods) spreadsheet file.

**Ranking modes:**
- **PPW mode:** Calls `fn_ranking_ppw`. Shows domestic tournaments only (PPW + MPW). Columns: Rank, Fencer, Best-K PPW, MPW, Total.
- **Kadra mode:** Calls `fn_ranking_kadra`. Shows domestic + international (PPW + MPW + PEW + MEW). Columns: Rank, Fencer, PPW(K), MPW, PEW(J), MEW, Total.

**Season scope:** For active seasons, tournaments within the season timeframe (dt_start to current date) are counted. For completed past seasons, tournaments within dt_start to dt_end are counted.

**UI Layout — Full-Width Table + Modal Drill-Down with PPW/Kadra Toggle:**

PPW mode (default):
```
┌──────────────────────────────────────────────────────────────────────────────────┐
│  SPWS Ranklist                                   Season: [SPWS-2024-2025 ▾]    │
├──────────────────────────────────────────────────────────────────────────────────┤
│  [PPW ●│Kadra]  Weapon: [EPEE ▾]  Gender: [Male ▾]  Category: [V2 (50+) ▾]   │
├──────────────────────────────────────────────────────────────────────────────────┤
│  Rank │ Fencer              │ Best-4 PPW │ MPW    │ Total                 [⎙]  │
│ ──────┼─────────────────────┼────────────┼────────┼───────                     │
│    1  │ ATANASSOW Aleksander│       375  │  +45   │   420                      │
│    2  │ DUDEK Jarosław      │       375  │   —    │   375                      │
│    3  │ BAZAK Piotr         │       280  │   —    │   280                      │
├──────────────────────────────────────────────────────────────────────────────────┤
│  3 fencers │ PPW Ranking │ Male Epee V2 │ Updated: 2025-03-01                  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

Kadra mode:
```
┌──────────────────────────────────────────────────────────────────────────────────┐
│  SPWS Ranklist                                   Season: [SPWS-2024-2025 ▾]    │
├──────────────────────────────────────────────────────────────────────────────────┤
│  [PPW│Kadra ●]  Weapon: [EPEE ▾]  Gender: [Male ▾]  Category: [V2 (50+) ▾]   │
├──────────────────────────────────────────────────────────────────────────────────┤
│  Rank │ Fencer              │ PPW(4) │ MPW  │ PEW(3) │ MEW  │ Total      [⎙]  │
│ ──────┼─────────────────────┼────────┼──────┼────────┼──────┼───────           │
│    1  │ ATANASSOW Aleksander│   375  │ +45  │   310  │ +180 │   910           │
│    2  │ DUDEK Jarosław      │   375  │  —   │   220  │  —   │   595           │
│    3  │ BAZAK Piotr         │   280  │  —   │    —   │  —   │   280           │
├──────────────────────────────────────────────────────────────────────────────────┤
│  3 fencers │ Kadra Ranking │ Male Epee V2 │ Updated: 2025-03-01                │
└──────────────────────────────────────────────────────────────────────────────────┘
```

- **Row highlight** when drill-down modal is open for that fencer
- **Footer** shows fencer count, active filter/mode summary, and last-updated timestamp from `ts_points_calc`
- **Empty state** when filter combination has no results

**Drill-Down Modal — PPW mode (on fencer row click):**

```
  ┌─── Drill-Down ─────────────────────────────────────────────────────────────┐
  │  ATANASSOW Aleksander                                  [PPW ●│Kadra] [✕]  │
  │  Rank #1 │ V2 (born 1969, age 56) │ PPW Total: 420 pts              [⎙]  │
  │                                                                            │
  │  Score Breakdown                                                           │
  │  ┌─────────────────────────────────────────────┐                           │
  │  │ 120 ██████████████████████████ ★ PPW1       │                           │
  │  │ 105 ██████████████████████   ★ PPW2         │                           │
  │  │ 100 █████████████████████    ★ PPW4         │                           │
  │  │  95 ████████████████████     ★ PPW3         │                           │
  │  │  60 █████████████              PPW5         │                           │
  │  │  45 █████████              ✓ MPW1           │                           │
  │  └─────────────────────────────────────────────┘                           │
  │  ★ Best-4 PPW: 420  │  ✓ MPW: 45 (included)  │  Total: 420               │
  │                                                                            │
  │  Tournaments                                                               │
  │  ┌──────────┬────────────┬────────┬─────┬──────┬──────┬────────┐           │
  │  │ Code 🔗  │ Location   │ Date   │ Plc │ Part │ ×    │ Score  │           │
  │  │ VW-PPW1  │ Warszawa   │ 24.Sep │  1  │  32  │ 1.0  │ 120 ★  │          │
  │  │ VW-PPW2  │ Kraków     │ 24.Oct │  2  │  28  │ 1.0  │ 105 ★  │          │
  │  │ VW-PPW4  │ Wrocław    │ 25.Jan │  1  │  30  │ 1.0  │ 100 ★  │          │
  │  │ VW-PPW3  │ Gdańsk     │ 24.Nov │  3  │  35  │ 1.0  │  95 ★  │          │
  │  │ VW-PPW5  │ Poznań     │ 25.Mar │  5  │  25  │ 1.0  │  60    │          │
  │  │ VW-MPW1  │ Budapest   │ 25.Feb │  2  │  40  │ 1.2  │  45 ✓  │          │
  │  └──────────┴────────────┴────────┴─────┴──────┴──────┴────────┘           │
  └────────────────────────────────────────────────────────────────────────────┘
```

**Drill-Down Modal — Kadra mode:**

```
  ┌─── Drill-Down ─────────────────────────────────────────────────────────────┐
  │  ATANASSOW Aleksander                                  [PPW│Kadra ●] [✕]  │
  │  Rank #1 │ V2 (born 1969, age 56) │ Kadra Total: 910 pts            [⎙]  │
  │                                                                            │
  │  Score Breakdown                                                           │
  │  ┌─────────────────────────────────────────────────────────────────────┐   │
  │  │  Domestic (PPW + MPW)              International (PEW + MEW)        │   │
  │  │  120 ██████████████████ ★ PPW1     180 █████████████████████████ ✓  │   │
  │  │  105 ████████████████   ★ PPW2     120 ██████████████████ ★ PEW1   │   │
  │  │  100 ███████████████    ★ PPW4     100 ████████████████   ★ PEW2   │   │
  │  │   95 ██████████████     ★ PPW3      90 █████████████      ★ PEW3   │   │
  │  │   60 █████████            PPW5      65 █████████            PEW4   │   │
  │  │   45 ███████            ✓ MPW1                                      │   │
  │  │                                                                     │   │
  │  │  ★ Best-4 PPW: 420       ★ Best-3 PEW: 310                         │   │
  │  │  ✓ MPW: 45 (included)    ✓ MEW: 180 (×2.0, included)               │   │
  │  │  Domestic: 420+45 = 465  │  International: 310+180 = 490            │   │
  │  │                          Grand Total: 910                           │   │
  │  └─────────────────────────────────────────────────────────────────────┘   │
  │                                                                            │
  │  Domestic Tournaments                                                      │
  │  ┌──────────┬────────────┬────────┬─────┬──────┬──────┬──────────────────┐ │
  │  │ Code 🔗  │ Location   │ Date   │ Plc │ Part │ ×    │ Score            │ │
  │  │ VW-PPW1  │ Warszawa   │ 24.Sep │  1  │  32  │ 1.0  │ 120  ★           │ │
  │  │ VW-PPW2  │ Kraków     │ 24.Oct │  2  │  28  │ 1.0  │ 105  ★           │ │
  │  │ VW-PPW4  │ Wrocław    │ 25.Jan │  1  │  30  │ 1.0  │ 100  ★           │ │
  │  │ VW-PPW3  │ Gdańsk     │ 24.Nov │  3  │  35  │ 1.0  │  95  ★           │ │
  │  │ VW-PPW5  │ Poznań     │ 25.Mar │  5  │  25  │ 1.0  │  60              │ │
  │  │ VW-MPW1  │ Budapest   │ 25.Feb │  2  │  40  │ 1.2  │  45  ✓           │ │
  │  └──────────┴────────────┴────────┴─────┴──────┴──────┴──────────────────┘ │
  │                                                                            │
  │  International Tournaments (EVF)                                           │
  │  ┌──────────┬────────────┬────────┬─────┬──────┬──────┬──────────────────┐ │
  │  │ Code 🔗  │ Location   │ Date   │ Plc │ Part │ ×    │ Score            │ │
  │  │ EVF-PEW1 │ Keszthely  │ 24.Oct │  5  │  48  │ 1.0  │ 120  ★           │ │
  │  │ EVF-PEW2 │ Porec      │ 25.Jan │  8  │  52  │ 1.0  │ 100  ★           │ │
  │  │ EVF-PEW3 │ Vichy      │ 25.Mar │ 12  │  60  │ 1.0  │  90  ★           │ │
  │  │ EVF-PEW4 │ Plovdiv    │ 25.Apr │ 15  │  55  │ 1.0  │  65              │ │
  │  │ EVF-MEW1 │ Krems      │ 25.May │  3  │  45  │ 2.0  │ 180  ✓           │ │
  │  └──────────┴────────────┴────────┴─────┴──────┴──────┴──────────────────┘ │
  └────────────────────────────────────────────────────────────────────────────┘
```

- **PPW/Kadra toggle** in both main view and drill-down modal, synced
- **Tournament code** is a clickable link to `url_results` (external FTL/Engarde/4Fence page); plain text if no URL
- **Location** from `tbl_event.txt_location`
- **★** marks scores counted in best-K; **✓** marks MPW/MEW included; unmarked = not counted
- **Bar chart** shows score distribution; single column in PPW mode, side-by-side in Kadra mode
- **Fencer metadata** in header: rank, age category, birth year, computed age, total (adapts to mode)
- **[⎙] ODS export** in both main view and drill-down modal

### 9.5 Scoring Workflow — Calculate Once, Store Forever

Points are computed **once** at import time by `fn_calc_tournament_scores` and persisted in `tbl_result` (`num_place_pts`, `num_de_bonus`, `num_podium_bonus`, `num_final_score`). The import pipeline has two explicit steps:

- **Step 1 — Import raw results:** Scrape/upload place data into `tbl_result` (point columns remain NULL).
- **Step 2 — Run scoring engine:** `fn_calc_tournament_scores` reads formula inputs, computes all four point columns, and sets `ts_points_calc = NOW()`.

> **Rule:** `num_final_score IS NULL` means the result has been imported but not yet scored. The ranking views exclude such rows (`WHERE num_final_score IS NOT NULL`).

> For the full rationale (historical integrity, audit trail, explicit recalculation), see [ADR-002](adr/002-calculate-once-store-forever.md).

### 9.5.1 Ingestion Pipeline Error Handling (GitHub Actions)

The GitHub Actions pipeline must be robust against transient and permanent failures:

| Concern | Strategy |
|---------|----------|
| **Transient network errors** | Retry up to 3 times with exponential backoff (2s, 8s, 32s). |
| **Source unavailable** | Log error, skip the source, continue with remaining platforms. Mark affected tournaments as `PENDING` (not `REJECTED`). |
| **Partial scrape** | If a tournament page is reachable but data is incomplete (e.g., missing fencer names), abort that tournament's import and log a structured error. Do not import partial data. |
| **Identity resolution failures** | Unmatched names create `tbl_match_candidate` rows with `enum_status = 'PENDING'`. The pipeline continues — unmatched results await admin review. |
| **Duplicate detection** | Before inserting, check `UNIQUE(id_fencer, id_tournament)` on `tbl_result`. On conflict, skip (idempotent re-runs). |
| **Alerting** | On any pipeline failure or when new `PENDING` match candidates are created, send a notification via Telegram Bot API. |
| **Run summary** | Each pipeline run produces a structured JSON summary: tournaments processed, results imported, matches pending, errors encountered. Stored as a GitHub Actions artifact. |
| **Idempotency** | The entire pipeline is safe to re-run. Re-importing an already-imported tournament skips existing results and only processes new/changed data. |

### 9.5.2 Scoring Engine Function

`fn_calc_tournament_scores(p_tournament_id)` resolves the engine of the tournament's type (§8.1.4), dispatches each result through `fn_score_by_engine` and stores every component (`num_place_pts`, `num_de_bonus`, `num_podium_bonus`, `num_field_pts`, `num_below_pts`, `num_medal_bonus`; −1 where unused), `enum_score_method` and `num_final_score`, then sets `enum_import_status = 'SCORED'`. It holds no formula of its own.

> **Implementation:** See `supabase/migrations/` for the authoritative SQL. Key implementation notes:
> - Uses `LN()` (natural log) — any logarithmic base works because the ratio `log(place)/log(N)` is base-independent.
> - `N` is read from `tbl_tournament.int_participant_count`, not recounted from result rows.
> - Multiplier and engine resolved per type from `tbl_scoring_type_config` via `fn_resolve_scoring_params` (not the denormalized `tbl_tournament.num_multiplier` cache column); a joined bracket is scored from the category order stored on its tournament (§8.1.5).
> - `ROUND(value, 2)` requires `::NUMERIC` cast since `LN()`, `POWER()`, `CEIL()`, `FLOOR()` return `double precision`.
> - Minimum-participant validation is an import-time concern, not a scoring-engine concern.

### 9.6 Design Rationale — Identity by FK, not by Name

The database replaces the legacy Excel XLOOKUP (name-string matching) with an **`id_fencer` foreign key** in `tbl_result` pointing to `tbl_fencer`. A fuzzy matching pipeline (RapidFuzz) resolves scraped names to fencer IDs at import time.

> For the full rationale, alternatives considered, and consequences, see [ADR-003](adr/003-identity-by-fk-not-name.md).

### 9.7 Event & Tournament Lifecycle

Events and tournaments follow a defined lifecycle tracked by `enum_status` / `enum_import_status`:

**Event lifecycle** (`tbl_event.enum_status`):

Enforced by `fn_validate_event_transition()` — a `BEFORE UPDATE OF enum_status` trigger on `tbl_event`. Invalid transitions raise an exception.

```mermaid
stateDiagram-v2
    [*] --> PLANNED
    PLANNED --> SCHEDULED
    PLANNED --> IN_PROGRESS : auto (ingestion)
    PLANNED --> CANCELLED
    SCHEDULED --> CHANGED
    SCHEDULED --> IN_PROGRESS
    SCHEDULED --> CANCELLED
    CHANGED --> SCHEDULED
    CHANGED --> IN_PROGRESS
    CHANGED --> CANCELLED
    IN_PROGRESS --> COMPLETED
    IN_PROGRESS --> PLANNED : rollback
    IN_PROGRESS --> CANCELLED
    COMPLETED --> IN_PROGRESS : rollback
    COMPLETED --> PLANNED : full rollback
    CANCELLED --> [*]
```

> **Admin UI rule:** Status changes are only available for future events (`dt_start >= today`). Past events have their status locked in the UI; the DB trigger remains the authoritative validator for all transitions.

| Status | Meaning |
|--------|---------|
| `PLANNED` | Event is expected for the season but dates/location not yet confirmed |
| `SCHEDULED` | Date and location confirmed; tournaments defined |
| `CHANGED` | Date or location has changed after scheduling; returns to `SCHEDULED` once the update is recorded |
| `IN_PROGRESS` | Event is currently happening (multi-day events) |
| `COMPLETED` | Event finished; all tournaments within are either COMPLETED or CANCELLED |
| `CANCELLED` | Event will not take place; reachable from any pre-completion state |

**Tournament lifecycle** (`tbl_tournament.enum_import_status`):

```
PLANNED → PENDING → IMPORTED → SCORED → REJECTED
```

| Status | Meaning |
|--------|---------|
| `PLANNED` | Tournament is registered but tournament date has not yet arrived |
| `PENDING` | Tournament date is today or has passed; results not yet available or import not yet started |
| `IMPORTED` | Raw results scraped/uploaded; `num_final_score` is still NULL |
| `SCORED` | Scoring engine has computed all point columns |
| `REJECTED` | Import rejected (e.g., participant count below configured minimum); `txt_import_status_reason` explains why |

> **Transitions:** A tournament's `enum_import_status` can move backwards (e.g., SCORED → IMPORTED) when an admin triggers a re-score after correcting data. The `ts_points_calc` timestamp always reflects the most recent scoring run. An event's `CHANGED` status is a transient flag — once the admin records the new date/location, the event returns to `SCHEDULED`. This status may be removed in a future iteration if a simpler audit-based approach suffices.

### 9.8 SuperFive Pool Results

> Phase 3 backlog — proposed `tbl_pool_result` schema and `vw_ranking_superfive` view live at [doc/backlog/superfive-phase-3.md](backlog/superfive-phase-3.md).

### 9.9 Database Migration & Seed Data Strategy

**Migration tool:** Supabase CLI migrations (`supabase migration new`, `supabase db push`). All schema changes are version-controlled SQL files in a `supabase/migrations/` directory within the repository.

**Migration workflow:**

| Step | Action |
|------|--------|
| 1 | Developer creates migration: `supabase migration new <name>` |
| 2 | Write SQL DDL in generated file |
| 3 | Test locally: `supabase db reset` (drops + replays all migrations + seeds) |
| 4 | Apply to remote: `supabase db push` |

**Seed data — file layout and load order:**

`supabase/config.toml` controls loading via `[db.seed] sql_paths`. Every `supabase db reset` loads these files in order:

| # | File / Glob | Content |
|---|-------------|---------|
| 1 | `supabase/seed.sql` | Bootstrap: seasons (`tbl_season`), organizers (`tbl_organizer`). Scoring config auto-created by trigger. |
| 2 | `supabase/seed_tbl_fencer.sql` | SPWS master fencer list — 270 members, birth year only. Includes name aliases for identity resolution. |
| 3 | `supabase/data/**/*.sql` | Season data — one file per age category per season (auto-discovered by glob, loaded alphabetically). |

**Season data file layout:**

```
supabase/data/
  2024_25/
    v2_m_epee.sql          ← Season 2024-25, Male Epee V2
    v0_m_epee.sql          ← added as each category is scraped
    ...                    ← 30 files total when complete
  2025_26/
    v2_m_epee.sql
    ...
  2023_24/                 ← historical seasons added over time
    ...
```

File naming: `{age_cat}_{gender}_{weapon}.sql` (e.g. `v2_m_epee.sql`, `v1_f_sabre.sql`).
Season folder naming: `{start_year}_{end_year_short}` (e.g. `2024_25`).

Each file contains: `UPDATE tbl_season` (season-level adjustments), then `INSERT` blocks for `tbl_event`, `tbl_tournament`, `tbl_result`, and `SELECT fn_calc_tournament_scores(...)` calls for that category.

**Generating season data files:**

Use `python/tools/generate_season_seed.py` — one invocation per age category:

```bash
python python/tools/generate_season_seed.py \
    --xlsx reference/SZPADA-2-2024-2025.xlsx \
    --season SPWS-2024-2025 \
    --weapon EPEE \
    --gender M \
    --age-cat V2
# → writes supabase/data/2024_25/v2_m_epee.sql
```

The script reads the Excel workbook, fuzzy-matches scraped names against `tbl_fencer`, and generates idempotent SQL. Output path is derived from the CLI arguments.

**Scale:** 30 age categories × N seasons → 30 files per season folder, all auto-loaded by `db reset`. No config changes required when adding new files.

> **Rollback policy:** Each migration file must be paired with a reverse migration comment block documenting the rollback SQL. For POC, `supabase db reset` is the primary rollback mechanism.

## 10. Non-Functional Requirements

| Category | Requirement | Target |
|----------|-------------|--------|
| **Performance** | Ranklist API response time | < 500ms (P95) for PostgREST queries on Supabase free tier |
| **Performance** | Scoring engine execution | < 2s per tournament (up to 256 participants) |
| **Availability** | Supabase uptime | 99.9% (Supabase SLA for free tier is best-effort; acceptable for POC) |
| **Storage** | Database size | < 100MB for 5 seasons of data (well within Supabase 500MB free tier) |
| **Scalability** | Concurrent users | Up to 50 simultaneous ranklist viewers (sufficient for SPWS community) |
| **Security** | API access | RLS enforced; `anon` role has read-only access to views only |
| **Security** | Admin credentials | Supabase Auth; service_role key stored as GitHub Actions secret |
| **Compatibility** | Web Component | Works in Chrome, Firefox, Safari, Edge (last 2 major versions) |
| **Compatibility** | Responsive design | Ranklist table readable on mobile (≥ 375px width) |
| **Observability** | Pipeline monitoring | GitHub Actions run logs + Telegram alerts on failure |
| **Maintainability** | Migration strategy | All schema changes via Supabase CLI migrations, version-controlled |
| **Data integrity** | Backup | Supabase daily automated backups (free tier: 7-day retention) |

## 11. Internationalisation

### 11.1 Overview

The Web Component UI supports two display languages: **English (EN)** — the default — and **Polish (PL)**. A visible `[EN][PL]` pill toggle is rendered in every modal header and in the main application header. The language selection is global and reactive: switching locale immediately re-renders all visible strings without a page reload.

Export files (ODS spreadsheets) always use English column headers regardless of the active UI locale. They are data-format labels consumed by external tools, not UI text.

### 11.2 Architecture

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Locale store | Svelte 5 module-level `$state` in `locale.svelte.ts` | Zero extra dependencies; reactive by default in Svelte 5 template expressions |
| Translation source | Two flat JSON files (`en.json`, `pl.json`) | Plain-text files are hand-editable by a non-developer terminology owner |
| Translation function | `t(key, vars?)` | Signature intentionally mirrors i18next — call sites are portable if the store is replaced |
| Toggle component | `LangToggle.svelte` (reusable) | Placed once in the app header and once in every modal header |
| Date localisation | `toLocaleString(locale, { month: 'short' })` | Month abbreviations switch automatically (e.g., "Sep" → "wrz") |

> For key decisions, tradeoffs, and migration path rationale, see [ADR-005](adr/005-svelte-state-i18n.md).

### 11.3 Locale Key Inventory (46 keys)

Keys are grouped by the component that uses them. All keys exist in both `en.json` and `pl.json`.

| Group | Keys |
|-------|------|
| FilterBar | `weapon`, `gender`, `category`, `ranking`, `epee`, `foil`, `sabre`, `men`, `women`, `kadra_title`, `kadra_disabled_title` |
| App | `season_active`, `export_to_ods` |
| RanklistTable | `col_fencer`, `col_best4_ppw`, `col_mpw`, `col_ppw_total`, `col_pew_total`, `col_total`, `no_results` |
| DrilldownModal subheader | `rank`, `born`, `age`, `ppw_total_label`, `kadra_total_label`, `pts` |
| DrilldownModal body | `loading`, `no_tournament_results`, `points_breakdown`, `domestic_ppw_mpw`, `international_evf` |
| DrilldownModal breakdown | `domestic_summary`, `international_summary` *(interpolated: `{J}`)*, `international_summary_legacy`, `grand_total` |
| DrilldownModal tables | `domestic_tournaments`, `international_tournaments_evf`, `col_tournament`, `col_date`, `col_type`, `col_place`, `col_mult`, `col_points` |
| Legends | `legend_ppw`, `legend_mpw`, `legend_pew`, `legend_mew`, `legend_msw` |
| Footer | `footer_n`, `footer_mult` |

### 11.4 Future Migration Path

If the project outgrows the current approach, the migration path is:

1. Install `i18next` + `i18next-resources-to-backend` (or equivalent).
2. Replace `locale.svelte.ts` with a thin adapter that wraps `i18next.t`.
3. The existing `en.json` / `pl.json` files are already valid i18next resource files.
4. All `t(key, vars?)` call sites require no changes.

---

## Appendix A — Glossary

| Abbreviation | Full Name | Description |
|-------------|-----------|-------------|
| **SPWS** | Stowarzyszenie Polskich Weteranów Szermierki | Polish Veterans Fencing Association — the organisation operating this ranking system |
| **EVF** | European Veterans Fencing | The European governing body for veterans (age 30+) fencing competitions |
| **FIE** | Fédération Internationale d'Escrime | International Fencing Federation — the global governing body |
| **PZSz** | Polski Związek Szermierczy | Polish Fencing Association — the national federation |
| **PPW** | Puchar Polski Weteranów | Polish Veterans Cup — domestic circuit with ~5 rounds per season |
| **MPW** | Mistrzostwa Polski Weteranów | Polish Veterans Championship — single national championship per season |
| **PEW** | International EVF circuit events | European veterans fencing circuit — up to ~12 events per season |
| **MEW** | Mistrzostwa Europy Weteranów | European Veterans Championship — held in odd-numbered years |
| **MSW** | Mistrzostwa Świata Weteranów | World Veterans Championship — held yearly in Oct/Nov (Phase 2+) |
| **DE** | Direct Elimination | The knockout bracket phase of a fencing tournament |
| **V0–V4** | Veteran age categories | V0 (30–39), V1 (40–49), V2 (50–59), V3 (60–69), V4 (70+) — see §9.1.1a |
| **Kadra** | National Team Selection Ranking | Combined domestic + international ranking used for team nomination |
| **POC** | Proof of Concept | Phase 1 deliverable — Male Epee V2 only |
| **MVP** | Minimum Viable Product | Phase 2 deliverable — all 30 sub-rankings |
| **RLS** | Row-Level Security | PostgreSQL/Supabase access control mechanism |
| **PostgREST** | — | Auto-generated REST API from PostgreSQL schema (built into Supabase) |

## Appendix B — SuperFive Pool Results (Phase 3)

Moved to [doc/backlog/superfive-phase-3.md](backlog/superfive-phase-3.md) in Phase 0.5 (2026-05-01).

## Appendix C — Architecture Decision Registry

The full Requirements Traceability Matrix (functional + non-functional requirements with source / tests / coverage status) is externalized to [doc/requirements-traceability-matrix.md](requirements-traceability-matrix.md). This appendix retains the ADR registry only.

<!-- FR + NFR tables and Coverage Summary moved to doc/requirements-traceability-matrix.md in Phase 0.5 (2026-05-01). -->

### Architecture Decisions

| ADR | Title | Source Section |
|-----|-------|---------------|
| [ADR-001](adr/001-hybrid-scoring-config.md) | Hybrid Scoring Configuration | §8.6.2 |
| [ADR-002](adr/002-calculate-once-store-forever.md) | Calculate Once, Store Forever | §9.5 |
| [ADR-003](adr/003-identity-by-fk-not-name.md) | Identity by FK, not by Name | §9.6 |
| [ADR-004](adr/004-single-admin-account.md) | ~~Single Admin Account for POC~~ (Superseded by ADR-016) | §9.2.1 |
| [ADR-016](adr/016-supabase-auth-totp-mfa.md) | Supabase Auth + TOTP MFA for Admin Access | §9.2.1 |
| [ADR-005](adr/005-svelte-state-i18n.md) | Svelte 5 $state for i18n | §11.2 |
| [ADR-006](adr/006-jsonb-ranking-rules.md) | JSONB Bucket-Based Ranking Rules | §8.6.6 |
| [ADR-007](adr/007-shadow-dom-deferred.md) | Shadow DOM (Implemented M8). **Amended by ADR-090** (2026-09-05): the anticipated WordPress embed is built, and the element gains a `view`/`chrome` interface. | §6 Phase 2, ADR-090 |
| [ADR-008](adr/008-psw-msw-international-pool.md) | PSW and MSW in International Pool | §8.2 |
| [ADR-009](adr/009-cert-prod-runtime-toggle.md) | CERT/PROD Runtime Toggle (Single Site). **Amended by ADR-090** (2026-09-05): GitHub Pages is no longer the only publication target, and a surface opens on the environment it holds credentials for rather than always starting at CERT. The `dualEnv` flag and the toggle's meaning are unchanged. **Superseded in part by ADR-109** (2026-10-03): the runtime toggle goes. github.io is CERT, under a yellow TEST ribbon, and weteraniszermierki.pl is PROD; the single Pages site and the build-time credential injection stand. | §2.2, ADR-090, ADR-109 |
| [ADR-010](adr/010-age-category-by-birth-year.md) | Age Category by Birth Year (Cross-Category Carryover) | §8.5(2) |
| [ADR-011](adr/011-artifact-release-pipeline.md) | Three-Tier Artifact Release Pipeline with Schema Fingerprinting. **Amended 2026-09-13:** `release.yml`'s trigger is no longer "CI success" alone — a `gate` job resolves the diff range (since the commit PROD last deployed, ADR-094 amendment 2026-10-24) and `build` runs only when it found a deployable path change, per ADR-094. **Amended 2026-10-25:** `deploy-cert` and `deploy-prod` check out the commit `build` fingerprinted (`outputs.sha`) instead of the triggering commit and a re-pulled main, which had twice applied an unfingerprinted migration on PROD (28 Aug, 5 Sep 2026); `scripts/commit-tracking.sh` records each deploy on top of main. **Amended 2026-11-01:** each Release run's Summary page says what it carries and deployed: a read-only `notes` job no deploy waits for lists every commit since PROD last deployed with each merge's title, explanation and `Branch:` line (`scripts/release_notes.py`), and Pages, CERT and PROD each write what they deployed or where they stopped (`scripts/release-section.sh`); no GitHub Release or tag; a 90-day view beside the lasting tracking files, which does not revisit rejected alternative 2 (RTM RELNOTES.01–11; plan `release-notes-on-every-release-run-2026-11-01.html` R1–R4 A). | §2.2, ADR-094 |
| [ADR-012](adr/012-sql-pre-deploy-snapshots.md) | SQL-Level Pre-Deploy Snapshots for PROD (Deferred) | §9.9 |
| [ADR-013](adr/013-poc-mvp-transition.md) | POC-to-MVP Transition | §6 |
| [ADR-014](adr/014-delete-reimport-strategy.md) | Delete + Re-import in Transaction | UC23 |
| [ADR-015](adr/015-m8-ui-design-decisions.md) | M8 UI Design Decisions **Amended 2026-10-04** (ADR-090 amendment 2026-10-03): on weteraniszermierki.pl §1's drawer is drawn in `chrome="site"` — ☰ in an SPWS bar with the logo, the title and PL/EN; same-tab links; floating and opened only by ☰ in every mode, with no sign-in entry — and §3's `?admin=1` is honoured there only on `/ranking/` (`admin-entry`). | §6.2 M8 |
| [ADR-017](adr/017-season-configurable-evf-toggle.md) | Season-Configurable EVF Toggle | §6.2 M9, FR-34, FR-44, FR-64 |
| [ADR-018](adr/018-rolling-score.md) | Rolling Score for the Active Season. **Rewritten 2026-10-03** as the single current record of the rolling score: when a ranking rolls (`p_rolling`, active or not-yet-ended season); what carries (season right before, held events, scored results, types in the rules; PPS/MPS never in Ranking mode); the prior-event link (`id_prior_event`, set by the season wizard for PPWn/MPW/MSW, by the EVF calendar sync, or in the admin form) meaning "replaces"; the FK engine's stops (linked: next edition SCORED/COMPLETED, which PROD's promote sets in the same run that writes results; window end date + `int_carryover_days`, 366; unlinked: window only); stored points, category from the current season's end year, ranking entry (ADR-103 §6); the older code-matching engine (position, results-based, no window). The results-based FK stop (ADR-108 §8, P6 A) covers every linked event, whatever its type (decided 2026-10-03; migration `20261003000018`). Open item: whether the window ends a linked PPW/MPW result before its next edition's results arrive. Tests 09 R.1–R.24, 17 F.1–F.26, 94 CARRY.NS.01–07, 104 CARRY.RS.01–11. | §8.3.1, §8.3.2, FR-15, FR-16, FR-65, FR-66, ADR-021, ADR-037, ADR-042, ADR-108 |
| [ADR-019](adr/019-domestic-only-fencer-seed.md) | Domestic-Only Fencer Seed | §7.1, seed_tbl_fencer.sql |
| [ADR-020](adr/020-seed-generator-domestic-auto-create.md) | ~~Seed Generator Domestic Auto-Create~~ (Superseded by ADR-036) | §7.1, generate_season_seed.py |
| [ADR-021](adr/021-imew-biennial-carry-over.md) | IMEW Biennial Carry-Over. **Amended 2026-06-26:** `completed_positions` redefined from status-based to current-result-existence (see ADR-018 amend, migration `20260626120000`); `rules_types` gate unchanged; tests R.22–R.24. | ADR-018, FR-65, FR-68 |
| [ADR-022](adr/022-ingestion-db-transaction.md) | Ingestion DB Transaction Strategy (single RPC) | FR-73, ADR-014 |
| [ADR-023](adr/023-email-ingestion-gas-storage.md) | ~~Email Ingestion via GAS + Supabase Storage~~ **Retired 2026-10-03:** the e-mail intake, its Telegram commands and `ingest.yml` are removed; results reach CERT from the organiser's results URL (ADR-050, ADR-108). | FR-75, FR-76, FR-77 (withdrawn) |
| [ADR-024](adr/024-combined-category-splitting.md) | Combined Category Splitting Strategy **Superseded in part 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** types on the new engine keep a joined bracket whole — no split, no renumbering; splitting stays in force for types on EVF classic. **Amended 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** on `SPWS_EVF_JOINED_V1_2026_2027` (PPW, MPW) a joined bracket is still kept whole; each category tournament stores the listing's category order (`txt_joined_order`) instead of K, m and b. | FR-71, ADR-010 |
| [ADR-025](adr/025-event-centric-ingestion-telegram.md) | Event-Centric Ingestion + Telegram Admin. **Amended 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md):** `ingest … prod` is refused for a domestic event; `promote` and `complete` take an exact event code. **Amended 2026-10-03 (b):** one bot source (`scripts/gas_telegram_bot.js`); its `help` is the command list, kept in step by GAS.HELP tests; the Telegram `delete` command was never built. **Amended 2026-10-06:** `ingest` takes the event code only — the URL is the event's own, set in Admin, and a typed URL is refused (GAS.SRC.04); the bot source is renamed `scripts/gas_telegram_bot.js`. | FR-79–85, ADR-022/023/024, ADR-108 |
| [ADR-026](adr/026-cert-prod-promotion.md) | CERT → PROD Event Promotion via Python (amended 2026-04-20 — calendar promote mode; see [evf_calendar_promote_plan.md](archive/evf_calendar_promote_plan.md)). **Per-event mode superseded 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md):** promote replays a verified CERT ingestion on PROD in one transaction instead of copying rows; the calendar mode stands. | FR-86, FR-58, ADR-025, ADR-028, ADR-108 |
| [ADR-027](adr/027-full-season-seed-export.md) | ~~Full-Season Seed Export from CERT~~ (Superseded by ADR-036) | FR-88, FR-89, ADR-025/026 |
| [ADR-028](adr/028-evf-calendar-results-import.md) | EVF Calendar + Results Import. **Rev 8 (2026-08-08):** scored historical fragments are consolidated only by a reviewed atomic repair. Original scoring-provider facts/URLs are authoritative, the EVF results DB is secondary, and an explicitly approved stored full-field snapshot is the last fallback when both are unavailable. Migration `20260808000003`; pgTAP 55. **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** `url_event` is no longer a refreshed or created column; the EVF page is fetched for the letter only. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** the nine event details are written only through `fn_calendar_apply_fields` under the scraper contract; the EVF ingest, identity sync, field sync and refresh no longer write them, a person's value on CERT holds, and the "only auto-write path / never overwrites" sentence is corrected (F3). | FR-58, ADR-025, ADR-029, ADR-030, ADR-039, ADR-043, ADR-046 |
| [ADR-029](adr/029-tournament-url-auto-population.md) | Tournament URL Auto-Population + Admin CRUD **Amended 2026-11-29 by ADR-121:** the two tools of Admin read FencingTimeLive through the reader contract. | FR-53, FR-54, ADR-025, ADR-121 |
| [ADR-030](adr/030-event-registration-url-deadline.md) | Event Registration URL + Deadline | UC21, FR-90, FR-91 |
| [ADR-031](adr/031-auto-active-season.md) | Auto-Active Season by Date. **Amended 2026-10-06:** the active season is computed on read (its own alternative 2). `fn_active_season_id()` applies the date rules to `fn_today()`, and `bool_active(tbl_season)` is a computed field, so `s.bool_active` and PostgREST's `bool_active` keep working with no stored column. The column, the trigger `trg_season_refresh_active` and `fn_refresh_active_season()` are removed, which ends the anonymous `401` on every page load since ADR-083 revoked that write. Tests choose today with `set_config('spws.today', …)` (`106_active_season_computed.sql`). | FR-21, FR-22 |
| [ADR-032](adr/032-drilldown-mobile-card-layout.md) | Drilldown Mobile Card Layout | NFR-09, FR-36, FR-66 |
| [ADR-033](adr/033-fencer-gender-identity-enhancements.md) | Fencer Gender Column + Identity Manager Enhancement | FR-07, FR-56, FR-92 |
| [ADR-034](adr/034-cross-gender-tournament-scoring.md) | Cross-Gender Tournament Scoring (Implemented) | FR-92, ADR-024, ADR-033 |
| [ADR-035](adr/035-fencers-view-tabs.md) | Fencers View with Tabs (Identity + Birth Year Review) | FR-56, FR-93, UC4, UC16 |
| [ADR-036](adr/036-prod-export-local-mirror.md) | PROD Export & Local Mirror (Single Monolithic Dump)  **Amended 2026-11-01 by ADR-119 (§3, G21):** the LOCAL-equals-PROD check fails on a rejected Management API token instead of skipping; no token still skips it, as in CI. **Amended 2026-11-01 (token readers):** every Management API token reader takes the checkout's `.env` before the environment, through `python/supabase_token.py` and `scripts/supabase-token.sh`; CI, which has no `.env`, is unchanged; no test is handed the real token; preflight fails on a reader that goes round the helpers; ENVTOKEN.01–09. **Amended 2026-09-12:** the seed must be idempotent against the migrations that precede it. The first PROD dump taken after PZSz reached `tbl_organizer` **failed the entire seed** on `idx_organizer_code` — migration `20260903000001` guards its own insert, the dump's did not, and two idempotent halves are not idempotent together unless both guard. Worse, three data migrations that add fencers by hand run against an **empty** table on a fresh bootstrap, so their `WHERE NOT EXISTS` guards pass and the seed then inserted the same 18 people again: LOCAL carried **385 fencers against PROD's 367 and 17 same-name pairs against PROD's 2**, which is precisely the input that makes identity resolution ambiguous (ADR-093). The dump now upserts organizers on `txt_code` and skips fencers already present on the identity triple, comparing birth years with `IS NOT DISTINCT FROM`. Refreshing the snapshot also turned six pgTAP files red — four latent defects (unscoped event deletes and EVF-calendar-id lookups that bound a real PROD event) and two genuine data drifts — so **a dump refresh is a change to the suite's inputs** and must pass the full suite before the `seed_prod_latest.sql` pointer moves. `scripts/mirror-prod-local.sh` rebuilds LOCAL for that check and restores the pointer on exit. **Amended 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md):** the seed carries PROD's fencer ids (references written by id; the load aligns migration-created fencers with `fn_align_fencers_to`; LOCAL's roster is compared with PROD's id for id), and CERT's master data is refreshed from PROD before every CERT ingestion. Seed half implemented 2026-10-03: `fn_seed_load_fencers` (migration `20261003000013`, pgTAP SEED.01–08), `refresh --mode verify`, PROMO.SEED.01–05; first id-keeping seed `seed_prod_2026-10-03.sql`. **Amended 2026-10-04 (§3 of the 2026-10-03 amendment):** `mirror-prod-local.sh` loads registrations with the refresh's own copy (`refresh --target local --mode registrations`: every PROD event with entries through `fn_replace_event_registrations`, no e-mail hash, edit token or consent stamp; LOCAL only; refused unless the roster equals PROD's; fails unless each event's registrations part of the input fingerprint equals PROD's), so a LOCAL promote rehearsal needs no extra copy; PROMO.REFRESH.24–28. **Amended 2026-10-25:** a CERT export (`export-seed.yml` with `source=cert`, `export_seed.py --env cert`) is written as `seed_cert_<date>.sql` and never moves `seed_prod_latest.sql`, which had made CERT's data the seed CI and a LOCAL boot load under PROD's name (W2 sign-off, E1 A); SEEDNAME.01–04. **Amended 2026-10-25 (D4 A):** the mirror's step 6 loads CERT's stored PZSz start lists, read only and in CERT's id order, through LOCAL's `fn_pzsz_start_list_store`, and fails unless every list's newest version is CERT's (`python/tools/mirror_start_lists.py`); LOCALSL.01–04. **Amended 2026-10-25 (D5 A):** the seed load takes the roster's first names through `fn_first_name_initial_capitals`, the trigger's rule, so a seed exported while a first name was in capitals still loads and passes the roster check; SEED.09. | ADR-027, ADR-026, ADR-108, ADR-112, ADR-119 |
| [ADR-037](adr/037-derived-display-status-awaiting-results.md) | Derived Display Status — "Awaiting Results" (view-layer, preserves ADR-018 rolling carry-over) **Amended 2026-08-28:** the moved-date chip follows the same derived-display pattern — `enum_status` stays `PLANNED` while the card derives *ZMIANA DATY* from `dt_start` differing from `dt_start_first_published`. | ADR-018, ADR-025, ADR-028 |
| [ADR-038](adr/038-evf-intake-polish-only.md) | EVF-Organized Tournaments Ingest POL-Only Rows **Amended 2026-10-01 by [ADR-105](adr/105-international-results-keep-source-bracket.md):** keeping only the Polish rows must shrink nothing else — N is the whole source bracket, each place is the fencer's own published place, neither is recounted at commit, in recompute or on promotion; non-POL rows are dismissed before matching in both pipelines; the organiser's results are the primary source and EVF's the fallback. **Superseded in part 2026-10-02 by [ADR-106](adr/106-international-intake-by-identity-nationality-per-season.md) (accepted):** the country gate before matching goes; a row is admitted by identity and an SPWS start, and a printed POL is only the fallback to PENDING. | FR-54, ADR-019, ADR-020, ADR-025 |
| [ADR-039](adr/039-stale-event-gate.md) | EVF Scraper Dedup Algorithm + Stale-Event Gate. **Rev 7 (2026-08-09):** the former empty-duplicate assumption is superseded by scored fragmentation incidents. Automated ingest still fails closed; there is no generic merge RPC. A scored conflict requires an exact-baseline, source-verified, event-specific migration that refuses registrations, conserves match-candidate provenance through unchanged result identities, and deletes only emptied named donors. **Amended 2026-08-28:** this sync never set `SCHEDULED` or `CHANGED`, contrary to ADR-077's table; both are retired. **Rev 4 and rev 2 step 2 superseded 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** no calendar automation writes a results slot; the self-heal rewrites the dates only; `url_event_if_concluded` (evf.63) removed. | FR-58, FR-96, FR-97, ADR-028, ADR-069 |
| [ADR-040](adr/040-multi-slot-event-urls.md) | Multi-Slot Event Result URLs with Compact-on-Save **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** `fn_refresh_evf_event_urls` writes no slot; compact-on-save holds for the Admin saves and the one-time clean-up. | FR-48, FR-98, ADR-028, ADR-029, ADR-030, ADR-036 |
| [ADR-041](adr/041-edge-function-dispatch.md) | Server-Side Workflow Dispatch via Supabase Edge Function (no PAT in browser) | FR-99, ADR-029, ADR-025, ADR-026 |
| [ADR-042](adr/042-carryover-engine-dispatcher.md) | Per-season carry-over engine selection via dispatcher pattern (Phase 1A; amended Phase 3 — engine now admin-configurable, default flipped to FK; supersedes prefix-only mechanism in ADR-018) **Amended 2026-10-02:** a held event of the previous season whose next edition has no row yet carries into the current season for the same window, once; the linked row takes over when it appears (migration `20261002000007`, pgTAP 94 CARRY.NS.01–07). **Amended 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md) (decision P6 A):** in the four FK functions a carry stops on results, per weapon and gender; a SCORED or COMPLETED current edition still stops every carry. | ADR-018, ADR-021, ADR-044, ADR-045, ADR-108 |
| [ADR-043](adr/043-evf-event-allocator.md) | EVF event allocator and chronological snapshot planner. **Amended 2026-08-08:** the reviewed historical repair preserves `PEW62` and does not reflow 2025–2026. `id_prior_event` is zero-or-one, never inferred from a PEW number; donor deletion may clear incoming links via `ON DELETE SET NULL`; no 2026–2027 Guildford link is assigned by the repair. **Amended 2026-08-28 (ADR-086):** an unestablished weapon set is skipped rather than a hard error, and a later cancellation may shift with the sequence when the event is future, unregistered and result-less. **Amended 2026-10-06:** a European Championship (both whole words, accents folded) is its season's singleton — `IMEW-{season}`, or `DMEW-{season}` for the team championship — outside the PEW sequence, which stays `{1..N}` over circuit entries; the RPC refuses a PEW code for one. Any other championship, a second candidate, or a singleton of the kind `enum_european_event_type` does not expect is held back and reported; an imported entry is never withdrawn. An unlinked singleton links to the latest earlier edition of its kind. Skopje 2027 had reached CERT and PROD as `PEW16fs-2026-2027` (migration `20261006000002`, pgTAP 107.1–107.9). **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** a `CURRENT_SLOT_REUSE` write carries no results slot. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** a `CURRENT_SLOT_REUSE` UPDATE writes the identity and status only, when they change; it no longer blanks a city or country a person set (F1). | FR-58, ADR-021, ADR-028, ADR-039, ADR-042 |
| [ADR-044](adr/044-phase3-wizard.md) | Phase 3 Admin UI + Season-Init Wizard. **§3 amended by ADR-091** (2026-09-06): the step-3 inventory no longer counts the EVF circuit or the European singleton — "5 PPW + 9 PEW + 1 MPW + 1 MSW + 1 IMEW = 17" becomes "5 PPW + 1 MPW + 1 MSW = 7". (atomic transaction model; supersedes carry-over admin runbook §3, §4, §5, §6, §9). **Amended 2026-06-27:** the EventManager `id_prior_event` carry-over picker saved but didn't round-trip — `fn_update_event` persisted the FK to `tbl_event`, but `vw_calendar` never SELECTed the column, so the admin form read it back NULL and the dropdown reset to "none" on reopen (the documented "new `tbl_event` column → rebuild `vw_calendar`" failure mode). Migration `20260627000001` adds `e.id_prior_event` to `vw_calendar` AND gives `fn_update_event` a `-1` unlink sentinel (NULL still = leave unchanged → legacy 19-arg callers unaffected; `-1` = explicit "none" clears the link). Frontend: `CalendarEvent.id_prior_event`, picker is authoritative (sends `-1` for "none"). pgTAP 8.21–8.22; vitest ph3c.7 round-trip + sentinel. | FR-100, ADR-018, ADR-021, ADR-042, ADR-043 |
| [ADR-045](adr/045-engine-selector-default-flip.md) | Carry-over Engine Selectable Per-Season via Admin UI; Default Flipped to FK | FR-101, ADR-042, ADR-044 |
| [ADR-046](adr/046-pew-weapon-suffix.md) | PEW event codes carry weapon-letter suffix (`PEW{N}{efs}-{season}`); one event = one physical weekend. **Amended 2026-08-08:** the source-verified historical repair enforces the invariant on scored data without season reflow: `PEW3fs` Munich, `PEW62efs` Guildford, `PEW31fs` Faches, `PEW5ef` Stockholm and `PEW8es` Chania. **Amended 2026-08-28 (ADR-086):** weapons are established by an evidence ladder; where none can be established the entry is held back instead of failing the calendar write, and an unsuffixed code means weapons unknown. | ADR-028, ADR-039, ADR-043, ADR-044 |
| [ADR-047](adr/047-vcat-invariant-trigger-and-splitter-consolidation.md) | V-cat invariant trigger (`trg_assert_result_vcat`) + combined-pool splitter consolidation across all ingestion paths (FTL/Engarde/4Fence/Dartagnan/CSV). **Amended 2026-10-03:** `vw_vcat_violation` accepts a result carrying its source's label when the label is the category for the calendar year the tournament was fenced in (the World Championships of November 2025); migration `20261003000012`, pgTAP 24.5–24.8. | ADR-022, ADR-024, ADR-056, ADR-106 |
| [ADR-048](adr/048-source-vs-db-audit-and-phantom-rows.md) | Source-vs-DB audit tooling + phantom-row policy (deletion/recovery rules for result rows missing from source) | ADR-024, ADR-047 |
| [ADR-049](adr/049-joint-pool-split-flag.md) | `bool_joint_pool_split` flag on `tbl_tournament` to drive per-V-cat splitting on joint-pool events; backfill function + pytest-enforced ingester contract. **Amended 2026-06-04:** `int_participant_count` is now each sibling's OWN per-V-cat result count, NOT the summed full physical pool (domain decision — each V-cat ranked/scored on its own field size); flag retained as informational badge only; `fn_commit_event_draft` + `fn_backfill_joint_pool_split` recompute switched to `GROUP BY id_tournament` (migration `20260604000001`); scoring of PPW3/4/5 joint pools shrinks accordingly; tests 25.5/27.27 + pytest 26.4 updated. See ADR-069 (validator). **Amended 2026-06-27:** the *place numerator* twin of the count fix — when a combined pool is split per V-cat, the `Commit` mutator now reranks each slice to bracket-relative places `1..N` (dense rank, ties preserved) before persisting, in both `INGEST_DOMESTIC` and `RECOMPUTE_DOMESTIC`; previously the whole-pool finishing place was stored against the per-V-cat count, yielding nonsensical drilldown fractions (`4/3`, `7/3`) AND silently zeroing every fencer whose whole-pool place exceeded the slice size (scoring engine `int_place > int_participant_count → 0`, `02_scoring_engine.sql` 2.1c/2.3). Regression came from the NEW plugin pipeline (ADR-073) `Commit` dropping the legacy splitter's rerank (`age_split.py`); domestic-only (international deferred §12 keeps genuine world placings). `_rerank_places` in `python/pipeline/plugins/ingest.py`; PPW4/PPW5-2025-2026 self-healed via `RECOMPUTE_DOMESTIC`; pytest `test_commit_persist.py` N7.9–N7.12 (958→962); no pgTAP change. **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** the split-and-renumber (`_rerank_places`) moves unchanged into the named module `PER_CATEGORY_RENUMBER`, paired with EVF classic. **Amended 2026-10-01:** `fn_backfill_joint_pool_split()` is retired (migration `20261001000001`). It was a one-shot that ran on all three environments on 2026-04-30; a global run now collapses international N (ADR-038) and aborts on a 2026/27 joined bracket's `chk_tournament_joined_order` (ADR-104). An old joint pool's count is corrected by re-scrape or a scoped data migration. pgTAP 25 goes from 7 to 3 assertions (25.3 asserts the function is absent; 25.4–25.7 removed). **Amended 2026-10-01 by [ADR-105](adr/105-international-results-keep-source-bracket.md):** the per-V-cat count (06-04) and the bracket-relative place (06-27) are domestic only; `fn_commit_event_draft` recounts a joint sibling only for PPW/MPW (migration `20261001000002`). The 06-27 note that international results never reach `Commit` held for ingestion only — `RECOMPUTE_DOMESTIC` reached them. | ADR-024, ADR-038, ADR-047, ADR-048, ADR-069, ADR-073, ADR-104 |
| [ADR-050](adr/050-unified-ingestion-pipeline.md) | Unified Ingestion Pipeline (rebuild, Phases 0-6) — single IR + 8 source mouths + draft tables + per-result provenance on `tbl_result` (replaces `tbl_match_candidate`); supersedes ADR-024, ADR-025, ADR-039, ADR-049. **Amended 2026-10-31:** a FencingTime XML file's weapon is the one `AltName` names when it names exactly one, over `Arme`, and the override is reported (WPN.TITLE.05; rule in ADR-105, amendment of 2026-10-31). **Amended 2026-11-29 by ADR-121:** each read of FencingTimeLive goes through one reader contract (`python/scrapers/ftl_source.py`). | FR-71, FR-72, FR-79, ADR-024, ADR-025, ADR-039, ADR-049, ADR-105, ADR-121 |
| ~~ADR-051~~ | *Reserved (was Frozen-snapshot policy; concept retired 2026-05-02 — cert_ref fallback became just-another-parser through the standard pipeline; no special status needed). Number stays empty.* | — |
| [ADR-052](adr/052-url-data-validation.md) | URL→data validation enforcement at Stage 7: opportunistic six-field halt (date / weapon / gender / age category / country / city) + name-warn; PEW weapon-mismatch flags cascade-rename instead of halting; combined-pool sources skip age-category check; cert_ref source path skips Stage 7 entirely; YAML-based city alias normalization | FR-53, FR-54, ADR-029, ADR-046, ADR-049, ADR-050 |
| [ADR-053](adr/053-evf-parity-gate.md) | EVF backup-source + parity gate + EVF_PUBLISHED promotion lifecycle: two-state `txt_source_status` enum (ENGINE_COMPUTED / EVF_PUBLISHED); status × organizer invariant enforced via trigger (SPWS / FIE pinned to ENGINE_COMPUTED); auto post-commit parity gate for EVF events with three sub-checks (POL count / placements / score within ±0.5); auto-promote on PASS; annotate-only on FAIL; daily cron sweep + 30-day EVF-empty annotation; amends ADR-028 and ADR-038. **Amended 2026-10-25:** the daily sweep is a read-only parity check: it pairs each PROD EVF event with EVF's results API event dated within three days of its start and end, sharing a weapon when two fit (P7 A), compares every PROD result's N and points with EVF's (`compare_evf_points`, EVF.PTS.01), reports on Telegram, and promotes and annotates nothing, since results reach PROD only through promote (ADR-113 §8; W2 sign-off, P5 A); EVFCHK.01–07 replace P4.SW.1–6; a fencer EVF lists without a place (9999) is named as EVF's count, not ours (EVFCHK.08–10). The interactive review's post-commit gate reports the same way and writes nothing (R1 A); REVCHK.01–04 replace P4.CL.3–4. Nothing sets `EVF_PUBLISHED` any more. | ADR-028, ADR-038, ADR-050, ADR-052 |
| [ADR-055](adr/055-ingest-traceability.md) | Ingest traceability: `enum_parser_kind` + per-parser stamp columns on `tbl_event`/`tbl_tournament` + bounded (cap-6) history tables `tbl_event_ingest_history` / `tbl_tournament_ingest_history`; complements ADR-050 identity provenance | ADR-050 |
| [ADR-056](adr/056-vcat-from-birthyear.md) | V-cat assignment moves to a post-match step deriving V-cat from `tbl_fencer.int_birth_year` against the event year; replaces unreliable per-source name-parsing / per-fencer marker heuristics; joint-pool flag becomes a derived property (set true iff matched fencers span ≥2 V-cats); also fixes the Phase-3 placeholder bug in result_draft → tournament_draft linkage so `fn_commit_event_draft` migrates result rows; supersedes the marker-based primary path in ADR-050 Stage 4 (marker still allowed as fast-path for cert_ref / EVF API). **Revised 2026-05-03**: bracket-label V-cat overrides BY derivation for past tournaments — when source bracket has a single V-cat label, that wins regardless of canonical BY+season_end math (organizer placement is canonical for past data); BY-derivation only applies to joint-pool brackets where `category_hint=None`; `fn_assert_result_vcat` relaxed to skip BY-check when `enum_source_age_category` is set; consolidator recomputes `int_participant_count` after merge. **Revised 2026-06-13 (Stage 0)**: new FIRST stage `s0_reconcile_roster` (before the matcher, all 8 sources) — (1) creates genuinely-new participants by HIGH-PRECISION exact check (surname+first+nationality+alias, not fuzzy) so the matcher stops gluing them to wrong existing names, with an estimated band-midpoint BY (NULL when V-cat unmarked); (2) corrects a matched fencer's stored BY that conflicts with the bracket V-cat to the band midpoint (estimated kept; CONFIRMED downgraded + surfaced loudly in staging .md + Birth-year review tab). Estimate convention changed from youngest-edge to band MIDPOINT (V0→35…V4→75, season-relative — ranking-neutral); one-time guarded backfill `20260613000002`. International (PEW/MEW/MSW) skipped (ADR-038). Reuses `db.insert_fencer` + `fn_update_fencer_birth_year` (no new RPC/column). Amends ADR-010/038/050. **Amended 2026-06-26**: the reconcile correction *target* now depends on direction — a **promotion** (bracket V-cat older than the BY-derived one) anchors to the new band's **youngest edge** (`reconciled_birth_year`/`_CATEGORY_MIN_AGE`), not the midpoint, so a freshly-promoted fencer isn't over-aged and prematurely re-promoted next season; demotion/other keeps the midpoint; `estimate_birth_year` (new-fencer creation) unchanged. The whole reconcile op is one shared `reconcile_fencer_birth_year` both ingestion pipelines delegate to (not forked). **Amended 2026-06-27** (cross-gender-guest fixpoint): (1) **Guard 1** — a CONFIRMED BY is promote-only; a demotion conflict against it is a logged no-op (admin-only; age is monotonic), while an Estimated BY may still demote to the midpoint. (2) **Guard 2** — a mixed-gender bracket (`_bracket_mixed_gender`, >1 distinct fencer gender) never calibrates BY (its label is untrustworthy at low-turnout cross-gender events). (3) `s7_split_by_vcat` routes to BY-derivation when `category_hint is None` OR the bracket is mixed-gender (`db.fetch_genders_batch`) — treating mixed-gender as a combined/mixed-age pool; single-GENDER label brackets keep label-wins (GP1 5.19.x). Gender resolved at query (ADR-034); `fn_assert_result_vcat` is gender-agnostic so the only storage invariant is V-cat==BY. (4) `Commit` defaults `gender None→'M'` for fully-mixed `Sexe="X"` brackets. Reingest is now an order-independent fixpoint for mixed-age and mixed-age+mixed-gender brackets. Known follow-up: the ADR-076 keep-rule can still drop a cross-gender guest's split-out slice (needs per-fencer-gender commit). pytest 962→970. **Amended 2026-10-03** (namesakes): one lookup, `stages._lookup_exact_fencer`, on every domestic path (`ResolveFencers`, Stage 0, S6) — several namesakes are told apart by birth year (the one whose year fits the row's category; none, several, a namesake without a year, or no category → undecided, never the first one read); one fencer of the name is the row while his birth year is at most one category away, two or more categories is a data error (D1 A): undecided, never linked or moved. An undecided row is PENDING and `Commit` refuses its domestic listing, naming the fencer and the namesakes. NAMESAKE.01–10. **Amended 2026-10-03 (D5)**: `ResolveFencers` (the `ingest-event.yml` path) reads the declared birth years too — a new fencer takes the declared year, confirmed, when it fits the bracket, and a move goes through `reconcile_fencer_birth_year` with the declaration. DECL.RF.01–07. | ADR-010, ADR-034, ADR-038, ADR-047, ADR-049, ADR-050, ADR-055, ADR-076 |
| [ADR-057](adr/057-pool-round-structural-detection.md) | Pool-round detection moves to a post-match structural data signal (matched-fencer gender mix above ADR-034 cross-gender tolerance: ≥3 minority fencers AND ≥20% minority ratio) plus a per-event invariant (≤2 pool rounds per weapon); name-regex (`Mixed`, `DE`, `AMATOR`, `Junior`, `Cadet`) stays as a fast-path advisory but is no longer load-bearing; supersedes the brittle "skip-by-name" path in ADR-050 splitter | ADR-034, ADR-049, ADR-050, ADR-056 |
| [ADR-058](adr/058-staging-reports-storage-bucket.md) | `staging-reports` Supabase Storage bucket persists per-event verdict `.md` files (`{event_code}/full.md` replace-on-regen + `{event_code}/deltas/{ts}.md` append-only) so CERT/PROD operators read verdicts via Telegram (ADR-059) without local repo access; LOCAL fallback to filesystem via `--md-target=local` (ADR-061) | ADR-050, ADR-061 |
| [ADR-059](adr/059-telegram-document-delivery.md) | Telegram `sendDocument` is the primary verdict read surface — bot delivers `.md` as document attachments (multipart/form-data, MIME `text/markdown`, ≤50 MB Bot API limit; our files ~30 KB); operator reads on phone → Obsidian via "Open with"; auto-fired on first ingest, post-triage regen, and EVF deltas; null-safe LOCAL behaviour. **GAS commands withdrawn 2026-10-03** with ADR-061's (never deployed). | ADR-025, ADR-058 |
| [ADR-060](adr/060-evf-parity-delta-md.md) | EVF parity sweep emits delta-only `.md` (only changed rows; never overwrites `full.md` from sweep); silent on no-drift; `full.md` is owned by operator-driven actions (first ingest, alias mutation regen) — keeps `full.md` semantically "operator-validated state at last regen" | ADR-053, ADR-058, ADR-059 |
| [ADR-061](adr/061-local-parity-and-telegram-commands.md) | LOCAL operator workflow preserved verbatim (filesystem `.md`, no Storage, no Telegram by default) — all new infra gated to CERT/PROD via `--md-target` CLI flag and `VITE_DEPLOY_ENV` env switch; ~~CERT command surface extended via 4 new GAS Telegram commands (`/regen`, `/stage`, `/parity`, `/verdict`) + extended `/help`~~ (**withdrawn 2026-10-03, never deployed**); `dispatch-workflow` allowlist gains `phase5-event-runner.yml` + `regen-report.yml` | ADR-025, ADR-041, ADR-050 |
| [ADR-062](adr/062-spws-bracket-name-filter.md) | FTL event-schedule discovery skips brackets whose first significant token isn't in the SPWS-recognised vocabulary (Polish/English weapon, gender, V-cat, format markers) — closes a class of bug where a guest competition shares the same FTL schedule URL (e.g. AKADEMICKIE Mistrzostwa alongside PPW4-2024-2025), survives existing `MIKST_PATTERN` / `SKIP_PATTERNS` filters, gets ingested as if it were the SPWS event, and produces duplicate `(id_fencer, id_tournament_draft)` pairs that block commit on `uq_result_fencer_tournament`; complementary to ADR-057 (structural pool-round) — name-first whitelist at discovery, structural detection post-match | ADR-050, ADR-057 |
| [ADR-063](adr/063-polish-plural-and-grupy-zbiorcze.md) | Polish-grammar-tolerant FTL bracket parsing: `GENDER_MALE` widens `MĘŻCZYZN[I]?` → `MĘŻCZY[ZŹ]N[IY]?` to accept both genitive (Z) and nominative (Ź) plural roots; `MIKST_PATTERN` adds `GRUPY ZBIORCZE` (Polish "collective groups") as a pool-round indicator — closes silent data-loss bug where 14 of 26 PPW5-2024-2025 brackets dropped at the splitter as `unparseable bracket name` because the organizer used a different (equally valid) Polish convention than PPW1-PPW4 organizers; regression-test-locked via 5.22.2b on the original genitive form | ADR-050, ADR-057, ADR-062 |
| [ADR-064](adr/064-asymmetric-gender-filter-matcher.md) | Asymmetric gender filter at matcher time (domestic events only): when `parsed.gender == 'F'` on PPW/MPW/GP brackets, `find_best_match` drops `tbl_fencer` rows with `enum_gender = 'M'` from the candidate set before name-distance scoring (federation rule: men cannot legitimately appear in women's tournaments); F and NULL-gender candidates remain eligible; UNMATCHED falls through to NEW_FENCER auto-create with bracket-inherited `enum_gender='F'`; M brackets and non-domestic types (PEW/MEW/MSW) bypass the filter — ADR-034's `fn_effective_gender` continues to handle legitimate F-in-M scoring at ranking time; closes Phase 5 PPW3-2025-2026 Women's Épée halt where 3 international women fuzzy-matched onto Polish men via name overlap and tripped `s7_pool_round_check` (3M/8F mix) before draft writes | ADR-003, ADR-034, ADR-038, ADR-056 |
| [ADR-065](adr/065-ftl-per-fencer-vcat-marker-check.md) | FTL per-fencer V-cat marker check at the splitter: `_extract_vcat_marker` reads embedded digit markers `(0)`/`1`/`(2)` from FTL fencer names; `_bracket_marker_conflict` flags brackets whose name parses to a single V-cat but whose per-fencer markers span multiple V-cats (organizer dumped a joint pool into a misnamed single-V-cat bracket — case PPW2-2025-2026 `'SZPADA KOBIET 2 WETERANI'` registered as V2 but containing V0/V1/V2 fencers); on conflict, `Fetcher.fetch_event_url_with_skips` downgrades `category` to `None` so ADR-056's BY-derivation routes each fencer to her actual V-cat; logged to stderr for staging-summary visibility; preserves ADR-056's "bracket label wins" rule for clean per-V-cat brackets — only misregistration is downgraded; *originally drafted as ADR-063 on 2026-05-08, renumbered 063→065 on 2026-05-10 to resolve conflict with the already-committed ADR-063 polish-plural-and-grupy-zbiorcze* **Amended 2026-06-26**: the same marker convention is now applied at the *matcher* too — `canonicalize_scraped_name` (collapse whitespace → strip parenthesized + bare-digit markers → normalize hyphen spacing) runs before `parse_scraped_name`'s surname/first split, so dirty FTL strings like `SAMECKA -NACZYŃSKA (1) Martyna` exact/fuzzy-match the existing fencer instead of auto-creating a duplicate. | ADR-049, ADR-056, ADR-057 |
| [ADR-066](adr/066-min-participants-ingestion-gate.md) | Min-participants threshold gates ingestion, not scoring. The dead config knobs `tbl_scoring_config.int_min_participants_ppw` (default 1) + `int_min_participants_evf` (default 5) are now load-bearing: tournaments with `n_competitors < threshold` are skipped at ingestion before any `tbl_tournament` row is written. Type → column routing: PPW/MPW/PSW use `_ppw`; PEW/MEW/MSW use `_evf`; IMEW→MEW, DMEW→MPW, IMSW→MSW. Helpers `get_min_participants`, `derive_tourn_type_from_event_code`, `gate_below_min_participants` in `python/pipeline/db_connector.py` are called by both `recreate_active_season_2025_2026.py` and `phase5_runner.py`. Walkover semantics in `python/scrapers/ftl.py` (both `parse_ftl_json` and `parse_json`) and `python/tools/recreate_active_season_2025_2026._parse_ppw1_xlsx`: when exactly one non-`excluded` entry has null/empty place, assign place=1 (the lone competitor wins by default). Without the walkover patch, threshold=1 wouldn't restore single-competitor brackets because the parser would return n=0. Staging-summary section *"Skipped — below min-participants threshold"* lists every dropped bracket with name + weapon + gender + V-cat + n + reason + URL so the operator sees what was filtered. Schema unchanged (columns existed since `20250301000001`); pgTAP `42_min_participants_threshold.sql` asserts the schema invariants + `fn_export_scoring_config` JSONB round-trip. **Amended 2026-10-02:** EVF events follow EVF's category rule — EVF ranks every category however small, so the EVF minimum is 1 in every season (revised through ADR-097's procedure) and by default for a new season; the domestic minimum stays 1. | ADR-018, ADR-046, ADR-050 |
| [ADR-067](adr/067-structural-pool-only-skip-unified-xml-ingest.md) | Structural pool-only skip + unified XML ingest pipeline. Three coordinated changes triggered by the PPW4/PPW5 2025-26 phantom-35/36 bug: (1) New `ingest_xml_unified(path, event_code, …)` in `python/pipeline/ingest_cli.py` routes local XML through `run_pipeline` + `DraftStore` + `fn_commit_event_draft` — the same path URL scrape uses; legacy `orchestrator.process_xml_file` marked `@deprecated` with runtime warning, deletion in a follow-up cycle. (2) `ParsedTournament.is_pool_only_qualifier: bool` flag set by the FT XML parser based purely on data structure (`<Poule>` present AND `<Tableau>` absent — i.e. *has-pool-no-tableau* — flags an ELIMINACJE qualifier file); `s1_validate_ir` halts with `POOL_ROUND_DETECTED`. Detection never relies on `AltName`/`Sexe`/filename per user instruction 2026-05-27 (organizer naming is unreliable across events/years). (3) Per-file `url_results` fragments (`<url_event>#<filename>`) so the joint-pool detector groups siblings only within one XML file (legitimate V0+V1 combined-bracket pool), never across files; FT XML parser regex recognizes both `vN` and Polish `kat. N` AltName conventions; `s1` allows `gender=None` per ADR-34 (draft writer defaults to `'M'`, `fn_effective_gender` reassigns women's points at query time). **Amended 2026-11-01 by ADR-119 (§3, G23):** `--dry-run` writes nothing; `run_pipeline` runs against plan mode's recording connector, which records Stage 0's fencer creations and birth-year moves, numbers new fencers below zero, and prints what a live run would write. | ADR-024, ADR-034, ADR-049, ADR-050, ADR-055, ADR-056, ADR-119 |
| [ADR-069](adr/069-participant-count-url-validator.md) | Per-tournament participant-count URL validator (HALT gate). Post-commit, for each committed tournament re-fetch its `url_results`, compute the per-V-cat FTL membership (split by `birth_year` via `vcat_for_age`), and compare to the stored `int_participant_count`; a mismatch is a `PARTICIPANT_COUNT_MISMATCH` halt that fails the run + flags the event (commit already ran; recreate flow re-wipes, nothing promoted until green); no-URL / fetch-error = warn, never a silent pass. Catches result-row CONTAMINATION (stored count itself wrong, e.g. PPW3-V1-F-EPEE 10 vs FTL 6) that the pgTAP internal invariant cannot see. Pure module `python/pipeline/participant_count_validation.py` (`validate_event_participant_counts` + `has_halt`), wired into `recreate_active_season_2025_2026.ingest_event` after commit via `Fetcher(http_client=get_authed_ftl_client())`; new `HaltReason.PARTICIPANT_COUNT_MISMATCH`. Scope: SPWS-domestic events (international uses ADR-038 full-field counts). Tests: pytest `test_participant_count_validation.py` C2.1–C2.6; complemented by pgTAP 25.5/27.27 (ADR-049 amendment). **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** under `JOINED_BRACKET_CATEGORY_PLACE` each category tournament stores the joined N, so the count check compares the whole bracket. | ADR-024, ADR-038, ADR-049, ADR-052 |
| [ADR-068](adr/068-ftl-www-host-and-session-cache.md) | FTL `www`-host normalization + cached non-rolling session. Fixes the silent "Discovered 0 / Updated 0" populate-URLs failure (root cause: `connect.sid` is host-only to `www.fencingtimelive.com` but DB event URLs use the apex `fencingtimelive.com`, so the session cookie is never sent → fetch 302s to `/account/login` → 0 brackets parsed, while the workflow still reports success). Three changes in `python/scrapers/ftl_auth.py` + the two FTL discovery call sites: (1) `normalize_ftl_url()` rewrites apex→`www` at every fetch (call sites in `populate_tournament_urls.discover_tournament_urls` + `scrape_ftl_event_urls.scrape_all`, plus a request event-hook on the yielded client). (2) Process-global session cache (cookie jar + `connect.sid` expiry) reused across `get_authed_ftl_client()` calls; re-login only within 12 h of expiry or `force_login=True` — the cookie is non-rolling (`Expires = login + 10 days`, not refreshed by authed requests, verified empirically 2026-05-31). (3) Response event-hook raises `FtlAuthError` when a *resource* fetch is redirected to `/account/login` so an expired session fails loudly instead of returning a login page. Login contract confirmed against `/js/login.*.js`: `POST www/login`, form-encoded `{username:<email>, password}`, header `x-csrf-token` from `<meta name="csrf_token">`. Tests: `test_ftl_auth.py` 3.20h–k (normalize, host-rewrite, cache reuse, loud redirect), 8→12. Supersedes the uncommitted partial redirect check. **Amended 2026-11-04 by ADR-120:** the deferred cross-process session is now the rule (stored on CERT, reused by every run for its 10 days), and every request is drawn from a daily cap and carries the client's name. | ADR-029, ADR-040, ADR-120 |
| [ADR-070](adr/070-resolve-fencers-auto-resolution.md) | **Accepted** (implemented 2026-06-15, M1–M5; design [archive/legacy-2026-07/ingestion_pipeline_NEW_design.md](archive/legacy-2026-07/ingestion_pipeline_NEW_design.md) §5.1). `ResolveFencers` auto-resolution: merge Stage-0 ⊕ Stage-6 into one plugin that owns *name → governed fencer* and runs FIRST of the core (before combined-pool/split), so every downstream V-cat decision consumes the governed BY. Phase A exact-match + band-midpoint BY reconcile; Phase B fuzzy link-or-create. **No human review gate** — every call auto-decided by calibrated `AUTO_LINK_THRESHOLD`; asymmetric safety biases create-over-uncertain-link (duplicates swept by ADR-071). Emits `master_data.changed` (drives ADR-072). **Amends** ADR-050 (review gate + draft tables removed) and ADR-056 (Stage-0 absorbed). | ADR-003, ADR-010, ADR-020, ADR-038, ADR-056, ADR-064, ADR-071, ADR-073, ADR-074 |
| [ADR-071](adr/071-mdm-dedup-sweep.md) | **Accepted** (implemented 2026-06-15, M1–M5; design §5.1/§6). Master-data management + eventual-consistency dedup: govern `tbl_fencer` as a deduplicated store via a `DEDUP_SWEEP` flow that runs `ResolveFencers` in whole-roster scope (same logic, not a separate subsystem). `fn_merge_fencers` re-points `tbl_result.id_fencer` to the survivor (FK identity) + folds aliases; conflicting BYs reconciled to band midpoint. Each merge/reconcile emits `master_data.changed` → ADR-072 recompute (the sort IS the rebuild). Closes the create-then-dedup asymmetry of ADR-070. **Amended 2026-06-26**: `fn_merge_fencers` also re-points `tbl_match_candidate.id_fencer` to the survivor before deleting the dup — the original aborted on `tbl_match_candidate_id_fencer_fkey` (migration `20260626000001`, pgTAP 44.12). | ADR-003, ADR-056, ADR-070, ADR-072, ADR-055 |
| [ADR-072](adr/072-cdc-recompute-debounce.md) | **Accepted** (implemented 2026-06-15, M1–M5; design §6/§8). Master-data-change-triggered idempotent recompute (`RECOMPUTE_DOMESTIC`): re-derive V-cats + re-score the affected event(s) from stored FK-linked results — no source, no re-match. **Event-granular** (a BY change relocates a result between an event's V-cat brackets; a single bracket can't absorb a relocation). Column-aware CDC trigger `trg_fencer_change_enqueue` → `tbl_recompute_queue` (BY/merge/nationality enqueue; name/alias don't); debounced worker dedups by `id_event`. Convergent: `Commit` effects=live (not master_data) ⇒ no re-trigger ⇒ fixpoint. Source retention (`source_artifact_path`) enables dead-URL re-ingest (`source=retained`). **Amended 2026-06-26**: recompute-queue crash recovery is deterministic — `claim_recompute_batch` claims every not-DONE row (PENDING + CLAIMED) under the single-writer serialization guarantee (`cert-recompute` concurrency group + debounce), replacing a rejected stale-claim timeout; a worker killed mid-drain self-recovers on the next run. **Amended 2026-10-01 by [ADR-105](adr/105-international-results-keep-source-bracket.md):** an international result stays in its stored tournament with its N and place, and the recompute writes the stored bracket as `enum_source_age_category` (INTL.RECOMP.01–04). **Amended 2026-10-01 (provenance):** the recompute writes each row's stored `txt_scraped_name`, `num_match_confidence` and `enum_match_method` back verbatim, NULLs included; it used to store the fencer id as the name and reset the method to `AUTO_MATCH` (2,610 of 2,811 CERT and 2,661 of 2,811 PROD results). Migration `20261001000003`; pytest RECOMP.PROV.01–05, pgTAP 87 RECOMP.PROV.RPC.01–05; N9.6 amended. **Amended 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md):** the CERT drain joins `cert-write` with the master-data refresh and the CERT ingestion. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§3):** the CERT drain runs inside the ingest job, after the apply and before its gate. **Amended 2026-11-01 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§4, release 3):** the drains of a sync cycle: CERT's inside its ingest job, PROD's inside the called promote; a quiet cycle queues nothing. **Amended 2026-11-22 by FR-172 (signed off 2026-11-22):** a nationality change queues no recompute; only a birth-year change and a merge do (nothing that scores reads the nationality, and a recompute would rescore closed seasons). | ADR-014, ADR-022, ADR-056, ADR-070, ADR-071, ADR-041, ADR-074, ADR-108, ADR-119 |
| [ADR-073](adr/073-plugin-rule-engine-architecture.md) | **Accepted** (implemented 2026-06-15, M1–M5; design §3–§7). Plugin + rule-engine ingestion architecture, three one-directional layers: RuleBook+RuleEngine (declarative, DAG-validated `ExecutionPlan` resolved before execution) → generic Orchestrator → Plugins (`IngestPlugin` contract reads/writes/effects + applies + run; kinds Source/Gate/Transform/Mutator/Reactor). Mutators emit signals; Reactors observe a signal → emit a Flow (no back-edges). Cross-cutting via middleware. Adding a scenario = adding a Rule, no orchestrator/plugin change (lets the domestic pipeline ship as 4 flows + defer international, design §12). **Amends** ADR-050 (stage monolith → plugins; draft tables + DRY_RUN RPCs removed). Optional `tbl_flow_rule` (ADR-006 precedent). **Amendment (N14, 2026-06-18):** the `Commit` plugin also persists `tbl_tournament.url_results` from the parsed source for WEB source kinds (`_WEB_SOURCE_KINDS` = FTL/ENGARDE/FOURFENCE/DARTAGNAN/OPHARDT_HTML + http source_url) via the new `fn_find_or_create_tournament` arg `p_url_results` (migration `20260619000001` drops the prior 7-arg overload first); re-ingest overwrites, NULL (XML/EVF-API/file) preserves — `url_event` stays admin-managed, EVF-API URLs never written. Reuses ADR-076's source-decisions map + brings ADR-068's `populate_tournament_urls` inline; drilldown link works without the dispatch button. Tests N14.4–N14.8 (pytest `test_url_results_on_ingest.py`) + pgTAP 46.1–46.5. **Amended 2026-11-29 by ADR-122:** a local file with the http URL of its results page writes `url_results` (`FILE_IMPORT` joins `_WEB_SOURCE_KINDS`). | ADR-006, ADR-050, ADR-055, ADR-068, ADR-070, ADR-071, ADR-072, ADR-074, ADR-076, ADR-122 |
| [ADR-074](adr/074-no-halt-fault-resolution.md) | **Accepted** (implemented 2026-06-15, M1–M5; design §2/§5.2). No hard halt — declarative fault resolution + last-resort escalation. A domain problem is `ctx.fault(kind)`, never a halt: the `REMEDIATIONBOOK` (`dict[FaultKind → Remediation]`, RuleBook sibling) applies an inline deterministic fix (drop_bracket / skip_bracket / accept_parsed / …) so the flow always reaches `Commit`. `Escalate` plugin (Mutator/external) fires Telegram **only** per policy (`ALWAYS`/`ON_LOSS`), post-commit, informational — never blocks. Reframes (not weakens) three rules: V0-international → hard *exclusion* not halt (ADR-038); below-min → auto-drop (ADR-066); count-mismatch → fault not halt (ADR-069). **Reverses** the halt-by-exception model of ADR-050/057/067. Only infra `Abort` stops a run (retried). | ADR-038, ADR-050, ADR-057, ADR-066, ADR-067, ADR-069, ADR-059, ADR-072, ADR-073 |
| [ADR-075](adr/075-staging-report-fragment-channel.md) | **Accepted** (implemented 2026-06-16, NEW pipeline build; design [archive/legacy-2026-07/ingestion_pipeline_NEW_design.md](archive/legacy-2026-07/ingestion_pipeline_NEW_design.md) §4.1/§4.1a/§5.2a). Staging report as a first-class plugin output. Adds a **fifth Context channel** `report` (append log of `ReportFragment(plugin, kind, section, payload)`, peer to data/trace/warnings/faults) + `ctx.add_report` / `BasePlugin.report` — bypasses write-discipline, callable by **every plugin kind**. **Option B (distributed emission):** every plugin serializes its own fragment as it runs; one terminal **`StagingFormatter`** (Mutator, `effects=docs`) shapes the merged fragments into `doc/staging/<EVENT>.<ts>.md` (from `STAGING_TEMPLATE`) + `.diff.md` (reuses `three_way_diff`). Event-scoped POST_COMMIT tail (CLI seeds `_bracket_reports`; per-bracket reactor fire SKIPs it). Timestamped filenames compare reruns. **Informational/post-commit** — restores the review artifact ADR-074 removed without reintroducing drafts. `md_writer.write_for_event`/`three_way_diff.write_diff` gain a backward-compatible `timestamp` param. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§3, G19):** the `.diff.md` is written only for `md_target` `local` or `both`; Telegram still gets it from memory. **Amended 2026-11-29 by ADR-121:** the message of the post-commit flow of an event counts its committed tournaments (I115), and Git ignores the reports of an event at the top of `doc/staging/` (I117). | ADR-050, ADR-058, ADR-061, ADR-073, ADR-074, ADR-119, ADR-121 |
| [ADR-076](adr/076-pool-round-discard-and-listing-keep-rule.md) | **Accepted** (implemented 2026-06-18, NEW pipeline build). Overlapping FTL listings — fix the overlap-clobber (several rounds resolving to the same `event·weapon·gender·age_category` overwrote each other via delete-reimport). **Rule 1:** drop pools-only rounds (no DE/Tableau) on the from-URL path (`_ftl_has_direct_elimination`, extends ADR-067 to FTL JSON) + accurate skip reasons (an `ELIMINACJE` round is a pools-only qualifier, not "DE/amateur/junior"). **Rule 2 (keep-rule, `_resolve_sources`):** one source per category — a dedicated single listing beats a BRACKET; else the smaller BRACKET wins; `Commit` honours a per-listing `commit_cats` allow-set so no category is double-written. Set-aside duplicates are **flagged** (never stalled, never merged — incomparable place numbers). Discovered rounds + status persist on **`tbl_event.json_ingest_sources`** (display-only, never scored) + admin **`json_source_overrides`** (`fn_set_event_source_override`, on `vw_calendar`); the event accordion shows committed/dropped/skipped rows with a skip/process toggle + **Re-ingest** button (`ingest-event.yml`, ADR-041). Dry-run validated on PPW3 (drop+flag) / PPW4 / PPW5 (clean). **Amended 2026-11-04 (closing plan rev 5, G65 R2):** Rule 1's check reads the page's round links (`ftl.has_direct_elimination`, shared with the international route); a `/tableaus/scores/…` round is the DE, the word alone is not a round (FTL.DE.03–05). | ADR-014, ADR-022, ADR-025, ADR-067, ADR-006, ADR-041, ADR-075 |
| [ADR-077](adr/077-event-lifecycle-season-skeletons.md) | **Accepted** (2026-06-28). **§3 amended by ADR-091** (2026-09-06): skeleton provisioning narrows to events nobody discovers for us — PEW, IMEW and DMEW leave the set; PPW, MPW and MSW stay. Event lifecycle, season-skeleton provisioning & CERT→PROD calendar promotion. **(1) Canonical 8-state lifecycle** (`CREATED, PLANNED, SCHEDULED, CHANGED, IN_PROGRESS, SCORED, COMPLETED, CANCELLED`) with `fn_validate_event_transition` (migration `20250301000003` + `20260425000005`) as the single source of truth; the DB enum == the frontend `EventStatus` type; full 8×8 transition matrix + universal `*→CREATED` reset documented. **(2) Two axes:** lifecycle (`enum_status`) is distinct from score-provenance (`enum_source_status` ENGINE_COMPUTED/EVF_PUBLISHED, ADR-053); `EVF_PUBLISHED` is NOT a lifecycle status. **(3) Childless skeletons** restored as ADR-025 doctrine (tournaments created on-the-fly at ingestion; `20260627000003` removed `_fn_create_skeleton_children`). **(4) URL-primary ingestion** — "Awaiting results" (PLANNED+past+empty) is the canonical pre-ingest state; IN_PROGRESS demoted to legacy-XML; re-ingest is the default correction; Telegram lifecycle commands retained as escape hatch. **(5) Env data-flow** refines ADR-036: CERT is the sole id-allocator (ingestion CERT-first), PROD/LOCAL receive-only, ids identical across all three; empty-calendar provisioning is the single sanctioned CERT→PROD upward hop, bounded by the childless guard. `fn_promote_season_skeleton` (explicit ids + setval; guards childless/not-active/schema-parity/idempotent) + `fn_delete_season_skeleton` (childless+not-active) via `promote-season.yml` + dispatch-workflow Edge Fn (ADR-041). **(6) Coherence fixes:** `eventStatus.ts` BASE gains CREATED/SCORED (+locale keys); EventManager dropdown becomes validator-aware; `fn_revert_season_init` guard widened from `status<>'CREATED'` to "no child tournaments". **(7) Admin-UI** state-derived ⬆ Promote/✓ On PROD button on the SeasonManager row (dualEnv only). Narrows ADR-050's supersession of ADR-025 to the ingestion mechanism only. **Amended 2026-08-28:** the CERT→PROD calendar promotion now carries the PLANNING half of the lifecycle (`CREATED→PLANNED`, `→CANCELLED`) while the results half stays with `promote_event`; withholding it had left `PPW1-2026-2027` hidden from PROD's public calendar with 14 live registrations. `SCHEDULED` and `CHANGED` are retired — documented here as set by the EVF sync, never implemented, zero rows ever — and what `CHANGED` was meant to flag becomes a moved-date pill anchored to the new `dt_start_first_published`. Operational reference: `doc/handbook/reference/event-status-lifecycle.html`. **Amended 2026-10-03 by [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md):** IN_PROGRESS lasts until every scheduled individual listing is final and the end date has passed, and COMPLETED is then set by rule on CERT and PROD (promote, daily close); results are replayed on PROD, not copied; fencer ids are identical on all three environments. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§1):** a listing is final by its results engine's answer, not FTL's row alone. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§3):** the CERT status is set inside the ingest's one apply; a run with nothing final writes nothing. **Amended 2026-11-01 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§4, release 3):** the results sync sets no status of its own; a cycle's ingest and promote set it as a manual run does. | ADR-025, ADR-028, ADR-036, ADR-039, ADR-041, ADR-044, ADR-050, ADR-053, ADR-054, ADR-073, ADR-076, ADR-108, ADR-119 |
| [ADR-078](adr/078-gdpr-data-handling.md) | **Draft.** GDPR data handling & data-subject rights — controller (SPWS) / processor (Supabase, DPA + EU region); lawful-basis split (legitimate interest 6(1)(f) for the ranking / contract 6(1)(b) for the entry); Art. 12–22 rights matrix (rectification = the BY reconciliation flow); erasure by irreversible **anonymise-and-keep** (Recital 26, *not* reversible pseudonymisation) + small-field suppression escalation; abuse defence (Art. 12(5) refuse/charge repetitive + Art. 17(3)(e) salted-hash log); Art. 32 proportionate security (TLS + at-rest + RLS + MFA, no app-level field encryption); email in GoTrue not `tbl_fencer`; ROPA; consent-vs-acknowledgment framing; organizer as recipient; Polish UODO. PCI out of scope (display-only bank transfer). **Elaborate legal document** — hyperlinked article-level citations to the operative law (EUR-Lex / gdpr-info.eu / ISAP) + WP216 anonymisation guidance + a mermaid erasure flow. **Amended 2026-08-17:** §1 personal-data inventory corrected — the "payment reference + paid/unpaid status" row is **removed** (no such column exists; payment is display-only bank transfer, per this ADR's own Context and ADR-079 §§4–5), email and the salted email hash are marked provisioned-but-not-collected, and the club row is corrected to record that the value is discarded in the browser and never reaches the seed file. A Status column now states, per element, whether it is actually collected. No decision changed. **Amended 2026-08-28:** §1 gains the edit handle (`uuid_edit_token` — random, unlinked to any person, never returned by a public projection, so not personal data), and the Art. 16 rectification row now records that correction is **self-service and immediate** before the event via `fn_update_registration`, not only reconciliation at ingestion. **Amended 2026-10-07 by [ADR-112](adr/112-pzsz-start-lists-are-stored-inputs.md):** §1 gains the PZSz start-list starters (printed name and birth year, taken from pzszerm.pl — Art. 14), stored on CERT only in `tbl_pzsz_start_list`, `service_role` only, kept until the event's season is no longer active. | spec §5.2, ADR-079, ADR-080, ADR-112 |
| [ADR-079](adr/079-event-self-registration-identity.md) | **Accepted** (signed off 2026-10-31; Phases 4/5, the optional magic-link email, deferred). Event self-registration & identity resolution — **read-only invariant on `tbl_fencer`** (form writes only ephemeral `tbl_registration`; reconciliation runs at ingestion, declared BY replaces estimation); Model B tuple gate (anonymous on exact Surname+Name+BY, else one-time email = friction not identity, no account); **confirmed-BY-sacrosanct** matrix; impersonation hardening via **venue-level in-person payment check** (not a software payment gate — corrected 2026-07-04, this system does not track payment completion) + results-based ranking; `tbl_registration` as rows not a JSON file (concurrency/RLS/GDPR). New `tbl_event` fields + entry-list. **Amended 2026-08-17:** the Model B email gate on non-exact paths is removed — an unmatched fencer registers with `id_fencer` NULL (the read-only invariant, BY matrix and impersonation defences are untouched; §4 already held email to be "friction + accountability, never load-bearing for integrity"); `register.html` receives PROD credentials only, correcting a §7(c) gap under which every public registration was written to CERT. Open item 1 **resolved 2026-08-17** by migration `20260817000001` (partial unique index `uq_registration_unmatched_identity` + branched upsert in `fn_create_registration`; pgTAP 49.28–49.31). **Amended 2026-08-28:** three defects found while PPW1-2026-2027 was live, and one new public path. Declared names are stored whitespace-normalised (`trg_trim_registration_names`, migration `20260828000001`) — the form validated with `.trim()` but submitted the raw string, so two of the first fourteen PROD entries carried trailing spaces; the FTL seed file and dedupe were never affected. The matched and unmatched branches, which arbitrate on different keys, now absorb each other's twin (`20260828000002`), so one entrant holds one row per event whichever branch writes it, with promotion preferred over delete-and-insert so the consent stamp survives. And a fencer may now correct a submitted declaration: `uuid_edit_token` + `fn_update_registration` (`20260828000003`) update by primary key, so the declared name and birth year — which the create path treats as the identity of an unmatched entrant, and so cannot change without inserting a second row — become correctable. The handle is short-lived and deliberately not persisted; re-submitting the declared tuple rotates it, which is how a returning fencer obtains one. `localStorage` persistence was rejected: it bound the capability to one origin and one device, to defend a birth year that `fn_match_registration_fencer` already answers per-year before any write. Still open: `txt_club` to the seed file (a `CONSENT_VERSION` bump), post-deadline acceptance, and three new items — a rate limit (§4's unbuilt defence (d)), a birth-year challenge gated on non-estimated stored years, and an audit trail for edits. **Amended 2026-10-03:** a linked registration carries its fencer's roster name, diacritics and case included, through every path that links or edits it, and follows a rename of the fencer (migration `20261003000015`, two triggers; pgTAP 101 REGNAME.01–09). **Amended 2026-11-21 (FR-167):** an unlinked registration's name is stored in one form — surname in capitals, given name in the organizer's files' title case — by the form and by `trg_trim_registration_names`; a title (dr, ddr, prof, ing, mag, mgr, dipl-ing, doc) is kept in front of the surname and ignored by every name comparison; when nobody matches and the surname box holds a known given name while the given-name box does not, the form asks once whether the fields are reversed (known names: the fencer table live plus the EVF ranking's in `tbl_common_given_name`, refreshed monthly; a visitor gets two yes/no answers only); the newcomer's name check offers „Popraw”. A spelling question was not built, on measurement. Migrations `20261121000001`–`02`; RFNAME.01–27. **Amended 2026-11-21, release 2 (FR-168):** a declared birth year lies inside its season's range, this year − 120 to the season's later year − 30, computed on every use (`fn_registration_birth_year_bounds`); the form offers it as a decade grid and the table refuses any other year on every write path (`trg_registration_birth_year_range`, migration `20261121000003`); RFYEAR.01–10. **Amended 2026-11-21, release 3 (FR-169):** the entrant declares a country from a pick-list of the 207 fencing codes, Polska chosen at the start; `tbl_registration.txt_country` refers to `tbl_fencing_country` and every write path carries it (migrations `20261121000004`, `20261121000005`); the entry list shows the flag alone and a „Kraj” filter of the codes present, both only when an entry has a country; consent `v1.2`; RFCTRY.01–27. **Amended 2026-11-22 (FR-171):** the monthly EVF ranking read (`evf-ranking-sync.yml`) also keeps each ranked fencer's EVF id, names, gender, category and country in `tbl_evf_ranking_fencer` (migration `20261122000001`), and `fill_registration_country.py` fills an entry without a country from it, by name with gender and category agreeing, never overwriting and never writing a non-fencing code; EVFCTRY.01–08. **Amended 2026-11-21, release 4 (FR-170):** a signed-in administrator edits an entry from the list („Edytuj” beside „Usuń”), every declared field, a linked entry's name locked and the roster's year shown with ≠; for a linked entry, a changed birth year (confirmed), gender and country reach the roster in the same transaction through `fn_update_registration_as_admin` (migration `20261122000003`), the country as the event season's `ADMIN` nationality, the club not copied; RFADM.01–25. **Amended 2026-11-22 by FR-173 (signed off 2026-11-22):** a name list under SURNAME (`fn_registration_name_suggestions`, at most 8 people from the roster, the EVF ranking and earlier entries; never a birth year or an id); a pick fills names, gender, country and an empty club but never the year, which stays the entrant's own; „Dalej” unchanged; `tbl_registration.txt_name_source` records how the name arrived, and the PROD → CERT copy keeps it (I28); RFAC.01–30, 34–35. **Amended 2026-11-22 by FR-174 (signed off 2026-11-22):** the EVF read also keeps each ranked fencer's place and points per weapon (`tbl_evf_ranking_place`, replaced only by a complete read) and runs when a read is due (`fn_evf_ranking_read_due`: seven days after an EVF event, the day before an EVF event with our registration, or 31 days after the last read) instead of monthly; EVFSEED.01–07, 16–22. **Amended 2026-11-22 (FR-175, signed off 2026-11-22):** an administrator switches on, per event (`tbl_event.bool_show_seed`, per environment, never mirrored), the ranking place on the entry list, read by a visitor only through `fn_registration_entry_ranks` and shown under „#” once a weapon, a category and a gender are chosen, the list then in seed order; ELRANK.01–21. **Amended 2026-11-22 (FR-176, signed off 2026-11-22):** an organiser reads the event's declared revenue (not payments) from `register.html?view=revenue&k=<key>`, answered by `fn_event_revenue_report` only to the event's live key and never with a birth year; the fee rule lives in `fn_registration_fee` (tier price, else the one-weapon fee times the weapons); a multi-weapon fee is shared equally; the page offers a printable .ods of two tabs (forecast, entries) with live formulas, and prints like it; REVFC.01–30, 32 (REVFC.31 retired). | spec §5.2, ADR-078, ADR-080, ADR-056, ADR-030 |
| [ADR-080](adr/080-clean-roster-ftl-seeding.md) | **Accepted.** §5's e-mail delivery **withdrawn 2026-09-25** and **removed from the tree 2026-10-24** (workflow, sender, `fn_mark_ftl_sent`, admin button and allowlist entry deleted; NOMAIL.01–07 fail if an outbound e-mail path returns; `ts_ftl_sent` and `txt_organizer_email` retired, not dropped; seed generation and the download page unchanged); the Telegram `send` command is removed from the bot (2026-10-03) — never commissioned, never ran, and unreachable because the association holds no registered sending identity; the capability-gated download page is the only organizer handoff. Clean-roster FTL (Fencing Time) seeding — FIE-XML `<BaseCompetitionIndividuelle>` (imported by FTL) per competition; **omit `DateNaissance`** (FTL infers category from it); per-fencer `(N)` category marker in `Prenom` (gender via structural `Sexe`, K/M dropped); mix-all pool interleave seeding across the 10 sub-rankings; predicted combined DE brackets (T=4, adjacent ascending, genders never merged); naming `<season>_<code>_<weapon>_<scope>`; on-demand organizer-email delivery (`txt_organizer_email`, generate-at-send from **all declared** registrations, no payment gate) via 3 triggers (EventManager button / deadline cron / Telegram `send <code> participants`). Round-trip validated FTL v4.5.4. Interleave seeding fully specified (exact round-robin-by-rank algorithm + worked EPEE example + preserved example XML artefacts in `doc/external_files/FTL_SRC/`).  **Amended 2026-09-12** (plan `doc/plans/ftl-xml-export-2026-09-12.html`; decided, implementation pending except the identity block): the V-cat marker moves **mid-name** (`Nom="KAMIŃSKA (1)"`) — all 20 MPW 2026 events use that form in the wild and it ingested cleanly with **zero** stored names carrying a digit or parenthesis — and its four call sites consolidate into `python/pipeline/vcat_marker.py` as a **pure refactor**, regexes deliberately not widened. **§3's combined-bracket prediction is dropped**: we emit the maximal split, one DE file per gender × category present, and the manual tells the organizer to combine freely, because we re-split by birth year on scrape-back regardless. **§4's naming is replaced** by names stating event, weapon, phase, gender and category range — MPW 2026's foil mix-all is called "Floret Mężczyzn V3, V4" while holding 25 fencers spanning V0–V4 including the women. Adds a **roster file** per weapon so an unannounced fencer is ticked in rather than typed, suppressed by `id_fencer` and only by name where exactly one fencer bears it (the naive rule would hide the 19-result MŁYNEK Janusz because a different Janusz registered). Adds **club** harvest and a **public download page** (ADR-090 shape, not a menu item). **Context correction:** the scrape does expose a club — the results JSON returns `clubs`/`club1`/`club2` and `parse_ftl_json` simply never read them, so "only name · place · country" was wrong. §2's read-only restatement is amended by ADR-093. **Amended 2026-09-13:** §(h)'s draft slug (`/pliki-startowe/`) is corrected to the one actually published (`pliki-zasilajace-xml-ftl`); the token's full find/create/rotate lifecycle moves to ADR-095. **Amended 2026-09-26:** inside a seed tier the order is now **ranking points, descending**, across all ten sub-rankings — the fixed `FV0..FV4, MV0..MV4` sequence handed the first seed of every tier to a woman because `F` sorts before `M`, and now serves only as the tie-break. The amendment states the whole seeding algorithm end to end (population → sub-ranking → true rank → tiers → order within a tier → tail → `Classement`) and carries the Polish Regulamin wording verbatim, so the regulation and the code are amended in one place. `fn_ftl_export_entries` gains `num_rank_points` (migration `20260926000001`); it publishes nothing new, since `fn_ranking_ppw` is already anon-EXECUTEable. Consequence recorded: points are field-scaled by design, so larger sub-rankings lead a tier. **Amended 2026-10-18 (ADR-115):** fencers sharing a place share a seed tier and keep the ranking's row order, not registration time, in both generators. **Amended 2026-11-21 (FR-167):** the surname goes into every file without its title; every name without a title is written byte for byte as before (RFNAME.27). **Amended 2026-11-21, release 3 (FR-169):** a Tireur's `Nation` is the entry's declared code, POL when it has none, so the files of Polish entrants are byte-identical; `Federation` stays POL (RFCTRY.22, 24–26). **Amended 2026-11-22 (FR-174, signed off 2026-11-22):** an event EVF organises is seeded by the EVF ranking (`fn_event_seed_ranks`: the place on the EVF list of the start's weapon, gender and category, of the one ranked fencer of the entry's name), every other event by ours as before; the download page names the EVF ranking and its read date; the Python generator refuses an EVF event (I29); EVFSEED.08–15, 23–25. | spec §5.2, ADR-078, ADR-079, ADR-024, ADR-065, ADR-095, ADR-115 |
| [ADR-095](adr/095-ftl-export-token-lifecycle.md) | **Draft** (proposed 2026-09-13; awaiting sign-off). **FTL export token lifecycle stays admin-assisted, not self-service.** `tbl_ftl_export_token` protects the organizer export page (ADR-080(h)/ADR-090), but no canonical documentation of its lifecycle existed anywhere outside session-scratch `doc/plans/` pages, and ADR-080(h) itself cited a slug that was never published. This ADR is the detailed, self-contained reference: the schema and its `auth.role() = 'authenticated'` grant (reusing ADR-083's pattern), why the token rides in the URL and is never written into either page's markup (`FtlExportElement.svelte`'s `accessToken` derivation), the two live URL templates (interim `register.html?view=export&k=…` and permanent `weteraniszermierki.pl/pliki-zasilajace-xml-ftl/?k=…`, page id 13505), and the full worked procedure for finding the current link, minting a token for a new organizer, and rotating/revoking one (composed via `.claude/skills/ftl-token-rotate/SKILL.md`, executed through `scripts/cloud-sql.sh`). Decision: stay manual for now — only one token issued to date, and building a self-service admin screen is deferred, not rejected. **Open:** a future admin UI needs no new RPC (the RLS already permits direct `authenticated` reads/writes, mirroring `fetchIdentityProposals`); precedent to copy is `IdentityProposals.svelte`/`BirthYearReview.svelte` (ADR-093). Documentation-only — no code or test changes. **Amended 2026-11-22 (FR-176, signed off 2026-11-22):** a second kind of key, `tbl_event_report_token`, per event, created and replaced by a signed-in administrator in the event form or from the event card (`fn_issue_event_report_token`); replacing stamps `ts_revoked`, one live key per event; the FTL token is unchanged; REVFC.01–03, 26–29. | ADR-080, ADR-090, ADR-083, ADR-093 |
| [ADR-096](adr/096-no-bracket-stubs-before-results.md) | **Accepted (2026-09-13). A `CREATED`/`PLANNED` event carries event-level facts only; a bracket is created by results ingestion, never by calendar discovery.** Fixes the EVF Sync failure of 2026-09-10 (`idx_tournament_code` violation on a duplicate `PEW13es-2026-2027-V2-M-EPEE`), traced to the calendar ingest's weapon-loop stub `INSERT` — one placeholder `tbl_tournament` row per weapon × gender at every sync, hardcoded V2 — which every original justification had expired (the dedup marker it served is gone; `arr_weapons` now carries the weapon facts it existed to hold) and whose predicted shape was always wrong (a real EVF weekend ends with 10–23 brackets across V1–V4, not 2–6 at V2). Worse than a shape mismatch: the stub loop ran on **every** sync for every pre-terminal event, not only new ones, so a real results-backed bracket kept acquiring duplicate stub siblings that then collided with it at the next renumber. The 2-arg `fn_ingest_evf_calendar`'s stub `INSERT` is deleted outright; `fn_rebuild_tournament_codes` becomes the ADR-046 canonical-code formula's one shared implementation (used by both `fn_update_event` and `fn_ingest_evf_calendar_identity_v1`, which had each carried an independent, drifting copy), hardened to park every child before rebuilding any of them; `fn_prune_bracket_stubs()` removes the stubs already provisioned (154 CERT rows / 82 PROD rows measured), called from the migration and from `seed_post_backfill.sql` per the ADR-036 fresh-bootstrap ordering fix. Deployed and verified the same day: the migration ran on CERT and PROD via the standard release pipeline, a manually re-run **EVF Calendar + Results Sync** completed with zero errors (Athens synced at `PEW13es-2026-2027`, `0 new, 18 already in CERT`), and a direct query confirmed all 31 non-terminal events on both CERT and PROD hold zero child tournaments. A uniqueness index on the bracket's natural key was considered and deliberately not added: at least four pre-existing pgTAP fixtures deliberately share one throwaway event across several synthetic tournaments at the same tuple, and the fix above removes the defect without touching that convention. Amends ADR-028 §Calendar Scraping and ADR-046; relates to ADR-091 (the same ruling one layer up, for events) and ADR-081 (whose CREATE path was already childless and needed no change). | ADR-028, ADR-046, ADR-091, ADR-081, ADR-083 |
| [ADR-097](adr/097-scoring-governance-lock-and-privileged-revision.md) | **Accepted (drafted 2026-09-19, signed off 2026-09-19). A season's scoring configuration locks itself on its first scored result; the only way to revise a locked season is a privileged, audited procedure reachable outside the Admin web session entirely.** `tbl_season.ts_scoring_locked_at` is set transactionally by the season's first score; `fn_import_scoring_config`'s field-level guard (resolved new value vs. currently stored value, not a whole-function gate — verified necessary so the EVF-toggle-only resend keeps working) rejects a change to any governed field while locked, backstopped by role-based (`current_user <> 'authenticated'`) triggers on direct table writes. `fn_revise_and_rescore_season` is the one function in this codebase revoked from `authenticated` as well as `anon`/`PUBLIC` — reachable only as `postgres`/`service_role` via `docker exec`/`scripts/cloud-sql.sh`, never through PostgREST. It applies a new configuration with no lock check, records an append-only `tbl_scoring_config_revision` row (actor, reason, optional board reference), rescores every already-scored tournament, and asserts every result now references the new revision before returning — a mismatch raises and the whole call, including the revision's own `INSERT` and its activation, rolls back atomically. The shared write mechanics (`fn_apply_scoring_config_write`) are extracted once rather than duplicated, matching ADR-096's own fix for the same class of drift. Verified on LOCAL: 1086 pgTAP assertions pass, and a manual privileged-revision run against a scratch fixture moved a stored score (78.00 → 3060.00) and correctly left an unaffected result's score untouched. Extends ADR-042/ADR-045's dispatcher pattern to the scoring engine. **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** the engine is governed per tournament type (`tbl_scoring_type_config.id_scoring_engine`, NULL = the season's engine), exported as `type_engines`, locked, written by the revision path and snapshotted. **Amended 2026-10-02:** the revision rescores only the tournaments that have results (`20261002000005`; REV.EMPTY.01–02); a SCORED tournament without results had made every locked season unrevisable. | ADR-042, ADR-045, ADR-083, ADR-096 |
| [ADR-098](adr/098-ranking-schema-v2-and-generalized-ranking-rpc.md) | **Accepted (drafted 2026-09-19, signed off 2026-09-19). Season Scoring Rules gain a versioned `schema_version: 2` shape (three sections — `spws`, `evf_fie`, `pzsz` — aggregating into exactly two display groups) read by one new function, `fn_ranking_rules_canonical`, which validates as it goes (unknown type, both/neither best-or-always, non-positive best, conflicting display-group assignment, double-counted type within a view) and understands the original ADR-006 shape too via a frozen legacy adapter.** The adapter accounts for a live discovery: schema v1's `international` array duplicates `domestic`'s own `PPW`/`MPW` buckets verbatim alongside the genuinely-international one (that is how `fn_ranking_kadra`'s existing JSONB path produces a correct `ppw_total` from `international` alone), so the adapter drops any `international` bucket already wholly covered by `domestic` or `evf_plus_total` would double-count. `fn_ranking_full`, a fourth instance of the ADR-042/045 per-engine dispatch pattern, generalizes the existing `bucket_results`/`selected`/`totals` aggregation from a hardcoded two-group split to N groups; PPS/MPS carry-over is excluded from both engine bodies regardless of section membership (design §07: begins disabled). Neither `fn_ranking_ppw`, `fn_ranking_kadra`, `fn_fencer_scores_rolling` nor any of their four per-engine bodies is touched, and the real `SPWS-2026-2027` row is deliberately not cut over to schema v2 yet — the live frontend still calls the untouched old functions against it, and that cutover waits for design step 7's frontend migration. `tbl_scoring_config.enum_default_ranking_mode` joins the ADR-097 governance lock in the same migration, closing a flag that ADR left open. A second live finding: a brand-new function gets `EXECUTE=PUBLIC` from Postgres on creation regardless of ADR-083's default-privilege change (which only ever removed a stale custom default-ACL entry, never touched the standard implicit `PUBLIC` grant) — caught by the anon-allowlist test, not assumed away. Verified on LOCAL: 1100 pgTAP assertions pass, and a direct comparison against real `SPWS-2024-2025`/`SPWS-2025-2026` seed data shows `fn_ranking_full` agrees with `fn_ranking_ppw`/`fn_ranking_kadra` exactly across every weapon/gender/category combination with results, except V0 — where `fn_ranking_kadra`'s own documented early return, not a defect, accounts for the difference. **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** the Season Scoring Rules gain `entry_types`; with `["PPW","MPW"]` (2026/2027) `fn_ranking_full_*` admits only fencers with a PPW/MPW start in the ranking's window. **Amended 2026-09-28 (write-time validation; signed off 2026-09-28):** `fn_import_scoring_config` refuses a CHANGED original-shape rule set with a type outside its pool, a type in two buckets or a bucket without exactly one of best ≥ 1 or always (`fn_validate_ranking_rules_write`, migration `20260928000002`); an unchanged resend passes and how stored rules are read is unchanged. **Amended 2026-10-18 (ADR-115):** the `rank` the ranking functions return is a shared place (`RANK()`), not a row count, and a shared place lists alphabetically; totals and buckets are unchanged. | ADR-006, ADR-042, ADR-045, ADR-021, ADR-097, ADR-096, ADR-083, ADR-115 |
| [ADR-099](adr/099-ranking-publication-boundary.md) | **Accepted (drafted 2026-09-19, signed off 2026-09-19). An immutable per-season publication capability, checked once, in one function.** `tbl_season.enum_ranking_publication` (`PPW_ONLY`\|`FULL`, `NOT NULL DEFAULT 'FULL'`) is backfilled to `PPW_ONLY` for the three spreadsheet-derived seasons (`SPWS-2023-2024`–`SPWS-2025-2026`, which reproduce Excel-era PPW-only publication and never represented an official combined ranking); `SPWS-2026-2027` stays at its default, `FULL`. A column-scoped `BEFORE UPDATE` trigger (`fn_guard_season_publication_immutable`) rejects any later change to this one column, from any role — deliberately stricter than the ADR-097 scoring lock's guards, which carry a role exemption this one does not, because publication capability is never legitimately changed after the fact the way a lock-governed scoring field is. `fn_ranking_full` (ADR-098) reads the capability first and `RAISE EXCEPTION`s with the searchable phrase "historical ranking publication boundary" before any aggregation runs if `PPW_ONLY`; `fn_ranking_ppw`, `fn_ranking_kadra` and every other existing read path are untouched, so a `PPW_ONLY` season's own PPW ranking and its underlying EVF/FIE data keep working and remain visible exactly as today — only the new combined-view RPC is restricted. A live discovery while implementing this: migrations run before the ADR-036 seed dump, so the migration's own historical backfill (correct for CERT/PROD) is silently overwritten on a fresh LOCAL/CI bootstrap when the seed's `INSERT INTO tbl_season` statements recreate the four real seasons at the column default — fixed by adding the column to the seed's own `INSERT` statements directly, since a seed-side `UPDATE` would trip the same immutability trigger the migration just created (the same "migrations run before the seed dump" shape ADR-086/089/091/096 already document). Supersedes ADR-017's historical PPW/+EVF presentation rule per the design's own §12 note. Frontend enforcement (season selection normalizing to PPW, the Ranking/PPW switch disappearing, drilldown/export/deep-link constraints) is explicitly deferred to design step 7, the same step that wires the live frontend onto `fn_ranking_full` in the first place. Verified on LOCAL: 1110 pgTAP assertions pass, and the real `SPWS-2025-2026` season is confirmed to raise the boundary message from `fn_ranking_full` while `fn_ranking_kadra`/`fn_ranking_ppw` continue returning their usual rows for it unchanged. | ADR-098, ADR-097, ADR-036, ADR-017 |
| [ADR-100](adr/100-pzsz-senior-result-ingestion.md) | **Accepted (drafted 2026-09-19, signed off 2026-09-20). A senior-field bracket is a tournament label, not a veteran category; matching for it is a third, stricter policy.** `enum_age_category` gains `SENIOR` as a tournament-level-only label (own migration — a new enum value cannot be used in the transaction that adds it); a `CHECK` constraint keeps `SENIOR` out of `tbl_result.enum_source_age_category`, the column that already carries a per-row category override (ADR-056). `Flow.INGEST_PZSZ_SENIOR` reuses `ParseSource`/`ValidateIR`/`ResolveEvent`/`ValidateCounts` unchanged and drops the pool-splitting steps that do not apply — a PZSz field is never split into several tournaments, it is one `SENIOR` tournament per weapon/gender with each row carrying its own V-cat. `ResolveFencers` activates its `intake` param (carried unused since ADR-070) for the first time: Phase B gains a third outcome, `PENDING` — a fuzzy candidate too uncertain to auto-link is queued for Admin review via a new `tbl_pzsz_match_review` table (modeled on `tbl_registration_identity_override`'s shape, not `tbl_match_candidate`, which requires an already-committed result and cannot represent "a candidate exists but nothing is written yet") — rather than linked (`DOMESTIC` policy) or silently excluded. `CommitPzszSenior` sets `int_participant_count` to the full source field size directly and unconditionally before any row is written (`fn_ingest_tournament_results` refuses an empty results array, so a bracket where everyone is queued for review could otherwise never record its true size) and never renumbers a matched veteran's original place. Two live discoveries corrected the plan during implementation: the "no historical scoring" boundary is not a fail-closed ingestion-time gate — step 4's `fn_sync_scoring_type_config` trigger already configures PPS/MPS on every season including all three real historical ones, so the actual boundary is that a historical season's `json_ranking_rules` never names PPS/MPS in any bucket; and `db.set_tournament_participant_count` had to be added as a standalone call, since the existing participant-count override on `fn_ingest_tournament_results` cannot fire with zero rows to write. PZSz bracket auto-discovery (deriving weapon/gender from an FTL event without a verified naming convention to decode) is deliberately deferred — a new, narrower CLI entry point takes weapon/gender as the caller's own instead of guessing. Verified on LOCAL: 1123 pgTAP assertions and 1284 pytest cases pass; a live run against the real `PPS1e-2026-2027` calendar event and a real veteran fencer confirmed the full chain end-to-end — `int_participant_count=107` from a 107-competitor field, the matched veteran's original place (34) preserved with `enum_source_age_category='V2'` correctly derived, 8 uncertain matches queued rather than linked or dropped, and the approve/reject RPCs behaving correctly with `int_participant_count` unaffected by either decision. **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** from 2026/2027 a senior result also records K = N, m = place and b from the full senior field, and the review queue keeps b; PPS/MPS stay on EVF classic, which does not read them. **Amended 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** K, m and b are removed — `CommitPzszSenior` no longer writes them, `tbl_pzsz_match_review.int_below_count` is dropped and `fn_queue_pzsz_match_review` returns to five parameters; PPS/MPS stay on EVF classic. **Amended 2026-10-06 by ADR-111:** a PZSz row is kept only on surname, first name and the birth year from the PZSz start list; the fuzzy link and the review queue are no longer used; nobody matched → the event is closed. | ADR-056, ADR-098, ADR-099 |
| [ADR-101](adr/101-ranking-ppw-public-ui-and-publication-boundary.md) | **Accepted (drafted 2026-09-20, signed off 2026-09-20). The public ranking switch is Ranking / PPW; publication capability is read, not re-decided, by the UI.** The frontend cuts over from `fn_ranking_kadra` to `fn_ranking_full` (ADR-098): `RankingMode` renames `'KADRA'`→`'RANKING'` everywhere, and `fetchSeasons()` gains `enum_ranking_publication` (ADR-099) with no new round-trip. A `PPW_ONLY` season forces PPW and hides the switch entirely before any fetch fires — presentation of a capability the backend (`fn_ranking_full`'s own exception) already enforces, never the sole authority. The season's `default_ranking_mode` is read by reusing the already anon-executable `fn_export_scoring_config`, not a new RPC. V0's three duplicated ranking-disable guards are deleted outright (no remaining reason to disable Ranking for V0). Two independent request-generation counters (`rankingGen`, `drilldownGen`) guard async ranking/drilldown loads — a deliberate deviation from the plan's single-counter sketch, since a shared counter would let an unrelated drilldown open discard an in-flight ranklist load. `DrilldownModal`'s EVF+ bars split orange (EVF/FIE)/red (PZSz, ADR-100) by provenance only, no new subtotal. `ScoringConfig.engine` is renamed `carryover_engine`, the last ambiguous frontend site for that name. Three corrections made during implementation: a demo-mode-only Svelte reactivity loop (`initDemo()` both read and wrote `filters` inside one synchronous `$effect`, fixed via `untrack()`); a pre-existing custom-element boolean-attribute gap (`<spws-ranklist demo>` reflected as a falsy `""` string, unmasked once the reactivity loop was fixed, fixed by declaring `demo` as a typed `Boolean` custom-element prop); and `initDemo()` never having called `loadRanking()`, leaving Ranking-mode demo rows empty. A pre-existing, unrelated bug was also fixed: `DrilldownModal`'s legacy chart branch silently dropped MSW/PSW/PPS/MPS scores, handling only MEW/PEW. Frontend-only — no new pgTAP. Verified on LOCAL via a live browser walkthrough of design §09 scenario E (FULL↔PPW_ONLY season switching, mode toggle, drilldown) plus 912 Vitest and 11 Playwright (7 existing + 4 new) cases passing. | ADR-042, ADR-045, ADR-098, ADR-099, ADR-100 |
| [ADR-102](adr/102-published-pages-share-one-scoring-module.md) | **Accepted (proposed 2026-09-20, signed off 2026-09-28). The two published static pages stop carrying their own copies of the scoring formula and read the season's parameters instead.** The formula existed in THREE independent browser-JavaScript implementations — the calculator, its byte-identical WordPress copy, and the ADR-092 annex — which had already drifted (the annex refused fields below 4; the calculator accepted N=1) with nothing comparing them to each other or to the database. All three now carry a generated build artefact of `frontend/src/lib/scoring.ts`, written between fixed markers by `frontend/scripts/build-scoring-pages.mjs`, whose `--check` is a `scripts/preflight.sh` gate; the formula therefore lives in exactly two places, that module and the SQL strategies, pinned by 27 Vitest cases whose expectations are derived from `fn_score_by_engine` rather than written by hand. New anon-executable `fn_public_scoring_params(season_code)` publishes one season's engine code and label plus its own base and podium coefficients, with `base_slope`/`de_round` reported SEPARATELY (two unrelated tens); NULL means the active season, so the calculator follows the active season while the annex passes `SPWS-2026-2027` and stays pinned to it — a regulation annex that silently re-rendered under the same title at a season roll-over would no longer be the document it declares itself to be. Because the numbers come from `tbl_scoring_config`, a pre-lock Admin edit reaches engine, calculator and annex alike, and ADR-097's lock freezes all three at once: the database lock is the only lock. Supersedes ADR-085 §3 — its intent (driven by the ranklist engine) is met while its mechanism (delete the page and plan test 8.88) is reversed: nothing is deleted and `assets.test.ts` keeps its three-way byte-identity assertion. `fn_preview_tournament_score` stays revoked from anon (it takes an `id_tournament` neither page has); the grant landed in both allowlist copies at once. Credentials are embedded via a hidden `#spws-env` element rewritten by `release.yml` from GitHub Secrets, as `index.html` and `register.html` already are — LOCAL placeholders committed, guarded by the existing no-localhost-in-dist check. The pages now require network access and say so; `WP-instrukcja-wgrania.txt` no longer promises otherwise. Two defects surfaced only by opening the pages in a browser after every unit test, pgTAP assertion and type check was green: a dangling comment terminator from the generator's marker constant, and a null dereference on the first render that made each page show its startup banner and never fetch. +9 pgTAP (SS26.CALC.01–09, `supabase/tests/82_published_page_params.sql`). **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** `scoring.ts` gains the new engine and loses field-scaled; `fn_public_scoring_params` returns one row per type under the same name and argument. **Amended 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** `scoring.ts` implements `SPWS_EVF_JOINED_V1_2026_2027` and `scoreBracket` (the whole-bracket cap, mirroring `fn_score_joined_bracket`) and loses place-and-medal; `fn_public_scoring_params` keeps its name, shape and grants. **Amended 2026-10-04** (ADR-090 amendment 2026-10-03): the generator also writes an `embed/` copy of each page — the `SPWS-EMBED:OMIT` blocks dropped, a bridge script added, the module block byte for byte, guarded by `--check` — and no longer a WordPress upload copy. | ADR-083, ADR-085, ADR-092, ADR-097, ADR-066 |
| [ADR-103](adr/103-spws-place-medal-engine-per-type.md) | **Accepted (signed off 2026-09-28); §6 superseded 2026-10-04 by ADR-110. SPWS 2026/2027 — place-and-medal engine per tournament type, joined brackets scored whole, ranking entered through PPW/MPW.** New released strategy `SPWS_PLACE_MEDAL_V1_2026_2027` with three ranges by the whole bracket's N: N ≤ 3 → N − p + 1 (TABLE); 4–31 → log₂N + 3.5 × fencers strictly below + medal 13/7/3 × ∛K when m ≤ 3 and K > m (PLACE_MEDAL); N ≥ 32 → `fn_score_evf_classic_v1_2025_2026` with the season's EVF settings, no category medal (EVF_CLASSIC). The engine is assigned per tournament type (`tbl_scoring_type_config.id_scoring_engine`, NULL = the season's engine): 2026/2027 PPW and MPW on the new engine; PPS, MPS, PEW, MEW, MSW and PSW on EVF classic (PPS/MPS by the same-day amendment of §2); governed by the ADR-097 lock and exported as `type_engines`. `SPWS_FIELD_SCALED_V1_2026_2027` is deleted (0 revisions, 0 results on CERT/PROD) and `fn_backfill_scoring_engines` replaced. Two named joined-bracket modules paired with engines: `PER_CATEGORY_RENUMBER` (EVF classic, today's split-and-renumber) and `JOINED_BRACKET_CATEGORY_PLACE` (new engine: joined place and N, writes K, m and fencers below). `tbl_result` gains K, m, fencers below, the three new components and `enum_score_method`; −1 means "not used", enforced by CHECK, never NULL or NaN. `json_ranking_rules.entry_types = ["PPW","MPW"]` limits the 2026/2027 full ranking to fencers with a PPW/MPW start in the ranking's window. `fn_public_scoring_params` returns one row per type; the annex becomes the 64 × 64 table and the calculator gains the joined mode. Crossing 31 → 32 costs existing fencers 3.5–44.9 points, stated in §8 ust. 8. **Superseded in part 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** the place-and-medal strategy (§1), K, m, b and the field/below/medal components (§5) and their writing in §4 are removed before any result was scored with them; §2, §4 and §7 amended; §3 and §6 stand. **Amended 2026-10-01 by [ADR-105](adr/105-international-results-keep-source-bracket.md):** §4 gains `SOURCE_FIELD_PLACE`, selected for every international type whatever its engine. | backend + pipeline + frontend ADR — `supabase/migrations/20260928000001_spws_place_medal_engine.sql`, `python/pipeline/joined_brackets/`, `frontend/src/lib/scoring.ts`, both public pages; amends ADR-097, ADR-098, ADR-102, ADR-092, ADR-085, ADR-049, ADR-069, ADR-100; partly supersedes ADR-024 |
| [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md) | **Accepted (signed off 2026-09-30 with the implementation plan; implemented 2026-09-30, released to CERT and PROD 2026-10-01). SPWS 2026/2027 — the place-and-medal engine and its columns are removed; EVF with a joined-bracket premium and a whole-bracket cap replaces it.** A cleanup migration first drops `SPWS_PLACE_MEDAL_V1_2026_2027`, its dispatcher branch and registry row, the six K/m/b and component columns of `tbl_result`/`tbl_result_draft`, `tbl_pzsz_match_review.int_below_count`, the PLACE_MEDAL score method and three `typ_score_breakdown` fields, behind a guard that aborts if any of them holds a value (all held −1 on LOCAL, CERT and PROD on 30 September 2026). The new released strategy `SPWS_EVF_JOINED_V1_2026_2027` scores N ≤ 3 as N − p + 1 (TABLE); a single-category bracket and any N ≥ 16 as EVF classic; every row of a joined bracket of 4–15 as EVF plus the premium max(EVF × (1 + 0.05·d), EVF + d) − EVF (EVF_JOINED), d being the category steps from the youngest category present. `fn_score_joined_bracket` caps each place at 1 point below the fencer directly ahead, of any category, before the coefficient; each category tournament stores the listing's category order in `tbl_tournament.txt_joined_order`, so the writer scores the whole bracket without reading sibling rows. Components `num_joined_premium`, `num_cap_reduction`, `int_category_steps` (−1 = not used). Ingestion refuses a joined listing with a repeated place or an uncategorised fencer. An automatic end-of-run check compares each PPW/MPW event's listings with the joining rules (`plan_brackets`), stores the verdict in `tbl_joining_check` and sends a Telegram message when it changes; it never blocks. PPW, MPW and the 2026/27 default move to the new engine; the other six types stay on EVF classic. Both public pages compute only with the new engine; the calculator loses its SPWS/EVF toggle. **Amended 2026-10-01 by [ADR-105](adr/105-international-results-keep-source-bracket.md):** international types are filed by `SOURCE_FIELD_PLACE`; the ingest RPC's count fallback no longer applies to them. | backend + pipeline + frontend ADR — cleanup and engine migrations, `python/pipeline/joined_brackets/`, `frontend/src/lib/scoring.ts`, both public pages; FR-143–FR-145; supersedes ADR-103 §1, §5 in part; amends ADR-103, ADR-102, ADR-092, ADR-085, ADR-024, ADR-100 |
| [ADR-105](adr/105-international-results-keep-source-bracket.md) | **Accepted (proposed 2026-10-01; rule and plan signed off 2026-10-01 with D1 A, D2 A, D3 A, and D4 A on 2026-10-02; text signed off 2026-10-31). International results keep the whole source bracket and their own place.** SPWS stores only its Polish fencers for PEW/MEW/MSW/PSW (ADR-038), and five paths recounted those rows as N while one renumbered the Poles: 175 of 290 international brackets on CERT, 193 on PROD (2023/24–2025/26). Rule, on every path: POL rows only, dismissed before matching; N = the whole source bracket; place = the fencer's own published place; never recounted at commit, in recompute or on promotion; the organiser's results are the source, EVF only when nothing else exists; a place above N is refused. Release 1: module `SOURCE_FIELD_PLACE` selected for international types whatever the engine; `RECOMPUTE_DOMESTIC` keeps an international result in its stored tournament with its N and place and writes the bracket as `enum_source_age_category`; migration `20261001000002`: `fn_commit_event_draft` recounts joint siblings only for PPW/MPW, `fn_ingest_tournament_results` refuses an international write with no count or a place above it. Release 2: POL pre-filter in both matchers, keyed on the tournament type so the IMEW/IMSW codes count; Stage 0 skips international events by type; the Phase 5 draft is one tournament per source bracket with N from `raw_pool_size`; an international duplicate code is refused, not merged; FTL team brackets are skipped at discovery; the event URL path refuses international events; `scrape_tournament` files an international bracket whole; a pgTAP invariant and an international section in the staging summary. Both releases ship together (D4 A). No stored row is repaired here. Tests: pytest INTL.MOD.01–06, INTL.RECOMP.01–04, INTL.POL.01–06, INTL.DRAFT.01–04, INTL.URL.01, INTL.SCRAPE.01, INTL.SCHED.01, INTL.S0.01, INTL.INV.02; pgTAP 86 INTL.RPC.01–06, 88 INTL.INV.01; SE27.ING.09 amended. **Amended 2026-10-02 (the repair path):** `fn_rollback_event_by_code` and `fn_replace_event_from_draft` replace a stored event by a draft run in one transaction, in any season (`phase5_runner --replace-event`; sign-off refuses unresolved PENDING rows); `phase5-event-runner.yml` commits a staged run on CERT or PROD with `commit_run_id`, since `promote.yml` reaches the active season only (decision P A); a trigger refuses a tournament whose type disagrees with its code and the cached multiplier follows a retype; an automatic link needs surname, first given name and a birth year fitting the category, with Polish letters folded per word; the international stage-time alias flush writes automatically linked pairs only; the Engarde competition list expands a tournament into its single-category finals, N being the placed fencers (a fencer listed without a place, DNS — did not start, DNF — did not finish, DNQ — did not qualify — is not in N) and the nationality the column headed as one; a 4fence event is read from its final classification and last-four tableau (the second bronze is 3rd and in N; a fencer who left is not in N and the places below him close up); an organiser page without a nationality column leaves the nationality blank (decision C A); `compare_evf_points` and `evf_event_completeness` check committed results and missing events against EVF; the Criterium Mondial Vétérans 2026 is added as `PEW10efs-2025-2026`. Tests: REPAIR.RB.01–09 (pgTAP 89), REPAIR.RUN.01–02, REPAIR.URL.01, TT.CODE.01–09 (pgTAP 90), TT.MULT.01–04 (pgTAP 91), 5.M2.4–5, MATCH.ID.01–08, MATCH.FOLD.01–06, NAME.CLS.01–04, INTL.ALIAS.01–02, INTL.SCHED.02–04, INTL.WPN.01, FTL.NAME.01, ENG.EVT.01–05, ENG.NAT.01–02, FOURFENCE.PLACE.01/NAT.01/BRONZE.01/CLOSE.01/NOTAB.01/EVT.01, EVF.PTS.01, EVF.CAL.01, WF.P5.01–02, DD.SECT.01–02.  **Amended 2026-10-02 by [ADR-106](adr/106-international-intake-by-identity-nationality-per-season.md) (accepted):** §1.1 and §5.1 — an international row is admitted by identity and an SPWS start, not by its printed country; N and the place are unchanged.  **Amended 2026-10-31 (signed off W1 A):** where a source states a bracket's weapon both picked from a list and typed in its title (Engarde `arme`, d'Artagnan's declared line, FencingTime `Arme`), the title's weapon wins when it names exactly one, and each override is reported; PEW Madrid 2026's “EPEE MALE 2” was declared sabre (WPN.TITLE.01–07). **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§2):** §5.2 reads the organizer registry, so IMEW is EVF's and IMSW the FIE's. **Amended 2026-11-02 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (G66 A):** 4fence's second bronze is the unplaced row whose surname is a semi-final loser's, the seed only telling namesakes apart (FOURFENCE.BRONZE.03–05), and a semi-final lost by withdrawal ("R") names its loser (G73 A, FOURFENCE.BRONZE.06–07); released 2026-11-03 (main `a6856dea`). **Amended 2026-11-04 (closing plan rev 5, G65 R1 and R2, signed "All A"):** a bracket listed on several days behind one link is final when the row of its last listed day says Finished (INTL.SCHED.04, PROMO.LIFE.03 rewritten); a pool-only round is known by the content of its results page, never by its name: a final listing whose page lists no direct-elimination round is skipped, its data never fetched, never holding the event open, by the ingest and the daily close alike (INTL.SCHED.03 rewritten, INTL.SCHED.06–07, FTL.DE.01–05, `ftl.has_direct_elimination`). **Amended 2026-11-29 by ADR-121:** the FTL_API reader finds the joint pool round of an EVF event by its results: one fencer at place 3. | FR-54, FR-115, ADR-038, ADR-049, ADR-050, ADR-056, ADR-066, ADR-072, ADR-103, ADR-104, ADR-106, ADR-119, ADR-121 |
| [ADR-106](adr/106-international-intake-by-identity-nationality-per-season.md) | **Accepted (2026-10-02, every decision made by the user: the admission rule, identity as SURNAME, first name and age category, B, N with the season lock, P A, O1 A); implemented 2026-10-02. International results are admitted by identity and SPWS participation; nationality is recorded per season and fixed for the season.** For an international event each source row is decided once: (1) identity, meaning exactly one roster fencer with the source's surname and first given name (Polish letters folded, a second given name dropped) and a birth year fitting the bracket's category (the year before the season's end allowed), who has a PPW or MPW result in any season: stored, whatever country the source prints; (2) otherwise a row printed POL is PENDING, written to the draft without a match method, and blocks sign-off until the event's override file resolves it (identity → `id_fencer`, or `match_method` EXCLUDED); the Admin scrape, the orchestrator and the EVF sync report it and store nothing; (3) everything else is rejected, never PENDING, no fencer created. Identity is exact, not a fuzzy score; an unknown birth year or two fencers who both fit are not an identity. Past seasons stay ungated. One module, `python/pipeline/international_admission.py`, serves `s6_resolve_identity`, `ResolveFencers`, `resolve_tournament_results` and the EVF sync, with the starter set from `fn_spws_starter_ids()`. Migration `20261003000001`: `tbl_result.txt_entered_for` and `tbl_result_draft.txt_entered_for` (the federation the source printed, three letters); `tbl_fencer_nationality`, one federation per fencer and season, fixed by the season's earliest-dated result with a federation and kept by a trigger on `tbl_result`; a later start printing another federation is listed in `vw_fencer_nationality_conflict`; an ADMIN entry is kept; the commit, ingest and promotion paths carry the column. The override file's `nationality` section, its Budapest file and P3.OV16–18 are removed (O1 A). Open: O2 admin correction of a recorded nationality, O3 what the season nationality decides, O4 retiring `tbl_fencer.txt_nationality`. Tests: pytest ADM.ID.01–08, ADM.ID.10–12, P3.OV19–20, NAT.EVID.01, NAT.EVID.04, INTL.INV.03 (amended); pgTAP 96 NAT.SEASON.01–06, NAT.EVID.02–03, ADM.ID.09; INTL.POL.01–06, matcher 4.15–4.18 and 4.61–4.68, P3.S6.7, REPAIR.RUN.02 amended. **Amended 2026-10-03:** the stated reason for accepting the year before the season's end year is corrected. The EVF circuit followed the season's end year in autumn 2025, and the World Championships the event's calendar year. **Amended 2026-10-17 (accepted by the user in chat):** at an FIE event (MSW, PSW, the IMSW code) a row printed POL that is exactly one roster fencer is stored without an SPWS start, and a user-confirmed, unrevoked alias (`json_user_confirmed_aliases` less `json_revoked_aliases`; D9 A) counts as identity, a merely recorded one does not; a row not printed POL still needs an SPWS start, a POL row that is not exactly one roster fencer stays PENDING, and no fencer is created. `admit()` takes `tournament_type` (no type decides as at an EVF event); the Phase 5 staging summary flags an FIE bracket with more than 4 rows of one federation and still stages it. Migration `20261017000001` corrects the roster rows MION Annalise and UIJTING Henk, keeping the old forms as aliases; migration `20261017000002` records 12 alias pairs from signed-off override files as user-confirmed, and Phase 5 sign-off confirms each override-linked pair from now on. Tests: pytest ADM.FIE.01–12; INTL.INV.02 amended. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§2):** `FIE_TYPES` is the types of the registry's FIE-like organizers, still MSW and PSW. **Amended 2026-11-01 (G41 A, signed "All as recommended"):** a row whose source repeats the name in both name cells (Engarde, d'Artagnan, 4fence, FencingTime XML) is a source exception, kept as printed and read by the same rule through the readings of the whole name; exactly one fit decides it, anything else is as before; every exception is reported, and a bracket where more than one row, and more than one in ten, breaks the norm is refused as not understood. Tests: NAME.CELLS.01–07. **Amended 2026-11-01 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (G59 A):** a fit is a fencer, not a match: each fencer counts once, however many of the printed name, its readings, identity and alias name them. Tests: IDENTITY.ONCE.01–04 (released 2026-11-01, main `b65deadb`). **Amended 2026-11-22 by FR-172 (signed off 2026-11-22):** `tbl_fencer.txt_nationality` is one spelling (POL, never PL; three capital letters only), the 20 fencers who held PL by default take the EVF ranking's country, and the monthly EVF read keeps the roster to the ranking (unique matches only, never OTH); the parity check reads POL (I26). | FR-09, FR-54, FR-147, ADR-020, ADR-035, ADR-036, ADR-038, ADR-050, ADR-056, ADR-072, ADR-093, ADR-103, ADR-105, ADR-110, ADR-111, ADR-119 |
| [ADR-108](adr/108-promote-replays-verified-cert-ingestion.md) | **Accepted (2026-10-03, signed off with `doc/plans/promote-verified-replay-2026-10-03.html`; P6 A, G1 A and G2 A the same day). Promote replays a verified CERT ingestion on PROD; CERT starts from PROD's master data with identical fencer ids.**<br>**Refresh.** Every CERT ingestion starts with a refresh from PROD: the whole roster with identical ids (renumbered in two phases by `fn_align_fencers_to`), the event's registrations without e-mail hash, edit token or consent stamp, a drained queue, and an input fingerprint.<br>**Run record and gate.** The CERT run writes `tbl_ingest_run` (implemented 2026-10-03, migration `20261003000014`): opened by `fn_ingest_run_open` before the first write with the input fingerprint (`fn_event_input_fingerprint`: schema, roster, registrations, season, lock and event parts, by person) and the roster; closed `FINISHED` or `FAILED` with each listing's hash and outcome and the master-data changes (`fn_roster_changes`). The gate (implemented 2026-10-03, `promotion/gate.py`, migration `20261003000016`) blocks promote on identity, scoring or joined-bracket issues; its database checks are `fn_promote_gate_checks`; the season lock refuses only when PROD is locked and CERT was not (G1 A); a typo-rule duplicate blocks unless confirmed birth years tell the two apart; a declaration over a confirmed year stands only when the fencer's results allow no other year, and otherwise blocks (G2 A). Plan mode (implemented 2026-10-03, `promotion/plan.py`): a recording connector reads PROD, records every write of the domestic ingestion, answers reads of its own writes from the record and gives a new fencer the CERT run's id; plan, then apply, equals the live run of PPW1 2026/27 on LOCAL. The apply (implemented 2026-10-03, migration `20261003000017`): `fn_event_result_fingerprint` is the one canonical result fingerprint, which the CERT run records; `fn_promote_event_apply` applies a plan in one transaction with row locks, the in-transaction input check, the prior check, the URL fill-blank rule and the status, raises and rolls back on any difference, always raises on a dry run, and is skipped when PROD already holds CERT's result.<br>**Promote.** It runs on the exact code and checks out the CERT run's commit, re-checks, hashes each source, plans on PROD with a recording connector, compares with CERT, dry-applies, then applies in one transaction through `fn_promote_event_apply`, checked against `fn_event_result_fingerprint`.<br>**Lifecycle.** COMPLETED requires every scheduled individual listing to be Finished and the end date to have passed (Warsaw); `event-close.yml` closes events daily. Implemented 2026-10-03 (build step 11): `promotion/lifecycle.py` applied by every domestic ingestion and carried by promote's plan; `promotion/close.py`; `fn_complete_event` takes an exact code (migration `20261003000019`); results links for IN_PROGRESS events.<br>**Carry-over and concurrency.** FK carry-over stops on results per weapon and gender. `cert-write` and `prod-write` serialise the writers, and `ingest-event.yml` refuses a domestic PROD target.<br>**Wiring.** Implemented 2026-10-03 (build step 12): `promotion/replay.py` behind `promote.yml` (resolve the run's commit, replay it in `prod-write`, export the seed as its own job); the apply as one call of PROD's service-role API (decision B, 3 Oct; the API's 8 s statement and lock timeouts, a cut-off call rolled back and refused); promote drains PROD's queue itself and compares the drained events with CERT; the per-result copy is retired; `ingest-event.yml` and the CERT drain in `cert-write`. Supersedes ADR-026's per-event mode; amends ADR-018, 025, 036, 042, 072 and 077. **Amended 2026-10-06 by ADR-111:** one route to PROD for every organizer — ingest for CERT, promote for PROD, the same ingestion; promote replays PZSz runs; EVF follows in the next plan; `ingest <code> prod` stays refused. **Amended 2026-10-07 by [ADR-112](adr/112-pzsz-start-lists-are-stored-inputs.md):** promote replays one more recorded input, the PZSz start lists, read from CERT by the run record's hashes. **Amended 2026-10-17 by [ADR-113](adr/113-ingest-and-promote-carry-every-organizer.md):** EVF and FIE events are on the route, and `ingest` runs the refresh from PROD itself. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§1):** §7's "final" is the engine's answer; an engine without one waits for the sightings rule on CERT, and promote's plan takes what the CERT run took. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§3):** the CERT ingest is the plan and one `fn_promote_event_apply`; the run keeps its prior and promote accepts PROD holding it; a skip still writes the event's record; every promote attempt lands on its CERT run (`jsonb_promote`). **Amended 2026-11-01 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§4, release 3):** §9: the results sync holds no lane; a called ingest or promote keeps its own (`cert-write`, `prod-write`, `queue: max`). **Amended 2026-11-29 by ADR-121:** one form of the hash for the two readers, and the plan operation `set_event_weapons`. Promote and the gate read PROD by the code that PROD holds. The texts of the gate name the environment of the run (I116). **Amended 2026-11-29 by ADR-122:** promote reads the same local files of listings, and a file that is absent or changed stops it. **Amended 2026-11-29 (§4–§6; I129, I132):** `fn_event_input_fingerprint` takes `p_as_code`, the run record keeps the code that its input hashed, and the gate and the apply hash PROD's part event as that code. Implemented test-first and released 2026-11-29 (main `c1964271`, CERT and PROD). | FR-86, ADR-018, ADR-025, ADR-026, ADR-036, ADR-042, ADR-072, ADR-077, ADR-086, ADR-093, ADR-097, ADR-104, ADR-105, ADR-119, ADR-121, ADR-122 |
| [ADR-109](adr/109-environments-split-by-host.md) | **Accepted (proposed and signed off 2026-10-03; implemented on LOCAL 2026-10-04; released to CERT and PROD 2026-10-04, Release run 37180095894; the operator page, step 13, is still to be written). The environments are split by host: github.io is CERT, weteraniszermierki.pl is PROD.** github.io opens on CERT only, with no CT/PD switch and a yellow TEST ribbon; `index.html` keeps the PROD pair only for the read-only promotion state. WordPress pages hold the PROD pair only. `register.html` stays PROD on the file host, without a ribbon. The github.io calculator and annex become CERT copies; their PROD copies for the WordPress frames live under `embed/`, and `release.yml` injects each environment into its own files behind a guard. Dispatches target the host's own environment. Pages still deploys before the `production` approval, under a rule: the database first, the code that uses it in the next release, and PROD approved within minutes of CERT. Rejects keeping the switch, a second Pages site, files on the WordPress hosting, and making Pages wait for PROD. Supersedes in part ADR-009 (the toggle); FR-42 retired, FR-151 added. Plan: `doc/plans/wordpress-ranking-points-table-brainstorm-2026-10-02.html`. | §2.2, ADR-009, ADR-011, ADR-041, ADR-079, ADR-085, ADR-090, ADR-092, ADR-102 |
| [ADR-110](adr/110-ranking-entry-by-roster.md) | **Accepted (signed off 2026-10-04 with D1 A, D2 A, D3 A, D4 A; implemented the same day: the audited revision ran on CERT as revision 8 and on PROD as revision 10). From 2026/2027 the fencer table is the ranking entry; everyone in it with points in the ranking's window is ranked, EVF+ points included.** A fencer enters the fencer table only through a PPW or MPW result (ADR-020); international (ADR-106) and PZSz (ADR-100) results never create one. The `SPWS-2026-2027` Season Scoring Rules carry no `entry_types`, so `fn_ranking_full` ranks every fencer with points in the window — the ranked season, plus the previous season's carried results when rolling. Fencers created before ADR-106 without a PPW/MPW start are ranked like everyone else (D2 A). The gate mechanism stays, unused (D3 A), and no new public text is added (D4 A). The season is locked (ADR-097), so the rules changed through `fn_revise_and_rescore_season` with the reason "ADR-110: ranking entry by roster (decision of 4 Oct 2026)": 0 scores changed, PPW1 2026/27's result fingerprint equal on CERT and PROD, the rolling ranking 329 → 352 rows, nobody removed and no total changed. `seed_post_backfill.sql` no longer re-applies the gate on a rebuild. Supersedes ADR-103 §6 and FR-141 (now FR-152). Tests: ROSTER.01–04 in `85_spws_evf_joined_engine.sql`; SE27.RANK.01–05 set `entry_types` themselves; ADM27.RULES.14 pins the new rules. **Amended 2026-10-17:** an administrator may also add a fencer, with a confirmed birth year, through the add-fencer migration route; since ADR-106's amendment of the same day a World Championships result printed for Poland is stored for such a fencer, and the ranking lists them. | ADR-103, ADR-020, ADR-106, ADR-100, ADR-097, ADR-108 |
| [ADR-111](adr/111-pzsz-results-admitted-by-surname-name-birth-year.md) | **Accepted (decided by the user in chat 2026-10-06); implemented, rehearsed on LOCAL and released to CERT and PROD 2026-10-06 (main `ed1df094`); the first CERT ingest met pzszerm.pl's JavaScript check. Amended 2026-10-07 by ADR-112: the start list is a stored input.** PPS and MPS are not PPW: a PZSz result is imported similarly to EVF, not exactly like it. A row is kept only when exactly one fencer in the fencer table matches its surname, first name and birth year — the year of the birth date on the PZSz start list, as FencingTimeLive carries none; everything else is skipped (no fencer, alias, birth-year change or review row). The matcher is `AdmitPzszRoster`, first a copy of the EVF admission, then changed; it replaces `ResolveFencers` in the PZSz flow. Nobody matched → nothing is written and the event is closed. One route to PROD for every organizer: ingest for CERT, promote for PROD, the same ingestion. **Amended 2026-10-17 by [ADR-113](adr/113-ingest-and-promote-carry-every-organizer.md):** EVF and FIE are on the route, and the daily close covers PZSz, EVF and FIE events. **Amended 2026-10-25 (K1 A):** a user-confirmed, unrevoked alias counts when no fencer of ours carries the name; the start list's birth year is read under our canonical name and must equal ours; a fencer is stored at most once per listing (PZSZ.ADM.09–11). | ADR-100, ADR-108, ADR-106, ADR-105, ADR-110, ADR-087 |
| [ADR-112](adr/112-pzsz-start-lists-are-stored-inputs.md) | **Accepted (decided by the user in chat 2026-10-07: Q7–Q10 all A); implemented, rehearsed on LOCAL and released to CERT and PROD 2026-10-07 (main `f2564f47`).** **PZSz start lists are stored inputs, captured while pzszerm.pl serves them.** pzszerm.pl switches a JavaScript cookie gate on and off (on 11–16 Sep, 30 Sep and from 3 Oct 2026), and the HTTP client runs no JavaScript, so a live read failed every ingest on a gated day. `tbl_pzsz_start_list` on CERT holds one insert-only row per version of each tournament's list (printed name and birth year, never the date; its hash; source `pzszerm.pl` or `saved page`), appended by `fn_pzsz_start_list_store` only when it differs from the newest for the same event, weapon and gender; `service_role` only. A daily `capture` job in `pzsz-sync.yml` purges lists outside the active season (`fn_pzsz_start_list_purge`), then stores the lists of PZSz events within 14 days of today; a gate page stops it at once. The CERT ingest captures, then reads the newest stored version; promote reads the lists from CERT by the run record's hashes and never contacts pzszerm.pl. Telegram names the `ingest` command when a list is stored for an ended event without a finished CERT run; the ingest stays the operator's (ADR-108 §2). A `store` command takes pages saved in a browser. Rejects resending until the gate opens, saved pages only, an automatic ingest, and getting past the gate. Tests: pgTAP 109.1–109.6; PZSZ.SL.03–04, PZSZ.CAP.01–05, PZSZ.ROUTE.04–07, PROMO.REPLAY.29–31, pzsz.49–53. **Amended 2026-10-21 by [ADR-116](adr/116-pzsz-calendar-browser-read-and-letter-passes.md):** §2 the daily ±14-day capture becomes a D−4..D−1 window of five runs a day in its own CERT-only workflow `pzsz-start-lists.yml` (removed from `pzsz-sync.yml`); §5 the "send the ingest" notice moves into the rewritten calendar run's single digest. **Amended 2026-10-25 (K2 A):** the window runs from D−4 to noon (Warsaw) on the event's last day, decided by the moment a scheduled run was due, because pzszerm.pl still serves the lists during the event (PPS1e, 25 October); the red alarm moves to the window's last attempt, cron `11 9` (`--last-attempt` replaces `--final-run`); PZSZ.SL.05, .07, .09–.11 rewritten, PZSZ.SL.13, WFCRON.02. | FR-157, ADR-111, ADR-108, ADR-087, ADR-078, ADR-083, ADR-100 |
| [ADR-113](adr/113-ingest-and-promote-carry-every-organizer.md) | **Accepted (decided by the user in chat 2026-10-17: Q1–Q5 all A); implemented and rehearsed on LOCAL 2026-10-17; released to CERT and PROD 2026-10-17 (Release run 39038074124).** **Ingest and promote carry every organizer's event.** `ingest <code>` (CERT) and `promote <code>` (PROD) carry SPWS, PZSz, EVF and FIE events; nothing refuses an international event any more. `_ingest_international_event_rounds` reads every result URL slot (`url_event`…`url_event_5`), or EVF's results when none is set (Q3 A), through `Flow.INGEST_INTERNATIONAL`: one tournament per source bracket with the source N and place, identity by ADR-106; a bracket with no fencer of ours is recorded as dropped. Promote replays the slots the CERT run read and fills a blank PROD slot (migration `20261017000003`). The staging report carries the international section; the daily close covers every organizer. `ingest` runs the refresh from PROD first and applies it only when it renumbers nobody and leaves nobody unpaired (Q4 A). The EVF sync writes no result (Q1 A); `scrape-tournament` writes CERT only (Q2 A); the Phase 5 runner is kept for LOCAL and past-season repairs (Q5 A). Rehearsed with MSW-2026-2027: 65 results, 21 tournaments, 2,175.53 points, the apply ending on the run's fingerprint. Tests: ROUTE.FLOW, SRC, INTL, PLAN, LIFE, CLOSE, REPORT, WRITERS, REFRESH, BOT; pgTAP ROUTE.APPLY.01–05. **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md) (D2 A):** the §7 refresh also copies the event's results links from PROD through `fn_copy_event_result_links` when PROD holds one; CALURL.20, CALURL.22. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§1–§2):** the organizer registry's route class chooses the driver and the daily close's events, and a bracket from an engine other than FTL is no longer final once published. **Amended 2026-11-01 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§4, release 3):** §7: in the sync's mode the refresh runs only when the compare found a change; a refresh that stops pauses the event. | FR-156, FR-158, ADR-108, ADR-111, ADR-105, ADR-106, ADR-086, ADR-028, ADR-117, ADR-119 |
| [ADR-114](adr/114-ranklist-whole-points-close-call-decimals.md) | **Accepted (decided by the user in chat 2026-10-18: design C, then the plan `doc/plans/ranklist-whole-points-2026-10-18.html` with S1 A and S2 A); implemented test-first; released to CERT and PROD on 2026-10-18 (main `29943732`) and checked on PROD's ranklist page: épée women V0, Ranking 2026/27 shows `71.34` · `71.31` in rows 5–6 and whole numbers elsewhere, the drilldown headline `71.3`, the ODS download the exact values.** **The main ranklist shows whole points; a decimal appears only where neighbours would look equal.** Every number in the main table is whole, a half rounding up. In the column that orders the list (Razem, Punkty), a run of neighbours showing the same whole number whose exact totals differ shows a small grey decimal (0.72 em, `#999`): one, or two when one would still look equal. Exact ties stay whole. The drilldown and the ODS download keep their decimals. Its open item 1, how equal totals are ranked, is resolved by ADR-115: they share a place, and exact ties stay whole. Mocks embedded. | FR-35, ADR-101, ADR-098, ADR-078, ADR-102, ADR-115 |
| [ADR-115](adr/115-equal-totals-share-a-place.md) | **Accepted (decided by the user in chat 2026-10-18; the plan `doc/plans/equal-totals-shared-place-2026-10-18.html` signed off with Q1–Q4 A and S1 A, seed files in the ranking's row order); implemented test-first; released to CERT and PROD on 2026-10-18 (main `180be9af`) and checked on both: every rank one more than the number of higher totals, the 19 ties sharing one place in alphabetical order, PROD's page and rules modal as on the sheet.** **Equal totals share a place; the next place skips.** A fencer's place is one more than the number of fencers with a higher total (`RANK()`), so two fencers on 16th leave no 17th (16, 16, 18). The rule covers all six ranking variants (full, PPW, Kadra × event-FK, event-code) and every season. A shared place lists alphabetically by the shown name in Polish order. The season rules modal states the rule in Polish and English. In the FTL seed files a shared place is one tier, in the ranking's row order, in both generators: `fn_ftl_export_entries` orders by the ranking's ordinality, and the Python generator carries `fn_ranking_ppw`'s rank instead of counting positions. On PROD on 2026-10-18: 19 ties, 20 fencers move up, none move down. Tests: pgTAP RANK.TIE.01–07 (`111_equal_totals_share_place.sql`), pytest and Vitest RANK.TIE.07, Vitest RANK.TIE.08. | FR-159, ADR-098, ADR-114, ADR-080, ADR-101, ADR-083, ADR-018 |
| [ADR-116](adr/116-pzsz-calendar-browser-read-and-letter-passes.md) | **Accepted** (the plan `doc/plans/pzsz-calendar-robust-rewrite-2026-10-21.html` was signed off by the user in chat on 2026-10-21, D1–D8); implemented test-first, the letter reader verified against a 29-letter corpus with zero wrong values; **released to CERT and PROD on 2026-10-22** (feature commit `c9bd4094` on `main`). **Amended 2026-10-25:** a scheduled start-list capture works on the Warsaw date it was due, so a final run GitHub starts after midnight in Warsaw still raises D−1's alarm and the day before's raises none (W2 sign-off, P6 A; PZSZ.SL.10–12). **The PZSz calendar reads past the gate with a browser engine, and reads the organizer letter in four abstaining passes.** Since 3 October 2026 pzszerm.pl has served its `pzs-m` JavaScript check and every calendar sync has gone red (ADR-087's 2026-10-06 refusal). The listing, event and tournament pages are now read with a headless browser engine (Python Playwright Chromium) that runs the page's own check script — proven live 21 October (Gdańsk men's foil, 58 fencers); no forged cookie, no driven login, no solved CAPTCHA. The run works from our CERT list, future events only, deciding six fields (`url_invitation`, `txt_location`, `dt_start`, `dt_end`, `txt_venue_address`, `num_entry_fee`) each independently and never aborting; it writes with compare-and-set (`fn_pzsz_apply_event`, three insert-only provenance tables), reports once in a single Telegram digest, and sets the exit status last — red only for a genuine fatal. The organizer letter is read structure-agnostically in two pypdf views by four passes that abstain rather than guess: pass 1 validates the city (never rewrites it), pass 2 scores every street-bearing line by a weight table and takes the venue only when it scores ≥5 and leads by ≥3 (so the payee/other-city/hotel address is never published), pass 3 the individual złoty fee, pass 4 the start and end dates (the letter wins). `url_invitation` and the fee are fill-blank-only; city, address and dates are read every run while the event is ahead. The PROD mirror overwrites `txt_venue_address` for PZSz events (CERT is their source of truth). Start-list capture moves to its own CERT-only workflow in the D−4..D−1 window, five runs a day (ADR-112 §2). Two recorded deviations from the plan: the venue-line cap is 120 not 80 (a real hall name runs 91 characters; abbreviating is guessing), and the committed golden set is PII-free shapes, not masked real letters (ADR-078 bars real letters from the public repo) — the 29-letter zero-wrong sweep is the evidence. Amends ADR-087 (§4/§7/§9) and ADR-112 (§2/§5). New: `pzsz_browser.py`, `pzsz_sources.py`, `pzsz_write_rules.py`, `pzsz_letter.py`, `20261021000001_pzsz_calendar_provenance.sql`, `20261021000002_pzsz_mirror_address_overwrite.sql`, `pzsz-start-lists.yml`, the golden set and the mutation suite. Tests: pgTAP 112.1–112.8 and 113.0–113.4; the PZSz pytest suite (255), with the golden set (12) and the ~6,000-case mutation suite (zero wrong). **Amended 2026-10-25 (P6 A):** a scheduled capture takes its day from the cron that fired, so a late run works on the day it was due (PZSZ.SL.10–12). **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** the "send the ingest" notice fires when an administrator has set `url_event` (CALURL.05). **Amended 2026-10-25 by [ADR-112](adr/112-pzsz-start-lists-are-stored-inputs.md) (K2 A):** §7's window runs to the morning of the event's last day; a list is not taken down when the event starts. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** rule 8 (the letter and fee fill-blank-only) is removed, and §6's PZSz-only address overwrite is superseded by the write-time rule for every organizer. | §8.3, FR-58, ADR-087, ADR-112, ADR-088, ADR-081, ADR-036, ADR-078, ADR-108, ADR-083, ADR-100 |
| [ADR-117](adr/117-results-links-admin-only.md) | **Accepted (signed off by the user in chat 2026-10-25, S1 A); implemented test-first; released to CERT and PROD 2026-10-25 (main `3bd13c4e`; 7 calendar pages cleared on CERT, 17 on PROD).** **Results links are set in Admin only; calendar automation writes only the organizer's letter.** No calendar automation writes `url_event` … `url_event_5`, before or after the event: the EVF sync (create, reuse, refresh, date self-heal), the PZSz create and the CERT→PROD calendar mirror, in the Python payloads and the SQL functions. The calendar writes the letter to `url_invitation` under the existing fill rules and never a calendar page. Results links come from a person: Admin, the `url_event` input of `ingest-event.yml`, or promote's fill of an empty PROD slot from the CERT run. A one-time clean-up, `fn_clear_calendar_results_links()`, ships in the same migration (`20261025000001`) and runs again from `seed_post_backfill.sql`: it clears pzszerm.pl and veteransfencing.eu event pages from the open seasons' results slots unless an admin save changed the slot to that value. The PZSz ingest notice waits for the administrator's link. Related guards: the URL ingestion refuses a link that is not an FTL schedule and a schedule that lists nothing, both before any write; `--dry-run` with `--flow` is refused. Supersedes ADR-039 rev 4 (the date gate) and rev 2 step 2; amends ADR-028, ADR-040, ADR-043, ADR-081, ADR-087, ADR-116. Tests: CALURL.01–08 and CALURL.10–19 (pytest; pgTAP `114`). **Amended 2026-10-25 (D2 A, D7 A):** the refresh before a CERT ingest copies the event's results links from PROD's Admin, a fourth source, and the PZSz notice reads PROD's link; the CERT→PROD mirror replaces a calendar page in PROD's `url_invitation` with CERT's letter (migrations `20261025000002`, `20261025000003`); CALURL.20–23. Release 2 (the D2 A and D7 A amendment) went to CERT and PROD the same day (main `09179f2c`, Release run 40204836946). **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** a newer letter on CERT reaches PROD (Madrid, Skopje); D7 A stands. **Amended 2026-10-31 by [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) (§3):** a link given with the ingest is saved after a successful read, and a refused link opens no run. | FR-48, FR-58, FR-60, ADR-039, ADR-028, ADR-040, ADR-043, ADR-081, ADR-087, ADR-116, ADR-108, ADR-113, ADR-119 |
| [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md) | **Accepted (signed off by the user in chat 2026-10-31: the field scope, rows 1–9, and S1–S3 all A); implemented test-first; released to CERT and PROD 2026-10-31 (main `179b9846`). Amended the same day (F9; released 2026-10-31, main `5c37a5ca`): PROD's time counts a person's changes only.** **Event details written on CERT reach PROD, and every calendar scraper writes them under one contract.** The nine event details are the name, dates, city, country, weapons, venue address, letter, the organizer's registration link and the fee with its currency. The CERT→PROD mirror takes all nine CERT holds when CERT wrote them later than a person last changed them on PROD (the mirror's own copies do not count, F9), keeps PROD's when a person changed them later, never clears PROD on a CERT blank (S1 A), never copies or replaces our own `register.html?event=` link, and writes no event with nothing to change (F2). On CERT every calendar scraper follows one contract: an empty field takes the source's value (an event page in the letter counts as empty); a source that changed replaces the scraper's own value; a person's value is kept and the source's different value is reported once (S2 A); a blank clears nothing; our own link is never written. EVF and every new scraper write through `fn_calendar_apply_fields` and `tbl_calendar_field_state` (S3 A); PZSz keeps its provenance and loses rule 8. Fixes F1 (the EVF ingest blanked a city and country a person set). Migration `20261031000001`. Supersedes ADR-116 §2's rule 8 and §6, and ADR-117's Madrid/Skopje sentence; amends ADR-028, ADR-043, ADR-081, ADR-086, ADR-088. Tests: CALSYNC.01–16 and 20–39 (pgTAP `117`, `118`), CALSYNC.40–50 (pytest). | FR-161, FR-160, ADR-028, ADR-043, ADR-079, ADR-081, ADR-086, ADR-087, ADR-088, ADR-089, ADR-116, ADR-117 |
| [ADR-119](adr/119-partial-ingest-promote-and-organizer-registry.md) | **Proposed (decisions D1–D14 and R1 signed by the user in chat 2026-10-31; release 1 of 3, §1, §2 and §5, built test-first and released to CERT and PROD 2026-10-31, main `87ec5348`; release 2, §3, built test-first and rehearsed on LOCAL 2026-10-31 (R2.1 C, B1–B10, G15–G18, G19, G20–G23 and G24–G27 signed), released as 2a (main `fc5e9cb3`) then 2b (main `644cbc9e`) to CERT and PROD 2026-11-01, schema fingerprint `27072e5e02eb6746b6253015d5a8ef38` on both; §4 in release 3; Accepted on the user's sign-off after release 3's first event).** **Partial ingest and promote: only final brackets, one organizer registry, one engine contract.** A run takes only final brackets and writes the event as one replace, so a multi-day event is ingested several times. A bracket is final by its engine: FTL's Finished row, Engarde's completed competition; for 4fence, Ophardt, d'Artagnan, EVF's API and a single page, the live CERT ingest waits until its content has been unchanged for 60 minutes or the end date has passed (`tbl_listing_sighting`, migration `20261031000003`), promote's plan takes what the CERT run took, the daily close takes what is published. Any "not final" skip keeps the event IN_PROGRESS. `python/pipeline/organizers.py` holds every organizer, its route class (domestic, roster, international) and its code families; no other module matches a prefix, and an unregistered event is refused by name before anything is read. Ingest and promote runs are titled with the event code. Release 2 makes the CERT ingest the plan and one `fn_promote_event_apply` (a failed ingest writes nothing; tournaments the plan does not name are deleted; nothing final writes nothing; the drain and the gate run inside the job), records every promote on its CERT run (`jsonb_promote`) and its prior (`txt_prior_fingerprint`), and lets a skip write the event's record (migrations `20261031000004`, `20261031000005`); release 3 adds the hourly `results-sync.yml`, its build sheet signed 2026-11-01, in two pushes: 3a the pause store `tbl_results_sync_event` (migration `20261101000001`, released 2026-11-01, main `bfdc158b`), 3b the sync (released 2026-11-01, main `e7f8a3a3`): `results-sync.yml` calling `ingest-event.yml` in mode `sync` and `promote.yml` quiet, the compare before the refresh, one line per cycle from an outcome job, the pause, `sync [<code>]` in Telegram, and no fencer named in a log line. Tests: FINAL.01–08, ENGINE.01–03, ROUTE.ORG.01–13, RUNNAME.01–02; pgTAP 119; release 2: CERTAPPLY.01–13, APPLY.REPLACE.01–08, APPLY.RESERVE.01–02, LEDGER.01–05, RUN.PRIOR.01–04, PROMO.REPLAY.32–33, PROMO.PLAN.14–15; pgTAP 120–122; release 3: SYNC.SEL.01–05, SYNC.DUE.01, SYNC.CYCLE.01–09, SYNC.PAUSE.01–06, SYNC.SEED.01, SYNC.PZSZ.01–04, LOG.PRIV.01–03, WFLANE.02, GAS.SYNC.01, RUNNAME.03; pgTAP 123. **Amended 2026-11-01 (G37 A, G38 A, G44 A, signed "All as recommended"):** an international PENDING row refuses its listing with `ListingRefused` of kind identity; a recorded run logs any other error by its type and frames only; §1: a competition the Engarde reader would never take, or one nobody fenced (*empty*), is never not final, and a listing not final holds its event only through the day after the end date, after which the event completes without it and the daily close names it. Tests: LOG.PRIV.04–05, STUCK.01–05 (released 2026-11-01, main d5947612). The same day (G48 A): the PROD→CERT refresh prints its head only in a GitHub Actions log; its named lines go to the report file, CERT's `staging-reports` bucket and, on a stop or a refusal, Telegram; a refusal is logged by its kind, never its text. Test: LOG.PRIV.06. Amended again 2026-11-01 (G47 A, G43 A, G50 A, G52 A): the Telegram bot's hourly trigger starts the results sync's cycle, GitHub's cron a backstop, one scheduled cycle at a time and the ☀ line once a day; every override identity entry is checked against the roster in preflight (LOCAL) and CI (CERT); only rows a rule or a person linked are written; an international event is read for its own weapons. Tests: SYNC.BOT.01–04, SYNC.DEDUP.01–04 (pgTAP 124), GAS.SYNC.02–04, OVR.DRIFT.01–07, EXCLUDED.01–04, WEAPON.EVENT.01–05 (released 2026-11-01, main `af30c76d`). Amended a third time 2026-11-01 (G42 A, G45 A): what a source states twice is compared and reported on the bracket, in the read's log, the staging report and the run record, the reader's choice unchanged; every international event of the last 30 months is re-read against CERT and PROD each week (`source-regression.yml`). EVF's reader keeps each row's competition weapon (G58 A). Tests: SRC.CONS.01–10, SRC.REGR.01–09, RUNNAME.04 (released 2026-11-01, main `9fc4cbc1`). Amended a fourth time 2026-11-01 (G59 A, G60 A): a fencer found more than once, by identity and by alias or by two readings, is one fit; every refusal the public log prints says what it means, without a name; a source refused before anything is written is a `SourceRefused`; the source re-read says which sources it read. Tests: IDENTITY.ONCE.01–04, REFUSAL.SAY.01–10 (released 2026-11-01, main `b65deadb`). Amended a fifth time 2026-11-02 (G62 A): a run that writes nothing prints each bracket it plans as "planned", and an international bracket without a fencer of ours as "no fencer of ours (N in the source)". Tests: PLAN.LINE.01–05. Amended a sixth time 2026-11-02 (G64 A, G66 A, G68 B): the daily close names each morning every event of a past season still IN_PROGRESS; 4fence's second bronze is found by surname; every FTL combined bracket found is known to the source re-read. Tests: PROMO.LIFE.18, FOURFENCE.BRONZE.03–05, SRC.REGR.05. Amended a seventh time 2026-11-02 (G71 A, G72 A, G73 A): a sign-in FTL refuses is tried once per process; a known refusal of the source re-read holds only for its own cause; a 4fence semi-final lost by withdrawal names its loser. Tests: FTL.REFUSED.01–04, SRC.REGR.05, FOURFENCE.BRONZE.06–07. The fifth to seventh amendments were released together on 2026-11-03 (push 4, main `a6856dea`). Amended 2026-11-04 by ADR-120 for events read only from FencingTimeLive: the sync takes them at 08, 12, 16 and 20 UTC and compares them by their schedule alone, a cycle stopped by FTL's daily cap records `budget` and pauses nothing, they are dry-read only the day before they start, and the weekly re-read leaves them out once COMPLETED (one event is re-read by hand). **Amended 2026-11-04 (closing plan rev 5, N1 and N3 A, signed "All A"):** the daily close completes every open event of a past season each morning, CERT then PROD, touching no result, instead of naming it (G64 A replaced; CLOSE.PAST.01–05, pgTAP 128), because an event that is not closed is permitted only in the active season; `PEW1f-2026-2027` is known to the re-read as not ingested on the user's decision (SRC.REGR.14). Amended 2026-11-04 (past-season close plan S1–S3 A): the close looks at a season only on the three mornings after it ends (CLOSE.WIN.01–02); a run of an event whose season has ended leaves it COMPLETED with a warning in the run record and on Telegram (LIFE.SEASON.01–07); a PROD write by that pass exports PROD's seed in `event-close.yml` (CLOSE.SEED.01–02). **Amended 2026-11-21 (I21):** preflight checks the override files against CERT as well as LOCAL, as two gates named for their roster; a roster that cannot be read fails the gate (exit 2), `--fast` keeps both; a roster correction on CERT or PROD carries its override keys and the LOCAL seed (`cloud-db-ops`). OVR.DRIFT.07 amended, OVR.DRIFT.08. **Amended 2026-11-29 by ADR-121:** §1 a final listing of the API, G44 A a weapon absent from the source, and §4 the message of the results sync. G52 A is superseded: the route reads each listing of the source. **Amended 2026-11-29 by ADR-122:** a listing from a local file is final, and a run without the files of the last finished run stops before a write (I121). | FR-162, FR-163, FR-164, FR-156, FR-86, ADR-008, ADR-019, ADR-020, ADR-028, ADR-046, ADR-053, ADR-066, ADR-072, ADR-077, ADR-083, ADR-087, ADR-089, ADR-105, ADR-106, ADR-108, ADR-111, ADR-112, ADR-113, ADR-117, ADR-118, ADR-120, ADR-121, ADR-122 |
| [ADR-120](adr/120-ftl-read-cap-and-reused-session.md) | **Accepted** (signed 2026-11-04, "F4 - B, the rest as recommended", on `doc/plans/ftl-daily-read-budget-2026-11-04.html`; implemented test-first; released to CERT and PROD 2026-11-04 (main `7f35731a`)). FencingTimeLive is read under a daily cap, with one reused session and a name, after FTL blocked the pipeline's account on the night of 1 to 2 November 2026 following one day of about 700 requests and 13 sign-ins. Every FTL request and sign-in is drawn from a CERT ledger before it is sent (120 requests, 2 sign-ins a Warsaw day, CI and LOCAL alike; `FtlBudgetSpent` when spent; no access token, no read); the session cookie of a sign-in is stored on CERT and reused by every run for its 10 days; one second between requests; the client is named `SPWS-ranklist/1.0`. The results sync takes an FTL-only event at 08, 12, 16 and 20 UTC and compares it by its schedule alone; a capped cycle records `budget`; the weekly re-read leaves out completed FTL events (an open one is still read) and reads one event by hand; FTL events are dry-read only the day before. Tables `tbl_ftl_read_ledger`, `tbl_ftl_session` (service role only, CERT only). Tests: FTL.BUDGET.01–09, FTL.SESSION.01–05, FTL.NAME.01, FTL.PACE.01, FTL.STORE.01–05, FTL.WF.01, FTL.SEED.01, SYNC.FTL.01, SYNC.SEL.06–09, SYNC.CYCLE.10–16, SRC.REGR.10–13, pgTAP 125–127. **Amended 2026-11-04 (closing plan rev 5, K1–K3, B12, signed "All A"):** FTL refused the new login the same evening after 31 requests and 2 sign-ins in the whole day (no volume limit: an automated reader refused as such); no FTL request of any kind until FTL answers the user's letter; the stored session deleted and the secrets removed; the repository variable `FTL_READS=off` stops every read before anything is sent (FTL.OFF.01–02, FTL.WF.02); a 403 is recorded with its body's first 300 characters, never the cookie (FTL.403.01); the legacy `review_cli.Fetcher` fallback reads FTL through the gate (FTL.BUDGET.10). **Amended 2026-11-29 by ADR-121:** the FTL_API reader has its own cap of 1200 requests a day in the same ledger, and CERT keeps the Tournament Events List for 15 minutes. | ADR-068, ADR-119, ADR-083, ADR-108, ADR-036, ADR-121 |
| [ADR-121](adr/121-ftl-final-results-api-reader.md) | **Accepted** (the user signed plan rev 8 on 2026-11-28 and rev 9 on 2026-11-29, and decided Q21 B, I105, I106 and Q22 A on 2026-11-29). Implemented test-first. Released 2026-11-29 (main `4e612d7e`, CERT and PROD). **Amended 2026-11-29 (§7; I129, I132):** the gate and the apply on PROD hash the event of PROD with the code that the CERT run hashed (`txt_input_event_code`), so a renamed event passes. Implemented test-first and released 2026-11-29 (main `c1964271`, CERT and PROD). The pipeline reads FencingTimeLive through Fencing Time's Final Results API. Each of the 18 places reads through one reader contract (`python/scrapers/ftl_source.py`), and the FTL_API reader is the reader in use. The old page reader stays in the code, and `FTL_READS` stays `off`. A listing of the response is final, and the two readers give one form of the hash. The FTL_API reader has a cap of 1200 requests a day in the ledger of ADR-120. CERT keeps the Tournament Events List of an event for 15 minutes. A weapon of the event that is absent from the source holds the event as a listing that is not final, and Telegram gets an error that stops nothing. A weapon in the results that the event does not have joins the event, and a code with letters gets the letter (`set_event_weapons`). The records of the event follow the new code, and promote finds the PROD event by the code that PROD holds. **Supersedes ADR-119 G52 A.** **Amended 2026-11-29 by ADR-122:** a listing without the status Finished can come from a local file; the API listing wins (Q3 A). | FR-162, FR-164, ADR-029, ADR-036, ADR-043, ADR-046, ADR-050, ADR-068, ADR-081, ADR-083, ADR-086, ADR-087, ADR-089, ADR-096, ADR-105, ADR-106, ADR-108, ADR-117, ADR-119, ADR-120, ADR-122 |
| [ADR-122](adr/122-listings-from-local-files.md) | **Accepted** (the user signed plan rev 2 of `doc/plans/budapest-listings-from-screenshots-2026-11-29.html` on 2026-11-29). Implemented test-first. Released 2026-11-29 (main `0c0b0c5e`). Amended 2026-11-29 (plan rev 3, Q8 A): the run on the computer reaches CERT and PROD through `scripts/cloud-run.sh`, which gives one command the URL and the service-role key from the Management API and prints no key (CLOUDRUN.01–05). **A listing that the Final Results API does not give comes from a local file, in each run** — a listing without the status Finished is absent from the API (I79). The operator writes one JSON file of its final ranking (title, URL as pasted, rows) in `local-inputs/ftl/<ID>/` of the checkout, which git ignores. Each run reads the files beside the API listings; the API listing wins (Q3 A); each tournament keeps its URL in `url_results`; a run without the files of the last finished run stops (I121); promote reads the same files. | ADR-073, ADR-108, ADR-119, ADR-121, ADR-055, ADR-105, ADR-117 |
| [ADR-081](adr/081-cert-prod-event-reconciler.md) | **Accepted** (2026-07-11, shipped CERT+PROD; migrations `20260711000001` + `20260711000002`). **CERT→PROD event reconciler** — replaces `fn_import_evf_events` with `fn_mirror_events_to_prod(p_creates,p_updates,p_deletes)`, a full **Create/Update/Delete** reconciler over the WHOLE active-season event set keyed on `txt_code`; `promote_calendar` is the diff engine. Supersedes the calendar-delta half of ADR-026 (its per-event *results* path is unchanged). Fixes three coupled defects of the old insert-or-refresh path: **(1) organizer-agnostic** — `id_organizer`/`id_prior_event` resolved per-event to PROD **by code** (shared `_prod_code_to_id`), SQL `RAISE`s if unresolved, no hardcoded `'SPWS'` literal (root of 7 mis-tagged Samorin PROD rows); **(2) guarded DELETE** — a `PLANNED` zero-result event + its empty tournaments are removed (transactional), a results-bearing event absent from CERT is surfaced in `delete_skipped`, never erased; **(3) no `PEW/MEW` filter** — domestic PPW/MPW now reconcile too. UPDATE splits by field ownership: source-owned identity overwritten (empty→"keep current" via `NULLIF`, so the uniquely-indexed `txt_evf_slug` never receives `''` — migration `20260711000002`, a live-caught crash that rolled PROD back cleanly), admin-owned URLs/fees fill-blank-only (reuses `fn_refresh_evf_event_urls`), `enum_status`/tournaments/results never touched. CREATE is childless. A fail-loud **active-season-mismatch guard** refuses when CERT/PROD are on different active seasons (the cross-season misfiling that filed the 7 `-2026-2027` Samorin dupes under `2025-2026`). Adds a column-agnostic human-readable **run log** (`doc/staging/reconcile/{season}.{ts}Z.md` + CERT `staging-reports` bucket): diffs `to_jsonb(row)` minus env-local noise so URLs/fees/registration-flags/future columns appear with no code change — *Changes applied* (PROD before→after) + *Divergences NOT synced* (CERT vs PROD-after) + Summary. `fn_promote_season_skeleton` slimmed to season+scoring_config only (event C/U/D now owned here). Retires `fn_import_evf_events`. Live: first PROD reconcile deleted the 7 Samorin dupes + 42 tournaments, re-tagged the survivor EVF, fixed the MPW name, converged 26==26. Tests: `51_prod_event_reconcile.sql` (51.1–51.8), `18` evf.56, `test_reconcile_report.py`. **Amended 2026-08-28:** the reconciler now carries the planning lifecycle (`CREATED→PLANNED`, `→CANCELLED`) and the sixteen event-level fields its UPDATE branch had been dropping. **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** the mirror carries no results slot, in CREATE or UPDATE. **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md) (D7 A):** a calendar page in PROD's `url_invitation` gives way to CERT's letter; CALURL.23. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** the UPDATE takes CERT's nine event details when CERT wrote them later than a person last changed them on PROD (`ts_details_set` against `fn_event_details_set_at`, a person's changes only), keeps PROD's when a person changed them later, never clears on a CERT blank and never copies or replaces our own registration link; an event with nothing to change is not written (F2). **Amended 2026-11-29 by ADR-121:** a renamed event takes its tournaments with it (`fn_rebuild_tournament_codes`). **Amended 2026-11-29 (I130, I131):** `fn_mirror_events_to_prod` takes `p_dry_run` and returns each changed event; a dry run raises `MIRROR_DRY_RUN_OK` and rolls back, and the reconcile report compares PROD by `id_event`. Implemented test-first and released 2026-11-29 (main `c1964271`, CERT and PROD). | ADR-026, ADR-028, ADR-039, ADR-077, ADR-036, ADR-058, ADR-121 |
| [ADR-082](adr/082-markdown-source-generated-html-docs.md) | **Draft** (2026-07-12). **Markdown-source, generated-HTML documentation standard** — the documentation corpus (ADR archive + every top-level `doc/*.md`: spec, RTM, CI/CD manual, development history, ingestion designs, telegram GAS) adopts a source→artifact model: the `.md` is the hand-authored source of truth (git-tracked, the Appendix C link target), the `.html` is generated solely by `scripts/render_adrs.py` (ADRs, + `adr/index.html`) or `scripts/render_docs.py` (top-level docs, + `doc/index.html` hub) and never hand-edited. Each HTML embeds `*-source` + `*-source-sha256`; CI steps "Validate generated ADR HTML" + "Validate generated Docs HTML" (`--check`) fail on any stale twin; generators held to ruff+basedpyright. `render_docs.py` reuses `render_adrs.py`'s rendering core and rewrites local `.md`→`.html` links across the corpus (styled spec links to styled RTM + styled ADRs). Non-recursive `doc/*.md` glob excludes `adr/`, `archive/` (superseded), `staging/` (generated logs), `claude/` (agent-internal). Both files committed; edit `.md` → regenerate → commit both. Reconciles the "documents are HTML" preference (authoring ≠ delivery format). Rejects Markdown-only, HTML-only, archiving the `.md`, generalizing the ADR pipeline, and an off-the-shelf SSG. First ADR authored under the model it documents. | tooling ADR — `scripts/render_adrs.py`, `scripts/render_docs.py`, CI |
| [ADR-084](adr/084-calendar-quarter-barrel-event-card.md) | **Accepted** (proposed 2026-08-09; signed off 2026-10-31; open items 1, 2 and D4 stay open). **Calendar quarter barrel + single event card** — replaces `CalendarView.svelte`'s month-grouped reverse-chronological list, flat rolling-progress strip and season dropdown with a rotating three-row quarter barrel driving one full-detail card. The barrel rolls back to the start of history with **no season clamp**, which is what allowed the dropdown to be deleted (the seam carries the season code, and a quarter may legitimately hold two seasons). Each variable gets its own visual channel — hue for event type, fill for completed, ring for next-upcoming — fixing the old strip's encoding of type as hue and completion as lightness of that same hue. Panels **fan and overlap at full size** rather than compressing when a quarter does not fit: at 320px a compressed panel is illegible while an overlapped one still exposes an edge; step floors at 13px, past which the row exceeds the viewport and stays horizontally scrollable. New: `lib/calendarQuarters.ts` (all derivation + overlap geometry, asserted directly because jsdom has no layout engine), `components/CalendarBarrel.svelte`, `components/EventCard.svelte`, `components/CountryFlag.svelte`; `CalendarView.svelte` becomes a 4-prop orchestrator and `fetchAllCalendarEvents()` replaces the single-season load for this view. Retires the time filter (the drum is the time control) and `isActiveSeason`. Tests: 49 CalendarView timeline tests triaged to CV.1–CV.14 (orchestrator wiring + the scope segment) with the behaviour re-homed to CQ/CB/EC; R.23–R.25 retired under an ADR-018 amendment; EC.29/EC.30 added to preserve invitation-link coverage the triage found unasserted. Amends ADR-018, ADR-017, ADR-079 §7, ADR-030, ADR-005, ADR-028, ADR-037, ADR-040; supersedes ADR-015 §2. **Amended 2026-08-28:** the event card gains a third chip for a moved date; the barrel is untouched, its hue/fill/ring channels already spent. **Amended 2026-08-29:** the drum buckets by **month**, not quarter — on PROD 10 of 19 quarter rows held 5+ events (worst 9, needing 456px against a 320px viewport) where monthly gives 48 rows with a worst of 4; `layoutRow()` and the overlap machinery are KEPT because PZSz senior events could still push a month past 320px. The palette is **inverted**: fill keyed on `enum_status = 'COMPLETED'` spent the colour budget on 67 of 114 events, so **time** now drives the body (grey once past, tinted ahead, saturated within 7 days) and organizer moves to a 3px top edge; state is decided by DATE not status, because an un-ingested event still reads PLANNED. A finished event keeps colour for 30 days. The drum becomes a **true cylinder** (`rotateX(i·θ) translateZ(R)`, θ=26°, 7 rows) — rebuilding row DOM on rotate would prevent any animation, and the opening angle must arrive rather than spin four turns. Quiet months render but `settleRow()` never rests on one. `lib/calendarQuarters.ts` → `lib/calendarMonths.ts`; `Quarter`→`MonthRow`; new `settleRow()`, `eventTimeState()`, `isRegistrationOpen()`. **§15 superseded:** hand-drawn CSS flags produced wrong flags silently — `CH` rendered as a Danish cross, `GE` as England, `GR` with no canton, each live on a country the calendar shows — replaced by the complete 265-country circular set (`circle-flags`, MIT), inlined at 38KB gzipped. The ADR-007 CSP justification was mis-cited; the real constraint is that `vite.config.ce.ts` sets no `base`. The card keeps all ten blocks and their type unchanged, gaining only elevation, a tile-coloured top edge and a tilt; a top-lit gradient and inner bevel were rejected. A tile dot marks live registration from a non-empty `url_registration` to `dt_end`, deliberately outliving ADR-030's registration pill. **§6 refined:** tapping a panel on a receded row rotates that row to centre and selects **that panel**, not the row default — the tap already named an event; tapping the row body still uses the default. **§J:** weekdays sit inline before their own day number (`sob 26 – niedz 27 września 2026`); a stacked line aligned under each number only expresses the two-day case, and MSW Tbilisi runs five days behind two numbers. A **jump control** returns the drum to its opening row — shown only when away from it, riding the adjacent upper seam with ↑ when the opening month is drawn above and pinned to the lower edge with ← or ↓ when it is drawn below, targeting `anchorIndex` rather than the month containing today (frequently empty, and the drum never rests on an empty row) and jumping instantly, since crossing forty rows is nearly three full turns. Open items 1 and 2 remain open; the jump-to-today question is settled. **Amended 2026-09-03 (ADR-087):** `PanelType` gains a fifth member `'pzs'` and `registryOf()` a fourth registry `'PZSz'`, so a fourth hue — desaturated PZSz red `#c05555` — enters the organizer channel of §F. Channel assignments, the palette inversion and every other decision here are untouched. **Amended 2026-10-06** (signed off with plan rev 2; FR-153): **time runs downward** — earlier months above the focus, later below, so the drum reads forward in time and DOM and tab order run top to bottom (rows at `rotateX(−i·θ)`, the drum at `rotateX(+active·θ)`; "future above" had arrived with the 29 Aug angle sign and was never chosen). Two floating step buttons ▲/▼ beside the neighbouring months (against the drum's right edge at every width, full opacity, removed where `stepRow()` finds nothing further, focus passing to the other) and the ↑/↓ keys move to the nearest month with competitions; wheel, swipe and drag stay out. A receded month's tiles stop 6px before the buttons. Months two or more rows from the focus are `inert`, and a row is named by its seam text in the page's language. D4 (the card's edge) stays open. Plan: `doc/plans/kalendarz-beben-strzalki-plan-2026-10-06.html`. | ADR-015 §2, ADR-018, ADR-017, ADR-079, ADR-030, ADR-005, ADR-028, ADR-037, ADR-040, ADR-007, ADR-009, ADR-046, ADR-077, ADR-063, ADR-087 |
| [ADR-083](adr/083-server-enforced-authorization.md) | **Accepted** (2026-07-23). **Server-enforced authorization — deny-by-default grants and a standing posture gate** — amends ADR-016, which recorded this exact bug class in March 2026 ("callable by the `anon` role because PostgreSQL defaults to `GRANT EXECUTE TO PUBLIC`") and fixed it for the two functions then existing (`20260327000001`). **The fix did not hold, and why is the point:** `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public` grants `anon`/`authenticated` everything on every NEW table, function and sequence, so from March onward each object the project created arrived world-writable — one at a time, silently, with no moment of carelessness for review to catch. Verified on CERT **and** PROD 2026-07-23: 6 tables RLS-off with anon holding full DML + TRUNCATE (an anon INSERT reached `23502`, a DATA error, not `42501`), anon write grants on **all 16** tables (TRUNCATE is unfiltered by RLS, defeating it outright on the 10 protected ones), owner-rights `vw_fencer_aliases` serving 365 fencer identities to anon on PROD (ADR-078/GDPR), **13** anon-EXECUTEable write RPCs incl. `fn_merge_fencers` (deletes a fencer) and `fn_refresh_active_season`, and a `dispatch-workflow` that never checked its caller — `verify_jwt=true` is satisfied by the public anon key that ships in the frontend bundle. Decision: pipeline/staging tables are service-role only (RLS, no policy — `service_role` bypasses RLS inherently); anon holds no write privilege on any table; `ALTER DEFAULT PRIVILEGES … REVOKE` on TABLES/FUNCTIONS/SEQUENCES kills the generator (zero blast radius — it affects only future objects); the anon-executable surface is a 19-name allowlist pinned as a set EQUALITY by pgTAP 52.7 (a deny-list would have caught none of the findings), deliberately retaining `fn_create_registration`/`fn_match_registration_fencer` as the ADR-079/FR-122 public self-registration path (**amended 2026-08-28:** now three names, `fn_update_registration` joining them as the edit half of the same flow — token-authorised, with a read-back RPC removed before shipping once it had no caller, on this ADR's own principle; both allowlists, pgTAP 52.7 and `check-security-posture.sh`, updated together); the dispatcher authenticates its caller and requires `aal2`; and `scripts/check-security-posture.sh` verifies the posture against the LIVE database from inside release.yml's deploy jobs — not CI, whose build job a manual `workflow_dispatch` skips entirely — alerting to Telegram, because the Supabase advisory e-mail fired weekly from 6 May and went unread. Rejects a separate `pipeline` schema (the pipeline is a PostgREST client, so the schema must be exposed anyway and security falls back to grants), `aal2` on RLS write policies (the 8 admin RPCs are DEFINER and bypass RLS), a deny-list, revoking anon SELECT, and touching `supabase_admin`'s defaults (unreachable from the migration path; `postgres` cannot alter them on hosted Supabase). Defers a `tbl_admin` allowlist replacing bare `authenticated`, and `security_invoker` on the alias view. **Amended 2026-10-06:** three read-only functions join the anon allowlist — `fn_today`, `fn_active_season_id`, `bool_active` (ADR-031 amendment). | security ADR — `20260723000001_adr083_deny_by_default_grants.sql`, `52_security_posture.sql`, `check-security-posture.sh`, `dispatch-workflow/{index,authorize}.ts`, `release.yml` |
| [ADR-085](adr/085-points-calculator-temporary-static-page.md) | **Accepted** (2026-08-15; §2 amended 2026-09-28). **Points calculator as a temporary static page — a one-off exception with an expiry condition** — amends ADR-015 §1 (sidebar drawer: Ranklista + Kalendarz), which gains a third entry that is an external link rather than a view switch. The calculator demonstrates the PROPOSED scoring function before it becomes the rule in force: the EVF algorithm unchanged except that the flat base of 50 for first place (EVF §3.2) becomes `f(N) = 10·log₂N` capped at 50 — 10 points per bracket round, so 2 entries → 10, 8 → 30, 32 → 50, and from 32 entries up the scoring is identical to today. Keeping the round bonus a separate component means the proposal satisfies all six EVF §3.5 formula requirements (5748 checks, zero violations); an earlier draft that absorbed the round bonus into a smooth curve broke all six and was abandoned, and the same file must stay directly uploadable to the SPWS WordPress site. Distributing it as a file failed in practice: messenger and iOS Files previews render it as bare HTML/CSS because they do not execute JavaScript, while the identical file served over HTTP to the same iPhone computes correctly (verified 2026-08-15 on two independent files). Decision: ship it at `frontend/public/kalkulator-punktow.html`, which Vite copies into `dist` unaided — no workflow step, no build-configuration entry — linked from the drawer by a relative `<a href>` carrying the active locale. **Explicitly an exception, not a pattern:** no other static page is to be published this way; further standalone tools need their own decision, the defaults being an in-app view or the `register.html` custom-element route (ADR-079/ADR-007). **Expiry condition:** when this method becomes the SPWS scoring in force for season 2026/2027, the page is removed and replaced by a calculator driven by the ranklist scoring engine; the copies under `frontend/public/` and `doc/tools/` and plan test 8.88 go with it, and this ADR is marked superseded. Rejects building it through `vite.config.ce.ts` (build and copy steps for a file that needs neither and is scheduled for deletion) and rewriting it now against the ranklist engine (the engine computes the scoring in force; wiring a proposal into it would change ranking results) — the latter recorded as the target state, not a rejection on merit. Accepts a bounded duplication of the scoring function, held by plan test 8.88 (published copy byte-identical to the documentation copy). **§3 (Expiry condition) is superseded by [ADR-102](adr/102-published-pages-share-one-scoring-module.md) (accepted 2026-09-28): its intent is met — the page is driven by the ranklist scoring engine — while its mechanism is reversed, since the page and plan test 8.88 are kept rather than removed. §1 still binds; §2 binds as amended 2026-09-28.** **§2 amended 2026-09-28** (the decision [ADR-092](adr/092-scoring-table-annex-bilingual-static-page.md) §3 and ADR-102 open item 2 required for a third page): `frontend/public/tabela-punktacji-projekt-2026-2027.html` is a time-limited board preview of the proposed 2026/2027 engine (draft ADR-103). It carries its own copy of a formula no engine implements yet, so it is self-contained: no `fetch`, no `#spws-env`, no Supabase URL or key, no link to an unpublished file. It is `noindex, nofollow`, not linked from the drawer and not Załącznik nr 1; the live annex and calculator are unchanged. Pinned by SE27.PREVIEW.01–03, and deleted with those tests in the change that releases the 2026/2027 engine. It sets no precedent; a fourth page needs its own decision. **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** the calculator gains the joined mode and its toggle compares SPWS with EVF classic; the board preview is deleted in the same release. **Amended 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** the calculator is rebuilt from the annex's tools (calculator, premium table, bracket simulator), computes only with the joined engine and follows the active season; the SPWS/EVF toggle and the K-and-m joined mode are removed. **Amended 2026-10-04** (ADR-090 amendment 2026-10-03): the WordPress upload copy is deleted; the site frames a generated PROD copy, `embed/kalkulator-punktow.html`, under the SPWS bar; the github.io copy is CERT (ADR-109); the layout follows the signed-off mock (the calculator first, the rest folded, the rules a pill). | frontend ADR — `frontend/public/kalkulator-punktow.html`, `frontend/public/tabela-punktacji-projekt-2026-2027.html`, `Sidebar.svelte`, `tests/assets.test.ts`, RTM FR-59 |
| [ADR-086](adr/086-evf-weapon-evidence-ladder-strict-skip.md) | **Accepted** (2026-08-28). **EVF weapon evidence ladder, strict skip for unannounced stubs, and anchored-code renumbering** — EVF published Tampere (calendar id 5379) with no weapon categories, which fail-closed the whole season scrape for nine days from 2026-08-19 and, because `sync_calendar` re-raised before `sync_results`, also stopped results ingestion for events that had already happened. Weapons are now established by an evidence ladder (list categories → detail categories → detail description → invitation PDF → approved override), never guessed; an entry whose weapons cannot be established is **held back** rather than aborting the season, and is picked up automatically once EVF announces it. An event already imported is never held back. A `BEFORE UPDATE` trigger bars an EVF event whose code carries no weapon letters from leaving `PLANNED` — keyed on the code suffix, because `arr_weapons` defaults to all three weapons and cannot express "unknown" (86 of 96 CERT rows sit on that default, 60 of them COMPLETED). A later cancellation may now shift with the sequence when the event is future, unregistered and result-less, resolving ADR-043's internal conflict between chronological numbering and the cancellation pin. Calendar failures no longer block results ingestion. Amends ADR-043 and ADR-046. New: `20260828000004_evf_event_weapons_lifecycle_gate.sql`, `supabase/tests/60_*`, plan-test IDs evf.13–evf.19. **Amended 2026-08-28:** the `enum_status` exclusion recorded in §4c was wrong — it generalised a PROD-owned *results* lifecycle to the CERT-owned *planning* one. Measured across all 97 events on both environments, PROD was ahead of CERT zero times. **Amended 2026-10-06:** weapon names are matched with accents folded (Skopje's schedule writes "épée"), and the list page's full-date end (`09/05/2027`, printed for another calendar year) is read as written — every 2027 entry had collapsed to one day. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** the nine event details leave the overwrite and fill-blank tiers and form a fourth, decided by which side wrote them last. **Amended 2026-11-29 by ADR-121:** a new first rung of the evidence ladder: the weapons of the stored results of an event. | §8.3, FR-58, ADR-121 |
| [ADR-087](adr/087-pzsz-senior-calendar-source.md) | **Accepted** (2026-09-04; proposed 2026-09-03). Implemented and released to CERT and PROD. **PZSz as a fourth event source — Polish national senior events on the calendar** — Polish veterans also enter senior national competitions, and the calendar carried nothing from Polski Związek Szermierczy. Adds the `PZSz` organizer by idempotent migration (rows live only in the PROD seed dumps, and migrations run before the seed) plus `tbl_event.id_pzsz_event` with a per-season partial unique index as the durable identity — matched by source id first and by code only as a fallback, because a round moving from I to II changes the code and a code-first match would read that as delete-and-recreate. Scope is PPS and MPS in the Seniorzy (S) category; **membership is decided by our own `tbl_season` window, never by the PZSz season label**, which is demoted to a pagination key. The source listing caps at **70 rows with no pagination and no error**, and different filters return different 70-row windows — the default view's earliest row is 14.11.2026, so reading it would have silently lost all three round I events; any response at or above the cap now raises. Codes follow ADR-046 with an **uppercase** gender letter for gender-split rounds (`PPS4We` / `PPS4Me`) because the project's M/F convention would give `PPS4Fe`, one case-fold from `PPS4fe` in a scheme whose trailing lowercase run is the weapon list. Events are created **childless** — `enum_tournament_type.enum_age_category` is NOT NULL over V0..V4 and a senior bracket has no honest value — and weapons render from the code (ADR-084). `url_registration` and `dt_registration_deadline` stay NULL by assertion: PZSz publishes neither per event and entry is club-mediated behind a login, so a plausible link would light the tile's live-registration dot and mislead. Amends ADR-084. New: `20260903000001_pzsz_organizer_and_event_id.sql`, `supabase/tests/70_*`, `python/scrapers/pzsz_calendar.py`, `python/scrapers/pzsz_sync.py`, `python/scrapers/_supabase.py`, `.github/workflows/pzsz-sync.yml`, plan-test IDs pzsz.1–pzsz.34 and 70.1–70.11. `queue: max` added to all eight `prod-write` members. **Scoring PPS/MPS results is explicitly out of scope** — deferred with its blast radius recorded in the ADR's open items. **Amended 2026-10-06, built on LOCAL:** a listing page that is pzszerm.pl's JavaScript check fails the run (nothing written, nothing reported as no longer listed, nothing tries to get past the check; pzsz.39–pzsz.43), and the calendar promotion carries `id_pzsz_event` to PROD with CERT's id winning as for `id_evf_event`, plus a release step for `idx_tbl_event_pzsz_season` (`20261006000003_prod_mirror_pzsz_identity.sql`, pgTAP 108.1–108.7, PZSZ.CAL.01); released 2026-10-06 (main `9992fe32`) and verified on PROD. **Amended 2026-10-07:** the sync keeps `dt_start` and `dt_end` of an event whose start date is before today in Warsaw, so an admin correction stands (Poznań, listed 3–3 October; pzsz.44–pzsz.48). **Amended 2026-10-07 by [ADR-112](adr/112-pzsz-start-lists-are-stored-inputs.md):** the daily job's `capture` step stores the start lists of the PZSz events within 14 days of today, so the JavaScript check no longer blocks an ingest once a list is stored (pzsz.49–pzsz.53). **Amended 2026-10-21 by [ADR-116](adr/116-pzsz-calendar-browser-read-and-letter-passes.md):** §4 a headless browser engine reads past the JavaScript check (superseding the 2026-10-06 "the check fails the run"); §7 the letter is read for the venue address, the fee and the dates by four abstaining passes, not the single `Miejsce Zawodów` line; §9 the run works from our list, decides each event and field independently, writes with compare-and-set and never stops part-way. **Amended 2026-10-25 by [ADR-117](adr/117-results-links-admin-only.md):** the create writes no results slot (the pzszerm.pl page it wrote since `034f41fa` is cleared). **Amended 2026-11-29 by ADR-121:** §2: promote finds a PZSz event on PROD by its PZSz ID, before the code. | §8.3, FR-58, ADR-046, ADR-081, ADR-084, ADR-086, ADR-121 |
| [ADR-088](adr/088-calendar-location-contract.md) | **Accepted** (2026-09-04). Implemented and released to CERT and PROD. **One location contract for every calendar scraper** — `txt_location` is specified to hold a city, but the EVF import wrote the source's *venue title* into it (`Palavesuvio`, `Salle Jean Zay`, `Sporthalle der Städtischen Berufsschule…`). ADR-028 recorded that defect and left it at the ingest, accommodating it with a render-time venue-vs-city guess; removing that guess from the barrel tile made ten active-season events render with no city at all. The city is now resolved **once, at scrape time**, from an evidence ladder. **The event name is EVF's best evidence and often its only evidence:** it beats the postal address in every disagreement (Lausanne over the neighbouring Prilly, Stockholm over the suburb Bromma, Naples over the province code `NA`, Chania over the island `Crete`) and is the sole source for five events carrying no address; the address in turn rescues the two names with no separator. Only **en/em dashes** split a name — an ASCII hyphen never does, or `Fâches-Thumesnil` becomes `Thumesnil` and `IMEW-2026-2027` becomes `2027`. The final address part is dropped **only when it is the country**, or `05-092 Łomianki` (no country) loses its city. The contract, the normalisation and the venue rule are shared in `python/scrapers/_location.py`; the **rungs stay source-specific**, because PZSz's street-only addresses and ASCII-hyphenated names make EVF's rungs actively wrong there. Venue rule: address present → drop the venue title (already invisible in the UI, and usually already inside the address); address blank → the venue title becomes the address — **unless it is the city**, which all 15 blank-address EVF rows hold in their venue field. Unresolvable → blank, never a guess. **PZSz behaviour changes:** it never extracted a venue title, so the komunikat's `Miejsce Zawodów` hall name was read and discarded; its city path is unchanged in output. No migration — `txt_location` is source-owned and self-heals on the next scrape. Amends ADR-028, ADR-039, ADR-087. New: `_location.py`, plan-test IDs loc.1–loc.20, evf.65–evf.68, pzsz.35–pzsz.38. **Amended 2026-10-31 by [ADR-118](adr/118-event-details-cert-to-prod-scraper-contract.md):** a corrected EVF city reaches the row through the scraper contract, not `fn_sync_evf_event_fields`; a city a person set is kept. | §8.3, FR-58, FR-135, ADR-084, ADR-086 |
| [ADR-089](adr/089-event-weapons-and-card-header.md) | **Accepted** (2026-09-04). Implemented and released to CERT and PROD. **The event's weapons live on the event, and the card header carries identity** — the weapon pills were missing from every `PPW`, `MPW`, `GP`, `IMEW`, `IMSW`, `MSW`, `DMEW` and `VFC` card (28 of 97 events) because the card derived them from the code's trailing `[efs]`, which those codes do not carry; the suffix differentiates EVF events (ADR-046), it is not the UI's weapon source. Reading `tbl_event.arr_weapons` instead was blocked because that column was wrong: 20260327000006 gave it `DEFAULT '{EPEE,FOIL,SABRE}'` and 20260420000002 filled it behind `WHEN arr_weapons IS NULL`, and **a column with a non-null default is never NULL**, so the guard never fired — 53 of 69 suffixed events sat on the untouched default and 35 contradicted their own code, `PEW10e` advertising foil and sabre on an épée-only competition. The default is dropped so NULL means unset again; suffixed events are backfilled from the code, corroborated by their own tournaments in all 35 cases; the suffix-less families keep all three weapons, verified the same way in all 25 checkable cases. `evf_sync` re-reads its roster after the ingest so a newly created event no longer waits a day for its weapons. **Card header:** row one becomes organizer logo + weapon pills + the SHORT code (the full code is 106px against a 336px design width and clipped at 375px), the date gains a full-width row, and the registry text chip is replaced by the organizer's mark at 18px for all four registries — SPWS, EVF, FIE and PZSz — with `alt` carrying the abbreviation as both screen-reader label and load-failure fallback. Nine of the card's twelve blocks are untouched. Amends ADR-084 §8 and ADR-086. New: `20260904000001`, `supabase/tests/71_*`, plan-test IDs 71.1–71.9 and EC.52–EC.58. **Amended 2026-10-06:** open item 1 closed — the calendar ingest writes `arr_weapons` whenever it writes the code, on insert and on rename (Madrid held `PEW2efs` with `{EPEE,SABRE}`). **Amended 2026-11-29 by ADR-121:** the results can add a weapon to the event, and a code with letters gets the letter. An event with no weapons has each weapon. | §8.3, FR-58, ADR-046, ADR-084, ADR-086, ADR-121 |
| [ADR-090](adr/090-prod-surface-as-wordpress-menu-item.md) | **Accepted** (2026-09-05). Implemented and released; the page is live at `https://weteraniszermierki.pl/znajdz-zawody/`. **Publishing a PROD surface as a full-screen WordPress menu item** — the pattern by which an SPWS PROD surface becomes a page in the association's own menu on weteraniszermierki.pl, with the bundle served from the existing GitHub Pages origin at the stable name `assets/main.ce.js`. The subject is the **pattern**, not the calendar, so the ranking and the calculator follow it without ADRs of their own. `<spws-calendar>` stops being a mock stub and mounts the real application with `view="calendar" chrome="none"`; `App.svelte` gains `view`, `chrome` and `asset-base`, all defaulting to today's Pages behaviour. Measured, not assumed: the embed survives WordPress's save-time filter **byte-identical** (so the `mu-plugins` fallback and its DirectAdmin dependency are dropped), `wpautop` wraps unknown tags in `<p>` so the embed is `<div>`-wrapped, and the theme prints its own `<h1 class="entry-title">` which a `<style>` in the page body hides. Two latent defects were found by failing tests and fixed: a PROD-only surface rendered **blank** because `activeEnv` was hardcoded to `'CERT'` (the mirror of the 2026-08-17 `RegistrationElement` defect), and opening directly on the calendar ran `loadRanking()`. PROD posture verified green and PROD calendar data verified sound (120 rows, 4 seasons, no CERT defect class present). Registration becomes materially more reachable while ADR-079 §4's rate limit still does not exist — accepted, follow-up scheduled 2026-09-06. The page was published on explicit per-page approval; the **menu item is not created** and cannot be, because WordPress keeps a menu item's structure in protected `_menu_item_*` meta that XML-RPC accepts on write and hides on read — it has to be built in `wp-admin`. The embed row names the page in the **active language only** (`Znajdź zawody` / `Competition Finder`); a single bilingual string was tried and reverted the same day for wrapping to two lines on a phone. Amends ADR-007, ADR-009. New: `frontend/src/lib/assetBase.ts`, `frontend/tests/CalendarEmbed.test.ts`, `frontend/tests/assetBase.test.ts`. **Amended 2026-10-03** (signed off; implemented on LOCAL 2026-10-04; released to CERT and PROD 2026-10-04, Release run 37180095894): every public WordPress page carries the site's navigation through a third mode, `chrome="site"` (bar, floating drawer opened only by ☰, same-tab links passed in as `href-*` attributes, short phone titles); §3 is amended so that `/ranking/?admin=1` opens the PROD sign-in on an element carrying `admin-entry`, with no sign-in entry in the drawer; a new `<spws-document>` frames the PROD copies of the calculator and the annex; page bodies keep reference copies in `doc/wordpress/` with a key placeholder that `scripts/wp_publish_page.py` fills; the menu item is "Ranking", first under KLASYFIKACJA. Plan: `doc/plans/wordpress-ranking-points-table-brainstorm-2026-10-02.html`. **Amended 2026-10-06** (signed off with plan rev 2; FR-148): the calendar's title is its menu name, „Znajdź zawody" / "Competition Finder", squeezing to „Zawody" / "Competitions" and in English to "Events" only where the measured room is too small (`lib/fitTitle.ts`), on the WordPress bar and the github.io header alike; the other pages keep the 430px switch. The closed drawer is `inert` in every mode. **Amended 2026-11-18** (signed off with the I7 plan; FR-149, FR-166): signed in on `/ranking/`, the drawer's „Znajdź zawody” opens the calendar in place, so the administrator keeps the session and reaches the entry list's „Usuń” on PROD; a calendar opened in place takes the viewport height itself; the calculator and the points table remain links (WP.NAV.05–07, WP.ADM.04–05). | §6 Phase 2, §2.2, ADR-007, ADR-009, ADR-011, ADR-015, ADR-079, ADR-083, ADR-084, ADR-085, ADR-109 |
| [ADR-091](adr/091-no-season-skeletons-for-scraped-events.md) | **Accepted** (2026-09-06). Implemented and released to CERT and PROD; `IMEW-2026-2027` was the only row the prune matched in either environment. **A season is bootstrapped only with skeletons nobody discovers for us** — eight events in 2026-2027 existed twice on PROD, once as a dateless `CREATED` skeleton and once as the real `PLANNED` row, with 15 more due as EVF published the rest of its calendar. The first diagnosis blamed the ADR-039 Python dedup ladder; that ladder is not what creates the row. `fn_allocate_evf_event_code` decides, and its **Step A already adopts a skeleton** — by matching the prior season's **city**. All 23 PROD skeletons had an EMPTY `txt_location`, because the season was bootstrapped 2026-06-28 and ADR-088, which made that column reliable, was accepted 2026-09-04. Step A could never fire and the allocator minted a fresh `PEW{N+1}` on every run. Backfilling cities would not settle it: Step A needs an exact match and EVF relocates its circuit between seasons. The rule is therefore **discovery, not organiser** — a skeleton is provisioned only for events nothing else creates: PPW and MPW (SPWS) and **MSW (FIE, but unscraped)** stay; PEW, IMEW and DMEW are dropped. `by_kind` keeps its keys reporting 0, since callers read it by key. The prune is one function called twice — from the migration for live data and from `seed_post_backfill.sql` for a fresh bootstrap, where migrations run BEFORE the seed dump and the migration alone let all 18 skeletons return (reproduced on a real reset). The allocator's Step A and ADR-043's `EVFLEGACY` quarantine are deliberately untouched. Amends ADR-077 §3, ADR-044 §3. New: `20260906000001`, `supabase/tests/74_*`, plan-test IDs 74.1–74.9; ph3.3/ph3.7/ph3.8 and vitest ph3.27/ph3.34 reversed in place, none deleted. **Amended 2026-10-06:** the European singleton the prune relied on the sync to discover is now also coded as one (`IMEW-2026-2027`, not `PEW16fs`). | §8.3, ADR-036, ADR-039, ADR-043, ADR-077, ADR-081, ADR-088 |
| [ADR-092](adr/092-scoring-table-annex-bilingual-static-page.md) | **Accepted** (proposed 2026-09-11, signed off 2026-09-11). **A second standalone static page — the scoring-table annex, published bilingually.** Załącznik nr 1 to the national-team selection regulation ships as `frontend/public/tabela-punktacji.html`, copied into `dist/` by Vite and published to Pages by the existing release pipeline; the drawer gains a **fourth** entry linking it with the active locale. Hosting is necessary for the reason ADR-085 recorded — messenger and iOS previews run no JavaScript, and the annex computes its table in the browser. Parity with the calculator was **verified, not assumed**: `firstPlaceBase`/`wonRounds`/`scoreParts` match `fN`/`rundy`/`parts` line for line, rank slider identical; the domain deliberately differs (`N≥4` vs `N≥2`). Polish and English live in **one file switched by CSS alone**, so the document works with JavaScript disabled and opened cold at any address — a precondition for the WordPress destination, where it has no drawer and no `?lang=` contract. English terms are carried over verbatim from the calculator's `T.en` so one formula does not acquire two vocabularies. **Still an exception, not a pattern** (ADR-085 §2); a third page needs its own decision. `noindex, nofollow` holds while the annex is unadopted and is **load-bearing**: the visible *Status: projekt* chip was removed 2026-09-11, so nothing else marks it a draft. Rejected: device-detection behind the existing calculator entry (the drawer exists only in the Pages copy, so such logic is discarded at migration while the document survives), an index page, two cross-linked files, and the calculator's string dictionary. Amends ADR-015 §1 and ADR-085's *Tests* consequence (8.84 is an equality, so a fourth entry extends it). Accepted duplication: the scoring function now exists in three implementations, the two pages verified identical by reading rather than by a test. **Amended by [ADR-102](adr/102-published-pages-share-one-scoring-module.md) (accepted 2026-09-28): the annex stops carrying its own copy of the formula and computes from the shared module. Its identity is unchanged — it stays pinned to `SPWS-2026-2027` by season code.** **Amended 2026-09-28 by [ADR-103](adr/103-spws-place-medal-engine-per-type.md):** the annex becomes the signed-off 64 × 64 table (1–3 flat, 4–31 SPWS, 32–64 EVF) with a medal table for K = 1–31 and the per-type coefficients. **Amended 2026-09-30 by [ADR-104](adr/104-spws-evf-joined-engine-replaces-place-medal.md):** the annex is rewritten for the joined rule — „W skrócie”, the tools, then rules §§ 1–6 — and refuses any engine but `SPWS_EVF_JOINED_V1_2026_2027`; address, bilingual switch, season pin and `noindex` unchanged. **Amended 2026-10-04** (ADR-090 amendment 2026-10-03): the site frames a generated PROD copy, `embed/tabela-punktacji.html`, on `/tabela-punktacji/`; the github.io copy is CERT (ADR-109); the controls and colours follow the calculator's. Content, order, season pin and `noindex` unchanged. | FR-59, ADR-011, ADR-015, ADR-085, ADR-090 |
| [ADR-093](adr/093-registration-as-birth-year-source.md) | **Accepted** (2026-09-12); database and form implemented, operator alert implemented. **Registration as an authoritative birth-year source.** `fn_match_registration_fencer` matches the exact tuple and nothing else — correct, because it can never merge two people, but it has no near-miss path, so a birth year off by one is indistinguishable from a newcomer and the same fencer reaches the organizer's software twice. Measured on PROD 2026-09-12: **all seven** of PPW1-2026-2027's unmatched registrations were near misses (BUJKO and STAŃCZYK on birth year, KRZYSZTOF Łęcki with the name fields exchanged, four genuinely new). **Supersedes ADR-079 §1**, the read-only invariant, and its "by construction" security consequence; a fencer's own declaration about their own birth year outranks a scraped value, and 20 PROD rows are still flagged estimated, 18 of them with results. `fn_registration_identity_candidates` scans by NAME — which is also how it reaches the nine fencers whose birth year is NULL, unreachable by equality — and classifies every candidate `EXACT|SWAPPED|BY_NULL|BY_DIFFERS` **without deciding**; returning all of them is the safety property, since `tbl_fencer` has no uniqueness constraint on name+birth year and PROD carries two live same-name pairs (#197 MŁYNEK Janusz 1951 with 19 results beside #356, 1984). A six-rung order resolves it, where "exactly one" is the order itself. `fn_confirm_registration_identity` writes under four guards: the row's `uuid_edit_token`, a candidate set **recomputed server-side** (without which it would be a rewrite-any-fencer's-birth-year primitive), confirmed years never touched by a rule, and a **plain UPDATE** so `trg_fencer_change_enqueue` re-queues every affected event — `trg_assert_result_vcat` does not fire on `tbl_fencer`, so bypassing it would leave the ranking inconsistent with no error. An **already-confirmed** year cannot be changed by the public at all — only PROPOSED. The first implementation made it merely *loud*, and the gap was demonstrated rather than argued: an anonymous caller knowing only "BUJKO Paulina" moved a confirmed 1979 to 1900 with no human answering, because `ADOPT_DECLARED` is a PARAMETER, not a click, and the edit token is no obstacle to a caller who mints it for a row they just created. `20260912000003` removes the capability rather than narrowing it: the public records a PENDING row and touches nothing, `fn_apply_identity_override` is administrator-only, and the Telegram alert carries the proposal for a decision. `IdentityProposals.svelte` lists what is pending at the top of the birth-year review tab — invisible when empty, since a panel that shows an empty frame daily trains the reader to scroll past the one day it matters — and a proposal nobody can see is a correction that never happens. Verified against a running LOCAL: anon is refused on both the table read and the apply RPC (`42501`), so the panel is the second of two independent controls. ADR-083's pgTAP 52.7 caught that Postgres had granted the claim function to PUBLIC by default — anon could have silenced the alert. Amends ADR-080 §2's restatement of the invariant. New: `20260912000001`, `20260912000002`, `supabase/tests/75_*` (75.1–75.13), vitest 6.30–6.42, pytest N5.8–N5.11, `scripts/mirror-prod-local.sh`. Open: rung 2 is unreachable from the form and is proposed for the reconciliation report. | FR-124, ADR-047, ADR-071, ADR-072, ADR-078, ADR-079, ADR-080, ADR-083 |
| [ADR-094](adr/094-release-docs-only-skip.md) | **Accepted** (drafted 2026-09-13 and in force since; signed off 2026-10-31). **Release gate skips build/deploy for documentation-only CI runs.** `release.yml`'s `build` job ran on every green `CI` completion on `main` regardless of what changed, so a `doc/`-only or root-Markdown-only commit still walked the full build → deploy-pages/deploy-cert/deploy-prod chain — a frontend rebuild, CERT/PROD fingerprint verification, Edge Function redeploys, and the security-posture check on both cloud environments, none of which differ from what is already live. A new `gate` job resolves the diff range since CI's previous completed run on `main` (`workflow_run` carries no `before` SHA, unlike the `push` event `ci.yml` reads) and runs `scripts/release-gate.sh`, which treats a path as non-deployable only under the `^(doc/|\.claude/|\.agents/|CLAUDE\.md$|AGENTS?\.md$|README\.md$|deployed_migrations\.json$|release-manifest\.json$)` pattern — a path test, not an extension test, so it catches the ADR-082 generated HTML twin alongside its Markdown source, while `frontend/public/*.html` (the deployed scoring-annex/calculator pages) still deploys. `build` moves from `if: ... || conclusion == 'success'` to `needs: gate` + `if: needs.gate.outputs.deploy == 'true'`; every other job already depended on `build`, so the whole chain skips for free. Fails open: `workflow_dispatch`, an unresolvable or empty base/head SHA, base equal to head, or an empty diff all deploy unconditionally. **Amended 2026-09-13:** the two root-level tracking files the Release workflow's own jobs commit after every run (`deployed_migrations.json`, `release-manifest.json`) are now exempt by exact filename — observed live the same day, one of them landing in a later diff range from an unrelated Release run silently forced a redeploy on a genuinely docs-only push, defeating this ADR's whole purpose. **Amends ADR-011**'s trigger description. New: `scripts/release-gate.sh`, `python/tests/test_release_docs_only_gate.py` (13 cases). **Amended 2026-10-24:** the range starts at the commit PROD last deployed (`deployed_migrations.json` `.prod.last_sha`), not at CI's previous run, so a change whose release never ran stays in the range until PROD has it; `deploy-cert` and `deploy-prod` record their commit on every deploy, not only when a migration applied (which answers rejected alternative 4), and the CERT tracking commit writes `release-manifest.json`; a base that is not an ancestor of the head deploys. Open: the classifier is repo-root-only — a comment-only change inside `frontend/` still deploys; judged not worth narrowing given the false-skip risk in the directory that builds the shipped artifact. **Amended 2026-10-31:** `.claude/` and `.agents/` (the agents' skills and settings, which nothing builds or deploys) are non-deployable as directory prefixes; a root file merely named like them still deploys (RTM NAMING.07; plan `branch-names-and-merge-messages-2026-10-31.html` N2 A). **Amended 2026-11-01:** the gate also outputs the range it measured (`base`, `head`; for a manual start, main as checked out) for the Release notes, and writes its verdict with the changed paths onto the run's Summary page; no decision changes, and base equal to head still deploys (RTM RELNOTES.12–13; plan `release-notes-on-every-release-run-2026-11-01.html` R2 A, F1 A). | ADR-011 |

## Appendix D — Test Baseline

<!-- CI coherence check (Gate 3) reads the pgTAP total from this line -->
- pgTAP total: 1992 assertions (2026-11-29, ADR-121 and ADR-081 amendments: +10 INPUT.ASCODE in `145_input_fingerprint_as_code.sql`, +9 MIRROR.DRY in `146_mirror_dry_run.sql`; 2026-11-29, ADR-121: +24 FTL.APILEDGER in `142_ftl_api_ledger_and_kept_list.sql`; 2026-11-29, ADR-121: +27 EVENT.WEAPONS in `143_event_weapons_from_results.sql`; 2026-11-29, ADR-121: +4 MIRROR.RENAME in `144_mirror_renamed_event.sql`; 2026-11-22, FR-176: +46 REVFC in `141_event_revenue_report.sql`; 2026-11-22, FR-175: +22 ELRANK in `140_registration_entry_ranks.sql`; 2026-11-22, FR-174: +51 EVFSEED in `139_evf_seed_ranks.sql`; 2026-11-22, FR-173: +28 RFAC in `138_registration_name_suggestions.sql`; 2026-11-22, I27: +8 RFAC in `137_fold_name_all_letters.sql`; 2026-11-22, FR-172: +9 RNAT in `136_roster_nationality.sql`; 2026-11-22, FR-170: +13 RFADM in `133_registration_admin_edit.sql`, +12 RFADM in `135_registration_admin_edit_roster.sql`; 2026-11-22, FR-171: +7 EVFCTRY in `134_evf_ranking_fencer.sql`; 2026-11-21, FR-169: +14 RFCTRY in `132_registration_country.sql`; 2026-11-21, FR-168: +15 RFYEAR in `131_registration_birth_year.sql`; 2026-11-21, FR-167: +26 RFNAME in `130_registration_names.sql`; 2026-11-17, FR-166: +4 REGDEL in `129_registration_admin_delete.sql`; 2026-11-04, closing plan rev 5 N2: +2 EVENT.PAST in `128_no_open_event_outside_active_season.sql`; 2026-11-04, ADR-120: +14 FTL.LEDGER in `125_ftl_read_ledger.sql`, +12 FTL.SESSION in `126_ftl_session.sql`, +3 SYNC.BUDGET in `127_results_sync_budget_verdict.sql`; 2026-11-01, ADR-119 G47: +13 SYNC.DEDUP in `124_results_sync_cycle.sql`; 2026-11-01, ADR-119 release 3a: +16 SYNC.PAUSE in `123_results_sync_event.sql`; 2026-10-31, ADR-119 release 2: +21 APPLY.REPLACE/APPLY.RESERVE in `120_promote_apply_replace.sql`, +8 LEDGER.01 in `121_ingest_run_promote.sql`, +4 RUN.PRIOR in `122_ingest_run_prior.sql`). Earlier changes and their notes: [test baseline history](archive/legacy-2026-07/test-baseline-history.md).

Measured on 2026-10-31. Only the pgTAP total is checked by CI (Gate 3); the other counts are a dated measurement.

| Suite | Count | Files | Location |
|-------|-------|-------|----------|
| pgTAP | 1603 | 123 | `supabase/tests/` |
| pytest | 2460 (2446 pass, 14 skip; 2 deselected by configuration) | 160 | `python/tests/` |
| vitest | 1256 | 73 | `frontend/tests/` |
| Playwright | 62 | 4 | `frontend/e2e/` |
| **Total** | **5381** | | |
