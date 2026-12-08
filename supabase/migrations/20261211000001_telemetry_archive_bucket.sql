-- =============================================================================
-- The private bucket telemetry-archive, for the telemetry days older than 62 days
-- =============================================================================
-- ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
-- rev 4, release 2, decision S2 A. Test: python/tests/test_health_snapshot.py (HSNAP.16b).
--
-- The monthly move writes the old days of tbl_telemetry_view and tbl_telemetry_count
-- to gzip files here (fn_telemetry_archive_days / fn_telemetry_archive_delete). The
-- move comes in release 3: this bucket ships one release before it (ADR-109).
-- No policy: only the service role reads and writes it; the admin dashboard reads
-- the files through a function with the admin sign-in (release 4).
-- LOCAL has no storage schema (ADR-061): the block does nothing there.
-- =============================================================================

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.tables
              WHERE table_schema = 'storage' AND table_name = 'buckets') THEN
    EXECUTE $sql$
      INSERT INTO storage.buckets (id, name, public)
      VALUES ('telemetry-archive', 'telemetry-archive', false)
      ON CONFLICT (id) DO NOTHING
    $sql$;
  ELSE
    RAISE NOTICE 'storage schema not present (LOCAL): the telemetry-archive bucket is not made here.';
  END IF;
END
$$;
