-- =============================================================================
-- NFW — a new fencer of an ingest waits for PROD (ADR-129 release 3, R10, R13)
-- =============================================================================
-- Plan: doc/plans/fencer-of-blocked-promote-to-prod-plan-2026-12-15.html (rev 3).
--
--   01-07  fn_fencers_made_by_ingest: who waits, and the results of his event
--   08-13  fn_fill_event_prior_events: the refresh fills an empty prior event
--   14-16  fn_event_input_fields: the event fields that the gate names
--   17-19  an alignment with PROD after the run ends the wait (fix plan
--          doc/plans/fencer-waits-false-mark-fix-plan-2026-12-15.html)
--
-- All names are invented. Everything rolls back.
-- =============================================================================

BEGIN;
SELECT plan(19);

DO $setup$
DECLARE
  v_old INT;
  v_new INT;
  v_org INT;
  v_e1  INT;
  v_e2  INT;
  v_e3  INT;
  v_t1  INT;
  v_t1b INT;
  v_t2  INT;
  v_t3  INT;
BEGIN
  v_old := fn_create_season('NFW161A', '2101-09-01', '2102-06-30');
  v_new := fn_create_season('NFW161B', '2102-09-01', '2103-06-30');

  INSERT INTO tbl_organizer (txt_code, txt_name) VALUES ('NFWORG', 'NFW org') ON CONFLICT (txt_code) DO NOTHING;
  SELECT id_organizer INTO v_org FROM tbl_organizer WHERE txt_code = 'NFWORG';

  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status)
       VALUES ('NFW-P1', 'NFW prior 1', v_old, v_org, 'City', '2102-03-15', '2102-03-15', 'COMPLETED'),
              ('NFW-P2', 'NFW prior 2', v_old, v_org, 'City', '2102-04-15', '2102-04-15', 'COMPLETED'),
              ('NFW-P3', 'NFW prior 3', v_old, v_org, 'City', '2102-05-15', '2102-05-15', 'COMPLETED');
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status)
       VALUES ('NFW-E1', 'NFW event 1', v_new, v_org, 'City', '2103-03-15', '2103-03-16', 'COMPLETED')
    RETURNING id_event INTO v_e1;
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status,
                         id_prior_event)
       VALUES ('NFW-E2', 'NFW event 2', v_new, v_org, 'City', '2103-04-15', '2103-04-15', 'COMPLETED',
               (SELECT id_event FROM tbl_event WHERE txt_code = 'NFW-P2'))
    RETURNING id_event INTO v_e2;
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, txt_location, dt_start, dt_end, enum_status)
       VALUES ('NFW-E3', 'NFW event 3', v_new, v_org, 'City', '2103-05-15', '2103-05-15', 'COMPLETED')
    RETURNING id_event INTO v_e3;

  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e1, 'NFW-E1-V3-M-FOIL', 'PEW', 'FOIL', 'M', 'V3', '2103-03-15') RETURNING id_tournament INTO v_t1;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e1, 'NFW-E1-V3-M-EPEE', 'PEW', 'EPEE', 'M', 'V3', '2103-03-16') RETURNING id_tournament INTO v_t1b;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e2, 'NFW-E2-V2-M-FOIL', 'PEW', 'FOIL', 'M', 'V2', '2103-04-15') RETURNING id_tournament INTO v_t2;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e3, 'NFW-E3-V2-M-FOIL', 'PEW', 'FOIL', 'M', 'V2', '2103-05-15') RETURNING id_tournament INTO v_t3;

  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, bool_birth_year_estimated, txt_nationality, enum_gender)
       VALUES (981001, 'CZEKAJĄCY', 'Wit', 2040, FALSE, 'POL', 'M'),     -- the promote was refused: he waits
              (981002, 'PRZENIESIONY', 'Olgierd', 2050, TRUE, 'POL', 'M'), -- the promote of his run applied
              (981003, 'PÓŹNIEJSZY', 'Iwo', 2050, TRUE, 'POL', 'M'),     -- a later run of his event was promoted
              (981004, 'WYSŁANY', 'Bogumił', 2040, TRUE, 'POL', 'M'),    -- his send is WRITTEN
              (981005, 'ODMÓWIONY', 'Cezary', 2040, TRUE, 'POL', 'M'),   -- his send is REFUSED: he waits
              (981006, 'WYRÓWNANY', 'Mieszko', 2040, TRUE, 'POL', 'M'),  -- no promote record, CERT aligned later
              (981007, 'NIEWYRÓWNANY', 'Lech', 2040, TRUE, 'POL', 'M');  -- the alignment came before his run

  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (981001, v_t1, 3), (981001, v_t1b, 7);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (981002, v_t2, 2), (981003, v_t3, 4);
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (981004, v_t1, 5), (981005, v_t1, 6);

  INSERT INTO tbl_ingest_run (txt_event_code, txt_environment, txt_git_commit, int_season_end_year, url_event, txt_status,
                              txt_input_fingerprint, jsonb_input_parts, jsonb_roster_before, jsonb_master_data, ts_finished,
                              jsonb_promote)
       VALUES ('NFW-E1', 'local', repeat('a', 40), 2103, 'https://example.test/e1', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(
                 jsonb_build_object('id_fencer', 981001), jsonb_build_object('id_fencer', 981004),
                 jsonb_build_object('id_fencer', 981005))),
               TIMESTAMPTZ '2103-03-17 10:00+00', '{"outcome": "refused", "kind": "gate"}'),
              ('NFW-E2', 'local', repeat('b', 40), 2103, 'https://example.test/e2', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', 981002))),
               TIMESTAMPTZ '2103-04-16 10:00+00', '{"outcome": "applied"}'),
              ('NFW-E3', 'local', repeat('c', 40), 2103, 'https://example.test/e3', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', 981003))),
               TIMESTAMPTZ '2103-05-16 10:00+00', NULL),
              ('NFW-E3', 'local', repeat('d', 40), 2103, 'https://example.test/e3', 'FINISHED', 'x', '{}', '[]',
               '{"created": []}', TIMESTAMPTZ '2103-05-17 10:00+00', '{"outcome": "skipped"}');

  -- Two runs of an older kind: no promote record. A refresh aligned the
  -- database with PROD between them; then an audit row of another action.
  INSERT INTO tbl_ingest_run (txt_event_code, txt_environment, txt_git_commit, int_season_end_year, url_event, txt_status,
                              txt_input_fingerprint, jsonb_input_parts, jsonb_roster_before, jsonb_master_data, ts_finished,
                              jsonb_promote)
       VALUES ('NFW-E4', 'local', repeat('e', 40), 2103, 'https://example.test/e4', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', 981006))),
               TIMESTAMPTZ '2103-01-01 10:00+00', NULL),
              ('NFW-E5', 'local', repeat('f', 40), 2103, 'https://example.test/e5', 'FINISHED', 'x', '{}', '[]',
               jsonb_build_object('created', jsonb_build_array(jsonb_build_object('id_fencer', 981007))),
               TIMESTAMPTZ '2103-01-03 10:00+00', NULL);
  INSERT INTO tbl_audit_log (txt_table_name, id_row, txt_action, ts_created)
       VALUES ('tbl_fencer', 0, 'ALIGN_TO_PROD', TIMESTAMPTZ '2103-01-02 10:00+00'),
              ('tbl_fencer', 981001, 'UPDATE', TIMESTAMPTZ '2103-03-18 10:00+00');

  PERFORM fn_fencer_send_start(981004, 'SAVE', '{}'::jsonb);
  PERFORM fn_fencer_send_finish(981004, 'WRITTEN', NULL);
  PERFORM fn_fencer_send_start(981005, 'SAVE', '{}'::jsonb);
  PERFORM fn_fencer_send_finish(981005, 'REFUSED', 'NAME_YEAR_EXISTS');
END;
$setup$;

-- ===== 01-07 who waits =======================================================
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981001), TRUE,
  'NFW.01 a fencer of a finished run whose promote was refused waits');
SELECT is(
  (SELECT jsonb_results FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981001),
  '[{"category": "V3", "weapon": "EPEE", "place": 7}, {"category": "V3", "weapon": "FOIL", "place": 3}]'::jsonb,
  'NFW.02 the results of his event: category, weapon and place, in the order of the weapon');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981002), FALSE,
  'NFW.03 the promote of his run applied: he does not wait');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981003), FALSE,
  'NFW.04 PROD has a later run of his event (skipped: PROD holds it): he does not wait');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981004), FALSE,
  'NFW.05 a send with the state WRITTEN: he does not wait');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981005), TRUE,
  'NFW.06 a send with the state REFUSED: he waits');
SELECT ok(
  NOT has_function_privilege('anon', 'fn_fencers_made_by_ingest()', 'EXECUTE')
  AND has_function_privilege('authenticated', 'fn_fencers_made_by_ingest()', 'EXECUTE')
  AND has_function_privilege('service_role', 'fn_fencers_made_by_ingest()', 'EXECUTE'),
  'NFW.07 the administrator and the service role only');

-- ===== 08-13 the refresh fills an empty prior event ==========================
SELECT is(
  fn_fill_event_prior_events('NFW-E1', '[{"code": "NFW-E1", "prior": "NFW-P1"},
                                         {"code": "NFW-E2", "prior": "NFW-P3"},
                                         {"code": "NFW-E3", "prior": "NFW-P2"},
                                         {"code": "NFW-EX", "prior": "NFW-P1"}]'::jsonb),
  '{"filled": [{"code": "NFW-E1", "prior": "NFW-P1"}],
    "different": [{"code": "NFW-E2", "prior": "NFW-P2", "prod": "NFW-P3"}],
    "not_filled": [{"code": "NFW-E3", "prod": "NFW-P2", "reason": "another event of the season has this prior event"}]}'::jsonb,
  'NFW.08 an empty prior event is filled; a different one and one in use are reported; an event that is not here is left out');
SELECT is(
  (SELECT p.txt_code FROM tbl_event e JOIN tbl_event p ON p.id_event = e.id_prior_event WHERE e.txt_code = 'NFW-E1'),
  'NFW-P1', 'NFW.09 the event has the prior event of PROD');
SELECT is(
  (SELECT p.txt_code FROM tbl_event e JOIN tbl_event p ON p.id_event = e.id_prior_event WHERE e.txt_code = 'NFW-E2'),
  'NFW-P2', 'NFW.10 a different prior event stays as it is');
SELECT is(
  (SELECT id_prior_event FROM tbl_event WHERE txt_code = 'NFW-E3'), NULL,
  'NFW.11 a prior event that another event of the season has is not written');
SELECT is(
  fn_fill_event_prior_events('NFW-E1', '[{"code": "NFW-E1", "prior": "NFW-P1"}, {"code": "NFW-E3", "prior": "NFW-NONE"}]'::jsonb),
  '{"filled": [], "different": [],
    "not_filled": [{"code": "NFW-E3", "prod": "NFW-NONE", "reason": "the prior event is not here"}]}'::jsonb,
  'NFW.12 equal to PROD: nothing to do; a prior event that is not here is reported');
SELECT ok(
  NOT has_function_privilege('anon', 'fn_fill_event_prior_events(text,jsonb)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_fill_event_prior_events(text,jsonb)', 'EXECUTE')
  AND has_function_privilege('service_role', 'fn_fill_event_prior_events(text,jsonb)', 'EXECUTE'),
  'NFW.13 the service role only');

-- ===== 14-16 the event fields that the gate names ============================
SELECT is(
  fn_event_input_fields('NFW-E2'),
  '{"dt_start": "2103-04-15", "dt_end": "2103-04-15", "season": "NFW161B", "prior_event": "NFW-P2",
    "source_overrides": null}'::jsonb,
  'NFW.14 the fields of the event part of the input fingerprint, without the code');
SELECT throws_like(
  $$ SELECT fn_event_input_fields('NFW-NONE') $$, 'INGEST_RUN_EVENT_NOT_FOUND%',
  'NFW.15 an event that is not here refuses');
SELECT ok(
  NOT has_function_privilege('anon', 'fn_event_input_fields(text)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_event_input_fields(text)', 'EXECUTE')
  AND has_function_privilege('service_role', 'fn_event_input_fields(text)', 'EXECUTE'),
  'NFW.16 the service role only');

-- ===== 17-19 an alignment with PROD after the run ends the wait =============
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981006), FALSE,
  'NFW.17 his run has no promote record, but a refresh aligned with PROD after the run: he does not wait');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981007), TRUE,
  'NFW.18 the only alignment with PROD came before his run: he waits');
SELECT is(
  (SELECT bool_waits FROM fn_fencers_made_by_ingest() WHERE id_fencer = 981001), TRUE,
  'NFW.19 an audit row of another action after the run does not end the wait');

SELECT * FROM finish();
ROLLBACK;
