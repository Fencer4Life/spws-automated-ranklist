-- =============================================================================
-- Old audit rows move to compressed files; the protected rows stay
-- =============================================================================
-- Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026. Release 2: D5 option C, D6.
-- Tests: supabase/tests/153_audit_log_archive.sql, python/tests/test_audit_archive.py.
--
-- The tool python/tools/audit_archive.py writes one gzip file of JSON lines
-- for each month to the private bucket audit-archive (a local folder on LOCAL,
-- where Storage is off: ADR-061), reads the file back, and only then asks the
-- database to delete the rows. The database decides which rows move:
--
--   fn_audit_archive_movable(row, before)  D5: never a row of a signed-in admin,
--       of tbl_fencer or tbl_season, a special action (ALIGN_TO_PROD,
--       DRAFT_COMMIT, ...), a deleted event or tournament, or a tbl_event row
--       with a real change. These are the rows that the readers use
--       (fn_calendar_apply_fields, fn_event_details_set_at,
--       fn_clear_calendar_results_links, promote.py, fn_align_fencers_to).
--       A row with no change (G1) moves at any age. A machine row of the
--       results (G2: result DELETE, first score, tournament import status;
--       G3: a result row that changes id_fencer only) moves when it is older
--       than p_before.
--   fn_audit_archive_plan(before)          the rows, bytes and id range of each month
--   fn_audit_archive_page(...)             each movable row as one text line
--   fn_audit_archive_delete(...)           deletes a month only when the count and
--       the MD5 of the same lines are those of the file. A row that changed
--       after the export changes its line, and the delete raises.
--
-- service_role only (ADR-083). The bucket has no policy for anon or
-- authenticated: the rows hold names and birth years (ADR-078).
-- =============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_movable(p_row tbl_audit_log, p_before TIMESTAMPTZ)
 RETURNS BOOLEAN
 LANGUAGE plpgsql
 STABLE
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_changed TEXT[];
BEGIN
  -- The protected list (D5).
  IF p_row.txt_admin_user IS NOT NULL
     OR p_row.txt_table_name NOT IN ('tbl_event', 'tbl_tournament', 'tbl_result')
     OR p_row.txt_action NOT IN ('UPDATE', 'DELETE')
     OR (p_row.txt_action = 'DELETE' AND p_row.txt_table_name <> 'tbl_result') THEN
    RETURN FALSE;
  END IF;

  IF p_row.txt_action = 'DELETE' THEN
    -- G2: a deleted result, after the age limit.
    RETURN p_row.ts_created < p_before;
  END IF;

  SELECT COALESCE(array_agg(k ORDER BY k), ARRAY[]::TEXT[]) INTO v_changed
    FROM (SELECT jsonb_object_keys(COALESCE(p_row.jsonb_new_values, '{}'::JSONB))
          UNION
          SELECT jsonb_object_keys(COALESCE(p_row.jsonb_old_values, '{}'::JSONB))) AS keys(k)
   WHERE p_row.jsonb_new_values -> k IS DISTINCT FROM p_row.jsonb_old_values -> k;

  -- G1: no change, apart from the timestamps and the scoring revision. Any age.
  IF v_changed <@ ARRAY['ts_updated', 'ts_points_calc', 'id_scoring_revision']::TEXT[] THEN
    RETURN TRUE;
  END IF;

  IF p_row.ts_created >= p_before THEN
    RETURN FALSE;
  END IF;

  -- G2 and G3: the machine rows of the results, after the age limit.
  RETURN CASE p_row.txt_table_name
    WHEN 'tbl_tournament' THEN
      v_changed <@ ARRAY['enum_import_status', 'ts_updated']::TEXT[]
    WHEN 'tbl_result' THEN
      v_changed = ARRAY['id_fencer']::TEXT[]
      OR ('num_final_score' = ANY (v_changed)
          AND COALESCE(p_row.jsonb_old_values -> 'num_final_score', 'null'::JSONB) = 'null'::JSONB)
    ELSE FALSE
  END;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_plan(p_before TIMESTAMPTZ)
 RETURNS TABLE (month DATE, n_rows BIGINT, n_bytes BIGINT, min_id BIGINT, max_id BIGINT)
 LANGUAGE sql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT date_trunc('month', a.ts_created)::DATE,
         count(*),
         sum(pg_column_size(a.*))::BIGINT,
         min(a.id_log)::BIGINT,
         max(a.id_log)::BIGINT
    FROM tbl_audit_log a
   WHERE fn_audit_archive_movable(a, p_before)
   GROUP BY 1
   ORDER BY 1;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_page(
  p_month DATE, p_before TIMESTAMPTZ, p_max_id BIGINT, p_after BIGINT, p_limit INT)
 RETURNS TABLE (id_log BIGINT, line TEXT)
 LANGUAGE plpgsql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN QUERY
  SELECT a.id_log::BIGINT, to_jsonb(a)::TEXT
    FROM tbl_audit_log a
   WHERE a.ts_created >= p_month
     AND a.ts_created < (p_month::TIMESTAMPTZ + make_interval(months => 1))
     AND a.id_log <= p_max_id
     AND a.id_log > p_after
     AND fn_audit_archive_movable(a, p_before)
   ORDER BY 1  -- the first output column; the name id_log is also an OUT column here
   LIMIT p_limit;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_audit_archive_delete(
  p_month DATE, p_before TIMESTAMPTZ, p_max_id BIGINT, p_rows BIGINT, p_md5 TEXT)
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
  -- The same rows and lines as fn_audit_archive_page, locked until the commit.
  SELECT array_agg(s.id_log ORDER BY s.id_log), count(*),
         md5(COALESCE(string_agg(s.line, E'\n' ORDER BY s.id_log), ''))
    INTO v_ids, v_rows, v_md5
    FROM (SELECT a.id_log, to_jsonb(a)::TEXT AS line
            FROM tbl_audit_log a
           WHERE a.ts_created >= p_month
             AND a.ts_created < (p_month::TIMESTAMPTZ + make_interval(months => 1))
             AND a.id_log <= p_max_id
             AND fn_audit_archive_movable(a, p_before)
           ORDER BY a.id_log
             FOR UPDATE) AS s;

  IF v_rows IS DISTINCT FROM p_rows OR v_md5 IS DISTINCT FROM p_md5 THEN
    RAISE EXCEPTION 'AUDIT_ARCHIVE_MISMATCH: month %: the table holds % rows with MD5 %, the file % rows with MD5 %',
      p_month, v_rows, v_md5, p_rows, p_md5;
  END IF;

  DELETE FROM tbl_audit_log WHERE id_log = ANY (v_ids);
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count;
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_audit_archive_movable(tbl_audit_log, TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_plan(TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_page(DATE, TIMESTAMPTZ, BIGINT, BIGINT, INT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_audit_archive_delete(DATE, TIMESTAMPTZ, BIGINT, BIGINT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_movable(tbl_audit_log, TIMESTAMPTZ) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_plan(TIMESTAMPTZ) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_page(DATE, TIMESTAMPTZ, BIGINT, BIGINT, INT) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_audit_archive_delete(DATE, TIMESTAMPTZ, BIGINT, BIGINT, TEXT) TO service_role;

-- The private bucket. No policy: only the service role reads and writes it.
-- LOCAL has no storage schema (ADR-061): the block does nothing there.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.tables
              WHERE table_schema = 'storage' AND table_name = 'buckets') THEN
    EXECUTE $sql$
      INSERT INTO storage.buckets (id, name, public)
      VALUES ('audit-archive', 'audit-archive', false)
      ON CONFLICT (id) DO NOTHING
    $sql$;
  ELSE
    RAISE NOTICE 'storage schema not present (LOCAL): the audit-archive bucket is not made here.';
  END IF;
END
$$;

COMMIT;
