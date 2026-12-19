-- =============================================================================
-- The ingest writes the fencer into the entry (FR-198)
-- =============================================================================
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html
-- rev 3, release 4 (signed by the user in chat on 19 December 2026,
-- "Sign rev 3"), decision Q3 A.
--
-- An entry (tbl_registration) that the form wrote has no fencer: the form never
-- asks for one. After the results of the event are in, an open entry gets the
-- fencer of its result when exactly one starter of the event has the same
-- surname (without a title, folded), first name (folded), gender and birth
-- year, and that starter has no other entry of the event. A pair that is not
-- unique in both directions stays open. A linked entry never changes.
--
-- 1. fn_link_event_registrations(id_event) writes the links and returns their
--    count. Only service_role runs it; the apply below calls it.
-- 2. fn_promote_event_apply: the definition of
--    20261215000001_promote_apply_writes_fencer_alias.sql with the operation
--    link_event_registrations {op, id_event}, in the skip list and in the CASE,
--    the count of linked entries in the answer (key linked), and the comment. CREATE OR REPLACE keeps the grants.
--
-- 3-5. D1 A of the build report (signed 19 December 2026, "Sign, D1 = A"): the
--    CERT run record (int_linked_entries, fn_ingest_run_set_linked) and the
--    promote ledger (key linked of fn_ingest_run_promote) keep the count.
--
-- The trigger trg_registration_roster_name then gives the entry the name of
-- the roster, as for an entry that an admin links.
--
-- pgTAP: supabase/tests/164_link_event_registrations.sql (ENTLINK.01-06, 09-11).
-- pytest: python/tests/test_link_event_registrations.py (ENTLINK.07-08, 10, 12).
-- =============================================================================

-- 1 · The links ----------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_link_event_registrations(p_id_event INT)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_n INT;
BEGIN
  WITH open_entry AS (
    SELECT r.id_registration,
           fn_fold_name(fn_name_without_title(r.txt_surname)) AS surname,
           fn_fold_name(r.txt_first_name)                    AS first_name,
           r.enum_gender                                     AS gender,
           r.int_birth_year                                  AS birth_year
      FROM tbl_registration r
     WHERE r.id_event = p_id_event
       AND r.id_fencer IS NULL
  ),
  starter AS (
    SELECT DISTINCT f.id_fencer,
           fn_fold_name(f.txt_surname)    AS surname,
           fn_fold_name(f.txt_first_name) AS first_name,
           f.enum_gender                  AS gender,
           f.int_birth_year               AS birth_year
      FROM tbl_result rs
      JOIN tbl_tournament t ON t.id_tournament = rs.id_tournament
      JOIN tbl_fencer f     ON f.id_fencer = rs.id_fencer
     WHERE t.id_event = p_id_event
       AND NOT EXISTS (SELECT 1 FROM tbl_registration x
                        WHERE x.id_event = p_id_event AND x.id_fencer = f.id_fencer)
  ),
  pair AS (
    SELECT e.id_registration, s.id_fencer
      FROM open_entry e
      JOIN starter s
        ON s.surname = e.surname AND s.first_name = e.first_name
       AND s.gender = e.gender AND s.birth_year = e.birth_year
  ),
  unique_pair AS (
    SELECT p.id_registration, p.id_fencer
      FROM pair p
     WHERE (SELECT count(*) FROM pair q WHERE q.id_registration = p.id_registration) = 1
       AND (SELECT count(*) FROM pair q WHERE q.id_fencer = p.id_fencer) = 1
  )
  UPDATE tbl_registration r
     SET id_fencer = u.id_fencer
    FROM unique_pair u
   WHERE r.id_registration = u.id_registration
     AND r.id_fencer IS NULL;
  GET DIAGNOSTICS v_n = ROW_COUNT;
  RETURN v_n;
END;
$$;

REVOKE ALL ON FUNCTION fn_link_event_registrations(INT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_link_event_registrations(INT) TO service_role;

COMMENT ON FUNCTION fn_link_event_registrations(INT) IS
  'FR-198: writes the fencer into each open entry of the event when exactly one starter of the event (a fencer with a result, with no entry of the event) has the same folded surname without a title, folded first name, gender and birth year, unique in both directions; a linked entry never changes; returns the count of linked entries. The ingest and promote run it through the plan operation link_event_registrations.';

-- 2 · The apply runs the operation --------------------------------------------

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
                                                     'link_event_registrations');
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
  'ADR-108 §6, ADR-113, ADR-119 §3: a planned ingestion (result slots 2-5 included) applied in one transaction, on CERT by the ingest and on PROD by promote; deletes the event''s tournaments the plan does not name (D4) and never empties an event; raises on any input, prior or result difference; a NULL expected fingerprint is computed and returned; a dry run always raises PROMOTE_DRY_RUN_OK <fingerprint>; when the target already holds the expected result, fencers and results are skipped and only the event''s record (links under their tier, the listings read, its weapons) is written; the operation set_event_weapons writes the weapons and the code of the event (Q18 B), and the apply then follows the new code: its fingerprint, its dry run and the event it returns. With the key as_code of p_expected_inputs, PROD''s part event hashes that code: the code that the CERT run hashed (I132). The operation add_fencer_alias writes the printed name of a same-person fuzzy link as an alias of the fencer (ADR-129 §1 step 4). The operation link_event_registrations writes the fencer into each open entry of the event that has one starter with the same name, gender and birth year (FR-198); it runs on a skip too, and the answer gives the count of linked entries (key linked).';

-- 3 · D1 A: the run record keeps the count -------------------------------------
-- The build report doc/plans/ingest-links-entry-to-fencer-build-report-2026-12-19.html,
-- D1 = A (signed by the user in chat on 19 December 2026, "Sign, D1 = A"):
-- rule 9 of the plan, "The run record and the staging report show the count."
-- The CERT run record gets int_linked_entries, written while the run is RUNNING;
-- the promote ledger (jsonb_promote) gets the key linked.

CREATE OR REPLACE FUNCTION fn_ingest_run_set_linked(p_id BIGINT, p_linked INT)
RETURNS VOID
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
BEGIN
  IF p_linked IS NULL OR p_linked < 0 THEN
    RAISE EXCEPTION 'INGEST_RUN_LINKED: % is not a whole number of 0 or more', p_linked;
  END IF;
  UPDATE tbl_ingest_run SET int_linked_entries = p_linked
   WHERE id_ingest_run = p_id AND txt_status = 'RUNNING';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_NOT_RUNNING: %', p_id;
  END IF;
END;
$$;

COMMENT ON FUNCTION fn_ingest_run_set_linked(BIGINT, INT) IS
  'FR-198 (D1 A): record on a RUNNING CERT run, in tbl_ingest_run.int_linked_entries, the count of entries that its apply linked to their fencer (the key linked of the answer of fn_promote_event_apply). NULL in that column: a run from before 20261222000001, or an apply with no answer.';

REVOKE ALL ON FUNCTION fn_ingest_run_set_linked(BIGINT, INT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ingest_run_set_linked(BIGINT, INT) TO service_role;

-- 4 · D1 A: the promote ledger keeps the count ----------------------------------
-- The definition of 20261206000001_results_sync_delay.sql section 3 with the key
-- linked. CREATE OR REPLACE keeps the grants.

CREATE OR REPLACE FUNCTION fn_ingest_run_promote(p_id BIGINT, p_promote JSONB)
RETURNS VOID
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_outcome TEXT := p_promote->>'outcome';
  v_fp      TEXT := p_promote->>'fingerprint';
  v_reason  TEXT := NULLIF(btrim(COALESCE(p_promote->>'reason', '')), '');
  v_url     TEXT := p_promote->>'run_url';
  v_status  TEXT := p_promote->>'status';
  v_writes  JSONB := NULLIF(p_promote->'writes', 'null'::JSONB);
  v_kind    TEXT := p_promote->>'kind';
  v_linked  JSONB := NULLIF(p_promote->'linked', 'null'::JSONB);
BEGIN
  IF v_outcome IS NULL OR v_outcome NOT IN ('applied', 'skipped', 'refused') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_OUTCOME: % is not applied, skipped or refused', v_outcome;
  END IF;
  IF v_outcome = 'refused' AND v_reason IS NULL THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_REASON: a refusal names its reason';
  END IF;
  IF v_outcome IN ('applied', 'skipped') AND (v_fp IS NULL OR v_fp !~ '^[0-9a-f]{64}$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_FINGERPRINT: % is not the fingerprint PROD holds', v_fp;
  END IF;
  IF v_url IS NOT NULL AND v_url !~ '^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+$' THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_URL: % is not an Actions run', v_url;
  END IF;
  -- I144: the status the apply set and the writes it made; a refusal set nothing.
  IF v_outcome = 'refused' AND (v_status IS NOT NULL OR v_writes IS NOT NULL OR v_linked IS NOT NULL) THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_STATUS: a refusal records no status, no writes and no linked entries';
  END IF;
  IF v_status IS NOT NULL AND v_status NOT IN ('IN_PROGRESS', 'COMPLETED') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_STATUS: % is not IN_PROGRESS or COMPLETED', v_status;
  END IF;
  IF v_writes IS NOT NULL
     AND (jsonb_typeof(v_writes) <> 'number' OR (v_writes #>> '{}') !~ '^[0-9]+$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_WRITES: % is not a whole number of 0 or more', v_writes;
  END IF;
  -- FR-198 (D1 A): the count of entries that the apply linked to their fencer.
  IF v_linked IS NOT NULL
     AND (jsonb_typeof(v_linked) <> 'number' OR (v_linked #>> '{}') !~ '^[0-9]+$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_LINKED: % is not a whole number of 0 or more', v_linked;
  END IF;
  -- ADR-124 D11 A: the check that refused; a refusal only.
  IF v_kind IS NOT NULL AND (v_outcome <> 'refused' OR v_kind !~ '^[a-z_]+$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_KIND: % is not the kind of a refusal', v_kind;
  END IF;

  UPDATE tbl_ingest_run
     SET jsonb_promote = jsonb_build_object('outcome', v_outcome, 'fingerprint', v_fp, 'reason', v_reason,
                                            'kind', v_kind,
                                            'status', v_status, 'writes', (v_writes #>> '{}')::INT,
                                            'linked', (v_linked #>> '{}')::INT,
                                            'run_url', v_url, 'ts', now())
   WHERE id_ingest_run = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_NOT_FOUND: %', p_id;
  END IF;
END;
$$;

COMMENT ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) IS
  'ADR-119 §3 (D10): record the outcome of the latest promote of a CERT run on PROD on its row (the ledger), with the status the apply set and the writes it made (I144, NULL from an older run), and the kind of a refusal (ADR-124 D11 A, NULL from an older run), and the count of entries that the apply linked to their fencer (FR-198, NULL from an older run); the time is the database''s.';


COMMENT ON COLUMN tbl_ingest_run.jsonb_promote IS
  'ADR-119 §3 (D10): the latest promote of this CERT run on PROD: {outcome: applied|skipped|refused, fingerprint, reason, kind, status, writes, linked, run_url, ts}. skipped: PROD already held the run''s result; status and writes still show what the apply set and wrote (I144, NULL for a run from before 20261130000001, none for a refusal). kind: the check that refused (ADR-124 D11 A; source_changed is a source that changed after the CERT run), a refusal only, NULL for a run from before 20261206000001. linked: the count of entries that the apply linked to their fencer (FR-198), NULL for a run from before 20261222000001, none for a refusal. Written by fn_ingest_run_promote; the daily close quotes it.';

-- 5 · The column, last: no statement runs while its lock is held ----------------
-- int_linked_entries: the count of entries that the apply of this CERT run linked
-- to their fencer; NULL for a run from before 20261222000001, or when the call of
-- the apply ended without an answer. fn_ingest_run_set_linked writes it.
SET LOCAL lock_timeout = '2s';
ALTER TABLE tbl_ingest_run
  ADD COLUMN IF NOT EXISTS int_linked_entries INT CONSTRAINT ck_ingest_run_linked_entries CHECK (int_linked_entries >= 0);
