-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — TWH.01–12: telemetry with no visitor write (the collector path)
-- =============================================================================
-- Verifies migration 20261213000002_telemetry_write_hours.sql. Plan
-- doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed 2026-12-10),
-- release 2.
--
-- fn_telemetry_ping(p_d)          the visitor calls it with GET. It reads no table
--                                 and writes nothing: the edge log keeps the address.
-- fn_telemetry_add(p_body, p_at)  the checks and the additions of one batch, for the
--                                 hour of p_at. fn_telemetry_record and the collector
--                                 use it. Not callable by a visitor.
-- fn_telemetry_write_hours(p)     the Telemetry collector writes the batches of each
--                                 closed hour one time. tbl_telemetry_hour remembers
--                                 the hours that it wrote. Service role only.
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(12);

DELETE FROM tbl_telemetry_view;
DELETE FROM tbl_telemetry_count;
DELETE FROM tbl_telemetry_name;
DELETE FROM tbl_telemetry_hour;

-- TWH.01 — the ping is a read-only function that a visitor can call with GET
SELECT ok(
  (SELECT p.provolatile IN ('i', 's') AND NOT p.prosecdef
     FROM pg_proc p WHERE p.oid = 'public.fn_telemetry_ping(text)'::REGPROCEDURE)
  AND has_function_privilege('anon', 'public.fn_telemetry_ping(text)', 'EXECUTE'),
  'TWH.01 fn_telemetry_ping is IMMUTABLE or STABLE, not SECURITY DEFINER, and anon can call it');

-- TWH.02 — the ping writes nothing and answers true
SET LOCAL ROLE anon;
SELECT is(fn_telemetry_ping('{"form":"zz-form","place":"page","device":"desktop","views":1}'), TRUE,
  'TWH.02 the ping answers true');
RESET ROLE;
SELECT is((SELECT count(*) FROM tbl_telemetry_view) + (SELECT count(*) FROM tbl_telemetry_name), 0::BIGINT,
  'TWH.02b the ping wrote no row');

-- TWH.03 — a visitor and a signed-in user cannot call the write functions
SELECT ok(
  NOT has_function_privilege('anon', 'public.fn_telemetry_write_hours(jsonb)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'public.fn_telemetry_write_hours(jsonb)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'public.fn_telemetry_add(jsonb,timestamp with time zone)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'public.fn_telemetry_add(jsonb,timestamp with time zone)', 'EXECUTE')
  AND has_function_privilege('service_role', 'public.fn_telemetry_write_hours(jsonb)', 'EXECUTE'),
  'TWH.03 only the service role can call fn_telemetry_write_hours, and nobody outside calls fn_telemetry_add');

-- TWH.04 — the ledger table grants a visitor nothing
SELECT ok(
  NOT has_table_privilege('anon', 'public.tbl_telemetry_hour', 'SELECT')
  AND NOT has_table_privilege('authenticated', 'public.tbl_telemetry_hour', 'SELECT'),
  'TWH.04 anon and authenticated cannot read tbl_telemetry_hour');

-- TWH.05 — one closed hour: the views go to the hour of Warsaw, the uses to the day
SELECT is(
  fn_telemetry_write_hours('{"hours":[{"at":"2026-12-09T08:00:00Z","batches":[
     {"form":"zz-form","place":"page","device":"desktop","views":2,"noaction":1,"speed":{"lcp":"good"}},
     {"form":"zz-form","place":"page","device":"desktop","views":1,"items":[{"n":"filter-weapon","a":"use","c":3}]}]}]}'::JSONB),
  '{"hours_written":1,"hours_skipped":0,"batches":2,"refused":0}'::JSONB,
  'TWH.05 the answer counts the written hour and its batches');
SELECT is(
  (SELECT v.int_views || '/' || v.int_views_noaction || '/' || v.int_lcp_good || '@' || v.dt_day || ' ' || v.int_hour
     FROM tbl_telemetry_view v),
  '3/1/1@2026-12-09 9',
  'TWH.06 08:00 UTC is 09:00 in Warsaw: 3 views, 1 with no action, 1 good LCP');

-- TWH.07 — the same hour again changes nothing (a second run of the collector)
SELECT is(
  fn_telemetry_write_hours('{"hours":[{"at":"2026-12-09T08:00:00Z","batches":[
     {"form":"zz-form","place":"page","device":"desktop","views":2}]}]}'::JSONB) ->> 'hours_skipped',
  '1',
  'TWH.07 an hour that is in tbl_telemetry_hour is skipped');
SELECT is((SELECT int_views FROM tbl_telemetry_view), 3, 'TWH.07b the views did not change');

-- TWH.08 — two hours of one day add up in the one day row of the uses
SELECT fn_telemetry_write_hours('{"hours":[{"at":"2026-12-09T09:00:00Z","batches":[
   {"form":"zz-form","place":"page","device":"desktop","items":[{"n":"filter-weapon","a":"use","c":4}]}]}]}'::JSONB);
SELECT is((SELECT int_count FROM tbl_telemetry_count), 7, 'TWH.08 3 + 4 uses on the same day');

-- TWH.09 — a bad batch is refused alone; the good batches of the hour stay
SELECT is(
  fn_telemetry_write_hours('{"hours":[{"at":"2026-12-09T10:00:00Z","batches":[
     {"form":"zz-form","place":"page","device":"desktop","items":[{"n":"Jan Kowalski","a":"use","c":1}]},
     {"form":"zz-form","place":"page","device":"phone","views":1}]}]}'::JSONB),
  '{"hours_written":1,"hours_skipped":0,"batches":1,"refused":1}'::JSONB,
  'TWH.09 one batch refused, one written');

-- TWH.10 — an hour that is not closed, or not a whole hour, is refused
SELECT throws_ok(
  format('SELECT fn_telemetry_write_hours(%L::JSONB)',
         jsonb_build_object('hours', jsonb_build_array(jsonb_build_object('at', date_trunc('hour', now()), 'batches', '[]'::JSONB)))),
  '22023', NULL, 'TWH.10 the hour of now is not closed: refused');

SELECT * FROM finish();
ROLLBACK;
