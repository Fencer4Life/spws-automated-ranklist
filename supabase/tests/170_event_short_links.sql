-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- SLINK.16 — the switch of the event for short links (FR-200, rev 5)
-- =============================================================================
-- tbl_event.bool_short_links is an administrator's switch, per environment, as
-- bool_show_seed (FR-175, ELRANK.01): the CERT→PROD mirror never writes it.
-- On, the PROD Event form gives the short links and the QR codes; off, the long
-- links as today. The Short pages do not read it (E4 A), so both links always work.
--
-- Plan doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html,
-- rev 5, signed 2026-12-20 (E1–E5 = A). Every event here is invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(10);

DO $setup$
DECLARE
  v_season INT;
  v_org    INT;
BEGIN
  v_season := fn_create_season('SLINK170', '2098-09-01', '2099-06-30');
  INSERT INTO tbl_organizer (txt_code, txt_name)
    VALUES ('SLINK170ORG', 'Short link test organiser 170') RETURNING id_organizer INTO v_org;
  PERFORM fn_create_event('SLINK170EV', 'Short link 170 event', v_season, v_org, NULL, '2099-01-15', '2099-01-16');
  PERFORM fn_create_event('SLINK170EV2', 'Short link 170 second event', v_season, v_org, NULL, '2099-02-15', '2099-02-16');
  -- Our registration needs a payment account (fn_assert_registration_has_account).
  UPDATE tbl_event SET txt_payee = 'SLINK 170 PAYEE', txt_iban = 'PL 27 1140 2004 0000 3002 0135 5387',
                       bool_use_spws_registration = TRUE
   WHERE txt_code IN ('SLINK170EV', 'SLINK170EV2');
END $setup$;

-- ---------------------------------------------------------------------------
-- SLINK.16 · the column: a boolean, never null, off by default
-- ---------------------------------------------------------------------------
SELECT has_column('tbl_event', 'bool_short_links', 'SLINK.16 tbl_event.bool_short_links exists');
SELECT col_type_is('tbl_event', 'bool_short_links', 'boolean', 'SLINK.16 it is a boolean');
SELECT col_not_null('tbl_event', 'bool_short_links', 'SLINK.16 it is never null');
SELECT col_default_is('tbl_event', 'bool_short_links', 'false', 'SLINK.16 it is off by default');

-- ---------------------------------------------------------------------------
-- SLINK.16 · the CERT→PROD mirror never writes it (E3 A)
-- ---------------------------------------------------------------------------
UPDATE tbl_event SET bool_short_links = TRUE WHERE txt_code = 'SLINK170EV';
SELECT fn_mirror_events_to_prod('[]'::JSONB,
  jsonb_build_array(jsonb_build_object('id_event', (SELECT id_event FROM tbl_event WHERE txt_code = 'SLINK170EV'),
                                       'txt_name', 'Short link 170 event, renamed on CERT',
                                       'bool_short_links', false)),
  '[]'::JSONB);
SELECT is((SELECT txt_name FROM tbl_event WHERE txt_code = 'SLINK170EV'), 'Short link 170 event, renamed on CERT',
  'SLINK.16 (the mirror did update this event)');
SELECT is((SELECT bool_short_links FROM tbl_event WHERE txt_code = 'SLINK170EV'), TRUE,
  'SLINK.16 the CERT→PROD mirror does not switch it off');
SELECT fn_mirror_events_to_prod('[]'::JSONB,
  jsonb_build_array(jsonb_build_object('id_event', (SELECT id_event FROM tbl_event WHERE txt_code = 'SLINK170EV2'),
                                       'txt_name', 'Short link 170 second event, renamed on CERT',
                                       'bool_short_links', true)),
  '[]'::JSONB);
SELECT is((SELECT bool_short_links FROM tbl_event WHERE txt_code = 'SLINK170EV2'), FALSE,
  'SLINK.16 nor on: each environment keeps its own');

-- ---------------------------------------------------------------------------
-- SLINK.16 · who may switch
-- ---------------------------------------------------------------------------
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
SELECT throws_ok($$UPDATE tbl_event SET bool_short_links = FALSE WHERE txt_code = 'SLINK170EV'$$,
  '42501', NULL, 'SLINK.16 a visitor cannot change the switch');
RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000170"}', TRUE);
SELECT lives_ok($$UPDATE tbl_event SET bool_short_links = FALSE WHERE txt_code = 'SLINK170EV'$$,
  'SLINK.16 a signed-in administrator can');
RESET ROLE;
SELECT is((SELECT bool_short_links FROM tbl_event WHERE txt_code = 'SLINK170EV'), FALSE,
  'SLINK.16 and the switch is off again');

SELECT * FROM finish();
ROLLBACK;
