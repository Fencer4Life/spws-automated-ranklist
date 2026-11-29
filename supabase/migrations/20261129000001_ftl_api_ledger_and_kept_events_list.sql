-- =============================================================================
-- The count of the FTL_API reader, and the kept Tournament Events List
-- =============================================================================
-- Fencing Time's Final Results API replaces the pages of FencingTimeLive
-- (plan doc/plans/ftl-results-api-reader-2026-11-27.html, rev 8, step 12;
-- rev 9, step 15).
--
-- 1. The count. Each request of the FTL_API reader is drawn from the row of its
--    Warsaw day in the ledger of ADR-120 §1, in its own column, before it is
--    sent. The code names the cap: 1200 requests a day (Q5 A). The old reader
--    keeps its column and its cap of 120.
--
-- 2. The kept list. The API document asks for a minimum of 15 minutes between
--    two requests for the Tournament Events List of one event. The reader never
--    waits (Q2 B): it keeps the last list of each event with the time of CERT,
--    and CERT gives that list again while it is younger than the age that the
--    caller names (Q17 A, the user, 29 Nov 2026: "A, keep it"). One row for
--    each event; a newer list replaces the older one.
--
-- Master data only: the counts, and six fields of each entry of a list (no
-- fencer, no credential). CERT only (Q11 B): every run, CI and LOCAL, reads
-- CERT through the Management API, and the PROD seed export names its tables
-- one by one and never these.
--
-- 3. The events that hold one of the result links of an event (Q14 A).
--
-- 4 to 6. A weapon that the event does not have (rev 9, 03.11, Q18 B): the
--    plan operation set_event_weapons writes the weapons and the code of the
--    event together, on CERT by the ingest and on PROD by promote. The records
--    of the event follow its code (Q22 A).
--
-- 7. The event mirror gives a renamed event's tournaments the new code (Q22 A).
--
-- Tests: supabase/tests/142_ftl_api_ledger_and_kept_list.sql (FTL.APILEDGER),
-- supabase/tests/143_event_weapons_from_results.sql (EVENT.WEAPONS),
-- supabase/tests/144_mirror_renamed_event.sql (MIRROR.RENAME),
-- python/tests/test_ftl_api_ledger_and_kept_list.py (FTLAPI.CAP, FTLAPI.KEPT).
-- =============================================================================

SET lock_timeout = '2s';

-- ---------------------------------------------------------------------------
-- 1. The count of the FTL_API reader. The two functions are PL/pgSQL, so they
--    are created before the column that they name; the column is the last
--    statement of this file.
-- ---------------------------------------------------------------------------

-- Draws requests of the FTL_API reader (up to the cap) for a day.
CREATE OR REPLACE FUNCTION fn_ftl_api_ledger_take(
  p_day          DATE,
  p_requests     INTEGER,
  p_cap_requests INTEGER)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_used      INTEGER;
  v_requests  INTEGER;
BEGIN
  IF p_day IS NULL
     OR p_requests IS NULL OR p_requests < 0
     OR p_cap_requests IS NULL OR p_cap_requests < 0 THEN
    RAISE EXCEPTION 'FTL_LEDGER: a draw takes no negative or missing amounts, and names its cap';
  END IF;

  -- The same lock as the old reader: two runs drawing at once are counted in order.
  PERFORM pg_advisory_xact_lock(hashtext('fn_ftl_ledger'));

  INSERT INTO tbl_ftl_read_ledger (dt_day) VALUES (p_day) ON CONFLICT (dt_day) DO NOTHING;
  SELECT int_api_requests INTO v_used FROM tbl_ftl_read_ledger WHERE dt_day = p_day;

  v_requests := LEAST(p_requests, GREATEST(p_cap_requests - v_used, 0));

  UPDATE tbl_ftl_read_ledger
     SET int_api_requests = int_api_requests + v_requests,
         ts_updated_at = now()
   WHERE dt_day = p_day
  RETURNING int_api_requests INTO v_used;

  DELETE FROM tbl_ftl_read_ledger WHERE dt_day < current_date - 90;

  RETURN jsonb_build_object(
    'requests', v_requests,
    'used_requests', v_used,
    'cap_requests', p_cap_requests);
END;
$$;

COMMENT ON FUNCTION fn_ftl_api_ledger_take(DATE, INTEGER, INTEGER) IS
  'Draw requests of the FTL_API reader (granted up to the cap) for a Warsaw day; returns what was granted and the day''s count of the API.';

REVOKE ALL ON FUNCTION fn_ftl_api_ledger_take(DATE, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ftl_api_ledger_take(DATE, INTEGER, INTEGER) TO service_role;

-- Gives back requests of the FTL_API reader that a run drew and did not use.
CREATE OR REPLACE FUNCTION fn_ftl_api_ledger_give_back(
  p_day      DATE,
  p_requests INTEGER)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_used INTEGER;
BEGIN
  IF p_day IS NULL OR p_requests IS NULL OR p_requests < 0 THEN
    RAISE EXCEPTION 'FTL_LEDGER: a give-back takes no negative or missing amount';
  END IF;

  PERFORM pg_advisory_xact_lock(hashtext('fn_ftl_ledger'));

  UPDATE tbl_ftl_read_ledger
     SET int_api_requests = GREATEST(int_api_requests - p_requests, 0),
         ts_updated_at = now()
   WHERE dt_day = p_day
  RETURNING int_api_requests INTO v_used;

  RETURN jsonb_build_object('used_requests', COALESCE(v_used, 0));
END;
$$;

COMMENT ON FUNCTION fn_ftl_api_ledger_give_back(DATE, INTEGER) IS
  'Give back requests of the FTL_API reader that a run drew and did not use; never below zero.';

REVOKE ALL ON FUNCTION fn_ftl_api_ledger_give_back(DATE, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ftl_api_ledger_give_back(DATE, INTEGER) TO service_role;

-- ---------------------------------------------------------------------------
-- 2. The kept Tournament Events List.
-- ---------------------------------------------------------------------------

-- The last Tournament Events List of each event, with the time of CERT.
CREATE TABLE IF NOT EXISTS tbl_ftl_events_list (
  txt_tournament_id  TEXT PRIMARY KEY
    CONSTRAINT ck_ftl_events_list_id CHECK (txt_tournament_id ~ '^[0-9A-F]{32}$'),
  jsonb_entries      JSONB NOT NULL
    CONSTRAINT ck_ftl_events_list_entries CHECK (jsonb_typeof(jsonb_entries) = 'array'),
  ts_read_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE tbl_ftl_events_list IS
  'The last Tournament Events List of each event from Fencing Time''s Final Results API, with the time of CERT; given again while younger than 15 minutes (the API document). Master data only; CERT only.';

ALTER TABLE tbl_ftl_events_list ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_ftl_events_list FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON tbl_ftl_events_list TO service_role;

-- The kept list of one event while it is younger than the age, or NULL.
CREATE OR REPLACE FUNCTION fn_ftl_events_list_get(
  p_tournament_id   TEXT,
  p_max_age_seconds INTEGER)
RETURNS JSONB
LANGUAGE plpgsql STABLE
SET search_path = public
AS $$
DECLARE
  v_entries JSONB;
BEGIN
  IF p_tournament_id IS NULL OR p_max_age_seconds IS NULL OR p_max_age_seconds < 0 THEN
    RAISE EXCEPTION 'FTL_EVENTS_LIST: a read names the ID of the event and an age of zero or more seconds';
  END IF;

  SELECT jsonb_entries INTO v_entries
    FROM tbl_ftl_events_list
   WHERE txt_tournament_id = upper(p_tournament_id)
     AND ts_read_at > now() - make_interval(secs => p_max_age_seconds);

  RETURN v_entries;
END;
$$;

COMMENT ON FUNCTION fn_ftl_events_list_get(TEXT, INTEGER) IS
  'The kept Tournament Events List of one event while it is younger than the age in seconds, by the clock of CERT; NULL otherwise.';

REVOKE ALL ON FUNCTION fn_ftl_events_list_get(TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ftl_events_list_get(TEXT, INTEGER) TO service_role;

-- Keeps the list of one event, in place of the older one, with the time of now.
CREATE OR REPLACE FUNCTION fn_ftl_events_list_put(
  p_tournament_id TEXT,
  p_entries       JSONB)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_id TEXT := upper(p_tournament_id);
BEGIN
  IF v_id IS NULL
     OR v_id !~ '^[0-9A-F]{32}$'
     OR p_entries IS NULL
     OR jsonb_typeof(p_entries) <> 'array'
     OR EXISTS (
       SELECT 1
         FROM jsonb_array_elements(p_entries) AS e(entry)
        WHERE jsonb_typeof(e.entry) <> 'object'
           OR EXISTS (
             SELECT 1
               FROM jsonb_object_keys(e.entry) AS k(field)
              WHERE k.field NOT IN ('event_id', 'name', 'gender', 'finished', 'date', 'weapon')))
  THEN
    RAISE EXCEPTION 'FTL_EVENTS_LIST: a kept list is an array of entries with the fields event_id, name, gender, finished, date and weapon only, for a 32-character ID';
  END IF;

  INSERT INTO tbl_ftl_events_list (txt_tournament_id, jsonb_entries, ts_read_at)
  VALUES (v_id, p_entries, now())
  ON CONFLICT (txt_tournament_id) DO UPDATE
    SET jsonb_entries = EXCLUDED.jsonb_entries,
        ts_read_at = EXCLUDED.ts_read_at;

  RETURN jsonb_build_object('kept', TRUE, 'entries', jsonb_array_length(p_entries));
END;
$$;

COMMENT ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) IS
  'Keep the Tournament Events List of one event (six fields of each entry, no fencer) in place of the older one, with the time of CERT.';

REVOKE ALL ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) TO service_role;

-- ---------------------------------------------------------------------------
-- 3. The events that hold one of the result links of an event (Q14 A: a
--    listing of a weapon that the event does not have belongs to a second
--    event only when that event holds one of the same links and names the
--    weapon). A link is compared with no part after "#", no "www.", no
--    closing "/" and in small letters, so one FencingTimeLive record is one
--    link.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_events_sharing_a_link(p_code TEXT)
RETURNS JSONB
LANGUAGE sql STABLE
SET search_path = public
AS $$
  WITH mine AS (
    SELECT DISTINCT rtrim(regexp_replace(lower(split_part(btrim(s.u), '#', 1)), '^https?://(www\.)?', ''), '/') AS link
      FROM tbl_event e,
           unnest(ARRAY[e.url_event, e.url_event_2, e.url_event_3, e.url_event_4, e.url_event_5]) AS s(u)
     WHERE e.txt_code = p_code
       AND COALESCE(btrim(s.u), '') <> ''
  )
  SELECT COALESCE(
           jsonb_agg(jsonb_build_object('txt_code', o.txt_code, 'arr_weapons', to_jsonb(o.arr_weapons))
                     ORDER BY o.txt_code),
           '[]'::jsonb)
    FROM tbl_event o
   WHERE o.txt_code <> p_code
     AND EXISTS (
       SELECT 1
         FROM unnest(ARRAY[o.url_event, o.url_event_2, o.url_event_3, o.url_event_4, o.url_event_5]) AS t(u)
         JOIN mine ON mine.link = rtrim(regexp_replace(lower(split_part(btrim(t.u), '#', 1)), '^https?://(www\.)?', ''), '/')
        WHERE COALESCE(btrim(t.u), '') <> '');
$$;

COMMENT ON FUNCTION fn_events_sharing_a_link(TEXT) IS
  'The other events that hold one of the result links of the event, with their weapons ({txt_code, arr_weapons}); a listing of a weapon that the event does not have and one of them names belongs to that event.';

REVOKE ALL ON FUNCTION fn_events_sharing_a_link(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_events_sharing_a_link(TEXT) TO service_role;

-- ---------------------------------------------------------------------------
-- 4. A weapon that the event does not have (plan rev 9, 03.11, Q18 B; the
--    user, 29 Nov 2026: "add sabre and change the event code to reflect it").
--    The code of ADR-046 for the weapons: a code whose first part ends with
--    weapon letters gets the letters of the weapons, in alphabetical order
--    (the rule of pgTAP 71.5); any other code stays (MSW, IMEW, PPW1).
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_event_code_with_weapons(p_code TEXT, p_weapons TEXT[])
RETURNS TEXT
LANGUAGE sql IMMUTABLE
SET search_path = public
AS $$
  SELECT CASE
    WHEN split_part(p_code, '-', 1) ~ '[0-9][efs]+$' THEN
      regexp_replace(split_part(p_code, '-', 1), '[efs]+$', '')
      || COALESCE((SELECT string_agg(l, '' ORDER BY l)
                     FROM (SELECT DISTINCT CASE upper(btrim(w)) WHEN 'EPEE' THEN 'e' WHEN 'FOIL' THEN 'f'
                                                                WHEN 'SABRE' THEN 's' END AS l
                             FROM unnest(p_weapons::TEXT[]) AS w) AS letters
                    WHERE l IS NOT NULL), '')
      || substr(p_code, length(split_part(p_code, '-', 1)) + 1)
    ELSE p_code
  END;
$$;

COMMENT ON FUNCTION fn_event_code_with_weapons(TEXT, TEXT[]) IS
  'The event code of ADR-046 for the weapons: a code whose first part ends with weapon letters gets the letters of the weapons in alphabetical order; any other code stays.';

REVOKE ALL ON FUNCTION fn_event_code_with_weapons(TEXT, TEXT[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_event_code_with_weapons(TEXT, TEXT[]) TO service_role;

-- ---------------------------------------------------------------------------
-- 5. The weapons and the code of an event, written together. The codes of its
--    tournaments follow (ADR-096). A second call with the same values changes
--    nothing, so a skip and a replay can call it again.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_set_event_weapons(
  p_id_event INTEGER,
  p_old_code TEXT,
  p_new_code TEXT,
  p_weapons  TEXT[])
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_event   tbl_event%ROWTYPE;
  v_weapons enum_weapon_type[];
  v_code    TEXT;
BEGIN
  SELECT * INTO v_event FROM tbl_event WHERE id_event = p_id_event FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_NOT_FOUND: no event %', p_id_event;
  END IF;
  -- Each weapon once, in alphabetical order: the order of the letters (ADR-046).
  SELECT array_agg(w ORDER BY w::TEXT) INTO v_weapons
    FROM (SELECT DISTINCT upper(btrim(x))::enum_weapon_type AS w FROM unnest(p_weapons) AS x) AS d;
  IF v_weapons IS NULL THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_EMPTY: % gets no weapon', p_old_code;
  END IF;
  IF v_event.txt_code = p_new_code AND v_event.arr_weapons = v_weapons THEN
    RETURN jsonb_build_object('event', p_new_code, 'old_code', p_old_code, 'weapons', to_jsonb(v_weapons),
                              'changed', FALSE);
  END IF;
  IF v_event.txt_code IS DISTINCT FROM p_old_code THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_CODE_MOVED: event % has the code %, not %', p_id_event, v_event.txt_code, p_old_code;
  END IF;
  IF v_event.arr_weapons IS NOT NULL AND NOT v_weapons @> v_event.arr_weapons THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_REMOVED: % has the weapons %, and % removes one', p_old_code, v_event.arr_weapons, v_weapons;
  END IF;
  v_code := fn_event_code_with_weapons(p_old_code, v_weapons::TEXT[]);
  IF p_new_code IS DISTINCT FROM v_code THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_CODE: the weapons % give % the code %, not %', v_weapons, p_old_code, v_code, p_new_code;
  END IF;
  IF p_new_code <> p_old_code AND EXISTS (SELECT 1 FROM tbl_event WHERE txt_code = p_new_code) THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_CODE_TAKEN: % is the code of another event, so % keeps its code', p_new_code, p_old_code;
  END IF;
  IF p_new_code <> p_old_code AND (
       EXISTS (SELECT 1 FROM tbl_ingest_run WHERE txt_event_code = p_new_code)
    OR EXISTS (SELECT 1 FROM tbl_listing_sighting WHERE txt_event_code = p_new_code)
    OR EXISTS (SELECT 1 FROM tbl_results_sync_event WHERE txt_event_code = p_new_code)) THEN
    RAISE EXCEPTION 'EVENT_WEAPONS_CODE_TAKEN: a record of the runs, the sightings or the results sync holds %, so % keeps its code',
      p_new_code, p_old_code;
  END IF;

  UPDATE tbl_event SET txt_code = p_new_code, arr_weapons = v_weapons, ts_updated = now()
   WHERE id_event = p_id_event;
  IF p_new_code <> p_old_code THEN
    PERFORM fn_rebuild_tournament_codes(p_id_event, p_new_code);
    -- Q22 A: each record of the event follows its code, so promote, the gate,
    -- the results sync and the daily close find them under the new code.
    UPDATE tbl_ingest_run SET txt_event_code = p_new_code WHERE txt_event_code = p_old_code;
    UPDATE tbl_listing_sighting SET txt_event_code = p_new_code WHERE txt_event_code = p_old_code;
    UPDATE tbl_results_sync_event SET txt_event_code = p_new_code WHERE txt_event_code = p_old_code;
  END IF;
  RETURN jsonb_build_object('event', p_new_code, 'old_code', p_old_code, 'weapons', to_jsonb(v_weapons),
                            'changed', TRUE);
END;
$$;

COMMENT ON FUNCTION fn_set_event_weapons(INTEGER, TEXT, TEXT, TEXT[]) IS
  'Q18 B: the weapons and the code of an event written together, the codes of its tournaments rebuilt (ADR-096) and its run records, sightings and results-sync row given the new code (Q22 A); refuses a code that moved, a code that the weapons do not give (fn_event_code_with_weapons), a code of another event and a weapon removed; a second call with the same values changes nothing.';

REVOKE ALL ON FUNCTION fn_set_event_weapons(INTEGER, TEXT, TEXT, TEXT[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_set_event_weapons(INTEGER, TEXT, TEXT, TEXT[]) TO service_role;

-- ---------------------------------------------------------------------------
-- 6. fn_promote_event_apply: the definition of
--    20261031000004_cert_apply_and_promote_ledger.sql with the operation
--    set_event_weapons. The apply follows the code that the operation gives
--    (v_code): its fingerprint, its dry run and the event it returns. A skip
--    still applies the operation, which then changes nothing. The rest is
--    unchanged.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_promote_event_apply(
  p_event_code           TEXT,
  p_plan                 JSONB,
  p_expected_fingerprint TEXT,
  p_expected_inputs      JSONB,
  p_prior_fingerprint    TEXT,
  p_status               TEXT,
  p_dry_run              BOOLEAN DEFAULT TRUE
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_event    tbl_event%ROWTYPE;
  v_before   TEXT;
  v_after    TEXT;
  v_parts    JSONB;
  v_part     TEXT;
  v_op       JSONB;
  v_fencer   JSONB;
  v_cols     TEXT;
  v_id       INT;
  v_max_id   INT;
  v_tid      INT;
  v_ref      INT;
  v_refs     JSONB := '{}'::JSONB;
  v_url      TEXT;
  v_named    JSONB;
  v_unnamed  INT[];
  v_deleted  INT := 0;
  v_skipped  BOOLEAN := FALSE;
  v_writes   INT := 0;
  v_seq      TEXT := pg_get_serial_sequence('public.tbl_fencer', 'id_fencer');
  v_code     TEXT := p_event_code;
BEGIN
  SELECT * INTO v_event FROM tbl_event WHERE txt_code = p_event_code FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'PROMOTE_EVENT_NOT_FOUND: %', p_event_code;
  END IF;
  IF p_plan->>'event_code' IS DISTINCT FROM p_event_code THEN
    RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: the plan is for %, not %', p_plan->>'event_code', p_event_code;
  END IF;
  IF p_status IS NULL OR p_status NOT IN ('IN_PROGRESS', 'COMPLETED') THEN
    RAISE EXCEPTION 'PROMOTE_STATUS: promote sets IN_PROGRESS or COMPLETED, not %', p_status;
  END IF;
  IF v_event.enum_status NOT IN ('PLANNED', 'IN_PROGRESS', 'COMPLETED') THEN
    RAISE EXCEPTION 'PROMOTE_EVENT_STATUS: % is %', p_event_code, v_event.enum_status;
  END IF;

  v_before := fn_event_result_fingerprint(p_event_code);
  -- (a) No expected fingerprint: compute and return, never skip. (c) A skip
  -- leaves fencers and results alone; the event's record is still written below.
  v_skipped := p_expected_fingerprint IS NOT NULL AND v_before = p_expected_fingerprint;
  IF NOT v_skipped THEN
    -- What PROD holds now: nothing, or exactly the previous promote.
    IF p_prior_fingerprint IS NULL THEN
      IF EXISTS (SELECT 1 FROM tbl_result r JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
                  WHERE t.id_event = v_event.id_event) THEN
        RAISE EXCEPTION 'PROMOTE_PRIOR: % already holds results, and no previous promote was named', p_event_code;
      END IF;
    ELSIF v_before <> p_prior_fingerprint THEN
      RAISE EXCEPTION 'PROMOTE_PRIOR: % does not hold the previous promote (expected %, found %)',
        p_event_code, p_prior_fingerprint, v_before;
    END IF;

    -- The participants' rows, in id order, so a concurrent writer waits.
    PERFORM 1 FROM tbl_fencer
     WHERE id_fencer IN (
       SELECT (o->>'id_fencer')::INT FROM jsonb_array_elements(p_plan->'ops') o
        WHERE o->>'op' = 'update_fencer_birth_year'
       UNION
       SELECT (r->>'id_fencer')::INT FROM jsonb_array_elements(p_plan->'ops') o, jsonb_array_elements(o->'rows') r
        WHERE o->>'op' = 'ingest_results')
     ORDER BY id_fencer FOR UPDATE;

    -- PROD's inputs must be the ones the CERT run started from (G1 A for the lock).
    v_parts := fn_event_input_fingerprint(p_event_code)->'parts';
    FOREACH v_part IN ARRAY ARRAY['schema', 'roster', 'registrations', 'season', 'event'] LOOP
      IF v_parts->>v_part IS DISTINCT FROM p_expected_inputs->>v_part THEN
        RAISE EXCEPTION 'PROMOTE_INPUT_CHANGED: % differs from the CERT run''s', v_part;
      END IF;
    END LOOP;
    IF v_parts->>'lock' = 'locked' AND p_expected_inputs->>'lock' = 'unlocked' THEN
      RAISE EXCEPTION 'PROMOTE_INPUT_CHANGED: lock — PROD''s season is locked and CERT''s was not';
    END IF;

    -- A correction of a COMPLETED event is written while IN_PROGRESS.
    IF v_event.enum_status = 'COMPLETED' THEN
      UPDATE tbl_event SET enum_status = 'IN_PROGRESS' WHERE id_event = v_event.id_event;
    END IF;

    -- (b) D4: the event is written whole. Tournaments the plan does not name go,
    -- with their results and match candidates (their ingest history and PZSz
    -- review rows by cascade), as the live --replace wiped them. A plan that
    -- names none never empties an event that holds results (R2.1 C).
    SELECT COALESCE(jsonb_agg(DISTINCT jsonb_build_array(o->>'weapon', o->>'gender', o->>'category')), '[]'::JSONB)
      INTO v_named
      FROM jsonb_array_elements(p_plan->'ops') o
     WHERE o->>'op' = 'find_or_create_tournament';
    IF jsonb_array_length(v_named) = 0
       AND EXISTS (SELECT 1 FROM tbl_result r JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
                    WHERE t.id_event = v_event.id_event) THEN
      RAISE EXCEPTION 'PROMOTE_PLAN_EMPTY: the plan of % names no tournament, and the event holds results; the apply never empties an event',
        p_event_code;
    END IF;
    SELECT COALESCE(array_agg(t.id_tournament ORDER BY t.id_tournament), '{}')
      INTO v_unnamed
      FROM tbl_tournament t
     WHERE t.id_event = v_event.id_event
       AND NOT v_named @> jsonb_build_array(jsonb_build_array(t.enum_weapon::TEXT, t.enum_gender::TEXT,
                                                              t.enum_age_category::TEXT));
    DELETE FROM tbl_match_candidate mc
     USING tbl_result r
     WHERE mc.id_result = r.id_result
       AND r.id_tournament = ANY (v_unnamed);
    DELETE FROM tbl_result WHERE id_tournament = ANY (v_unnamed);
    DELETE FROM tbl_tournament WHERE id_tournament = ANY (v_unnamed);
    v_deleted := cardinality(v_unnamed);
  END IF;

  FOR v_op IN SELECT o FROM jsonb_array_elements(p_plan->'ops') o LOOP
    -- (c) On a skip only the event's record moves: its links, under their
    -- tier, and its record of the listings read.
    CONTINUE WHEN v_skipped AND v_op->>'op' NOT IN ('set_event_url_event', 'set_event_source_url',
                                                     'set_event_ingest_sources', 'set_event_weapons');
    v_writes := v_writes + 1;
    CASE v_op->>'op'
    WHEN 'insert_fencer' THEN
      v_id := (v_op->>'id_fencer')::INT;
      IF EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = v_id) THEN
        RAISE EXCEPTION 'PROMOTE_FENCER_ID_TAKEN: % is already used on PROD', v_id;
      END IF;
      v_fencer := v_op->'fencer';
      IF EXISTS (SELECT 1 FROM jsonb_object_keys(v_fencer) k
                  WHERE k NOT IN ('txt_surname', 'txt_first_name', 'int_birth_year', 'bool_birth_year_estimated',
                                  'txt_nationality', 'enum_gender')) THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_FENCER: unexpected fencer column in %', v_fencer;
      END IF;
      -- Only the columns the ingestion sent, as the live insert does.
      SELECT string_agg(quote_ident(k), ', ') INTO v_cols FROM jsonb_object_keys(v_fencer) k;
      EXECUTE format('INSERT INTO tbl_fencer (id_fencer, %1$s) SELECT $1, %1$s FROM jsonb_populate_record(NULL::tbl_fencer, $2)',
                     v_cols)
        USING v_id, v_fencer;
      v_max_id := GREATEST(COALESCE(v_max_id, v_id), v_id);
    WHEN 'update_fencer_birth_year' THEN
      PERFORM fn_update_fencer_birth_year((v_op->>'id_fencer')::INT, (v_op->>'birth_year')::INT,
                                          COALESCE((v_op->>'estimated')::BOOLEAN, FALSE));
    WHEN 'find_or_create_tournament' THEN
      IF (v_op->>'event_id')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: a tournament of event %, not %', v_op->>'event_id', v_event.id_event;
      END IF;
      v_tid := fn_find_or_create_tournament(
        v_event.id_event, (v_op->>'weapon')::enum_weapon_type, (v_op->>'gender')::enum_gender_type,
        (v_op->>'category')::enum_age_category, (v_op->>'date')::DATE,
        (v_op->>'tournament_type')::enum_tournament_type, NULL, v_op->>'url_results');
      v_ref := (v_op->>'ref')::INT;
      IF v_ref > 0 AND v_tid <> v_ref THEN
        RAISE EXCEPTION 'PROMOTE_TOURNAMENT_MOVED: the plan read tournament %, the apply found %', v_ref, v_tid;
      END IF;
      v_refs := v_refs || jsonb_build_object(v_ref::TEXT, v_tid);
    WHEN 'ingest_results' THEN
      v_tid := (v_refs->>(v_op->>'tournament'))::INT;
      IF v_tid IS NULL THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_TOURNAMENT: results for tournament % before it was found or created',
          v_op->>'tournament';
      END IF;
      PERFORM fn_ingest_tournament_results(v_tid, v_op->'rows', (v_op->>'participant_count')::INT,
                                           v_op->>'joined_order');
    WHEN 'set_event_url_event' THEN
      -- ADR-086's fill-blank tier: blank takes CERT's URL, equal stays, different refuses.
      SELECT NULLIF(btrim(COALESCE(url_event, '')), '') INTO v_url FROM tbl_event WHERE id_event = v_event.id_event;
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: a URL for event %, not %', v_op->>'id_event', v_event.id_event;
      ELSIF v_url IS NULL THEN
        UPDATE tbl_event SET url_event = v_op->>'url_event' WHERE id_event = v_event.id_event;
      ELSIF v_url <> v_op->>'url_event' THEN
        RAISE EXCEPTION 'PROMOTE_URL_DIFFERS: PROD has %, the CERT run ingested %', v_url, v_op->>'url_event';
      END IF;
    WHEN 'set_event_source_url' THEN
      -- ADR-113: result slots 2-5 of an international event, under the same
      -- fill-blank tier (ADR-086): blank takes CERT's URL, equal stays,
      -- different refuses. url_event keeps its own operation above.
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: a URL for event %, not %', v_op->>'id_event', v_event.id_event;
      END IF;
      IF v_op->>'slot' IS NULL
         OR v_op->>'slot' NOT IN ('url_event_2', 'url_event_3', 'url_event_4', 'url_event_5') THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_SLOT: % is not result slot 2-5', v_op->>'slot';
      END IF;
      EXECUTE format('SELECT NULLIF(btrim(COALESCE(%I, %L)), %L) FROM tbl_event WHERE id_event = $1',
                     v_op->>'slot', '', '')
        INTO v_url USING v_event.id_event;
      IF v_url IS NULL THEN
        EXECUTE format('UPDATE tbl_event SET %I = $1 WHERE id_event = $2', v_op->>'slot')
          USING v_op->>'url_event', v_event.id_event;
      ELSIF v_url <> v_op->>'url_event' THEN
        RAISE EXCEPTION 'PROMOTE_URL_DIFFERS: PROD''s % is %, the CERT run read %',
          v_op->>'slot', v_url, v_op->>'url_event';
      END IF;
    WHEN 'set_event_weapons' THEN
      -- Q18 B: a weapon read in the results that the event does not have. The
      -- weapons and the code change together; the apply then follows the new code.
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: weapons for event %, not %', v_op->>'id_event', v_event.id_event;
      END IF;
      v_code := fn_set_event_weapons(v_event.id_event, v_op->>'old_code', v_op->>'new_code',
                                     ARRAY(SELECT jsonb_array_elements_text(v_op->'weapons')))->>'event';
    WHEN 'set_event_ingest_sources' THEN
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: sources for event %, not %', v_op->>'id_event', v_event.id_event;
      END IF;
      UPDATE tbl_event SET json_ingest_sources = v_op->'sources' WHERE id_event = v_event.id_event;
    ELSE
      RAISE EXCEPTION 'PROMOTE_PLAN_OP: unknown operation %', v_op->>'op';
    END CASE;
  END LOOP;

  v_after := fn_event_result_fingerprint(v_code);
  -- (a) No expected fingerprint: the one reached is returned, not compared.
  -- A skip is compared too: its record writes must leave the results as they were.
  IF p_expected_fingerprint IS NOT NULL AND v_after IS DISTINCT FROM p_expected_fingerprint THEN
    RAISE EXCEPTION 'PROMOTE_FINGERPRINT_MISMATCH: expected %, PROD would hold %', p_expected_fingerprint, v_after
      USING DETAIL = fn_event_result_document(v_code)::TEXT;
  END IF;

  -- The lifecycle's status, through the transition validator; an unchanged status is not written.
  IF (SELECT enum_status::TEXT FROM tbl_event WHERE id_event = v_event.id_event) <> p_status THEN
    UPDATE tbl_event SET enum_status = p_status::enum_event_status WHERE id_event = v_event.id_event;
  END IF;

  IF p_dry_run THEN
    RAISE EXCEPTION 'PROMOTE_DRY_RUN_OK %', v_after
      USING DETAIL = jsonb_build_object('skipped', v_skipped, 'writes', v_writes, 'deleted', v_deleted,
                                        'tournaments', v_refs)::TEXT;
  END IF;

  -- After an insert with CERT's ids, the sequence moves past them (sequences do not roll back,
  -- so a dry run never gets here).
  IF v_max_id IS NOT NULL THEN
    PERFORM setval(v_seq, GREATEST((SELECT max(id_fencer) FROM tbl_fencer),
                                   COALESCE(pg_sequence_last_value(v_seq::regclass), 0)));
  END IF;

  RETURN jsonb_build_object(
    'event', v_code,
    'skipped', v_skipped,
    'fingerprint', v_after,
    'writes', v_writes,
    'deleted', v_deleted,
    'tournaments', v_refs,
    'status', p_status);
END;
$$;

COMMENT ON FUNCTION fn_promote_event_apply(TEXT, JSONB, TEXT, JSONB, TEXT, TEXT, BOOLEAN) IS
  'ADR-108 §6, ADR-113, ADR-119 §3: a planned ingestion (result slots 2-5 included) applied in one transaction, on CERT by the ingest and on PROD by promote; deletes the event''s tournaments the plan does not name (D4) and never empties an event; raises on any input, prior or result difference; a NULL expected fingerprint is computed and returned; a dry run always raises PROMOTE_DRY_RUN_OK <fingerprint>; when the target already holds the expected result, fencers and results are skipped and only the event''s record (links under their tier, the listings read, its weapons) is written; the operation set_event_weapons writes the weapons and the code of the event (Q18 B), and the apply then follows the new code: its fingerprint, its dry run and the event it returns.';

REVOKE ALL ON FUNCTION fn_promote_event_apply(TEXT, JSONB, TEXT, JSONB, TEXT, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_promote_event_apply(TEXT, JSONB, TEXT, JSONB, TEXT, TEXT, BOOLEAN) TO service_role;

-- ---------------------------------------------------------------------------
-- 7. fn_mirror_events_to_prod: the definition of
--    20261031000002_prod_details_time_counts_people_only.sql with one change (Q22 A,
--    part (a) of plan rev 11, 03.13; I107). When the event mirror gives a PROD
--    event a new code, it also gives its tournaments the new code
--    (fn_rebuild_tournament_codes, ADR-096). The mirror can reach PROD before
--    promote, and without this each later promote reached a different result
--    fingerprint. The rest is unchanged.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_mirror_events_to_prod(p_creates jsonb DEFAULT '[]'::jsonb, p_updates jsonb DEFAULT '[]'::jsonb, p_deletes jsonb DEFAULT '[]'::jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE
  v_evt            JSONB;
  v_created        INT := 0;
  v_updated        INT := 0;
  v_deleted        INT := 0;
  v_delete_skipped JSONB := '[]'::JSONB;
  v_id_org         INT;
  v_id_event       INT;
  v_arr_weapons    enum_weapon_type[];
  -- ADR-118: the row before and after this update, CERT's time, and the two
  -- link shapes the details rule treats specially.
  v_cur            tbl_event%ROWTYPE;
  v_next           tbl_event%ROWTYPE;
  v_ts             TIMESTAMPTZ;
  v_cert_newer     BOOLEAN;
  v_fee            NUMERIC;
  c_page CONSTANT TEXT :=
    '^https?://(www\.)?(pzszerm\.pl/zawody/kalendarium-zawodow/zawody/|veteransfencing\.eu/event/)';
  c_our_link CONSTANT TEXT := '/register\.html\?event=';
BEGIN
  -- ===== rename staging (ADR-086) =====
  -- A mid-season EVF insertion renumbers every later event, so CERT sends the
  -- SAME rows back under new codes. Applied in payload order those renames
  -- collide with each other -- Dublin taking the code Toronto has not vacated --
  -- exactly as they did inside fn_ingest_evf_calendar on CERT. Park every code
  -- that is about to change, then let the create and update branches assign
  -- into codes that are guaranteed free.
  UPDATE tbl_event e
     SET txt_code = '__mirror_evt_' || e.id_event::TEXT
    FROM jsonb_array_elements(p_updates) je
   WHERE e.id_event = (je ->> 'id_event')::INT
     AND NULLIF(je ->> 'txt_code', '') IS NOT NULL
     AND e.txt_code IS DISTINCT FROM (je ->> 'txt_code');

  -- Same transient collision, different column. idx_event_prior_unique is
  -- UNIQUE (id_season, id_prior_event) WHERE id_prior_event IS NOT NULL, so
  -- within a season only one event may claim a predecessor. When a link SWAPS
  -- between two events -- CERT moving PEW3fs-2025-2026 from PEW6efs to PEW4fs --
  -- the row-by-row loop makes the new claimant collide with the old one that
  -- has not let go yet. Release every link that is about to be reassigned, then
  -- let the loop set them.
  --
  -- The condition is exact: release a link only when ANOTHER event in this same
  -- payload is claiming the predecessor this row currently holds. That covers
  -- both shapes of a swap -- the old holder being reassigned elsewhere, and the
  -- old holder simply letting go -- while never touching a link nobody else
  -- wants. It has to be that narrow: the UPDATE below is COALESCE(new, old), so
  -- clearing on a payload that merely says nothing would silently destroy a
  -- link PROD holds and CERT never mentioned.
  UPDATE tbl_event e
     SET id_prior_event = NULL
   WHERE e.id_prior_event IS NOT NULL
     AND EXISTS (
       SELECT 1
         FROM jsonb_array_elements(p_updates) je
        WHERE NULLIF(je ->> 'id_prior_event', '')::INT = e.id_prior_event
          AND (je ->> 'id_event')::INT <> e.id_event
     );

  -- The PZSz identity has the same transient collision as id_prior_event.
  -- idx_tbl_event_pzsz_season is UNIQUE (id_season, id_pzsz_event) WHERE
  -- id_pzsz_event IS NOT NULL, and CERT's id wins on update (Q5 A, below), so
  -- a re-key on CERT that swaps two pzszerm.pl ids would make the loop collide
  -- row by row. Release an id only when ANOTHER element of this payload claims
  -- it: an update naming a different id_event, or a create whose code PROD does
  -- not hold yet (a create of an existing code is skipped below, so it must not
  -- release anything). A payload that says nothing releases nothing.
  UPDATE tbl_event e
     SET id_pzsz_event = NULL
   WHERE e.id_pzsz_event IS NOT NULL
     AND (
       EXISTS (
         SELECT 1
           FROM jsonb_array_elements(p_updates) je
          WHERE NULLIF(je ->> 'id_pzsz_event', '')::INT = e.id_pzsz_event
            AND (je ->> 'id_event')::INT <> e.id_event
       )
       OR EXISTS (
         SELECT 1
           FROM jsonb_array_elements(p_creates) je
          WHERE NULLIF(je ->> 'id_pzsz_event', '')::INT = e.id_pzsz_event
            AND NOT EXISTS (
              SELECT 1 FROM tbl_event x WHERE x.txt_code = je ->> 'txt_code'
            )
       )
     );

  IF jsonb_array_length(p_creates) > 0 THEN
    FOR v_evt IN SELECT * FROM jsonb_array_elements(p_creates)
    LOOP
      IF EXISTS (SELECT 1 FROM tbl_event WHERE txt_code = v_evt ->> 'txt_code') THEN
        CONTINUE;
      END IF;

      v_id_org := (v_evt ->> 'id_organizer')::INT;
      IF v_id_org IS NULL OR NOT EXISTS (
        SELECT 1 FROM tbl_organizer WHERE id_organizer = v_id_org
      ) THEN
        RAISE EXCEPTION 'fn_mirror_events_to_prod: event % has unresolved id_organizer (%)',
          v_evt ->> 'txt_code', v_id_org;
      END IF;

      v_arr_weapons := NULL;
      IF v_evt ? 'arr_weapons' THEN
        SELECT ARRAY(
          SELECT (value #>> '{}')::enum_weapon_type
          FROM jsonb_array_elements(v_evt -> 'arr_weapons')
        ) INTO v_arr_weapons;
      END IF;

      INSERT INTO tbl_event (
        txt_code, txt_name, id_season, id_organizer,
        dt_start, dt_end, txt_location, txt_country, enum_status,
        url_invitation, url_registration, dt_registration_deadline,
        txt_venue_address, num_entry_fee, txt_entry_fee_currency,
        arr_weapons, id_prior_event, id_evf_event, txt_evf_slug,
        id_evf_calendar_event, id_pzsz_event,
        num_entry_fee_2w, num_entry_fee_3w, url_entry_list,
        txt_organizer_email, bool_use_spws_registration,
        txt_payee, txt_iban,
        dt_start_first_published
      ) VALUES (
        v_evt ->> 'txt_code', v_evt ->> 'txt_name',
        (v_evt ->> 'id_season')::INT, v_id_org,
        NULLIF(v_evt ->> 'dt_start', '')::DATE, NULLIF(v_evt ->> 'dt_end', '')::DATE,
        NULLIF(v_evt ->> 'txt_location', ''), NULLIF(v_evt ->> 'txt_country', ''),
        COALESCE(v_evt ->> 'enum_status', 'PLANNED')::enum_event_status,
        -- No results slot: PROD's results links are set in Admin only.
        NULLIF(v_evt ->> 'url_invitation', ''), NULLIF(v_evt ->> 'url_registration', ''),
        NULLIF(v_evt ->> 'dt_registration_deadline', '')::DATE,
        NULLIF(v_evt ->> 'txt_venue_address', ''),
        NULLIF(v_evt ->> 'num_entry_fee', '')::NUMERIC,
        NULLIF(v_evt ->> 'txt_entry_fee_currency', ''),
        v_arr_weapons, (v_evt ->> 'id_prior_event')::INT,
        (v_evt ->> 'id_evf_event')::INT, NULLIF(v_evt ->> 'txt_evf_slug', ''),
        (v_evt ->> 'id_evf_calendar_event')::BIGINT,
        NULLIF(v_evt ->> 'id_pzsz_event', '')::INT,
        NULLIF(v_evt ->> 'num_entry_fee_2w', '')::NUMERIC,
        NULLIF(v_evt ->> 'num_entry_fee_3w', '')::NUMERIC,
        NULLIF(v_evt ->> 'url_entry_list', ''),
        NULLIF(v_evt ->> 'txt_organizer_email', ''),
        -- NOT NULL with default false: a payload that omits the switch must
        -- fall back to the column default, not insert NULL.
        COALESCE((v_evt ->> 'bool_use_spws_registration')::BOOLEAN, FALSE),
        NULLIF(btrim(COALESCE(v_evt ->> 'txt_payee', '')), ''),
        NULLIF(btrim(COALESCE(v_evt ->> 'txt_iban', '')), ''),
        NULLIF(v_evt ->> 'dt_start_first_published', '')::DATE
      );
      v_created := v_created + 1;
    END LOOP;
  END IF;

  IF jsonb_array_length(p_updates) > 0 THEN
    FOR v_evt IN SELECT * FROM jsonb_array_elements(p_updates)
    LOOP
      v_id_event := (v_evt ->> 'id_event')::INT;
      v_arr_weapons := NULL;
      IF v_evt ? 'arr_weapons' THEN
        SELECT ARRAY(
          SELECT (value #>> '{}')::enum_weapon_type
          FROM jsonb_array_elements(v_evt -> 'arr_weapons')
        ) INTO v_arr_weapons;
      END IF;

      -- The next row is built from the current one, field by field, and
      -- written only when it differs (F2): a run that changes nothing writes
      -- nothing, so the audit's times mean something.
      SELECT * INTO v_cur FROM tbl_event WHERE id_event = v_id_event FOR UPDATE;
      CONTINUE WHEN NOT FOUND;
      v_next := v_cur;

      -- The code follows the row, which is identified by id_event: a renamed
      -- event must land on PROD as a rename, never as a second row.
      v_next.txt_code := COALESCE(NULLIF(v_evt ->> 'txt_code', ''), v_cur.txt_code);
      v_next.id_organizer := COALESCE((v_evt ->> 'id_organizer')::INT, v_cur.id_organizer);
      v_next.id_evf_event := COALESCE((v_evt ->> 'id_evf_event')::INT, v_cur.id_evf_event);
      v_next.id_evf_calendar_event := COALESCE(
        v_cur.id_evf_calendar_event, (v_evt ->> 'id_evf_calendar_event')::BIGINT);
      v_next.txt_evf_slug := COALESCE(NULLIF(v_evt ->> 'txt_evf_slug', ''), v_cur.txt_evf_slug);
      -- The pzszerm.pl identity follows id_evf_event (Q5 A, 6 Oct 2026): CERT's
      -- id wins when it sends one, PROD keeps its own when CERT sends none.
      -- promote_event needs it to read the start lists (ADR-111).
      v_next.id_pzsz_event := COALESCE(NULLIF(v_evt ->> 'id_pzsz_event', '')::INT, v_cur.id_pzsz_event);
      v_next.id_prior_event := COALESCE((v_evt ->> 'id_prior_event')::INT, v_cur.id_prior_event);

      v_ts := NULLIF(v_evt ->> 'ts_details_set', '')::TIMESTAMPTZ;
      IF v_ts IS NULL THEN
        -- A payload from before ADR-118: the earlier rules. Scraped facts
        -- overwrite; admin enrichment fills a blank; a calendar page on PROD
        -- gives way to CERT's letter (D7 A); a PZSz address follows CERT (D5).
        v_next.txt_name := COALESCE(NULLIF(v_evt ->> 'txt_name', ''), v_cur.txt_name);
        v_next.dt_start := COALESCE(NULLIF(v_evt ->> 'dt_start', '')::DATE, v_cur.dt_start);
        v_next.dt_end := COALESCE(NULLIF(v_evt ->> 'dt_end', '')::DATE, v_cur.dt_end);
        v_next.txt_location := COALESCE(NULLIF(v_evt ->> 'txt_location', ''), v_cur.txt_location);
        v_next.txt_country := COALESCE(NULLIF(v_evt ->> 'txt_country', ''), v_cur.txt_country);
        v_next.arr_weapons := COALESCE(v_arr_weapons, v_cur.arr_weapons);
        v_next.url_invitation := CASE
          WHEN v_cur.url_invitation ~* c_page
           AND NULLIF(v_evt ->> 'url_invitation', '') !~* c_page
            THEN v_evt ->> 'url_invitation'
          ELSE COALESCE(v_cur.url_invitation, NULLIF(v_evt ->> 'url_invitation', ''))
        END;
        v_next.url_registration := COALESCE(
          v_cur.url_registration, NULLIF(v_evt ->> 'url_registration', ''));
        v_next.num_entry_fee := COALESCE(
          v_cur.num_entry_fee, NULLIF(v_evt ->> 'num_entry_fee', '')::NUMERIC);
        v_next.txt_entry_fee_currency := COALESCE(
          v_cur.txt_entry_fee_currency, NULLIF(v_evt ->> 'txt_entry_fee_currency', ''));
        v_next.txt_venue_address := CASE
          WHEN NULLIF(v_evt ->> 'id_pzsz_event', '') IS NOT NULL OR v_cur.id_pzsz_event IS NOT NULL
            THEN COALESCE(NULLIF(v_evt ->> 'txt_venue_address', ''), v_cur.txt_venue_address)
          ELSE COALESCE(v_cur.txt_venue_address, NULLIF(v_evt ->> 'txt_venue_address', ''))
        END;
      ELSE
        -- ADR-118: CERT wrote its details later than a person last changed
        -- them on PROD (or no person ever did), so PROD takes every one CERT
        -- holds; otherwise PROD keeps its own and only an empty field is
        -- filled. The mirror's own writes on PROD are copies of CERT and do
        -- not count (F9). A blank on CERT never clears PROD (S1 A).
        v_cert_newer := v_ts > COALESCE(fn_event_details_set_at(v_id_event),
                                        '-infinity'::TIMESTAMPTZ);
        v_next.txt_name := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'txt_name', ''), v_cur.txt_name)
          ELSE COALESCE(v_cur.txt_name, NULLIF(v_evt ->> 'txt_name', '')) END;
        v_next.dt_start := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'dt_start', '')::DATE, v_cur.dt_start)
          ELSE COALESCE(v_cur.dt_start, NULLIF(v_evt ->> 'dt_start', '')::DATE) END;
        v_next.dt_end := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'dt_end', '')::DATE, v_cur.dt_end)
          ELSE COALESCE(v_cur.dt_end, NULLIF(v_evt ->> 'dt_end', '')::DATE) END;
        v_next.txt_location := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'txt_location', ''), v_cur.txt_location)
          ELSE COALESCE(v_cur.txt_location, NULLIF(v_evt ->> 'txt_location', '')) END;
        v_next.txt_country := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'txt_country', ''), v_cur.txt_country)
          ELSE COALESCE(v_cur.txt_country, NULLIF(v_evt ->> 'txt_country', '')) END;
        -- Weapons compare as a set; an empty list from CERT is a blank.
        v_arr_weapons := NULLIF(ARRAY(SELECT DISTINCT w FROM unnest(v_arr_weapons) AS w ORDER BY w), '{}');
        IF v_arr_weapons IS NOT NULL
           AND (v_cert_newer OR cardinality(COALESCE(v_cur.arr_weapons, '{}')) = 0)
           AND ARRAY(SELECT DISTINCT w FROM unnest(v_cur.arr_weapons) AS w ORDER BY w)
               IS DISTINCT FROM v_arr_weapons THEN
          v_next.arr_weapons := v_arr_weapons;
        END IF;
        v_next.txt_venue_address := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'txt_venue_address', ''), v_cur.txt_venue_address)
          ELSE COALESCE(v_cur.txt_venue_address, NULLIF(v_evt ->> 'txt_venue_address', '')) END;
        v_next.url_invitation := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'url_invitation', ''), v_cur.url_invitation)
          ELSE COALESCE(v_cur.url_invitation, NULLIF(v_evt ->> 'url_invitation', '')) END;
        -- D7 A holds either way: an event page on PROD gives way to a letter.
        IF v_next.url_invitation ~* c_page
           AND NULLIF(v_evt ->> 'url_invitation', '') !~* c_page THEN
          v_next.url_invitation := v_evt ->> 'url_invitation';
        END IF;
        -- Our own registration link is never copied and never replaced.
        IF NOT COALESCE(v_cur.url_registration ~* c_our_link, FALSE)
           AND NOT COALESCE(NULLIF(v_evt ->> 'url_registration', '') ~* c_our_link, FALSE) THEN
          v_next.url_registration := CASE WHEN v_cert_newer
            THEN COALESCE(NULLIF(v_evt ->> 'url_registration', ''), v_cur.url_registration)
            ELSE COALESCE(v_cur.url_registration, NULLIF(v_evt ->> 'url_registration', '')) END;
        END IF;
        -- The fee compares as a number: 50.0 from CERT is PROD's 50.
        v_fee := NULLIF(v_evt ->> 'num_entry_fee', '')::NUMERIC;
        IF v_fee IS NOT NULL AND v_fee IS DISTINCT FROM v_cur.num_entry_fee
           AND (v_cert_newer OR v_cur.num_entry_fee IS NULL) THEN
          v_next.num_entry_fee := v_fee;
        END IF;
        v_next.txt_entry_fee_currency := CASE WHEN v_cert_newer
          THEN COALESCE(NULLIF(v_evt ->> 'txt_entry_fee_currency', ''), v_cur.txt_entry_fee_currency)
          ELSE COALESCE(v_cur.txt_entry_fee_currency, NULLIF(v_evt ->> 'txt_entry_fee_currency', '')) END;
      END IF;

      -- Outside the details, as before. Admin enrichment fills a blank, so an
      -- edit made on PROD stands; the registration switch is not synced (it is
      -- per-environment: registration may be off on CERT and on in PROD).
      v_next.dt_registration_deadline := COALESCE(
        v_cur.dt_registration_deadline, NULLIF(v_evt ->> 'dt_registration_deadline', '')::DATE);
      v_next.num_entry_fee_2w := COALESCE(
        v_cur.num_entry_fee_2w, NULLIF(v_evt ->> 'num_entry_fee_2w', '')::NUMERIC);
      v_next.num_entry_fee_3w := COALESCE(
        v_cur.num_entry_fee_3w, NULLIF(v_evt ->> 'num_entry_fee_3w', '')::NUMERIC);
      v_next.url_entry_list := COALESCE(v_cur.url_entry_list, NULLIF(v_evt ->> 'url_entry_list', ''));
      v_next.txt_organizer_email := COALESCE(
        v_cur.txt_organizer_email, NULLIF(v_evt ->> 'txt_organizer_email', ''));
      -- btrim so a whitespace-only CERT value counts as absent (migration
      -- 20260902000001).
      v_next.txt_payee := COALESCE(v_cur.txt_payee, NULLIF(btrim(COALESCE(v_evt ->> 'txt_payee', '')), ''));
      v_next.txt_iban := COALESCE(v_cur.txt_iban, NULLIF(btrim(COALESCE(v_evt ->> 'txt_iban', '')), ''));
      -- Planning lifecycle, forward only (ADR-086 amendment): CERT owns
      -- PLANNING, PROD owns RESULTS. Only the three transitions automation is
      -- permitted to make; a row at IN_PROGRESS/SCORED/COMPLETED is never
      -- touched.
      v_next.enum_status := CASE
        WHEN (v_cur.enum_status::TEXT, NULLIF(v_evt ->> 'enum_status', '')) IN (
          ('CREATED', 'PLANNED'),
          ('CREATED', 'CANCELLED'),
          ('PLANNED', 'CANCELLED')
        ) THEN (v_evt ->> 'enum_status')::enum_event_status
        ELSE v_cur.enum_status
      END;
      -- Set once and never moved: PROD receives it only when missing.
      v_next.dt_start_first_published := COALESCE(
        v_cur.dt_start_first_published, NULLIF(v_evt ->> 'dt_start_first_published', '')::DATE);

      IF (to_jsonb(v_next) - 'ts_updated') IS DISTINCT FROM (to_jsonb(v_cur) - 'ts_updated') THEN
        UPDATE tbl_event SET
          txt_code = v_next.txt_code,
          txt_name = v_next.txt_name,
          dt_start = v_next.dt_start,
          dt_end = v_next.dt_end,
          txt_location = v_next.txt_location,
          txt_country = v_next.txt_country,
          id_organizer = v_next.id_organizer,
          arr_weapons = v_next.arr_weapons,
          id_evf_event = v_next.id_evf_event,
          id_evf_calendar_event = v_next.id_evf_calendar_event,
          txt_evf_slug = v_next.txt_evf_slug,
          id_pzsz_event = v_next.id_pzsz_event,
          url_invitation = v_next.url_invitation,
          url_registration = v_next.url_registration,
          dt_registration_deadline = v_next.dt_registration_deadline,
          num_entry_fee = v_next.num_entry_fee,
          txt_entry_fee_currency = v_next.txt_entry_fee_currency,
          txt_venue_address = v_next.txt_venue_address,
          id_prior_event = v_next.id_prior_event,
          num_entry_fee_2w = v_next.num_entry_fee_2w,
          num_entry_fee_3w = v_next.num_entry_fee_3w,
          url_entry_list = v_next.url_entry_list,
          txt_organizer_email = v_next.txt_organizer_email,
          txt_payee = v_next.txt_payee,
          txt_iban = v_next.txt_iban,
          enum_status = v_next.enum_status,
          dt_start_first_published = v_next.dt_start_first_published,
          ts_updated = NOW()
        WHERE id_event = v_id_event;
        v_updated := v_updated + 1;
        -- Q22 A, part (a): a renamed event takes its tournaments with it (ADR-096).
        -- A renamed row was parked on '__mirror_evt_<id>' above, so its current code
        -- differs from the next one.
        IF v_next.txt_code IS DISTINCT FROM v_cur.txt_code THEN
          PERFORM fn_rebuild_tournament_codes(v_id_event, v_next.txt_code);
        END IF;
      END IF;
    END LOOP;
  END IF;

  IF jsonb_array_length(p_deletes) > 0 THEN
    FOR v_id_event IN
      SELECT (value)::INT FROM jsonb_array_elements_text(p_deletes) AS value
    LOOP
      IF EXISTS (
        SELECT 1 FROM tbl_event e
        WHERE e.id_event = v_id_event
          AND e.enum_status = 'PLANNED'
          AND NOT EXISTS (
            SELECT 1 FROM tbl_tournament t
            JOIN tbl_result r ON r.id_tournament = t.id_tournament
            WHERE t.id_event = e.id_event
          )
      ) THEN
        DELETE FROM tbl_tournament WHERE id_event = v_id_event;
        DELETE FROM tbl_event WHERE id_event = v_id_event;
        v_deleted := v_deleted + 1;
      ELSE
        v_delete_skipped := v_delete_skipped || to_jsonb(v_id_event);
      END IF;
    END LOOP;
  END IF;

  RETURN jsonb_build_object(
    'created', v_created,
    'updated', v_updated,
    'deleted', v_deleted,
    'delete_skipped', v_delete_skipped
  );
END;
$function$;

-- ---------------------------------------------------------------------------
-- 8. The column last, as the one statement that takes the table lock (as the
--    migrations 20261122000005 and 20261122000007 do), so nothing else runs
--    while the lock is held. It holds the requests of the FTL_API reader drawn on the day,
--    against the cap that the code names (1200); int_requests stays the count
--    of the old reader.
-- ---------------------------------------------------------------------------

ALTER TABLE tbl_ftl_read_ledger
  ADD COLUMN IF NOT EXISTS int_api_requests INTEGER NOT NULL DEFAULT 0
  CONSTRAINT ck_ftl_read_ledger_api_requests CHECK (int_api_requests >= 0);
