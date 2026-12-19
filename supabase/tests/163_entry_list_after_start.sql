-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- PASTEL.01–07 — the entry list of a started event (FR-195)
-- =============================================================================
-- From the start day of an event, vw_registration_entry_list gives no row to a
-- visitor (the role anon). A signed-in administrator reads the rows at each
-- date, also of a cancelled event. The organizer download and the revenue
-- forecast read the entries through their own functions, so they do not change.
--
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 1. Every person here is invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(13);

DO $setup$
DECLARE
  v_season INT := (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2025-2026');
  v_org    INT := (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS');
  v_today  DATE := (now() AT TIME ZONE 'Europe/Warsaw')::DATE;
BEGIN
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
  VALUES ('PAST163FUT',  'PASTEL future',    v_season, v_org, v_today + 30, v_today + 30, 'COMPLETED'),
         ('PAST163TODAY','PASTEL today',     v_season, v_org, v_today,      v_today,      'COMPLETED'),
         ('PAST163DONE', 'PASTEL completed', v_season, v_org, v_today - 5,  v_today - 5,  'COMPLETED'),
         ('PAST163NONE', 'PASTEL no date',   v_season, v_org, NULL,         NULL,         'COMPLETED'),
         ('PAST163CANC', 'PASTEL cancelled', v_season, v_org, v_today - 5,  v_today - 5,  'CANCELLED');

  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons, txt_club)
  SELECT e.id_event, 'PASTEL' || e.txt_code, 'Anna', 'F', 1970, ARRAY['EPEE','FOIL']::enum_weapon_type[], 'KLUB163'
    FROM tbl_event e WHERE e.txt_code LIKE 'PAST163%';

  -- The forecast key of the completed event, and one live FTL export token.
  INSERT INTO tbl_event_report_token (uuid_token, id_event)
  SELECT '16300000-0000-4000-8000-000000000001', id_event FROM tbl_event WHERE txt_code = 'PAST163DONE';
  INSERT INTO tbl_ftl_export_token (uuid_token, txt_label)
    VALUES ('16300000-0000-4000-8000-000000000002', 'pgTAP 163 live');
END $setup$;

-- A visitor's count of rows for each fixture event, read as the role anon.
DO $visitor$
BEGIN
  SET LOCAL ROLE anon;
  PERFORM set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
  PERFORM set_config('pastel.anon', (
    SELECT jsonb_object_agg(e.txt_code, (SELECT count(*) FROM vw_registration_entry_list v WHERE v.id_event = e.id_event))::TEXT
      FROM tbl_event e WHERE e.txt_code LIKE 'PAST163%'), TRUE);
  RESET ROLE;
END $visitor$;

-- The same count, read as a signed-in administrator.
DO $admin$
BEGIN
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claim.role', 'authenticated', TRUE);
  PERFORM set_config('request.jwt.claims', '{"role":"authenticated","sub":"test-admin"}', TRUE);
  PERFORM set_config('pastel.admin', (
    SELECT jsonb_object_agg(e.txt_code, (SELECT count(*) FROM vw_registration_entry_list v WHERE v.id_event = e.id_event))::TEXT
      FROM tbl_event e WHERE e.txt_code LIKE 'PAST163%'), TRUE);
  RESET ROLE;
END $admin$;

-- PASTEL.01
SELECT is((current_setting('pastel.anon')::JSONB ->> 'PAST163FUT')::INT, 1,
  'PASTEL.01 a visitor reads the row of an event with a start date after today');

-- PASTEL.02
SELECT is((current_setting('pastel.anon')::JSONB ->> 'PAST163TODAY')::INT, 0,
  'PASTEL.02 a visitor reads no row of an event that starts today');
SELECT is((current_setting('pastel.anon')::JSONB ->> 'PAST163DONE')::INT, 0,
  'PASTEL.02 a visitor reads no row of an event that started before today');

-- PASTEL.03
SELECT is((current_setting('pastel.anon')::JSONB ->> 'PAST163NONE')::INT, 0,
  'PASTEL.03 a visitor reads no row of an event with no start date');

-- PASTEL.04
SELECT is((current_setting('pastel.admin')::JSONB ->> 'PAST163DONE')::INT, 1,
  'PASTEL.04 a signed-in administrator reads the row of a started event');
SELECT is((current_setting('pastel.admin')::JSONB ->> 'PAST163TODAY')::INT, 1,
  'PASTEL.04 a signed-in administrator reads the row of an event that starts today');

-- PASTEL.05
SELECT is((current_setting('pastel.admin')::JSONB ->> 'PAST163CANC')::INT, 1,
  'PASTEL.05 a signed-in administrator reads the row of a cancelled event');

-- PASTEL.06
SELECT columns_are('public', 'vw_registration_entry_list',
  ARRAY['id_registration', 'id_event', 'txt_surname', 'txt_first_name', 'enum_gender',
        'arr_weapons', 'enum_age_category', 'txt_country'],
  'PASTEL.06 the view keeps its eight columns');
SELECT hasnt_column('vw_registration_entry_list', 'int_birth_year',
  'PASTEL.06 the view has no birth year');
SELECT hasnt_column('vw_registration_entry_list', 'txt_club',
  'PASTEL.06 the view has no club');

-- PASTEL.07 — the forecast and the organizer download, read as a visitor with
-- their keys, still return the entry of the started event.
DO $keys$
BEGIN
  SET LOCAL ROLE anon;
  PERFORM set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
  PERFORM set_config('pastel.forecast', COALESCE(jsonb_array_length(
    fn_event_revenue_report((SELECT id_event FROM tbl_event WHERE txt_code = 'PAST163DONE'),
                            '16300000-0000-4000-8000-000000000001') -> 'entries'), -1)::TEXT, TRUE);
  PERFORM set_config('pastel.ftl', (
    SELECT count(*) FROM fn_ftl_export_entries((SELECT id_event FROM tbl_event WHERE txt_code = 'PAST163DONE'),
                                               '16300000-0000-4000-8000-000000000002'))::TEXT, TRUE);
  RESET ROLE;
END $keys$;

SELECT is(current_setting('pastel.forecast')::INT, 1,
  'PASTEL.07 the revenue forecast returns the entry of a started event');
SELECT is(current_setting('pastel.ftl')::INT, 2,
  'PASTEL.07 the organizer download returns the entry of a started event, one row for each weapon');

-- PASTEL.01 — the rule is on the role anon only: the database owner reads all.
SELECT is((SELECT count(*)::INT FROM vw_registration_entry_list v
             JOIN tbl_event e ON e.id_event = v.id_event WHERE e.txt_code LIKE 'PAST163%'), 5,
  'PASTEL.01 the owner of the database reads each row');

SELECT * FROM finish();
ROLLBACK;
