-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- FADM.01-40 — the Admin view "Fencers", release 2 of ADR-129
-- =============================================================================
-- The sheet doc/plans/fencers-view-release-2-sheet-2026-12-15.html, approved by
-- the user in chat on 15 December 2026 (S1 to S10, Q1 A, Q2 A, Q3 A), and the
-- issue I13 ("Yes, into release 2").
--
--   01-03  which fencers an ingest made (the run record names them)
--   04     the registrations of a fencer: linked, and unlinked with his name
--   05-06  a new name keeps the old name as an alias (Q2 A)
--   07-12  "This is a fencer that we have": two entries become one (C3)
--   13-21  "Delete the fencer": only one that an ingest made; the decision is kept (C3, Q1 A)
--   22-24  the state of the send to PROD (C8)
--   25-36  fn_fencer_to_prod: what PROD does with a save, a merge and a delete (C8, C9)
--   37-38  who may call
--   39-40  I13: the category check leaves out a SENIOR tournament
--   41-45  the merge and the delete record what PROD needs; PROD records the administrator
--   46-47  S6: the alias window writes the accuracy of the year
--   48-50  Q1 A: taking a delete back records a send; PROD takes its decision back too
--
-- All names are invented. Everything rolls back.
-- =============================================================================

BEGIN;
SELECT plan(60);

DO $setup$
DECLARE
  v_season INT;
  v_org    INT;
  v_e1     INT;
  v_e2     INT;
  v_t1     INT;
  v_t2     INT;
  v_ts     INT;
  v_a      INT;
  v_b      INT;
  v_c      INT;
  v_d      INT;
  v_e      INT;
  v_s      INT;
BEGIN
  v_season := fn_create_season('FADM160', '2099-09-01', '2100-06-30');
  PERFORM set_config('spws.today', '2099-09-01', false);

  INSERT INTO tbl_organizer (txt_code, txt_name) VALUES ('FADMORG', 'FADM org') ON CONFLICT (txt_code) DO NOTHING;
  SELECT id_organizer INTO v_org FROM tbl_organizer WHERE txt_code = 'FADMORG';

  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status)
       VALUES ('FADM-E1', 'FADM event 1', v_season, v_org, 'City', '2100-03-15', '2100-03-15', 'COMPLETED')
    RETURNING id_event INTO v_e1;
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status)
       VALUES ('FADM-E2', 'FADM event 2', v_season, v_org, 'City', '2100-04-15', '2100-04-15', 'COMPLETED')
    RETURNING id_event INTO v_e2;

  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e1, 'FADM-E1-V1-M-EPEE', 'PPW', 'EPEE', 'M', 'V1', '2100-03-15') RETURNING id_tournament INTO v_t1;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e2, 'FADM-E2-V1-M-EPEE', 'PPW', 'EPEE', 'M', 'V1', '2100-04-15') RETURNING id_tournament INTO v_t2;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e2, 'FADM-E2-SENIOR-M-EPEE', 'PPS', 'EPEE', 'M', 'SENIOR', '2100-04-15') RETURNING id_tournament INTO v_ts;

  -- Born 2055: 45 in the end year 2100, category V1.
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, txt_nationality, enum_gender)
       VALUES (980001, 'ZOSTAJE', 'Łukasz', 2055, 'POL', 'M') RETURNING id_fencer INTO v_a;       -- stays
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated, txt_nationality, enum_gender)
       VALUES (980002, 'ZOSTAJE', 'Lukasz', 2056, TRUE, 'POL', 'M') RETURNING id_fencer INTO v_b;  -- an ingest made him
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated, txt_nationality, enum_gender)
       VALUES (980003, 'POMYLKA', 'Jan', 2055, TRUE, 'POL', 'M') RETURNING id_fencer INTO v_c;     -- an ingest made him by error
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, txt_nationality, enum_gender)
       VALUES (980004, 'LISTOWY', 'Piotr', 2055, 'POL', 'M') RETURNING id_fencer INTO v_d;         -- from the SPWS list
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated, txt_nationality, enum_gender)
       VALUES (980005, 'NIEUDANY', 'Adam', 2055, TRUE, 'POL', 'M') RETURNING id_fencer INTO v_e;   -- named by a FAILED run only
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, txt_nationality, enum_gender)
       VALUES (980006, 'SENIORSKI', 'Olaf', 2055, 'POL', 'M') RETURNING id_fencer INTO v_s;

  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (v_a, v_t1, 1);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (v_b, v_t2, 2);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (v_c, v_t1, 3);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (v_d, v_t2, 4);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place, enum_source_age_category) VALUES (v_s, v_ts, 40, 'V1');

  -- Registrations. B: one in E1 (A has none there), one in E2 (A has one there too).
  INSERT INTO tbl_registration (id_event, id_fencer, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons)
       VALUES (v_e1, v_b, 'ZOSTAJE', 'Lukasz', 'M', 2056, '{EPEE}'),
              (v_e2, v_b, 'ZOSTAJE', 'Lukasz', 'M', 2056, '{EPEE}'),
              (v_e2, v_a, 'ZOSTAJE', 'Łukasz', 'M', 2055, '{EPEE}'),
              (v_e1, v_c, 'POMYLKA', 'Jan', 'M', 2055, '{EPEE}'),
              (v_e2, NULL, 'Pomyłka', 'JAN', 'M', 2054, '{FOIL}');

  -- The run records: a FINISHED run made B and C, a FAILED run named E.
  INSERT INTO tbl_ingest_run (txt_event_code, txt_environment, txt_git_commit, int_season_end_year, url_event, txt_status,
                              txt_input_fingerprint, jsonb_input_parts, jsonb_roster_before, jsonb_master_data, ts_finished)
       VALUES ('FADM-E1', 'local', repeat('a', 40), 2100, 'https://example.test/e1', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', v_b), jsonb_build_object('id_fencer', v_c))),
               TIMESTAMPTZ '2100-03-16 10:00+00'),
              ('FADM-E2', 'local', repeat('b', 40), 2100, 'https://example.test/e2', 'FAILED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', v_e))),
               TIMESTAMPTZ '2100-04-16 10:00+00');

  DELETE FROM tbl_recompute_queue;
END;
$setup$;

-- ===== 01-03 which fencers an ingest made ====================================
SELECT has_function('fn_fencers_made_by_ingest', 'FADM.01 fn_fencers_made_by_ingest exists');
SELECT set_eq(
  $$ SELECT id_fencer, txt_event_code, dt_made FROM fn_fencers_made_by_ingest()
      WHERE id_fencer IN (980001, 980002, 980003, 980004) $$,
  $$ VALUES (980002, 'FADM-E1', DATE '2100-03-16'), (980003, 'FADM-E1', DATE '2100-03-16') $$,
  'FADM.02 the fencers of the created list of a FINISHED run, with the event and the date');
SELECT is_empty(
  $$ SELECT 1 FROM fn_fencers_made_by_ingest() WHERE id_fencer = 980005 $$,
  'FADM.03 a FAILED run made no fencer');

-- ===== 04 the registrations of a fencer ======================================
SELECT set_eq(
  $$ SELECT txt_event_code, txt_first_name, int_birth_year, bool_linked FROM fn_fencer_registrations(980003) $$,
  $$ VALUES ('FADM-E1', 'Jan', 2055, TRUE), ('FADM-E2', 'Jan', 2054, FALSE) $$,
  'FADM.04 the linked registration, and the unlinked one with the same folded name');

-- ===== 05-06 a new name keeps the old name as an alias =======================
SELECT lives_ok($$ SELECT fn_update_fencer_name(980004, 'LISTOWY', 'Piotr Paweł') $$, 'FADM.05 the name change runs');
SELECT is(
  (SELECT txt_first_name || '|' || (json_name_aliases ? 'LISTOWY Piotr')::TEXT FROM tbl_fencer WHERE id_fencer = 980004),
  'Piotr Paweł|true', 'FADM.06 the new first name is stored and the old name is an alias');

-- ===== 07-12 two entries become one ==========================================
SELECT lives_ok($$ SELECT fn_admin_merge_fencers(980001, 980002) $$, 'FADM.07 the merge runs with registrations on the entry that goes');
SELECT is_empty($$ SELECT 1 FROM tbl_fencer WHERE id_fencer = 980002 $$, 'FADM.08 the entry that goes is gone');
SELECT is(
  (SELECT count(*)::INT FROM tbl_result WHERE id_fencer = 980001), 2,
  'FADM.09 its result moved to the fencer that stays');
SELECT is(
  (SELECT count(*)::INT FROM tbl_registration WHERE id_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'FADM-E1') AND id_fencer = 980001), 1,
  'FADM.10 its registration moved where the fencer that stays had none');
SELECT is(
  (SELECT count(*)::INT FROM tbl_registration WHERE id_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'FADM-E2') AND txt_first_name = 'Lukasz' AND id_fencer IS NULL), 1,
  'FADM.11 its registration lost the link where the fencer that stays has his own');
SELECT throws_ok($$ SELECT fn_admin_merge_fencers(-1, 980001) $$, 'P0001', NULL, 'FADM.12 a merge into a fencer that does not exist refuses');

SELECT results_eq(
  $$ SELECT txt_action, txt_state, jsonb_payload -> 'survivor' ->> 'first_name', jsonb_payload -> 'duplicate' ->> 'first_name',
            (jsonb_payload -> 'duplicate' ->> 'id_fencer')::INT
       FROM fn_fencer_send_states() WHERE id_fencer = 980001 $$,
  $$ VALUES ('MERGE', 'SENDING', 'Łukasz', 'Lukasz', 980002) $$,
  'FADM.41 the merge records its send: the fencer that stays and the entry that went');

-- ===== 13-21 delete a fencer that an ingest made =============================
SELECT throws_ok($$ SELECT fn_delete_ingest_fencer(980004) $$, 'P0001', NULL, 'FADM.13 a fencer that no ingest made is refused');
DELETE FROM tbl_recompute_queue;
SELECT is((SELECT fn_delete_ingest_fencer(980003)), 1, 'FADM.14 the delete returns the number of results that went');
SELECT results_eq(
  $$ SELECT txt_action, txt_state, jsonb_payload ->> 'surname', jsonb_payload ->> 'event_code'
       FROM fn_fencer_send_states() WHERE id_fencer = 980003 $$,
  $$ VALUES ('DELETE', 'SENDING', 'POMYLKA', 'FADM-E1') $$,
  'FADM.42 the delete records its send: the name and the event');
SELECT is_empty($$ SELECT 1 FROM tbl_fencer WHERE id_fencer = 980003 $$, 'FADM.15 the fencer is gone');
SELECT is_empty($$ SELECT 1 FROM tbl_result WHERE id_tournament = (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'FADM-E1-V1-M-EPEE') AND int_place = 3 $$, 'FADM.16 his result is gone');
SELECT is(
  (SELECT count(*)::INT FROM tbl_registration WHERE txt_surname = 'POMYLKA' AND id_fencer IS NULL), 1,
  'FADM.17 his registration stays and has no link');
SELECT results_eq(
  $$ SELECT txt_surname, txt_first_name, txt_event_code FROM fn_deleted_fencers() WHERE id_fencer = 980003 $$,
  $$ VALUES ('POMYLKA', 'Jan', 'FADM-E1') $$,
  'FADM.18 the decision is kept with the name and the event');
SELECT is(
  (SELECT count(*)::INT FROM tbl_recompute_queue WHERE id_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'FADM-E1')), 1,
  'FADM.19 the event of the result is in the recompute queue');
SELECT is(fn_is_deleted_fencer('Pomyłka', 'JAN'), TRUE, 'FADM.20 the ingest finds the decision by the folded name');
SELECT lives_ok(
  $$ SELECT fn_allow_deleted_fencer((SELECT id_fencer_deleted FROM fn_deleted_fencers() WHERE id_fencer = 980003)) $$,
  'FADM.21a the decision can be taken back');
SELECT is(fn_is_deleted_fencer('POMYLKA', 'Jan'), FALSE, 'FADM.21 after that, the ingest may make the fencer again');


-- ===== 22-24 the state of the send to PROD ===================================
SELECT set_config('request.jwt.claims', '{"sub": "admin-fadm"}', TRUE);
SELECT fn_fencer_send_start(980001, 'SAVE', '{}'::jsonb);
SELECT is(
  (SELECT txt_admin FROM fn_fencer_send_states() WHERE id_fencer = 980001), 'admin-fadm',
  'FADM.43 a send keeps the administrator who started it');
SELECT set_config('request.jwt.claims', '', TRUE);
SELECT results_eq(
  $$ SELECT txt_action, txt_state FROM fn_fencer_send_states() WHERE id_fencer = 980001 $$,
  $$ VALUES ('SAVE', 'SENDING') $$, 'FADM.22 a started send has the state SENDING');
SELECT fn_fencer_send_finish(980001, 'REFUSED', 'another person has the id');
SELECT results_eq(
  $$ SELECT txt_state, txt_reason FROM fn_fencer_send_states() WHERE id_fencer = 980001 $$,
  $$ VALUES ('REFUSED', 'another person has the id') $$, 'FADM.23 a refused send keeps its reason');
SELECT throws_ok($$ SELECT fn_fencer_send_finish(980001, 'MAYBE', NULL) $$, '23514', NULL, 'FADM.24 an unknown state is refused');

-- ===== 25-36 what PROD does ==================================================
-- A save of a fencer that PROD does not have: a dry run writes nothing.
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karol', 'birth_year', 2055,
                                               'estimated', TRUE, 'gender', 'M', 'nationality', 'POL'), TRUE) ->> 'did',
  'created', 'FADM.25 the dry run says that the save creates the fencer');
SELECT is_empty($$ SELECT 1 FROM tbl_fencer WHERE id_fencer = 990001 $$, 'FADM.26 the dry run wrote nothing');
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karol', 'birth_year', 2055,
                                               'estimated', TRUE, 'gender', 'M', 'nationality', 'POL'), FALSE) ->> 'status',
  'written', 'FADM.27 the apply writes');
SELECT is(
  (SELECT txt_surname || ' ' || int_birth_year || ' ' || bool_birth_year_estimated FROM tbl_fencer WHERE id_fencer = 990001),
  'NOWY 2055 true', 'FADM.28 the fencer has the id of CERT, the year and the estimate mark');
SELECT cmp_ok(
  (SELECT last_value FROM tbl_fencer_id_fencer_seq), '>=', 990001::BIGINT, 'FADM.29 the id sequence moved past the new id');
-- The same person: the year, the estimate mark and the gender follow CERT.
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karol', 'birth_year', 2054,
                                               'estimated', FALSE, 'gender', 'M', 'nationality', 'POL'), FALSE) ->> 'did',
  'updated', 'FADM.30 a save of the same person updates');
-- Another person has the id.
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990001, 'surname', 'INNY', 'first_name', 'Karol', 'birth_year', 2050,
                                               'estimated', FALSE, 'gender', 'M', 'nationality', 'POL'), FALSE) ->> 'code',
  'ID_OTHER_PERSON', 'FADM.31 another person on the id is refused');
SELECT is((SELECT int_birth_year::INT FROM tbl_fencer WHERE id_fencer = 990001), 2054, 'FADM.32 a refusal writes nothing');
-- The id is free, but PROD has this name and year under another id.
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990002, 'surname', 'Nowy', 'first_name', 'KAROL', 'birth_year', 2054,
                                               'estimated', FALSE, 'gender', 'M', 'nationality', 'POL'), FALSE) ->> 'code',
  'NAME_YEAR_EXISTS', 'FADM.33 the same name and year under another id is refused');
-- A changed name: CERT gives the name that PROD still has.
SELECT is(
  fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karól', 'birth_year', 2054,
                                               'estimated', FALSE, 'gender', 'M', 'nationality', 'POL',
                                               'previous_names', jsonb_build_array('NOWY Karol')), FALSE) ->> 'did',
  'updated', 'FADM.34 a changed name is the same person when CERT names the old one');
-- A merge and a delete.
SELECT fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990003, 'surname', 'NOWY', 'first_name', 'Karol', 'birth_year', 2056,
                                                    'estimated', TRUE, 'gender', 'M', 'nationality', 'POL'), FALSE);
SELECT is(
  fn_fencer_to_prod('MERGE', jsonb_build_object(
      'survivor', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karól'),
      'duplicate', jsonb_build_object('id_fencer', 990003, 'surname', 'NOWY', 'first_name', 'Karol')), FALSE) ->> 'did',
  'merged', 'FADM.35a a merge of CERT is a merge on PROD');
SELECT is_empty($$ SELECT 1 FROM tbl_fencer WHERE id_fencer = 990003 $$, 'FADM.35 the two entries of PROD are one');
SELECT is(
  fn_fencer_to_prod('DELETE', jsonb_build_object('id_fencer', 990001, 'surname', 'NOWY', 'first_name', 'Karól',
                                                 'event_code', 'FADM-E1'), FALSE) ->> 'did',
  'deleted', 'FADM.36a a delete of CERT is a delete on PROD');
SELECT is(
  (SELECT count(*) FROM tbl_fencer WHERE id_fencer = 990001) || '|' || fn_is_deleted_fencer('NOWY', 'Karól')::TEXT,
  '0|true', 'FADM.36 the fencer of PROD is gone and the decision is kept');

-- PROD records the administrator of CERT, and keeps no send row of its own.
SELECT fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990004, 'surname', 'AUDYT', 'first_name', 'Ewa', 'birth_year', 2055,
                                                    'estimated', TRUE, 'gender', 'F', 'nationality', 'POL'), FALSE, 'admin-fadm');
-- The audit trigger of tbl_fencer records an update and a delete, so the second save is the audited one.
SELECT fn_fencer_to_prod('SAVE', jsonb_build_object('id_fencer', 990004, 'surname', 'AUDYT', 'first_name', 'Ewa', 'birth_year', 2054,
                                                    'estimated', FALSE, 'gender', 'F', 'nationality', 'POL'), FALSE, 'admin-fadm');
SELECT is(
  (SELECT txt_admin_user FROM tbl_audit_log WHERE txt_table_name = 'tbl_fencer' AND id_row = 990004 ORDER BY id_log DESC LIMIT 1),
  'admin-fadm', 'FADM.44 the audit log of PROD names the administrator of CERT');
SELECT is_empty(
  $$ SELECT 1 FROM fn_fencer_send_states() WHERE id_fencer IN (990001, 990003, 990004) $$,
  'FADM.45 a write of fn_fencer_to_prod leaves no send row');

-- ===== 37-38 who may call ====================================================
SELECT is(
  has_function_privilege('anon', 'fn_delete_ingest_fencer(integer)', 'EXECUTE')
    OR has_function_privilege('anon', 'fn_admin_merge_fencers(integer, integer)', 'EXECUTE')
    OR has_function_privilege('anon', 'fn_update_fencer_name(integer, text, text)', 'EXECUTE')
    OR has_function_privilege('anon', 'fn_fencer_registrations(integer)', 'EXECUTE')
    OR has_function_privilege('anon', 'fn_fencer_send_start(integer, text, jsonb)', 'EXECUTE')
    OR has_function_privilege('anon', 'fn_fencer_to_prod(text, jsonb, boolean, text)', 'EXECUTE'),
  FALSE, 'FADM.37 a visitor may call none of the functions');
SELECT is(
  has_function_privilege('authenticated', 'fn_fencer_to_prod(text, jsonb, boolean, text)', 'EXECUTE')
    OR has_function_privilege('authenticated', 'fn_fencer_send_finish(integer, text, text)', 'EXECUTE'),
  FALSE, 'FADM.38 only the service role writes PROD and closes a send');

-- ===== 39-40 I13: the category check and a SENIOR tournament =================
SELECT is_empty(
  $$ SELECT 1 FROM vw_vcat_violation WHERE id_fencer = 980006 $$,
  'FADM.39 a result of a SENIOR tournament is not a category violation');
UPDATE tbl_fencer SET int_birth_year = 2045 WHERE id_fencer = 980004;
SELECT is(
  (SELECT count(*)::INT FROM vw_vcat_violation WHERE id_fencer = 980004), 1,
  'FADM.40 a veteran result in another category than the birth year is still listed');

-- ===== 46-47 S6: the accuracy of the year from the one form ==================
UPDATE tbl_fencer SET json_name_aliases = '["LISTOWY Piotrek"]'::jsonb WHERE id_fencer = 980004;
SELECT lives_ok(
  $$ SELECT fn_split_fencer_from_alias(980004, 'LISTOWY Piotrek',
       '{"txt_surname": "LISTOWSKI", "txt_first_name": "Piotrek", "int_birth_year": 2054, "enum_gender": "M",
         "bool_birth_year_estimated": true}'::jsonb) $$,
  'FADM.46 the split with the accuracy of the year runs');
SELECT is(
  (SELECT bool_birth_year_estimated FROM tbl_fencer WHERE txt_surname = 'LISTOWSKI' AND txt_first_name = 'Piotrek'),
  TRUE, 'FADM.47 the new fencer has the estimate mark that the form gave');

-- ===== 48-50 Q1 A: taking a delete back goes to PROD too ====================
-- (FADM.21 took back the decision of 980003; its send row says what PROD needs.)
SELECT results_eq(
  $$ SELECT txt_action, txt_state, jsonb_payload ->> 'surname', jsonb_payload ->> 'first_name'
       FROM fn_fencer_send_states() WHERE id_fencer = 980003 $$,
  $$ VALUES ('ALLOW', 'SENDING', 'POMYLKA', 'Jan') $$,
  'FADM.48 taking a delete back records its send with the name');
INSERT INTO tbl_fencer_deleted (id_fencer, txt_surname, txt_first_name, txt_name_key, int_birth_year, txt_event_code)
VALUES (980099, 'WYMAZANY', 'Olgierd', fn_fold_name('WYMAZANY Olgierd'), 2055, 'FADM-E1');
SELECT is(
  fn_fencer_to_prod('ALLOW', jsonb_build_object('id_fencer', 980099, 'surname', 'Wymazany', 'first_name', 'OLGIERD'), FALSE) ->> 'did',
  'allowed', 'FADM.49 PROD takes back the decision with the folded name');
SELECT is(fn_is_deleted_fencer('WYMAZANY', 'Olgierd'), FALSE, 'FADM.50 after that, the ingest of PROD may make the fencer again');

-- ===== 51-55 the browser records only a save; a send again keeps the row =====
SELECT is(
  has_function_privilege('authenticated', 'fn_fencer_send_start(integer, text, jsonb)', 'EXECUTE'),
  FALSE, 'FADM.51 the Admin page cannot write the action or the payload of a send');
SELECT set_config('request.jwt.claims', '{"sub": "admin-save"}', TRUE);
SELECT fn_record_fencer_save(980001);
SELECT results_eq(
  $$ SELECT txt_action, txt_state, jsonb_payload, txt_admin FROM fn_fencer_send_states() WHERE id_fencer = 980001 $$,
  $$ VALUES ('SAVE'::TEXT, 'SENDING'::TEXT, '{}'::JSONB, 'admin-save'::TEXT) $$,
  'FADM.52 a save records the action SAVE with an empty payload');
SELECT throws_ok(
  $$ SELECT fn_record_fencer_save(989999) $$, 'P0001', NULL,
  'FADM.53 a save of a fencer that CERT does not have is refused');
INSERT INTO tbl_fencer_send (id_fencer, txt_action, txt_state, txt_reason, jsonb_payload)
VALUES (989998, 'MERGE', 'REFUSED', 'PROD refused', '{"survivor": {"id_fencer": 1}}'::jsonb);
SELECT fn_fencer_send_again(989998);
SELECT results_eq(
  $$ SELECT txt_action, txt_state, txt_reason, jsonb_payload, txt_admin FROM fn_fencer_send_states() WHERE id_fencer = 989998 $$,
  $$ VALUES ('MERGE'::TEXT, 'SENDING'::TEXT, NULL::TEXT, '{"survivor": {"id_fencer": 1}}'::JSONB, 'admin-save'::TEXT) $$,
  'FADM.54 a send again keeps the action and the payload that the database recorded');
SELECT throws_ok(
  $$ SELECT fn_fencer_send_again(989997) $$, 'P0001', NULL,
  'FADM.55 a send again with no recorded send is refused');
SELECT set_config('request.jwt.claims', '', TRUE);

-- ===== 56-57 a fencer row that goes takes its save state with it ============
-- The refresh before a CERT ingest moves or removes a CERT fencer that differs
-- from PROD (fn_align_fencers_to); PROD is then the truth, so the state of a
-- save of the old id must not stay.
INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, enum_gender, int_birth_year)
VALUES (989990, 'ODLOTNY', 'Kamil', 'M', 1975);
INSERT INTO tbl_fencer_send (id_fencer, txt_action, txt_state, jsonb_payload) VALUES (989990, 'SAVE', 'REFUSED', '{}'::jsonb);
DELETE FROM tbl_fencer WHERE id_fencer = 989990;
SELECT is_empty(
  $$ SELECT 1 FROM tbl_fencer_send WHERE id_fencer = 989990 $$,
  'FADM.56 when a fencer row goes, the state of its save goes too');
INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, enum_gender, int_birth_year)
VALUES (989991, 'ZOSTAJĄCY', 'Leon', 'M', 1975);
INSERT INTO tbl_fencer_send (id_fencer, txt_action, txt_state, jsonb_payload) VALUES (989991, 'DELETE', 'SENDING', '{"x": 1}'::jsonb);
DELETE FROM tbl_fencer WHERE id_fencer = 989991;
SELECT results_eq(
  $$ SELECT txt_action, jsonb_payload FROM tbl_fencer_send WHERE id_fencer = 989991 $$,
  $$ VALUES ('DELETE'::TEXT, '{"x": 1}'::JSONB) $$,
  'FADM.57 a recorded delete stays when its fencer row goes');

SELECT * FROM finish();
ROLLBACK;
