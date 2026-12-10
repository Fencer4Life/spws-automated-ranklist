-- =============================================================================
-- The WAL file counter of the Health snapshot
-- =============================================================================
-- Plan doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed
-- 2026-12-10), release 1. Tests: supabase/tests/157_health_wal_counter.sql
-- (WALC.01-05) and python/tests/test_health_snapshot.py (HSNAP.19-22).
--
-- On Supabase, archive_timeout is 120 s: after a write, Postgres closes the open
-- WAL file within 2 minutes, and each closed file has 16 MB. Each file costs the
-- disk 16 MB of writes and a read by the WAL archive (the Disk IO Budget).
-- fn_wal_counter() gives the counters of that work. The Health snapshot keeps them
-- each day, and the difference of two snapshots is the WAL files of a day.
--
--   archived      pg_stat_archiver.archived_count: the WAL files closed and copied
--   failed        pg_stat_archiver.failed_count
--   record_bytes  pg_stat_wal.wal_bytes: the bytes of the WAL records
--   reset         the time of the last reset of the counters
--   at            the time of this read
-- =============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.fn_wal_counter()
 RETURNS JSONB
 LANGUAGE sql
 VOLATILE  -- the statistics views change between two reads
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT jsonb_build_object(
           'archived', a.archived_count,
           'failed', a.failed_count,
           'record_bytes', w.wal_bytes,
           'reset', a.stats_reset,
           'at', now())
    FROM pg_stat_archiver a, pg_stat_wal w;
$function$;

COMMENT ON FUNCTION public.fn_wal_counter() IS
  'The WAL files that Postgres closed and archived, and the bytes of the WAL records. The Health snapshot keeps it each day (plan telemetry-no-visitor-write, release 1). Service role only.';

REVOKE ALL ON FUNCTION public.fn_wal_counter() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_wal_counter() TO service_role;

COMMIT;
