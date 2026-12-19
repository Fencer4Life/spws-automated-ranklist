-- =============================================================================
-- The participation list of an event (FR-196)
-- =============================================================================
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 2 (rev 2, signed by the user in chat on 19 December 2026, "Sign"),
-- with D1 = A and D2 = A of doc/plans/participation-list-source-facts-2026-12-19.html
-- (signed 19 December 2026: "D1 = A, store them as DNS", "D2 = A").
--
-- The ingest stores one pair for each fencer and weapon that the Fencing Time
-- API gives for an event with our registration on on PROD: the name, the
-- country, the gender, the age category and a mark. It holds no fencer link and
-- no birth year. The revenue report of release 3 is its only reader.
--
-- 1. tbl_event_participant: one row for each event, weapon and key (the folded
--    name and the country). Row security on, no right for a visitor or a
--    signed-in administrator.
-- 2. tbl_event_registration_on_prod: the registration switch of PROD that the
--    refresh read (D2 A). The switch of CERT itself is off by design
--    (migration 20260902000002), so the refresh writes this fact and no switch.
-- 3. fn_replace_event_participants(event, rows) and
--    fn_set_event_registration_on_prod(code, on): service role only.
-- 4. fn_promote_event_apply: the definition of
--    20261222000001_ingest_links_entry_to_fencer.sql section 2 with the
--    operation replace_event_participants {op, id_event, rows}, in the skip list
--    and in the CASE, and the comment. CREATE OR REPLACE keeps the grants.
--
-- Rev 4 of the plan (signed 19 December 2026, "Sign rev 4 and the three
-- amendments"): each pair keeps the Fencing Time status (txt_ftl_status).
--
-- pgTAP: supabase/tests/165_event_participant.sql (PLIST.20-30, 35, 39).
-- pytest: python/tests/test_participation_list.py, test_ingest_participation.py,
-- test_promotion_refresh.py, test_content_reader.py, test_content_validation.py.
-- =============================================================================

-- 1 · The list ----------------------------------------------------------------

CREATE TABLE IF NOT EXISTS tbl_event_participant (
  id_event_participant BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  id_event             INT NOT NULL REFERENCES tbl_event (id_event) ON DELETE CASCADE,
  enum_weapon          enum_weapon_type NOT NULL,
  txt_name             TEXT NOT NULL,
  txt_country          TEXT,
  enum_gender          enum_gender_type,
  enum_age_category    enum_age_category,
  txt_mark             TEXT CONSTRAINT ck_event_participant_mark
                         CHECK (txt_mark IN ('DNF', 'DNQ', 'DNS', 'EXCLUDED')),
  bool_counted         BOOLEAN GENERATED ALWAYS AS (txt_mark IS NULL OR txt_mark IN ('DNF', 'DNQ')) STORED,
  -- Rev 4: the status of Fencing Time of a fencer with no result row in an entry.
  txt_ftl_status       TEXT CONSTRAINT ck_event_participant_ftl_status
                         CHECK (txt_ftl_status IN ('Scratched', 'CheckedIn')),
  txt_key              TEXT NOT NULL,
  txt_source_url       TEXT,
  ts_written           TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_event_participant UNIQUE (id_event, enum_weapon, txt_key)
);

COMMENT ON TABLE tbl_event_participant IS
  'FR-196: the participation list of an event: one pair for each fencer and weapon that the Fencing Time API gave (the key is the folded name and the country). txt_mark: none for a place, DNF, DNQ, DNS (also a fencer of the source with no result row) or EXCLUDED; bool_counted: no mark, DNF or DNQ. txt_ftl_status (rev 4): Scratched for a pair with a scratched row and no result in that entry, also when the pair is counted; CheckedIn for a checked-in fencer with no result in the weapon. No fencer link, no birth year. Written only by fn_replace_event_participants; only the service role reads it.';

ALTER TABLE tbl_event_participant ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_event_participant FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, DELETE ON tbl_event_participant TO service_role;

-- 2 · The fact of PROD --------------------------------------------------------

CREATE TABLE IF NOT EXISTS tbl_event_registration_on_prod (
  id_event     INT PRIMARY KEY REFERENCES tbl_event (id_event) ON DELETE CASCADE,
  bool_on_prod BOOLEAN NOT NULL,
  ts_read      TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE tbl_event_registration_on_prod IS
  'FR-196 (D2 A): the registration switch of the event on PROD, as the refresh read it before an ingest. The ingest writes the participation list only when it is on. The switch of this database (bool_use_spws_registration) does not change: it is off on CERT by design. No row on PROD and LOCAL, where the event''s own switch is PROD''s.';

ALTER TABLE tbl_event_registration_on_prod ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_event_registration_on_prod FROM PUBLIC, anon, authenticated;
GRANT SELECT ON tbl_event_registration_on_prod TO service_role;

-- 3 · The write functions -----------------------------------------------------

CREATE OR REPLACE FUNCTION fn_replace_event_participants(p_id_event INT, p_rows JSONB)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_n INT;
BEGIN
  IF p_id_event IS NULL OR NOT EXISTS (SELECT 1 FROM tbl_event WHERE id_event = p_id_event) THEN
    RAISE EXCEPTION 'EVENT_NOT_FOUND: %', p_id_event;
  END IF;
  IF jsonb_typeof(COALESCE(p_rows, '[]'::JSONB)) <> 'array' THEN
    RAISE EXCEPTION 'PARTICIPANTS_NOT_A_LIST: %', jsonb_typeof(p_rows);
  END IF;
  DELETE FROM tbl_event_participant WHERE id_event = p_id_event;
  INSERT INTO tbl_event_participant (id_event, enum_weapon, txt_name, txt_country, enum_gender,
                                     enum_age_category, txt_mark, txt_ftl_status, txt_key, txt_source_url)
  SELECT p_id_event, x.weapon::enum_weapon_type, x.name, NULLIF(btrim(x.country), ''),
         NULLIF(x.gender, '')::enum_gender_type, NULLIF(x.category, '')::enum_age_category,
         NULLIF(x.mark, ''), NULLIF(x.status, ''), x.key, NULLIF(x.url, '')
    FROM jsonb_to_recordset(COALESCE(p_rows, '[]'::JSONB))
      AS x(weapon TEXT, name TEXT, country TEXT, gender TEXT, category TEXT, mark TEXT, status TEXT, key TEXT, url TEXT);
  GET DIAGNOSTICS v_n = ROW_COUNT;
  RETURN v_n;
END;
$$;

COMMENT ON FUNCTION fn_replace_event_participants(INT, JSONB) IS
  'FR-196: replace the participation list of one event with the rows given ({weapon, name, country, gender, category, mark, status, key, url}) in one transaction; returns the count. The plan operation replace_event_participants calls it inside fn_promote_event_apply; the LOCAL mirror calls it with the list of PROD.';

REVOKE ALL ON FUNCTION fn_replace_event_participants(INT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_replace_event_participants(INT, JSONB) TO service_role;

CREATE OR REPLACE FUNCTION fn_set_event_registration_on_prod(p_event_code TEXT, p_on BOOLEAN)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_id INT := (SELECT id_event FROM tbl_event WHERE txt_code = p_event_code);
BEGIN
  IF v_id IS NULL THEN
    RAISE EXCEPTION 'EVENT_NOT_FOUND: %', p_event_code;
  END IF;
  INSERT INTO tbl_event_registration_on_prod (id_event, bool_on_prod)
  VALUES (v_id, COALESCE(p_on, FALSE))
  ON CONFLICT (id_event) DO UPDATE SET bool_on_prod = EXCLUDED.bool_on_prod, ts_read = now();
  RETURN jsonb_build_object('event', p_event_code, 'on_prod', COALESCE(p_on, FALSE));
END;
$$;

COMMENT ON FUNCTION fn_set_event_registration_on_prod(TEXT, BOOLEAN) IS
  'FR-196 (D2 A): keep the registration switch of PROD that the refresh read as a fact of this database, one row for each event. The switch of this database does not change.';

REVOKE ALL ON FUNCTION fn_set_event_registration_on_prod(TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_set_event_registration_on_prod(TEXT, BOOLEAN) TO service_role;

-- 4 · The apply runs the operation --------------------------------------------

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
  v_linked   INT := 0;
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
        WHERE o->>'op' IN ('update_fencer_birth_year', 'add_fencer_alias')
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
                                                     'set_event_ingest_sources', 'set_event_weapons',
                                                     'link_event_registrations', 'replace_event_participants');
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
    WHEN 'add_fencer_alias' THEN
      -- ADR-129 §1 step 4: the printed name of a same-person fuzzy link, as an
      -- alias of the fencer. fn_update_fencer_aliases ignores an alias already
      -- there; a fencer that is not there refuses the plan.
      IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = (v_op->>'id_fencer')::INT) THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_FENCER: an alias for fencer %, who is not there', v_op->>'id_fencer';
      END IF;
      IF NULLIF(btrim(COALESCE(v_op->>'alias', '')), '') IS NULL THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_ALIAS: an empty alias for fencer %', v_op->>'id_fencer';
      END IF;
      PERFORM fn_update_fencer_aliases((v_op->>'id_fencer')::INT, v_op->>'alias');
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
    WHEN 'replace_event_participants' THEN
      -- FR-196: the participation list of the event, written whole. A record
      -- operation: it runs on a skip too, and it changes no result.
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: a participation list of event %, not %', v_op->>'id_event', v_event.id_event;
      END IF;
      PERFORM fn_replace_event_participants(v_event.id_event, COALESCE(v_op->'rows', '[]'::JSONB));
    WHEN 'link_event_registrations' THEN
      -- FR-198: the operation names the event and no entry (the entry ids of
      -- CERT and PROD differ). The function decides each link on this database.
      IF (v_op->>'id_event')::INT IS DISTINCT FROM v_event.id_event THEN
        RAISE EXCEPTION 'PROMOTE_PLAN_EVENT: entries of event %, not %', v_op->>'id_event', v_event.id_event;
      END IF;
      v_linked := v_linked + fn_link_event_registrations(v_event.id_event);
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
                                        'tournaments', v_refs, 'linked', v_linked)::TEXT;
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
    'linked', v_linked,
    'status', p_status);
END;
$$;

COMMENT ON FUNCTION fn_promote_event_apply(TEXT, JSONB, TEXT, JSONB, TEXT, TEXT, BOOLEAN) IS
  'ADR-108 §6, ADR-113, ADR-119 §3: a planned ingestion (result slots 2-5 included) applied in one transaction, on CERT by the ingest and on PROD by promote; deletes the event''s tournaments the plan does not name (D4) and never empties an event; raises on any input, prior or result difference; a NULL expected fingerprint is computed and returned; a dry run always raises PROMOTE_DRY_RUN_OK <fingerprint>; when the target already holds the expected result, fencers and results are skipped and only the event''s record (links under their tier, the listings read, its weapons) is written; the operation set_event_weapons writes the weapons and the code of the event (Q18 B), and the apply then follows the new code: its fingerprint, its dry run and the event it returns. With the key as_code of p_expected_inputs, PROD''s part event hashes that code: the code that the CERT run hashed (I132). The operation add_fencer_alias writes the printed name of a same-person fuzzy link as an alias of the fencer (ADR-129 §1 step 4). The operation link_event_registrations writes the fencer into each open entry of the event that has one starter with the same name, gender and birth year (FR-198); it runs on a skip too, and the answer gives the count of linked entries (key linked). The operation replace_event_participants writes the participation list of the event (FR-196); it runs on a skip too.';
