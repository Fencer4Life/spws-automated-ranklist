-- =============================================================================
-- ADR-129 release 3: a new fencer of an ingest waits in the view Fencers, and
-- the refresh fills an empty prior event (amendment "release 3", R10 and R13).
-- Plan: doc/plans/fencer-of-blocked-promote-to-prod-plan-2026-12-15.html (rev 3).
-- =============================================================================
--  1. fn_fencers_made_by_ingest: also says if the fencer waits for PROD, and
--     gives the results of the event that made him (category, weapon, place).
--  2. fn_fill_event_prior_events: the refresh fills an empty prior event of the
--     target from PROD, for each event of the season.
--  3. fn_event_input_fields: the event fields of the input fingerprint, so that
--     the gate can name the field that differs.
--
-- Tests: supabase/tests/161_new_fencer_waits.sql (NFW.01 to NFW.16).
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Who waits
-- ---------------------------------------------------------------------------
-- The return type changes, so the function is dropped first. Its callers
-- (fn_delete_ingest_fencer, the Admin page) name the columns that they read.
DROP FUNCTION IF EXISTS fn_fencers_made_by_ingest();

CREATE FUNCTION fn_fencers_made_by_ingest()
RETURNS TABLE (id_fencer INT, txt_event_code TEXT, dt_made DATE, bool_waits BOOLEAN, jsonb_results JSONB)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  WITH made AS (
    SELECT DISTINCT ON (c.id_fencer) c.id_fencer, r.txt_event_code, r.txt_environment, r.id_ingest_run,
           (r.ts_finished AT TIME ZONE 'UTC')::DATE AS dt_made
      FROM tbl_ingest_run r
      CROSS JOIN LATERAL (
        SELECT (x ->> 'id_fencer')::INT AS id_fencer
          FROM jsonb_array_elements(COALESCE(r.jsonb_master_data -> 'created', '[]'::jsonb)) x
         WHERE x ->> 'id_fencer' IS NOT NULL
      ) c
      JOIN tbl_fencer f ON f.id_fencer = c.id_fencer
     WHERE r.txt_status = 'FINISHED'
     ORDER BY c.id_fencer, r.id_ingest_run
  )
  SELECT m.id_fencer, m.txt_event_code, m.dt_made,
         -- He waits until PROD has him: by the promote of his run or of a later
         -- run of the event, or by a send with the state WRITTEN.
         NOT EXISTS (SELECT 1 FROM tbl_ingest_run p
                      WHERE p.txt_event_code = m.txt_event_code
                        AND p.txt_environment = m.txt_environment
                        AND p.id_ingest_run >= m.id_ingest_run
                        AND p.jsonb_promote ->> 'outcome' IN ('applied', 'skipped'))
         AND NOT EXISTS (SELECT 1 FROM tbl_fencer_send s
                          WHERE s.id_fencer = m.id_fencer AND s.txt_state = 'WRITTEN'),
         COALESCE((SELECT jsonb_agg(jsonb_build_object('category', t.enum_age_category, 'weapon', t.enum_weapon,
                                                       'place', res.int_place)
                                    ORDER BY t.enum_weapon::TEXT, t.enum_age_category::TEXT, res.int_place)
                     FROM tbl_result res
                     JOIN tbl_tournament t ON t.id_tournament = res.id_tournament
                     JOIN tbl_event e ON e.id_event = t.id_event
                    WHERE res.id_fencer = m.id_fencer AND e.txt_code = m.txt_event_code), '[]'::jsonb)
    FROM made m;
END;
$$;

COMMENT ON FUNCTION fn_fencers_made_by_ingest() IS
  'Administrator-only. Each fencer that a FINISHED ingest run made, with the event and the day of the first such run, '
  'whether he waits for PROD (no promote of the event applied since, and no send WRITTEN), and his results in that '
  'event (ADR-129 releases 2 and 3). The run records are on CERT and LOCAL only, so PROD gives no row.';

REVOKE ALL ON FUNCTION fn_fencers_made_by_ingest() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fn_fencers_made_by_ingest() TO authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 2. The refresh fills an empty prior event
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_fill_event_prior_events(p_event_code TEXT, p_priors JSONB)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_season     INT;
  v_row        RECORD;
  v_prior      INT;
  v_filled     JSONB := '[]'::jsonb;
  v_different  JSONB := '[]'::jsonb;
  v_not_filled JSONB := '[]'::jsonb;
BEGIN
  SELECT id_season INTO v_season FROM tbl_event WHERE txt_code = p_event_code;
  IF v_season IS NULL THEN
    RAISE EXCEPTION 'fn_fill_event_prior_events: no event %', p_event_code;
  END IF;

  FOR v_row IN
    SELECT e.id_event, e.txt_code, x ->> 'prior' AS prod_prior,
           (SELECT p.txt_code FROM tbl_event p WHERE p.id_event = e.id_prior_event) AS own_prior
      FROM jsonb_array_elements(COALESCE(p_priors, '[]'::jsonb)) x
      JOIN tbl_event e ON e.txt_code = x ->> 'code' AND e.id_season = v_season
     WHERE NULLIF(x ->> 'prior', '') IS NOT NULL
     ORDER BY e.txt_code
  LOOP
    CONTINUE WHEN v_row.own_prior = v_row.prod_prior;
    IF v_row.own_prior IS NOT NULL THEN
      v_different := v_different || jsonb_build_object('code', v_row.txt_code, 'prior', v_row.own_prior,
                                                       'prod', v_row.prod_prior);
      CONTINUE;
    END IF;
    SELECT id_event INTO v_prior FROM tbl_event WHERE txt_code = v_row.prod_prior;
    IF v_prior IS NULL THEN
      v_not_filled := v_not_filled || jsonb_build_object('code', v_row.txt_code, 'prod', v_row.prod_prior,
                                                         'reason', 'the prior event is not here');
      CONTINUE;
    END IF;
    -- One event of a season for each prior event (the unique index of tbl_event).
    IF EXISTS (SELECT 1 FROM tbl_event o WHERE o.id_season = v_season AND o.id_prior_event = v_prior) THEN
      v_not_filled := v_not_filled || jsonb_build_object('code', v_row.txt_code, 'prod', v_row.prod_prior,
                                                         'reason', 'another event of the season has this prior event');
      CONTINUE;
    END IF;
    UPDATE tbl_event SET id_prior_event = v_prior WHERE id_event = v_row.id_event;
    v_filled := v_filled || jsonb_build_object('code', v_row.txt_code, 'prior', v_row.prod_prior);
  END LOOP;

  RETURN jsonb_build_object('filled', v_filled, 'different', v_different, 'not_filled', v_not_filled);
END;
$$;

COMMENT ON FUNCTION fn_fill_event_prior_events(TEXT, JSONB) IS
  'The refresh of CERT or LOCAL from PROD (ADR-129 release 3, R13): for each event of the season of p_event_code, '
  'an empty prior event takes the prior event that PROD has, by event code. A different value is reported and not '
  'written. Service role only.';

REVOKE ALL ON FUNCTION fn_fill_event_prior_events(TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_fill_event_prior_events(TEXT, JSONB) TO service_role;

-- ---------------------------------------------------------------------------
-- 3. The event fields that the gate names
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_event_input_fields(p_event_code TEXT)
RETURNS JSONB
LANGUAGE plpgsql
STABLE
SET search_path = public
AS $$
DECLARE
  v_event tbl_event%ROWTYPE;
BEGIN
  SELECT * INTO v_event FROM tbl_event WHERE txt_code = p_event_code;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_EVENT_NOT_FOUND: %', p_event_code;
  END IF;
  -- The fields of the part "event" of fn_event_input_fingerprint, without the
  -- code: the gate reads the event by its code on each side.
  RETURN jsonb_build_object(
    'dt_start', v_event.dt_start,
    'dt_end', v_event.dt_end,
    'season', (SELECT txt_code FROM tbl_season WHERE id_season = v_event.id_season),
    'prior_event', (SELECT txt_code FROM tbl_event WHERE id_event = v_event.id_prior_event),
    'source_overrides', v_event.json_source_overrides);
END;
$$;

COMMENT ON FUNCTION fn_event_input_fields(TEXT) IS
  'The event fields that the part "event" of fn_event_input_fingerprint hashes, without the code, as values '
  '(ADR-129 release 3, R13). The CERT gate reads it on CERT and on PROD to name the field that differs. '
  'Service role only.';

REVOKE ALL ON FUNCTION fn_event_input_fields(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_event_input_fields(TEXT) TO service_role;
