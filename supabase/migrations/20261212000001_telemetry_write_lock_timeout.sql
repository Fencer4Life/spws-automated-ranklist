-- =============================================================================
-- Guard G7: a slow telemetry write never holds a database connection
-- =============================================================================
-- ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
-- rev 4, release 3, guard G7. Test: supabase/tests/156_telemetry.sql (TELEM.27a–b).
--
-- fn_telemetry_record waits for a lock for a maximum of 2 seconds. Then the call
-- stops with an error, and the Telemetry module ignores the error (guard G2).
--
-- Why lock_timeout and not statement_timeout: PostgreSQL starts the statement
-- timer when the statement arrives. A statement_timeout that the function sets
-- does not stop the call that is running (measured on LOCAL, 8 Dec 2026: a
-- function with statement_timeout 200 ms slept 1,003 ms). lock_timeout starts
-- its timer at each lock wait, so the function setting works (measured: the
-- call stopped after 306 ms with lock_timeout 300 ms). A lock wait is the slow
-- case of this write: the upsert of a count row that another call holds.
-- The total time of the call has the limit of the role anon, statement_timeout
-- 3 s, which PostgREST sets at the start of each request (TELEM.27b).
-- =============================================================================

SET LOCAL lock_timeout = '5s';

ALTER FUNCTION public.fn_telemetry_record(JSONB) SET lock_timeout = '2s';
