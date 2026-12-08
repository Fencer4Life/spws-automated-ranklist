-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — AUDSZ: the audit log records changes, and equal writes write nothing
-- =============================================================================
-- Verifies migration 20261208000001_audit_log_records_changes.sql. Plan
-- doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026 ("otherwise all as recommended.
-- I sign off, lets implement the detailed plan"). Release 1: D2, D3, D4, D10.
--
-- D2  An UPDATE that changes nothing, or only ts_updated / ts_points_calc,
--     writes no audit row.
-- D3  An UPDATE audit row holds the changed columns and the identity columns
--     of its table. A DELETE audit row keeps the full old row.
-- D4  A second ingest of equal results writes no row: the results, the match
--     candidates and the tournament keep their row versions (ctid).
-- D10 A second EVF calendar run with an equal payload writes no event row.
--
-- A write changes the ctid of a row, also inside one transaction. Thus the
-- tests compare ctids, not xmin. All rows are invented. Everything rolls back.
-- =============================================================================

BEGIN;
-- The V-cat guard is not the subject of this file (as in 10_ingest_pipeline.sql).
ALTER TABLE tbl_result DISABLE TRIGGER trg_assert_result_vcat;
SELECT plan(27);

-- ----- fixtures --------------------------------------------------------------
DO $setup$
DECLARE
  v_season INT;
  v_org    INT;
  v_event  INT;
BEGIN
  SELECT id_organizer INTO v_org FROM tbl_organizer WHERE txt_code = 'SPWS';
  v_season := fn_create_season('AUDSZ-SEASON', '2093-09-01', '2094-06-30');
  UPDATE tbl_season SET id_scoring_engine =
         (SELECT id_engine FROM tbl_scoring_engine WHERE txt_code = 'EVF_CLASSIC_V1_2025_2026')
   WHERE id_season = v_season;

  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, enum_status,
                         dt_start, dt_end, txt_location)
  VALUES ('PPW1-2093-2094', 'AUDSZ event', v_season, v_org, 'PLANNED',
          '2093-10-10', '2093-10-11', 'Old city')
  RETURNING id_event INTO v_event;

  INSERT INTO tbl_tournament (id_event, txt_code, txt_name, enum_type, enum_weapon,
                              enum_gender, enum_age_category, dt_tournament,
                              int_participant_count, enum_import_status)
  VALUES (v_event, 'PPW1-V2-M-EPEE-2093-2094', 'AUDSZ tournament', 'PPW', 'EPEE',
          'M', 'V2', '2093-10-10', 0, 'PLANNED');

  INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year, txt_nationality) VALUES
    ('AUDSZONE', 'Adam', 1970, 'POL'),
    ('AUDSZTWO', 'Bartosz', 1970, 'POL'),
    ('AUDSZTHREE', 'Cezary', 1970, 'POL');
END;
$setup$;

-- pgt-ignore-start typecheck: temp tables this file creates (the checker sees only the live schema)
CREATE TEMP TABLE t152_payload ON COMMIT DROP AS
SELECT jsonb_build_array(
  jsonb_build_object('id_fencer', (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZONE'),
    'int_place', 1, 'txt_scraped_name', 'AUDSZONE Adam', 'num_confidence', 98.5,
    'enum_match_status', 'AUTO_MATCHED'),
  jsonb_build_object('id_fencer', (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZTWO'),
    'int_place', 2, 'txt_scraped_name', 'AUDSZTWO Bartosz'),
  jsonb_build_object('id_fencer', (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZTHREE'),
    'int_place', 3, 'txt_scraped_name', 'AUDSZTHREE Cezary', 'enum_match_method', 'USER_CONFIRMED',
    'txt_entered_for', 'POL')
) AS results;

SELECT fn_ingest_tournament_results(
  (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  (SELECT results FROM t152_payload));

CREATE TEMP TABLE t152_mark ON COMMIT DROP AS
SELECT COALESCE(max(id_log), 0) AS id_log FROM tbl_audit_log;

-- ----- D2: an UPDATE that changes nothing writes no audit row -----------------
UPDATE tbl_event SET txt_location = txt_location WHERE txt_code = 'PPW1-2093-2094';
UPDATE tbl_tournament SET enum_weapon = enum_weapon WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094';
UPDATE tbl_result SET int_place = int_place
 WHERE id_tournament = (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094');
UPDATE tbl_fencer SET txt_surname = txt_surname WHERE txt_surname LIKE 'AUDSZ%';
UPDATE tbl_season SET dt_end = dt_end WHERE txt_code = 'AUDSZ-SEASON';

-- AUDSZ.01a–e
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_event'), 0,
  'AUDSZ.01a an UPDATE of tbl_event that changes nothing writes no audit row');
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_tournament'), 0,
  'AUDSZ.01b an UPDATE of tbl_tournament that changes nothing writes no audit row');
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_result'), 0,
  'AUDSZ.01c an UPDATE of tbl_result that changes nothing writes no audit row');
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_fencer'), 0,
  'AUDSZ.01d an UPDATE of tbl_fencer that changes nothing writes no audit row');
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_season'), 0,
  'AUDSZ.01e an UPDATE of tbl_season that changes nothing writes no audit row');

-- ----- D2: a change of a timestamp only writes no audit row -------------------
UPDATE tbl_event SET ts_updated = now() + INTERVAL '1 hour' WHERE txt_code = 'PPW1-2093-2094';
UPDATE tbl_result SET ts_points_calc = now() + INTERVAL '1 hour'
 WHERE id_tournament = (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094');

-- AUDSZ.02a–b
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_event'), 0,
  'AUDSZ.02a an UPDATE of ts_updated only writes no audit row');
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_result'), 0,
  'AUDSZ.02b an UPDATE of ts_points_calc only writes no audit row');

-- ----- D3: an UPDATE row holds the changed and the identity columns -----------
UPDATE tbl_event SET txt_location = 'New city' WHERE txt_code = 'PPW1-2093-2094';

-- AUDSZ.03a–c
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
            AND txt_table_name = 'tbl_event'), 1,
  'AUDSZ.03a an UPDATE of one column writes one audit row');
SELECT is(
  (SELECT ARRAY(SELECT jsonb_object_keys(jsonb_new_values) ORDER BY 1) FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_event'
      AND jsonb_new_values ->> 'txt_location' = 'New city'),
  ARRAY['id_event', 'txt_code', 'txt_location'],
  'AUDSZ.03b the new values hold the changed column and the identity of the event');
SELECT is(
  (SELECT jsonb_old_values FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_event'
      AND jsonb_new_values ->> 'txt_location' = 'New city')
    - 'id_event',
  jsonb_build_object('txt_code', 'PPW1-2093-2094', 'txt_location', 'Old city'),
  'AUDSZ.03c the old values hold the old value of the same columns');

-- AUDSZ.03d — the identity of each audited table
UPDATE tbl_result SET int_place = 4
 WHERE txt_scraped_name = 'AUDSZTHREE Cezary';
UPDATE tbl_tournament SET int_participant_count = 4 WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094';
UPDATE tbl_fencer SET int_birth_year = 1969 WHERE txt_surname = 'AUDSZTHREE';
UPDATE tbl_season SET dt_end = '2094-06-29' WHERE txt_code = 'AUDSZ-SEASON';
SELECT set_eq(
  $$SELECT txt_table_name, ARRAY(SELECT jsonb_object_keys(jsonb_new_values) ORDER BY 1)
      FROM tbl_audit_log
     WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name <> 'tbl_event'$$,
  $$VALUES ('tbl_result',     ARRAY['id_fencer', 'id_result', 'id_tournament', 'int_place']),
           ('tbl_tournament', ARRAY['id_event', 'id_tournament', 'int_participant_count', 'txt_code']),
           ('tbl_fencer',     ARRAY['id_fencer', 'int_birth_year', 'txt_first_name', 'txt_surname']),
           ('tbl_season',     ARRAY['dt_end', 'id_season', 'txt_code'])$$,
  'AUDSZ.03d each audited table adds its own identity columns');

-- AUDSZ.03e — the old birth year stays readable (43.7, the restore trail)
SELECT is(
  (SELECT jsonb_old_values ->> 'int_birth_year' FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_fencer'
      AND jsonb_new_values ->> 'int_birth_year' = '1969'),
  '1970',
  'AUDSZ.03e a fencer row keeps the old birth year');

-- ----- D3: a DELETE row keeps the full old row --------------------------------
CREATE TEMP TABLE t152_deleted ON COMMIT DROP AS
SELECT to_jsonb(r) AS full_row FROM tbl_result r WHERE r.txt_scraped_name = 'AUDSZTWO Bartosz';
DELETE FROM tbl_match_candidate WHERE txt_scraped_name = 'AUDSZTWO Bartosz';
DELETE FROM tbl_result WHERE txt_scraped_name = 'AUDSZTWO Bartosz';

-- AUDSZ.04
SELECT is(
  (SELECT jsonb_old_values FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_result'
      AND txt_action = 'DELETE'),
  (SELECT full_row FROM t152_deleted),
  'AUDSZ.04 a DELETE audit row keeps the full old row');

-- ----- the signed-in admin ------------------------------------------------------
SELECT set_config('request.jwt.claims', '{"sub": "00000000-0000-0000-0000-0000000a0d52"}', true);
UPDATE tbl_event SET txt_location = 'Admin city' WHERE txt_code = 'PPW1-2093-2094';
SELECT set_config('request.jwt.claims', '{}', true);

-- AUDSZ.05
SELECT is(
  (SELECT txt_admin_user FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_event'
      AND jsonb_new_values ->> 'txt_location' = 'Admin city'),
  '00000000-0000-0000-0000-0000000a0d52',
  'AUDSZ.05 the audit row names the signed-in admin');

-- ----- the readers give their answer from a short row ---------------------------
-- AUDSZ.06 — fn_event_details_set_at: the time of the last admin change of a detail
SELECT is(
  fn_event_details_set_at((SELECT id_event FROM tbl_event WHERE txt_code = 'PPW1-2093-2094')),
  (SELECT ts_created FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_event'
      AND txt_admin_user IS NOT NULL),
  'AUDSZ.06 fn_event_details_set_at reads the admin change from a short row');

-- AUDSZ.07 — an admin save that repeats a results link does not name it
SELECT set_config('request.jwt.claims', '{"sub": "00000000-0000-0000-0000-0000000a0d52"}', true);
UPDATE tbl_event SET url_event = 'https://www.fencingtimelive.com/tournaments/eventSchedule/AUDSZ'
 WHERE txt_code = 'PPW1-2093-2094';
UPDATE tbl_event SET txt_location = 'Admin city 2'
 WHERE txt_code = 'PPW1-2093-2094';
SELECT set_config('request.jwt.claims', '{}', true);
SELECT is(
  (SELECT count(*)::INT FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_event'
      AND jsonb_new_values ? 'url_event'),
  1,
  'AUDSZ.07 only the save that changed the results link holds url_event');

-- AUDSZ.08 — the results-link reader keeps the link that the admin set
SELECT is(
  (SELECT bool_and((a.jsonb_old_values ->> 'url_event') IS DISTINCT FROM (a.jsonb_new_values ->> 'url_event'))
     FROM tbl_audit_log a
    WHERE a.id_log > (SELECT id_log FROM t152_mark) AND a.txt_table_name = 'tbl_event'
      AND a.jsonb_new_values ? 'url_event'),
  TRUE,
  'AUDSZ.08 each row that names a results link changed it (fn_clear_calendar_results_links)');

-- AUDSZ.09 — the fencer alignment finds id_fencer at the top level of a result row
UPDATE tbl_result SET id_fencer = (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZTWO')
 WHERE txt_scraped_name = 'AUDSZONE Adam';
SELECT is(
  (SELECT ROW(jsonb_old_values ->> 'id_fencer', jsonb_new_values ->> 'id_fencer')::TEXT
     FROM tbl_audit_log
    WHERE id_log > (SELECT id_log FROM t152_mark) AND txt_table_name = 'tbl_result'
      AND txt_action = 'UPDATE' AND jsonb_new_values ? 'id_fencer'
      AND (jsonb_old_values ->> 'id_fencer') <> (jsonb_new_values ->> 'id_fencer')),
  ROW((SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZONE')::TEXT,
      (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZTWO')::TEXT)::TEXT,
  'AUDSZ.09 a result row holds the old and the new id_fencer');
UPDATE tbl_result SET id_fencer = (SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'AUDSZONE')
 WHERE txt_scraped_name = 'AUDSZONE Adam';

-- ----- D4: a second ingest of equal results writes nothing ----------------------
SELECT fn_ingest_tournament_results(
  (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  (SELECT results FROM t152_payload));

CREATE TEMP TABLE t152_before ON COMMIT DROP AS
SELECT 'result' AS kind, r.id_result AS id, r.ctid::TEXT AS row_version FROM tbl_result r
  JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
 WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'
UNION ALL
SELECT 'candidate', m.id_match, m.ctid::TEXT FROM tbl_match_candidate m
  JOIN tbl_result r ON r.id_result = m.id_result
  JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
 WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'
UNION ALL
SELECT 'tournament', t.id_tournament, t.ctid::TEXT FROM tbl_tournament t
 WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094';

TRUNCATE t152_mark;
INSERT INTO t152_mark SELECT max(id_log) FROM tbl_audit_log;

SELECT fn_ingest_tournament_results(
  (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  (SELECT results FROM t152_payload));

-- AUDSZ.11a–c
SELECT is((SELECT count(*)::INT FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)), 0,
  'AUDSZ.11a a second ingest of equal results writes no audit row');
SELECT set_eq(
  $$SELECT kind, id, row_version FROM t152_before$$,
  $$SELECT 'result', r.id_result, r.ctid::TEXT AS row_version FROM tbl_result r
      JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
     WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'
    UNION ALL
    SELECT 'candidate', m.id_match, m.ctid::TEXT FROM tbl_match_candidate m
      JOIN tbl_result r ON r.id_result = m.id_result
      JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
     WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'
    UNION ALL
    SELECT 'tournament', t.id_tournament, t.ctid::TEXT FROM tbl_tournament t
     WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'$$,
  'AUDSZ.11b the results, the candidates and the tournament keep their IDs and row versions');
SELECT is(
  (SELECT enum_import_status::TEXT FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  'SCORED',
  'AUDSZ.11c the tournament stays SCORED');

-- ----- D4: a different place still rewrites the results -------------------------
SELECT fn_ingest_tournament_results(
  (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  jsonb_set((SELECT results FROM t152_payload), '{1,int_place}', '4'), 4);

-- AUDSZ.12a–b
SELECT is(
  (SELECT array_agg(int_place ORDER BY int_place) FROM tbl_result r
     JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
    WHERE t.txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  ARRAY[1, 3, 4],
  'AUDSZ.12a an ingest with a different place writes the new places');
SELECT ok(
  (SELECT count(*) FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
      AND txt_table_name = 'tbl_result' AND txt_action = 'DELETE') = 3,
  'AUDSZ.12b the replaced results have their DELETE audit rows');

-- ----- D4: an equal list with a new field size is scored again ------------------
TRUNCATE t152_mark;
INSERT INTO t152_mark SELECT max(id_log) FROM tbl_audit_log;
SELECT fn_ingest_tournament_results(
  (SELECT id_tournament FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  jsonb_set((SELECT results FROM t152_payload), '{1,int_place}', '4'), 12);

-- AUDSZ.13
SELECT is(
  (SELECT int_participant_count FROM tbl_tournament WHERE txt_code = 'PPW1-V2-M-EPEE-2093-2094'),
  12,
  'AUDSZ.13 an equal list with a new field size writes the new size');

-- AUDSZ.14 — the scores follow the new field size
SELECT ok(
  (SELECT count(*) FROM tbl_audit_log WHERE id_log > (SELECT id_log FROM t152_mark)
      AND txt_table_name = 'tbl_result' AND txt_action = 'UPDATE'
      AND jsonb_new_values ? 'num_final_score') > 0,
  'AUDSZ.14 the scores of a new field size are written and audited');

-- ----- D10: a second EVF calendar run with an equal payload writes no event row --
DO $evf$
DECLARE
  v_org INT;
  v_season INT;
BEGIN
  INSERT INTO tbl_organizer (txt_code, txt_name) VALUES ('EVF', 'European Veterans Fencing')
  ON CONFLICT (txt_code) DO NOTHING;
  SELECT id_organizer INTO v_org FROM tbl_organizer WHERE txt_code = 'EVF';
  INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES
    ('SPWS-6400-6401', '6400-08-01', '6401-07-31'),
    ('SPWS-6401-6402', '6401-08-01', '6402-07-31');
  SELECT id_season INTO v_season FROM tbl_season WHERE txt_code = 'SPWS-6401-6402';
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, enum_status, dt_start, dt_end, arr_weapons)
  SELECT 'PEW1e-6400-6401', 'EVF Circuit – Alpha (AAA)', id_season, v_org, 'COMPLETED',
         '6400-10-01', '6400-10-01', ARRAY['EPEE']::enum_weapon_type[]
    FROM tbl_season WHERE txt_code = 'SPWS-6400-6401';
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, enum_status, dt_start, dt_end,
                         id_evf_calendar_event, txt_evf_slug, arr_weapons)
  VALUES
    ('PEW1e-6401-6402', 'EVF Circuit – Alpha (AAA)', v_season, v_org, 'PLANNED',
     '6401-10-01', '6401-10-01', 9521, 'alpha-6401', ARRAY['EPEE']::enum_weapon_type[]),
    ('PEW2e-6401-6402', 'EVF Circuit – Omega (OOO)', v_season, v_org, 'PLANNED',
     '6402-03-01', '6402-03-01', 9522, 'omega-6401', ARRAY['EPEE']::enum_weapon_type[]);
  -- As on CERT: the row already holds the link to its earlier edition.
  UPDATE tbl_event SET id_prior_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'PEW1e-6400-6401')
   WHERE txt_code = 'PEW1e-6401-6402';
END;
$evf$;

CREATE TEMP TABLE t152_evf ON COMMIT DROP AS
SELECT jsonb_build_array(
  jsonb_build_object('name','EVF Circuit – Alpha (AAA)','dt_start','6401-10-01',
    'dt_end','6401-10-01','weapons', jsonb_build_array('EPEE'),
    'evf_calendar_id', 9521, 'evf_slug','alpha-6401','is_team', false,
    'is_cancelled', false, 'desired_code','PEW1e-6401-6402'),
  jsonb_build_object('name','EVF Circuit – Omega (OOO)','dt_start','6402-03-01',
    'dt_end','6402-03-01','weapons', jsonb_build_array('EPEE'),
    'evf_calendar_id', 9522, 'evf_slug','omega-6401','is_team', false,
    'is_cancelled', false, 'desired_code','PEW2e-6401-6402')
) AS events;

SELECT fn_ingest_evf_calendar((SELECT events FROM t152_evf),
  (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-6401-6402'), 2);

CREATE TEMP TABLE t152_evf_before ON COMMIT DROP AS
SELECT e.id_event, e.ctid::TEXT AS row_version FROM tbl_event e
  JOIN tbl_season s ON s.id_season = e.id_season WHERE s.txt_code = 'SPWS-6401-6402';

SELECT fn_ingest_evf_calendar((SELECT events FROM t152_evf),
  (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-6401-6402'), 2);

-- AUDSZ.16a — the payload links Alpha to its earlier edition
SELECT is(
  (SELECT p.txt_code FROM tbl_event e JOIN tbl_event p ON p.id_event = e.id_prior_event
    WHERE e.txt_code = 'PEW1e-6401-6402'),
  'PEW1e-6400-6401',
  'AUDSZ.16a the run keeps the earlier edition (the fixture works)');

-- AUDSZ.16b
SELECT set_eq(
  $$SELECT id_event, row_version FROM t152_evf_before$$,
  $$SELECT e.id_event, e.ctid::TEXT AS row_version FROM tbl_event e
      JOIN tbl_season s ON s.id_season = e.id_season WHERE s.txt_code = 'SPWS-6401-6402'$$,
  'AUDSZ.16b a second EVF calendar run with an equal payload writes no event row');

-- pgt-ignore-end typecheck

SELECT * FROM finish();
ROLLBACK;
