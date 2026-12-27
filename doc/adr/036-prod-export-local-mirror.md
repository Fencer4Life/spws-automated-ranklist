# ADR-036: PROD Export & Local Mirror (Single Monolithic Dump)

**Status:** Implemented (amended 2026-07-14, 2026-09-12 and 2026-10-03 — the seed carries PROD's fencer ids, ADR-108; 2026-10-04 — the mirror loads registrations by the refresh's copy, §3 of the 2026-10-03 amendment; 2026-10-25 — a CERT export is `seed_cert_<date>.sql` and never moves `seed_prod_latest.sql`; 2026-11-01 — a rejected token fails the mirror check (ADR-119 G21), and every Management API token reader takes `.env` before the environment; 2026-11-30 (signed off 2026-11-30) — the mirror copies PROD's two EVF ranking tables to LOCAL; see the amendments)
**Date:** 2026-04-12  
**Source:** ADR-027 (Full-Season Seed Export), ADR-026 (CERT→PROD Promotion)
**Amended by:** this ADR's amendment of 2026-10-25 (D4 A: the mirror also loads CERT's stored PZSz start lists; D5 A: the seed load takes the roster's first names through the writer's rule).

## Context

After the CERT/PROD data integrity audit (2026-04-12), we needed local DB to be an exact mirror of PROD. The original multi-file approach (per-category SQL files loaded via config.toml glob) was fragile — directory naming mismatches, duplicate INSERTs across files, and complex ordering dependencies.

## Decision

Replace the multi-file seed approach with a **single monolithic SQL dump** — one timestamped file that recreates all data in one shot.

### Schema-driven export (future-proof)

The export script does NOT hardcode column names. For each table it:
1. Queries `information_schema.columns` at runtime to discover ALL columns
2. Skips only auto-generated columns (`id_*` serial PKs, `ts_created`, `ts_updated`)
3. Generates INSERT statements with all remaining columns

Any column added in future migrations is automatically included without code changes.

### Tables exported (in FK-safe order)

| Order | Table | Notes |
|-------|-------|-------|
| 1 | `tbl_season` | All seasons |
| 2 | `tbl_organizer` | All organizers |
| 3 | `tbl_scoring_config` | JSONB ranking rules per season (via UPDATE after trigger-created defaults) |
| 4 | `tbl_fencer` | All columns: surname, first name, birth year, estimated, nationality, gender, club, aliases |
| 5 | `tbl_event` | All columns: code, name, location, country, venue, dates, URLs, registration, fees, weapons, status |
| 6 | `tbl_tournament` | All columns: code, name, type, weapon, gender, category, date, participants, multiplier, URLs, status |
| 7 | `tbl_result` | Fencer FK via name lookup, tournament FK via code lookup, place, score |
| 8 | `tbl_match_candidate` | Identity audit trail for results. FK via result (tournament+place+fencer) + fencer name lookup |

### What's NOT exported (by design)

- `tbl_audit_log` — runtime audit trail
- Auth users — local: `reset-dev.sh`, cloud: Dashboard
- Schema/migrations — code artifacts, not data

### Output

```
supabase/seed_prod_2026-04-12.sql    # timestamped dump
supabase/seed_prod_latest.sql        # symlink to latest dump
```

`config.toml` loads `seed_prod_latest.sql` as the sole seed file during `supabase db reset`.

## Scripts

| Script | Purpose | Usage |
|--------|---------|-------|
| `scripts/export-prod.sh` | Export PROD → single timestamped SQL file | `./scripts/export-prod.sh` |
| `scripts/mirror-prod.sh` | Export + reset + verify (one command) | `./scripts/mirror-prod.sh` |

## Operations Manual

### Quick: One-command mirror

```bash
./scripts/mirror-prod.sh
```

### Step-by-step

#### Prerequisites
- Supabase CLI running locally (`supabase start`)
- Python venv activated (`source .venv/bin/activate`)
- Docker running (for local PostgreSQL)

#### Step 1: Export PROD

```bash
./scripts/export-prod.sh
```

What happens:
1. Connects to PROD via Supabase Management API
2. Discovers all columns for each table from `information_schema.columns`
3. Queries all rows from each table in FK-safe order
4. Writes `supabase/seed_prod_YYYY-MM-DD.sql` with:
   - Season INSERTs
   - Organizer INSERTs
   - Scoring config UPDATEs (trigger creates defaults, then override with PROD values)
   - Fencer bulk INSERT (all columns)
   - Per-event block: event INSERT + tournament INSERTs + result INSERTs
5. Updates `seed_prod_latest.sql` symlink

#### Step 2: Reset local DB

```bash
./scripts/reset-dev.sh
```

`supabase db reset` applies migrations then loads `seed_prod_latest.sql` via config.toml. Creates admin user.

#### Step 3: Verify

```bash
python -m pytest python/tests/test_prod_mirror.py -v
```

Compares row counts for all 7 tables between PROD (Management API) and local (docker exec). Any mismatch = FAIL.

#### Step 4: Run all test suites

```bash
supabase test db
python -m pytest python/tests/ -v
cd frontend && npm test
```

### Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| Management API 429/502 | Rate limit / outage | Script auto-retries 3x with backoff |
| Mirror test fails | Stale dump | Re-run `./scripts/export-prod.sh` |
| pgTAP tests fail | Test uses hardcoded IDs or stale expected values | Fix test |

## Alternatives Considered

1. **Multi-file per-category approach (ADR-027)** — rejected; directory naming mismatches, duplicate INSERTs, fragile glob ordering
2. **pg_dump/pg_restore** — rejected; port 5432 is blocked on cloud Supabase
3. **Supabase REST API export** — rejected; service_role key blocked in some contexts

## Consequences

- Local DB mirrors PROD with one command
- Schema-driven: future columns auto-included
- Timestamped dumps provide rollback snapshots
- Old per-category seed files (`supabase/data/`, `seed.sql`, `seed_tbl_fencer.sql`) replaced by single file

## Full Operations Guide

See **`doc/archive/legacy-2026-07/cicd-operations-manual.md` §11 (Environment Sync)** for complete step-by-step procedures for all sync operations (PROD → local, PROD → CERT, data audit).

## Amendment (2026-07-14) — name-lookup reconstruction & fresh-bootstrap migration ordering

Two latent constraints on this dump surfaced during the 2026-07 fencer birth-year
reconciliation (worked example and evidence: `doc/plans/fencer-birth-year-master-list-2026-07.html`).
Neither changes the export design; both make explicit a property it always had.

### 1. Name-based FK reconstruction must disambiguate duplicate names

The dump resolves `tbl_result` (and `tbl_match_candidate`) fencer FKs by name lookup —
`(SELECT id_fencer FROM tbl_fencer WHERE txt_surname = … AND txt_first_name = … LIMIT 1)`
— see *Tables exported* (rows 7–8). This is safe only while `(surname, first_name)` is
unique. When master data legitimately contains two different people who share both —
e.g. `MŁYNEK Janusz` born 1951 (SABRE veteran) and `MŁYNEK Janusz` born 1984, or the two
`KRAWCZYK Paweł` (1954 / 1989) — that `LIMIT 1` has no `ORDER BY` and resolves to an
**arbitrary** one of them. On a fresh `supabase db reset` the wrong pick lands a historical
result in a bracket its birth year does not support, and the fail-loud `fn_assert_result_vcat`
trigger (ADR-047) correctly aborts the seed load.

**Rule:** whenever the roster contains a duplicate `surname+first_name` pair, every
name-based lookup for those fencers in the dump must carry a disambiguating
`AND int_birth_year = <year>` qualifier. `export_seed_local` must emit the qualified form
for any name it detects more than once. (Applied 2026-07-14: 38 `MŁYNEK Janusz` lookups in
`seed_prod_2026-06-28.sql` were birth-year-qualified.)

### 2. Data migrations that reference seeded rows must no-op safely on a fresh bootstrap

*Step 2* records the ordering: `supabase db reset` **applies all migrations first, then loads
this dump.** So a migration timestamped *after* the dump runs against **empty** tables on a
from-scratch build — which is exactly what CI's `supabase start` does — even though every
referenced row exists on the long-running LOCAL/CERT/PROD tiers (those apply migrations
incrementally *onto* already-seeded data and never rebuild from zero).

**Rule:** a data migration that resolves pre-existing rows by name (or otherwise assumes
seeded data) must **guard the lookup and skip with a `NOTICE`** when the row is absent, rather
than call a fail-loud RPC (e.g. `fn_update_fencer_birth_year`, which `RAISE EXCEPTION`s on a
NULL id) directly. On the seeded tiers the guard is a harmless no-op; on the fresh-bootstrap
build it lets the migration sequence complete. (Applied 2026-07-14: the 10 birth-year
corrections were wrapped in a guarded `DO` block — commit `66faf5e`.)

## Amendment (2026-09-12) — the seed must be idempotent against the migrations that precede it

The 2026-07-14 amendment established that a fresh bootstrap runs **every migration
before this dump**. It drew one consequence — name lookups must disambiguate duplicate
names — and stopped one step short of the general rule. Three defects found while
rebuilding LOCAL from a dump taken on 2026-09-12, the first PROD export after PZSz
reached the organizer table:

### 1. The seed could not load at all

Migration `20260903000001` inserts the PZSz organizer, and does so idempotently — its
own comment says this is so *"the seed dump that follows on a fresh bootstrap cannot
duplicate it"*. But the guard was only on the migration's side. The dump emitted a
plain `INSERT INTO tbl_organizer`, so the migration inserted PZSz, the seed inserted it
again, and the whole seed aborted on `idx_organizer_code`. **Two idempotent halves are
not idempotent together unless both guard.** The dump now upserts on `txt_code`, and
the dump wins, because it *is* the PROD truth: a migration seeding a placeholder must
not mask the real payee and IBAN behind it.

### 2. LOCAL was never a copy of PROD, and was wrong where it mattered most

Three data migrations add fencers by hand (`20260714000003`'s fifteen reconciled rows,
plus KOSZYK and CISZEWSKA/SZUMIELEWICZ). All three carry `WHERE NOT EXISTS` guards —
which pass, because on a fresh bootstrap they run against an **empty table**. The seed
then inserted the same eighteen people a second time.

| | LOCAL, before | PROD |
| --- | --- | --- |
| Fencers | 385 | 367 |
| Same-name pairs | 17 | 2 |
| Duplicate exact triples | 17 | 0 |

Those phantom pairs are not inert: same-name collisions are exactly the input that
makes identity resolution ambiguous (ADR-093), so every local test of duplicate-name
behaviour had been running against eight times the collisions PROD actually has. The
dump now skips anyone already present on the identity triple, comparing birth years
with `IS NOT DISTINCT FROM` — `= NULL` is never true, so the nine fencers with no birth
year would otherwise duplicate on every reset.

A guard on the migration protects against re-running the migration. Only a guard on the
**seed** protects against the seed.

### 3. The suite was calibrated to a seed snapshot

Refreshing the dump from 2026-08-08 to 2026-09-12 turned six pgTAP files red, none of
them because code had changed. Four were latent defects the old snapshot had hidden:
`19_phase3_wizard` and `74_no_evf_season_skeletons` deleted a season's events without
clearing the tournaments that now hang off them, and `54_evf_calendar_prior_link_reassignment`
and `63_prod_mirror_rename` looked up events by EVF calendar id with no season scope —
so `SELECT INTO` silently bound a **real** PROD event and renamed it. Two were genuine
data drift: `56.25`'s PEW count (PROD consolidated PEW9/11/12/14) and `67.4`, which
asserted that *no* event shows the moved-date pill — true in August, and false since
EVF moved PEW14ef-2026-2027. All six are fixed; `67.4` is restated as "nothing
*unexpected*", which survives both a genuine mover appearing and this one ageing out.

The rule this amendment adds: **a refresh of the dump is a change to the test suite's
inputs, and must be run through the full suite before the `seed_prod_latest.sql`
pointer is moved.** `scripts/mirror-prod-local.sh` rebuilds LOCAL as a faithful PROD
copy for exactly this check, and deliberately restores that pointer on any exit so a
local experiment cannot silently become a CI change.

## Amendment (2026-10-03) — the seed carries PROD's fencer ids; CERT starts from PROD's master data

[ADR-108](108-promote-replays-verified-cert-ingestion.md) §3 makes fencer ids identical on LOCAL, CERT and PROD. The rule is the administrator's: the fencer id is the same everywhere, and nothing is guessed.

On 3 October 2026, LOCAL held 373 fencers with ids up to 971, against PROD's 367 with ids 1–367. That is because *Schema-driven export* above skips `id_*` columns, and results find their fencer through a name lookup.

### 1. Export and load keep the id

- **Export.** `export_seed.py` exports `tbl_fencer.id_fencer`, and writes every fencer reference (`tbl_result`, `tbl_match_candidate`) with the id itself. The name lookup, and with it the birth-year qualifier of the 2026-07-14 amendment §1, is retired for fencers.
- **Load.** It inserts fencers at PROD's ids. The fencers that data migrations create on a fresh bootstrap (2026-09-12 amendment §2) already exist under other ids. The load renumbers them with `fn_align_fencers_to`, the routine the CERT refresh uses, and then sets the id sequence past the highest id.
- **Check.** `scripts/mirror-prod-local.sh` and the CI bootstrap compare LOCAL's roster with PROD's, id for id (names, birth year, confirmed flag, gender), and fail on any difference.

The 2026-09-12 rule applies to the first id-keeping seed: the full suite passes on it before the `seed_prod_latest.sql` pointer moves.

**Implemented 2026-10-03.**

- **The load.** The seed's fencer section is one call, `SELECT fn_seed_load_fencers(<PROD's roster>::jsonb, <PROD's id sequence>)` (migration `20261003000013`).
  - It pairs every fencer already present with exactly one roster row, by name and birth year, and refuses by name a fencer the roster lacks (`SEED_FENCER_NOT_IN_ROSTER`) or one that two rows describe (`SEED_FENCER_AMBIGUOUS`).
  - It then calls `fn_align_fencers_to`. Its post-check that the roster equals the one given is the bootstrap's check against PROD.
- **Results.** Every result carries PROD's `id_fencer`. `fencer_lookup` and its tests are removed.
- **The mirror check.** `python -m python.pipeline.promotion.refresh --target local --mode verify` compares LOCAL with live PROD, id for id, and `scripts/mirror-prod-local.sh` stops on any difference. Its registrations now carry PROD's ids.
- **First id-keeping seed.** `seed_prod_2026-10-03.sql`, re-exported the same day. LOCAL rebuilt from it equals PROD id for id, roster and all 2,878 finished-season results, with no refresh.
- **Tests.** pgTAP SEED.01–08; pytest PROMO.SEED.01–05.

### 2. CERT is refreshed from PROD before every CERT ingestion

ADR-108 §2 adds a sanctioned PROD → CERT flow for **master data only**. It covers:

- the whole roster, with identical ids;
- PROD's registrations for the event being ingested, without e-mail hash, edit token or consent stamp.

It reads PROD over a read-only connection and never writes it. Results still flow PROD → LOCAL only, and CERT's results come from CERT's own ingestion.

### 3. The mirror loads registrations by the refresh's copy (2026-10-04)

`scripts/mirror-prod-local.sh` step 5 loads PROD's registrations with `python -m python.pipeline.promotion.refresh --target local --mode registrations` (`run_copy_registrations`). It writes no registration SQL of its own.

- **What it copies.** Every PROD event with entries goes through `fn_replace_event_registrations`, the call the CERT refresh makes. It carries the columns the ingestion reads: names, gender, declared birth year, weapons, FTL name, club and the fencer link. The e-mail hash, edit token and consent stamp stay on PROD.
- **Guards.** LOCAL only: CERT copies the ingested event's registrations in the refresh apply (§2). The copy refuses unless LOCAL's roster equals PROD's, id for id. Afterwards it fails unless each event's registrations part of `fn_event_input_fingerprint` equals PROD's.
- **Why.** Step 5 used to build its own `INSERT`s. They left out the club and FTL name and added the consent stamp. Both sides held 90 PPW1 entries, yet the registrations part differed. On 3 October 2026 promote's LOCAL rehearsal therefore stopped at `input.registrations` until the refresh's copy was run by hand (`doc/plans/promote-rehearsal-2026-10-03.html`, step 7).
- **Verified 2026-10-04.** The copy loaded PROD's 108 entries: PPW1 2026/27 with 90 and PEW5efs 2026/27 with 18. Afterwards LOCAL's whole input fingerprint for both events equals PROD's. The whole pgTAP suite passes on that mirror, PROD's registrations included (106 files, 1,395 assertions), once test 101 scoped its lookups by name to its own fixture event.
- **Tests.** pytest PROMO.REFRESH.24–28 (`test_promotion_refresh.py`); .28 pins that the mirror script calls the copy and writes no registration SQL.

## Amendment (2026-10-25) — a CERT export is named for CERT and never becomes the PROD seed

`export-seed.yml` has a `source` choice, `prod` by default or `cert` by hand. `export_seed.py` named every file `seed_prod_<date>.sql` and pointed `seed_prod_latest.sql` at it, whichever project `--ref` named. A CERT export therefore became the seed that CI, a LOCAL boot (`config.toml` `[db.seed]`) and `seed-remote.sh` load, under PROD's name, against this ADR's rule that the seed is PROD's data. The user answered question E1 on the W2 sign-off sheet (`doc/plans/github-actions-w2-sign-off-2026-10-25.html`) with A on 25 October 2026.

- **Naming.** `export_seed.py --env cert` writes `supabase/seed_cert_<date>.sql` and leaves `seed_prod_latest.sql` where it pointed. `--env` takes `prod` (the default) or `cert` and refuses anything else. A PROD export is unchanged.
- **Workflow.** `export-seed.yml` passes its `source` as `--env` and stages only `supabase/seed_<source>_*.sql`, so a CERT export never stages the PROD pointer. `promote.yml` and `promote-season.yml` export PROD and are unchanged.
- **A CERT seed is a snapshot.** Nothing loads `seed_cert_<date>.sql`. It has no `latest` pointer of its own.
- **Tests.** pytest SEEDNAME.01–04 (`python/tests/test_seed_export_naming.py`).

## Related ADRs

- **ADR-027** (Full-Season Seed Export) — superseded by this ADR for local mirroring
- **ADR-026** (CERT→PROD Promotion) — data promotion workflow this export complements
- **ADR-014** (Delete-Reimport Strategy) — idempotent INSERT patterns reused
- **ADR-047** (V-cat invariant trigger) — the fail-loud `fn_assert_result_vcat` that the
  amendment's disambiguation rule keeps satisfiable on a fresh reset
- **ADR-056** (correction-migration pattern) — the guarded no-op rule extends its
  skip-true-no-ops precedent to fresh-bootstrap absence

## Amendment (2026-10-25) — the mirror loads CERT's PZSz start lists (D4 A)

The PZSz start lists are CERT's stored inputs ([ADR-112](112-pzsz-start-lists-are-stored-inputs.md)), in no seed, so after `scripts/mirror-prod-local.sh` LOCAL held none and a LOCAL PZSz ingest could not run; a copy by hand, out of order, then fed an ingest an older list (25 October 2026). The mirror's step 6 runs `python -m python.tools.mirror_start_lists`: CERT's rows are read inside a read-only transaction, in CERT's id order, and replayed through LOCAL's own `fn_pzsz_start_list_store`, so the newest version of every list is CERT's newest; the step fails otherwise. It writes only LOCAL. Signed off as D4 A (`doc/plans/pzsz-results-url-rca-2026-10-25.html`). Tests: LOCALSL.01–04 (`python/tests/test_mirror_start_lists.py`).

**The seed load and first names in capitals (D5 A).** `trg_trim_fencer_names` now gives a first name written wholly in capitals initial capitals (`fn_first_name_initial_capitals`, migration `20261025000004`). A fresh bootstrap runs that migration before the seed, and every seed exported before it holds three such names (`EMILIA`, `MACIEJ`, `KAROL`), so the trigger stored `Emilia` and `fn_align_fencers_to` refused the roster as not equal to the one given (`ALIGN_ROSTER_MISMATCH`): CI's bootstrap would have failed on every run. Found on LOCAL before the release. `fn_seed_load_fencers` therefore takes the roster's first names through the same rule before it pairs and aligns, so the roster it checks is the one the trigger stores. A bootstrap from `seed_prod_2026-10-17.sql` then stores the three names with initial capitals and passes. Test: pgTAP SEED.09 (`supabase/tests/99_seed_load_fencers.sql`).

## Amendment (2026-11-01, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3, G21) — a rejected token fails the mirror check

Step 3's check (`python/tests/test_prod_mirror.py`) skipped when the Management API answered 401, exactly as when no token is set. On 31 Oct 2026 the token in a session's environment was a stale one, so the check said nothing while LOCAL held three fencers PROD did not (376 against 373). A token that is set but rejected now fails it: "SUPABASE_ACCESS_TOKEN was rejected (HTTP 401) … fix it where your environment sets it", with no token shown. No token at all still skips it, as in CI. The stale value is the user's to remove where their environment sets it. Signed B by the user on 2026-11-01. Tests MIRROR.TOKEN.01–02 (`python/tests/test_prod_mirror_token.py`, which runs without a token).

## Amendment (2026-11-01) — every Management API token reader takes `.env` first

The amendment above left a stale token in a session's environment as "the user's to remove". The readers were the defect: every Python reader and six shell scripts read `SUPABASE_ACCESS_TOKEN` from the process environment only, so on 1 Nov 2026 preflight's `test_prod_mirror.py` failed with HTTP 401 while the checkout's `.env` held a working token. Only `scripts/cloud-sql.sh` took `.env` first (since 2026-08-17), and `scripts/mirror-prod-local.sh` read `.env` alone.

Every reader now keeps one rule, written once per language: `python/supabase_token.py` (`supabase_access_token()`) and `scripts/supabase-token.sh` (sourced, never run: `supabase_access_token` prints the value, `export_supabase_access_token` sets and exports it for a child such as the supabase CLI).

1. The first `SUPABASE_ACCESS_TOKEN=` line of the checkout's `.env`, without quotes or carriage returns (`cloud-sql.sh`'s reading, unchanged).
2. Otherwise the process environment's value.
3. `CLOUD_SQL_TOKEN_FROM_ENV=1` swaps 1 and 2.
4. `SUPABASE_TOKEN_ENV_FILE` names a file to read instead of `.env`. `python/tests/conftest.py` points it at a missing file for every test, so no test is handed the real token; only `test_prod_mirror.py`, marked `real_dotenv`, reads the checkout's `.env`.

CI ships no `.env` and injects the secret as an environment variable, so CI reads what it read before. The rejected-token failure now says where the token comes from ("read from .env when .env holds one, else from the environment; replace it there"), which replaces the amendment above's "fix it where your environment sets it" and its last-but-one sentence. `promote.py` and `promote_season.py` print "SUPABASE_ACCESS_TOKEN is required" and exit 1 instead of raising `KeyError`, and `audit_results.query_db` reads the token when it queries, not at import. Three things hold the rule: preflight fails on a Python read of the variable outside the helper (ENVTOKEN.05) and on a shell script that uses the token without sourcing the helper (ENVTOKEN.06), and the SessionStart hook names both helpers in every session's context (ENVTOKEN.09). Signed by the user on 2026-11-01 (T1 A, T2 A; `doc/plans/supabase-token-read-from-env-first-2026-11-01.html`). Tests ENVTOKEN.01–08 (`python/tests/test_supabase_token.py`), ENVTOKEN.09 (`python/tests/test_session_start.py`), MIRROR.TOKEN.01.

## Amendment (2026-11-30, FR-179 plan W5, Q7 A) — the mirror copies PROD's EVF ranking tables

**Status:** Accepted (the user signed this text in chat on 2026-11-30, „Sign all four”). The user signed the decision in the plan `doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html` (rev 2, signed in chat 2026-11-30: Q7 A).

Since FR-171 and FR-174, `tbl_evf_ranking_fencer` and `tbl_evf_ranking_place` hold the EVF ranking. Only the EVF read writes them, into CERT and PROD ([ADR-079](079-event-self-registration-identity.md), amendments of 2026-11-22). No seed holds them, so no ranked fencer's name goes into the repository. Thus after `scripts/mirror-prod-local.sh`, LOCAL held no EVF places, and an EVF event on LOCAL got no seed place (I147).

The mirror's new step 7 runs `python -m python.tools.mirror_evf_ranking`:

1. It reads both tables from PROD in a read-only transaction, as one JSON value.
2. It replaces both tables on LOCAL in one statement, with PROD's read dates. The statement inserts or updates by key, and then removes each row that PROD does not hold.
3. It compares the counts and the newest read date of each table with PROD. If one differs, the step fails and names it.
4. It refuses a writable PROD transport and a read-only LOCAL transport, as `mirror_start_lists` does.

The rows go only into LOCAL's database, never into a file. The tool also runs alone, so LOCAL gets the EVF places with no reset. Its first run on LOCAL waits for the user's word. Tests EVFMIRROR.01–05 (`python/tests/test_mirror_evf_ranking.py`).

## Amendment (2026-12-21) — a worktree with no `.env` reads the `.env` of the primary checkout

**Status:** Accepted (the user signed plan `doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html` rev 2, section 09 and decision P11 A, in chat on 2026-12-21: "Sign, proceed with the build"; built and released 2026-12-21, CERT and PROD, main `db4599fe`).

On 2026-12-21 a session made a worktree that had no `.env` file. `scripts/cloud-sql.sh` then took the token of the environment, which was old, and the Management API answered HTTP 401. The session start protocol links the `.env` file into the worktree that it makes. A worktree that a different tool makes has no link.

The two token readers now find the file in this sequence:

1. The file that `SUPABASE_TOKEN_ENV_FILE` names.
2. The `.env` file of the checkout.
3. In a worktree with no `.env` file, the `.env` file of the primary checkout. The `.git` file of a worktree names it (`gitdir: <primary>/.git/worktrees/<name>`).

The environment stays the source where no file has the token, as CI needs. `scripts/cloud-sql.sh` reads the project references from the same file as the token (`supabase_env_file`). The shell reader uses Bash builtins only, as before. Tests ENVTOKEN.12–14 (`python/tests/test_supabase_token.py`).
