-- =============================================================================
-- ADM.POL.22 — the apply writes the alias of a fuzzy link (ADR-129 §1 step 4)
-- =============================================================================
-- ADR-129, signed by the user in chat on 15 December 2026. A row printed POL
-- that the matcher links to a fencer, when the alias checker says "same
-- person", gets its printed name as an alias of the fencer. The recorded run
-- keeps it as the plan operation add_fencer_alias; fn_promote_event_apply
-- writes it (migration 20261215000001).
--
--   01 the apply of a plan with add_fencer_alias succeeds
--   02 the fencer has the alias
--   03 the same alias twice in one plan is one alias
--   04 an alias for a fencer who is not there refuses the plan
--   05 an empty alias refuses the plan
--
-- All names are invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(6);

-- A season of its own on EVF classic, with the latest real settings, unlocked (as 147).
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

-- Four PLANNED PZSz events with no result, one for each apply.
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
SELECT v.c, 'ADM.POL.22 fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2093-2094'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'PZSz'), DATE '2093-11-22', DATE '2093-11-22',
       'PLANNED'
  FROM (VALUES ('PPS9s-2093-2094'), ('PPS8s-2093-2094'), ('PPS7s-2093-2094'), ('PPS6s-2093-2094')) v(c);

INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, enum_gender, bool_birth_year_estimated)
VALUES (98611, 'KOWALEWSKI', 'Piotr', 2043, 'M', FALSE),
       (98612, 'NOWAKOWSKI', 'Lech', 2043, 'M', FALSE);

-- ---------------------------------------------------------------- 01, 02: the alias is written
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS9s-2093-2094')->'parts')::TEXT AS inputs9 \gset
SELECT lives_ok(format($$SELECT fn_promote_event_apply('PPS9s-2093-2094',
    '{"event_code": "PPS9s-2093-2094", "ops": [{"op": "add_fencer_alias", "id_fencer": 98611, "alias": "KOWALEWSKI Pjotr"}]}'::JSONB,
    NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$, :'inputs9'::TEXT),
  'ADM.POL.22.01 the apply of a plan with add_fencer_alias succeeds');

SELECT ok((SELECT json_name_aliases FROM tbl_fencer WHERE id_fencer = 98611) @> '["KOWALEWSKI Pjotr"]'::JSONB,
  'ADM.POL.22.02 the fencer has the printed name as an alias');

-- ---------------------------------------------------------------- 03: one alias, written twice
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS8s-2093-2094')->'parts')::TEXT AS inputs8 \gset
SELECT lives_ok(format($$SELECT fn_promote_event_apply('PPS8s-2093-2094',
    '{"event_code": "PPS8s-2093-2094", "ops": [{"op": "add_fencer_alias", "id_fencer": 98612, "alias": "NOWAKOWSKI Lesh"},
                                              {"op": "add_fencer_alias", "id_fencer": 98612, "alias": "NOWAKOWSKI Lesh"}]}'::JSONB,
    NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$, :'inputs8'::TEXT),
  'ADM.POL.22.03 the same alias twice in one plan applies');

SELECT is((SELECT jsonb_array_length(json_name_aliases) FROM tbl_fencer WHERE id_fencer = 98612), 1,
  'ADM.POL.22.03 the same alias twice is one alias');

-- ---------------------------------------------------------------- 04: a fencer who is not there
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS7s-2093-2094')->'parts')::TEXT AS inputs7 \gset
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPS7s-2093-2094',
    '{"event_code": "PPS7s-2093-2094", "ops": [{"op": "add_fencer_alias", "id_fencer": 98699, "alias": "NIKT Jan"}]}'::JSONB,
    NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$, :'inputs7'::TEXT),
  'PROMOTE_PLAN_FENCER:%',
  'ADM.POL.22.04 an alias for a fencer who is not there refuses the plan');

-- ---------------------------------------------------------------- 05: an empty alias
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS6s-2093-2094')->'parts')::TEXT AS inputs6 \gset
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPS6s-2093-2094',
    '{"event_code": "PPS6s-2093-2094", "ops": [{"op": "add_fencer_alias", "id_fencer": 98611, "alias": "  "}]}'::JSONB,
    NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$, :'inputs6'::TEXT),
  'PROMOTE_PLAN_ALIAS:%',
  'ADM.POL.22.05 an empty alias refuses the plan');

SELECT * FROM finish();
ROLLBACK;
