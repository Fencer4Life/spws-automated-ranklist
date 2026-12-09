-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — HEALTH.01–12: the Health snapshot tables and functions
-- =============================================================================
-- Verifies migration 20261210000001_health_snapshot.sql. ADR-126 (signed
-- 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
-- rev 4, release 1.
--
-- tbl_health_snapshot   one row for each day and environment: the measured numbers
-- tbl_health_secret     the name of a secret and the date on which it expires.
--                       Never a value (decision D10).
-- fn_health_measure     the largest tables, the connections, the queues and the
--                       last move of the audit rows (service role)
-- fn_health_record      writes the snapshot of today (service role)
-- fn_health_dashboard   the snapshots of a period and the numbers of now
--                       (a signed-in admin)
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(14);

-- The tests count the LOCAL rows. A LOCAL database can hold a snapshot of an
-- earlier day (a trial of the dashboard). Start from no LOCAL row; the
-- ROLLBACK at the end gives that row back.
DELETE FROM tbl_health_snapshot WHERE txt_env = 'LOCAL';

-- HEALTH.01
SELECT has_table('public', 'tbl_health_snapshot', 'HEALTH.01 the snapshot table exists');

-- HEALTH.02 — a secret row holds a name and a date, and no column for a value
SELECT columns_are('public', 'tbl_health_secret',
  ARRAY['txt_name', 'dt_expires', 'ts_updated'],
  'HEALTH.02 the secret table has a name and a date, and no column for a value');

-- HEALTH.03 — a secret name is an upper-case name, never a value
SELECT throws_ok(
  $$INSERT INTO tbl_health_secret (txt_name, dt_expires) VALUES ('ghp_0123456789abcdef', DATE '2027-01-01')$$,
  '23514', NULL,
  'HEALTH.03 a secret name that is not an upper-case name is refused');

-- HEALTH.04 — an environment is LOCAL, CERT or PROD
SELECT throws_ok(
  $$INSERT INTO tbl_health_snapshot (dt_day, txt_env) VALUES (DATE '2026-12-10', 'TEST')$$,
  '23514', NULL,
  'HEALTH.04 an environment that is not LOCAL, CERT or PROD is refused');

-- HEALTH.05 — the measure gives each value of the snapshot
SELECT ok(
  fn_health_measure() ?& ARRAY['tables', 'connections', 'queues', 'audit_last_move'],
  'HEALTH.05 the measure gives the tables, the connections, the queues and the last audit move');

-- HEALTH.06 — at most 10 tables, the largest first
SELECT ok(
  (SELECT jsonb_array_length(fn_health_measure() -> 'tables') BETWEEN 1 AND 10)
  AND (SELECT bool_and(a.b >= b.b)
         FROM (SELECT (t ->> 'bytes')::BIGINT AS b, o
                 FROM jsonb_array_elements(fn_health_measure() -> 'tables') WITH ORDINALITY AS x(t, o)) a
         JOIN (SELECT (t ->> 'bytes')::BIGINT AS b, o
                 FROM jsonb_array_elements(fn_health_measure() -> 'tables') WITH ORDINALITY AS x(t, o)) b
           ON b.o = a.o + 1),
  'HEALTH.06 the measure lists at most 10 tables, the largest first');

-- HEALTH.07 — the snapshot takes the sizes from fn_size_report (ADR-125)
SELECT fn_health_record('LOCAL', '{"api_requests_day": 870}'::JSONB);
-- The size changes between two reads when other work writes; a second read
-- must be within 1 MB, and the stored report must agree exactly.
SELECT ok(
  (SELECT s.num_db_bytes = (s.jsonb_detail -> 'limits' ->> 'db_bytes')::BIGINT
          AND abs(s.num_db_bytes - (fn_size_report() ->> 'db_bytes')::BIGINT) < 1000000
     FROM tbl_health_snapshot s
    WHERE s.txt_env = 'LOCAL' AND s.dt_day = (now() AT TIME ZONE 'Europe/Warsaw')::DATE),
  'HEALTH.07 the snapshot holds the database size of fn_size_report');

-- HEALTH.08 — the numbers of the Management API go into the detail
SELECT is(
  (SELECT (jsonb_detail -> 'api' ->> 'api_requests_day')::INT FROM tbl_health_snapshot WHERE txt_env = 'LOCAL'),
  870,
  'HEALTH.08 the numbers that the tool gives are kept in the detail');

-- HEALTH.09 — a second run on one day replaces the row, it makes no second row
SELECT fn_health_record('LOCAL', '{"api_requests_day": 900}'::JSONB);
SELECT results_eq(
  $$SELECT count(*)::INT, max((jsonb_detail -> 'api' ->> 'api_requests_day')::INT)
      FROM tbl_health_snapshot WHERE txt_env = 'LOCAL'$$,
  $$VALUES (1, 900)$$,
  'HEALTH.09 a second run on the same day replaces the row of the day');

-- HEALTH.10 — a signed-in admin reads the period and the numbers of now
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000155"}', TRUE);
SELECT ok(
  fn_health_dashboard(DATE '2026-01-01', DATE '2099-12-31') ?& ARRAY['snapshots', 'now', 'secrets']
  AND jsonb_array_length(fn_health_dashboard(DATE '2026-01-01', DATE '2099-12-31') -> 'snapshots') = 1,
  'HEALTH.10 a signed-in admin reads the snapshots of the period and the numbers of now');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

-- HEALTH.11 — a visitor cannot call a health function
SELECT ok(
  NOT has_function_privilege('anon', 'fn_health_dashboard(DATE, DATE)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_health_measure()', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_health_record(TEXT, JSONB)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_health_record(TEXT, JSONB)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_health_measure()', 'EXECUTE'),
  'HEALTH.11 only the service role measures and writes; a visitor calls nothing');

-- HEALTH.12 — a visitor reads no table
SELECT ok(
  NOT has_table_privilege('anon', 'tbl_health_snapshot', 'SELECT')
  AND NOT has_table_privilege('anon', 'tbl_health_secret', 'SELECT')
  AND NOT has_table_privilege('authenticated', 'tbl_health_snapshot', 'INSERT'),
  'HEALTH.12 a visitor reads no health table, and an admin writes no snapshot by hand');

-- HEALTH.12a — RLS is on, and the tables have no audit trigger (ADR-125)
SELECT ok(
  (SELECT bool_and(c.relrowsecurity) FROM pg_class c
    WHERE c.oid IN ('tbl_health_snapshot'::regclass, 'tbl_health_secret'::regclass))
  AND NOT EXISTS (SELECT 1 FROM pg_trigger t
                   WHERE t.tgrelid IN ('tbl_health_snapshot'::regclass, 'tbl_health_secret'::regclass)
                     AND NOT t.tgisinternal),
  'HEALTH.12a RLS is on, and the health tables have no trigger');

-- HEALTH.12b — a signed-in admin sets the date of a secret
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000155"}', TRUE);
INSERT INTO tbl_health_secret (txt_name, dt_expires) VALUES ('GH_DISPATCH_PAT', DATE '2027-03-01');
SELECT is(
  (SELECT dt_expires FROM tbl_health_secret WHERE txt_name = 'GH_DISPATCH_PAT'),
  DATE '2027-03-01',
  'HEALTH.12b a signed-in admin records the date on which a secret expires');
RESET ROLE;

SELECT * FROM finish();
ROLLBACK;
