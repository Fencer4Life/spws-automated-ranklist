-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — AUDSZ.28: the configuration row and the size report
-- =============================================================================
-- Verifies migration 20261209000003_audit_log_size_check.sql. Plan
-- doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026. Release 3: D7 and D9.
--
-- tbl_audit_archive_config     one row: the days a machine row stays (D7) and
--                              the three limits of the daily check (D9)
-- fn_audit_archive_keep_days   the days of that row, for the monthly move
-- fn_size_report               the database size, the file size, the audit
--                              rows of the last day and the limits, as JSON
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(10);

-- AUDSZ.28a
SELECT has_table('public', 'tbl_audit_archive_config', 'AUDSZ.28a the configuration table exists');

-- AUDSZ.28b — one row, with the values of the signed plan
SELECT results_eq(
  $$SELECT id_config::INT, int_keep_days, int_limit_db_mb, int_limit_files_mb, int_limit_audit_day_kb
      FROM tbl_audit_archive_config$$,
  $$VALUES (1, 90, 250, 500, 2000)$$,
  'AUDSZ.28b one row: 90 days, 250 MB, 500 MB, 2,000 kB');

-- AUDSZ.28c — a second row is refused
SELECT throws_ok(
  $$INSERT INTO tbl_audit_archive_config (id_config) VALUES (2)$$,
  '23514',
  NULL,
  'AUDSZ.28c a second configuration row is refused');

-- AUDSZ.28d — 0 days is refused
SELECT throws_ok(
  $$UPDATE tbl_audit_archive_config SET int_keep_days = 0$$,
  '23514',
  NULL,
  'AUDSZ.28d a keep time of 0 days is refused');

-- AUDSZ.28e — the monthly move reads the row, not a number in the code
UPDATE tbl_audit_archive_config SET int_keep_days = 30;
SELECT is(fn_audit_archive_keep_days(), 30, 'AUDSZ.28e the move reads the days of the row');
UPDATE tbl_audit_archive_config SET int_keep_days = 90;

-- AUDSZ.28f — the report gives each value that the check needs
SELECT ok(
  fn_size_report() ?& ARRAY['db_bytes', 'files_bytes', 'audit_day_bytes', 'audit_day_rows', 'keep_days',
                            'limit_db_mb', 'limit_files_mb', 'limit_audit_day_kb'],
  'AUDSZ.28f the report holds the sizes and the limits');

-- AUDSZ.28g — the database size is the sum of all databases of the server
SELECT is(
  (fn_size_report() ->> 'db_bytes')::BIGINT,
  (SELECT sum(pg_database_size(datname))::BIGINT FROM pg_database),
  'AUDSZ.28g db_bytes is the sum of all databases, as the Usage page counts');

-- AUDSZ.28h — a new audit row is in the rows of the last day
-- pgt-ignore-start typecheck: t154 is a temp table of this file
CREATE TEMP TABLE t154 ON COMMIT DROP AS SELECT (fn_size_report() ->> 'audit_day_rows')::INT AS n;
INSERT INTO tbl_audit_log (txt_table_name, id_row, txt_action, jsonb_old_values, jsonb_new_values)
VALUES ('tbl_event', 0, 'UPDATE', '{"txt_code": "A"}', '{"txt_code": "B"}');
SELECT is(
  (fn_size_report() ->> 'audit_day_rows')::INT,
  (SELECT n + 1 FROM t154),
  'AUDSZ.28h the report counts the audit rows of the last day');
-- pgt-ignore-end typecheck

-- AUDSZ.28i — only the service role reads the row and runs the functions
SELECT is(
  (SELECT count(*)::INT FROM (VALUES ('anon'), ('authenticated')) r(role)
    WHERE has_table_privilege(r.role, 'public.tbl_audit_archive_config', 'SELECT')
       OR has_function_privilege(r.role, 'public.fn_audit_archive_keep_days()', 'EXECUTE')
       OR has_function_privilege(r.role, 'public.fn_size_report()', 'EXECUTE')),
  0,
  'AUDSZ.28i anon and authenticated cannot read the row or run the functions');

-- AUDSZ.28j
SELECT ok(
  has_function_privilege('service_role', 'public.fn_audit_archive_keep_days()', 'EXECUTE')
  AND has_function_privilege('service_role', 'public.fn_size_report()', 'EXECUTE')
  AND (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.tbl_audit_archive_config'::REGCLASS),
  'AUDSZ.28j the service role runs the functions, and the table has RLS');

SELECT * FROM finish();
ROLLBACK;
