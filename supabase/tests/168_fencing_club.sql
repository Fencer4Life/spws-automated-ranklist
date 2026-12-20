-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- FR-199 (plan doc/plans/club-in-registration-form-plan-2026-12-20.html rev 3,
-- signed 2026-12-20): the club of an entry is a club of the club table.
--
--   CLUB.01  the club table refuses a club with no short name
--   CLUB.02  the club table refuses a short name above 45 characters
--   CLUB.03  one country has no two clubs with the same folded short name
--   CLUB.04  a visitor cannot read the club table and can run the search;
--            a signed-in administrator reads the club of an entry (merge review B1)
--   CLUB.05  the search finds the club SPWS for SPWS, spws and weteran
--   CLUB.06  the search ignores accents
--   CLUB.07  the search finds a club by its Cyrillic name and by its Latin name
--   CLUB.08  the search finds a club by its code
--   CLUB.09  the clubs of the country of the form are first, then a match at
--            the start of the short name
--   CLUB.10  8 clubs at most, and no club for 1 letter
--   CLUB.11  the search does not show a club that is not active
--   CLUB.12  each write function stores the club ID and keeps no club text
--   CLUB.13  a write function refuses an ID that the club table does not have
--   CLUB.14  the export gives the short name for an entry with consent v1.5
--   CLUB.15  the export gives no club for an entry with v1.4 or with no version
--   CLUB.16  the export gives the Latin short name of a club with a different alphabet
--   CLUB.17  the version comparison compares numbers
--   CLUB.18  the name list under SURNAME gives the club of the last entry
--   CLUB.20  the fingerprint and the row copy of an event carry the club ID
--
-- Each club and each person is invented and starts with XQ (ХЩ in Cyrillic), so
-- the clubs of the data migration cannot reach these results. CLUB.05 reads the
-- one real club that decision D10 names. Everything rolls back.
-- =============================================================================

BEGIN;
SELECT plan(49);

INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status)
SELECT v.code, 'CLUB fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2026-2027'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS'), DATE '2099-04-01', DATE '2099-04-01', 'PLANNED'
  FROM (VALUES ('PPW9-2026-2027'), ('PPW10-2026-2027')) v(code);
SELECT set_config('club.event', (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW9-2026-2027')::TEXT, TRUE);
SELECT set_config('club.other', (SELECT id_event FROM tbl_event WHERE txt_code = 'PPW10-2026-2027')::TEXT, TRUE);
INSERT INTO tbl_ftl_export_token (uuid_token, txt_label)
  VALUES ('16800000-0000-4000-8000-000000000001', 'pgTAP 168');

INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_long_name, txt_short_name_latin,
                              txt_long_name_latin, txt_code, txt_town, txt_source) VALUES
  (9000001, 'XQA', 'XQKS Łódź', 'XQ Klub Sportowy Łódź', NULL, NULL, NULL, 'Łódź', 'pgTAP'),
  (9000002, 'XQA', 'ХЩКлуб Динамо', NULL, 'XQKlub Dynamo', 'XQ Sportyvnyi Klub Dynamo', NULL, NULL, 'pgTAP'),
  (9000003, 'XQA', 'XQ Salle Verte', NULL, NULL, NULL, 'XQZ-7', NULL, 'pgTAP'),
  (9000004, 'XQA', 'Alfa XQOR', NULL, NULL, NULL, NULL, NULL, 'pgTAP'),
  (9000005, 'XQA', 'XQOR Beta', NULL, NULL, NULL, NULL, NULL, 'pgTAP'),
  (9000006, 'XQB', 'XQOR Gamma', NULL, NULL, NULL, NULL, NULL, 'pgTAP'),
  (9000007, 'XQA', 'XQHIDDEN Club', NULL, NULL, NULL, NULL, NULL, 'pgTAP');
UPDATE tbl_fencing_club SET bool_active = FALSE WHERE id_club = 9000007;
INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source)
SELECT 9000100 + n, 'XQA', 'XQMANY ' || n, 'pgTAP' FROM generate_series(1, 9) n;

-- CLUB.01
SELECT throws_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source) VALUES (9000201, 'XQA', NULL, 'pgTAP')$$,
  '23502', NULL, 'CLUB.01 a club with no short name is refused');
SELECT throws_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source) VALUES (9000201, 'XQA', '   ', 'pgTAP')$$,
  '23514', NULL, 'CLUB.01 a short name of blanks is refused');

-- CLUB.02
SELECT lives_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source)
    VALUES (9000202, 'XQA', 'XQ' || repeat('L', 43), 'pgTAP')$$,
  'CLUB.02 a short name of 45 characters is accepted');
SELECT throws_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source)
    VALUES (9000203, 'XQA', 'XQ' || repeat('M', 44), 'pgTAP')$$,
  '23514', NULL, 'CLUB.02 a short name of 46 characters is refused');
SELECT throws_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_short_name_latin, txt_source)
    VALUES (9000204, 'XQA', 'ХЩКороткий', 'XQ' || repeat('N', 44), 'pgTAP')$$,
  '23514', NULL, 'CLUB.02 a Latin short name of 46 characters is refused');

-- CLUB.03
SELECT throws_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source) VALUES (9000205, 'XQA', 'xqks  lodz', 'pgTAP')$$,
  '23505', NULL, 'CLUB.03 the same short name in one country, without accents and in small letters, is refused');
SELECT lives_ok(
  $$INSERT INTO tbl_fencing_club (id_club, txt_country, txt_short_name, txt_source) VALUES (9000206, 'XQB', 'xqks lodz', 'pgTAP')$$,
  'CLUB.03 the same short name in a different country is accepted');

-- CLUB.04
SELECT ok(NOT has_table_privilege('anon', 'tbl_fencing_club', 'SELECT'),
  'CLUB.04 a visitor has no grant on the club table');
SELECT ok(NOT has_table_privilege('authenticated', 'tbl_fencing_club', 'INSERT, UPDATE, DELETE'),
  'CLUB.04 a signed-in administrator cannot write the club table: a club comes from the club list file');
SELECT ok(has_function_privilege('anon', 'fn_fencing_club_suggestions(text, text)', 'EXECUTE')
          AND has_function_privilege('authenticated', 'fn_fencing_club_suggestions(text, text)', 'EXECUTE'),
  'CLUB.04 a visitor and an administrator can run the search');
SET LOCAL ROLE anon;
SELECT is((SELECT txt_short_name FROM fn_fencing_club_suggestions('xqks', 'XQA') LIMIT 1), 'XQKS Łódź',
  'CLUB.04 the search answers a visitor');
RESET ROLE;
-- The admin entry list reads tbl_fencing_club(txt_short_name) as a signed-in
-- administrator (fetchAdminEntryDetails, frontend/src/lib/api.ts).
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"test-admin"}', TRUE);
SET LOCAL ROLE authenticated;
SELECT lives_ok($$SELECT txt_short_name FROM tbl_fencing_club LIMIT 1$$,
  'CLUB.04 a signed-in administrator can read the club table');
SELECT is((SELECT txt_short_name FROM tbl_fencing_club WHERE txt_country = 'XQA' AND txt_short_name = 'XQKS Łódź'), 'XQKS Łódź',
  'CLUB.04 a signed-in administrator reads the short name of a club, as the admin entry list does');
RESET ROLE;
SELECT set_config('request.jwt.claims', '', TRUE);

-- CLUB.05 (decision D10)
SELECT is((SELECT array_agg(s.txt_short_name || '|' || s.txt_long_name) FROM (
             SELECT * FROM fn_fencing_club_suggestions('SPWS', 'POL') LIMIT 1) s),
  ARRAY['SPWS|Stowarzyszenie Polskich Weteranów Szermierki'],
  'CLUB.05 SPWS gives the club SPWS first, with its long name');
SELECT is((SELECT s.txt_short_name FROM fn_fencing_club_suggestions('spws', 'POL') s LIMIT 1), 'SPWS',
  'CLUB.05 spws in small letters gives the club SPWS first');
SELECT ok(EXISTS (SELECT 1 FROM fn_fencing_club_suggestions('weteran', 'POL') s WHERE s.txt_short_name = 'SPWS'),
  'CLUB.05 weteran finds the club SPWS by its long name');
SELECT is((SELECT txt_town FROM fn_fencing_club_suggestions('SPWS', 'POL') WHERE txt_short_name = 'SPWS'), NULL,
  'CLUB.05 the club SPWS has no town: the user, 20 Dec 2026, "SPWS without any city or additional words"');

-- CLUB.06
SELECT is((SELECT array_agg(s.id_club) FROM fn_fencing_club_suggestions('xqks lodz', 'XQA') s
            WHERE s.txt_country = 'XQA'), ARRAY[9000001],
  'CLUB.06 a text without accents finds the club with accents');
SELECT is((SELECT concat_ws('|', s.txt_short_name, s.txt_long_name, s.txt_town, s.txt_country)
             FROM fn_fencing_club_suggestions('XQ KLUB SPORTOWY ŁÓ', 'XQA') s),
  'XQKS Łódź|XQ Klub Sportowy Łódź|Łódź|XQA',
  'CLUB.06 the long name finds the club, and the row has the two names, the town and the country');

-- CLUB.07 (decision D12)
SELECT is((SELECT concat_ws('|', s.txt_short_name, s.txt_short_name_latin, s.txt_long_name_latin)
             FROM fn_fencing_club_suggestions('хщклуб дин', 'XQA') s),
  'ХЩКлуб Динамо|XQKlub Dynamo|XQ Sportyvnyi Klub Dynamo',
  'CLUB.07 a Cyrillic text finds the club, and the row has its Latin names');
SELECT is((SELECT array_agg(s.id_club) FROM fn_fencing_club_suggestions('xqklub dyn', NULL) s), ARRAY[9000002],
  'CLUB.07 a Latin text finds the same club');

-- CLUB.08 (decision D15)
SELECT is((SELECT array_agg(s.id_club) FROM fn_fencing_club_suggestions('xqz-7', 'XQA') s), ARRAY[9000003],
  'CLUB.08 the code finds the club');

-- CLUB.09 (rule R7, decision P4)
SELECT is((SELECT array_agg(s.txt_short_name ORDER BY s.ordinality)
             FROM fn_fencing_club_suggestions('xqor', 'XQA') WITH ORDINALITY AS s),
  ARRAY['XQOR Beta', 'Alfa XQOR', 'XQOR Gamma'],
  'CLUB.09 the clubs of the country of the form are first, and in them the match at the start');
SELECT is((SELECT array_agg(s.txt_short_name ORDER BY s.ordinality)
             FROM fn_fencing_club_suggestions('xqor', NULL) WITH ORDINALITY AS s),
  ARRAY['XQOR Beta', 'XQOR Gamma', 'Alfa XQOR'],
  'CLUB.09 with no country, a match at the start of the short name is first');

-- CLUB.10
SELECT is((SELECT count(*)::INT FROM fn_fencing_club_suggestions('xqmany', 'XQA')), 8,
  'CLUB.10 the search gives 8 clubs at most');
SELECT is((SELECT count(*)::INT FROM fn_fencing_club_suggestions('x', 'XQA')), 0,
  'CLUB.10 one letter gives no club');
SELECT is((SELECT count(*)::INT FROM fn_fencing_club_suggestions(NULL, 'XQA'))
        + (SELECT count(*)::INT FROM fn_fencing_club_suggestions('  ', 'XQA')), 0,
  'CLUB.10 NULL and blanks give no club');
SELECT is((SELECT count(*)::INT FROM fn_fencing_club_suggestions('%%', 'XQA'))
        + (SELECT count(*)::INT FROM fn_fencing_club_suggestions('q_', 'XQA')), 0,
  'CLUB.10 a percent sign and an underscore are letters of the text, not patterns');

-- CLUB.11
SELECT is((SELECT count(*)::INT FROM fn_fencing_club_suggestions('xqhidden', 'XQA')), 0,
  'CLUB.11 a club that is not active is not in the list');

-- CLUB.12 (rule R9)
SET LOCAL ROLE anon;
SELECT fn_create_registration(current_setting('club.event')::INT, 'XQCLUBNEW', 'Ewa', 'F', 1980::SMALLINT,
  ARRAY['EPEE']::enum_weapon_type[], NULL, NULL, 'v1.5', '16800000-0000-4000-8000-0000000000a1'::UUID,
  'XQ wpisany tekst', 'POL', 9000001);
RESET ROLE;
SELECT is((SELECT concat_ws('|', id_club, coalesce(txt_club, '-')) FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'),
  '9000001|-', 'CLUB.12 fn_create_registration stores the club ID and keeps no club text');
-- A visitor cannot read the entries, so the ID of the entry is read here.
SELECT set_config('club.reg', (SELECT id_registration FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW')::TEXT, TRUE);
SET LOCAL ROLE anon;
SELECT fn_create_registration(current_setting('club.event')::INT, 'XQCLUBNEW', 'Ewa', 'F', 1980::SMALLINT,
  ARRAY['EPEE', 'FOIL']::enum_weapon_type[], NULL, NULL, 'v1.5', '16800000-0000-4000-8000-0000000000a1'::UUID);
RESET ROLE;
SELECT is((SELECT id_club FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'), 9000001,
  'CLUB.12 a second submission with no club keeps the club of the entry');
SET LOCAL ROLE anon;
SELECT fn_update_registration(current_setting('club.reg')::INT,
  '16800000-0000-4000-8000-0000000000a1'::UUID, 'XQCLUBNEW', 'Ewa', 'F', 1980::SMALLINT,
  ARRAY['EPEE']::enum_weapon_type[], 'XQ inny tekst', 'POL', 9000003);
RESET ROLE;
SELECT is((SELECT concat_ws('|', id_club, coalesce(txt_club, '-')) FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'),
  '9000003|-', 'CLUB.12 fn_update_registration stores the new club ID and keeps no club text');
SET LOCAL ROLE anon;
SELECT fn_update_registration(current_setting('club.reg')::INT,
  '16800000-0000-4000-8000-0000000000a1'::UUID, 'XQCLUBNEW', 'Ewa', 'F', 1980::SMALLINT,
  ARRAY['EPEE']::enum_weapon_type[]);
RESET ROLE;
SELECT is((SELECT id_club FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'), NULL,
  'CLUB.12 fn_update_registration with no club removes the club of the entry');

CREATE FUNCTION pg_temp.club_admin_save(p_id INT, p_id_club INT)
RETURNS VOID LANGUAGE plpgsql AS $fn$
BEGIN
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', '{"role":"authenticated","sub":"test-admin"}', TRUE);
  PERFORM fn_update_registration_as_admin(p_id, 'XQCLUBNEW', 'Ewa', 'F', 1980,
                                          ARRAY['EPEE']::enum_weapon_type[], 'XQ tekst admina', 'POL', p_id_club);
  RESET ROLE;
END;
$fn$;
-- pgt-ignore-start typecheck: pg_temp helper that this file creates (the checker sees only the live schema)
SELECT pg_temp.club_admin_save(current_setting('club.reg')::INT, 9000002);
SELECT is((SELECT concat_ws('|', id_club, coalesce(txt_club, '-')) FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'),
  '9000002|-', 'CLUB.12 fn_update_registration_as_admin stores the club ID and keeps no club text');
SELECT pg_temp.club_admin_save(current_setting('club.reg')::INT, NULL);
SELECT is((SELECT id_club FROM tbl_registration WHERE txt_surname = 'XQCLUBNEW'), NULL,
  'CLUB.12 fn_update_registration_as_admin with no club removes the club of the entry');
-- pgt-ignore-end typecheck

-- CLUB.13
SELECT throws_ok(
  $$SELECT fn_create_registration(current_setting('club.event')::INT, 'XQCLUBBAD', 'Jan', 'M', 1975::SMALLINT,
      ARRAY['EPEE']::enum_weapon_type[], NULL, NULL, 'v1.5', NULL, NULL, 'POL', 9999999)$$,
  '23503', NULL, 'CLUB.13 fn_create_registration refuses a club ID that the club table does not have');
SELECT throws_ok(
  $$SELECT fn_update_registration(current_setting('club.reg')::INT,
      '16800000-0000-4000-8000-0000000000a1'::UUID, 'XQCLUBNEW', 'Ewa', 'F', 1980::SMALLINT,
      ARRAY['EPEE']::enum_weapon_type[], NULL, 'POL', 9999999)$$,
  '23503', NULL, 'CLUB.13 fn_update_registration refuses a club ID that the club table does not have');

-- CLUB.14 to CLUB.16: four entries of one event, each with a different consent or club.
INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons,
                              txt_country, txt_consent_version, ts_consent, id_club, txt_club)
SELECT current_setting('club.other')::INT, v.s, 'Xq', 'M', 1975, ARRAY['EPEE']::enum_weapon_type[], 'POL',
       v.ver, CASE WHEN v.ver IS NOT NULL THEN TIMESTAMPTZ '2026-12-20 10:00:00+00' END, v.club, v.old_text
  FROM (VALUES ('XQEXPNEW',   'v1.5', 9000001, NULL),
               ('XQEXPOLD',   'v1.4', 9000001, 'XQ stary tekst'),
               ('XQEXPNONE',  NULL,   9000001, NULL),
               ('XQEXPCYR',   'v1.10', 9000002, NULL),
               ('XQEXPEMPTY', 'v1.5', NULL,    'XQ stary tekst')) v(s, ver, club, old_text);

SELECT ok(pg_get_function_result('fn_ftl_export_entries(integer,uuid)'::regprocedure) LIKE '%txt_club text%',
  'CLUB.14 the export has the column txt_club');
SELECT is((SELECT x.txt_club FROM fn_ftl_export_entries(current_setting('club.other')::INT,
             '16800000-0000-4000-8000-000000000001'::UUID) x WHERE x.txt_surname = 'XQEXPNEW'),
  'XQKS Łódź', 'CLUB.14 an entry with consent v1.5 gives the short name of its club');

-- CLUB.15 (rule R10)
SELECT is((SELECT string_agg(x.txt_surname || '=' || coalesce(x.txt_club, '-'), ',' ORDER BY x.txt_surname)
             FROM fn_ftl_export_entries(current_setting('club.other')::INT,
                    '16800000-0000-4000-8000-000000000001'::UUID) x
            WHERE x.txt_surname IN ('XQEXPOLD', 'XQEXPNONE', 'XQEXPEMPTY')),
  'XQEXPEMPTY=-,XQEXPNONE=-,XQEXPOLD=-',
  'CLUB.15 an entry with v1.4, with no version or with no club gives no club, and no old club text');

-- CLUB.16 (rule R5)
SELECT is((SELECT x.txt_club FROM fn_ftl_export_entries(current_setting('club.other')::INT,
             '16800000-0000-4000-8000-000000000001'::UUID) x WHERE x.txt_surname = 'XQEXPCYR'),
  'XQKlub Dynamo', 'CLUB.16 a club with a different alphabet gives its Latin short name');

-- CLUB.17
SELECT is((SELECT string_agg(v.a || '>=' || v.b || ':' || fn_consent_version_at_least(v.a, v.b)::TEXT, ' ' ORDER BY v.k)
             FROM (VALUES (1, 'v1.5', 'v1.5'), (2, 'v1.10', 'v1.5'), (3, 'v2.0', 'v1.5'),
                          (4, 'v1.4', 'v1.5'), (5, 'v0.9', 'v1.5')) v(k, a, b)),
  'v1.5>=v1.5:true v1.10>=v1.5:true v2.0>=v1.5:true v1.4>=v1.5:false v0.9>=v1.5:false',
  'CLUB.17 the comparison reads the two numbers of a version: v1.10 is later than v1.5');
SELECT is((SELECT bool_or(fn_consent_version_at_least(v.a, 'v1.5'))
             FROM (VALUES (NULL), (''), ('1.5'), ('v1'), ('wersja'), ('v1.5.1')) v(a)),
  FALSE, 'CLUB.17 no version, or a text that is not a version, is never at least v1.5');
SELECT ok(NOT has_function_privilege('anon', 'fn_consent_version_at_least(text, text)', 'EXECUTE'),
  'CLUB.17 a visitor cannot run the comparison');

-- CLUB.18: an earlier entrant on no list (source ENTRY) gets the club of the last entry with consent v1.5.
SELECT is((SELECT array_agg(a.n ORDER BY a.k) FROM pg_proc p,
             unnest(p.proargnames, p.proargmodes::TEXT[]) WITH ORDINALITY AS a(n, m, k)
            WHERE p.proname = 'fn_registration_name_suggestions' AND a.m = 't'),
  ARRAY['txt_surname', 'txt_first_name', 'enum_gender', 'txt_country', 'enum_age_category', 'txt_club',
        'txt_source', 'bool_entered', 'id_club']::TEXT[],
  'CLUB.18 the name list has the column id_club after the eight columns of FR-173');
SELECT is((SELECT concat_ws('|', s.txt_surname, s.id_club, s.txt_club)
             FROM fn_registration_name_suggestions(current_setting('club.event')::INT, 'xqexpnew') s),
  'XQEXPNEW|9000001|XQKS Łódź', 'CLUB.18 a person with a v1.5 entry gets the club of that entry');
SELECT is((SELECT concat_ws('|', s.txt_surname, coalesce(s.id_club::TEXT, '-'), coalesce(s.txt_club, '-'))
             FROM fn_registration_name_suggestions(current_setting('club.event')::INT, 'xqexpold') s),
  'XQEXPOLD|-|-', 'CLUB.18 a person whose last entry has v1.4 gets no club');

-- CLUB.20
SELECT set_config('club.fp', fn_event_input_fingerprint('PPW10-2026-2027') #>> '{parts,registrations}', TRUE);
UPDATE tbl_registration SET id_club = 9000003 WHERE txt_surname = 'XQEXPNEW';
SELECT isnt(fn_event_input_fingerprint('PPW10-2026-2027') #>> '{parts,registrations}', current_setting('club.fp'),
  'CLUB.20 the fingerprint of an event changes when the club of an entry changes');

SELECT fn_replace_event_registrations('PPW10-2026-2027',
  '[{"txt_surname":"XQCOPY","txt_first_name":"Xq","enum_gender":"M","int_birth_year":1975,
     "arr_weapons":["EPEE"],"txt_country":"POL","id_club":9000001},
    {"txt_surname":"XQCOPYNONE","txt_first_name":"Xq","enum_gender":"M","int_birth_year":1976,
     "arr_weapons":["EPEE"],"txt_country":"POL"}]'::JSONB);
SELECT is((SELECT string_agg(txt_surname || '=' || coalesce(id_club::TEXT, '-'), ',' ORDER BY txt_surname)
             FROM tbl_registration WHERE id_event = current_setting('club.other')::INT),
  'XQCOPY=9000001,XQCOPYNONE=-', 'CLUB.20 the row copy of an event keeps the club ID of each entry');

SELECT * FROM finish();
ROLLBACK;
