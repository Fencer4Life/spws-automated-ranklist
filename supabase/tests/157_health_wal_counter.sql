-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — WALC.01–05: the WAL file counter of the Health snapshot
-- =============================================================================
-- Verifies migration 20261213000001_health_wal_counter.sql. Plan
-- doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed 2026-12-10),
-- release 1. fn_wal_counter gives the number of WAL files that Postgres closed and
-- archived, the bytes of the WAL records, and the time of the read. The Health
-- snapshot keeps it each day, and the difference of two days is the WAL files of a day.
-- =============================================================================

BEGIN;

SELECT plan(5);

-- WALC.01
SELECT has_function('public', 'fn_wal_counter', ARRAY[]::TEXT[], 'WALC.01 fn_wal_counter exists');

-- WALC.02 — the answer has the five keys
SELECT is(
  (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(fn_wal_counter()) k),
  ARRAY['archived', 'at', 'failed', 'record_bytes', 'reset'],
  'WALC.02 the answer has archived, at, failed, record_bytes and reset');

-- WALC.03 — the counts are numbers of zero or more
SELECT ok(
  (fn_wal_counter() ->> 'archived')::BIGINT >= 0 AND (fn_wal_counter() ->> 'record_bytes')::NUMERIC >= 0,
  'WALC.03 the counts are numbers of zero or more');

-- WALC.04 — a visitor and a signed-in user cannot call it
SELECT ok(
  NOT has_function_privilege('anon', 'public.fn_wal_counter()', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'public.fn_wal_counter()', 'EXECUTE'),
  'WALC.04 anon and authenticated cannot call fn_wal_counter');

-- WALC.05 — the service role can call it
SELECT ok(
  has_function_privilege('service_role', 'public.fn_wal_counter()', 'EXECUTE'),
  'WALC.05 the service role can call fn_wal_counter');

SELECT * FROM finish();
ROLLBACK;
