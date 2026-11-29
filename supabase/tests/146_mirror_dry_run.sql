-- =============================================================================
-- MIRROR.DRY — the dry run of the event mirror is a real dry apply
-- (plan renamed-event-gate-mirror-dry-run-and-report-2026-11-29, Q2 A; I130)
-- =============================================================================
-- promote.py --mode calendar --dry-run returned before it counted and printed
-- 0 created, 0 updated and 0 deleted. Only the database knows which rows the
-- mirror writes: it writes an event only where a field differs (ADR-118, F2).
-- fn_mirror_events_to_prod now takes p_dry_run (default FALSE). It returns
-- its counts and each changed event (its ID, its code before and after, the
-- names of the changed fields). With p_dry_run TRUE it does each write, then
-- raises MIRROR_DRY_RUN_OK <result>, and each write rolls back. The way of
-- fn_promote_event_apply (PROMOTE_DRY_RUN_OK). Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(9);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2088-2089', DATE '2088-09-01', DATE '2089-06-30');
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status, arr_weapons)
SELECT v.c, 'MIRROR.DRY fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2088-2089'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF'), DATE '2088-11-20', DATE '2088-11-22',
       'PLANNED', '{EPEE,FOIL}'
  FROM (VALUES ('PEW8ef-2088-2089'), ('PEW9ef-2088-2089')) v(c);

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT (SELECT id_event FROM tbl_event WHERE txt_code = 'PEW8ef-2088-2089') AS ev,
       (SELECT id_event FROM tbl_event WHERE txt_code = 'PEW9ef-2088-2089') AS ev2,
       (SELECT count(*) FROM tbl_audit_log WHERE txt_table_name = 'tbl_event') AS audits \gset

-- The payload: a rename with a new weapon and a CERT time after each PROD edit,
-- one event with nothing to change, and one new event.
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT jsonb_build_array(
         jsonb_build_object('id_event', :ev::INT, 'txt_code', 'PEW8efs-2088-2089',
                            'arr_weapons', jsonb_build_array('EPEE', 'FOIL', 'SABRE'),
                            'ts_details_set', '2999-01-01T00:00:00Z'),
         jsonb_build_object('id_event', :ev2::INT, 'txt_code', 'PEW9ef-2088-2089'))::TEXT AS updates,
       jsonb_build_array(jsonb_build_object(
         'txt_code', 'PEW10ef-2088-2089', 'txt_name', 'MIRROR.DRY new',
         'id_season', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2088-2089'),
         'id_organizer', (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF'),
         'dt_start', '2088-12-01', 'dt_end', '2088-12-02'))::TEXT AS creates \gset

SELECT has_function('fn_mirror_events_to_prod', ARRAY['jsonb', 'jsonb', 'jsonb', 'boolean'],
  'MIRROR.DRY.01 the mirror takes p_dry_run');

SELECT set_config('mirror_dry.creates', :'creates', TRUE), set_config('mirror_dry.updates', :'updates', TRUE);

SELECT throws_like(
  format($$SELECT fn_mirror_events_to_prod(%L::JSONB, %L::JSONB, '[]'::JSONB, TRUE)$$,
         current_setting('mirror_dry.creates'), current_setting('mirror_dry.updates')),
  'MIRROR_DRY_RUN_OK %',
  'MIRROR.DRY.01 a dry run raises MIRROR_DRY_RUN_OK with its result');

SELECT is((SELECT array_agg(txt_code ORDER BY txt_code) FROM tbl_event
            WHERE id_season = (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2088-2089')),
  ARRAY['PEW8ef-2088-2089', 'PEW9ef-2088-2089'],
  'MIRROR.DRY.01 a dry run writes no event row');
SELECT is((SELECT count(*) FROM tbl_audit_log WHERE txt_table_name = 'tbl_event'), :'audits'::BIGINT,
  'MIRROR.DRY.01 and no audit row');

-- The result of the dry run, read from its message.
DO $dry$
BEGIN
  PERFORM fn_mirror_events_to_prod(current_setting('mirror_dry.creates')::JSONB,
                                   current_setting('mirror_dry.updates')::JSONB, '[]'::JSONB, TRUE);
EXCEPTION WHEN OTHERS THEN
  PERFORM set_config('mirror_dry.result', substr(SQLERRM, length('MIRROR_DRY_RUN_OK ') + 1), TRUE);
END
$dry$;

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT current_setting('mirror_dry.result') AS dry \gset

SELECT is((:'dry'::JSONB) - 'changed', '{"created": 1, "updated": 1, "deleted": 0, "delete_skipped": []}'::JSONB,
  'MIRROR.DRY.02 the dry run counts the new event and the one event that changes');

SELECT is(:'dry'::JSONB->'changed',
  jsonb_build_array(jsonb_build_object('id_event', :ev::INT, 'code_before', 'PEW8ef-2088-2089',
                                       'code_after', 'PEW8efs-2088-2089',
                                       'fields', jsonb_build_array('arr_weapons', 'txt_code'))),
  'MIRROR.DRY.03 the changed event names its old code, its new code and each changed field');

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_mirror_events_to_prod(:'creates'::JSONB, :'updates'::JSONB, '[]'::JSONB) AS real \gset

SELECT is(:'real'::JSONB, :'dry'::JSONB,
  'MIRROR.DRY.02 the real run on the same data returns the result of the dry run');
SELECT is((SELECT txt_code FROM tbl_event WHERE id_event = :ev), 'PEW8efs-2088-2089',
  'MIRROR.DRY.03 and the real run writes the rename');

SELECT is(fn_mirror_events_to_prod('[]'::JSONB, '[]'::JSONB, '[]'::JSONB),
  '{"created": 0, "updated": 0, "deleted": 0, "delete_skipped": [], "changed": []}'::JSONB,
  'MIRROR.DRY.04 a call with three arguments writes as before');

SELECT * FROM finish();
ROLLBACK;
