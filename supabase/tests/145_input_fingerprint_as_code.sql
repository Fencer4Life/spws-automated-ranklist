-- =============================================================================
-- INPUT.ASCODE — the part event of the input fingerprint can hash a given code
-- (plan renamed-event-gate-mirror-dry-run-and-report-2026-11-29, Q1 A; I129)
-- =============================================================================
-- An ingest on CERT that reads a weapon that the event does not have gives the
-- event a new code (ADR-121 §6). The part event of fn_event_input_fingerprint
-- hashes the code. Thus a CERT run and PROD hashed two different codes for one
-- event, and the gate stopped on input.event. The function now takes a second
-- argument, p_as_code: the part event then hashes that code in place of the
-- code of the row. With no second argument, each hash stays as it was. The run
-- record keeps the code that its input hashed (txt_input_event_code).
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(10);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2087-2088', DATE '2087-09-01', DATE '2088-06-30');
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status, arr_weapons)
VALUES ('PEW7ef-2087-2088', 'INPUT.ASCODE fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2087-2088'),
        (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF'), DATE '2087-11-20', DATE '2087-11-22',
        'PLANNED', '{EPEE,FOIL}');

SELECT has_function('fn_event_input_fingerprint', ARRAY['text', 'text'],
  'INPUT.ASCODE.01 the fingerprint takes a second argument, the code that the part event hashes');

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_input_fingerprint('PEW7ef-2087-2088')::TEXT AS today \gset

SELECT is(fn_event_input_fingerprint('PEW7ef-2087-2088', NULL)::TEXT, :'today',
  'INPUT.ASCODE.01 with no code, each part and the whole hash stay as they are');

SELECT is(fn_event_input_fingerprint('PEW7ef-2087-2088')->'parts'->>'event',
  encode(sha256(convert_to(jsonb_build_object(
    'code', 'PEW7ef-2087-2088', 'dt_start', DATE '2087-11-20', 'dt_end', DATE '2087-11-22',
    'season', 'SPWS-2087-2088', 'prior_event', NULL, 'source_overrides', NULL)::TEXT, 'UTF8')), 'hex'),
  'INPUT.ASCODE.01 the part event is the hash of the code, the dates, the season, the prior event and the overrides');

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_input_fingerprint('PEW7ef-2087-2088', 'PEW7efs-2087-2088') AS as_new \gset

SELECT is((:'as_new'::JSONB->'parts') - 'event', (:'today'::JSONB->'parts') - 'event',
  'INPUT.ASCODE.04 the code changes no part except event');

UPDATE tbl_event SET dt_end = DATE '2087-11-23' WHERE txt_code = 'PEW7ef-2087-2088';
SELECT isnt(fn_event_input_fingerprint('PEW7ef-2087-2088', 'PEW7efs-2087-2088')->'parts'->>'event',
  :'as_new'::JSONB->'parts'->>'event',
  'INPUT.ASCODE.03 a different date still gives a different part event, with the same code');
UPDATE tbl_event SET dt_end = DATE '2087-11-22' WHERE txt_code = 'PEW7ef-2087-2088';

-- I132 (Q4 A): the apply on PROD compares the part event too. A later CERT
-- run hashed the new code, and PROD holds the old code. The replay gives the
-- apply the code that the run hashed as the key as_code of p_expected_inputs.
SELECT set_config('input_ascode.plan', jsonb_build_object('event_code', 'PEW7ef-2087-2088', 'ops', jsonb_build_array(
         jsonb_build_object('op', 'set_event_weapons',
                            'id_event', (SELECT id_event FROM tbl_event WHERE txt_code = 'PEW7ef-2087-2088'),
                            'old_code', 'PEW7ef-2087-2088', 'new_code', 'PEW7efs-2087-2088',
                            'weapons', jsonb_build_array('EPEE', 'FOIL', 'SABRE'))))::TEXT, TRUE),
       set_config('input_ascode.inputs', (:'as_new'::JSONB->'parts')::TEXT, TRUE);

SELECT throws_like(
  format($$SELECT fn_promote_event_apply('PEW7ef-2087-2088', %L::JSONB, NULL, %L::JSONB, NULL, 'IN_PROGRESS', TRUE)$$,
         current_setting('input_ascode.plan'), current_setting('input_ascode.inputs')),
  'PROMOTE_INPUT_CHANGED: event%',
  'INPUT.ASCODE.06 without as_code, the apply of the renamed event stops on the part event');
SELECT throws_like(
  format($$SELECT fn_promote_event_apply('PEW7ef-2087-2088', %L::JSONB, NULL, %L::JSONB, NULL, 'IN_PROGRESS', TRUE)$$,
         current_setting('input_ascode.plan'),
         (current_setting('input_ascode.inputs')::JSONB || jsonb_build_object('as_code', 'PEW7efs-2087-2088'))::TEXT),
  'PROMOTE_DRY_RUN_OK %',
  'INPUT.ASCODE.06 with as_code, the apply hashes the event as that code and its dry run ends');

UPDATE tbl_event SET txt_code = 'PEW7efs-2087-2088', arr_weapons = '{EPEE,FOIL,SABRE}'
 WHERE txt_code = 'PEW7ef-2087-2088';
SELECT is(fn_event_input_fingerprint('PEW7efs-2087-2088')->'parts'->>'event', :'as_new'::JSONB->'parts'->>'event',
  'INPUT.ASCODE.02 the old event hashed as the new code equals the event after the rename');
SELECT is(fn_event_input_fingerprint('PEW7efs-2087-2088')->>'fingerprint', :'as_new'::JSONB->>'fingerprint',
  'INPUT.ASCODE.02 and so does the whole hash');

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_ingest_run_open('PEW7efs-2087-2088', 'local', repeat('a', 40), 2088,
                          'https://example.invalid/input-ascode') AS run \gset
SELECT is((SELECT txt_input_event_code FROM tbl_ingest_run WHERE id_ingest_run = :run),
  'PEW7efs-2087-2088',
  'INPUT.ASCODE.05 the run record keeps the code that its input hashed');

SELECT * FROM finish();
ROLLBACK;
