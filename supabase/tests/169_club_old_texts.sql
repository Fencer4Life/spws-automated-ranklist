-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- FR-199, decision D5 = B (plan doc/plans/club-in-registration-form-plan-2026-12-20.html):
-- the connection gives each old club text of the signed list its club.
-- The list: doc/plans/club-old-texts-connection-list-2026-12-20.html (rev 2,
-- signed 2026-12-20). Each person of this test is invented. The club texts
-- are texts of the signed list.
--
--   CLUB.19a  the connection function exists and a visitor cannot run it
--   CLUB.19b  a text of the list gets its club, with case and accents ignored
--   CLUB.19c  the three texts that the user decided get the club of the user
--   CLUB.19d  a text with no club in the list keeps no club
--   CLUB.19e  an entry that has a club keeps it
--   CLUB.19f  the connection changes no club text
--   CLUB.19g  a second run changes no entry
-- =============================================================================
BEGIN;
SELECT plan(10);

SELECT has_function('public', 'fn_connect_old_club_texts', ARRAY[]::TEXT[],
                    'CLUB.19a: the connection function exists');

SET LOCAL ROLE anon;
SELECT throws_ok('SELECT fn_connect_old_club_texts()', '42501', NULL,
                 'CLUB.19a: a visitor cannot run the connection');
RESET ROLE;

INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons,
                              txt_country, id_club, txt_club)
SELECT (SELECT min(id_event) FROM tbl_event), v.s, 'Xq', 'M', 1975, ARRAY['EPEE']::enum_weapon_type[], 'POL',
       CASE WHEN v.has_club THEN (SELECT id_club FROM tbl_fencing_club WHERE txt_short_name = 'SPWS') END, v.old_text
  FROM (VALUES ('XQOLDA', FALSE, 'kks KRAKOW'),
               ('XQOLDB', FALSE, 'Azs AWF Kraków'),
               ('XQOLDC', FALSE, 'IKS AWF Warszawa'),
               ('XQOLDD', FALSE, 'SPWS Łódz'),
               ('XQOLDE', FALSE, 'KS Baildon Katowice'),
               ('XQOLDF', TRUE,  'KKS Kraków'),
               ('XQOLDG', FALSE, '  Szermierz Łomianki ')) v(s, has_club, old_text);

SELECT is(fn_connect_old_club_texts() >= 5, TRUE, 'CLUB.19b: the connection reports the entries that it changed');

SELECT is((SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDA' AND r.txt_first_name = 'Xq'), 'KKS KRAKÓW', 'CLUB.19b: a text with other case and no accents gets its club');
SELECT is((SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDG' AND r.txt_first_name = 'Xq'), 'KS SZERMIERZ ŁOMIANKI', 'CLUB.19b: a text with spaces around it gets its club');
SELECT is((SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDB' AND r.txt_first_name = 'Xq'), 'KS AZS AKF KRAKÓW', 'CLUB.19c: AZS AWF Kraków is KS AZS AKF KRAKÓW');
SELECT is(ARRAY[(SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDC' AND r.txt_first_name = 'Xq'), (SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDD' AND r.txt_first_name = 'Xq')], ARRAY['IKS WARSZAWA', 'SPWS'],
          'CLUB.19c: IKS AWF Warszawa is IKS WARSZAWA and SPWS Łódz is SPWS');
SELECT is((SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDE' AND r.txt_first_name = 'Xq'), NULL, 'CLUB.19d: a text with no club in the list keeps no club');
SELECT is((SELECT c.txt_short_name FROM tbl_registration r JOIN tbl_fencing_club c ON c.id_club = r.id_club WHERE r.txt_surname = 'XQOLDF' AND r.txt_first_name = 'Xq'), 'SPWS', 'CLUB.19e: an entry that has a club keeps it');
SELECT is((SELECT array_agg(txt_club ORDER BY txt_surname) FROM tbl_registration WHERE txt_surname LIKE 'XQOLD_' AND txt_first_name = 'Xq')
          || fn_connect_old_club_texts()::TEXT,
          ARRAY['kks KRAKOW', 'Azs AWF Kraków', 'IKS AWF Warszawa', 'SPWS Łódz', 'KS Baildon Katowice', 'KKS Kraków',
                'Szermierz Łomianki', '0'],
          'CLUB.19f, CLUB.19g: the connection changes no club text (a text is stored with no spaces around it), and a second run changes no entry');

SELECT * FROM finish();
ROLLBACK;
