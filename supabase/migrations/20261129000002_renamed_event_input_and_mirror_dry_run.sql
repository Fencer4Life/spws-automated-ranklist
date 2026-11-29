-- =============================================================================
-- A renamed event: the input fingerprint can hash a given code, the gate and
-- the apply compare a renamed event, and the event mirror has a real dry run
-- (plan renamed-event-gate-mirror-dry-run-and-report-2026-11-29 rev 4:
--  Q1 A, I129; Q4 A, I132; Q2 A, I130)
-- =============================================================================
-- An ingest on CERT that reads a weapon that the event does not have gives the
-- event a new code (ADR-121 §6, fn_set_event_weapons). The part event of
-- fn_event_input_fingerprint hashes the code. Thus a CERT run and PROD hashed
-- two different codes for one event, and the gate and the apply stopped on
-- input.event:
--   * a later CERT run before promote hashed the new code, and PROD held the
--     old code;
--   * the run that renamed the event hashed the old code, and the event mirror
--     gave PROD the new code before promote.
--
-- 1. fn_event_input_fingerprint(p_event_code, p_as_code DEFAULT NULL): with a
--    p_as_code, the part event hashes that code in place of the code of the
--    row. Each other part is unchanged, and with no p_as_code each hash is
--    unchanged. The function with one argument goes first: with both, a call
--    with one argument is ambiguous. Its callers are PL/pgSQL and need no
--    change.
-- 2. fn_ingest_run_open writes txt_input_event_code; the definition of
--    20261031000005_ingest_run_writers.sql otherwise unchanged.
-- 3. fn_mirror_events_to_prod(..., p_dry_run DEFAULT FALSE) returns each
--    changed event; a dry run raises MIRROR_DRY_RUN_OK <result> and rolls back.
-- 4. fn_promote_event_apply hashes PROD's part event as the key as_code of
--    p_expected_inputs, the code that the CERT run hashed.
-- 5. tbl_ingest_run.txt_input_event_code (the last statement, so that no
--    other statement runs while the ALTER TABLE holds its lock): the code
--    that the input of the run hashed. fn_set_event_weapons moves
--    txt_event_code to the new code, and this column keeps the code of the
--    open. NULL for a run recorded before this migration; the gate and the
--    replay then take the old code of the run's own rename, else its event
--    code (python/pipeline/promotion/run_record.py, input_event_code).
-- The plpgsql functions above name the column before it exists: plpgsql
-- resolves a column when the function runs, not when it is created.
-- =============================================================================

SET lock_timeout = '2s';

-- ---------------------------------------------------------------------------
-- 1. fn_event_input_fingerprint hashes a given code in its part event
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS fn_event_input_fingerprint(TEXT);

CREATE OR REPLACE FUNCTION fn_event_input_fingerprint(p_event_code TEXT, p_as_code TEXT DEFAULT NULL)
RETURNS JSONB
LANGUAGE plpgsql STABLE
SET search_path = public
AS $$
DECLARE
  v_event tbl_event%ROWTYPE;
  v_parts JSONB;
BEGIN
  SELECT * INTO v_event FROM tbl_event WHERE txt_code = p_event_code;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_EVENT_NOT_FOUND: %', p_event_code;
  END IF;

  v_parts := jsonb_build_object(
    'schema', fn_schema_fingerprint(),

    'roster', (
      SELECT encode(sha256(convert_to(COALESCE(string_agg(j, E'\n' ORDER BY j), ''), 'UTF8')), 'hex')
        FROM (SELECT (to_jsonb(f) - 'id_fencer' - 'ts_created' - 'ts_updated')::TEXT AS j
                FROM tbl_fencer f) x),

    'registrations', (
      SELECT encode(sha256(convert_to(COALESCE(string_agg(j, E'\n' ORDER BY j), ''), 'UTF8')), 'hex')
        FROM (SELECT jsonb_build_object(
                       'surname', r.txt_surname, 'first_name', r.txt_first_name, 'gender', r.enum_gender,
                       'birth_year', r.int_birth_year, 'weapons', to_jsonb(r.arr_weapons),
                       'ftl_name', r.txt_ftl_name, 'club', r.txt_club,
                       'fencer', CASE WHEN f.id_fencer IS NOT NULL THEN
                                   jsonb_build_object('surname', f.txt_surname, 'first_name', f.txt_first_name,
                                                      'birth_year', f.int_birth_year) END)::TEXT AS j
                FROM tbl_registration r
                LEFT JOIN tbl_fencer f ON f.id_fencer = r.id_fencer
               WHERE r.id_event = v_event.id_event) x),

    'season', (
      SELECT encode(sha256(convert_to(jsonb_build_object(
               'season', jsonb_build_object(
                  'code', s.txt_code, 'dt_start', s.dt_start, 'dt_end', s.dt_end,
                  'carryover_engine', s.enum_carryover_engine, 'carryover_days', s.int_carryover_days,
                  'european_event_type', s.enum_european_event_type, 'engine', se.txt_code),
               'config', (SELECT to_jsonb(c) - 'id_config' - 'id_season' - 'ts_created' - 'ts_updated'
                                 - 'bool_show_evf_toggle' - 'bool_show_evf_toggle_calendar'
                                 - 'enum_default_ranking_mode'
                            FROM tbl_scoring_config c WHERE c.id_season = s.id_season),
               'types', (SELECT COALESCE(jsonb_agg(jsonb_build_object(
                                   'type', t.enum_type, 'multiplier', t.num_multiplier,
                                   'min_participants', t.int_min_participants, 'engine', te.txt_code)
                                 ORDER BY t.enum_type), '[]'::JSONB)
                           FROM tbl_scoring_type_config t
                           JOIN tbl_scoring_config c ON c.id_config = t.id_config
                           LEFT JOIN tbl_scoring_engine te ON te.id_engine = t.id_scoring_engine
                          WHERE c.id_season = s.id_season))::TEXT, 'UTF8')), 'hex')
        FROM tbl_season s
        LEFT JOIN tbl_scoring_engine se ON se.id_engine = s.id_scoring_engine
       WHERE s.id_season = v_event.id_season),

    'lock', (SELECT CASE WHEN ts_scoring_locked_at IS NULL THEN 'unlocked' ELSE 'locked' END
               FROM tbl_season WHERE id_season = v_event.id_season),

    'event', (
      SELECT encode(sha256(convert_to(jsonb_build_object(
               'code', COALESCE(p_as_code, v_event.txt_code), 'dt_start', v_event.dt_start, 'dt_end', v_event.dt_end,
               'season', (SELECT txt_code FROM tbl_season WHERE id_season = v_event.id_season),
               'prior_event', (SELECT txt_code FROM tbl_event WHERE id_event = v_event.id_prior_event),
               'source_overrides', v_event.json_source_overrides)::TEXT, 'UTF8')), 'hex'))
  );

  RETURN jsonb_build_object(
    'fingerprint', (SELECT encode(sha256(convert_to(string_agg(key || '=' || COALESCE(value, ''), E'\n' ORDER BY key), 'UTF8')), 'hex')
                      FROM jsonb_each_text(v_parts)),
    'parts', v_parts);
END;
$$;

COMMENT ON FUNCTION fn_event_input_fingerprint(TEXT, TEXT) IS
  'ADR-108 §4–§5: a hash of everything the ingestion of one event reads (schema, roster, the event''s registrations, the season''s scoring settings and lock, the event row), by person, never by id. {fingerprint, parts}. With p_as_code, the part event hashes that code in place of the code of the row (I129: the gate compares a renamed event).';

REVOKE ALL ON FUNCTION fn_event_input_fingerprint(TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_event_input_fingerprint(TEXT, TEXT) TO service_role;

-- ---------------------------------------------------------------------------
-- 2. fn_ingest_run_open writes the code that the input hashed
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_ingest_run_open(
  p_event_code        TEXT,
  p_environment       TEXT,
  p_git_commit        TEXT,
  p_season_end_year   INT,
  p_url_event         TEXT,
  p_run_url           TEXT DEFAULT NULL,
  p_override_sha256   TEXT DEFAULT NULL,
  p_prior_fingerprint TEXT DEFAULT NULL)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_input JSONB;
  v_id    BIGINT;
BEGIN
  v_input := fn_event_input_fingerprint(p_event_code);

  INSERT INTO tbl_ingest_run (txt_event_code, txt_environment, txt_git_commit, txt_run_url, int_season_end_year,
                              url_event, txt_override_sha256, txt_input_fingerprint, jsonb_input_parts,
                              jsonb_roster_before, txt_prior_fingerprint, txt_input_event_code)
  VALUES (p_event_code, p_environment, p_git_commit, p_run_url, p_season_end_year,
          p_url_event, p_override_sha256, v_input->>'fingerprint', v_input->'parts',
          fn_roster_snapshot(), p_prior_fingerprint, p_event_code)
  RETURNING id_ingest_run INTO v_id;

  UPDATE tbl_ingest_run
     SET txt_status = 'ABANDONED', ts_finished = now(),
         txt_error = format('run %s of the same event started before this one finished', v_id)
   WHERE txt_event_code = p_event_code AND txt_environment = p_environment
     AND txt_status = 'RUNNING' AND id_ingest_run <> v_id;

  RETURN v_id;
END;
$$;

COMMENT ON FUNCTION fn_ingest_run_open(TEXT, TEXT, TEXT, INT, TEXT, TEXT, TEXT, TEXT) IS
  'ADR-108 §4, ADR-119 §3 (G17): open a RUNNING tbl_ingest_run row before the ingestion writes, with the prior the run starts from and the code that its input hashed (I129); abandons an older RUNNING row of the same event and environment. Returns its id.';

REVOKE ALL ON FUNCTION fn_ingest_run_open(TEXT, TEXT, TEXT, INT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ingest_run_open(TEXT, TEXT, TEXT, INT, TEXT, TEXT, TEXT, TEXT) TO service_role;

-- ---------------------------------------------------------------------------
-- 3. fn_mirror_events_to_prod: the definition of
--    20261129000001_ftl_api_ledger_and_kept_events_list.sql with p_dry_run and
--    the changed events (Q2 A; I130). It returns each changed event with its
--    counts. With p_dry_run TRUE it does each write, then raises
--    MIRROR_DRY_RUN_OK <result>, and each write rolls back. The function with
--    three arguments goes first: with both, a call with three arguments is
--    ambiguous. The rest is unchanged.
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS fn_mirror_events_to_prod(JSONB, JSONB, JSONB);

CREATE OR REPLACE FUNCTION public.fn_mirror_events_to_prod(p_creates jsonb DEFAULT '[]'::jsonb, p_updates jsonb DEFAULT '[]'::jsonb, p_deletes jsonb DEFAULT '[]'::jsonb, p_dry_run boolean DEFAULT false)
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
  -- I130: each changed event (its ID, its code before and after, the names of
  -- its changed fields), and the codes before the rename staging parks them.
  v_changed        JSONB := '[]'::JSONB;
  v_codes          JSONB;
  v_fields         JSONB;
  v_result         JSONB;
BEGIN
  SELECT COALESCE(jsonb_object_agg(e.id_event::TEXT, e.txt_code), '{}'::JSONB)
    INTO v_codes
    FROM tbl_event e
   WHERE e.id_event IN (SELECT (je ->> 'id_event')::INT FROM jsonb_array_elements(p_updates) je);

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
        -- I130: the names of the changed fields. A renamed row is parked above,
        -- so its code counts as changed, and its code before comes from v_codes.
        SELECT COALESCE(jsonb_agg(n.key ORDER BY n.key), '[]'::JSONB)
          INTO v_fields
          FROM jsonb_each(to_jsonb(v_next) - 'ts_updated') n
         WHERE n.value IS DISTINCT FROM (to_jsonb(v_cur) - 'ts_updated') -> n.key;
        v_changed := v_changed || jsonb_build_array(jsonb_build_object(
          'id_event', v_id_event, 'code_before', v_codes ->> v_id_event::TEXT,
          'code_after', v_next.txt_code, 'fields', v_fields));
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

  v_result := jsonb_build_object(
    'created', v_created,
    'updated', v_updated,
    'deleted', v_deleted,
    'delete_skipped', v_delete_skipped,
    'changed', v_changed
  );
  -- I130: a dry run does each write, then raises its result, and PostgreSQL
  -- rolls back each write (the way of PROMOTE_DRY_RUN_OK).
  IF p_dry_run THEN
    RAISE EXCEPTION 'MIRROR_DRY_RUN_OK %', v_result::TEXT;
  END IF;
  RETURN v_result;
END;
$function$;

COMMENT ON FUNCTION fn_mirror_events_to_prod(JSONB, JSONB, JSONB, BOOLEAN) IS
  'ADR-081, ADR-118: copy the event rows of the active season from CERT to PROD, by id_event; returns {created, updated, deleted, delete_skipped, changed}, each changed event with its code before and after and the names of its changed fields. With p_dry_run, it raises MIRROR_DRY_RUN_OK <result> and writes nothing (I130).';

REVOKE EXECUTE ON FUNCTION fn_mirror_events_to_prod(JSONB, JSONB, JSONB, BOOLEAN) FROM anon, PUBLIC;
GRANT EXECUTE ON FUNCTION fn_mirror_events_to_prod(JSONB, JSONB, JSONB, BOOLEAN) TO authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 4. fn_promote_event_apply: the definition of
--    20261129000001_ftl_api_ledger_and_kept_events_list.sql with one change
--    (Q4 A; I132). The replay sends the code that the CERT run hashed as the
--    key as_code of p_expected_inputs when it differs from the code on PROD,
--    and PROD's part event then hashes that code. The arguments stay, so an
--    apply before this migration ignores the key, as before. The rest is
--    unchanged, and CREATE OR REPLACE keeps the grants.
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
    -- I132 (Q4 A): with the key as_code, the part event of PROD hashes the code
    -- that the CERT run hashed: a rename alone is no difference.
    v_parts := fn_event_input_fingerprint(p_event_code, p_expected_inputs->>'as_code')->'parts';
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
  'ADR-108 §6, ADR-113, ADR-119 §3: a planned ingestion (result slots 2-5 included) applied in one transaction, on CERT by the ingest and on PROD by promote; deletes the event''s tournaments the plan does not name (D4) and never empties an event; raises on any input, prior or result difference; a NULL expected fingerprint is computed and returned; a dry run always raises PROMOTE_DRY_RUN_OK <fingerprint>; when the target already holds the expected result, fencers and results are skipped and only the event''s record (links under their tier, the listings read, its weapons) is written; the operation set_event_weapons writes the weapons and the code of the event (Q18 B), and the apply then follows the new code: its fingerprint, its dry run and the event it returns. With the key as_code of p_expected_inputs, PROD''s part event hashes that code: the code that the CERT run hashed (I132).';

-- ---------------------------------------------------------------------------
-- 5. The code that the input of a run hashed. The last statement: no other
--    statement runs while the ALTER TABLE holds its lock.
-- ---------------------------------------------------------------------------
ALTER TABLE tbl_ingest_run ADD COLUMN IF NOT EXISTS txt_input_event_code TEXT;
