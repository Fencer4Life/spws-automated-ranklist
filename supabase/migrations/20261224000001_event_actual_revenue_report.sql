-- =============================================================================
-- FR-197 — the actual revenue report of an event, „Przychód rzeczywisty”
-- =============================================================================
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 3 (rev 2, signed 2026-12-19) and rev 4 (signed 2026-12-19).
--
-- fn_event_actual_revenue_report(event, key)
--   The twin of fn_event_revenue_report (FR-176). It checks the live key of
--   the event in the same way: NULL for any other key. Then it counts the fees
--   from the participation list of FR-196 (tbl_event_participant), not from the
--   entries. A fencer is one key of the list (the folded name and the country).
--   A counted pair is a pair with a place, DNF or DNQ. A fencer pays
--   fn_registration_fee for the number of counted pairs. The answer also has:
--     refunds    each entry with a weapon that has no counted pair and no
--                EXCLUDED pair: the declared fee, the fee of the kept weapons,
--                the difference. An excluded weapon is not refunded.
--     no_entry   each fencer with a counted pair whose folded name no entry has.
--     excluded   each pair with the mark EXCLUDED: no amount.
--     scratched  each pair with the Fencing Time status Scratched, and whether
--                the pair is counted (rev 4): no amount.
--   A name of an entry ("SURNAME First") and a name of a pair are one person
--   when fn_fold_name gives the same text. Never a birth year, club, e-mail
--   hash, edit token or fencer id.
--
-- fn_entry_participation_marks(event)
--   For a signed-in administrator: each entry and weapon of the event, with
--   took_part = TRUE when the list has a pair of the same folded name and
--   weapon that is not DNS. NULL for an event with no list (idea O4).
--
-- pgTAP: supabase/tests/166_event_actual_revenue_report.sql (ACTREV.01–14, 27);
-- supabase/tests/52_security_posture.sql (the allowlist, ACTREV.13).
-- =============================================================================

SET lock_timeout = '2s';

CREATE OR REPLACE FUNCTION fn_event_actual_revenue_report(p_id_event INT, p_token UUID)
RETURNS JSONB LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
DECLARE v JSONB;
BEGIN
  IF p_token IS NULL OR NOT EXISTS (
       SELECT 1 FROM tbl_event_report_token t
        WHERE t.uuid_token = p_token AND t.id_event = p_id_event AND t.ts_revoked IS NULL) THEN
    RETURN NULL;
  END IF;

  WITH pr AS (
    SELECT p.*, fn_fold_name(p.txt_name) AS fold
      FROM tbl_event_participant p WHERE p.id_event = p_id_event
  ), ent AS (
    SELECT r.id_registration, r.txt_surname || ' ' || r.txt_first_name AS name,
           fn_fold_name(r.txt_surname || ' ' || r.txt_first_name) AS fold, r.arr_weapons
      FROM tbl_registration r WHERE r.id_event = p_id_event
  ), fen AS (
    SELECT pr.txt_key, min(pr.txt_name) AS name, min(pr.txt_country) AS country, min(pr.fold) AS fold,
           (array_agg(pr.enum_gender::TEXT ORDER BY pr.enum_weapon) FILTER (WHERE pr.enum_gender IS NOT NULL))[1] AS gender,
           (array_agg(pr.enum_age_category::TEXT ORDER BY pr.enum_weapon) FILTER (WHERE pr.enum_age_category IS NOT NULL))[1] AS category,
           jsonb_agg(pr.enum_weapon ORDER BY pr.enum_weapon) AS weapons,
           jsonb_object_agg(pr.enum_weapon::TEXT, pr.txt_mark) AS marks,
           count(*)::INT AS n
      FROM pr WHERE pr.bool_counted GROUP BY pr.txt_key
  ), kept AS (
    SELECT ent.id_registration, ent.name, ent.arr_weapons,
           ARRAY(SELECT w FROM unnest(ent.arr_weapons) w
                  WHERE NOT EXISTS (SELECT 1 FROM pr WHERE pr.fold = ent.fold AND pr.enum_weapon = w
                                       AND (pr.bool_counted OR pr.txt_mark = 'EXCLUDED'))
                  ORDER BY w) AS missing
      FROM ent
  )
  SELECT jsonb_build_object(
    'ts_generated', now(),
    'currency', COALESCE(NULLIF(btrim(e.txt_entry_fee_currency), ''), 'PLN'),
    'fees', jsonb_build_object(
      '1', fn_registration_fee(1, e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w),
      '2', fn_registration_fee(2, e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w),
      '3', fn_registration_fee(3, e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w),
      'fallback_2', e.num_entry_fee_2w IS NULL, 'fallback_3', e.num_entry_fee_3w IS NULL),
    'has_list', EXISTS (SELECT 1 FROM pr),
    'ts_list', (SELECT max(pr.ts_written) FROM pr),
    'event_status', e.enum_status,
    'fencers', COALESCE((
      SELECT jsonb_agg(jsonb_build_object(
               'name', fen.name, 'country', fen.country, 'gender', fen.gender, 'category', fen.category,
               'weapons', fen.weapons, 'marks', fen.marks,
               'num_fee', fn_registration_fee(fen.n, e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w))
             ORDER BY fen.name, fen.country)
        FROM fen), '[]'::JSONB),
    'refunds', COALESCE((
      SELECT jsonb_agg(jsonb_build_object(
               'name', k.name, 'weapons', to_jsonb(k.missing),
               'num_declared', fn_registration_fee(cardinality(k.arr_weapons), e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w),
               'num_counted', COALESCE(fn_registration_fee(cardinality(k.arr_weapons) - cardinality(k.missing),
                                                           e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w), 0),
               'num_refund', fn_registration_fee(cardinality(k.arr_weapons), e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w)
                             - COALESCE(fn_registration_fee(cardinality(k.arr_weapons) - cardinality(k.missing),
                                                            e.num_entry_fee, e.num_entry_fee_2w, e.num_entry_fee_3w), 0))
             ORDER BY k.name, k.id_registration)
        FROM kept k WHERE cardinality(k.missing) > 0), '[]'::JSONB),
    'no_entry', COALESCE((
      SELECT jsonb_agg(jsonb_build_object('name', fen.name, 'country', fen.country, 'weapons', fen.weapons)
             ORDER BY fen.name, fen.country)
        FROM fen WHERE NOT EXISTS (SELECT 1 FROM ent WHERE ent.fold = fen.fold)), '[]'::JSONB),
    'excluded', COALESCE((
      SELECT jsonb_agg(jsonb_build_object('name', pr.txt_name, 'country', pr.txt_country, 'weapon', pr.enum_weapon)
             ORDER BY pr.txt_name, pr.enum_weapon)
        FROM pr WHERE pr.txt_mark = 'EXCLUDED'), '[]'::JSONB),
    'scratched', COALESCE((
      SELECT jsonb_agg(jsonb_build_object('name', pr.txt_name, 'country', pr.txt_country,
                                          'weapon', pr.enum_weapon, 'took_part', pr.bool_counted)
             ORDER BY pr.txt_name, pr.enum_weapon)
        FROM pr WHERE pr.txt_ftl_status = 'Scratched'), '[]'::JSONB))
    INTO v
    FROM tbl_event e
   WHERE e.id_event = p_id_event;
  RETURN v;
END; $$;
REVOKE ALL ON FUNCTION fn_event_actual_revenue_report(INT, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_event_actual_revenue_report(INT, UUID) TO anon, authenticated, service_role;
COMMENT ON FUNCTION fn_event_actual_revenue_report(INT, UUID) IS
  'FR-197: the actual revenue report for the holder of the live key of the event: the fees, one object for each fencer of the participation list with a counted pair (a place, DNF or DNQ) and the fee of that tier, and four lists: refunds (an entry weapon with no counted or excluded pair), no_entry, excluded and scratched (rev 4). has_list is false for an event with no list. NULL for any other key. Never a birth year, club, e-mail hash, edit token or fencer id. STABLE; writes nothing.';

CREATE OR REPLACE FUNCTION fn_entry_participation_marks(p_id_event INT)
RETURNS JSONB LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
BEGIN
  IF auth.role() IS DISTINCT FROM 'authenticated' AND auth.role() IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'PARTICIPATION_MARKS_ADMIN_ONLY' USING ERRCODE = '42501';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tbl_event_participant p WHERE p.id_event = p_id_event) THEN
    RETURN NULL;
  END IF;
  RETURN COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
             'id_registration', r.id_registration, 'weapon', w,
             'took_part', EXISTS (
               SELECT 1 FROM tbl_event_participant p
                WHERE p.id_event = p_id_event AND p.enum_weapon = w
                  AND p.txt_mark IS DISTINCT FROM 'DNS'
                  AND fn_fold_name(p.txt_name) = fn_fold_name(r.txt_surname || ' ' || r.txt_first_name)))
           ORDER BY r.id_registration, w)
      FROM tbl_registration r, unnest(r.arr_weapons) w
     WHERE r.id_event = p_id_event), '[]'::JSONB);
END; $$;
REVOKE ALL ON FUNCTION fn_entry_participation_marks(INT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fn_entry_participation_marks(INT) TO authenticated, service_role;
COMMENT ON FUNCTION fn_entry_participation_marks(INT) IS
  'FR-197 (idea O4): for a signed-in administrator, each entry and weapon of the event with took_part, TRUE when the participation list has a pair of the same folded name and weapon that is not DNS. NULL for an event with no list. Not visitor-callable.';
