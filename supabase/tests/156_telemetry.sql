-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- pgTAP — TELEM.01–26: the telemetry tables, the write function and the limits
-- =============================================================================
-- Verifies migration 20261210000002_telemetry.sql. ADR-126 (signed 2026-12-08),
-- plan doc/plans/telemetry-implementation-plan-2026-12-08.html rev 4, release 1,
-- decisions R0 A (views by hour, element uses by day, 62 days) and F1 A (the
-- place of a form is a column).
--
-- tbl_telemetry_name    one number for each form, place and UI element name
-- tbl_telemetry_view    the views of a form: day, hour, form, place, device
-- tbl_telemetry_count   the uses of a UI element: day, name, place, action, device
-- fn_telemetry_record   the one function that a visitor (anon) calls
-- fn_telemetry_size     the real size of the three tables and the limit
-- fn_telemetry_report   the counts of a period (a signed-in admin)
-- fn_telemetry_archive_days / _delete   the monthly move of old days to files
--
-- The names in this file are invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(34);

-- pgt-ignore-start typecheck: the functions and temp tables come from the migration and this file
-- The tests count rows. A LOCAL database can hold real counts of today, for example
-- after frontend/scripts/telemetry/local-proof.mjs. The file starts from empty
-- tables inside its transaction, and the ROLLBACK at the end gives the rows back.
DELETE FROM tbl_telemetry_view;
DELETE FROM tbl_telemetry_count;
DELETE FROM tbl_telemetry_name;

-- A request body as the Telemetry module sends it (release 3).
CREATE TEMP TABLE tm_req (k TEXT PRIMARY KEY, body JSONB) ON COMMIT DROP;
INSERT INTO tm_req VALUES
  ('view',     '{"form":"zz-form","place":"page","device":"desktop","views":1}'),
  ('view-ph',  '{"form":"zz-form","place":"page","device":"phone","views":1}'),
  ('view-emb', '{"form":"zz-form","place":"embed","device":"desktop","views":1}'),
  ('noact',    '{"form":"zz-form","place":"page","device":"desktop","views":1,"noaction":1}'),
  ('speed',    '{"form":"zz-form","place":"page","device":"desktop","speed":{"lcp":"good","inp":"poor","cls":"mid"}}'),
  ('use',      '{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"filter-weapon","a":"use","c":1}]}'),
  ('request',  '{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"load-ranking","a":"request","c":1,"ms":120,"b":2048}]}'),
  ('bad-name', '{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"Jan Kowalski","a":"use","c":1}]}'),
  ('bad-form', '{"form":"ZZ Form","place":"page","device":"desktop","views":1}'),
  ('bad-act',  '{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"filter-weapon","a":"typed","c":1}]}'),
  ('bad-dev',  '{"form":"zz-form","place":"page","device":"tablet","views":1}'),
  ('bad-cnt',  '{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"filter-weapon","a":"use","c":100000}]}');

CREATE TEMP VIEW tm_now AS
  SELECT (now() AT TIME ZONE 'Europe/Warsaw')::DATE AS d,
         extract(hour FROM now() AT TIME ZONE 'Europe/Warsaw')::INT AS h;
GRANT SELECT ON tm_req, tm_now TO anon, authenticated;

-- TELEM.01
SELECT ok(
  to_regclass('public.tbl_telemetry_name') IS NOT NULL
  AND to_regclass('public.tbl_telemetry_view') IS NOT NULL
  AND to_regclass('public.tbl_telemetry_count') IS NOT NULL,
  'TELEM.01 the three telemetry tables exist');

-- TELEM.02 — the limits of section 1 are columns of the ADR-125 row
SELECT results_eq(
  $$SELECT int_limit_telemetry_kb, int_telemetry_keep_days FROM tbl_audit_archive_config$$,
  $$VALUES (10000, 62)$$,
  'TELEM.02 the configuration row holds the limit of 10 MB and the window of 62 days');

-- TELEM.03 — no audit trigger: a count must not become an audit row (measure 2)
SELECT ok(
  NOT EXISTS (SELECT 1 FROM pg_trigger t
               WHERE t.tgrelid IN ('tbl_telemetry_name'::regclass, 'tbl_telemetry_view'::regclass,
                                   'tbl_telemetry_count'::regclass)
                 AND NOT t.tgisinternal),
  'TELEM.03 none of the three telemetry tables has a trigger');

-- TELEM.04 — a visitor reads no count
SELECT ok(
  NOT has_table_privilege('anon', 'tbl_telemetry_view', 'SELECT')
  AND NOT has_table_privilege('anon', 'tbl_telemetry_count', 'SELECT')
  AND NOT has_table_privilege('anon', 'tbl_telemetry_name', 'SELECT')
  AND NOT has_table_privilege('anon', 'tbl_telemetry_count', 'INSERT'),
  'TELEM.04 a visitor has no privilege on the telemetry tables');

-- TELEM.05 — a visitor calls the write function and nothing else
SELECT ok(
  has_function_privilege('anon', 'fn_telemetry_record(JSONB)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_telemetry_report(DATE, DATE)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_telemetry_size()', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_telemetry_archive_days(DATE)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_telemetry_archive_delete(DATE, BIGINT, TEXT)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_telemetry_archive_delete(DATE, BIGINT, TEXT)', 'EXECUTE'),
  'TELEM.05 a visitor calls only fn_telemetry_record');

-- From here a visitor sends the requests, as the browser does.
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);

-- TELEM.06 — one view makes one row of this day and hour of Warsaw
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'view'));
RESET ROLE;
SELECT results_eq(
  $$SELECT v.dt_day, v.int_hour::INT, v.int_views FROM tbl_telemetry_view v$$,
  $$SELECT d, h, 1 FROM tm_now$$,
  'TELEM.06 one view makes one row with the day and the hour of Warsaw');

-- TELEM.07 — a second view adds to the same row (counts, not events)
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'view'));
RESET ROLE;
SELECT results_eq(
  $$SELECT count(*)::INT, sum(int_views)::INT FROM tbl_telemetry_view$$,
  $$VALUES (1, 2)$$,
  'TELEM.07 a second view adds to the same row');

-- TELEM.08 — a view with no action counts in its own column
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'noact'));
RESET ROLE;
SELECT results_eq(
  $$SELECT int_views, int_views_noaction FROM tbl_telemetry_view$$,
  $$VALUES (3, 1)$$,
  'TELEM.08 a view with no action counts as a view and as a view with no action');

-- TELEM.09 — the speed classes of P1
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'speed'));
RESET ROLE;
SELECT results_eq(
  $$SELECT int_lcp_good, int_inp_poor, int_cls_mid, int_views FROM tbl_telemetry_view$$,
  $$VALUES (1, 1, 1, 3)$$,
  'TELEM.09 the speed classes count in their columns, and add no view');

-- TELEM.10 — the device and the place each make their own row (F1 A)
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'view-ph'));
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'view-emb'));
RESET ROLE;
SELECT is(
  (SELECT count(*)::INT FROM tbl_telemetry_view),
  3,
  'TELEM.10 a phone and a second place each make their own row');

-- TELEM.11 — the place is a name of its own kind
SELECT results_eq(
  $$SELECT txt_kind, txt_name FROM tbl_telemetry_name WHERE txt_kind IN ('form', 'place') ORDER BY 1, 2$$,
  $$VALUES ('form', 'zz-form'), ('place', 'embed'), ('place', 'page')$$,
  'TELEM.11 the form and each place get one number');

-- TELEM.12 — the use of a UI element makes one count row and one name
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'use'));
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'use'));
RESET ROLE;
SELECT results_eq(
  $$SELECT count(*)::INT, sum(c.int_count)::INT,
           (SELECT count(*)::INT FROM tbl_telemetry_name WHERE txt_kind = 'element')
      FROM tbl_telemetry_count c$$,
  $$VALUES (1, 2, 1)$$,
  'TELEM.12 two uses of one element are one count row with the count 2');

-- TELEM.13 — the count row has the day, and no hour (R0 A)
SELECT ok(
  NOT EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'tbl_telemetry_count' AND column_name = 'int_hour')
  AND (SELECT dt_day FROM tbl_telemetry_count LIMIT 1) = (SELECT d FROM tm_now),
  'TELEM.13 a count row has the day and no hour');

-- TELEM.14 — a request adds its time and its size
SET LOCAL ROLE anon;
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'request'));
SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'request'));
RESET ROLE;
SELECT results_eq(
  $$SELECT c.int_count, c.int_ms_sum, c.int_bytes_sum
      FROM tbl_telemetry_count c JOIN tbl_telemetry_name n ON n.id_name = c.id_name
     WHERE n.txt_name = 'load-ranking'$$,
  $$VALUES (2, 240::BIGINT, 4096::BIGINT)$$,
  'TELEM.14 a request adds its milliseconds and its bytes');

-- TELEM.15 to TELEM.19 — the function refuses a request that breaks a rule,
-- and writes nothing of it.
CREATE TEMP TABLE tm_before ON COMMIT DROP AS
  SELECT (SELECT count(*) FROM tbl_telemetry_name) AS n,
         (SELECT sum(int_count) FROM tbl_telemetry_count) AS c;
GRANT SELECT ON tm_before TO anon;
SET LOCAL ROLE anon;

-- TELEM.15
SELECT throws_ok(
  $$SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'bad-name'))$$,
  '22023', NULL,
  'TELEM.15 a name that breaks the pattern is refused (no text that a person typed)');

-- TELEM.16
SELECT throws_ok(
  $$SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'bad-form'))$$,
  '22023', NULL,
  'TELEM.16 a form name that breaks the pattern is refused');

-- TELEM.17
SELECT throws_ok(
  $$SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'bad-act'))$$,
  '22023', NULL,
  'TELEM.17 an action that is not in the list is refused');

-- TELEM.18
SELECT throws_ok(
  $$SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'bad-dev'))$$,
  '22023', NULL,
  'TELEM.18 a device that is not phone or desktop is refused');

-- TELEM.19
SELECT throws_ok(
  $$SELECT fn_telemetry_record((SELECT body FROM tm_req WHERE k = 'bad-cnt'))$$,
  '22023', NULL,
  'TELEM.19 a count above 1,000 for one item is refused');

-- TELEM.20 — item 101 of one request is refused; 100 items are correct
SELECT lives_ok(
  $$SELECT fn_telemetry_record(jsonb_build_object('form', 'zz-form', 'place', 'page', 'device', 'desktop',
      'items', (SELECT jsonb_agg(jsonb_build_object('n', 'filter-weapon', 'a', 'use', 'c', 1))
                  FROM generate_series(1, 100))))$$,
  'TELEM.20a a request with 100 items is written');
SELECT throws_ok(
  $$SELECT fn_telemetry_record(jsonb_build_object('form', 'zz-form', 'place', 'page', 'device', 'desktop',
      'items', (SELECT jsonb_agg(jsonb_build_object('n', 'filter-weapon', 'a', 'use', 'c', 1))
                  FROM generate_series(1, 101))))$$,
  '22023', NULL,
  'TELEM.20b item 101 of one request is refused');
RESET ROLE;

-- TELEM.21 — a refused request wrote nothing
SELECT ok(
  (SELECT count(*) FROM tbl_telemetry_name) = (SELECT n FROM tm_before)
  AND (SELECT sum(int_count) FROM tbl_telemetry_count) = (SELECT c FROM tm_before) + 100,
  'TELEM.21 the refused requests wrote no name and no count');

-- TELEM.22 — name 61 of one form is refused
SET LOCAL ROLE anon;
SELECT fn_telemetry_record(jsonb_build_object('form', 'zz-form', 'place', 'page', 'device', 'desktop',
  'items', (SELECT jsonb_agg(jsonb_build_object('n', 'el-' || g, 'a', 'use', 'c', 1))
              FROM generate_series(1, 58) g)));
SELECT throws_ok(
  $$SELECT fn_telemetry_record('{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"el-61","a":"use","c":1}]}')$$,
  '22023', NULL,
  'TELEM.22 name 61 of one form is refused');

-- TELEM.23 — form 41 is refused
SELECT fn_telemetry_record(jsonb_build_object('form', 'zz-f' || g, 'place', 'page', 'device', 'desktop', 'views', 1))
  FROM generate_series(2, 40) g;
SELECT throws_ok(
  $$SELECT fn_telemetry_record('{"form":"zz-f41","place":"page","device":"desktop","views":1}')$$,
  '22023', NULL,
  'TELEM.23 form 41 is refused');
RESET ROLE;

-- TELEM.24 — the size function reads the real size of the three tables
SELECT results_eq(
  $$SELECT (fn_telemetry_size() ->> 'bytes')::BIGINT, (fn_telemetry_size() ->> 'limit_kb')::INT$$,
  $$SELECT (pg_total_relation_size('tbl_telemetry_name') + pg_total_relation_size('tbl_telemetry_view')
            + pg_total_relation_size('tbl_telemetry_count'))::BIGINT, 10000$$,
  'TELEM.24 the size is the real size of the three tables, indexes included');

-- TELEM.25 — at the limit a new name makes no row, and a count that exists still adds
UPDATE tbl_audit_archive_config SET int_limit_telemetry_kb = 1;
CREATE TEMP TABLE tm_full ON COMMIT DROP AS
  SELECT (SELECT count(*) FROM tbl_telemetry_name) AS n,
         (SELECT count(*) FROM tbl_telemetry_count) AS r,
         (SELECT int_count FROM tbl_telemetry_count c JOIN tbl_telemetry_name m ON m.id_name = c.id_name
           WHERE m.txt_name = 'filter-weapon') AS fw;
GRANT SELECT ON tm_full TO anon;
SET LOCAL ROLE anon;
SELECT fn_telemetry_record('{"form":"zz-form","place":"page","device":"desktop","items":[{"n":"zz-new","a":"use","c":1},{"n":"filter-weapon","a":"use","c":1}]}');
RESET ROLE;
SELECT ok(
  (SELECT count(*) FROM tbl_telemetry_name) = (SELECT n FROM tm_full)
  AND (SELECT count(*) FROM tbl_telemetry_count) = (SELECT r FROM tm_full),
  'TELEM.25a at the limit a new name makes no name row and no count row');
SELECT is(
  (SELECT int_count FROM tbl_telemetry_count c JOIN tbl_telemetry_name m ON m.id_name = c.id_name
    WHERE m.txt_name = 'filter-weapon'),
  (SELECT fw + 1 FROM tm_full),
  'TELEM.25b at the limit a count row that exists still adds');
UPDATE tbl_audit_archive_config SET int_limit_telemetry_kb = 10000;

-- TELEM.26 — the report: a signed-in admin reads a period, a visitor cannot
CREATE TEMP TABLE tm_rows ON COMMIT DROP AS SELECT count(*)::INT AS r FROM tbl_telemetry_count;
GRANT SELECT ON tm_rows TO authenticated;
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000156"}', TRUE);
SELECT ok(
  fn_telemetry_report((SELECT d FROM tm_now), (SELECT d FROM tm_now)) ?& ARRAY['names', 'views', 'counts', 'size']
  AND jsonb_array_length(fn_telemetry_report((SELECT d FROM tm_now), (SELECT d FROM tm_now)) -> 'counts')
      = (SELECT r FROM tm_rows),
  'TELEM.26a a signed-in admin reads the names, the views, the counts and the size of a period');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

-- TELEM.26b–e — the monthly move of the days older than 62 days
INSERT INTO tbl_telemetry_view (dt_day, int_hour, id_form, id_place, int_device, int_views)
SELECT DATE '2026-01-05', 10, f.id_name, p.id_name, 1, 7
  FROM tbl_telemetry_name f, tbl_telemetry_name p
 WHERE f.txt_kind = 'form' AND f.txt_name = 'zz-form' AND p.txt_kind = 'place' AND p.txt_name = 'page';
INSERT INTO tbl_telemetry_count (dt_day, id_name, id_place, int_action, int_device, int_count)
SELECT DATE '2026-01-05', e.id_name, p.id_name, 1, 1, 5
  FROM tbl_telemetry_name e, tbl_telemetry_name p
 WHERE e.txt_name = 'filter-weapon' AND p.txt_kind = 'place' AND p.txt_name = 'page';

SELECT is(
  (SELECT count(*)::INT FROM fn_telemetry_archive_days(DATE '2026-01-05')),
  2,
  'TELEM.26b the move gives one line for each row of an old day');

SELECT throws_ok(
  $$SELECT fn_telemetry_archive_delete(DATE '2026-01-05', 2, 'not-the-md5')$$,
  'P0001', NULL,
  'TELEM.26c the move deletes nothing when the file that it read back is different');

SELECT is(
  fn_telemetry_archive_delete(DATE '2026-01-05', 2,
    (SELECT md5(string_agg(line, E'\n' ORDER BY line)) FROM fn_telemetry_archive_days(DATE '2026-01-05'))),
  2::BIGINT,
  'TELEM.26d the move deletes the rows of the day when the count and the MD5 agree');

SELECT throws_ok(
  $$SELECT * FROM fn_telemetry_archive_days((now() AT TIME ZONE 'Europe/Warsaw')::DATE - 10)$$,
  'P0001', NULL,
  'TELEM.26e a day inside the window of 62 days is not moved');

-- TELEM.27 — guard G7: a slow write never holds a connection
SELECT ok(
  (SELECT 'lock_timeout=2s' = ANY (p.proconfig)
     FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public' AND p.proname = 'fn_telemetry_record'),
  'TELEM.27a fn_telemetry_record waits for a lock for a maximum of 2 seconds');

SELECT ok(
  (SELECT EXISTS (SELECT 1 FROM unnest(r.rolconfig) c
                   WHERE c LIKE 'statement_timeout=%'
                     AND split_part(c, '=', 2)::INTERVAL <= INTERVAL '3 seconds')
     FROM pg_roles r WHERE r.rolname = 'anon'),
  'TELEM.27b the role anon stops each call after 3 seconds or less');

-- pgt-ignore-end typecheck

SELECT * FROM finish();
ROLLBACK;
