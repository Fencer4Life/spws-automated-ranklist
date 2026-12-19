-- =============================================================================
-- EVENT.WEAPONS — a weapon that the event does not have (plan
-- ftl-results-api-reader rev 9, 03.11, Q18 B)
-- =============================================================================
-- The user, 29 Nov 2026: "one weapon is missing in the event header. now we
-- found it in the results, so we update it on the event level. add sabre and
-- change the event code to reflect it".
--
--   fn_event_code_with_weapons(code, weapons): the code of ADR-046 for the
--     weapons. A code whose first part ends with weapon letters gets the
--     letters of the weapons, in alphabetical order; any other code stays.
--   fn_set_event_weapons(id_event, old code, new code, weapons): writes the
--     weapons and the code together, and rebuilds the codes of the
--     tournaments (ADR-096). It refuses a code that moved, a code that the
--     weapons do not give, a code of another event and a weapon removed. A
--     second call with the same values changes nothing.
--   The records of the event follow the code (Q22 A, 29 Nov 2026): its run
--     records, its sightings and its row of the results sync. A record that
--     holds the new code already stops the change.
--   fn_promote_event_apply: the plan operation set_event_weapons. The apply
--     then follows the new code: its fingerprint, its dry run and the event
--     it returns. A skip still applies the operation, which then changes
--     nothing.
--
-- pgTAP 71.5 (the code letters agree with arr_weapons) stays true.
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(27);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2087-2088', DATE '2087-09-01', DATE '2088-06-30');
UPDATE tbl_season SET id_scoring_engine = (SELECT id_engine FROM tbl_scoring_engine WHERE txt_code = 'EVF_CLASSIC_V1_2025_2026')
 WHERE txt_code = 'SPWS-2087-2088';
UPDATE tbl_scoring_config dst SET
  int_mp_value = src.int_mp_value, int_podium_gold = src.int_podium_gold, int_podium_silver = src.int_podium_silver,
  int_podium_bronze = src.int_podium_bronze, num_ppw_multiplier = src.num_ppw_multiplier,
  num_mpw_multiplier = src.num_mpw_multiplier, int_min_participants_ppw = src.int_min_participants_ppw,
  int_min_participants_evf = src.int_min_participants_evf, json_ranking_rules = src.json_ranking_rules
FROM tbl_scoring_config src
WHERE src.id_season = (SELECT id_season FROM tbl_scoring_config
                        WHERE json_ranking_rules ? 'domestic' AND json_ranking_rules ? 'international'
                        ORDER BY id_season DESC LIMIT 1)
  AND dst.id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2087-2088');

INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status, arr_weapons)
SELECT v.c, 'EVENT.WEAPONS fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2087-2088'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF'), DATE '2087-11-20', DATE '2087-11-22',
       'IN_PROGRESS', v.w::enum_weapon_type[]
  FROM (VALUES ('PEW3ef-2087-2088', '{EPEE,FOIL}'), ('IMEW-2087-2088', '{EPEE,FOIL}'),
               ('PEW4f-2087-2088', '{FOIL}')) v(c, w);

-- Born 2038: V2 at season end 2088.
INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, enum_gender, bool_birth_year_estimated)
VALUES (98431, 'WEAPONSA', 'Adam', 2038, 'M', FALSE), (98432, 'WEAPONSB', 'Bogdan', 2038, 'M', FALSE);

-- What an earlier run left: men's foil V2, with one result.
INSERT INTO tbl_tournament (id_event, txt_code, txt_name, enum_type, enum_weapon, enum_gender, enum_age_category,
                            dt_tournament, int_participant_count, enum_import_status)
SELECT e.id_event, 'PEW3ef-V2-M-FOIL-2087-2088', 'r', 'PEW', 'FOIL', 'M', 'V2', DATE '2087-11-20', 2, 'IMPORTED'
  FROM tbl_event e WHERE e.txt_code = 'PEW3ef-2087-2088';
INSERT INTO tbl_result (id_fencer, id_tournament, int_place, txt_scraped_name)
SELECT 98431, t.id_tournament, 1, 'WEAPONSA Adam'
  FROM tbl_tournament t WHERE t.txt_code = 'PEW3ef-V2-M-FOIL-2087-2088';

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT id_event AS ev FROM tbl_event WHERE txt_code = 'PEW3ef-2087-2088' \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT id_event AS imew FROM tbl_event WHERE txt_code = 'IMEW-2087-2088' \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT id_tournament AS foil FROM tbl_tournament WHERE txt_code = 'PEW3ef-V2-M-FOIL-2087-2088' \gset

-- The records of the event under its old code: a run record, a sighting and
-- the row of the results sync (Q22 A).
INSERT INTO tbl_ingest_run (txt_event_code, txt_environment, txt_git_commit, int_season_end_year, url_event,
                            txt_input_fingerprint, jsonb_input_parts, jsonb_roster_before)
VALUES ('PEW3ef-2087-2088', 'cert', repeat('a', 40), 2088, '', 'x', '{}', '[]');
INSERT INTO tbl_listing_sighting (txt_event_code, txt_listing_key, txt_sha256)
VALUES ('PEW3ef-2087-2088', 'k', repeat('b', 64));
INSERT INTO tbl_results_sync_event (txt_event_code) VALUES ('PEW3ef-2087-2088');

-- ---------------------------------------------------------------- the code of ADR-046
SELECT is(fn_event_code_with_weapons('PEW3ef-2026-2027', ARRAY['SABRE', 'EPEE', 'FOIL']), 'PEW3efs-2026-2027',
  'EVENT.WEAPONS.01 the letters of a PEW code follow the weapons, in alphabetical order');
SELECT is(fn_event_code_with_weapons('PEW12s-2026-2027', ARRAY['SABRE', 'EPEE']), 'PEW12es-2026-2027',
  'EVENT.WEAPONS.01 a letter can go before the letters of the code');
SELECT is(fn_event_code_with_weapons('PPS1f-2026-2027', ARRAY['FOIL', 'SABRE']), 'PPS1fs-2026-2027',
  'EVENT.WEAPONS.01 each code whose first part ends with weapon letters gets them (pgTAP 71.5)');
SELECT is(fn_event_code_with_weapons('IMEW-2026-2027', ARRAY['EPEE', 'FOIL', 'SABRE']), 'IMEW-2026-2027',
  'EVENT.WEAPONS.02 a code with no letters stays (ADR-089, amendment of 6 Oct 2026)');
SELECT is(fn_event_code_with_weapons('PPW1-2026-2027', ARRAY['EPEE', 'FOIL', 'SABRE']), 'PPW1-2026-2027',
  'EVENT.WEAPONS.02 so does a PPW code');

-- ---------------------------------------------------------------- the refusals: nothing written
SELECT throws_like(format($$SELECT fn_set_event_weapons(%s, 'PEW3e-2087-2088', 'PEW3efs-2087-2088', ARRAY['EPEE','FOIL','SABRE'])$$, :ev::INT),
  'EVENT_WEAPONS_CODE_MOVED%', 'EVENT.WEAPONS.03 an old code that the event does not have is refused');
SELECT throws_like(format($$SELECT fn_set_event_weapons(%s, 'PEW3ef-2087-2088', 'PEW3fs-2087-2088', ARRAY['EPEE','FOIL','SABRE'])$$, :ev::INT),
  'EVENT_WEAPONS_CODE:%', 'EVENT.WEAPONS.04 a new code that the weapons do not give is refused');
SELECT throws_like(format($$SELECT fn_set_event_weapons(%s, 'PEW3ef-2087-2088', 'PEW3f-2087-2088', ARRAY['FOIL'])$$, :ev::INT),
  'EVENT_WEAPONS_REMOVED%', 'EVENT.WEAPONS.05 a weapon of the event is never removed');

SAVEPOINT taken;
UPDATE tbl_event SET txt_code = 'PEW3efs-2087-2088', arr_weapons = '{EPEE,FOIL,SABRE}' WHERE txt_code = 'PEW4f-2087-2088';
SELECT throws_like(format($$SELECT fn_set_event_weapons(%s, 'PEW3ef-2087-2088', 'PEW3efs-2087-2088', ARRAY['EPEE','FOIL','SABRE'])$$, :ev::INT),
  'EVENT_WEAPONS_CODE_TAKEN%', 'EVENT.WEAPONS.06 a code that a second event holds is refused');
ROLLBACK TO SAVEPOINT taken;

SAVEPOINT held;
INSERT INTO tbl_results_sync_event (txt_event_code) VALUES ('PEW3efs-2087-2088');
SELECT throws_like(format($$SELECT fn_set_event_weapons(%s, 'PEW3ef-2087-2088', 'PEW3efs-2087-2088', ARRAY['EPEE','FOIL','SABRE'])$$, :ev::INT),
  'EVENT_WEAPONS_CODE_TAKEN%', 'EVENT.WEAPONS.15 a record that holds the new code already stops the change');
ROLLBACK TO SAVEPOINT held;

SELECT ok((SELECT txt_code = 'PEW3ef-2087-2088' AND arr_weapons = '{EPEE,FOIL}' FROM tbl_event WHERE id_event = :ev)
      AND (SELECT txt_code FROM tbl_tournament WHERE id_tournament = :foil) = 'PEW3ef-V2-M-FOIL-2087-2088',
  'EVENT.WEAPONS.03-06 after each refusal the event and its tournaments are as they were');

SELECT ok(NOT has_function_privilege('anon', 'fn_set_event_weapons(integer, text, text, text[])', 'EXECUTE')
      AND NOT has_function_privilege('authenticated', 'fn_set_event_weapons(integer, text, text, text[])', 'EXECUTE')
      AND has_function_privilege('service_role', 'fn_set_event_weapons(integer, text, text, text[])', 'EXECUTE'),
  'EVENT.WEAPONS.07 only the service role writes the weapons');

-- ---------------------------------------------------------------- a code with no letters: only the weapons
SELECT is(fn_set_event_weapons(:imew, 'IMEW-2087-2088', 'IMEW-2087-2088', ARRAY['SABRE', 'EPEE', 'FOIL']) ->> 'event',
  'IMEW-2087-2088', 'EVENT.WEAPONS.08 a code with no letters keeps its code');
SELECT is((SELECT arr_weapons FROM tbl_event WHERE id_event = :imew), '{EPEE,FOIL,SABRE}'::enum_weapon_type[],
  'EVENT.WEAPONS.08 and gets the weapons');

-- ---------------------------------------------------------------- the apply: the operation, then the new code
CREATE TEMP TABLE p (label TEXT PRIMARY KEY, j JSONB);
-- pgt-ignore-start typecheck: temp tables/views this file creates (the checker sees only the live schema)
INSERT INTO p VALUES ('plan', jsonb_build_object('event_code', 'PEW3ef-2087-2088', 'ops', jsonb_build_array(
  jsonb_build_object('op', 'set_event_weapons', 'id_event', :ev, 'old_code', 'PEW3ef-2087-2088',
    'new_code', 'PEW3efs-2087-2088', 'weapons', jsonb_build_array('EPEE', 'FOIL', 'SABRE')),
  jsonb_build_object('op', 'find_or_create_tournament', 'ref', :foil, 'event_id', :ev, 'weapon', 'FOIL', 'gender', 'M',
    'category', 'V2', 'date', '2087-11-20', 'tournament_type', 'PEW', 'url_results', NULL),
  jsonb_build_object('op', 'ingest_results', 'tournament', :foil, 'participant_count', 2, 'joined_order', NULL,
    'rows', jsonb_build_array(
      jsonb_build_object('id_fencer', 98431, 'int_place', 1, 'txt_scraped_name', 'WEAPONSA Adam'),
      jsonb_build_object('id_fencer', 98432, 'int_place', 2, 'txt_scraped_name', 'WEAPONSB Bogdan'))),
  jsonb_build_object('op', 'find_or_create_tournament', 'ref', -1, 'event_id', :ev, 'weapon', 'SABRE', 'gender', 'M',
    'category', 'V2', 'date', '2087-11-22', 'tournament_type', 'PEW', 'url_results', NULL),
  jsonb_build_object('op', 'ingest_results', 'tournament', -1, 'participant_count', 2, 'joined_order', NULL,
    'rows', jsonb_build_array(
      jsonb_build_object('id_fencer', 98432, 'int_place', 1, 'txt_scraped_name', 'WEAPONSB Bogdan'),
      jsonb_build_object('id_fencer', 98431, 'int_place', 2, 'txt_scraped_name', 'WEAPONSA Adam'))))));
INSERT INTO p VALUES ('wrong_event', jsonb_build_object('event_code', 'PEW3ef-2087-2088', 'ops', jsonb_build_array(
  jsonb_build_object('op', 'set_event_weapons', 'id_event', :imew, 'old_code', 'PEW3ef-2087-2088',
    'new_code', 'PEW3efs-2087-2088', 'weapons', jsonb_build_array('EPEE', 'FOIL', 'SABRE')),
  (SELECT j->'ops'->1 FROM p WHERE label = 'plan'))));
-- pgt-ignore-end typecheck
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PEW3ef-2087-2088')->'parts')::TEXT AS inputs \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_result_fingerprint('PEW3ef-2087-2088') AS prior_fp \gset

-- pgt-ignore-start typecheck: temp tables/views this file creates (the checker sees only the live schema)
SELECT throws_like(format($$SELECT fn_promote_event_apply('PEW3ef-2087-2088', %L::JSONB, NULL, %L::JSONB, %L, 'IN_PROGRESS', FALSE)$$,
                          (SELECT j FROM p WHERE label = 'wrong_event'), :'inputs', :'prior_fp'),
  'PROMOTE_PLAN_EVENT%', 'EVENT.WEAPONS.09 the operation names the event of the apply');

SELECT throws_like(format($$SELECT fn_promote_event_apply('PEW3ef-2087-2088', %L::JSONB, NULL, %L::JSONB, %L, 'IN_PROGRESS', TRUE)$$,
                          (SELECT j FROM p WHERE label = 'plan'), :'inputs', :'prior_fp'),
  'PROMOTE_DRY_RUN_OK %', 'EVENT.WEAPONS.10 a dry run reads the fingerprint by the new code');
-- pgt-ignore-end typecheck
SELECT is((SELECT txt_code FROM tbl_event WHERE id_event = :ev), 'PEW3ef-2087-2088',
  'EVENT.WEAPONS.10 after the dry run the event keeps its code');

CREATE TEMP TABLE r (j JSONB);
-- pgt-ignore-start typecheck: temp tables/views this file creates (the checker sees only the live schema)
INSERT INTO r SELECT fn_promote_event_apply('PEW3ef-2087-2088', (SELECT j FROM p WHERE label = 'plan'), NULL,
                                            :'inputs'::JSONB, :'prior_fp', 'IN_PROGRESS', FALSE);
SELECT is((SELECT j->>'event' FROM r), 'PEW3efs-2087-2088',
  'EVENT.WEAPONS.11 the apply returns the new code');
SELECT is((SELECT j->>'fingerprint' FROM r), fn_event_result_fingerprint('PEW3efs-2087-2088'),
  'EVENT.WEAPONS.11 and the fingerprint of the event under it');
-- pgt-ignore-end typecheck
SELECT is((SELECT arr_weapons FROM tbl_event WHERE id_event = :ev), '{EPEE,FOIL,SABRE}'::enum_weapon_type[],
  'EVENT.WEAPONS.12 the event gets the weapon');
SELECT is((SELECT array_agg(txt_code ORDER BY txt_code) FROM tbl_tournament WHERE id_event = :ev),
  ARRAY['PEW3efs-V2-M-FOIL-2087-2088', 'PEW3efs-V2-M-SABRE-2087-2088'],
  'EVENT.WEAPONS.12 each tournament has the new code, the one it had and the one the apply created (ADR-096)');
SELECT is((SELECT COUNT(*)::INT FROM tbl_result r JOIN tbl_tournament t ON t.id_tournament = r.id_tournament
            WHERE t.id_event = :ev), 4, 'EVENT.WEAPONS.12 and the results of the plan');
SELECT is((SELECT array_agg(DISTINCT txt_event_code) FROM tbl_ingest_run WHERE txt_event_code LIKE 'PEW3ef%-2087-2088'),
  ARRAY['PEW3efs-2087-2088'], 'EVENT.WEAPONS.16 the run records of the event have the new code (Q22 A)');
SELECT is((SELECT array_agg(DISTINCT txt_event_code) FROM tbl_listing_sighting WHERE txt_event_code LIKE 'PEW3ef%-2087-2088'),
  ARRAY['PEW3efs-2087-2088'], 'EVENT.WEAPONS.16 and its sightings');
SELECT is((SELECT array_agg(txt_event_code) FROM tbl_results_sync_event WHERE txt_event_code LIKE 'PEW3ef%-2087-2088'),
  ARRAY['PEW3efs-2087-2088'], 'EVENT.WEAPONS.17 and its row of the results sync');

-- A second apply under the new code, whose result the event already holds: a
-- skip, and the operation changes nothing.
-- pgt-ignore-start typecheck: temp tables/views this file creates (the checker sees only the live schema)
SELECT is(fn_promote_event_apply('PEW3efs-2087-2088',
            (SELECT jsonb_set(j, '{event_code}', '"PEW3efs-2087-2088"') FROM p WHERE label = 'plan'),
            (SELECT j->>'fingerprint' FROM r), :'inputs'::JSONB, NULL, 'IN_PROGRESS', FALSE)
          - 'writes' - 'tournaments' - 'deleted',
  jsonb_build_object('event', 'PEW3efs-2087-2088', 'skipped', TRUE, 'fingerprint', (SELECT j->>'fingerprint' FROM r),
                     'status', 'IN_PROGRESS', 'linked', 0),
  'EVENT.WEAPONS.13 a skip applies the operation again, and it changes nothing');
-- pgt-ignore-end typecheck

-- ---------------------------------------------------------------- pgTAP 71.5 stays true
SELECT is(
  (SELECT COUNT(*)::INT
     FROM tbl_event e
    WHERE e.txt_code LIKE '%-2087-2088'
      AND split_part(e.txt_code, '-', 1) ~ '[efs]$'
      AND e.arr_weapons::TEXT[] <> ARRAY(
            SELECT CASE c WHEN 'e' THEN 'EPEE' WHEN 'f' THEN 'FOIL' WHEN 's' THEN 'SABRE' END
              FROM regexp_split_to_table(substring(split_part(e.txt_code, '-', 1) FROM '[efs]+$'), '') c)),
  0, 'EVENT.WEAPONS.14 the weapons agree with the letters of each code (pgTAP 71.5)');

SELECT * FROM finish();
ROLLBACK;
