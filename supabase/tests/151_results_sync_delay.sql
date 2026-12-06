-- =============================================================================
-- pgTAP — DELAY: the results sync reads FencingTimeLive after its delay (ADR-124)
-- =============================================================================
-- Verifies migration 20261206000001_results_sync_delay.sql. Plan
-- doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html rev 5,
-- signed by the user in chat on 6 Dec 2026 ("I accept it. all decisions as
-- recommended").
--
-- D11 A: promote reads the results engine a second time. A source that changed
-- after the CERT run is a refusal of the kind source_changed. The ledger entry
-- keeps the kind, and the results sync records the verdict source_changed: the
-- first such refusal does not pause the event. D7 A: each scheduled cycle
-- writes the count of the events that it takes. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(7);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2091-2092', DATE '2091-09-01', DATE '2092-06-30');
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
SELECT 'PPW7-2091-2092', 'DELAY fixture', id_season, (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS'),
       DATE '2091-10-10', DATE '2091-10-11', 'PLANNED'
  FROM tbl_season WHERE txt_code = 'SPWS-2091-2092';

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_ingest_run_open('PPW7-2091-2092', 'cert', repeat('a', 40), 2092,
                          'https://www.fencingtimelive.com/tournaments/eventSchedule/DELAY21', NULL, NULL) AS run_id \gset

-- DELAY.21 — the ledger entry keeps the kind of a refusal
SELECT fn_ingest_run_promote(:run_id, jsonb_build_object(
  'outcome', 'refused', 'fingerprint', NULL, 'kind', 'source_changed',
  'reason', 'The source of PPW7-2091-2092 changed since the CERT run'));
SELECT is((SELECT jsonb_promote->>'kind' FROM tbl_ingest_run WHERE id_ingest_run = :run_id),
  'source_changed',
  'DELAY.21a a refusal stores its kind');

SELECT fn_ingest_run_promote(:run_id, jsonb_build_object(
  'outcome', 'refused', 'fingerprint', NULL, 'reason', 'x'));
SELECT ok((SELECT jsonb_promote ? 'kind' AND jsonb_promote->>'kind' IS NULL FROM tbl_ingest_run WHERE id_ingest_run = :run_id),
  'DELAY.21b a refusal from an older run, with no kind, is stored with NULL');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'applied', 'fingerprint', repeat('f', 64), 'kind', 'gate'))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_KIND%',
  'DELAY.21c only a refusal has a kind');

SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'refused', 'reason', 'x', 'kind', 'Source Changed'))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_KIND%',
  'DELAY.21d a kind is lower-case letters and underscores');

-- DELAY.22 — the results sync records the verdict source_changed
SELECT lives_ok($$SELECT fn_results_sync_cycle('PPW7-2091-2092', 'source_changed')$$,
  'DELAY.22a the CHECK of the verdicts takes source_changed');
SELECT throws_ok($$SELECT fn_results_sync_cycle('PPW7-2091-2092', 'changed')$$,
  '23514', NULL,
  'DELAY.22b a verdict that is not in the CHECK is still refused');

-- DELAY.18 — each scheduled cycle writes the count; the comments say it
SELECT ok(obj_description('fn_results_sync_morning_count(date,integer)'::regprocedure, 'pg_proc') ~ 'each scheduled cycle'
      AND col_description('tbl_ingest_run'::regclass,
                          (SELECT attnum FROM pg_attribute WHERE attrelid = 'tbl_ingest_run'::regclass AND attname = 'jsonb_promote'))
          ~ 'kind',
  'DELAY.18 the comment of the count names each scheduled cycle, and the comment of jsonb_promote names the kind');

SELECT * FROM finish();
ROLLBACK;
