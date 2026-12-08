-- =============================================================================
-- Telemetry: anonymous counts of the use of each public form
-- =============================================================================
-- ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
-- rev 4, release 1, decisions R0 A (views by hour, element uses by day, 62 days)
-- and F1 A (the place of a form is a column).
-- Tests: supabase/tests/156_telemetry.sql (TELEM.01-26).
--
-- tbl_telemetry_name   one number for each form, place and UI element name
-- tbl_telemetry_view   the views of a form: day, hour, form, place, device, views,
--                      views with no action, and the speed classes of P1
-- tbl_telemetry_count  the uses of a UI element: day, name, place, action, device,
--                      count, sum of milliseconds, sum of bytes. No hour.
--
-- The request body that fn_telemetry_record takes (the Telemetry module, release 3):
--   {"form":"ranklist","place":"page","device":"phone"|"desktop",
--    "views":1,"noaction":0,"speed":{"lcp":"good"|"mid"|"poor","inp":…,"cls":…},
--    "items":[{"n":"filter-weapon","a":"use","c":3,"ms":0,"b":0}, …]}
--   Each name matches ^[a-z][a-z0-9-]{0,39}$: no text that a person typed (R5).
--   Actions: use, rage, dead, invalid, step, request, error.
--
-- The size limit of section 1 (S1). Each value is a column of the ADR-125 row:
--   int_limit_telemetry_kb   10,000 kB = 10 MB for the three tables, indexes and
--                            free space included. At the limit the function adds
--                            to rows that exist and makes no new row.
--   int_telemetry_keep_days  62: older days go to files (fn_telemetry_archive_*)
-- The other limits (measure 6): 40 forms, 20 places, 60 element names for one
-- form, 100 items and a count of 1,000 for one item in one request. The
-- function refuses a request that breaks a rule, and writes nothing of it.
--
-- No audit trigger on the three tables (measure 2). fillfactor 70 keeps the
-- updates HOT (release 0 measured 96 %).
-- fn_telemetry_record is the one function that a visitor (anon) calls: it joins
-- the allowlist of ADR-083 §4 (pgTAP 52.7, scripts/check-security-posture.sh).
-- =============================================================================

-- The file runs as one transaction (scripts/apply-migrations.sh sends it as one
-- query), so SET LOCAL holds for all of it. The ALTER of the one-row
-- configuration table is the last statement: no statement runs while its
-- exclusive lock is held, and a blocked deploy fails fast instead of waiting.
SET LOCAL lock_timeout = '2s';

CREATE TABLE IF NOT EXISTS public.tbl_telemetry_name (
  id_name     SMALLINT    GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  txt_kind    TEXT        NOT NULL CHECK (txt_kind IN ('form', 'place', 'element')),
  txt_form    TEXT        NOT NULL DEFAULT '' CHECK (txt_form = '' OR txt_form ~ '^[a-z][a-z0-9-]{0,39}$'),
  txt_name    TEXT        NOT NULL CHECK (txt_name ~ '^[a-z][a-z0-9-]{0,39}$'),
  ts_created  TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (txt_kind, txt_form, txt_name),
  CHECK ((txt_kind = 'element') = (txt_form <> ''))
);

CREATE TABLE IF NOT EXISTS public.tbl_telemetry_view (
  dt_day             DATE     NOT NULL,
  int_hour           SMALLINT NOT NULL CHECK (int_hour BETWEEN 0 AND 23),
  id_form            SMALLINT NOT NULL REFERENCES public.tbl_telemetry_name (id_name),
  id_place           SMALLINT NOT NULL REFERENCES public.tbl_telemetry_name (id_name),
  int_device         SMALLINT NOT NULL CHECK (int_device IN (1, 2)),
  int_views          INT      NOT NULL DEFAULT 0,
  int_views_noaction INT      NOT NULL DEFAULT 0,
  int_lcp_good       INT      NOT NULL DEFAULT 0,
  int_lcp_mid        INT      NOT NULL DEFAULT 0,
  int_lcp_poor       INT      NOT NULL DEFAULT 0,
  int_inp_good       INT      NOT NULL DEFAULT 0,
  int_inp_mid        INT      NOT NULL DEFAULT 0,
  int_inp_poor       INT      NOT NULL DEFAULT 0,
  int_cls_good       INT      NOT NULL DEFAULT 0,
  int_cls_mid        INT      NOT NULL DEFAULT 0,
  int_cls_poor       INT      NOT NULL DEFAULT 0,
  PRIMARY KEY (dt_day, int_hour, id_form, id_place, int_device)
) WITH (fillfactor = 70);

CREATE TABLE IF NOT EXISTS public.tbl_telemetry_count (
  dt_day        DATE     NOT NULL,
  id_name       SMALLINT NOT NULL REFERENCES public.tbl_telemetry_name (id_name),
  id_place      SMALLINT NOT NULL REFERENCES public.tbl_telemetry_name (id_name),
  int_action    SMALLINT NOT NULL CHECK (int_action BETWEEN 1 AND 7),
  int_device    SMALLINT NOT NULL CHECK (int_device IN (1, 2)),
  int_count     INT      NOT NULL DEFAULT 0,
  int_ms_sum    BIGINT   NOT NULL DEFAULT 0,
  int_bytes_sum BIGINT   NOT NULL DEFAULT 0,
  PRIMARY KEY (dt_day, id_name, id_place, int_action, int_device)
) WITH (fillfactor = 70);

COMMENT ON TABLE public.tbl_telemetry_name IS
  'ADR-126: one number for each form, place and UI element name (data-tm). fn_telemetry_record adds a name at its first use.';
COMMENT ON TABLE public.tbl_telemetry_view IS
  'ADR-126 R0 A: the views of a form for each hour, place (F1 A) and device (1 desktop, 2 phone). 62 days, then a file.';
COMMENT ON TABLE public.tbl_telemetry_count IS
  'ADR-126 R0 A: the uses of a UI element for each day, place and device. Actions: 1 use, 2 rage, 3 dead, 4 invalid, 5 step, 6 request, 7 error. 62 days, then a file.';

ALTER TABLE public.tbl_telemetry_name  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tbl_telemetry_view  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tbl_telemetry_count ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.tbl_telemetry_name, public.tbl_telemetry_view, public.tbl_telemetry_count
  FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.tbl_telemetry_name, public.tbl_telemetry_view, public.tbl_telemetry_count
  TO service_role;

-- The real size of the three tables, indexes and free space included.
CREATE OR REPLACE FUNCTION public.fn_telemetry_bytes()
 RETURNS BIGINT
 LANGUAGE sql
 VOLATILE
 SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT (pg_total_relation_size('public.tbl_telemetry_name')
        + pg_total_relation_size('public.tbl_telemetry_view')
        + pg_total_relation_size('public.tbl_telemetry_count'))::BIGINT;
$function$;

-- The number of a name. A new name is added only when the tables are below the
-- limit; at the limit the result is NULL and the caller writes nothing for it.
CREATE OR REPLACE FUNCTION public.fn_telemetry_name_id(p_kind TEXT, p_form TEXT, p_name TEXT, p_full BOOLEAN)
 RETURNS SMALLINT
 LANGUAGE plpgsql
 VOLATILE
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_id    SMALLINT;
  v_count INT;
  v_max   INT := CASE p_kind WHEN 'form' THEN 40 WHEN 'place' THEN 20 ELSE 60 END;
BEGIN
  SELECT n.id_name INTO v_id FROM tbl_telemetry_name n
   WHERE n.txt_kind = p_kind AND n.txt_form = p_form AND n.txt_name = p_name;
  IF v_id IS NOT NULL OR p_full THEN
    RETURN v_id;
  END IF;

  SELECT count(*) INTO v_count FROM tbl_telemetry_name n
   WHERE n.txt_kind = p_kind AND n.txt_form = p_form;
  IF v_count >= v_max THEN
    RAISE EXCEPTION 'TELEMETRY_TOO_MANY_NAMES: % % of %', p_kind, v_count + 1, NULLIF(p_form, '')
      USING ERRCODE = '22023';
  END IF;

  INSERT INTO tbl_telemetry_name (txt_kind, txt_form, txt_name) VALUES (p_kind, p_form, p_name)
  ON CONFLICT (txt_kind, txt_form, txt_name) DO NOTHING
  RETURNING id_name INTO v_id;
  IF v_id IS NULL THEN  -- a request at the same moment added it
    SELECT n.id_name INTO v_id FROM tbl_telemetry_name n
     WHERE n.txt_kind = p_kind AND n.txt_form = p_form AND n.txt_name = p_name;
  END IF;
  RETURN v_id;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_record(p_body JSONB)
 RETURNS VOID
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  c_pattern CONSTANT TEXT := '^[a-z][a-z0-9-]{0,39}$';
  c_actions CONSTANT TEXT[] := ARRAY['use', 'rage', 'dead', 'invalid', 'step', 'request', 'error'];
  c_classes CONSTANT TEXT[] := ARRAY['good', 'mid', 'poor'];
  v_now      TIMESTAMP := now() AT TIME ZONE 'Europe/Warsaw';
  v_day      DATE := v_now::DATE;
  v_hour     SMALLINT := extract(hour FROM v_now)::SMALLINT;
  v_form     TEXT := p_body ->> 'form';
  v_place    TEXT := p_body ->> 'place';
  v_device   SMALLINT;
  v_views    INT := COALESCE((p_body ->> 'views')::INT, 0);
  v_noaction INT := COALESCE((p_body ->> 'noaction')::INT, 0);
  v_speed    JSONB := COALESCE(p_body -> 'speed', '{}'::JSONB);
  v_items    JSONB := COALESCE(p_body -> 'items', '[]'::JSONB);
  v_item     JSONB;
  v_full     BOOLEAN;
  v_id_form  SMALLINT;
  v_id_place SMALLINT;
  v_id_name  SMALLINT;
  v_metric   TEXT;
  v_set      TEXT := '';
  v_cols     TEXT := '';
  v_vals     TEXT := '';
BEGIN
  -- 1 · Check the whole request before any write.
  IF jsonb_typeof(p_body) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_BODY' USING ERRCODE = '22023';
  END IF;
  IF v_form IS NULL OR v_form !~ c_pattern OR v_place IS NULL OR v_place !~ c_pattern THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_FORM_OR_PLACE' USING ERRCODE = '22023';
  END IF;
  v_device := CASE p_body ->> 'device' WHEN 'desktop' THEN 1 WHEN 'phone' THEN 2 END;
  IF v_device IS NULL THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_DEVICE' USING ERRCODE = '22023';
  END IF;
  IF v_views NOT BETWEEN 0 AND 1000 OR v_noaction NOT BETWEEN 0 AND 1000 THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_COUNT' USING ERRCODE = '22023';
  END IF;
  IF jsonb_typeof(v_speed) <> 'object'
     OR EXISTS (SELECT 1 FROM jsonb_each_text(v_speed) s
                 WHERE s.key NOT IN ('lcp', 'inp', 'cls') OR NOT (s.value = ANY (c_classes))) THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_SPEED' USING ERRCODE = '22023';
  END IF;
  IF jsonb_typeof(v_items) <> 'array' OR jsonb_array_length(v_items) > 100 THEN
    RAISE EXCEPTION 'TELEMETRY_TOO_MANY_ITEMS' USING ERRCODE = '22023';
  END IF;
  FOR v_item IN SELECT value FROM jsonb_array_elements(v_items) LOOP
    IF jsonb_typeof(v_item) <> 'object'
       OR COALESCE(v_item ->> 'n', '') !~ c_pattern
       OR NOT (COALESCE(v_item ->> 'a', '') = ANY (c_actions))
       OR jsonb_typeof(v_item -> 'c') IS DISTINCT FROM 'number'
       OR (v_item ->> 'c')::NUMERIC NOT BETWEEN 1 AND 1000
       OR COALESCE((v_item ->> 'ms')::NUMERIC, 0) NOT BETWEEN 0 AND 600000000
       OR COALESCE((v_item ->> 'b')::NUMERIC, 0) NOT BETWEEN 0 AND 10000000000 THEN
      RAISE EXCEPTION 'TELEMETRY_BAD_ITEM' USING ERRCODE = '22023';
    END IF;
  END LOOP;

  -- 2 · The hard limit of section 1.
  SELECT fn_telemetry_bytes() >= c.int_limit_telemetry_kb::BIGINT * 1000 INTO v_full
    FROM tbl_audit_archive_config c WHERE c.id_config = 1;
  v_full := COALESCE(v_full, TRUE);

  v_id_form  := fn_telemetry_name_id('form', '', v_form, v_full);
  v_id_place := fn_telemetry_name_id('place', '', v_place, v_full);
  IF v_id_form IS NULL OR v_id_place IS NULL THEN
    RETURN;  -- full, and the form or the place is new: nothing to add to
  END IF;

  -- 3 · The views of the form in this hour.
  FOR v_metric IN SELECT key FROM jsonb_each_text(v_speed) LOOP
    v_cols := v_cols || format(', int_%s_%s', v_metric, v_speed ->> v_metric);
    v_vals := v_vals || ', 1';
    v_set  := v_set  || format(', int_%1$s_%2$s = v.int_%1$s_%2$s + 1', v_metric, v_speed ->> v_metric);
  END LOOP;
  IF v_views > 0 OR v_noaction > 0 OR v_cols <> '' THEN
    IF v_full THEN
      EXECUTE format('UPDATE tbl_telemetry_view v SET int_views = v.int_views + $6, '
                     'int_views_noaction = v.int_views_noaction + $7%s '
                     'WHERE v.dt_day = $1 AND v.int_hour = $2 AND v.id_form = $3 AND v.id_place = $4 AND v.int_device = $5',
                     v_set)
        USING v_day, v_hour, v_id_form, v_id_place, v_device, v_views, v_noaction;
    ELSE
      EXECUTE format('INSERT INTO tbl_telemetry_view AS v (dt_day, int_hour, id_form, id_place, int_device, '
                     'int_views, int_views_noaction%s) VALUES ($1, $2, $3, $4, $5, $6, $7%s) '
                     'ON CONFLICT (dt_day, int_hour, id_form, id_place, int_device) DO UPDATE '
                     'SET int_views = v.int_views + $6, int_views_noaction = v.int_views_noaction + $7%s',
                     v_cols, v_vals, v_set)
        USING v_day, v_hour, v_id_form, v_id_place, v_device, v_views, v_noaction;
    END IF;
  END IF;

  -- 4 · The uses of each UI element on this day.
  FOR v_item IN SELECT value FROM jsonb_array_elements(v_items) LOOP
    v_id_name := fn_telemetry_name_id('element', v_form, v_item ->> 'n', v_full);
    CONTINUE WHEN v_id_name IS NULL;
    IF v_full THEN
      UPDATE tbl_telemetry_count c
         SET int_count     = c.int_count + (v_item ->> 'c')::INT,
             int_ms_sum    = c.int_ms_sum + COALESCE((v_item ->> 'ms')::BIGINT, 0),
             int_bytes_sum = c.int_bytes_sum + COALESCE((v_item ->> 'b')::BIGINT, 0)
       WHERE c.dt_day = v_day AND c.id_name = v_id_name AND c.id_place = v_id_place
         AND c.int_action = array_position(c_actions, v_item ->> 'a') AND c.int_device = v_device;
    ELSE
      INSERT INTO tbl_telemetry_count AS c
             (dt_day, id_name, id_place, int_action, int_device, int_count, int_ms_sum, int_bytes_sum)
      VALUES (v_day, v_id_name, v_id_place, array_position(c_actions, v_item ->> 'a'), v_device,
              (v_item ->> 'c')::INT, COALESCE((v_item ->> 'ms')::BIGINT, 0), COALESCE((v_item ->> 'b')::BIGINT, 0))
      ON CONFLICT (dt_day, id_name, id_place, int_action, int_device) DO UPDATE
         SET int_count     = c.int_count + EXCLUDED.int_count,
             int_ms_sum    = c.int_ms_sum + EXCLUDED.int_ms_sum,
             int_bytes_sum = c.int_bytes_sum + EXCLUDED.int_bytes_sum;
    END IF;
  END LOOP;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_size()
 RETURNS JSONB
 LANGUAGE plpgsql  -- the body reads the columns that the last statement adds
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  RETURN (SELECT jsonb_build_object(
    'bytes', fn_telemetry_bytes(),
    'limit_kb', c.int_limit_telemetry_kb,
    'keep_days', c.int_telemetry_keep_days,
    'names', (SELECT count(*) FROM tbl_telemetry_name),
    'view_rows', (SELECT count(*) FROM tbl_telemetry_view),
    'count_rows', (SELECT count(*) FROM tbl_telemetry_count))
  FROM tbl_audit_archive_config c WHERE c.id_config = 1);
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_report(p_from DATE, p_to DATE)
 RETURNS JSONB
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  IF (SELECT auth.role()) IS DISTINCT FROM 'authenticated' THEN
    RAISE EXCEPTION 'TELEMETRY_ADMIN_ONLY' USING ERRCODE = '42501';
  END IF;
  -- Rows as arrays, in the order of the columns, to keep the answer small.
  RETURN jsonb_build_object(
    'names', (SELECT COALESCE(jsonb_agg(jsonb_build_array(n.id_name, n.txt_kind, n.txt_form, n.txt_name)
                                        ORDER BY n.id_name), '[]'::JSONB)
                FROM tbl_telemetry_name n),
    'views', (SELECT COALESCE(jsonb_agg(jsonb_build_array(v.dt_day, v.int_hour, v.id_form, v.id_place, v.int_device,
                                          v.int_views, v.int_views_noaction,
                                          v.int_lcp_good, v.int_lcp_mid, v.int_lcp_poor,
                                          v.int_inp_good, v.int_inp_mid, v.int_inp_poor,
                                          v.int_cls_good, v.int_cls_mid, v.int_cls_poor)), '[]'::JSONB)
                FROM tbl_telemetry_view v WHERE v.dt_day BETWEEN p_from AND p_to),
    'counts', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.dt_day, c.id_name, c.id_place, c.int_action, c.int_device,
                                           c.int_count, c.int_ms_sum, c.int_bytes_sum)), '[]'::JSONB)
                 FROM tbl_telemetry_count c WHERE c.dt_day BETWEEN p_from AND p_to),
    'size', fn_telemetry_size());
END;
$function$;

-- The monthly move (S2 A, the pattern of ADR-125): the tool writes the lines of
-- one old day to a file, reads the file back, and then the delete function
-- removes the rows only for the same count and MD5.
CREATE OR REPLACE FUNCTION public.fn_telemetry_archive_days(p_day DATE)
 RETURNS TABLE (line TEXT)
 LANGUAGE plpgsql
 STABLE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
  IF p_day IS NULL OR p_day >= (now() AT TIME ZONE 'Europe/Warsaw')::DATE
       - (SELECT c.int_telemetry_keep_days FROM tbl_audit_archive_config c WHERE c.id_config = 1) THEN
    RAISE EXCEPTION 'TELEMETRY_ARCHIVE_DAY: % is inside the window of the database', p_day;
  END IF;
  RETURN QUERY
    SELECT (to_jsonb(v) || jsonb_build_object('t', 'view', 'form', f.txt_name, 'place', p.txt_name))::TEXT
      FROM tbl_telemetry_view v
      JOIN tbl_telemetry_name f ON f.id_name = v.id_form
      JOIN tbl_telemetry_name p ON p.id_name = v.id_place
     WHERE v.dt_day = p_day
    UNION ALL
    SELECT (to_jsonb(c) || jsonb_build_object('t', 'count', 'form', e.txt_form, 'name', e.txt_name,
                                              'place', p.txt_name))::TEXT
      FROM tbl_telemetry_count c
      JOIN tbl_telemetry_name e ON e.id_name = c.id_name
      JOIN tbl_telemetry_name p ON p.id_name = c.id_place
     WHERE c.dt_day = p_day;
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_archive_delete(p_day DATE, p_rows BIGINT, p_md5 TEXT)
 RETURNS BIGINT
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  v_rows BIGINT;
  v_md5  TEXT;
  v_a    BIGINT;
  v_b    BIGINT;
BEGIN
  -- Old days get no new writes: fn_telemetry_record writes only today.
  SELECT count(*), md5(COALESCE(string_agg(a.line, E'\n' ORDER BY a.line), ''))
    INTO v_rows, v_md5
    FROM fn_telemetry_archive_days(p_day) a;
  IF v_rows IS DISTINCT FROM p_rows OR v_md5 IS DISTINCT FROM p_md5 THEN
    RAISE EXCEPTION 'TELEMETRY_ARCHIVE_MISMATCH: day %: the tables hold % rows with MD5 %, the file % rows with MD5 %',
      p_day, v_rows, v_md5, p_rows, p_md5;
  END IF;
  DELETE FROM tbl_telemetry_view v WHERE v.dt_day = p_day;
  GET DIAGNOSTICS v_a = ROW_COUNT;
  DELETE FROM tbl_telemetry_count c WHERE c.dt_day = p_day;
  GET DIAGNOSTICS v_b = ROW_COUNT;
  RETURN v_a + v_b;
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_telemetry_bytes() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_telemetry_name_id(TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_telemetry_record(JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.fn_telemetry_size() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_telemetry_report(DATE, DATE) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.fn_telemetry_archive_days(DATE) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_telemetry_archive_delete(DATE, BIGINT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_bytes() TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_name_id(TEXT, TEXT, TEXT, BOOLEAN) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_record(JSONB) TO anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_size() TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_report(DATE, DATE) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_archive_days(DATE) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_archive_delete(DATE, BIGINT, TEXT) TO service_role;

COMMENT ON FUNCTION public.fn_telemetry_record(JSONB) IS
  'ADR-126: the one function that a visitor calls to write counts. It checks each name, sets the day and the hour of Warsaw, and enforces the limits of section 1. Visitor-callable (ADR-083 §4).';

-- The limits of section 1 (S1, R0 A), the last statement of the file.
ALTER TABLE public.tbl_audit_archive_config
  ADD COLUMN IF NOT EXISTS int_limit_telemetry_kb  INT NOT NULL DEFAULT 10000 CHECK (int_limit_telemetry_kb > 0),
  ADD COLUMN IF NOT EXISTS int_telemetry_keep_days INT NOT NULL DEFAULT 62    CHECK (int_telemetry_keep_days BETWEEN 1 AND 3650);
