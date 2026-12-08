-- =============================================================================
-- One configuration row for the audit move, and a size report for the daily check
-- =============================================================================
-- Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026. Release 3: D7 and D9.
-- Tests: supabase/tests/154_audit_log_size_check.sql (AUDSZ.28a-28j),
-- python/tests/test_db_size_check.py (AUDSZ.29-31).
--
-- tbl_audit_archive_config  one row (id_config = 1):
--     int_keep_days            D7: a machine row of the results stays this many
--                              days in the table, then the monthly move puts it
--                              in a file (python/tools/audit_archive.py)
--     int_limit_db_mb          D9 limit 1: CERT + PROD databases together
--     int_limit_files_mb       D9 limit 2: CERT + PROD files together
--     int_limit_audit_day_kb   D9 limit 3: audit rows of one day, one environment
--   MB and kB are 1,000,000 and 1,000 bytes, as the Supabase Usage page counts.
--   The daily check (python/tools/db_size_check.py) takes the limits of PROD.
-- fn_audit_archive_keep_days()  the days of the row
-- fn_size_report()              the sizes and the limits, as JSON
--
-- service_role only (ADR-083). The table has RLS and no policy.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.tbl_audit_archive_config (
  id_config              SMALLINT    PRIMARY KEY DEFAULT 1 CHECK (id_config = 1),
  int_keep_days          INT         NOT NULL DEFAULT 90   CHECK (int_keep_days BETWEEN 1 AND 3650),
  int_limit_db_mb        INT         NOT NULL DEFAULT 250  CHECK (int_limit_db_mb > 0),
  int_limit_files_mb     INT         NOT NULL DEFAULT 500  CHECK (int_limit_files_mb > 0),
  int_limit_audit_day_kb INT         NOT NULL DEFAULT 2000 CHECK (int_limit_audit_day_kb > 0),
  ts_updated             TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE public.tbl_audit_archive_config IS
  'One row: the days an audit machine row stays before the monthly move to a file (D7), and the three limits of the daily size check (D9). Plan db-size-audit-log-analysis-and-remedy-2026-12-08, release 3.';

INSERT INTO public.tbl_audit_archive_config (id_config) VALUES (1) ON CONFLICT (id_config) DO NOTHING;

ALTER TABLE public.tbl_audit_archive_config ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.tbl_audit_archive_config FROM PUBLIC, anon, authenticated;
GRANT SELECT, UPDATE ON TABLE public.tbl_audit_archive_config TO service_role;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_keep_days()
 RETURNS INT
 LANGUAGE sql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT c.int_keep_days FROM tbl_audit_archive_config c WHERE c.id_config = 1;
$function$;

CREATE OR REPLACE FUNCTION public.fn_size_report()
 RETURNS JSONB
 LANGUAGE plpgsql
 VOLATILE  -- pg_database_size is VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_cfg        tbl_audit_archive_config;
  v_db_bytes   BIGINT;
  v_files      BIGINT := 0;
  v_day_bytes  BIGINT;
  v_day_rows   BIGINT;
  v_objects    REGCLASS;
BEGIN
  SELECT * INTO v_cfg FROM tbl_audit_archive_config WHERE id_config = 1;

  -- All databases of the server, templates included: the Usage page counts them.
  SELECT sum(pg_database_size(d.datname))::BIGINT INTO v_db_bytes FROM pg_database d;

  -- Each file of each bucket. LOCAL has no storage schema (ADR-061), so the
  -- table name is built at run time and read only where it exists.
  v_objects := to_regclass('storage.objects');
  IF v_objects IS NOT NULL THEN
    EXECUTE format('SELECT COALESCE(sum((o.metadata ->> %L)::BIGINT), 0) FROM %s o', 'size', v_objects)
      INTO v_files;
  END IF;

  -- The audit rows of the last 24 hours, through idx_audit_created.
  SELECT COALESCE(sum(pg_column_size(a.*)), 0)::BIGINT, count(*)
    INTO v_day_bytes, v_day_rows
    FROM tbl_audit_log a
   WHERE a.ts_created >= now() - INTERVAL '1 day';

  RETURN jsonb_build_object(
    'db_bytes', v_db_bytes,
    'files_bytes', v_files,
    'audit_day_bytes', v_day_bytes,
    'audit_day_rows', v_day_rows,
    'keep_days', v_cfg.int_keep_days,
    'limit_db_mb', v_cfg.int_limit_db_mb,
    'limit_files_mb', v_cfg.int_limit_files_mb,
    'limit_audit_day_kb', v_cfg.int_limit_audit_day_kb);
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_audit_archive_keep_days() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_size_report() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_keep_days() TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_size_report() TO service_role;

COMMIT;
