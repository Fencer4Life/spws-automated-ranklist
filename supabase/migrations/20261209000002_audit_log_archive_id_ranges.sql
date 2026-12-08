-- =============================================================================
-- The audit archive reads one id range in each call
-- =============================================================================
-- Fix of migration 20261209000001_audit_log_archive.sql (release 2 of plan
-- doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2).
-- Tests: supabase/tests/153_audit_log_archive.sql (AUDSZ.17-20i),
-- python/tests/test_audit_archive.py (AUDSZ.21-27b).
--
-- On 8 Dec 2026 the first plan run on CERT (workflow run 48061336923) stopped
-- with "canceling statement due to statement timeout" (57014). On CERT,
-- fn_audit_archive_plan read the whole table in one statement: 16.1 s. The
-- API role authenticator stops each statement at 8 s, and service_role has no
-- setting of its own. The table holds 244 MB, of which 132 MB is free space
-- from old updates, so a full read is slow.
--
-- Now each call reads one id range through the primary key: the tool asks
-- fn_audit_archive_bounds for the first and the last id_log, and then calls
-- plan, page and delete for ranges of at most 1,000 ids. The database refuses
-- a wider range (AUDIT_ARCHIVE_RANGE), so no call can read the whole table.
-- PostgREST gives at most 1,000 rows in one answer (max-rows): a range of
-- 1,000 ids holds at most 1,000 rows, so no page is cut short. On LOCAL a
-- range of 2,000 ids came back cut at 1,000 rows, and the delete refused it.
-- fn_audit_archive_movable does not change.
-- =============================================================================

BEGIN;

DROP FUNCTION IF EXISTS public.fn_audit_archive_plan(TIMESTAMPTZ);
DROP FUNCTION IF EXISTS public.fn_audit_archive_page(DATE, TIMESTAMPTZ, BIGINT, BIGINT, INT);
DROP FUNCTION IF EXISTS public.fn_audit_archive_delete(DATE, TIMESTAMPTZ, BIGINT, BIGINT, TEXT);

CREATE OR REPLACE FUNCTION public.fn_audit_archive_check_range(p_from_id BIGINT, p_to_id BIGINT)
 RETURNS VOID
 LANGUAGE plpgsql
 IMMUTABLE
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  IF p_from_id IS NULL OR p_to_id IS NULL OR p_to_id < p_from_id OR p_to_id - p_from_id + 1 > 1000 THEN
    RAISE EXCEPTION 'AUDIT_ARCHIVE_RANGE: the id range % to % is not 1 to 1,000 ids', p_from_id, p_to_id;
  END IF;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_bounds()
 RETURNS TABLE (min_id BIGINT, max_id BIGINT)
 LANGUAGE plpgsql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  -- Two index reads of the primary key.
  RETURN QUERY SELECT (SELECT a.id_log FROM tbl_audit_log a ORDER BY a.id_log LIMIT 1)::BIGINT,
                      (SELECT a.id_log FROM tbl_audit_log a ORDER BY a.id_log DESC LIMIT 1)::BIGINT;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_plan(p_before TIMESTAMPTZ, p_from_id BIGINT, p_to_id BIGINT)
 RETURNS TABLE (month DATE, n_rows BIGINT, n_bytes BIGINT, min_id BIGINT, max_id BIGINT)
 LANGUAGE plpgsql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  PERFORM fn_audit_archive_check_range(p_from_id, p_to_id);
  RETURN QUERY
  SELECT date_trunc('month', a.ts_created)::DATE,
         count(*),
         sum(pg_column_size(a.*))::BIGINT,
         min(a.id_log)::BIGINT,
         max(a.id_log)::BIGINT
    FROM tbl_audit_log a
   WHERE a.id_log BETWEEN p_from_id AND p_to_id
     AND fn_audit_archive_movable(a, p_before)
   GROUP BY 1
   ORDER BY 1;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_page(
  p_month DATE, p_before TIMESTAMPTZ, p_from_id BIGINT, p_to_id BIGINT)
 RETURNS TABLE (id_log BIGINT, line TEXT)
 LANGUAGE plpgsql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  PERFORM fn_audit_archive_check_range(p_from_id, p_to_id);
  RETURN QUERY
  SELECT a.id_log::BIGINT, to_jsonb(a)::TEXT
    FROM tbl_audit_log a
   WHERE a.id_log BETWEEN p_from_id AND p_to_id
     AND a.ts_created >= p_month
     AND a.ts_created < (p_month::TIMESTAMPTZ + make_interval(months => 1))
     AND fn_audit_archive_movable(a, p_before)
   ORDER BY 1;  -- the first output column; the name id_log is also an OUT column here
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_delete(
  p_month DATE, p_before TIMESTAMPTZ, p_from_id BIGINT, p_to_id BIGINT, p_rows BIGINT, p_md5 TEXT)
 RETURNS BIGINT
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_ids   INT[];
  v_rows  BIGINT;
  v_md5   TEXT;
  v_count BIGINT;
BEGIN
  PERFORM fn_audit_archive_check_range(p_from_id, p_to_id);
  -- The same rows and lines as fn_audit_archive_page, locked until the commit.
  SELECT array_agg(s.id_log ORDER BY s.id_log), count(*),
         md5(COALESCE(string_agg(s.line, E'\n' ORDER BY s.id_log), ''))
    INTO v_ids, v_rows, v_md5
    FROM (SELECT a.id_log, to_jsonb(a)::TEXT AS line
            FROM tbl_audit_log a
           WHERE a.id_log BETWEEN p_from_id AND p_to_id
             AND a.ts_created >= p_month
             AND a.ts_created < (p_month::TIMESTAMPTZ + make_interval(months => 1))
             AND fn_audit_archive_movable(a, p_before)
           ORDER BY a.id_log
             FOR UPDATE) AS s;

  IF v_rows IS DISTINCT FROM p_rows OR v_md5 IS DISTINCT FROM p_md5 THEN
    RAISE EXCEPTION 'AUDIT_ARCHIVE_MISMATCH: month %, ids % to %: the table holds % rows with MD5 %, the file % rows with MD5 %',
      p_month, p_from_id, p_to_id, v_rows, v_md5, p_rows, p_md5;
  END IF;

  DELETE FROM tbl_audit_log WHERE tbl_audit_log.id_log = ANY (v_ids);
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count;
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_audit_archive_check_range(BIGINT, BIGINT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_bounds() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_plan(TIMESTAMPTZ, BIGINT, BIGINT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_page(DATE, TIMESTAMPTZ, BIGINT, BIGINT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_delete(DATE, TIMESTAMPTZ, BIGINT, BIGINT, BIGINT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_check_range(BIGINT, BIGINT) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_bounds() TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_plan(TIMESTAMPTZ, BIGINT, BIGINT) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_page(DATE, TIMESTAMPTZ, BIGINT, BIGINT) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_delete(DATE, TIMESTAMPTZ, BIGINT, BIGINT, BIGINT, TEXT) TO service_role;

COMMIT;
