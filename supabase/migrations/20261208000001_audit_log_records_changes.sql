-- =============================================================================
-- The audit log records changes, and an equal write writes nothing
-- =============================================================================
-- Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026. Release 1: D2, D3, D4, D10.
-- Tests: supabase/tests/152_audit_log_records_changes.sql (AUDSZ).
--
-- Measured on 8 Dec 2026: tbl_audit_log was 90 % of CERT and 76 % of PROD.
-- On PROD 96 % of its bytes recorded no real change:
--   * fn_audit_log wrote a row for each UPDATE, also when OLD = NEW, and each
--     row held two full copies of the row;
--   * fn_ingest_tournament_results deleted and inserted each result at each
--     recompute, and 87 % of them came back with the same place and score;
--   * fn_ingest_evf_calendar wrote id_prior_event of each payload event again.
--
-- D2  fn_audit_log writes nothing for an UPDATE that changes no column other
--     than ts_updated and ts_points_calc.
-- D3  An UPDATE row holds the changed columns and the identity columns of its
--     table, old and new. A DELETE row keeps the full old row. The readers
--     (fn_calendar_apply_fields, fn_event_details_set_at,
--     fn_clear_calendar_results_links, promote.py _details_set_sql,
--     fn_align_fencers_to) compare one key of the old and the new values, or
--     read id_fencer at the top level: both forms give the same answer.
-- D4  fn_ingest_tournament_results compares the new results with the stored
--     ones first. Equal results, candidates, field size and order: no delete,
--     no insert, no tournament write. fn_calc_tournament_scores writes a result
--     only when a score value, the method or the revision is different, and the
--     status SCORED only when the tournament does not have it.
-- D10 fn_ingest_evf_calendar writes id_prior_event only when it is different.
--     (fn_mirror_events_to_prod already compares the rows before it writes.)
-- =============================================================================

-- -----------------------------------------------------------------------------
-- D2 + D3: fn_audit_log
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_audit_log()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v_pk_col   TEXT := TG_ARGV[0];
    v_old_json JSONB;
    v_new_json JSONB;
    v_id_row   INT;
    v_changed  TEXT[];
    v_keep     TEXT[];
BEGIN
    IF TG_OP = 'UPDATE' THEN
        v_old_json := to_jsonb(OLD);
        v_new_json := to_jsonb(NEW);

        -- D2: the columns that differ, apart from the two timestamps that every
        -- write sets. No other difference: nothing to record.
        SELECT array_agg(n.key ORDER BY n.key) INTO v_changed
          FROM jsonb_each(v_new_json) AS n
         WHERE n.value IS DISTINCT FROM v_old_json -> n.key;
        IF v_changed IS NULL
           OR v_changed <@ ARRAY['ts_updated', 'ts_points_calc']::TEXT[] THEN
            RETURN NEW;
        END IF;

        -- D3: the changed columns and the identity of the row, old and new.
        v_keep := v_changed || v_pk_col || CASE TG_TABLE_NAME
            WHEN 'tbl_result'     THEN ARRAY['id_fencer', 'id_tournament', 'int_place']
            WHEN 'tbl_tournament' THEN ARRAY['id_event', 'txt_code']
            WHEN 'tbl_event'      THEN ARRAY['txt_code']
            WHEN 'tbl_fencer'     THEN ARRAY['txt_surname', 'txt_first_name', 'int_birth_year']
            WHEN 'tbl_season'     THEN ARRAY['txt_code']
            ELSE ARRAY[]::TEXT[]
        END;
        v_id_row := (v_old_json ->> v_pk_col)::INT;
        SELECT jsonb_object_agg(o.key, o.value) INTO v_old_json
          FROM jsonb_each(to_jsonb(OLD)) AS o WHERE o.key = ANY (v_keep);
        SELECT jsonb_object_agg(n.key, n.value) INTO v_new_json
          FROM jsonb_each(to_jsonb(NEW)) AS n WHERE n.key = ANY (v_keep);
    ELSIF TG_OP = 'DELETE' THEN
        v_old_json := to_jsonb(OLD);
        v_id_row := (v_old_json ->> v_pk_col)::INT;
    ELSE
        v_new_json := to_jsonb(NEW);
        v_id_row := (v_new_json ->> v_pk_col)::INT;
    END IF;

    INSERT INTO tbl_audit_log (
        txt_table_name, id_row, txt_action,
        jsonb_old_values, jsonb_new_values, txt_admin_user
    ) VALUES (
        TG_TABLE_NAME,
        v_id_row,
        TG_OP,
        v_old_json,
        v_new_json,
        NULLIF(current_setting('request.jwt.claims', TRUE), '')::JSONB ->> 'sub'
    );

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$function$;

-- -----------------------------------------------------------------------------
-- D4: fn_ingest_tournament_results
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_ingest_tournament_results(p_tournament_id integer, p_results jsonb, p_participant_count integer DEFAULT NULL::integer, p_joined_order text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
AS $function$
DECLARE
  v_count           INT;
  v_row             JSONB;
  v_result_id       INT;
  v_fencer_id       INT;
  v_event_id        INT;
  v_legacy_status   TEXT;
  v_method_text     TEXT;
  v_method          enum_match_method;
  v_source_vcat     enum_age_category;
  v_type            enum_tournament_type;
  v_max_place       INT;
  v_same            BOOLEAN;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM tbl_tournament WHERE id_tournament = p_tournament_id) THEN
    RAISE EXCEPTION 'Tournament % does not exist', p_tournament_id;
  END IF;

  IF p_results IS NULL OR jsonb_array_length(p_results) = 0 THEN
    RAISE EXCEPTION 'Results array is empty';
  END IF;

  SELECT id_event, enum_type INTO v_event_id, v_type
    FROM tbl_tournament WHERE id_tournament = p_tournament_id;

  -- ADR-105: an international tournament holds only its Polish rows
  -- (ADR-038), so neither the payload nor the order can stand in for its N.
  -- Refuse before anything is deleted, so a bad call leaves the stored
  -- result as it was.
  IF v_type IN ('PEW', 'MEW', 'MSW', 'PSW') THEN
    IF p_participant_count IS NULL THEN
      RAISE EXCEPTION 'International tournament % needs its source bracket size: p_participant_count is required (ADR-105)',
        p_tournament_id;
    END IF;
    SELECT max((r ->> 'int_place')::INT) INTO v_max_place
      FROM jsonb_array_elements(p_results) AS r;
    IF v_max_place > p_participant_count THEN
      RAISE EXCEPTION 'International tournament %: place % exceeds the source bracket of % (ADR-105)',
        p_tournament_id, v_max_place, p_participant_count;
    END IF;
  END IF;

  -- ADR-104 §3: the order has one digit per place of the whole listing, so it
  -- also gives N when no count is passed.
  -- The payload-length fallback is reached only by a domestic tournament;
  -- an international one was refused above without a count (ADR-105).
  v_count := COALESCE(p_participant_count, length(p_joined_order), jsonb_array_length(p_results));

  -- D4 (plan 2026-12-08): a recompute sends the stored results back in most
  -- cases. When the results, their candidates, the field size and the order
  -- are all equal to the stored ones, nothing is deleted or inserted: the
  -- rows keep their ids, and the audit log gets no row. The values below are
  -- the ones the insert loop would write, with the same defaults.
  WITH n AS (
    SELECT (r ->> 'id_fencer')::INT AS id_fencer,
           (r ->> 'int_place')::INT AS int_place,
           r ->> 'txt_scraped_name' AS txt_scraped_name,
           CASE WHEN r ? 'num_confidence'
                THEN (r ->> 'num_confidence')::NUMERIC(5,2) ELSE 100 END AS num_match_confidence,
           CASE WHEN r ? 'enum_match_method'
                THEN NULLIF(r ->> 'enum_match_method', '')::enum_match_method
                ELSE (CASE COALESCE(r ->> 'enum_match_status', 'AUTO_MATCHED')
                        WHEN 'APPROVED'   THEN 'USER_CONFIRMED'
                        WHEN 'NEW_FENCER' THEN 'AUTO_CREATED'
                        ELSE 'AUTO_MATCH' END)::enum_match_method
           END AS enum_match_method,
           NULLIF(r ->> 'enum_source_age_category', '')::enum_age_category AS enum_source_age_category,
           NULLIF(r ->> 'txt_entered_for', '') AS txt_entered_for,
           COALESCE((r ->> 'num_confidence')::NUMERIC, 100) AS num_candidate_confidence,
           r
      FROM jsonb_array_elements(p_results) AS r
  ), c AS (
    SELECT n.id_fencer, n.txt_scraped_name, n.num_candidate_confidence,
           COALESCE(n.r ->> 'enum_match_status',
             CASE n.enum_match_method::TEXT
               WHEN 'USER_CONFIRMED' THEN 'APPROVED'
               WHEN 'AUTO_CREATED'   THEN 'NEW_FENCER'
               ELSE 'AUTO_MATCHED' END)::enum_match_status AS enum_status
      FROM n WHERE n.txt_scraped_name IS NOT NULL
  )
  SELECT t.int_participant_count IS NOT DISTINCT FROM v_count
     AND t.txt_joined_order IS NOT DISTINCT FROM p_joined_order
     AND (SELECT count(*) FROM tbl_result s WHERE s.id_tournament = p_tournament_id)
         = (SELECT count(*) FROM n)
     AND NOT EXISTS (
           SELECT n.id_fencer, n.int_place, n.txt_scraped_name, n.num_match_confidence,
                  n.enum_match_method, n.enum_source_age_category, n.txt_entered_for
             FROM n
           EXCEPT ALL
           SELECT s.id_fencer, s.int_place, s.txt_scraped_name, s.num_match_confidence,
                  s.enum_match_method, s.enum_source_age_category, s.txt_entered_for
             FROM tbl_result s WHERE s.id_tournament = p_tournament_id)
     AND (SELECT count(*) FROM tbl_match_candidate m
            JOIN tbl_result s ON s.id_result = m.id_result
           WHERE s.id_tournament = p_tournament_id)
         = (SELECT count(*) FROM c)
     AND NOT EXISTS (
           SELECT c.id_fencer, c.txt_scraped_name, c.num_candidate_confidence, c.enum_status FROM c
           EXCEPT ALL
           SELECT m.id_fencer, m.txt_scraped_name, m.num_confidence, m.enum_status
             FROM tbl_match_candidate m
             JOIN tbl_result s ON s.id_result = m.id_result
            WHERE s.id_tournament = p_tournament_id)
    INTO v_same
    FROM tbl_tournament t
   WHERE t.id_tournament = p_tournament_id;

  v_same := COALESCE(v_same, FALSE);
  IF NOT v_same THEN

  DELETE FROM tbl_match_candidate
  WHERE id_result IN (
    SELECT id_result FROM tbl_result WHERE id_tournament = p_tournament_id
  );

  DELETE FROM tbl_result WHERE id_tournament = p_tournament_id;

  UPDATE tbl_tournament
  SET int_participant_count = v_count,
      txt_joined_order      = p_joined_order,
      enum_import_status    = 'IMPORTED',
      ts_updated            = NOW()
  WHERE id_tournament = p_tournament_id;

  FOR v_row IN SELECT jsonb_array_elements(p_results)
  LOOP
    v_fencer_id := (v_row ->> 'id_fencer')::INT;
    IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = v_fencer_id) THEN
      RAISE EXCEPTION 'Fencer % does not exist', v_fencer_id;
    END IF;

    -- NEW: direct enum_match_method from payload (preserves NULL).
    -- When the key is present in the payload object, trust it verbatim —
    -- even if the value is JSON null or empty string (both map to NULL).
    -- When the key is absent, fall back to legacy enum_match_status with
    -- the historical default of AUTO_MATCH.
    IF v_row ? 'enum_match_method' THEN
      v_method_text := v_row ->> 'enum_match_method';
      IF v_method_text IS NULL OR v_method_text = '' THEN
        v_method := NULL;
      ELSE
        v_method := v_method_text::enum_match_method;
      END IF;
    ELSE
      v_legacy_status := COALESCE(v_row ->> 'enum_match_status', 'AUTO_MATCHED');
      v_method := CASE v_legacy_status
        WHEN 'AUTO_MATCHED' THEN 'AUTO_MATCH'::enum_match_method
        WHEN 'APPROVED'     THEN 'USER_CONFIRMED'::enum_match_method
        WHEN 'NEW_FENCER'   THEN 'AUTO_CREATED'::enum_match_method
        ELSE 'AUTO_MATCH'::enum_match_method
      END;
    END IF;

    -- For the legacy tbl_match_candidate row, derive a status from the
    -- (possibly NULL) method. Match-candidate enum has no NULL value, so
    -- a NULL method maps to AUTO_MATCHED (workflow-state best guess) —
    -- this preserves prior behavior for that table since it's slated for
    -- removal in Phase 6.
    v_legacy_status := COALESCE(v_row ->> 'enum_match_status',
      CASE v_method::TEXT
        WHEN 'AUTO_MATCH'      THEN 'AUTO_MATCHED'
        WHEN 'USER_CONFIRMED'  THEN 'APPROVED'
        WHEN 'AUTO_CREATED'    THEN 'NEW_FENCER'
        ELSE 'AUTO_MATCHED'
      END);

    v_source_vcat := CASE
      WHEN v_row ? 'enum_source_age_category' AND NULLIF(v_row ->> 'enum_source_age_category', '') IS NOT NULL
        THEN (v_row ->> 'enum_source_age_category')::enum_age_category
      ELSE NULL
    END;

    INSERT INTO tbl_result (
      id_fencer, id_tournament, int_place,
      txt_scraped_name, num_match_confidence, enum_match_method,
      enum_source_age_category, txt_entered_for
    )
    VALUES (
      v_fencer_id,
      p_tournament_id,
      (v_row ->> 'int_place')::INT,
      v_row ->> 'txt_scraped_name',
      -- An explicit null is kept (a recompute writing back a stored NULL);
      -- only an absent key means a fresh match at 100.
      CASE WHEN v_row ? 'num_confidence'
           THEN (v_row ->> 'num_confidence')::NUMERIC(5,2)
           ELSE 100 END,
      v_method,
      v_source_vcat,
      -- ADR-106 §3: the federation the source printed (EVF sync, Admin
      -- scrape), or the stored value a recompute writes back.
      NULLIF(v_row ->> 'txt_entered_for', '')
    )
    RETURNING id_result INTO v_result_id;

    -- A candidate needs a scraped name. A row stored without one (an early
    -- EVF import) never had a candidate, and a recompute keeps it that way.
    IF v_row ->> 'txt_scraped_name' IS NOT NULL THEN
      INSERT INTO tbl_match_candidate (
        id_result, id_fencer,
        txt_scraped_name, num_confidence, enum_status
      ) VALUES (
        v_result_id,
        v_fencer_id,
        v_row ->> 'txt_scraped_name',
        COALESCE((v_row ->> 'num_confidence')::NUMERIC, 100),
        v_legacy_status::enum_match_status
      );
    END IF;
  END LOOP;

  END IF;

  -- Also for equal results: the scoring rules of the season can have changed.
  -- The score writer writes only a value that is different (D4).
  PERFORM fn_calc_tournament_scores(p_tournament_id);

  UPDATE tbl_event
  SET enum_status = 'IN_PROGRESS', ts_updated = NOW()
  WHERE id_event = v_event_id
    AND enum_status = 'PLANNED';

  RETURN jsonb_build_object(
    'tournament_id',     p_tournament_id,
    'results_count',     jsonb_array_length(p_results),
    'participant_count', v_count,
    'status',            'IMPORTED',
    'results_unchanged', v_same
  );
END;
$function$;

-- -----------------------------------------------------------------------------
-- D4: fn_calc_tournament_scores (ADR-102: no formula changes; equal values are not written)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_calc_tournament_scores(p_tournament_id integer)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  p          RECORD;
  v_season   INT;
  v_revision INT;
  v_module   TEXT;
  v_order    TEXT;
  v_category TEXT;
  v_code     TEXT;
  v_bad      INT;
BEGIN
  SELECT * INTO p FROM fn_resolve_scoring_params(p_tournament_id);

  SELECT e.id_season, t.txt_joined_order, t.enum_age_category::TEXT, t.txt_code
    INTO v_season, v_order, v_category, v_code
    FROM tbl_tournament t JOIN tbl_event e ON e.id_event = t.id_event
   WHERE t.id_tournament = p_tournament_id;

  SELECT se.txt_joined_bracket_module INTO v_module
    FROM tbl_scoring_engine se WHERE se.txt_code = p.engine_code;

  -- The refusals come before the revision, which locks the season.
  IF v_module = 'JOINED_BRACKET_CATEGORY_PLACE' THEN
    IF v_order IS NULL THEN
      RAISE EXCEPTION
        'Tournament % (%) is scored by % and has no category order (txt_joined_order): ingest the whole listing so every category tournament stores it',
        p_tournament_id, v_code, p.engine_code;
    END IF;

    SELECT min(r.int_place) INTO v_bad
      FROM tbl_result r
     WHERE r.id_tournament = p_tournament_id
       AND 'V' || substr(v_order, r.int_place, 1) IS DISTINCT FROM v_category;
    IF v_bad IS NOT NULL THEN
      RAISE EXCEPTION
        'Tournament % (%): in the category order %, place % carries category V%, not %',
        p_tournament_id, v_code, v_order, v_bad, NULLIF(substr(v_order, v_bad, 1), ''), v_category;
    END IF;
  END IF;

  v_revision := fn_ensure_active_scoring_revision(v_season);

  IF v_module = 'JOINED_BRACKET_CATEGORY_PLACE' THEN
    -- The whole bracket is scored from the order; only this tournament's rows
    -- are written, so scoring never reads a sibling's rows.
    UPDATE tbl_result r
       SET num_place_pts       = v.num_place_pts,
           num_de_bonus        = v.num_de_bonus,
           num_podium_bonus    = v.num_podium_bonus,
           num_joined_premium  = v.num_joined_premium,
           num_cap_reduction   = v.num_cap_reduction,
           int_category_steps  = v.int_category_steps,
           enum_score_method   = v.enum_score_method,
           num_final_score     = v.num_final_score,
           ts_points_calc      = NOW(),
           id_scoring_revision = v_revision
      FROM (
        SELECT b.int_place,
               COALESCE(ROUND(b.num_place_pts, 2),      -1) AS num_place_pts,
               COALESCE(ROUND(b.num_de_bonus, 2),       -1) AS num_de_bonus,
               COALESCE(ROUND(b.num_podium_bonus, 2),   -1) AS num_podium_bonus,
               COALESCE(ROUND(b.num_joined_premium, 2), -1) AS num_joined_premium,
               COALESCE(ROUND(b.num_cap_reduction, 2),  -1) AS num_cap_reduction,
               COALESCE(b.int_category_steps,           -1) AS int_category_steps,
               b.enum_score_method,
               -- The coefficient multiplies the capped value; rounded ONCE.
               ROUND(b.num_capped * p.multiplier, 2) AS num_final_score
          FROM fn_score_joined_bracket(p.engine_code, v_order, p.mp_value, p.de_round,
                                       p.podium_gold, p.podium_silver, p.podium_bronze) b
      ) v
     WHERE r.id_tournament = p_tournament_id
       AND r.int_place = v.int_place
       -- D4 (plan 2026-12-08): write only a value that is different.
       AND (r.num_place_pts, r.num_de_bonus, r.num_podium_bonus, r.num_joined_premium,
            r.num_cap_reduction, r.int_category_steps, r.enum_score_method,
            r.num_final_score, r.id_scoring_revision)
           IS DISTINCT FROM
           (v.num_place_pts, v.num_de_bonus, v.num_podium_bonus, v.num_joined_premium,
            v.num_cap_reduction, v.int_category_steps, v.enum_score_method,
            v.num_final_score, v_revision);
  ELSE
    UPDATE tbl_result r
       SET num_place_pts      = v.num_place_pts,
           num_de_bonus       = v.num_de_bonus,
           num_podium_bonus   = v.num_podium_bonus,
           num_joined_premium = -1,
           num_cap_reduction  = -1,
           int_category_steps = -1,
           enum_score_method  = v.enum_score_method,
           num_final_score    = v.num_final_score,
           ts_points_calc      = NOW(),
           id_scoring_revision = v_revision
      FROM (
        SELECT c.id_result,
               COALESCE(ROUND(c.num_place_pts, 2),    -1) AS num_place_pts,
               COALESCE(ROUND(c.num_de_bonus, 2),     -1) AS num_de_bonus,
               COALESCE(ROUND(c.num_podium_bonus, 2), -1) AS num_podium_bonus,
               c.enum_score_method,
               -- Rounded ONCE, from the raw terms. An unused component is NULL in
               -- the breakdown and adds nothing; -1 is never summed.
               ROUND(
                 (COALESCE(c.num_place_pts, 0) + COALESCE(c.num_de_bonus, 0)
                  + COALESCE(c.num_podium_bonus, 0))
                 * p.multiplier, 2) AS num_final_score
          FROM (
            SELECT r2.id_result, (x.comp).*
              FROM tbl_result r2
              CROSS JOIN LATERAL (
                SELECT fn_score_by_engine(
                         p.engine_code, p.n, r2.int_place, 0, FALSE,
                         p.mp_value, p.de_round,
                         p.podium_gold, p.podium_silver, p.podium_bronze) AS comp
              ) x
             WHERE r2.id_tournament = p_tournament_id
          ) c
      ) v
     WHERE r.id_result = v.id_result
       -- D4 (plan 2026-12-08): write only a value that is different.
       AND (r.num_place_pts, r.num_de_bonus, r.num_podium_bonus, r.num_joined_premium,
            r.num_cap_reduction, r.int_category_steps, r.enum_score_method,
            r.num_final_score, r.id_scoring_revision)
           IS DISTINCT FROM
           (v.num_place_pts, v.num_de_bonus, v.num_podium_bonus, -1::NUMERIC,
            -1::NUMERIC, -1, v.enum_score_method, v.num_final_score, v_revision);
  END IF;

  UPDATE tbl_tournament
     SET enum_import_status = 'SCORED',
         ts_updated = NOW()
   WHERE id_tournament = p_tournament_id
     AND enum_import_status IS DISTINCT FROM 'SCORED';
END;
$function$;

-- -----------------------------------------------------------------------------
-- D10: fn_ingest_evf_calendar(jsonb, integer, integer)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_ingest_evf_calendar(p_events jsonb, p_id_season integer, p_season_event_count integer)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE
  v_evt JSONB;
  v_target_id INT;
  v_occupant_id INT;
  v_calendar_id BIGINT;
  v_slug TEXT;
  v_desired_code TEXT;
  v_event_name TEXT;
  v_series_key TEXT;
  v_prior_id INT;
  v_match_count INT;
  v_prior_map JSONB := '{}'::JSONB;
  v_result JSONB;
  v_kind TEXT;
BEGIN
  LOCK TABLE tbl_event IN SHARE ROW EXCLUSIVE MODE;

  -- Resolve every target and geographic prior link from the untouched
  -- current-season skeleton. Store the mapping in function-local JSONB so the
  -- link can be released before v1 performs any in-loop prior assignment.
  FOR v_evt IN SELECT value FROM jsonb_array_elements(p_events)
  LOOP
    v_calendar_id := NULLIF(v_evt ->> 'evf_calendar_id', '')::BIGINT;
    v_slug := NULLIF(v_evt ->> 'evf_slug', '');
    v_desired_code := NULLIF(v_evt ->> 'desired_code', '');
    v_event_name := COALESCE(v_evt ->> 'name', '');
    v_target_id := NULLIF(v_evt ->> 'existing_id_event', '')::INT;

    IF v_target_id IS NULL AND v_calendar_id IS NOT NULL THEN
      SELECT id_event INTO v_target_id FROM tbl_event
       WHERE id_season = p_id_season
         AND id_evf_calendar_event = v_calendar_id;
    END IF;
    IF v_target_id IS NULL AND v_slug IS NOT NULL THEN
      SELECT id_event INTO v_target_id FROM tbl_event
       WHERE id_season = p_id_season
         AND txt_evf_slug = v_slug;
    END IF;

    v_prior_id := NULL;
    IF v_calendar_id = 3438 THEN
      -- Approved series exception: Athens continues the latest Chania event.
      SELECT e.id_event INTO v_prior_id
        FROM tbl_event e
        JOIN tbl_season s ON s.id_season = e.id_season
       WHERE e.id_season <> p_id_season
         AND (e.txt_name ILIKE '%Chania%' OR e.txt_location ILIKE '%Chania%')
       ORDER BY s.dt_end DESC, e.id_event DESC
       LIMIT 1;
      IF v_prior_id IS NULL THEN
        RAISE EXCEPTION 'fn_ingest_evf_calendar: Athens requires a prior Chania event';
      END IF;
    ELSIF fn_classify_evf_event(
            v_event_name, COALESCE((v_evt ->> 'is_team')::BOOLEAN, FALSE)
          ) IN ('IMEW', 'DMEW') THEN
      -- A European Championship continues the latest earlier edition of its
      -- own kind: IMEW the previous IMEW two seasons back, DMEW the previous
      -- DMEW (ADR-021). The series key cannot express that -- it carries the
      -- year, so "europeanchampionships2027" never meets its predecessor. A
      -- link already on the target is kept, never overwritten.
      v_kind := fn_classify_evf_event(
        v_event_name, COALESCE((v_evt ->> 'is_team')::BOOLEAN, FALSE)
      );
      IF v_target_id IS NOT NULL THEN
        SELECT id_prior_event INTO v_prior_id FROM tbl_event WHERE id_event = v_target_id;
      END IF;
      IF v_prior_id IS NULL THEN
        SELECT e.id_event INTO v_prior_id
          FROM tbl_event e
          JOIN tbl_season s ON s.id_season = e.id_season
         WHERE e.txt_code LIKE v_kind || '-%'
           AND s.dt_end < (SELECT dt_start FROM tbl_season WHERE id_season = p_id_season)
         ORDER BY s.dt_end DESC, e.id_event DESC
         LIMIT 1;
      END IF;
    ELSE
      v_series_key := fn_evf_series_key(v_event_name);
      IF v_series_key <> '' THEN
        -- A repeated scrape may already have moved the correct link onto the
        -- durable target. Preserve it without requiring a remaining carrier.
        IF v_target_id IS NOT NULL THEN
          SELECT current_event.id_prior_event INTO v_prior_id
            FROM tbl_event current_event
            JOIN tbl_event prior ON prior.id_event = current_event.id_prior_event
           WHERE current_event.id_event = v_target_id
             AND fn_evf_series_key(prior.txt_name) = v_series_key;
        END IF;

        IF v_prior_id IS NULL THEN
          SELECT COUNT(*)::INT, MAX(carrier.id_prior_event)
            INTO v_match_count, v_prior_id
            FROM tbl_event carrier
            JOIN tbl_event prior ON prior.id_event = carrier.id_prior_event
           WHERE carrier.id_season = p_id_season
             AND carrier.id_event IS DISTINCT FROM v_target_id
             AND carrier.id_evf_calendar_event IS NULL
             AND carrier.dt_start IS NULL
             AND fn_evf_series_key(prior.txt_name) = v_series_key
             AND NOT EXISTS (
               SELECT 1 FROM tbl_tournament t
               JOIN tbl_result r USING (id_tournament)
               WHERE t.id_event = carrier.id_event
             );
          IF v_match_count > 1 THEN
            RAISE EXCEPTION
              'fn_ingest_evf_calendar: ambiguous prior series % for calendar id %',
              v_series_key, v_calendar_id;
          END IF;
        END IF;
      END IF;
    END IF;

    IF v_prior_id IS NOT NULL THEN
      v_prior_map := v_prior_map ||
        jsonb_build_object(v_calendar_id::TEXT, v_prior_id);

      -- Release only safe inherited carriers. A scored or stamped holder is an
      -- error state and remains protected by idx_event_prior_unique.
      UPDATE tbl_event carrier
         SET id_prior_event = NULL
       WHERE carrier.id_season = p_id_season
         AND carrier.id_event IS DISTINCT FROM v_target_id
         AND carrier.id_prior_event = v_prior_id
         AND carrier.id_evf_calendar_event IS NULL
         AND carrier.dt_start IS NULL
         AND NOT EXISTS (
           SELECT 1 FROM tbl_tournament t
           JOIN tbl_result r USING (id_tournament)
           WHERE t.id_event = carrier.id_event
         );
    END IF;

    -- A chronological slot is never evidence of geographic continuity. Clear
    -- a safe unstamped occupant even when the real EVF target is genuinely new;
    -- v1 may reuse that row, but it must not inherit the numeric slot's link.
    IF v_desired_code IS NOT NULL THEN
      SELECT id_event INTO v_occupant_id FROM tbl_event
       WHERE id_season = p_id_season
         AND txt_code = v_desired_code
         AND id_event IS DISTINCT FROM v_target_id
         AND id_evf_calendar_event IS NULL
         AND NOT EXISTS (
           SELECT 1 FROM tbl_tournament t
           JOIN tbl_result r USING (id_tournament)
           WHERE t.id_event = tbl_event.id_event
         );
      IF v_occupant_id IS NOT NULL THEN
        UPDATE tbl_event SET id_prior_event = NULL
         WHERE id_event = v_occupant_id;
      END IF;
    END IF;
  END LOOP;

  v_result := fn_ingest_evf_calendar_identity_v1(
    p_events, p_id_season, p_season_event_count
  );

  -- Durable public-calendar identity resolves the final target after every
  -- quarantine/reuse/renumber operation. Assign exactly the saved geographic
  -- link, or NULL for a genuinely new series.
  FOR v_evt IN SELECT value FROM jsonb_array_elements(p_events)
  LOOP
    v_calendar_id := NULLIF(v_evt ->> 'evf_calendar_id', '')::BIGINT;
    SELECT id_event INTO v_target_id FROM tbl_event
     WHERE id_season = p_id_season
       AND id_evf_calendar_event = v_calendar_id;
    IF v_target_id IS NULL THEN
      RAISE EXCEPTION
        'fn_ingest_evf_calendar: calendar identity % missing after delegate',
        v_calendar_id;
    END IF;

    v_prior_id := NULLIF(v_prior_map ->> v_calendar_id::TEXT, '')::INT;
    -- D10 (plan 2026-12-08): write the link only when it is different.
    UPDATE tbl_event
       SET id_prior_event = v_prior_id
     WHERE id_event = v_target_id
       AND id_season = p_id_season
       AND id_prior_event IS DISTINCT FROM v_prior_id;
  END LOOP;

  RETURN v_result;
END;
$function$;
