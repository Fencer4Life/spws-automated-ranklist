-- =============================================================================
-- The Health snapshot: one record of the measured numbers for each day
-- =============================================================================
-- ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
-- rev 4, release 1. Tests: supabase/tests/155_health_snapshot.sql (HEALTH.01-12).
--
-- tbl_health_snapshot   one row for each day and environment. The sizes come from
--                       fn_size_report (ADR-125). jsonb_detail keeps the tables,
--                       the connections, the queues and the numbers that the
--                       tool reads from the Management API (release 2).
-- tbl_health_secret     the name of a secret and the date on which it expires.
--                       Never a value (decision D10). A signed-in admin writes it.
-- fn_health_measure()   the 10 largest tables, the connections, the queues and the
--                       last move of the audit rows, as JSON (service role)
-- fn_health_record()    writes the row of today; a second run on one day
--                       replaces it (service role)
-- fn_health_dashboard() the snapshots of a period, the secrets and the numbers
--                       of now (a signed-in admin, as fn_issue_event_report_token)
--
-- Nothing calls these objects in release 1 (ADR-109). The tables have no audit
-- trigger: a snapshot is a measure, not a record of a change (ADR-125).
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.tbl_health_snapshot (
  dt_day               DATE        NOT NULL,
  txt_env              TEXT        NOT NULL CHECK (txt_env IN ('LOCAL', 'CERT', 'PROD')),
  num_db_bytes         BIGINT,
  num_files_bytes      BIGINT,
  num_audit_day_bytes  BIGINT,
  num_audit_day_rows   BIGINT,
  num_telemetry_bytes  BIGINT,
  jsonb_detail         JSONB       NOT NULL DEFAULT '{}'::JSONB,
  ts_created           TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (dt_day, txt_env)
);

COMMENT ON TABLE public.tbl_health_snapshot IS
  'ADR-126: one Health snapshot for each day and environment. The daily job audit of event-close.yml writes it through fn_health_record. No personal data.';

CREATE TABLE IF NOT EXISTS public.tbl_health_secret (
  txt_name    TEXT        PRIMARY KEY CHECK (txt_name ~ '^[A-Z][A-Z0-9_]{1,63}$'),
  dt_expires  DATE        NOT NULL,
  ts_updated  TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE public.tbl_health_secret IS
  'ADR-126 decision D10: the name of a secret and the date on which it expires. Never a value. A signed-in admin writes it on the tab System.';

ALTER TABLE public.tbl_health_snapshot ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tbl_health_secret ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.tbl_health_snapshot FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.tbl_health_secret FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON TABLE public.tbl_health_snapshot TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.tbl_health_secret TO authenticated, service_role;

DROP POLICY IF EXISTS health_secret_admin ON public.tbl_health_secret;
CREATE POLICY health_secret_admin ON public.tbl_health_secret
  FOR ALL TO authenticated
  USING ((SELECT auth.role()) = 'authenticated')
  WITH CHECK ((SELECT auth.role()) = 'authenticated');

CREATE OR REPLACE FUNCTION public.fn_health_measure()
 RETURNS JSONB
 LANGUAGE plpgsql
 VOLATILE  -- pg_total_relation_size is VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_tables  JSONB;
  v_conn    JSONB;
  v_queues  JSONB;
  v_move    TIMESTAMPTZ;
  v_objects REGCLASS;
BEGIN
  SELECT COALESCE(jsonb_agg(jsonb_build_object('table', t.relname, 'bytes', t.bytes, 'rows', t.est_rows)
                            ORDER BY t.bytes DESC, t.relname), '[]'::JSONB)
    INTO v_tables
    FROM (SELECT c.relname::TEXT AS relname,
                 pg_total_relation_size(c.oid) AS bytes,
                 GREATEST(c.reltuples, 0)::BIGINT AS est_rows
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'public' AND c.relkind = 'r'
           ORDER BY pg_total_relation_size(c.oid) DESC, c.relname
           LIMIT 10) t;

  SELECT jsonb_build_object(
           'total', count(*),
           'active', count(*) FILTER (WHERE a.state = 'active'),
           'max', current_setting('max_connections')::INT)
    INTO v_conn
    FROM pg_stat_activity a
   WHERE a.backend_type = 'client backend';

  SELECT jsonb_build_object('recompute', (SELECT count(*) FROM tbl_recompute_queue)) INTO v_queues;

  -- The last file of the monthly move of ADR-125. LOCAL has no storage schema.
  v_objects := to_regclass('storage.objects');
  IF v_objects IS NOT NULL THEN
    EXECUTE format('SELECT max(o.created_at) FROM %s o WHERE o.bucket_id = %L', v_objects, 'audit-archive')
      INTO v_move;
  END IF;

  RETURN jsonb_build_object('tables', v_tables, 'connections', v_conn,
                            'queues', v_queues, 'audit_last_move', v_move);
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_health_record(p_env TEXT, p_api JSONB DEFAULT '{}'::JSONB)
 RETURNS VOID
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_size    JSONB := fn_size_report();
  v_measure JSONB := fn_health_measure();
  v_tm      BIGINT;
BEGIN
  -- The telemetry tables come in the next migration. Read their size only where they exist.
  IF to_regprocedure('public.fn_telemetry_size()') IS NOT NULL THEN
    EXECUTE 'SELECT (fn_telemetry_size() ->> ''bytes'')::BIGINT' INTO v_tm;
  END IF;

  INSERT INTO tbl_health_snapshot AS s
         (dt_day, txt_env, num_db_bytes, num_files_bytes, num_audit_day_bytes, num_audit_day_rows,
          num_telemetry_bytes, jsonb_detail, ts_created)
  VALUES ((now() AT TIME ZONE 'Europe/Warsaw')::DATE, p_env,
          (v_size ->> 'db_bytes')::BIGINT, (v_size ->> 'files_bytes')::BIGINT,
          (v_size ->> 'audit_day_bytes')::BIGINT, (v_size ->> 'audit_day_rows')::BIGINT,
          v_tm, v_measure || jsonb_build_object('api', COALESCE(p_api, '{}'::JSONB), 'limits', v_size), now())
  ON CONFLICT (dt_day, txt_env) DO UPDATE
     SET num_db_bytes        = EXCLUDED.num_db_bytes,
         num_files_bytes     = EXCLUDED.num_files_bytes,
         num_audit_day_bytes = EXCLUDED.num_audit_day_bytes,
         num_audit_day_rows  = EXCLUDED.num_audit_day_rows,
         num_telemetry_bytes = EXCLUDED.num_telemetry_bytes,
         jsonb_detail        = EXCLUDED.jsonb_detail,
         ts_created          = EXCLUDED.ts_created;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_health_dashboard(p_from DATE, p_to DATE)
 RETURNS JSONB
 LANGUAGE plpgsql
 VOLATILE  -- fn_size_report reads pg_database_size
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_tm JSONB;
BEGIN
  IF (SELECT auth.role()) IS DISTINCT FROM 'authenticated' THEN
    RAISE EXCEPTION 'HEALTH_ADMIN_ONLY' USING ERRCODE = '42501';
  END IF;

  IF to_regprocedure('public.fn_telemetry_size()') IS NOT NULL THEN
    EXECUTE 'SELECT fn_telemetry_size()' INTO v_tm;
  END IF;

  RETURN jsonb_build_object(
    'snapshots', (SELECT COALESCE(jsonb_agg(to_jsonb(s) ORDER BY s.dt_day, s.txt_env), '[]'::JSONB)
                    FROM tbl_health_snapshot s
                   WHERE s.dt_day BETWEEN p_from AND p_to),
    'secrets',   (SELECT COALESCE(jsonb_agg(jsonb_build_object('name', h.txt_name, 'expires', h.dt_expires)
                                            ORDER BY h.dt_expires), '[]'::JSONB)
                    FROM tbl_health_secret h),
    'now',       fn_size_report() || fn_health_measure()
                 || jsonb_build_object('telemetry', COALESCE(v_tm, '{}'::JSONB)));
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_health_measure() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_health_record(TEXT, JSONB) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_health_dashboard(DATE, DATE) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.fn_health_measure() TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_health_record(TEXT, JSONB) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_health_dashboard(DATE, DATE) TO authenticated, service_role;

COMMIT;
