-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- LKEY.01–10 — the letter key of an event opens the Parts page (FR-205, ADR-133)
-- =============================================================================
-- tbl_event_letter_token holds one live key per event (replaced, never deleted).
-- fn_issue_event_letter_token is the administrator's: it makes or replaces the
-- key. fn_event_letter_key_ok is what the Parts page asks: TRUE only for the
-- live key of this event. It gives no other data.
--
-- Plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3.
-- Each event here is invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(24);

DO $setup$
DECLARE
  v_season INT;
  v_org    INT;
BEGIN
  v_season := fn_create_season('LKEY171', '2098-09-01', '2099-06-30');
  INSERT INTO tbl_organizer (txt_code, txt_name)
    VALUES ('LKEY171ORG', 'Letter key test organizer 171') RETURNING id_organizer INTO v_org;
  -- Our registration is off on each event: the letter key does not need it.
  PERFORM fn_create_event('LKEY171A', 'Letter key 171 event A', v_season, v_org, NULL, '2099-02-15', '2099-02-16');
  PERFORM fn_create_event('LKEY171B', 'Letter key 171 event B', v_season, v_org, NULL, '2099-03-15', '2099-03-16');
  PERFORM fn_create_event('LKEY171C', 'Letter key 171 event C', v_season, v_org, NULL, '2099-04-15', '2099-04-16');
END $setup$;

-- The keys go from one role to the next in settings of this transaction.

-- ---------------------------------------------------------------------------
-- LKEY.01 · the key table
-- ---------------------------------------------------------------------------
SELECT columns_are('public', 'tbl_event_letter_token',
  ARRAY['uuid_token', 'id_event', 'ts_created', 'ts_revoked'],
  'LKEY.01 the key table has exactly its four columns');
SELECT ok((SELECT relrowsecurity FROM pg_class WHERE oid = 'public.tbl_event_letter_token'::regclass),
  'LKEY.01 row security is on');

-- ---------------------------------------------------------------------------
-- LKEY.02 · a visitor cannot read the table · LKEY.03 · nor make a key
-- ---------------------------------------------------------------------------
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
SELECT throws_ok($$SELECT * FROM tbl_event_letter_token$$, '42501', NULL,
  'LKEY.02 a visitor cannot read the key table');
SELECT throws_ok(
  $$SELECT fn_issue_event_letter_token((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'))$$,
  '42501', NULL, 'LKEY.03 a visitor cannot make a key');
RESET ROLE;

-- ---------------------------------------------------------------------------
-- LKEY.04 · an administrator makes a key, also with our registration off
-- ---------------------------------------------------------------------------
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000171"}', TRUE);
SELECT lives_ok($$SELECT * FROM tbl_event_letter_token$$,
  'LKEY.04 a signed-in administrator can read the table');
SELECT throws_ok($$INSERT INTO tbl_event_letter_token (id_event) SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'$$,
  '42501', NULL, 'LKEY.04 and cannot insert directly');
SELECT throws_ok($$UPDATE tbl_event_letter_token SET ts_revoked = now()$$,
  '42501', NULL, 'LKEY.04 nor update');
SELECT throws_ok($$DELETE FROM tbl_event_letter_token$$,
  '42501', NULL, 'LKEY.04 nor delete');
SELECT set_config('lkey171.a1', fn_issue_event_letter_token((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'))::TEXT, TRUE) IS NOT NULL AS made_a1;
SELECT set_config('lkey171.b1', fn_issue_event_letter_token((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171B'))::TEXT, TRUE) IS NOT NULL AS made_b1;
SELECT isnt(current_setting('lkey171.a1')::UUID, NULL,
  'LKEY.04 the function gives the key of an event with our registration off');
SELECT is((SELECT count(*)::INT FROM tbl_event_letter_token t JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'LKEY171A' AND t.ts_revoked IS NULL), 1,
  'LKEY.04 the event has one live key');
SELECT throws_ok($$SELECT fn_issue_event_letter_token(-171)$$, 'P0002', NULL,
  'LKEY.04 an unknown event gets no key');

-- ---------------------------------------------------------------------------
-- LKEY.05 · a second key stamps the first
-- ---------------------------------------------------------------------------
SELECT set_config('lkey171.a2', fn_issue_event_letter_token((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'))::TEXT, TRUE) IS NOT NULL AS made_a2;
SELECT isnt(current_setting('lkey171.a2')::UUID,
            current_setting('lkey171.a1')::UUID,
  'LKEY.05 the second key is a different key');
SELECT isnt((SELECT t.ts_revoked FROM tbl_event_letter_token t WHERE t.uuid_token = current_setting('lkey171.a1')::UUID), NULL,
  'LKEY.05 the first key has its stamp and stays in the table');
SELECT is((SELECT count(*)::INT FROM tbl_event_letter_token t JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'LKEY171A' AND t.ts_revoked IS NULL), 1,
  'LKEY.05 the event still has one live key');
RESET ROLE;

-- ---------------------------------------------------------------------------
-- LKEY.06–09 · the check, as a visitor
-- ---------------------------------------------------------------------------
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
SELECT is(fn_event_letter_key_ok((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'),
                                 current_setting('lkey171.a2')::UUID), TRUE,
  'LKEY.06 the live key of the event gives TRUE, and LKEY.09 a visitor can run the check');
SELECT is(fn_event_letter_key_ok((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'),
                                 current_setting('lkey171.a1')::UUID), FALSE,
  'LKEY.07 a replaced key gives FALSE');
SELECT is(fn_event_letter_key_ok((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'),
                                 current_setting('lkey171.b1')::UUID), FALSE,
  'LKEY.08 the key of a different event gives FALSE');
SELECT is(fn_event_letter_key_ok((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171A'), NULL), FALSE,
  'LKEY.08 no key gives FALSE');
SELECT is(fn_event_letter_key_ok((SELECT id_event FROM tbl_event WHERE txt_code = 'LKEY171C'),
                                 '00000000-0000-4000-8000-000000000171'::UUID), FALSE,
  'LKEY.08 an event with no key gives FALSE');
SELECT is(fn_event_letter_key_ok(NULL, current_setting('lkey171.a2')::UUID), FALSE,
  'LKEY.08 no event gives FALSE');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

SELECT is((SELECT provolatile FROM pg_proc WHERE proname = 'fn_event_letter_key_ok'), 's',
  'LKEY.09 the check is STABLE: it writes nothing');
SELECT is((SELECT pg_get_function_result(oid) FROM pg_proc WHERE proname = 'fn_event_letter_key_ok'), 'boolean',
  'LKEY.09 the check gives only a Boolean');
SELECT ok(NOT has_function_privilege('anon', 'fn_issue_event_letter_token(integer)', 'EXECUTE'),
  'LKEY.03 the visitor role has no right to run the function that makes a key');

-- ---------------------------------------------------------------------------
-- LKEY.10 · a deleted event has no key
-- ---------------------------------------------------------------------------
DELETE FROM tbl_event WHERE txt_code = 'LKEY171B';
SELECT is((SELECT count(*)::INT FROM tbl_event_letter_token t WHERE t.uuid_token = current_setting('lkey171.b1')::UUID), 0,
  'LKEY.10 the keys of a deleted event go with it');

SELECT * FROM finish();
ROLLBACK;
