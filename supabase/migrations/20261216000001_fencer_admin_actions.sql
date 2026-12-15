-- =============================================================================
-- ADR-129 release 2: the Admin view "Fencers" (C2, C3, C8, C9, Q1 A, Q2 A, I13)
-- =============================================================================
-- The sheet doc/plans/fencers-view-release-2-sheet-2026-12-15.html, approved by
-- the user in chat on 15 December 2026.
--
--  1. fn_fencers_made_by_ingest: the fencers that a FINISHED ingest run made.
--     The run record names them (tbl_ingest_run.jsonb_master_data -> created).
--  2. fn_fencer_registrations: the registrations with a link to a fencer, and
--     the registrations with his folded name and no link.
--  3. fn_update_fencer_name: a new name keeps the old name as an alias (Q2 A).
--  4. fn_admin_merge_fencers: "this is a fencer that we have". fn_merge_fencers
--     (ADR-071) deletes the entry that goes, and a registration with a link to
--     it stops that delete. This function moves the registrations first.
--  5. tbl_fencer_deleted, fn_delete_ingest_fencer, fn_deleted_fencers,
--     fn_allow_deleted_fencer, fn_is_deleted_fencer: the delete of a fencer
--     that an ingest made, and the decision that the ingest reads (Q1 A).
--  6. tbl_fencer_send and its three functions: the state of "fencer to PROD".
--     The merge and the delete record their send, with what PROD needs.
--  7. fn_fencer_to_prod: what PROD does with a save, a merge and a delete of
--     CERT. Service role only. A dry run writes nothing.
--  8. vw_vcat_violation leaves out a SENIOR tournament (I13).
--  9. fn_split_fencer_from_alias writes the accuracy of the year (S6).
--
-- Plan-test-IDs: pgTAP FADM.01-40 (supabase/tests/160_fencer_admin_actions.sql).
-- =============================================================================

BEGIN;

SET LOCAL lock_timeout = '2s';

-- ---------------------------------------------------------------------------
-- 1. The fencers that an ingest made
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_fencers_made_by_ingest()
RETURNS TABLE (id_fencer INT, txt_event_code TEXT, dt_made DATE)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  SELECT DISTINCT ON (c.id_fencer) c.id_fencer, r.txt_event_code, (r.ts_finished AT TIME ZONE 'UTC')::DATE
    FROM tbl_ingest_run r
    CROSS JOIN LATERAL (
      SELECT (x ->> 'id_fencer')::INT AS id_fencer
        FROM jsonb_array_elements(COALESCE(r.jsonb_master_data -> 'created', '[]'::jsonb)) x
       WHERE x ->> 'id_fencer' IS NOT NULL
    ) c
    JOIN tbl_fencer f ON f.id_fencer = c.id_fencer
   WHERE r.txt_status = 'FINISHED'
   ORDER BY c.id_fencer, r.id_ingest_run;
END;
$$;

COMMENT ON FUNCTION fn_fencers_made_by_ingest() IS
  'Administrator-only. Each fencer that a FINISHED ingest run made, with the event and the day of the first such run '
  '(ADR-129 release 2). The run records are on CERT and LOCAL only, so PROD gives no row.';

-- ---------------------------------------------------------------------------
-- 2. The registrations of a fencer
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_fencer_registrations(p_id_fencer INT)
RETURNS TABLE (
  id_registration INT, txt_event_code TEXT, txt_surname TEXT, txt_first_name TEXT, enum_gender TEXT,
  int_birth_year INT, arr_weapons TEXT[], txt_country TEXT, dt_created DATE, bool_linked BOOLEAN
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  SELECT g.id_registration, e.txt_code, g.txt_surname, g.txt_first_name, g.enum_gender::TEXT,
         g.int_birth_year::INT, g.arr_weapons::TEXT[], g.txt_country, g.ts_created::DATE,
         g.id_fencer IS NOT NULL
    FROM tbl_registration g
    JOIN tbl_event e ON e.id_event = g.id_event
    JOIN tbl_fencer f ON f.id_fencer = p_id_fencer
   WHERE g.id_fencer = p_id_fencer
      OR (g.id_fencer IS NULL
          AND fn_fold_name(g.txt_surname || ' ' || g.txt_first_name) = fn_fold_name(f.txt_surname || ' ' || f.txt_first_name))
   ORDER BY g.ts_created DESC, g.id_registration DESC;
END;
$$;

COMMENT ON FUNCTION fn_fencer_registrations(INT) IS
  'Administrator-only. The registrations with a link to the fencer, and the registrations with his folded name and no link.';

-- ---------------------------------------------------------------------------
-- 3. A new name keeps the old name as an alias
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_update_fencer_name(p_id_fencer INT, p_surname TEXT, p_first_name TEXT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_old TEXT;
  v_surname TEXT := upper(btrim(COALESCE(p_surname, '')));
  v_first   TEXT := btrim(COALESCE(p_first_name, ''));
BEGIN
  IF v_surname = '' OR v_first = '' THEN
    RAISE EXCEPTION 'FENCER_NAME_EMPTY: a fencer needs a surname and a first name';
  END IF;
  SELECT btrim(txt_surname || ' ' || txt_first_name) INTO v_old FROM tbl_fencer WHERE id_fencer = p_id_fencer FOR UPDATE;
  IF v_old IS NULL THEN
    RAISE EXCEPTION 'Fencer % not found', p_id_fencer;
  END IF;
  IF v_old = v_surname || ' ' || v_first THEN
    RETURN;
  END IF;
  UPDATE tbl_fencer
     SET txt_surname = v_surname,
         txt_first_name = v_first,
         json_name_aliases = CASE
           WHEN COALESCE(json_name_aliases, '[]'::jsonb) ? v_old THEN COALESCE(json_name_aliases, '[]'::jsonb)
           ELSE COALESCE(json_name_aliases, '[]'::jsonb) || to_jsonb(v_old)
         END,
         ts_updated = NOW()
   WHERE id_fencer = p_id_fencer;
END;
$$;

COMMENT ON FUNCTION fn_update_fencer_name(INT, TEXT, TEXT) IS
  'Administrator-only. Writes a new surname and first name. The old name becomes an alias, so the next ingest finds the fencer (Q2 A).';

-- ---------------------------------------------------------------------------
-- 6. The state of "fencer to PROD"
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tbl_fencer_send (
  id_fencer     INT PRIMARY KEY,
  txt_action    TEXT NOT NULL CONSTRAINT ck_fencer_send_action CHECK (txt_action IN ('SAVE', 'MERGE', 'DELETE', 'ALLOW')),
  txt_state     TEXT NOT NULL CONSTRAINT ck_fencer_send_state CHECK (txt_state IN ('SENDING', 'WRITTEN', 'REFUSED')),
  txt_reason    TEXT,
  txt_admin     TEXT,
  jsonb_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  ts_updated    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE tbl_fencer_send ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_fencer_send FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON tbl_fencer_send TO service_role;

COMMENT ON TABLE tbl_fencer_send IS
  'ADR-129 release 2 (C8, D13 A): the last send of a fencer of CERT to PROD by the workflow "fencer to PROD". '
  'No foreign key: a merged or deleted fencer keeps the row of its send. jsonb_payload holds what PROD needs '
  'for a merge and a delete, because CERT no longer has the entry that went. txt_admin is the administrator.';

-- A save or a merge belongs to a fencer row that exists. When the row goes
-- (the refresh moves or removes a CERT fencer, fn_align_fencers_to; a merge
-- deletes the duplicate), the state of its send goes too: PROD is the truth
-- after a refresh. A delete and a take-back name a fencer that is gone on
-- purpose, so they stay. This is why tbl_fencer_send has no foreign key and
-- is still a listed soft reference of ALIGN.02.
CREATE OR REPLACE FUNCTION fn_fencer_send_forget()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  DELETE FROM tbl_fencer_send s WHERE s.id_fencer = OLD.id_fencer AND s.txt_action IN ('SAVE', 'MERGE');
  RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS trg_fencer_send_forget ON tbl_fencer;
CREATE TRIGGER trg_fencer_send_forget
  AFTER DELETE ON tbl_fencer
  FOR EACH ROW EXECUTE FUNCTION fn_fencer_send_forget();

REVOKE ALL ON FUNCTION fn_fencer_send_forget() FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION fn_fencer_identity(p_id_fencer INT)
RETURNS JSONB
LANGUAGE plpgsql
STABLE
SET search_path = public
AS $$
BEGIN
  RETURN (
    SELECT jsonb_build_object('id_fencer', f.id_fencer, 'surname', f.txt_surname, 'first_name', f.txt_first_name,
                              'previous_names', COALESCE(f.json_name_aliases, '[]'::jsonb))
      FROM tbl_fencer f WHERE f.id_fencer = p_id_fencer
  );
END;
$$;

CREATE OR REPLACE FUNCTION fn_fencer_send_start(p_id_fencer INT, p_action TEXT, p_payload JSONB)
RETURNS VOID
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
  INSERT INTO tbl_fencer_send (id_fencer, txt_action, txt_state, txt_reason, txt_admin, jsonb_payload, ts_updated)
  VALUES (p_id_fencer, p_action, 'SENDING', NULL,
          NULLIF(current_setting('request.jwt.claims', TRUE), '')::JSONB ->> 'sub',
          COALESCE(p_payload, '{}'::jsonb), NOW())
  ON CONFLICT (id_fencer) DO UPDATE
     SET txt_action = EXCLUDED.txt_action, txt_state = 'SENDING', txt_reason = NULL, txt_admin = EXCLUDED.txt_admin,
         jsonb_payload = EXCLUDED.jsonb_payload, ts_updated = NOW();
$$;

CREATE OR REPLACE FUNCTION fn_fencer_send_finish(p_id_fencer INT, p_state TEXT, p_reason TEXT)
RETURNS VOID
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
  UPDATE tbl_fencer_send SET txt_state = p_state, txt_reason = p_reason, ts_updated = NOW() WHERE id_fencer = p_id_fencer;
$$;

CREATE OR REPLACE FUNCTION fn_fencer_send_states()
RETURNS TABLE (id_fencer INT, txt_action TEXT, txt_state TEXT, txt_reason TEXT, jsonb_payload JSONB,
               ts_updated TIMESTAMPTZ, txt_admin TEXT)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT s.id_fencer, s.txt_action, s.txt_state, s.txt_reason, s.jsonb_payload, s.ts_updated, s.txt_admin FROM tbl_fencer_send s;
$$;

-- The Admin page writes no action and no payload: it records a save, or starts
-- a recorded send again. A merge, a delete and a take-back record their send
-- inside the database (fn_fencer_send_start is internal), so the payload that
-- the workflow sends to PROD is always the one that the database built.
CREATE OR REPLACE FUNCTION fn_record_fencer_save(p_id_fencer INT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = p_id_fencer) THEN
    RAISE EXCEPTION 'CERT has no fencer with the id %', p_id_fencer;
  END IF;
  PERFORM fn_fencer_send_start(p_id_fencer, 'SAVE', '{}'::jsonb);
END;
$$;

CREATE OR REPLACE FUNCTION fn_fencer_send_again(p_id_fencer INT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  UPDATE tbl_fencer_send
     SET txt_state = 'SENDING', txt_reason = NULL,
         txt_admin = NULLIF(current_setting('request.jwt.claims', TRUE), '')::JSONB ->> 'sub',
         ts_updated = NOW()
   WHERE id_fencer = p_id_fencer;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no send of the fencer % is recorded', p_id_fencer;
  END IF;
END;
$$;

COMMENT ON FUNCTION fn_record_fencer_save(INT) IS
  'Administrator-only. Records a save of the fencer for "fencer to PROD": the action SAVE, an empty payload. The workflow reads the fencer from CERT.';
COMMENT ON FUNCTION fn_fencer_send_again(INT) IS
  'Administrator-only. Starts the recorded send of the fencer again. The action and the payload stay as the database recorded them.';

-- ---------------------------------------------------------------------------
-- 4. Two entries become one
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_admin_merge_fencers(p_survivor INT, p_duplicate INT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_payload JSONB;
BEGIN
  IF p_survivor = p_duplicate THEN
    RAISE EXCEPTION 'FENCER_MERGE_SAME: the two entries are one entry';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = p_survivor) THEN
    RAISE EXCEPTION 'FENCER_MERGE_NO_SURVIVOR: fencer % not found', p_survivor;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = p_duplicate) THEN
    RAISE EXCEPTION 'FENCER_MERGE_NO_DUPLICATE: fencer % not found', p_duplicate;
  END IF;

  -- A registration of the entry that goes: it moves, or it loses the link where
  -- the fencer that stays has his own registration (UNIQUE (id_event, id_fencer)).
  UPDATE tbl_registration g
     SET id_fencer = CASE
           WHEN EXISTS (SELECT 1 FROM tbl_registration o WHERE o.id_event = g.id_event AND o.id_fencer = p_survivor) THEN NULL
           ELSE p_survivor
         END
   WHERE g.id_fencer = p_duplicate;

  -- A birth year proposal of the entry that goes has no fencer after the merge.
  DELETE FROM tbl_registration_identity_override WHERE id_fencer = p_duplicate;

  v_payload := jsonb_build_object('survivor', fn_fencer_identity(p_survivor), 'duplicate', fn_fencer_identity(p_duplicate));
  PERFORM fn_merge_fencers(p_survivor, p_duplicate);
  -- What "fencer to PROD" needs: CERT no longer has the entry that went.
  PERFORM fn_fencer_send_start(p_survivor, 'MERGE', v_payload);
END;
$$;

COMMENT ON FUNCTION fn_admin_merge_fencers(INT, INT) IS
  'Administrator-only. Makes two fencer entries one: moves the registrations, then fn_merge_fencers (ADR-071) moves the results and the aliases.';

-- ---------------------------------------------------------------------------
-- 5. The delete of a fencer that an ingest made, and the decision
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tbl_fencer_deleted (
  id_fencer_deleted INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  id_fencer         INT NOT NULL,
  txt_surname       TEXT NOT NULL,
  txt_first_name    TEXT NOT NULL,
  txt_name_key      TEXT NOT NULL,
  int_birth_year    SMALLINT,
  txt_event_code    TEXT,
  ts_deleted        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  ts_allowed        TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_fencer_deleted_name_key ON tbl_fencer_deleted (txt_name_key) WHERE ts_allowed IS NULL;

ALTER TABLE tbl_fencer_deleted ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_fencer_deleted FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON tbl_fencer_deleted TO service_role;

COMMENT ON TABLE tbl_fencer_deleted IS
  'ADR-129 release 2 (C3, Q1 A): a fencer that the administrator deleted because an ingest made him by error. '
  'While ts_allowed is NULL, the ingest makes no fencer with this folded name and stores no result for it.';

CREATE OR REPLACE FUNCTION fn_is_deleted_fencer(p_surname TEXT, p_first_name TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT EXISTS (
    SELECT 1 FROM tbl_fencer_deleted
     WHERE ts_allowed IS NULL
       AND txt_name_key = fn_fold_name(COALESCE(p_surname, '') || ' ' || COALESCE(p_first_name, ''))
  );
$$;

-- The shared part of the delete: CERT (fn_delete_ingest_fencer) and PROD (fn_fencer_to_prod).
CREATE OR REPLACE FUNCTION fn_delete_fencer_keep_decision(p_id_fencer INT, p_event_code TEXT)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_f tbl_fencer%ROWTYPE;
  v_results INT;
BEGIN
  SELECT * INTO v_f FROM tbl_fencer WHERE id_fencer = p_id_fencer FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Fencer % not found', p_id_fencer;
  END IF;

  PERFORM fn_enqueue_affected_events(p_id_fencer);

  DELETE FROM tbl_match_candidate
   WHERE id_fencer = p_id_fencer
      OR id_result IN (SELECT id_result FROM tbl_result WHERE id_fencer = p_id_fencer);
  DELETE FROM tbl_result WHERE id_fencer = p_id_fencer;
  GET DIAGNOSTICS v_results = ROW_COUNT;
  UPDATE tbl_registration SET id_fencer = NULL WHERE id_fencer = p_id_fencer;
  DELETE FROM tbl_registration_identity_override WHERE id_fencer = p_id_fencer;

  INSERT INTO tbl_fencer_deleted (id_fencer, txt_surname, txt_first_name, txt_name_key, int_birth_year, txt_event_code)
  VALUES (p_id_fencer, v_f.txt_surname, v_f.txt_first_name,
          fn_fold_name(v_f.txt_surname || ' ' || v_f.txt_first_name), v_f.int_birth_year, p_event_code);

  DELETE FROM tbl_fencer WHERE id_fencer = p_id_fencer;
  RETURN v_results;
END;
$$;

CREATE OR REPLACE FUNCTION fn_delete_ingest_fencer(p_id_fencer INT)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_event   TEXT;
  v_payload JSONB;
  v_results INT;
BEGIN
  SELECT m.txt_event_code INTO v_event FROM fn_fencers_made_by_ingest() m WHERE m.id_fencer = p_id_fencer;
  IF v_event IS NULL THEN
    RAISE EXCEPTION 'FENCER_NOT_MADE_BY_INGEST: no finished ingest run made fencer %', p_id_fencer;
  END IF;
  v_payload := fn_fencer_identity(p_id_fencer) || jsonb_build_object('event_code', v_event);
  v_results := fn_delete_fencer_keep_decision(p_id_fencer, v_event);
  PERFORM fn_fencer_send_start(p_id_fencer, 'DELETE', v_payload);
  RETURN v_results;
END;
$$;

COMMENT ON FUNCTION fn_delete_ingest_fencer(INT) IS
  'Administrator-only. Deletes a fencer that a finished ingest run made, with his results, and keeps the decision '
  '(tbl_fencer_deleted). Refuses each other fencer. Returns the number of results that went.';

CREATE OR REPLACE FUNCTION fn_deleted_fencers()
RETURNS TABLE (id_fencer_deleted INT, id_fencer INT, txt_surname TEXT, txt_first_name TEXT, txt_event_code TEXT, dt_deleted DATE)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  SELECT d.id_fencer_deleted, d.id_fencer, d.txt_surname, d.txt_first_name, d.txt_event_code, d.ts_deleted::DATE
    FROM tbl_fencer_deleted d
   WHERE d.ts_allowed IS NULL
   ORDER BY d.ts_deleted DESC, d.id_fencer_deleted DESC;
END;
$$;

CREATE OR REPLACE FUNCTION fn_allow_deleted_fencer(p_id_fencer_deleted INT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_d tbl_fencer_deleted%ROWTYPE;
BEGIN
  UPDATE tbl_fencer_deleted SET ts_allowed = NOW()
   WHERE id_fencer_deleted = p_id_fencer_deleted AND ts_allowed IS NULL
  RETURNING * INTO v_d;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'No kept delete decision %', p_id_fencer_deleted;
  END IF;
  -- PROD keeps the same decision, and promote replays the CERT run against it:
  -- the decision goes back on PROD too ("fencer to PROD", action ALLOW).
  PERFORM fn_fencer_send_start(v_d.id_fencer, 'ALLOW', jsonb_build_object(
    'id_fencer', v_d.id_fencer, 'surname', v_d.txt_surname, 'first_name', v_d.txt_first_name));
END;
$$;

-- ---------------------------------------------------------------------------
-- 7. What PROD does with a save, a merge and a delete of CERT
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_fencer_same_person(p_id_fencer INT, p_identity JSONB)
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SET search_path = public
AS $$
DECLARE
  v_surname TEXT := p_identity ->> 'surname';
  v_first   TEXT := p_identity ->> 'first_name';
BEGIN
  RETURN (
  SELECT EXISTS (
    SELECT 1 FROM tbl_fencer f
     WHERE f.id_fencer = p_id_fencer
       AND (fn_fold_name(f.txt_surname || ' ' || f.txt_first_name)
              = fn_fold_name((v_surname) || ' ' || (v_first))
            OR EXISTS (SELECT 1 FROM jsonb_array_elements_text(COALESCE(p_identity -> 'previous_names', '[]'::jsonb)) n
                        WHERE fn_fold_name(n) = fn_fold_name(f.txt_surname || ' ' || f.txt_first_name)))
  )
  );
END;
$$;

CREATE OR REPLACE FUNCTION fn_fencer_to_prod(
  p_action TEXT, p_payload JSONB, p_dry_run BOOLEAN DEFAULT TRUE, p_admin TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_id    INT;
  v_other INT;
  v_did   TEXT;
  v_old   TEXT;
  v_dup   JSONB;
  v_sur   JSONB;
  v_seq   TEXT := pg_get_serial_sequence('tbl_fencer', 'id_fencer');
BEGIN
  IF p_action NOT IN ('SAVE', 'MERGE', 'DELETE', 'ALLOW') THEN
    RAISE EXCEPTION 'FENCER_TO_PROD_ACTION: unknown action %', p_action;
  END IF;
  -- The audit trigger reads the administrator from the request claims. This call
  -- comes from the service role, so the administrator of CERT is given here.
  IF p_admin IS NOT NULL THEN
    PERFORM set_config('request.jwt.claims', jsonb_build_object('sub', p_admin)::TEXT, TRUE);
  END IF;

  -- One inner block: a dry run and a refusal leave it by an exception, so that
  -- nothing that the block wrote stays.
  BEGIN
    IF p_action = 'SAVE' THEN
      v_id := (p_payload ->> 'id_fencer')::INT;
      IF EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = v_id) THEN
        IF NOT fn_fencer_same_person(v_id, p_payload) THEN
          RAISE EXCEPTION 'ID_OTHER_PERSON' USING DETAIL = format(
            'PROD has %s under the id %s', (SELECT txt_surname || ' ' || txt_first_name FROM tbl_fencer WHERE id_fencer = v_id), v_id);
        END IF;
        SELECT btrim(txt_surname || ' ' || txt_first_name) INTO v_old FROM tbl_fencer WHERE id_fencer = v_id;
        IF v_old <> btrim((p_payload ->> 'surname') || ' ' || (p_payload ->> 'first_name')) THEN
          PERFORM fn_update_fencer_name(v_id, p_payload ->> 'surname', p_payload ->> 'first_name');
        END IF;
        UPDATE tbl_fencer
           SET int_birth_year = (p_payload ->> 'birth_year')::SMALLINT,
               bool_birth_year_estimated = COALESCE((p_payload ->> 'estimated')::BOOLEAN, FALSE),
               enum_gender = COALESCE((p_payload ->> 'gender')::enum_gender_type, enum_gender),
               ts_updated = NOW()
         WHERE id_fencer = v_id
           AND (int_birth_year IS DISTINCT FROM (p_payload ->> 'birth_year')::SMALLINT
                OR bool_birth_year_estimated IS DISTINCT FROM COALESCE((p_payload ->> 'estimated')::BOOLEAN, FALSE)
                OR enum_gender IS DISTINCT FROM COALESCE((p_payload ->> 'gender')::enum_gender_type, enum_gender));
        v_did := 'updated';
      ELSE
        SELECT f.id_fencer INTO v_other FROM tbl_fencer f
         WHERE fn_fold_name(f.txt_surname || ' ' || f.txt_first_name)
                 = fn_fold_name((p_payload ->> 'surname') || ' ' || (p_payload ->> 'first_name'))
           AND f.int_birth_year IS NOT DISTINCT FROM (p_payload ->> 'birth_year')::SMALLINT
         LIMIT 1;
        IF v_other IS NOT NULL THEN
          RAISE EXCEPTION 'NAME_YEAR_EXISTS' USING DETAIL = format(
            'PROD has this name and year under the id %s, and CERT has the id %s', v_other, v_id);
        END IF;
        INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated,
                                enum_gender, txt_nationality)
        VALUES (v_id, upper(btrim(p_payload ->> 'surname')), btrim(p_payload ->> 'first_name'),
                (p_payload ->> 'birth_year')::SMALLINT, COALESCE((p_payload ->> 'estimated')::BOOLEAN, FALSE),
                (p_payload ->> 'gender')::enum_gender_type, p_payload ->> 'nationality');
        v_did := 'created';
      END IF;

    ELSIF p_action = 'MERGE' THEN
      v_sur := p_payload -> 'survivor';
      v_dup := p_payload -> 'duplicate';
      v_id := (v_sur ->> 'id_fencer')::INT;
      v_other := (v_dup ->> 'id_fencer')::INT;
      IF NOT fn_fencer_same_person(v_id, v_sur) THEN
        RAISE EXCEPTION 'MERGE_SURVIVOR_DIFFERS' USING DETAIL = format('PROD does not have %s %s under the id %s',
          v_sur ->> 'surname', v_sur ->> 'first_name', v_id);
      END IF;
      IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = v_other) THEN
        v_did := 'nothing';
      ELSIF NOT fn_fencer_same_person(v_other, v_dup) THEN
        RAISE EXCEPTION 'MERGE_DUPLICATE_DIFFERS' USING DETAIL = format('PROD has another person under the id %s', v_other);
      ELSE
        PERFORM fn_admin_merge_fencers(v_id, v_other);
        -- The merge function records a send. That row is for CERT only.
        DELETE FROM tbl_fencer_send WHERE id_fencer = v_id;
        v_did := 'merged';
      END IF;

    ELSIF p_action = 'ALLOW' THEN
      UPDATE tbl_fencer_deleted SET ts_allowed = NOW()
       WHERE ts_allowed IS NULL
         AND txt_name_key = fn_fold_name((p_payload ->> 'surname') || ' ' || (p_payload ->> 'first_name'));
      v_did := CASE WHEN FOUND THEN 'allowed' ELSE 'nothing' END;

    ELSE
      v_id := (p_payload ->> 'id_fencer')::INT;
      IF NOT EXISTS (SELECT 1 FROM tbl_fencer WHERE id_fencer = v_id) THEN
        v_did := 'nothing';
      ELSIF NOT fn_fencer_same_person(v_id, p_payload) THEN
        RAISE EXCEPTION 'ID_OTHER_PERSON' USING DETAIL = format('PROD has another person under the id %s', v_id);
      ELSE
        PERFORM fn_delete_fencer_keep_decision(v_id, p_payload ->> 'event_code');
        v_did := 'deleted';
      END IF;
    END IF;

    IF p_dry_run THEN
      RAISE EXCEPTION 'FENCER_TO_PROD_DRY_RUN';
    END IF;
  EXCEPTION
    WHEN raise_exception THEN
      IF SQLERRM = 'FENCER_TO_PROD_DRY_RUN' THEN
        RETURN jsonb_build_object('status', 'written', 'did', v_did, 'dry_run', TRUE);
      END IF;
      IF SQLERRM IN ('ID_OTHER_PERSON', 'NAME_YEAR_EXISTS', 'MERGE_SURVIVOR_DIFFERS', 'MERGE_DUPLICATE_DIFFERS') THEN
        DECLARE
          v_detail TEXT;
        BEGIN
          GET STACKED DIAGNOSTICS v_detail = PG_EXCEPTION_DETAIL;
          RETURN jsonb_build_object('status', 'refused', 'code', SQLERRM, 'reason', v_detail, 'dry_run', p_dry_run);
        END;
      END IF;
      RAISE;
  END;

  -- After an insert with CERT's id, the sequence moves past it (a dry run never gets here).
  IF v_did = 'created' THEN
    PERFORM setval(v_seq, GREATEST((SELECT max(id_fencer) FROM tbl_fencer),
                                   COALESCE(pg_sequence_last_value(v_seq::regclass), 0)));
  END IF;
  RETURN jsonb_build_object('status', 'written', 'did', v_did, 'dry_run', FALSE);
END;
$$;

COMMENT ON FUNCTION fn_fencer_to_prod(TEXT, JSONB, BOOLEAN, TEXT) IS
  'Service role only (the workflow "fencer to PROD", ADR-129 release 2, C8 and C9). Applies a save, a merge or a delete '
  'of a fencer of CERT, and the take-back of a delete (ALLOW). Returns status written (did: created, updated, merged, '
  'deleted, allowed, nothing) or refused with a code '
  'and a reason. A dry run and a refusal write nothing. p_admin is the administrator of CERT, for the audit log.';

-- ---------------------------------------------------------------------------
-- Who may call. A new function is open to PUBLIC by default (ADR-083).
-- ---------------------------------------------------------------------------
DO $grants$
DECLARE
  v_fn TEXT;
BEGIN
  FOREACH v_fn IN ARRAY ARRAY[
    'fn_fencers_made_by_ingest()', 'fn_fencer_registrations(INT)', 'fn_update_fencer_name(INT, TEXT, TEXT)',
    'fn_admin_merge_fencers(INT, INT)', 'fn_delete_ingest_fencer(INT)', 'fn_deleted_fencers()',
    'fn_allow_deleted_fencer(INT)', 'fn_record_fencer_save(INT)', 'fn_fencer_send_again(INT)',
    'fn_fencer_send_states()'
  ] LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon', v_fn);
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO authenticated, service_role', v_fn);
  END LOOP;
  FOREACH v_fn IN ARRAY ARRAY[
    'fn_fencer_to_prod(TEXT, JSONB, BOOLEAN, TEXT)', 'fn_fencer_send_finish(INT, TEXT, TEXT)', 'fn_fencer_identity(INT)',
    'fn_fencer_send_start(INT, TEXT, JSONB)',
    'fn_delete_fencer_keep_decision(INT, TEXT)', 'fn_is_deleted_fencer(TEXT, TEXT)', 'fn_fencer_same_person(INT, JSONB)'
  ] LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated', v_fn);
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role', v_fn);
  END LOOP;
END;
$grants$;

-- ---------------------------------------------------------------------------
-- 8. I13: the category check leaves out a SENIOR tournament
-- ---------------------------------------------------------------------------
-- A PZSz senior event has no veteran categories. Its tournaments have the
-- category SENIOR, and SENIOR is never a birth-year category, so the view of
-- 20261003000012 listed each such result (17 of 18 rows on PROD, 15 Dec 2026).
CREATE OR REPLACE VIEW vw_vcat_violation AS
SELECT
    r.id_result,
    r.id_fencer,
    r.id_tournament,
    f.txt_surname,
    f.txt_first_name,
    f.int_birth_year,
    t.txt_code              AS tournament_code,
    t.enum_age_category     AS tournament_vcat,
    fn_age_category(
        f.int_birth_year::INT,
        EXTRACT(YEAR FROM s.dt_end)::INT
    )                       AS expected_vcat,
    EXTRACT(YEAR FROM s.dt_end)::INT AS season_end_year,
    e.txt_code              AS event_code,
    s.txt_code              AS season_code,
    fn_vcat_violation_msg(
        f.int_birth_year::INT,
        t.enum_age_category,
        EXTRACT(YEAR FROM s.dt_end)::INT,
        f.txt_surname || ' ' || f.txt_first_name,
        t.txt_code
    )                       AS violation_msg
  FROM tbl_result    r
  JOIN tbl_fencer    f ON f.id_fencer    = r.id_fencer
  JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
  JOIN tbl_event     e ON e.id_event     = t.id_event
  JOIN tbl_season    s ON s.id_season    = e.id_season
 WHERE f.int_birth_year IS NOT NULL
   AND t.enum_age_category <> 'SENIOR'
   AND fn_age_category(f.int_birth_year::INT, EXTRACT(YEAR FROM s.dt_end)::INT) IS NOT NULL
   AND fn_age_category(f.int_birth_year::INT, EXTRACT(YEAR FROM s.dt_end)::INT)
       <> t.enum_age_category
   AND NOT (
         r.enum_source_age_category IS NOT NULL
     AND r.enum_source_age_category = t.enum_age_category
     AND fn_age_category(
           f.int_birth_year::INT,
           EXTRACT(YEAR FROM COALESCE(t.dt_tournament, e.dt_start))::INT
         ) IS NOT DISTINCT FROM t.enum_age_category
   );

COMMENT ON VIEW vw_vcat_violation IS
  'Results whose tournament category differs from the fencer''s birth-year '
  'category for the season''s end year (ADR-047). A result carrying its '
  'source''s label passes when that label is the category for the calendar '
  'year the tournament was fenced in (ADR-047 amendment 2026-10-03). A SENIOR '
  'tournament is left out: a senior event has no veteran categories (I13, '
  '15 Dec 2026). Output: the trigger''s message text plus the row coordinates.';

GRANT SELECT ON vw_vcat_violation TO authenticated;

-- ---------------------------------------------------------------------------
-- 9. S6: the one form to make a fencer gives the accuracy of the year.
-- The definition of 20261122000002_roster_nationality_from_evf.sql, with the
-- column bool_birth_year_estimated added. Its grants do not change.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_split_fencer_from_alias(p_from_fencer integer, p_alias text, p_new_fencer_data jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path = public, pg_temp
AS $function$
DECLARE
  v_new_id INT;
  v_surname     TEXT := p_new_fencer_data ->> 'txt_surname';
  v_first_name  TEXT := p_new_fencer_data ->> 'txt_first_name';
  v_birth_year  INT  := (p_new_fencer_data ->> 'int_birth_year')::INT;
  v_gender      enum_gender_type := (p_new_fencer_data ->> 'enum_gender')::enum_gender_type;
  v_country     TEXT := p_new_fencer_data ->> 'txt_nationality';
  -- ADR-129 release 2 (S6): the one form gives the accuracy of the year; with none, confirmed (as before).
  v_estimated   BOOLEAN := COALESCE((p_new_fencer_data ->> 'bool_birth_year_estimated')::BOOLEAN, FALSE);
  v_club        TEXT := p_new_fencer_data ->> 'txt_club';
  v_transfer_result JSONB;
BEGIN
  -- FR-172: one spelling; the roster's default is POL.
  v_country := NULLIF(upper(btrim(v_country)), '');
  IF v_country = 'PL' THEN
    v_country := 'POL';
  END IF;

  IF v_surname IS NULL OR v_first_name IS NULL OR v_birth_year IS NULL OR v_gender IS NULL THEN
    RAISE EXCEPTION 'fn_split_fencer_from_alias: required fields missing (txt_surname, txt_first_name, int_birth_year, enum_gender)';
  END IF;

  INSERT INTO tbl_fencer (
    txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated, enum_gender,
    txt_nationality, txt_club, json_name_aliases
  )
  VALUES (
    v_surname, v_first_name, v_birth_year, v_estimated, v_gender,
    COALESCE(v_country, 'POL'), v_club, '[]'::jsonb
  )
  RETURNING id_fencer INTO v_new_id;

  -- Audit log for fencer creation
  INSERT INTO tbl_audit_log (txt_table_name, id_row, txt_action, jsonb_new_values)
  VALUES ('tbl_fencer', v_new_id, 'create_from_alias_split',
          jsonb_build_object(
            'split_from_fencer', p_from_fencer,
            'alias', p_alias,
            'new_fencer_data', p_new_fencer_data
          ));

  -- Reuse transfer logic for the alias + result reassignment
  SELECT fn_transfer_fencer_alias(p_from_fencer, v_new_id, p_alias) INTO v_transfer_result;

  RETURN jsonb_build_object(
    'new_fencer_id',   v_new_id,
    'transfer_result', v_transfer_result
  );
END;
$function$;

COMMIT;
