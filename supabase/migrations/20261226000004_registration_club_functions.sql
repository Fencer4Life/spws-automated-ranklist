-- =============================================================================
-- FR-199 — the functions that read or write the club of an entry
-- (plan doc/plans/club-in-registration-form-plan-2026-12-20.html rev 3, signed
-- 2026-12-20). The club table and the column tbl_registration.id_club come from
-- 20261226000001 and 20261226000003.
--
-- 4. The three write functions store the club ID and no club text.
-- 5. The row copy and the fingerprint of an event carry the club ID.
-- 6. fn_ftl_export_entries gives the short name of the club.
-- 7. fn_registration_name_suggestions gives the club of the newest entry.
-- 8. The constraint of 20261226000003 is validated.
--
-- The column tbl_registration.txt_club stays, with the texts of before this
-- release. No function writes it now. A later release removes it (decision D14).
-- =============================================================================

SET lock_timeout = '2s';

COMMENT ON COLUMN tbl_registration.id_club IS
  'FR-199: the club that the fencer represents at this event, a club of tbl_fencing_club. NULL: no club.';

CREATE INDEX IF NOT EXISTS tbl_registration_id_club_idx ON tbl_registration (id_club) WHERE id_club IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 4. The three write functions get p_id_club. A new parameter needs a new
--    function, so each old one is dropped first.
-- ---------------------------------------------------------------------------
DROP FUNCTION fn_create_registration(INT, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], INT, TEXT, TEXT, UUID, TEXT, TEXT);

-- pgt-ignore-start plpgsql_check: p_club stays for a page of the release before this one and is not stored (rule R9); the release that removes txt_club removes it
CREATE FUNCTION fn_create_registration(p_event integer, p_surname text, p_first_name text, p_gender enum_gender_type, p_birth_year smallint, p_weapons enum_weapon_type[], p_id_fencer integer DEFAULT NULL::integer, p_email_hash text DEFAULT NULL::text, p_consent_version text DEFAULT NULL::text, p_edit_token uuid DEFAULT NULL::uuid, p_club text DEFAULT NULL::text, p_country text DEFAULT NULL::text, p_id_club integer DEFAULT NULL::integer)
 RETURNS integer
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path = public
AS $$
-- FR-199: p_id_club is the club of the entry, a club of tbl_fencing_club. p_club
-- stays for a page of the release before, and the function does not store it (rule R9).
DECLARE
  v_id      INT;
  v_cutoff  DATE;
BEGIN
  SELECT COALESCE(dt_registration_deadline, dt_start) INTO v_cutoff
  FROM tbl_event WHERE id_event = p_event;

  IF v_cutoff IS NOT NULL AND now()::date > v_cutoff THEN
    RAISE EXCEPTION 'Registration window closed for event %', p_event;
  END IF;

  IF p_id_fencer IS NULL THEN
    -- Unmatched. A MATCHED row for this same declared identity means the
    -- lookup blipped rather than the entrant being new — update that row and
    -- keep its fencer link rather than writing an unlinked twin beside it.
    UPDATE tbl_registration SET
      txt_surname          = p_surname,
      txt_first_name       = p_first_name,
      enum_gender          = p_gender,
      arr_weapons          = p_weapons,
      id_club              = COALESCE(p_id_club, id_club),
      txt_country          = COALESCE(p_country, txt_country),
      txt_email_hash       = COALESCE(p_email_hash, txt_email_hash),
      ts_consent           = COALESCE(
                               CASE WHEN p_consent_version IS NOT NULL THEN now() END,
                               ts_consent),
      txt_consent_version  = COALESCE(p_consent_version, txt_consent_version),
      uuid_edit_token      = COALESCE(p_edit_token, uuid_edit_token)
    WHERE id_registration = (
      SELECT id_registration FROM tbl_registration
       WHERE id_event = p_event
         AND id_fencer IS NOT NULL
         AND upper(btrim(txt_surname))    = upper(btrim(p_surname))
         AND upper(btrim(txt_first_name)) = upper(btrim(p_first_name))
         AND int_birth_year               = p_birth_year
       ORDER BY id_registration
       LIMIT 1)
    RETURNING id_registration INTO v_id;

    IF v_id IS NOT NULL THEN
      RETURN v_id;
    END IF;

    INSERT INTO tbl_registration (
      id_event, id_fencer, txt_surname, txt_first_name, enum_gender,
      int_birth_year, arr_weapons, id_club, txt_country, txt_email_hash,
      ts_consent, txt_consent_version, uuid_edit_token
    ) VALUES (
      p_event, NULL, p_surname, p_first_name, p_gender,
      p_birth_year, p_weapons, p_id_club, p_country, p_email_hash,
      CASE WHEN p_consent_version IS NOT NULL THEN now() END, p_consent_version,
      COALESCE(p_edit_token, gen_random_uuid())
    )
    ON CONFLICT (
      id_event,
      upper(btrim(txt_surname)),
      upper(btrim(txt_first_name)),
      int_birth_year
    ) WHERE id_fencer IS NULL DO UPDATE SET
      txt_surname          = EXCLUDED.txt_surname,
      txt_first_name       = EXCLUDED.txt_first_name,
      enum_gender          = EXCLUDED.enum_gender,
      arr_weapons          = EXCLUDED.arr_weapons,
      id_club              = COALESCE(EXCLUDED.id_club, tbl_registration.id_club),
      txt_country          = COALESCE(EXCLUDED.txt_country, tbl_registration.txt_country),
      txt_email_hash       = COALESCE(EXCLUDED.txt_email_hash, tbl_registration.txt_email_hash),
      ts_consent           = COALESCE(EXCLUDED.ts_consent, tbl_registration.ts_consent),
      txt_consent_version  = COALESCE(EXCLUDED.txt_consent_version, tbl_registration.txt_consent_version),
      -- Rotate to the caller's handle. Only a caller that actually supplied one
      -- rotates it, so an older bundle re-submitting cannot wipe a live handle.
      uuid_edit_token      = COALESCE(p_edit_token, tbl_registration.uuid_edit_token)
    RETURNING id_registration INTO v_id;
  ELSE
    -- Matched. Absorb the unmatched twin first (see 20260828000002).
    IF EXISTS (
      SELECT 1 FROM tbl_registration
       WHERE id_event = p_event AND id_fencer = p_id_fencer
    ) THEN
      DELETE FROM tbl_registration
       WHERE id_event = p_event
         AND id_fencer IS NULL
         AND upper(btrim(txt_surname))    = upper(btrim(p_surname))
         AND upper(btrim(txt_first_name)) = upper(btrim(p_first_name))
         AND int_birth_year               = p_birth_year;
    ELSE
      UPDATE tbl_registration
         SET id_fencer = p_id_fencer
       WHERE id_event = p_event
         AND id_fencer IS NULL
         AND upper(btrim(txt_surname))    = upper(btrim(p_surname))
         AND upper(btrim(txt_first_name)) = upper(btrim(p_first_name))
         AND int_birth_year               = p_birth_year;
    END IF;

    INSERT INTO tbl_registration (
      id_event, id_fencer, txt_surname, txt_first_name, enum_gender,
      int_birth_year, arr_weapons, id_club, txt_country, txt_email_hash,
      ts_consent, txt_consent_version, uuid_edit_token
    ) VALUES (
      p_event, p_id_fencer, p_surname, p_first_name, p_gender,
      p_birth_year, p_weapons, p_id_club, p_country, p_email_hash,
      CASE WHEN p_consent_version IS NOT NULL THEN now() END, p_consent_version,
      COALESCE(p_edit_token, gen_random_uuid())
    )
    ON CONFLICT (id_event, id_fencer) DO UPDATE SET
      txt_surname          = EXCLUDED.txt_surname,
      txt_first_name       = EXCLUDED.txt_first_name,
      enum_gender          = EXCLUDED.enum_gender,
      int_birth_year       = EXCLUDED.int_birth_year,
      arr_weapons          = EXCLUDED.arr_weapons,
      id_club              = COALESCE(EXCLUDED.id_club, tbl_registration.id_club),
      txt_country          = COALESCE(EXCLUDED.txt_country, tbl_registration.txt_country),
      ts_consent           = COALESCE(EXCLUDED.ts_consent, tbl_registration.ts_consent),
      txt_consent_version  = COALESCE(EXCLUDED.txt_consent_version, tbl_registration.txt_consent_version),
      -- Rotate to the caller's handle. Only a caller that actually supplied one
      -- rotates it, so an older bundle re-submitting cannot wipe a live handle.
      uuid_edit_token      = COALESCE(p_edit_token, tbl_registration.uuid_edit_token)
    RETURNING id_registration INTO v_id;
  END IF;

  RETURN v_id;
END;
$$;
-- pgt-ignore-end plpgsql_check
REVOKE ALL ON FUNCTION fn_create_registration(INT, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], INT, TEXT, TEXT, UUID, TEXT, TEXT, INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_create_registration(INT, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], INT, TEXT, TEXT, UUID, TEXT, TEXT, INT) TO anon, authenticated, service_role;

DROP FUNCTION fn_update_registration(INT, UUID, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], TEXT, TEXT);

-- pgt-ignore-start plpgsql_check: p_club stays for a page of the release before this one and is not stored (rule R9); the release that removes txt_club removes it
CREATE FUNCTION fn_update_registration(p_id_registration integer, p_edit_token uuid, p_surname text, p_first_name text, p_gender enum_gender_type, p_birth_year smallint, p_weapons enum_weapon_type[], p_club text DEFAULT NULL::text, p_country text DEFAULT NULL::text, p_id_club integer DEFAULT NULL::integer)
 RETURNS integer
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path = public
AS $$
DECLARE
  v_event   INT;
  v_cutoff  DATE;
BEGIN
  IF p_edit_token IS NULL THEN
    RAISE EXCEPTION 'Edit token required';
  END IF;

  -- Verify the capability and locate the event in one step. A wrong token and
  -- a non-existent row are deliberately indistinguishable to the caller.
  SELECT id_event INTO v_event
  FROM tbl_registration
  WHERE id_registration = p_id_registration
    AND uuid_edit_token = p_edit_token;

  IF v_event IS NULL THEN
    RAISE EXCEPTION 'Registration not found or edit token invalid';
  END IF;

  SELECT COALESCE(dt_registration_deadline, dt_start) INTO v_cutoff
  FROM tbl_event WHERE id_event = v_event;

  IF v_cutoff IS NOT NULL AND now()::date > v_cutoff THEN
    RAISE EXCEPTION 'Registration window closed for event %', v_event;
  END IF;

  -- Consent is deliberately untouched: it was given at submission, and
  -- correcting a typo is not a new consent event.
  BEGIN
    UPDATE tbl_registration SET
      txt_surname    = p_surname,
      txt_first_name = p_first_name,
      enum_gender    = p_gender,
      int_birth_year = p_birth_year,
      arr_weapons    = p_weapons,
      -- FR-199: the club of the entry is set as given, and no club clears it.
      -- p_club is not stored (rule R9).
      id_club        = p_id_club,
      -- An old cached page sends no country: the stored one stays.
      txt_country    = COALESCE(p_country, txt_country)
    WHERE id_registration = p_id_registration;
  EXCEPTION WHEN unique_violation THEN
    -- The corrected identity is already held by another entry at this event.
    -- Fail loudly: silently merging would destroy one of two real declarations.
    RAISE EXCEPTION 'Another registration for this event already declares that identity';
  END;

  RETURN p_id_registration;
END;
$$;
-- pgt-ignore-end plpgsql_check
REVOKE ALL ON FUNCTION fn_update_registration(INT, UUID, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], TEXT, TEXT, INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_update_registration(INT, UUID, TEXT, TEXT, enum_gender_type, SMALLINT, enum_weapon_type[], TEXT, TEXT, INT) TO anon, authenticated, service_role;

DROP FUNCTION fn_update_registration_as_admin(INT, TEXT, TEXT, enum_gender_type, INT, enum_weapon_type[], TEXT, TEXT);

-- pgt-ignore-start plpgsql_check: p_club stays for a page of the release before this one and is not stored (rule R9); the release that removes txt_club removes it
CREATE FUNCTION fn_update_registration_as_admin(p_id_registration integer, p_surname text, p_first_name text, p_gender enum_gender_type, p_birth_year integer, p_weapons enum_weapon_type[], p_club text, p_country text, p_id_club integer DEFAULT NULL::integer)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path = public, pg_temp
AS $$
DECLARE
  v_old     tbl_registration%ROWTYPE;
  v_country TEXT := NULLIF(btrim(p_country), '');
  v_season  INT;
BEGIN
  IF COALESCE(auth.role(), '') <> 'authenticated' THEN
    RAISE EXCEPTION 'REG_ADMIN_ONLY: only a signed-in administrator edits an entry'
      USING ERRCODE = '42501';
  END IF;

  SELECT * INTO v_old FROM tbl_registration WHERE id_registration = p_id_registration FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Registration % not found', p_id_registration USING ERRCODE = 'P0002';
  END IF;

  UPDATE tbl_registration
     SET txt_surname    = CASE WHEN v_old.id_fencer IS NULL THEN COALESCE(p_surname, txt_surname) ELSE txt_surname END,
         txt_first_name = CASE WHEN v_old.id_fencer IS NULL THEN COALESCE(p_first_name, txt_first_name) ELSE txt_first_name END,
         enum_gender    = p_gender,
         int_birth_year = p_birth_year,
         arr_weapons    = p_weapons,
         -- FR-199: p_club is not stored (rule R9).
         id_club        = p_id_club,
         txt_country    = v_country
   WHERE id_registration = p_id_registration;

  IF v_old.id_fencer IS NULL THEN
    RETURN;
  END IF;

  IF p_birth_year IS DISTINCT FROM v_old.int_birth_year THEN
    PERFORM fn_update_fencer_birth_year(v_old.id_fencer, p_birth_year, FALSE);
  END IF;

  IF p_gender IS DISTINCT FROM v_old.enum_gender THEN
    PERFORM fn_update_fencer_gender(v_old.id_fencer, p_gender);
  END IF;

  IF v_country IS NOT NULL AND v_country IS DISTINCT FROM v_old.txt_country THEN
    SELECT id_season INTO v_season FROM tbl_event WHERE id_event = v_old.id_event;
    INSERT INTO tbl_fencer_nationality (id_fencer, id_season, txt_country, id_result_first, enum_source)
    VALUES (v_old.id_fencer, v_season, v_country, NULL, 'ADMIN')
    ON CONFLICT (id_fencer, id_season) DO UPDATE
       SET txt_country     = EXCLUDED.txt_country,
           id_result_first = NULL,
           enum_source     = 'ADMIN',
           ts_updated      = NOW();
  END IF;
END;
$$;
-- pgt-ignore-end plpgsql_check
REVOKE ALL ON FUNCTION fn_update_registration_as_admin(INT, TEXT, TEXT, enum_gender_type, INT, enum_weapon_type[], TEXT, TEXT, INT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fn_update_registration_as_admin(INT, TEXT, TEXT, enum_gender_type, INT, enum_weapon_type[], TEXT, TEXT, INT) TO authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 5. The path from PROD to CERT carries the club ID: the row copy of an event
--    and the fingerprint of what the ingest reads.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_replace_event_registrations(p_event_code text, p_rows jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path = public
AS $$
DECLARE
  v_event    INT;
  v_bad      TEXT;
  v_deleted  INT;
  v_inserted INT;
BEGIN
  SELECT id_event INTO v_event FROM tbl_event WHERE txt_code = p_event_code;
  IF v_event IS NULL THEN
    RAISE EXCEPTION 'REG_EVENT_UNKNOWN: %', p_event_code;
  END IF;

  SELECT string_agg(DISTINCT x->>'id_fencer', ', ') INTO v_bad
    FROM jsonb_array_elements(COALESCE(p_rows, '[]'::JSONB)) x
   WHERE x->>'id_fencer' IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM tbl_fencer f WHERE f.id_fencer = (x->>'id_fencer')::INT);
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'REG_FENCER_UNKNOWN: % (align fencer ids before copying registrations)', v_bad;
  END IF;

  DELETE FROM tbl_registration WHERE id_event = v_event;
  GET DIAGNOSTICS v_deleted = ROW_COUNT;

  INSERT INTO tbl_registration (id_event, id_fencer, txt_surname, txt_first_name, enum_gender,
                                int_birth_year, arr_weapons, txt_ftl_name, txt_club, txt_country, txt_name_source, id_club)
  SELECT v_event, r.id_fencer, r.txt_surname, r.txt_first_name, r.enum_gender,
         r.int_birth_year, r.arr_weapons, r.txt_ftl_name, r.txt_club, r.txt_country,
         COALESCE(r.txt_name_source, 'TYPED'), r.id_club
    FROM jsonb_populate_recordset(NULL::tbl_registration, COALESCE(p_rows, '[]'::JSONB)) r;
  GET DIAGNOSTICS v_inserted = ROW_COUNT;

  RETURN jsonb_build_object('deleted', v_deleted, 'inserted', v_inserted);
END;
$$;

CREATE OR REPLACE FUNCTION fn_event_input_fingerprint(p_event_code text, p_as_code text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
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
                       'ftl_name', r.txt_ftl_name, 'club', r.txt_club, 'id_club', r.id_club,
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

-- ---------------------------------------------------------------------------
-- 6. The export of the organizer gives the short name of the club.
-- ---------------------------------------------------------------------------
DROP FUNCTION fn_ftl_export_entries(INT, UUID);

CREATE FUNCTION fn_ftl_export_entries(p_id_event integer, p_token uuid)
 RETURNS TABLE(txt_surname text, txt_first_name text, enum_gender enum_gender_type, enum_age_category enum_age_category, enum_weapon enum_weapon_type, int_order integer, int_rank integer, num_rank_points numeric, txt_country text, txt_ranking text, ts_ranking_read timestamp with time zone, txt_club text)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path = public
AS $$
DECLARE
  v_end_year INT;
  v_ranking  TEXT;
  v_read     TIMESTAMPTZ;
BEGIN
  -- No token, no data: a stale link looks empty, not broken.
  IF NOT COALESCE(fn_ftl_export_token_valid(p_token), FALSE) THEN
    RETURN;
  END IF;

  SELECT EXTRACT(YEAR FROM s.dt_end)::INT,
         CASE WHEN o.txt_code = 'EVF' THEN 'EVF' ELSE 'SPWS' END
    INTO v_end_year, v_ranking
    FROM tbl_event e
    JOIN tbl_season s ON s.id_season = e.id_season
    JOIN tbl_organizer o ON o.id_organizer = e.id_organizer
   WHERE e.id_event = p_id_event;
  IF v_end_year IS NULL THEN
    RETURN;
  END IF;
  IF v_ranking = 'EVF' THEN
    SELECT max(p.ts_read) INTO v_read FROM tbl_evf_ranking_place p;
  END IF;

  RETURN QUERY
  WITH live AS (
    -- One row per declared weapon. The category comes from tbl_fencer when the
    -- entry is linked (the year our ranking ranks on), else the declared year.
    SELECT r.id_registration AS rid, r.txt_surname AS surname, r.txt_first_name AS first_name,
           r.enum_gender AS gender, w.weapon AS weapon, r.ts_created AS created, r.txt_country AS country,
           -- FR-199 (rules R5, R10): the short name of the club, in Latin letters, and only
           -- from an entry whose consent text names the public results (v1.5 or later).
           CASE WHEN fn_consent_version_at_least(r.txt_consent_version, 'v1.5')
                THEN COALESCE(c.txt_short_name_latin, c.txt_short_name) END AS club,
           fn_age_category(COALESCE(f.int_birth_year, r.int_birth_year)::INT, v_end_year) AS vcat
      FROM tbl_registration r
      LEFT JOIN tbl_fencer f ON f.id_fencer = r.id_fencer
      LEFT JOIN tbl_fencing_club c ON c.id_club = r.id_club
      CROSS JOIN LATERAL unnest(r.arr_weapons) AS w(weapon)
     WHERE r.id_event = p_id_event
  )
  SELECT l.surname, l.first_name, l.gender, l.vcat, l.weapon,
         ROW_NUMBER() OVER (
           PARTITION BY l.weapon, l.gender, l.vcat
           -- Ranked entrants in the ranking order (place, then the ranking own
           -- order inside a shared place, ADR-115); everyone else after them in
           -- the order they entered; the name last, so two downloads agree.
           ORDER BY s.int_rank NULLS LAST, s.int_seed_order NULLS LAST, l.created, l.surname, l.first_name
         )::INT,
         s.int_rank, s.num_rank_points, l.country, v_ranking, v_read, l.club
    FROM live l
    LEFT JOIN fn_event_seed_ranks(p_id_event) s
      ON s.id_registration = l.rid AND s.enum_weapon = l.weapon
   -- A year below the veteran floor has no sub-ranking and no file.
   WHERE l.vcat IS NOT NULL
   ORDER BY l.weapon, l.gender, l.vcat, 6;
END;
$$;
REVOKE ALL ON FUNCTION fn_ftl_export_entries(INT, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_ftl_export_entries(INT, UUID) TO anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 7. The name list under SURNAME gives the club of the newest entry of the
--    person. It gave the club text of the fencer table, which is empty (D9).
-- ---------------------------------------------------------------------------
DROP FUNCTION fn_registration_name_suggestions(INT, TEXT);

CREATE FUNCTION fn_registration_name_suggestions(p_id_event integer, p_typed text)
 RETURNS TABLE(txt_surname text, txt_first_name text, enum_gender enum_gender_type, txt_country text, enum_age_category enum_age_category, txt_club text, txt_source text, bool_entered boolean, id_club integer)
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path = public
AS $$
  WITH q AS (
    SELECT fn_fold_name(p_typed) AS k
  ),
  ev AS (
    SELECT EXTRACT(year FROM s.dt_end)::INT AS end_year
      FROM tbl_event e
      JOIN tbl_season s ON s.id_season = e.id_season
     WHERE e.id_event = p_id_event
  ),
  roster AS (
    SELECT f.txt_surname, f.txt_first_name, f.enum_gender,
           f.txt_nationality AS txt_country,
           fn_age_category(f.int_birth_year::INT, ev.end_year) AS cat,
           f.id_fencer AS id_fencer,
           'ROSTER'::TEXT AS src, 1 AS ord,
           fn_fold_name(f.txt_surname)    AS sk,
           fn_fold_name(f.txt_first_name) AS gk
      FROM tbl_fencer f
      CROSS JOIN ev
  ),
  evf AS (
    SELECT x.txt_surname, x.txt_first_name, x.enum_gender,
           NULLIF(x.txt_country, 'OTH') AS txt_country,
           -- EVF category k is ages 30+10k to 39+10k: the middle age of that span
           -- gives the same category through the one rule (fn_age_category).
           fn_age_category(ev.end_year - (35 + 10 * x.int_category), ev.end_year) AS cat,
           NULL::INT AS id_fencer,
           'EVF'::TEXT AS src, 2 AS ord,
           fn_fold_name(x.txt_surname)    AS sk,
           fn_fold_name(x.txt_first_name) AS gk
      FROM tbl_evf_ranking_fencer x
      CROSS JOIN ev
  ),
  -- Earlier entries of people on no list, newest first per person. The keys
  -- carry their own names (sk, gk, g) so DISTINCT ON never names a column
  -- that is also an output column of this function.
  entry_rows AS (
    SELECT fn_name_without_title(r.txt_surname) AS bare_surname, r.txt_first_name AS given, r.enum_gender AS g,
           r.txt_country AS country,
           fn_age_category(r.int_birth_year::INT, ev.end_year) AS cat,
           fn_fold_name(fn_name_without_title(r.txt_surname)) AS sk,
           fn_fold_name(r.txt_first_name)                     AS gk,
           r.ts_created AS created
      FROM tbl_registration r
      CROSS JOIN ev
     WHERE r.id_fencer IS NULL
  ),
  entry AS (
    SELECT DISTINCT ON (sk, gk, g)
           bare_surname, given, g, country, cat, NULL::INT AS id_fencer, 'ENTRY'::TEXT AS src, 3 AS ord, sk, gk
      FROM entry_rows
     ORDER BY sk, gk, g, created DESC
  ),
  people AS (
    SELECT * FROM roster
    UNION ALL
    SELECT * FROM evf v
     WHERE NOT EXISTS (SELECT 1 FROM roster o
                        WHERE o.sk = v.sk AND o.gk = v.gk AND o.enum_gender = v.enum_gender)
    UNION ALL
    SELECT * FROM entry n
     WHERE NOT EXISTS (SELECT 1 FROM roster o WHERE o.sk = n.sk AND o.gk = n.gk)
       AND NOT EXISTS (SELECT 1 FROM evf v WHERE v.sk = n.sk AND v.gk = n.gk)
  )
,
  top AS (
    SELECT p.txt_surname, p.txt_first_name, p.enum_gender, p.txt_country, p.cat, p.src, p.id_fencer, p.sk, p.gk,
         EXISTS (
           SELECT 1 FROM tbl_registration r
            WHERE r.id_event = p_id_event
              AND fn_fold_name(fn_name_without_title(r.txt_surname)) = p.sk
              AND fn_fold_name(r.txt_first_name) = p.gk
         ) AS entered,
         ROW_NUMBER() OVER (ORDER BY (left(p.sk || ' ' || p.gk, char_length(q.k)) = q.k) DESC, p.ord, p.sk, p.gk) AS pos
    FROM people p
    CROSS JOIN q
    CROSS JOIN ev
   WHERE char_length(q.k) >= 2
     AND (   left(p.sk || ' ' || p.gk, char_length(q.k)) = q.k
          OR left(p.gk || ' ' || p.sk, char_length(q.k)) = q.k)
   ORDER BY (left(p.sk || ' ' || p.gk, char_length(q.k)) = q.k) DESC, p.ord, p.sk, p.gk
   LIMIT 8
  )
  -- FR-199: the club of the newest entry of the person, and only if that entry
  -- has a consent text that names the public results (v1.5 or later).
  SELECT t.txt_surname, t.txt_first_name, t.enum_gender, t.txt_country, t.cat, c.txt_short_name, t.src,
         t.entered, c.id_club
    FROM top t
    LEFT JOIN LATERAL (
      SELECT r.id_club, r.txt_consent_version
        FROM tbl_registration r
       WHERE (t.id_fencer IS NOT NULL AND r.id_fencer = t.id_fencer)
          OR (t.id_fencer IS NULL AND r.id_fencer IS NULL
              AND fn_fold_name(fn_name_without_title(r.txt_surname)) = t.sk
              AND fn_fold_name(r.txt_first_name) = t.gk
              AND r.enum_gender = t.enum_gender)
       ORDER BY r.ts_created DESC, r.id_registration DESC
       LIMIT 1
    ) last ON TRUE
    LEFT JOIN tbl_fencing_club c
      ON c.id_club = last.id_club AND c.bool_active
     AND fn_consent_version_at_least(last.txt_consent_version, 'v1.5')
   ORDER BY t.pos;
$$;
REVOKE ALL ON FUNCTION fn_registration_name_suggestions(INT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_registration_name_suggestions(INT, TEXT) TO anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 8. The link of 20261226000003 is validated. The last statement of this file.
-- ---------------------------------------------------------------------------
ALTER TABLE tbl_registration VALIDATE CONSTRAINT tbl_registration_id_club_fkey;
