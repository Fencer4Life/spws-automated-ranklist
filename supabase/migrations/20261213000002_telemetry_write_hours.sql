-- =============================================================================
-- Telemetry with no visitor write: the ping, the shared additions, the collector write
-- =============================================================================
-- Plan doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html (signed
-- 2026-12-10), release 2. Tests: supabase/tests/158_telemetry_write_hours.sql
-- (TWH.01-12), supabase/tests/156_telemetry.sql (TELEM, unchanged behaviour).
--
-- The root cause (the explainer doc/plans/prod-disk-io-explained-2026-12-09.html):
-- on Supabase, archive_timeout is 120 s. Each write closes a WAL file of 16 MB
-- within 2 minutes. One telemetry post was one write, so the visits of a day
-- closed hundreds of WAL files. A read writes no WAL.
--
-- fn_telemetry_ping(p_d)          A visitor calls it with GET (PostgREST runs a GET in
--                                 a read-only transaction). It reads no table and
--                                 writes nothing. The Supabase edge log keeps the
--                                 address with the batch in p_d.
-- fn_telemetry_add(p_body, p_at)  The checks and the additions of fn_telemetry_record,
--                                 for the hour of p_at in Warsaw. One copy of the
--                                 rules for the two paths.
-- fn_telemetry_record(p_body)     Unchanged for a visitor: it calls fn_telemetry_add
--                                 with now(). Release 4 removes it.
-- tbl_telemetry_hour              One row for each closed hour that the Telemetry
--                                 collector wrote. A second run skips that hour.
-- fn_telemetry_write_hours(p)     The Telemetry collector writes the batches of
--                                 closed hours: {"hours":[{"at":"…Z","batches":[…]}]}.
--                                 A bad batch is refused alone. Service role only.
-- =============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS public.tbl_telemetry_hour (
  ts_hour      TIMESTAMPTZ PRIMARY KEY CHECK (ts_hour = date_trunc('hour', ts_hour)),
  int_batches  INT         NOT NULL DEFAULT 0,
  int_refused  INT         NOT NULL DEFAULT 0,
  ts_written   TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE public.tbl_telemetry_hour IS
  'Plan telemetry-no-visitor-write: one row for each closed hour (UTC) that the Telemetry collector wrote, with its batches and the refused batches. No personal data.';

ALTER TABLE public.tbl_telemetry_hour ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.tbl_telemetry_hour FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.tbl_telemetry_hour TO service_role;

CREATE OR REPLACE FUNCTION public.fn_telemetry_add(p_body JSONB, p_at TIMESTAMPTZ)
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
  v_now      TIMESTAMP := p_at AT TIME ZONE 'Europe/Warsaw';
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

CREATE OR REPLACE FUNCTION public.fn_telemetry_record(p_body JSONB)
 RETURNS VOID
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
 SET lock_timeout TO '2s'
AS $function$
BEGIN
  PERFORM fn_telemetry_add(p_body, now());
END;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_ping(p_d TEXT)
 RETURNS BOOLEAN
 LANGUAGE sql
 IMMUTABLE
 SET search_path TO 'public', 'pg_temp'
AS $function$
  -- Nothing to do: the Supabase edge log keeps the address of the request.
  SELECT TRUE;
$function$;

CREATE OR REPLACE FUNCTION public.fn_telemetry_write_hours(p_hours JSONB)
 RETURNS JSONB
 LANGUAGE plpgsql
 VOLATILE
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
 SET lock_timeout TO '5s'
AS $function$
DECLARE
  v_hour    JSONB;
  v_batch   JSONB;
  v_at      TIMESTAMPTZ;
  v_ok      INT;
  v_bad     INT;
  v_written INT := 0;
  v_skipped INT := 0;
  v_batches INT := 0;
  v_refused INT := 0;
BEGIN
  IF jsonb_typeof(p_hours -> 'hours') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'TELEMETRY_BAD_HOURS' USING ERRCODE = '22023';
  END IF;
  FOR v_hour IN SELECT value FROM jsonb_array_elements(p_hours -> 'hours') LOOP
    v_at := (v_hour ->> 'at')::TIMESTAMPTZ;
    IF v_at IS NULL OR v_at <> date_trunc('hour', v_at) OR v_at + INTERVAL '1 hour' > now()
       OR jsonb_typeof(v_hour -> 'batches') IS DISTINCT FROM 'array' THEN
      RAISE EXCEPTION 'TELEMETRY_BAD_HOUR: %', v_hour ->> 'at' USING ERRCODE = '22023';
    END IF;
    IF EXISTS (SELECT 1 FROM tbl_telemetry_hour h WHERE h.ts_hour = v_at) THEN
      v_skipped := v_skipped + 1;
      CONTINUE;
    END IF;
    v_ok := 0;
    v_bad := 0;
    FOR v_batch IN SELECT value FROM jsonb_array_elements(v_hour -> 'batches') LOOP
      BEGIN
        PERFORM fn_telemetry_add(v_batch, v_at);
        v_ok := v_ok + 1;
      EXCEPTION WHEN SQLSTATE '22023' OR invalid_text_representation OR numeric_value_out_of_range THEN
        v_bad := v_bad + 1;  -- a batch that breaks a rule: refused alone, as fn_telemetry_record refuses it
      END;
    END LOOP;
    INSERT INTO tbl_telemetry_hour (ts_hour, int_batches, int_refused) VALUES (v_at, v_ok, v_bad);
    v_written := v_written + 1;
    v_batches := v_batches + v_ok;
    v_refused := v_refused + v_bad;
  END LOOP;
  RETURN jsonb_build_object('hours_written', v_written, 'hours_skipped', v_skipped,
                            'batches', v_batches, 'refused', v_refused);
END;
$function$;

REVOKE ALL ON FUNCTION public.fn_telemetry_add(JSONB, TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fn_telemetry_ping(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.fn_telemetry_write_hours(JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_add(JSONB, TIMESTAMPTZ) TO service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_ping(TEXT) TO anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.fn_telemetry_write_hours(JSONB) TO service_role;

COMMENT ON FUNCTION public.fn_telemetry_ping(TEXT) IS
  'Plan telemetry-no-visitor-write: a public page calls it with GET and the batch in p_d. It reads no table and writes nothing; the Supabase edge log keeps the address, and the Telemetry collector reads it. Visitor-callable (ADR-083 §4).';
COMMENT ON FUNCTION public.fn_telemetry_add(JSONB, TIMESTAMPTZ) IS
  'The checks and the additions of one telemetry batch for the hour of p_at in Warsaw. fn_telemetry_record and fn_telemetry_write_hours call it. Not visitor-callable.';
COMMENT ON FUNCTION public.fn_telemetry_write_hours(JSONB) IS
  'The Telemetry collector writes the batches of each closed hour one time; tbl_telemetry_hour remembers the hour. A bad batch is refused alone. Service role only.';

COMMIT;
