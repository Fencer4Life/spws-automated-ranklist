-- =============================================================================
-- STATUS.PC — PLANNED → COMPLETED in one write (I139; plan
-- event-status-planned-to-completed-2026-11-29, Q1 A, signed 29 Nov 2026)
-- =============================================================================
-- PPS2s-2026-2027, 29 Nov 2026: the rule kept nobody of ours, so the CERT
-- ingest's apply wrote no result and then set COMPLETED on a PLANNED event.
-- fn_validate_event_transition refused that pair, and the apply wrote nothing.
-- The validator now admits PLANNED → COMPLETED; every other pair stays.
--
--   01 the apply of a PLANNED event, a plan with no tournament, status
--      COMPLETED: the event is COMPLETED, with no tournament
--   02 the same as a dry run: PROMOTE_DRY_RUN_OK, and the event stays PLANNED
--   03 CREATED → COMPLETED stays refused
--   04 a plan with no tournament for an event that holds results still raises
--      PROMOTE_PLAN_EMPTY
--
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(6);

-- A season of its own on EVF classic, with the latest real settings, unlocked (as 120).
INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2091-2092', DATE '2091-09-01', DATE '2092-06-30');
UPDATE tbl_season SET id_scoring_engine = (SELECT id_engine FROM tbl_scoring_engine WHERE txt_code = 'EVF_CLASSIC_V1_2025_2026')
 WHERE txt_code = 'SPWS-2091-2092';
UPDATE tbl_scoring_config dst SET
  int_mp_value = src.int_mp_value, int_podium_gold = src.int_podium_gold, int_podium_silver = src.int_podium_silver,
  int_podium_bronze = src.int_podium_bronze, num_ppw_multiplier = src.num_ppw_multiplier,
  num_mpw_multiplier = src.num_mpw_multiplier, int_min_participants_ppw = src.int_min_participants_ppw,
  int_min_participants_evf = src.int_min_participants_evf, json_ranking_rules = src.json_ranking_rules
FROM tbl_scoring_config src
WHERE src.id_season = (SELECT id_season FROM tbl_scoring_config
                        WHERE json_ranking_rules ? 'domestic' AND json_ranking_rules ? 'international'
                        ORDER BY id_season DESC LIMIT 1)
  AND dst.id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2091-2092');

-- Four PZSz events: two PLANNED with no result (01, 02), one CREATED (03) and
-- one PLANNED that holds a result (04).
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
SELECT v.c, 'STATUS.PC fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2091-2092'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'PZSz'), DATE '2091-11-22', DATE '2091-11-22',
       v.s::enum_event_status
  FROM (VALUES ('PPS9s-2091-2092', 'PLANNED'), ('PPS8s-2091-2092', 'PLANNED'),
               ('PPS7s-2091-2092', 'CREATED'), ('PPS6s-2091-2092', 'PLANNED')) v(c, s);

-- Born 2040: V2 at season end 2092.
INSERT INTO tbl_fencer (id_fencer, txt_surname, txt_first_name, int_birth_year, enum_gender, bool_birth_year_estimated)
VALUES (98411, 'ZAMKNIETY', 'Adam', 2040, 'M', FALSE);
INSERT INTO tbl_tournament (id_event, txt_code, txt_name, enum_type, enum_weapon, enum_gender, enum_age_category,
                            dt_tournament, int_participant_count, enum_import_status)
SELECT e.id_event, 'PPS6s-SENIOR-M-SABRE-2091-2092', 'r', 'PPS', 'SABRE', 'M', 'SENIOR', DATE '2091-11-22', 1, 'IMPORTED'
  FROM tbl_event e WHERE e.txt_code = 'PPS6s-2091-2092';
-- A PZSz senior tournament is SENIOR only, and the row has the age category
-- of the fencer, as the ingest writes it (ADR-100, amendment of 2026-12-18).
INSERT INTO tbl_result (id_fencer, id_tournament, int_place, txt_scraped_name, enum_source_age_category)
SELECT 98411, t.id_tournament, 1, 'ZAMKNIETY Adam', 'V2'
  FROM tbl_tournament t WHERE t.txt_code = 'PPS6s-SENIOR-M-SABRE-2091-2092';

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS9s-2091-2092')->'parts')::TEXT AS inputs9 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS8s-2091-2092')->'parts')::TEXT AS inputs8 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (fn_event_input_fingerprint('PPS6s-2091-2092')->'parts')::TEXT AS inputs6 \gset
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_result_fingerprint('PPS6s-2091-2092') AS prior6 \gset

-- ---------------------------------------------------------------- 01: the apply closes the event
SELECT lives_ok(format($$SELECT fn_promote_event_apply('PPS9s-2091-2092', '{"event_code": "PPS9s-2091-2092", "ops": []}'::JSONB,
                                                     NULL, %L::JSONB, NULL, 'COMPLETED', FALSE)$$, :'inputs9'::TEXT),
  'STATUS.PC.01 the apply of a PLANNED event with no tournament and the status COMPLETED succeeds');

SELECT ok((SELECT enum_status::TEXT FROM tbl_event WHERE txt_code = 'PPS9s-2091-2092') = 'COMPLETED'
      AND NOT EXISTS (SELECT 1 FROM tbl_tournament t JOIN tbl_event e ON e.id_event = t.id_event
                       WHERE e.txt_code = 'PPS9s-2091-2092'),
  'STATUS.PC.01 the event is COMPLETED, with no tournament');

-- ---------------------------------------------------------------- 02: the dry run writes nothing
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPS8s-2091-2092', '{"event_code": "PPS8s-2091-2092", "ops": []}'::JSONB,
                                                        NULL, %L::JSONB, NULL, 'COMPLETED', TRUE)$$, :'inputs8'::TEXT),
  'PROMOTE_DRY_RUN_OK %',
  'STATUS.PC.02 a dry run of the same raises PROMOTE_DRY_RUN_OK');

SELECT is((SELECT enum_status::TEXT FROM tbl_event WHERE txt_code = 'PPS8s-2091-2092'), 'PLANNED',
  'STATUS.PC.02 after the dry run the event is still PLANNED');

-- ---------------------------------------------------------------- 03: the other pairs stay
SELECT throws_ok(
  'UPDATE tbl_event SET enum_status = ''COMPLETED'' WHERE txt_code = ''PPS7s-2091-2092''',
  NULL,
  'Invalid event status transition: CREATED → COMPLETED',
  'STATUS.PC.03 CREATED → COMPLETED stays refused');

-- ---------------------------------------------------------------- 04: an event with results is never emptied
SELECT throws_like(format($$SELECT fn_promote_event_apply('PPS6s-2091-2092', '{"event_code": "PPS6s-2091-2092", "ops": []}'::JSONB,
                                                        NULL, %L::JSONB, %L, 'COMPLETED', FALSE)$$,
                          :'inputs6'::TEXT, :'prior6'::TEXT),
  'PROMOTE_PLAN_EMPTY%',
  'STATUS.PC.04 a plan with no tournament for an event that holds results still raises PROMOTE_PLAN_EMPTY');

SELECT * FROM finish();
ROLLBACK;
