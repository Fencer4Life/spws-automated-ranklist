-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- ENTLINK.01–06, 09–11 — the ingest writes the fencer into the entry (FR-198)
-- =============================================================================
-- fn_link_event_registrations(event) links each entry of the event with no
-- fencer to the one fencer with a result in that event and the same folded
-- surname and first name, gender and birth year. It never guesses: two
-- candidates, two open entries for one fencer, or a fencer who has an entry of
-- the event already give no link. The plan operation link_event_registrations
-- calls it inside fn_promote_event_apply, on a first run and on a skip.
--
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 4 (rev 3, signed 2026-12-19). All names are invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(28);

-- A season of its own on EVF classic, with the latest real settings, unlocked (as 159).
INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2093-2094', DATE '2093-09-01', DATE '2094-06-30');
UPDATE tbl_season SET id_scoring_engine = (SELECT id_engine FROM tbl_scoring_engine WHERE txt_code = 'EVF_CLASSIC_V1_2025_2026')
 WHERE txt_code = 'SPWS-2093-2094';
UPDATE tbl_scoring_config dst SET
  int_mp_value = src.int_mp_value, int_podium_gold = src.int_podium_gold, int_podium_silver = src.int_podium_silver,
  int_podium_bronze = src.int_podium_bronze, num_ppw_multiplier = src.num_ppw_multiplier,
  num_mpw_multiplier = src.num_mpw_multiplier, int_min_participants_ppw = src.int_min_participants_ppw,
  int_min_participants_evf = src.int_min_participants_evf, json_ranking_rules = src.json_ranking_rules
FROM tbl_scoring_config src
WHERE src.id_season = (SELECT id_season FROM tbl_scoring_config
                        WHERE json_ranking_rules ? 'domestic' AND json_ranking_rules ? 'international'
                        ORDER BY id_season DESC LIMIT 1)
  AND dst.id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2093-2094');

DO $setup$
DECLARE
  v_season INT := (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2093-2094');
  v_org    INT := (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS');
  v_e      INT;
  v_tm     INT;
  v_tf     INT;
BEGIN
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
  VALUES ('PPW1-2093-2094', 'ENTLINK function', v_season, v_org, '2093-10-10', '2093-10-10', 'COMPLETED'),
         ('PPW2-2093-2094', 'ENTLINK apply',    v_season, v_org, '2093-11-10', '2093-11-10', 'COMPLETED'),
         ('PPW3-2093-2094', 'ENTLINK skip',     v_season, v_org, '2093-12-10', '2093-12-10', 'COMPLETED');

  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, enum_gender, bool_birth_year_estimated)
  VALUES (98701, 'ŁUKASZEWSKI', 'Adam', 2043, 'M', FALSE),  -- 01: the one fencer of an open entry
         (98702, 'BOGUSKI',     'Jan',  2043, 'M', FALSE),  -- 02: fits an entry that is linked to 98703
         (98703, 'INNY',        'Piotr',2043, 'M', FALSE),
         (98704, 'DWOJAK',      'Ewa',  2043, 'F', FALSE),  -- 03: two fencers fit one entry
         (98705, 'DWÓJAK',      'Ewa',  2043, 'F', FALSE),
         (98706, 'PARA',        'Ola',  2043, 'F', FALSE),  -- 03: two entries fit one fencer
         (98707, 'BEZWYNIKU',   'Jan',  2043, 'M', FALSE),  -- 04: no result in the event
         (98708, 'ROCZNIK',     'Jan',  2042, 'M', FALSE),  -- 04: another birth year
         (98709, 'PLEC',        'Kim',  2043, 'M', FALSE),  -- 04: another gender
         (98710, 'JUZ',         'Tom',  2043, 'M', FALSE),  -- 03: has an entry of the event already
         (98711, 'APLIK',       'Jan',  2043, 'M', FALSE),  -- 05: the apply links him
         (98712, 'POMIN',       'Jan',  2043, 'M', FALSE);  -- 05: the skip links him

  -- Event 1: the function cases.
  SELECT id_event INTO v_e FROM tbl_event WHERE txt_code = 'PPW1-2093-2094';
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e, 'ENTLINK-1-M', 'PPW', 'EPEE', 'M', 'V2', '2093-10-10') RETURNING id_tournament INTO v_tm;
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e, 'ENTLINK-1-F', 'PPW', 'EPEE', 'F', 'V2', '2093-10-10') RETURNING id_tournament INTO v_tf;
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place)
  VALUES (98701, v_tm, 1), (98702, v_tm, 2), (98708, v_tm, 3), (98709, v_tm, 4), (98710, v_tm, 5),
         (98704, v_tf, 1), (98705, v_tf, 2), (98706, v_tf, 3);
  INSERT INTO tbl_registration (id_event, id_fencer, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons)
  VALUES (v_e, NULL,  'LUKASZEWSKI', 'Adam',  'M', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, 98703, 'INNY',        'Piotr', 'M', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'DWOJAK',      'Ewa',   'F', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'PARA',        'Ola',   'F', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'PÁRA',        'Ola',   'F', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'BEZWYNIKU',   'Jan',   'M', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'ROCZNIK',     'Jan',   'M', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'PLEC',        'Kim',   'F', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, 98710, 'JUZ',         'Tom',   'M', 2043, ARRAY['EPEE']::enum_weapon_type[]),
         (v_e, NULL,  'JUŻ',         'Tom',   'M', 2043, ARRAY['FOIL']::enum_weapon_type[]);

  -- Event 2 (a first run: no result yet, the plan writes it) and event 3 (a
  -- skip: one result held). One open entry each.
  SELECT id_event INTO v_e FROM tbl_event WHERE txt_code = 'PPW2-2093-2094';
  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons)
  VALUES (v_e, 'APLIK', 'Jan', 'M', 2043, ARRAY['EPEE']::enum_weapon_type[]);

  SELECT id_event INTO v_e FROM tbl_event WHERE txt_code = 'PPW3-2093-2094';
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e, 'ENTLINK-3-M', 'PPW', 'EPEE', 'M', 'V2', '2093-12-10') RETURNING id_tournament INTO v_tm;
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (98712, v_tm, 1);
  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons)
  VALUES (v_e, 'POMIN', 'Jan', 'M', 2043, ARRAY['EPEE']::enum_weapon_type[]);
END $setup$;

-- ---------------------------------------------------------------- 01
SELECT is(fn_link_event_registrations((SELECT id_event FROM tbl_event WHERE txt_code = 'PPW1-2093-2094')), 1,
  'ENTLINK.01 the function links one entry of event 1 and says so');
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_first_name = 'Adam'), 98701,
  'ENTLINK.01 the entry LUKASZEWSKI Adam has the fencer ŁUKASZEWSKI Adam (Polish letters folded)');

-- ---------------------------------------------------------------- 02
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_first_name = 'Piotr'), 98703,
  'ENTLINK.02 an entry with a link keeps its fencer');

-- ---------------------------------------------------------------- 03
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_first_name = 'Ewa'), NULL::INT,
  'ENTLINK.03 an entry that two fencers fit gets no link');
SELECT is((SELECT count(*)::INT FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_first_name = 'Ola' AND r.id_fencer IS NULL), 2,
  'ENTLINK.03 two entries that fit one fencer get no link');
SELECT is((SELECT count(*)::INT FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_first_name = 'Tom' AND r.id_fencer IS NULL), 1,
  'ENTLINK.03 a second entry of a fencer who has an entry of the event gets no link');

-- ---------------------------------------------------------------- 04
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_surname = 'BEZWYNIKU'), NULL::INT,
  'ENTLINK.04 no link to a fencer with no result in the event');
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_surname = 'ROCZNIK'), NULL::INT,
  'ENTLINK.04 no link to a fencer with another birth year');
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PPW1-2093-2094' AND r.txt_surname = 'PLEC'), NULL::INT,
  'ENTLINK.04 no link to a fencer of another gender');

-- ---------------------------------------------------------------- 05: a first run
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPW2-2093-2094')->'parts')::TEXT AS inputs2 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT jsonb_build_object('event_code', 'PPW2-2093-2094', 'ops', jsonb_build_array(
  jsonb_build_object('op', 'find_or_create_tournament', 'ref', -1, 'event_id', e.id_event, 'weapon', 'EPEE', 'gender', 'M',
    'category', 'V2', 'date', '2093-11-10', 'tournament_type', 'PPW', 'url_results', NULL),
  jsonb_build_object('op', 'ingest_results', 'tournament', -1, 'participant_count', 1, 'joined_order', NULL,
    'rows', jsonb_build_array(jsonb_build_object('id_fencer', 98711, 'int_place', 1, 'txt_scraped_name', 'APLIK Jan'))),
  jsonb_build_object('op', 'link_event_registrations', 'id_event', e.id_event)))::TEXT AS plan2
  FROM tbl_event e WHERE e.txt_code = 'PPW2-2093-2094' \gset
SELECT lives_ok(format($$SELECT fn_promote_event_apply('PPW2-2093-2094', %L::JSONB, NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$,
                       :'plan2'::TEXT, :'inputs2'::TEXT),
  'ENTLINK.05 the apply of a plan with link_event_registrations succeeds');
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event) WHERE e.txt_code = 'PPW2-2093-2094'), 98711,
  'ENTLINK.05 the apply links the entry');

-- ---------------------------------------------------------------- 05: a skip
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_result_fingerprint('PPW3-2093-2094') AS held3 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT format('{"event_code": "PPW3-2093-2094", "ops": [{"op": "link_event_registrations", "id_event": %s}]}',
              (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW3-2093-2094')) AS plan3 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_promote_event_apply('PPW3-2093-2094', :'plan3'::JSONB, :'held3', '{}'::JSONB, NULL, 'COMPLETED', FALSE)::TEXT AS done3 \gset
SELECT is((:'done3'::JSONB->>'skipped')::BOOLEAN, TRUE, 'ENTLINK.05 the apply with the held fingerprint is a skip');
SELECT is((:'done3'::JSONB->>'linked')::INT, 1, 'ENTLINK.10 the answer of the apply gives the count of linked entries');
SELECT is((SELECT id_fencer FROM tbl_registration r JOIN tbl_event e USING (id_event) WHERE e.txt_code = 'PPW3-2093-2094'), 98712,
  'ENTLINK.05 the skip links the entry');
SELECT is(fn_event_result_fingerprint('PPW3-2093-2094'), :'held3',
  'ENTLINK.05 the skip leaves the result fingerprint as it was');

-- ---------------------------------------------------------------- 05: another event
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT format('{"event_code": "PPW3-2093-2094", "ops": [{"op": "link_event_registrations", "id_event": %s}]}',
              (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW1-2093-2094')) AS planx \gset
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPW3-2093-2094', %L::JSONB, %L, '{}'::JSONB, NULL, 'COMPLETED', FALSE)$$,
                          :'planx'::TEXT, :'held3'::TEXT),
  'PROMOTE_PLAN_EVENT:%',
  'ENTLINK.05 an operation for another event refuses the plan');

-- ---------------------------------------------------------------- 06
DELETE FROM tbl_recompute_queue WHERE id_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW1-2093-2094');
DO $edit$
DECLARE
  v_reg INT := (SELECT r.id_registration FROM tbl_registration r JOIN tbl_event e USING (id_event)
                 WHERE e.txt_code = 'PPW1-2093-2094' AND r.id_fencer = 98701);
BEGIN
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', '{"role":"authenticated","sub":"test-admin"}', TRUE);
  PERFORM fn_update_registration_as_admin(v_reg, NULL, NULL, 'M', 2044, ARRAY['EPEE']::enum_weapon_type[], NULL, NULL);
  RESET ROLE;
END $edit$;
SELECT is((SELECT int_birth_year::INT FROM tbl_fencer WHERE id_fencer = 98701), 2044,
  'ENTLINK.06 after the link, the edit of the entry changes the birth year of the fencer');
SELECT ok(EXISTS (SELECT 1 FROM tbl_recompute_queue q JOIN tbl_event e USING (id_event)
                   WHERE e.txt_code = 'PPW1-2093-2094' AND q.enum_status = 'PENDING'),
  'ENTLINK.06 the event of the fencer is queued for recompute');

-- ---------------------------------------------------------------- 09
SELECT ok(NOT has_function_privilege('anon', 'fn_link_event_registrations(integer)', 'EXECUTE'),
  'ENTLINK.09 a visitor cannot call the function');
SELECT ok(NOT has_function_privilege('authenticated', 'fn_link_event_registrations(integer)', 'EXECUTE'),
  'ENTLINK.09 a signed-in administrator cannot call the function');

-- ---------------------------------------------------------------- 11: the count in the run record (D1 A)
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_ingest_run_open('PPW3-2093-2094', 'cert', repeat('a', 40), 2094,
                          'https://www.fencingtimelive.com/tournaments/eventSchedule/ENTLINK11', NULL, NULL) AS run_id \gset
SELECT lives_ok(format('SELECT fn_ingest_run_set_linked(%s, 3)', :run_id::BIGINT),
  'ENTLINK.11 a RUNNING run takes the count of linked entries');
SELECT is((SELECT int_linked_entries FROM tbl_ingest_run WHERE id_ingest_run = :run_id), 3,
  'ENTLINK.11 the run record holds the count');
SELECT throws_like(format('SELECT fn_ingest_run_set_linked(%s, -1)', :run_id::BIGINT),
  'INGEST_RUN_LINKED%', 'ENTLINK.11 a negative count is refused');
SELECT fn_ingest_run_finish(:run_id, '{}'::JSONB);
SELECT throws_like(format('SELECT fn_ingest_run_set_linked(%s, 1)', :run_id::BIGINT),
  'INGEST_RUN_NOT_RUNNING%', 'ENTLINK.11 a closed run keeps its count');
SELECT fn_ingest_run_promote(:run_id, jsonb_build_object(
  'outcome', 'applied', 'fingerprint', repeat('f', 64), 'status', 'COMPLETED', 'writes', 4, 'linked', 2));
SELECT is((SELECT jsonb_promote->'linked' FROM tbl_ingest_run WHERE id_ingest_run = :run_id), '2'::JSONB,
  'ENTLINK.11 the promote ledger holds the count of linked entries');
SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'applied', 'fingerprint', repeat('f', 64), 'linked', -2))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_LINKED%', 'ENTLINK.11 a negative count in the ledger is refused');
SELECT throws_like(format($$SELECT fn_ingest_run_promote(%s, jsonb_build_object('outcome', 'refused', 'reason', 'x', 'linked', 1))$$, :run_id::BIGINT),
  'INGEST_RUN_PROMOTE_STATUS%', 'ENTLINK.11 a refusal records no count');
SELECT ok(NOT has_function_privilege('anon', 'fn_ingest_run_set_linked(bigint, integer)', 'EXECUTE')
      AND NOT has_function_privilege('authenticated', 'fn_ingest_run_set_linked(bigint, integer)', 'EXECUTE'),
  'ENTLINK.11 a visitor and a signed-in administrator cannot write the count');

SELECT * FROM finish();
ROLLBACK;
