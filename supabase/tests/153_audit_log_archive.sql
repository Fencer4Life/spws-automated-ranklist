-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — AUDSZ: old audit rows move to files, and the protected rows stay
-- =============================================================================
-- Verifies migrations 20261209000001_audit_log_archive.sql and
-- 20261209000002_audit_log_archive_id_ranges.sql. Plan
-- doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
-- signed by the user in chat on 8 Dec 2026. Release 2: D5 option C, D6.
--
-- fn_audit_archive_movable  the protected list of D5, and the age limit
-- fn_audit_archive_bounds   the first and the last id_log of the table
-- fn_audit_archive_plan     the rows and bytes of each month that can move, in one id range
-- fn_audit_archive_page     each movable row of one month and one id range as one text line
-- fn_audit_archive_delete   deletes a month of one id range only for the same count and MD5
--
-- Each call reads one id range of at most 1,000 ids, through the primary key.
-- On CERT one call over the whole table took 16 s, and the API stops a
-- statement at 8 s (8 Dec 2026, run 48061336923). PostgREST gives at most
-- 1,000 rows in one answer, so a range never holds more rows than that.
--
-- The fixture rows are invented and dated in 2001, so the rows of the LOCAL
-- seed are in no month that this file reads. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(18);

-- pgt-ignore-start typecheck: the functions and temp tables come from the migration and this file
CREATE TEMP TABLE t153 (
  label    TEXT PRIMARY KEY,
  id_log   INT,
  movable  BOOLEAN          -- the expected answer for p_before = 2001-02-01
) ON COMMIT DROP;

CREATE TEMP TABLE t153_rows ON COMMIT DROP AS
SELECT * FROM (VALUES
  -- label, table, action, old, new, admin, created, expected
  ('event no change, old',        'tbl_event', 'UPDATE', '{"id_event": 1, "ts_updated": "2001-01-01"}'::JSONB, '{"id_event": 1, "ts_updated": "2001-01-02"}'::JSONB, NULL, '2001-01-10'::TIMESTAMPTZ, TRUE),
  ('event no change, recent',     'tbl_event', 'UPDATE', '{"id_event": 1, "txt_code": "X"}', '{"id_event": 1, "txt_code": "X"}', NULL, '2001-02-10', TRUE),
  ('event real change',           'tbl_event', 'UPDATE', '{"id_event": 1, "txt_location": "A"}', '{"id_event": 1, "txt_location": "B"}', NULL, '2001-01-10', FALSE),
  ('event delete',                'tbl_event', 'DELETE', '{"id_event": 2}', NULL, NULL, '2001-01-10', FALSE),
  ('admin change',                'tbl_tournament', 'UPDATE', '{"enum_import_status": "IMPORTED"}', '{"enum_import_status": "SCORED"}', '00000000-0000-0000-0000-000000000a53', '2001-01-10', FALSE),
  ('fencer change',               'tbl_fencer', 'UPDATE', '{"id_fencer": 1, "int_birth_year": 1970}', '{"id_fencer": 1, "int_birth_year": 1971}', NULL, '2001-01-10', FALSE),
  ('fencer no change',            'tbl_fencer', 'UPDATE', '{"id_fencer": 1}', '{"id_fencer": 1}', NULL, '2001-01-10', FALSE),
  ('season change',               'tbl_season', 'UPDATE', '{"id_season": 1, "bool_active": true}', '{"id_season": 1, "bool_active": false}', NULL, '2001-01-10', FALSE),
  ('special action',              'tbl_fencer', 'ALIGN_TO_PROD', '{"1": 2}', '{"moved": 1}', NULL, '2001-01-10', FALSE),
  ('draft commit',                'tbl_tournament', 'DRAFT_COMMIT', NULL, '{"x": 1}', NULL, '2001-01-10', FALSE),
  ('tournament delete',           'tbl_tournament', 'DELETE', '{"id_tournament": 3}', NULL, NULL, '2001-01-10', FALSE),
  ('tournament status, old',      'tbl_tournament', 'UPDATE', '{"id_tournament": 3, "enum_import_status": "IMPORTED", "ts_updated": "a"}', '{"id_tournament": 3, "enum_import_status": "SCORED", "ts_updated": "b"}', NULL, '2001-01-10', TRUE),
  ('tournament status, recent',   'tbl_tournament', 'UPDATE', '{"id_tournament": 3, "enum_import_status": "IMPORTED"}', '{"id_tournament": 3, "enum_import_status": "SCORED"}', NULL, '2001-02-10', FALSE),
  ('tournament other change',     'tbl_tournament', 'UPDATE', '{"id_tournament": 3, "url_results": "a"}', '{"id_tournament": 3, "url_results": "b"}', NULL, '2001-01-10', FALSE),
  ('result delete, old',          'tbl_result', 'DELETE', '{"id_result": 4, "id_fencer": 9}', NULL, NULL, '2001-01-10', TRUE),
  ('result delete, recent',       'tbl_result', 'DELETE', '{"id_result": 5, "id_fencer": 9}', NULL, NULL, '2001-02-10', FALSE),
  ('result first score, old',     'tbl_result', 'UPDATE', '{"id_result": 6, "num_final_score": null, "ts_points_calc": null}', '{"id_result": 6, "num_final_score": 12.5, "ts_points_calc": "x"}', NULL, '2001-01-10', TRUE),
  ('result first score, short',   'tbl_result', 'UPDATE', '{"id_result": 7, "num_place_pts": null}', '{"id_result": 7, "num_place_pts": 3, "num_final_score": 3}', NULL, '2001-01-10', TRUE),
  ('result score changed',        'tbl_result', 'UPDATE', '{"id_result": 8, "num_final_score": 10}', '{"id_result": 8, "num_final_score": 11}', NULL, '2001-01-10', FALSE),
  ('result new fencer, old',      'tbl_result', 'UPDATE', '{"id_result": 9, "id_fencer": 1}', '{"id_result": 9, "id_fencer": 2}', NULL, '2001-01-10', TRUE),
  ('result stamp only, recent',   'tbl_result', 'UPDATE', '{"id_result": 9, "id_scoring_revision": 1, "ts_points_calc": "a"}', '{"id_result": 9, "id_scoring_revision": 2, "ts_points_calc": "b"}', NULL, '2001-02-10', TRUE),
  ('at the limit, older',         'tbl_result', 'DELETE', '{"id_result": 10}', NULL, NULL, '2001-01-31 23:59:59+00', TRUE),
  ('at the limit, equal',         'tbl_result', 'DELETE', '{"id_result": 11}', NULL, NULL, '2001-02-01 00:00:00+00', FALSE)
) AS v(label, tbl, act, old_v, new_v, admin, created, movable);

WITH ins AS (
  INSERT INTO tbl_audit_log (txt_table_name, id_row, txt_action, jsonb_old_values,
                             jsonb_new_values, txt_admin_user, ts_created)
  SELECT tbl, 0, act, old_v, new_v, admin, created FROM t153_rows ORDER BY label
  RETURNING id_log, txt_table_name, txt_action, jsonb_old_values, ts_created
)
INSERT INTO t153 (label, id_log, movable)
SELECT r.label, i.id_log, r.movable
  FROM ins i
  JOIN t153_rows r ON r.tbl = i.txt_table_name AND r.act = i.txt_action
                  AND r.old_v IS NOT DISTINCT FROM i.jsonb_old_values AND r.created = i.ts_created;

CREATE TEMP TABLE t153_range ON COMMIT DROP AS
SELECT min(id_log)::BIGINT AS lo, max(id_log)::BIGINT AS hi FROM t153;

-- AUDSZ.17a — the fixture holds one row for each label
SELECT is((SELECT count(*)::INT FROM t153), (SELECT count(*)::INT FROM t153_rows),
  'AUDSZ.17a each fixture row is in the audit log');

-- AUDSZ.17b — the protected list and the age limit, row by row
SELECT set_eq(
  $$SELECT t.label, fn_audit_archive_movable(a, '2001-02-01'::TIMESTAMPTZ)
      FROM t153 t JOIN tbl_audit_log a USING (id_log)$$,
  $$SELECT label, movable FROM t153$$,
  'AUDSZ.17b each row moves or stays as D5 says');

-- AUDSZ.17c — a row of a signed-in admin never moves, also with no change
UPDATE tbl_audit_log SET txt_admin_user = '00000000-0000-0000-0000-000000000a53'
 WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'event no change, old');
SELECT is(
  fn_audit_archive_movable((SELECT a FROM tbl_audit_log a
                             WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'event no change, old')),
                           '2001-02-01'::TIMESTAMPTZ),
  FALSE,
  'AUDSZ.17c a row of a signed-in admin stays');
UPDATE tbl_audit_log SET txt_admin_user = NULL
 WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'event no change, old');

-- ----- the plan: what can move, by month; it changes nothing --------------------
CREATE TEMP TABLE t153_count ON COMMIT DROP AS SELECT count(*) AS n FROM tbl_audit_log;
CREATE TEMP TABLE t153_plan ON COMMIT DROP AS
SELECT * FROM fn_audit_archive_plan('2001-02-01'::TIMESTAMPTZ,
                                    (SELECT lo FROM t153_range), (SELECT hi FROM t153_range))
 WHERE month IN ('2001-01-01', '2001-02-01');

-- AUDSZ.18a
SELECT set_eq(
  $$SELECT month::TEXT, n_rows FROM t153_plan$$,
  $$SELECT date_trunc('month', a.ts_created)::DATE::TEXT, count(*)
      FROM t153 t JOIN tbl_audit_log a USING (id_log)
     WHERE t.movable GROUP BY 1$$,
  'AUDSZ.18a the plan counts the movable rows of each month');
-- AUDSZ.18b
SELECT is((SELECT n FROM t153_count), (SELECT count(*) FROM tbl_audit_log),
  'AUDSZ.18b the plan deletes nothing');
-- AUDSZ.18c
SELECT ok((SELECT bool_and(n_bytes > 0 AND min_id <= max_id) FROM t153_plan),
  'AUDSZ.18c the plan gives the bytes and the id range of each month');

-- ----- the page: one text line for each movable row ------------------------------
CREATE TEMP TABLE t153_page ON COMMIT DROP AS
SELECT * FROM fn_audit_archive_page('2001-01-01', '2001-02-01'::TIMESTAMPTZ,
                                    (SELECT lo FROM t153_range), (SELECT hi FROM t153_range));

-- AUDSZ.19a
SELECT set_eq(
  $$SELECT id_log FROM t153_page$$,
  $$SELECT t.id_log FROM t153 t JOIN tbl_audit_log a USING (id_log)
     WHERE t.movable AND a.ts_created < '2001-02-01'$$,
  'AUDSZ.19a the page of January holds each movable row of January, and no other');
-- AUDSZ.19b
SELECT is(
  (SELECT line::JSONB FROM t153_page
    WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'result first score, old')),
  (SELECT to_jsonb(a) FROM tbl_audit_log a
    WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'result first score, old')),
  'AUDSZ.19b a line is the full audit row as JSON');
-- AUDSZ.19c — two id ranges side by side give the rows of one range
SELECT is(
  (SELECT array_agg(id_log ORDER BY id_log) FROM
     (SELECT id_log FROM fn_audit_archive_page('2001-01-01', '2001-02-01'::TIMESTAMPTZ,
        (SELECT lo FROM t153_range), (SELECT lo + 9 FROM t153_range))
      UNION ALL
      SELECT id_log FROM fn_audit_archive_page('2001-01-01', '2001-02-01'::TIMESTAMPTZ,
        (SELECT lo + 10 FROM t153_range), (SELECT hi FROM t153_range))) p),
  (SELECT array_agg(id_log ORDER BY id_log) FROM t153_page),
  'AUDSZ.19c two id ranges give the same rows as one range');

-- ----- the delete: only for the same count and MD5 -------------------------------
CREATE TEMP TABLE t153_file ON COMMIT DROP AS
SELECT count(*) AS n_rows, md5(string_agg(line, E'\n' ORDER BY id_log)) AS md5 FROM t153_page;

-- AUDSZ.20a
SELECT throws_like(
  format($$SELECT fn_audit_archive_delete('2001-01-01', '2001-02-01'::TIMESTAMPTZ, %s, %s, %s, 'not-the-hash')$$,
         (SELECT lo FROM t153_range), (SELECT hi FROM t153_range), (SELECT n_rows FROM t153_file)),
  '%AUDIT_ARCHIVE_MISMATCH%',
  'AUDSZ.20a a wrong hash deletes nothing and raises');
-- AUDSZ.20b
SELECT throws_like(
  format($$SELECT fn_audit_archive_delete('2001-01-01', '2001-02-01'::TIMESTAMPTZ, %s, %s, %s, %L)$$,
         (SELECT lo FROM t153_range), (SELECT hi FROM t153_range), (SELECT n_rows FROM t153_file) + 1,
         (SELECT md5 FROM t153_file)),
  '%AUDIT_ARCHIVE_MISMATCH%',
  'AUDSZ.20b a wrong row count deletes nothing and raises');

-- AUDSZ.20c — a row that changed after the export stops the delete
UPDATE tbl_audit_log SET jsonb_old_values = jsonb_old_values || '{"id_fencer": 99}'
 WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'result new fencer, old');
SELECT throws_like(
  format($$SELECT fn_audit_archive_delete('2001-01-01', '2001-02-01'::TIMESTAMPTZ, %s, %s, %s, %L)$$,
         (SELECT lo FROM t153_range), (SELECT hi FROM t153_range), (SELECT n_rows FROM t153_file),
         (SELECT md5 FROM t153_file)),
  '%AUDIT_ARCHIVE_MISMATCH%',
  'AUDSZ.20c a row that changed after the export stops the delete');
UPDATE tbl_audit_log SET jsonb_old_values = jsonb_old_values - 'id_fencer' || '{"id_fencer": 1}'
 WHERE id_log = (SELECT id_log FROM t153 WHERE label = 'result new fencer, old');

-- AUDSZ.20d — the same count and hash delete exactly the rows of the file
SELECT is(
  fn_audit_archive_delete('2001-01-01', '2001-02-01'::TIMESTAMPTZ,
                          (SELECT lo FROM t153_range), (SELECT hi FROM t153_range),
                          (SELECT n_rows FROM t153_file), (SELECT md5 FROM t153_file)),
  (SELECT n_rows FROM t153_file),
  'AUDSZ.20d the same count and hash delete the rows of the file');
-- AUDSZ.20e
SELECT set_eq(
  $$SELECT label FROM t153 WHERE id_log IN (SELECT id_log FROM tbl_audit_log)$$,
  $$SELECT label FROM t153 WHERE NOT movable OR label IN ('event no change, recent', 'result stamp only, recent')$$,
  'AUDSZ.20e each protected row and each row of February stays');

-- ----- only the service role runs these functions --------------------------------
-- AUDSZ.20f
SELECT is(
  (SELECT count(*)::INT FROM pg_proc p
    WHERE p.proname IN ('fn_audit_archive_movable', 'fn_audit_archive_bounds', 'fn_audit_archive_plan',
                        'fn_audit_archive_page', 'fn_audit_archive_delete')
      AND (has_function_privilege('anon', p.oid, 'EXECUTE')
           OR has_function_privilege('authenticated', p.oid, 'EXECUTE'))),
  0,
  'AUDSZ.20f anon and authenticated cannot run the archive functions');
-- AUDSZ.20g
SELECT is(
  (SELECT count(*)::INT FROM pg_proc p
    WHERE p.proname IN ('fn_audit_archive_bounds', 'fn_audit_archive_plan',
                        'fn_audit_archive_page', 'fn_audit_archive_delete')
      AND has_function_privilege('service_role', p.oid, 'EXECUTE')),
  4,
  'AUDSZ.20g the service role runs the bounds, the plan, the page and the delete');

-- ----- each call reads one short id range -----------------------------------------
-- AUDSZ.20h — a range wider than 1,000 ids raises, so no call reads the whole
-- table and no answer is cut at the 1,000 rows of PostgREST
SELECT throws_like(
  $$SELECT * FROM fn_audit_archive_page('2001-01-01', '2001-02-01'::TIMESTAMPTZ, 1, 1001)$$,
  '%AUDIT_ARCHIVE_RANGE%',
  'AUDSZ.20h a range wider than 1,000 ids raises');
-- AUDSZ.20i — the bounds are the first and the last id_log of the table
SELECT is(
  (SELECT ROW(min_id, max_id)::TEXT FROM fn_audit_archive_bounds()),
  (SELECT ROW(min(id_log)::BIGINT, max(id_log)::BIGINT)::TEXT FROM tbl_audit_log),
  'AUDSZ.20i the bounds are the first and the last id_log');
-- pgt-ignore-end typecheck

SELECT * FROM finish();
ROLLBACK;
