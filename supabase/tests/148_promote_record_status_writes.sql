-- =============================================================================
-- LEDGER.07 — the promote record holds the status and the write count (I144)
-- =============================================================================
-- Plan doc/plans/event-status-planned-to-completed-2026-11-29.html rev 12,
-- Q9 A, signed by the user in chat on 30 November 2026 ("Q9 as recommended").
--
-- On 30 November 2026 the promote of PPS2s-2026-2027 skipped the results,
-- because PROD held the result fingerprint of the CERT run: no result on
-- either side. It still wrote the record of the listings and set COMPLETED.
-- The record said only "skipped". fn_ingest_run_promote now also stores the
-- status of the plan and the write count of the apply. A run from before this
-- release replays its own code (promote.yml checks out the run's commit) and
-- sends neither, so the writer stores NULL for each and refuses nothing.
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(7);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2089-2090', DATE '2089-09-01', DATE '2090-06-30');
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
SELECT 'PPW7-2089-2090', 'LEDGER.07 fixture', id_season, (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS'),
       DATE '2089-10-10', DATE '2089-10-11', 'PLANNED'
  FROM tbl_season WHERE txt_code = 'SPWS-2089-2090';

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_ingest_run_open('PPW7-2089-2090', 'cert', repeat('a', 40), 2090,
                          'https://www.fencingtimelive.com/tournaments/eventSchedule/LEDGER7', NULL, NULL) AS run_id \gset

SELECT fn_ingest_run_promote(:run_id, jsonb_build_object(
  'outcome', 'skipped', 'fingerprint', repeat('f', 64), 'reason', NULL,
  'status', 'COMPLETED', 'writes', 1,
  'run_url', 'https://github.com/Fencer4Life/SPWSranklist/actions/runs/7'));

SELECT ok((SELECT jsonb_promote->>'outcome' FROM tbl_ingest_run WHERE id_ingest_run = :run_id) = 'skipped'
      AND (SELECT jsonb_promote->>'status' FROM tbl_ingest_run WHERE id_ingest_run = :run_id) = 'COMPLETED'
      AND (SELECT jsonb_promote->'writes' FROM tbl_ingest_run WHERE id_ingest_run = :run_id) = '1'::JSONB,
  'LEDGER.07 a skipped promote stores the status it set and the writes it made');

SELECT fn_ingest_run_promote(:run_id, jsonb_build_object(
  'outcome', 'applied', 'fingerprint', repeat('e', 64), 'reason', NULL, 'run_url', NULL));

SELECT ok((SELECT jsonb_promote->>'outcome' FROM tbl_ingest_run WHERE id_ingest_run = :run_id) = 'applied'
      AND (SELECT jsonb_promote ? 'status' AND jsonb_promote->>'status' IS NULL FROM tbl_ingest_run WHERE id_ingest_run = :run_id)
      AND (SELECT jsonb_promote ? 'writes' AND jsonb_promote->>'writes' IS NULL FROM tbl_ingest_run WHERE id_ingest_run = :run_id),
  'LEDGER.07 an entry from an older run, with no status and no writes, is stored with NULL for each');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'applied', 'fingerprint', repeat('f', 64), 'status', 'PLANNED', 'writes', 1))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_STATUS%',
  'LEDGER.07 a status other than IN_PROGRESS or COMPLETED is refused');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'applied', 'fingerprint', repeat('f', 64), 'status', 'COMPLETED', 'writes', -1))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_WRITES%',
  'LEDGER.07 a negative write count is refused');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'applied', 'fingerprint', repeat('f', 64), 'status', 'COMPLETED', 'writes', '2'))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_WRITES%',
  'LEDGER.07 a write count that is not a JSON whole number is refused');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'refused', 'fingerprint', NULL, 'reason', 'x', 'status', 'COMPLETED'))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_STATUS%',
  'LEDGER.07 a refusal records no status');

SELECT ok(col_description('tbl_ingest_run'::regclass,
                          (SELECT attnum FROM pg_attribute WHERE attrelid = 'tbl_ingest_run'::regclass AND attname = 'jsonb_promote'))
          ~ 'status' AND col_description('tbl_ingest_run'::regclass,
                          (SELECT attnum FROM pg_attribute WHERE attrelid = 'tbl_ingest_run'::regclass AND attname = 'jsonb_promote'))
          ~ 'writes',
  'LEDGER.07 the comment of jsonb_promote names the status and the writes');

SELECT * FROM finish();
ROLLBACK;
