# ADR-125: The Audit Log Records Changes, Old Machine Rows Move to Files, and a Daily Check Measures the Size

**Status:** Accepted (proposed 2026-12-08). The user signed the plan in chat on 2026-12-08: "otherwise all as recommended. I sign off, lets implement the detailed plan". The user signed this text in chat on 2026-12-08: "Sign as recommended" (R1 B, R2 B, R3 A, R4 A, R5 A, R6 A of `doc/plans/db-size-release-3-adr-drafts-2026-12-08.html`, rev 2). Releases 1 and 2 are on CERT and PROD (main `2c54765e`, `041fe7ee`, `96e52ed2`), and release 3 is on LOCAL (commit `37a7cf30`).

**Date:** 2026-12-08

**Amends:** [ADR-108](108-promote-replays-verified-cert-ingestion.md) (the readers of the audit log), [ADR-078](078-gdpr-data-handling.md) (§1 the inventory, §4 the erasure).

**Relates to:** ADR-036 (the audit log as runtime audit trail), ADR-061 (LOCAL has no Storage), ADR-072 (the recompute drain), ADR-083 (each new function is `service_role` only), ADR-102 (no change of a formula of the scoring engine), ADR-117 and ADR-118 (two readers).

**Source:** `doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html` (rev 2), `doc/plans/db-size-release-3-adr-drafts-2026-12-08.html` (rev 2), migrations `20261208000001`, `20261209000001`, `20261209000002`, `20261209000003`, `python/tools/audit_archive.py`, `python/tools/db_size_check.py`, `.github/workflows/audit-archive.yml`, `.github/workflows/event-close.yml`.

## Amendment (2026-12-08, by [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) — the Health snapshot and the telemetry limit)

- §8: the Health snapshot is one new step of the daily job `audit` of `event-close.yml`. It reads `fn_size_report` and writes one row of `tbl_health_snapshot` for each environment. The Size check stays the one alert for its three values.
- `tbl_audit_archive_config` gets one more column: the limit of the telemetry tables, 10 MB.
- The telemetry tables have no audit trigger. Their old days go to gzip files in a private bucket, with the same read-back check as §4.

The user signed ADR-126 on 8 Dec 2026. The column comes in release 1, and the Health snapshot in release 2.

## Context

The Supabase Free plan permits 0.5 GB of database for the organization. The Usage page adds the databases of CERT and PROD, and the template databases of each project. On the morning of 8 Dec 2026 the sum was 0.412 GB. A project also goes read-only above 500 MB of its own.

### 1.1 · The biggest tables (8 Dec 2026, before the remedy)

| No. | Table | CERT, MB | CERT rows | PROD, MB | PROD rows |
|---|---|---|---|---|---|
| 1 | `tbl_audit_log` | 244.49 | 86,434 | 71.09 | 50,179 |
| 2 | `tbl_result` | 2.36 | 3,133 | 1.66 | 3,133 |
| 3 | `tbl_match_candidate` | 1.84 | 3,056 | 1.15 | 3,056 |
| 4 | `tbl_evf_ranking_place` | 0.73 | 3,002 | 0.73 | 3,002 |
| 5 | `tbl_evf_ranking_fencer` | 0.64 | 2,680 | 0.64 | 2,680 |
| 6 | `tbl_tournament` | 0.52 | 887 | 0.52 | 887 |
|  | The full database | 270.7 |  | 93.1 |  |

In this section, 1 MB is 1,048,576 bytes, the unit of `pg_size_pretty`. The audit log was 90.3 % of CERT and 76.4 % of PROD.

### 1.2 · The size map: each megabyte has a name

| Part | CERT, MB | PROD, MB | What it is |
|---|---|---|---|
| `tbl_audit_log`, heap | 235.0 | 66.8 | The audit rows |
| `tbl_audit_log`, indexes | 8.8 | 2.6 | The primary key, `idx_audit_created`, `idx_audit_table_row` |
| `tbl_audit_log`, TOAST | 0.6 | 1.6 | The few rows above 2 kB |
| The other 41 tables of `public` | 9.3 | 6.9 | All SPWS data: fencers, events, tournaments, results |
| `pg_catalog` | 11.9 | 11.4 | The system tables of PostgreSQL |
| `pg_toast`, without the audit log | 2.9 | 2.3 | Long values: the source text of the functions |
| `auth` | 1.3 | 1.3 | 27 tables of Supabase Auth, 1 user |
| `storage` | 1.1 | 0.4 | The list of the stored files, not the files |
| Other schemas | 0.4 | 0.4 |  |
| `template0` and `template1` | 14.6 | 14.6 | Supabase counts them too |

### 1.3 · What the audit rows recorded

The analysis compared the two JSON columns of each UPDATE row, key for key. Each audit row is in one of four groups.

| Group | Content | PROD rows | PROD MB | CERT rows | CERT MB | Necessary? |
|---|---|---|---|---|---|---|
| G1 No change | The old row is equal to the new row, or only `ts_updated`, `ts_points_calc` or `id_scoring_revision` is different | 17,424 | 28.3 | 20,433 | 31.0 | No. No reader uses it. |
| G2 Delete and insert of results | A deleted result, the first score of the new row, the import status of the tournament | 30,319 | 33.4 | 47,891 | 49.8 | A small part. 87 % of the deleted results of PROD came back equal. |
| G3 New fencer ID | A result row where only `id_fencer` is different | 0 | 0.0 | 9,670 | 13.2 | No. One ALIGN_TO_PROD row holds the full map (ADR-108). |
| G4 Real change | An edit of an event, a tournament, a fencer or a season, and a deleted row | 2,436 | 2.6 | 8,440 | 8.4 | Yes. Five readers use it. |
| Total |  | 50,179 | 64.3 | 86,434 | 102.3 |  |

PROD needed 4 % of its audit bytes. CERT needed 9 %.

### 1.4 · Who writes the audit log, and who reads it

*Diagram 1 · Flow, before this record: the writers, their database functions, the audited tables, the audit trigger and the readers. The sizes are those of the morning of 8 Dec 2026.*

| Reader | What it reads | What it needs in the table |
|---|---|---|
| `fn_calendar_apply_fields` | The last `tbl_event` UPDATE row where one field is different, and if a person wrote it | Each `tbl_event` row with a real change, and `txt_admin_user` |
| `fn_event_details_set_at` (ADR-118) | The time of the last admin change of 11 detail fields of an event | The same |
| `fn_clear_calendar_results_links` (ADR-117) | If an admin changed a results link of an event | The same |
| `_details_set_sql` of `python/pipeline/promote.py` | On CERT: the time of the last change of the detail fields | The same, on CERT too |
| `fn_align_fencers_to` (ADR-108) | `id_row` of fencer rows, and the key `id_fencer` in the JSON | The key `id_fencer` at the top level of the JSON |

No view and no screen reads the audit log. No reader uses a result row or a tournament row, except the fencer alignment.

| Writer | Audit rows for each run | Rows with no change, before this record |
|---|---|---|
| The audit trigger `fn_audit_log` | 1 for each row of an UPDATE or a DELETE | Yes. It did not compare OLD and NEW. |
| The recompute drain (ADR-072) | For each tournament: 2 × results + 2 | Yes. 87 % of the results came back equal. |
| `fn_ingest_tournament_results` | 2 × results + 2 for each tournament | Yes. It deleted before it compared. |
| `fn_calc_tournament_scores` | 1 for each result + 1 | Yes. It wrote the status with no condition. |
| `fn_mirror_events_to_prod` | 32 for each run, 3 runs each day, July to October | It stopped on 30 October. |
| `fn_ingest_evf_calendar` | 22 each day on CERT | Yes. It set `id_prior_event` with no condition. Release 1 proved it with a test. |
| `fn_align_fencers_to` | 1 new row. It also writes old audit rows again. | It made free space, not rows. |
| A signed-in admin | 1 for each save: 169 rows on PROD, 257 on CERT | 17 rows on PROD, 41 on CERT |

### 1.5 · The root causes

- **The audit trigger did not compare the old row and the new row.** Each UPDATE made an audit row, also with no different value. This gave group G1.

- **The audit row held two full copies of the row.** A change of one status field of a tournament cost 1,488 bytes. The change itself is approximately 60 bytes.

- **The result ingest deleted and inserted each result, each time.** This gave group G2, and 95 % of the growth of PROD from 1 November.

- **CERT only: 132 MB of the audit log file was free space.** The fencer alignment wrote old audit rows 190,917 times. PostgreSQL makes a new copy of a row for each write.

### 1.6 · Heap, rows and free space

| Measure | CERT | PROD |
|---|---|---|
| Audit rows | 86,434 | 50,179 |
| Row bytes, MB | 102.3 | 64.3 |
| Average row, bytes | 1,241 | 1,343 |
| Pages of the heap (8 kB each) | 30,083 | 8,553 |
| Pages that hold a row | 19,278 | 8,512 |
| Empty pages, MB | 84.4 | 0.3 |
| Free space in the used pages, MB (estimate) | 48 | 2 |
| Row writes to old audit rows (`n_tup_upd`) | 190,917 | 0 |

PostgreSQL compresses a value only in a row above 2 kB. Thus the stored JSON was almost as large as its text.

### 1.7 · The audit rows of each month of 2026

| Month | CERT rows | CERT MB | PROD rows | PROD MB |
|---|---|---|---|---|
| May | 17,065 | 17.2 | 0 | 0.0 |
| June | 19,180 | 19.3 | 3,697 | 4.3 |
| July | 8,192 | 8.2 | 8,542 | 9.6 |
| August | 2,973 | 4.9 | 2,863 | 4.8 |
| September | 5,894 | 8.7 | 11,692 | 14.7 |
| October | 25,337 | 34.0 | 13,789 | 19.3 |
| November | 7,290 | 9.2 | 8,460 | 10.3 |
| December, to the 8th | 503 | 0.7 | 1,136 | 1.4 |

The largest day was 3 October on CERT: 15,939 audit rows from the first fencer alignment. With no change, the sum passed the limit between February and the end of August 2027.

## Decision

### 1 · The trigger records changes (D2, D3)

`fn_audit_log` writes no row for an UPDATE that changes only `ts_updated` or `ts_points_calc`. A row holds the changed columns, the key and the identity columns of its table. A DELETE keeps the full old row.

### 2 · An equal result import writes nothing (D4, D10)

`fn_ingest_tournament_results` compares the new results with the stored results. If they are equal, it deletes and inserts nothing. `fn_calc_tournament_scores` writes a score only if the score changes. `fn_ingest_evf_calendar` writes `id_prior_event` only if it changes. No formula of the scoring engine changes (ADR-102).

*Diagram 2 · Sequence: the recompute of one tournament with §1 and §2.*

### 3 · The protected rows stay in the table (D5)

`fn_audit_archive_movable` decides. The table shows each rule.

| Audit row | Moves to a file? |
|---|---|
| A row of a signed-in admin | Never |
| A row of `tbl_fencer` or `tbl_season` | Never |
| A special action, for example ALIGN_TO_PROD or DRAFT_COMMIT | Never |
| A deleted event or a deleted tournament | Never |
| A real change of an event, a tournament or a result | Never |
| A row with no change (G1) | Yes, at each age |
| A machine row of the results (G2, G3) | Yes, when it is older than `int_keep_days`: 90 days |

### 4 · A row leaves the table only after the tool reads its file back (D6)

The tool writes one gzip file of JSON lines, and one manifest, for each month and each id range. It reads the file back. Then `fn_audit_archive_delete` compares the count and the MD5 again, and only then deletes the rows. The files are in the private bucket `audit-archive`, with no policy for `anon` or `authenticated`. On LOCAL the files go to a folder outside the repository (ADR-061).

### 5 · Each call reads one short id range

The API stops a statement at 8 s, and PostgREST gives at most 1,000 rows in one answer. The database refuses a range of more than 1,000 ids (`AUDIT_ARCHIVE_RANGE`).

### 6 · The move runs each month (D7)

The job `audit` of `event-close.yml` moves the rows on the first day of a month, on CERT and on PROD. The days are in the one row of `tbl_audit_archive_config`.

### 7 · A one-time `VACUUM (FULL)` gave the space back (D8)

A DELETE does not make the file of a table smaller. Later moves leave free space that new rows fill.

### 8 · A daily check measures the size (D9)

The same job reads `fn_size_report` of CERT and of PROD. It sends one Telegram message if a value passes its limit. The limits are in the row of PROD.

| Limit | Value | Measured against |
|---|---|---|
| 1 | 250 MB | The databases of CERT and PROD together. The Free plan stops at 500 MB. |
| 2 | 500 MB | The files of CERT and PROD together. The Free plan stops at 1 GB. |
| 3 | 2,000 kB | The audit rows of one day, in one environment |

*Diagram 3 · Sequence: the job `audit` of the daily workflow, with §4 to §8.*

### 9 · A new reader of the audit log reads a protected row

If a new reader needs a machine row, it must read the files, or the protected list of §3 must grow first.

## The decisions of the plan

| No. | Question | Decision |
|---|---|---|
| D1 | Does the limit count each project or the organization? | The organization. The user read the Usage page on 8 Dec 2026. |
| D2 | An UPDATE with no change | No audit row |
| D3 | The content of an UPDATE row | The changed columns, the key and the identity columns |
| D4 | A result import with equal results | No delete and no insert |
| D5 | Which rows never move | The protected list of §3 (option C) |
| D6 | Where the old rows go | gzip files in a private bucket of Supabase Storage |
| D7 | The age of a machine row at the move | 90 days, in one configuration row |
| D8 | The free space | `VACUUM (FULL)`, one time for each environment |
| D9 | A check of the size | Each day, three limits |
| D10 | Each UPDATE with no condition | It gets a condition |
| D11 | The record | This record, and two amendments |
| D12 | `tbl_match_candidate` | No change. Issue I2 stays open. |
| Q1 | How long a machine row stays in the table | 90 days |
| Q2 | An erasure request and the files | The name is replaced, and the row stays (ADR-078, amendment) |

## Alternatives considered

| Option | Why not |
|---|---|
| Delete old audit rows with no copy | It gives the same size as the files. It loses the rows. The files cost approximately 5 MB. |
| No audit row for a write of a workflow | Two readers use the machine rows of `tbl_event`. A wrong recompute then leaves no record. |
| Remove the audit trigger of `tbl_result` | The record of a deleted result is the only proof of what the ranklist showed before. |
| A paid plan | The cause was waste. With this record, the Free plan is sufficient. |
| One summary audit row for each tournament | It adds a second form of audit row. The fencer alignment must then read that form too. |
| A longer statement time for `service_role` | It changes a role of CERT and PROD. A larger table can pass the new time too. |

## The result, measured on 8 Dec 2026

| Measure | CERT before | CERT after | PROD before | PROD after |
|---|---|---|---|---|
| Audit rows in the table | 86,434 | 31,760 | 50,179 | 23,469 |
| Audit rows in files | 0 | 54,674 | 0 | 26,710 |
| Archive files, with their size | 0 | 75 files, 3.0 MB | 0 | 41 files, 1.9 MB |
| `tbl_audit_log` on disk | 245 MB | 43 MB | 71 MB | 30 MB |
| The database of the project | 271 MB | 69 MB | 93 MB | 52 MB |
| All databases of the project, as the Usage page counts | 299.2 MB | 87.9 MB | 112.9 MB | 70.0 MB |
| Time of `VACUUM (FULL)`, with the API call |  | 11.2 s |  | 3.7 s |

*Diagram 4 · The databases of CERT and PROD together: 0.412 GB before, 0.158 GB after.*

The rows of the first three lines are counts. The lines "on disk" use the unit of `pg_size_pretty`. The line of the Usage page uses 1 MB = 1,000,000 bytes.

### 5.1 · Two errors of release 2, and their fixes

| Error | Cause | Fix |
|---|---|---|
| The first plan run on CERT stopped with a statement timeout (workflow run 48061336923). | One call read the full table of 244 MB: 16.1 s. The API role `authenticator` stops a statement at 8 s. | Each call reads one id range through the primary key: 0.6 to 1.1 s on CERT (migration `20261209000002`). |
| On LOCAL, a range of 2,000 ids came back with 1,000 rows. | PostgREST gives at most 1,000 rows in one answer. | The range is 1,000 ids, and the database refuses a wider range. The delete refused the cut file, and the table lost no row. |

## The next 9 years

The table shows the estimate of the plan for the sum of CERT and PROD at the end of each year, in MB. The limit is 476.8 MB in the unit of this table.

| End of year | No change | Writers only | Files only | This record | Files of this record, MB |
|---|---|---|---|---|---|
| 2027 | 607 | 276 | 138 | 87 | 16 |
| 2028 | 821 | 291 | 142 | 92 | 17 |
| 2029 | over | 306 | 146 | 96 | 18 |
| 2030 | over | 321 | 150 | 101 | 19 |
| 2031 | over | 336 | 154 | 105 | 20 |
| 2032 | over | 351 | 158 | 110 | 21 |
| 2033 | over | 366 | 162 | 114 | 22 |
| 2034 | over | 381 | 166 | 119 | 23 |
| 2035 | over | 396 | 170 | 123 | 24 |
| Part of the limit in 2035 |  | 83 % | 36 % | 26 % | 2 % of 1 GB |

The measure of 8 Dec after the remedy is 150.5 MB in this unit. It is above the 87 MB of 2027. The table still holds the rows of the last 90 days, and most of them have the old long form. The size check of §8 shows the real numbers each day.

## Consequences

- The sum fell from 0.412 GB to 0.158 GB.

- An old machine row is in a file, not in the table. `audit_archive find` and `restore` read it.

- A month can have more than one file. Each file has a manifest with the count, the MD5 and the id range.

- An erasure request changes the files too (ADR-078 §4, amendment of this record).

- The files hold personal data. The bucket stays private.

- Each PROD run of `audit-archive.yml` waits for the reviewer of the environment `production`. The monthly move in `event-close.yml` does not wait.

## Open items

| No. | Point | Next step |
|---|---|---|
| I2 | ADR-050 says that no code writes `tbl_match_candidate`. The result ingest writes it. | A later plan. The table costs approximately 4 MB in 9 years. |
| Q3 | The Usage page must show approximately 0.158 GB. | The user reads the page again. |
| WAL | CERT had 26 WAL files, 400 MB. WAL is on the disk, not in the database size. | Read the disk use on the dashboard. The disk limit is 1 GB for each project. |
| `tbl_ingest_run` | Approximately 27 kB for each run, 3 to 4 MB each year on CERT | The size check shows it. |
| 30 days | The plan asks for a read of the two sizes 30 days after release 3. | Report it in January 2027. |

## Tests

| Tests | File | They prove |
|---|---|---|
| AUDSZ.01 to 16 | `supabase/tests/152_audit_log_records_changes.sql` | §1 and §2: no row for no change, short rows, equal imports, each reader gives the same answer |
| AUDSZ.17 to 20i | `supabase/tests/153_audit_log_archive.sql` | §3 to §5: the protected list row by row, the page, the delete only for the same count and MD5, the id range |
| AUDSZ.21 to 27c | `python/tests/test_audit_archive.py` | §4 and §5: the file read back, no delete after a bad read-back, `find`, `restore`, `anonymize`, ranges of 1,000 ids |
| AUDSZ.28a to 28j | `supabase/tests/154_audit_log_size_check.sql` | §6 and §8: the configuration row and the size report |
| AUDSZ.29 to 31 | `python/tests/test_db_size_check.py` | §6 and §8: the three limits, one message, the job of `event-close.yml` |
