-- =============================================================================
-- A fencer stops waiting when a refresh aligned the database with PROD after
-- his run (ADR-129 release 3, R9; fix plan
-- doc/plans/fencer-waits-false-mark-fix-plan-2026-12-15.html, signed 16 Dec 2026).
-- =============================================================================
-- A run before the promote record existed (October 2026) has no
-- jsonb_promote. Its new fencers are on PROD, but the rule of
-- 20261217000001 marked them as waiting. A real alignment
-- (fn_align_fencers_to) writes the audit row ALIGN_TO_PROD only when each
-- fencer of the database has a pair on PROD: a fencer on this database only
-- stops the refresh before it writes, and a dry run rolls back. ADR-125 never
-- moves this row out of tbl_audit_log. Thus an ALIGN_TO_PROD row newer than the
-- end of the run proves that PROD has the fencers of the run.
--
-- Tests: supabase/tests/161_new_fencer_waits.sql (NFW.17 to NFW.19).
-- =============================================================================

CREATE OR REPLACE FUNCTION fn_fencers_made_by_ingest()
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
           r.ts_finished, (r.ts_finished AT TIME ZONE 'UTC')::DATE AS dt_made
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
         -- run of the event, by a send with the state WRITTEN, or by an
         -- alignment with PROD after his run ended.
         NOT EXISTS (SELECT 1 FROM tbl_ingest_run p
                      WHERE p.txt_event_code = m.txt_event_code
                        AND p.txt_environment = m.txt_environment
                        AND p.id_ingest_run >= m.id_ingest_run
                        AND p.jsonb_promote ->> 'outcome' IN ('applied', 'skipped'))
         AND NOT EXISTS (SELECT 1 FROM tbl_fencer_send s
                          WHERE s.id_fencer = m.id_fencer AND s.txt_state = 'WRITTEN')
         AND NOT EXISTS (SELECT 1 FROM tbl_audit_log a
                          WHERE a.txt_action = 'ALIGN_TO_PROD'
                            AND a.txt_table_name = 'tbl_fencer'
                            AND a.ts_created > m.ts_finished),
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
  'whether he waits for PROD (no promote of the event applied since, no send WRITTEN, and no alignment with PROD '
  'after the run), and his results in that event (ADR-129 releases 2 and 3). The run records are on CERT and LOCAL '
  'only, so PROD gives no row.';

REVOKE ALL ON FUNCTION fn_fencers_made_by_ingest() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fn_fencers_made_by_ingest() TO authenticated, service_role;
