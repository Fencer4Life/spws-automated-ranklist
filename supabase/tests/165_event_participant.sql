-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- PLIST.20–30, 35, 39 — the participation list of an event (FR-196)
-- =============================================================================
-- tbl_event_participant keeps one pair for each fencer and weapon of an event:
-- the name, the country, the gender, the age category and a mark. Only the
-- service role reads and writes it. fn_replace_event_participants(event, rows)
-- replaces the list of one event; the plan operation replace_event_participants
-- calls it inside fn_promote_event_apply, on a first run and on a skip.
-- tbl_event_registration_on_prod keeps the registration switch of PROD that
-- the refresh read (D2 A): the switch of CERT itself stays off by design.
--
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 2 (rev 2, signed 2026-12-19); facts page
-- doc/plans/participation-list-source-facts-2026-12-19.html (D1 A, D2 A).
-- All names are invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(28);

-- A season of its own on EVF classic, with the latest real settings, unlocked (as 159).
INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2095-2096', DATE '2095-09-01', DATE '2096-06-30');
UPDATE tbl_season SET id_scoring_engine = (SELECT id_engine FROM tbl_scoring_engine WHERE txt_code = 'EVF_CLASSIC_V1_2025_2026')
 WHERE txt_code = 'SPWS-2095-2096';
UPDATE tbl_scoring_config dst SET
  int_mp_value = src.int_mp_value, int_podium_gold = src.int_podium_gold, int_podium_silver = src.int_podium_silver,
  int_podium_bronze = src.int_podium_bronze, num_ppw_multiplier = src.num_ppw_multiplier,
  num_mpw_multiplier = src.num_mpw_multiplier, int_min_participants_ppw = src.int_min_participants_ppw,
  int_min_participants_evf = src.int_min_participants_evf, json_ranking_rules = src.json_ranking_rules
FROM tbl_scoring_config src
WHERE src.id_season = (SELECT id_season FROM tbl_scoring_config
                        WHERE json_ranking_rules ? 'domestic' AND json_ranking_rules ? 'international'
                        ORDER BY id_season DESC LIMIT 1)
  AND dst.id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2095-2096');

DO $setup$
DECLARE
  v_season INT := (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2095-2096');
  v_org    INT := (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS');
  v_e      INT;
  v_t      INT;
BEGIN
  INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
  VALUES ('PPW1-2095-2096', 'PLIST function', v_season, v_org, '2095-10-10', '2095-10-10', 'COMPLETED'),
         ('PPW2-2095-2096', 'PLIST apply',    v_season, v_org, '2095-11-10', '2095-11-10', 'COMPLETED'),
         ('PPW3-2095-2096', 'PLIST skip',     v_season, v_org, '2095-12-10', '2095-12-10', 'COMPLETED');
  INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, enum_gender, bool_birth_year_estimated)
  VALUES (98801, 'LISTOWY', 'Jan', 2045, 'M', FALSE),   -- 26: the result of the first run
         (98802, 'POMINIETY', 'Jan', 2045, 'M', FALSE); -- 25: the result that the skip keeps

  -- Event 3 holds a result already: the apply with its fingerprint is a skip.
  SELECT id_event INTO v_e FROM tbl_event WHERE txt_code = 'PPW3-2095-2096';
  INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
       VALUES (v_e, 'PLIST-3-M', 'PPW', 'EPEE', 'M', 'V2', '2095-12-10') RETURNING id_tournament INTO v_t;
  INSERT INTO tbl_result (id_fencer, id_tournament, int_place) VALUES (98802, v_t, 1);
END $setup$;

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW1-2095-2096') AS e1,
       (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW2-2095-2096') AS e2,
       (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW3-2095-2096') AS e3 \gset

-- ---------------------------------------------------------------- 20
SELECT ok((SELECT relrowsecurity FROM pg_class WHERE oid = 'public.tbl_event_participant'::regclass),
  'PLIST.20 the table has row security');
SELECT ok(NOT has_table_privilege('anon', 'public.tbl_event_participant', 'SELECT')
      AND NOT has_table_privilege('anon', 'public.tbl_event_participant', 'INSERT'),
  'PLIST.20 a visitor reads no row and writes no row');
SELECT ok(NOT has_table_privilege('authenticated', 'public.tbl_event_participant', 'SELECT')
      AND NOT has_table_privilege('authenticated', 'public.tbl_event_participant', 'INSERT'),
  'PLIST.20 a signed-in administrator reads no row and writes no row');

-- ---------------------------------------------------------------- 21
SELECT is(fn_replace_event_participants(:e1, '[
  {"weapon": "EPEE", "name": "WZORCOWY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": null, "key": "wzorcowy jan|POL", "url": "https://example.test/a"},
  {"weapon": "EPEE", "name": "NIEOBECNY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": "DNS", "key": "nieobecny jan|POL", "url": "https://example.test/a"},
  {"weapon": "FOIL", "name": "WZORCOWY Jan", "country": "POL", "gender": null, "category": null, "mark": "DNF", "key": "wzorcowy jan|POL", "url": null}
]'::JSONB), 3, 'PLIST.21 the write function writes the list and gives the count');
SELECT fn_replace_event_participants(:e2, '[{"weapon": "SABRE", "name": "INNY Jan", "country": "CZE", "gender": "M", "category": "V1", "mark": null, "key": "inny jan|CZE", "url": null}]'::JSONB);
SELECT is(fn_replace_event_participants(:e1, '[{"weapon": "EPEE", "name": "WZORCOWY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": null, "key": "wzorcowy jan|POL", "url": null}]'::JSONB),
  1, 'PLIST.21 a second write replaces the full list of the event');
SELECT is((SELECT count(*)::INT FROM tbl_event_participant WHERE id_event = :e2), 1,
  'PLIST.21 the list of a different event stays');

-- ---------------------------------------------------------------- 22
SELECT throws_ok(format($$SELECT fn_replace_event_participants(%s, '[
  {"weapon": "EPEE", "name": "DWA Jan", "country": "POL", "key": "dwa jan|POL"},
  {"weapon": "EPEE", "name": "Dwa Jan", "country": "POL", "key": "dwa jan|POL"}]'::JSONB)$$, :e1::INT),
  '23505', NULL::TEXT, 'PLIST.22 a second row with the same event, weapon and key is refused');

-- ---------------------------------------------------------------- 23
SELECT throws_ok(format($$SELECT fn_replace_event_participants(%s, '[{"weapon": "EPEE", "name": "ZLY Jan", "key": "zly jan|POL", "mark": "LATE"}]'::JSONB)$$, :e1::INT),
  '23514', NULL::TEXT, 'PLIST.23 a mark that is not DNF, DNQ, DNS or EXCLUDED is refused');
SELECT fn_replace_event_participants(:e1, '[
  {"weapon": "EPEE", "name": "A Jan", "key": "a jan|POL", "mark": "DNF"},
  {"weapon": "EPEE", "name": "B Jan", "key": "b jan|POL", "mark": "DNS"},
  {"weapon": "EPEE", "name": "C Jan", "key": "c jan|POL", "mark": "EXCLUDED"},
  {"weapon": "EPEE", "name": "D Jan", "key": "d jan|POL", "mark": null}]'::JSONB);
SELECT is((SELECT array_agg(txt_key ORDER BY txt_key) FROM tbl_event_participant WHERE id_event = :e1 AND bool_counted),
  ARRAY['a jan|POL', 'd jan|POL'], 'PLIST.23 a pair with no mark or with DNF is counted');
SELECT is((SELECT array_agg(txt_key ORDER BY txt_key) FROM tbl_event_participant WHERE id_event = :e1 AND NOT bool_counted),
  ARRAY['b jan|POL', 'c jan|POL'], 'PLIST.23 a pair with DNS or EXCLUDED is not counted');

-- ---------------------------------------------------------------- 39 (rev 4)
SELECT fn_replace_event_participants(:e1, '[{"weapon": "SABRE", "name": "WYCOFANA Ola", "key": "wycofana ola|POL", "mark": "DNS", "status": "Scratched"}]'::JSONB);
SELECT is((SELECT txt_ftl_status FROM tbl_event_participant WHERE id_event = :e1), 'Scratched',
  'PLIST.39 the write function stores the Fencing Time status');
SELECT throws_ok(format($$SELECT fn_replace_event_participants(%s, '[{"weapon": "SABRE", "name": "ZLA Ola", "key": "zla ola|POL", "status": "Late"}]'::JSONB)$$, :e1::INT),
  '23514', NULL::TEXT, 'PLIST.39 a status that is not Scratched or CheckedIn is refused');

-- ---------------------------------------------------------------- 24
SELECT ok(NOT has_function_privilege('anon', 'fn_replace_event_participants(integer, jsonb)', 'EXECUTE')
      AND NOT has_function_privilege('authenticated', 'fn_replace_event_participants(integer, jsonb)', 'EXECUTE'),
  'PLIST.24 a visitor and a signed-in administrator cannot write the list');
SELECT ok(NOT has_function_privilege('anon', 'fn_set_event_registration_on_prod(text, boolean)', 'EXECUTE')
      AND NOT has_function_privilege('authenticated', 'fn_set_event_registration_on_prod(text, boolean)', 'EXECUTE'),
  'PLIST.24 a visitor and a signed-in administrator cannot write the fact of PROD');

-- ---------------------------------------------------------------- 25: a skip
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_result_fingerprint('PPW3-2095-2096') AS held3 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT jsonb_build_object('event_code', 'PPW3-2095-2096', 'ops', jsonb_build_array(
  jsonb_build_object('op', 'replace_event_participants', 'id_event', :e3, 'rows', '[
    {"weapon": "EPEE", "name": "POMINIETY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": null, "key": "pominiety jan|POL"}]'::JSONB)))::TEXT AS plan3 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_promote_event_apply('PPW3-2095-2096', :'plan3'::JSONB, :'held3', '{}'::JSONB, NULL, 'COMPLETED', FALSE)::TEXT AS done3 \gset
SELECT is((:'done3'::JSONB->>'skipped')::BOOLEAN, TRUE, 'PLIST.25 the apply with the held fingerprint is a skip');
SELECT is((SELECT array_agg(txt_name) FROM tbl_event_participant WHERE id_event = :e3), ARRAY['POMINIETY Jan'],
  'PLIST.25 the skip writes the list');
SELECT is(fn_event_result_fingerprint('PPW3-2095-2096'), :'held3', 'PLIST.25 the skip leaves the results and the fingerprint');

-- ---------------------------------------------------------------- 26: a first run
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPW2-2095-2096')->'parts')::TEXT AS inputs2 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT jsonb_build_object('event_code', 'PPW2-2095-2096', 'ops', jsonb_build_array(
  jsonb_build_object('op', 'find_or_create_tournament', 'ref', -1, 'event_id', :e2, 'weapon', 'EPEE', 'gender', 'M',
    'category', 'V2', 'date', '2095-11-10', 'tournament_type', 'PPW', 'url_results', NULL),
  jsonb_build_object('op', 'ingest_results', 'tournament', -1, 'participant_count', 1, 'joined_order', NULL,
    'rows', jsonb_build_array(jsonb_build_object('id_fencer', 98801, 'int_place', 1, 'txt_scraped_name', 'LISTOWY Jan'))),
  jsonb_build_object('op', 'replace_event_participants', 'id_event', :e2, 'rows', '[
    {"weapon": "EPEE", "name": "LISTOWY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": null, "key": "listowy jan|POL"},
    {"weapon": "EPEE", "name": "WYCOFANY Jan", "country": "POL", "gender": "M", "category": "V2", "mark": "DNS", "key": "wycofany jan|POL"}]'::JSONB)))::TEXT AS plan2 \gset

-- ---------------------------------------------------------------- 28: a dry run first
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPW2-2095-2096', %L::JSONB, NULL, %L::JSONB, NULL, 'COMPLETED', TRUE)$$,
                          :'plan2'::TEXT, :'inputs2'::TEXT),
  'PROMOTE_DRY_RUN_OK%', 'PLIST.28 a dry run of the apply raises its answer');
SELECT is((SELECT array_agg(txt_name) FROM tbl_event_participant WHERE id_event = :e2), ARRAY['INNY Jan'],
  'PLIST.28 a dry run writes no row of the list');

SELECT lives_ok(format($$SELECT fn_promote_event_apply('PPW2-2095-2096', %L::JSONB, NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$,
                       :'plan2'::TEXT, :'inputs2'::TEXT),
  'PLIST.26 the apply of a plan with replace_event_participants succeeds');
SELECT is((SELECT array_agg(txt_name ORDER BY txt_name) FROM tbl_event_participant WHERE id_event = :e2),
  ARRAY['LISTOWY Jan', 'WYCOFANY Jan'], 'PLIST.26 the apply writes the list with the results');

-- ---------------------------------------------------------------- 27
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT format('{"event_code": "PPW3-2095-2096", "ops": [{"op": "replace_event_participants", "id_event": %s, "rows": []}]}', :e1) AS planx \gset
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPW3-2095-2096', %L::JSONB, %L, '{}'::JSONB, NULL, 'COMPLETED', FALSE)$$,
                          :'planx'::TEXT, :'held3'::TEXT),
  'PROMOTE_PLAN_EVENT:%', 'PLIST.27 an operation for a different event refuses the plan');

-- ---------------------------------------------------------------- 35
SELECT is(fn_set_event_registration_on_prod('PPW1-2095-2096', TRUE),
  jsonb_build_object('event', 'PPW1-2095-2096', 'on_prod', TRUE), 'PLIST.35 the function writes the fact of PROD');
SELECT fn_set_event_registration_on_prod('PPW1-2095-2096', FALSE);
SELECT is((SELECT array_agg(bool_on_prod) FROM tbl_event_registration_on_prod WHERE id_event = :e1), ARRAY[FALSE],
  'PLIST.35 a second read replaces the fact: one row for each event');
SELECT throws_like($$SELECT fn_set_event_registration_on_prod('NOPE-2095-2096', TRUE)$$,
  'EVENT_NOT_FOUND%', 'PLIST.35 an unknown event code is refused');

-- ---------------------------------------------------------------- 29
DELETE FROM tbl_event WHERE id_event = :e1;
SELECT is((SELECT count(*)::INT FROM tbl_event_participant WHERE id_event = :e1), 0,
  'PLIST.29 the delete of an event with no result deletes its list');
SELECT is((SELECT count(*)::INT FROM tbl_event_registration_on_prod WHERE id_event = :e1), 0,
  'PLIST.29 and its fact of PROD');

-- ---------------------------------------------------------------- 30
-- The one exception is the actual revenue report of release 3 (FR-197): it
-- answers only the holder of the live report key of the event (ACTREV.01).
SELECT is((SELECT count(*)::INT FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND has_function_privilege('anon', p.oid, 'EXECUTE')
              AND p.proname <> 'fn_event_actual_revenue_report'
              AND (p.prosrc ILIKE '%tbl_event_participant%' OR p.prosrc ILIKE '%tbl_event_registration_on_prod%')),
  0, 'PLIST.30 no function that a visitor can call reads the list or the fact, except the key-gated actual report');

SELECT * FROM finish();
ROLLBACK;
