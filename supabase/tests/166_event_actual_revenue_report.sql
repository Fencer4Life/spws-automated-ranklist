-- pgt-ignore-all lint/safety: pgTAP runs this file in one rolled-back transaction on LOCAL/CI, never on CERT/PROD
-- =============================================================================
-- ACTREV.01–14, 27, 29–32 — the actual revenue report of an event (FR-197)
-- =============================================================================
-- fn_event_actual_revenue_report(event, key) is the twin of the revenue
-- forecast (FR-176): it checks the live key of the event, then counts the
-- fees from the participation list of FR-196, not from the entries. A fencer
-- pays the fee of the tier of their counted pairs (a place, DNF or DNQ). The
-- answer also has four lists: the entries eligible for a refund, the fencers
-- who took part with no entry, the pairs excluded by the source, and the
-- pairs that Fencing Time marks Scratched. fn_entry_participation_marks(event)
-- gives a signed-in administrator "took part" for each entry and weapon.
--
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 3 (rev 2, signed 2026-12-19) and rev 4 (signed 2026-12-19).
-- Every person here is invented. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(43);

DO $setup$
DECLARE
  v_season INT;
  v_org    INT;
  v_ev     INT;
  v_none   INT;
  v_other  INT;
BEGIN
  v_season := fn_create_season('REV166', '2097-09-01', '2098-06-30');
  INSERT INTO tbl_organizer (txt_code, txt_name)
    VALUES ('REV166ORG', 'Revenue test organiser 166') RETURNING id_organizer INTO v_org;
  v_ev    := fn_create_event('REV166EV',    'Actual 166 event',   v_season, v_org, NULL, '2098-02-15', '2098-02-16');
  v_none  := fn_create_event('REV166NONE',  'Actual 166 no list', v_season, v_org, NULL, '2098-03-15', '2098-03-16');
  v_other := fn_create_event('REV166OTHER', 'Actual 166 other',   v_season, v_org, NULL, '2098-04-15', '2098-04-16');
  UPDATE tbl_event SET txt_payee = 'REV 166 PAYEE', txt_iban = 'PL 27 1140 2004 0000 3002 0135 5387',
                       bool_use_spws_registration = TRUE
   WHERE id_event IN (v_ev, v_none, v_other);
  -- One weapon 100, two weapons 180, three weapons not set (3 x 100).
  UPDATE tbl_event SET num_entry_fee = 100, num_entry_fee_2w = 180, enum_status = 'COMPLETED' WHERE id_event = v_ev;

  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons)
  VALUES (v_ev, 'KOWALSKI',   'Jan',    'M', 2045, ARRAY['EPEE']::enum_weapon_type[]),
         (v_ev, 'NOWAK',      'Anna',   'F', 2045, ARRAY['EPEE', 'FOIL', 'SABRE']::enum_weapon_type[]),
         (v_ev, 'ŻÓŁTY',      'Łukasz', 'M', 2045, ARRAY['EPEE', 'FOIL']::enum_weapon_type[]),
         (v_ev, 'BRAKOWY',    'Piotr',  'M', 2045, ARRAY['FOIL']::enum_weapon_type[]),
         (v_ev, 'NIEOBECNY',  'Adam',   'M', 2045, ARRAY['SABRE']::enum_weapon_type[]),
         (v_ev, 'WYKLUCZONY', 'Ewa',    'F', 2045, ARRAY['EPEE']::enum_weapon_type[]);

  PERFORM fn_replace_event_participants(v_ev, jsonb_build_array(
    jsonb_build_object('weapon', 'EPEE',  'name', 'Kowalski Jan',    'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'kowalski jan|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Kowalski Jan',    'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', 'DNS',      'status', 'Scratched', 'key', 'kowalski jan|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Nowak Anna',      'country', 'POL', 'gender', 'F', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'nowak anna|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Nowak Anna',      'country', 'POL', 'gender', 'F', 'category', 'V2', 'mark', 'DNF',      'status', NULL,        'key', 'nowak anna|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Zolty Lukasz',    'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', 'DNQ',      'status', NULL,        'key', 'zolty lukasz|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Zolty Lukasz',    'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'zolty lukasz|POL'),
    jsonb_build_object('weapon', 'SABRE', 'name', 'Zolty Lukasz',    'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL,       'status', 'Scratched', 'key', 'zolty lukasz|POL'),
    jsonb_build_object('weapon', 'SABRE', 'name', 'Nieobecny Adam',  'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', 'DNS',      'status', 'Scratched', 'key', 'nieobecny adam|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Wykluczony Ewa',  'country', 'POL', 'gender', 'F', 'category', 'V2', 'mark', 'EXCLUDED', 'status', NULL,        'key', 'wykluczony ewa|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Obcy Hans',       'country', 'GER', 'gender', 'M', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'obcy hans|GER')));
END $setup$;


-- ACTREV.29–32 (plan doc/plans/actual-revenue-name-match-fix-plan-2026-12-19.html
-- rev 3): one person is the same set of name words, with no title, in any
-- order, and the same age category. The country is not in the rule.
DO $names$
DECLARE
  v_ev INT;
BEGIN
  v_ev := fn_create_event('REV166NAME', 'Actual 166 names', (SELECT id_season FROM tbl_season WHERE txt_code = 'REV166'),
                          (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'REV166ORG'), NULL, '2098-05-15', '2098-05-16');
  UPDATE tbl_event SET txt_payee = 'REV 166 PAYEE', txt_iban = 'PL 27 1140 2004 0000 3002 0135 5387',
                       bool_use_spws_registration = TRUE, num_entry_fee = 100, enum_status = 'COMPLETED'
   WHERE id_event = v_ev;
  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons, txt_country)
  VALUES (v_ev, 'ODWROTNY',     'Jan',   'M', 2045, ARRAY['EPEE']::enum_weapon_type[], 'POL'),
         (v_ev, 'Dr. TYTULOWY', 'Adam',  'M', 2045, ARRAY['EPEE']::enum_weapon_type[], 'POL'),
         (v_ev, 'KRAJOWY',      'Piotr', 'M', 2045, ARRAY['EPEE']::enum_weapon_type[], 'POL'),
         (v_ev, 'INNY',         'Ewa',   'F', 2045, ARRAY['EPEE']::enum_weapon_type[], 'POL');
  PERFORM fn_replace_event_participants(v_ev, jsonb_build_array(
    jsonb_build_object('weapon', 'EPEE', 'name', 'Jan Odwrotny',   'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL, 'status', NULL, 'key', 'jan odwrotny|POL'),
    jsonb_build_object('weapon', 'EPEE', 'name', 'Tytulowy Adam',  'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL, 'status', NULL, 'key', 'tytulowy adam|POL'),
    jsonb_build_object('weapon', 'EPEE', 'name', 'Krajowy Piotr',  'country', 'ITA', 'gender', 'M', 'category', 'V2', 'mark', NULL, 'status', NULL, 'key', 'krajowy piotr|ITA'),
    jsonb_build_object('weapon', 'EPEE', 'name', 'Inny Ewa',       'country', 'POL', 'gender', 'F', 'category', 'V0', 'mark', NULL, 'status', NULL, 'key', 'inny ewa|POL')));
  INSERT INTO tbl_event_report_token (id_event) VALUES (v_ev);
END $names$;

INSERT INTO tbl_event_report_token (id_event) SELECT id_event FROM tbl_event WHERE txt_code IN ('REV166EV', 'REV166NONE', 'REV166OTHER');
INSERT INTO tbl_event_report_token (id_event, ts_revoked) SELECT id_event, now() FROM tbl_event WHERE txt_code = 'REV166EV';

-- The answer for the live key, kept for the checks below.
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_actual_revenue_report(e.id_event, t.uuid_token)::TEXT AS rep
  FROM tbl_event e JOIN tbl_event_report_token t ON t.id_event = e.id_event AND t.ts_revoked IS NULL
 WHERE e.txt_code = 'REV166EV' \gset

-- ---------------------------------------------------------------------------
-- ACTREV.01 · only the live key of the event opens the report
-- ---------------------------------------------------------------------------
SELECT is(fn_event_actual_revenue_report((SELECT id_event FROM tbl_event WHERE txt_code = 'REV166EV'), gen_random_uuid()),
  NULL, 'ACTREV.01 a wrong key gets nothing');
SELECT is(fn_event_actual_revenue_report(t.id_event, t.uuid_token), NULL, 'ACTREV.01 a revoked key gets nothing')
  FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
 WHERE e.txt_code = 'REV166EV' AND t.ts_revoked IS NOT NULL;
SELECT is(fn_event_actual_revenue_report((SELECT id_event FROM tbl_event WHERE txt_code = 'REV166EV'), t.uuid_token),
  NULL, 'ACTREV.01 the key of a different event gets nothing')
  FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
 WHERE e.txt_code = 'REV166OTHER' AND t.ts_revoked IS NULL;

-- ---------------------------------------------------------------------------
-- ACTREV.02 · an event with no list gets the answer "no list"
-- ---------------------------------------------------------------------------
SELECT is((fn_event_actual_revenue_report(t.id_event, t.uuid_token)->>'has_list')::BOOLEAN, FALSE,
  'ACTREV.02 an event with no list answers has_list = false, not an error')
  FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
 WHERE e.txt_code = 'REV166NONE' AND t.ts_revoked IS NULL;
SELECT is(fn_event_actual_revenue_report(t.id_event, t.uuid_token)->'fencers', '[]'::JSONB,
  'ACTREV.02 and it has no fencer')
  FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
 WHERE e.txt_code = 'REV166NONE' AND t.ts_revoked IS NULL;
SELECT is((j->>'has_list')::BOOLEAN, TRUE, 'ACTREV.02 the event with a list answers has_list = true') FROM (SELECT :'rep'::JSONB AS j) t_rep;

-- ---------------------------------------------------------------------------
-- ACTREV.03 · the fee of the tier of the counted pairs
-- ---------------------------------------------------------------------------
SELECT is((SELECT fee FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Kowalski Jan'), 100::NUMERIC, 'ACTREV.03 one counted pair: the one-weapon fee');
SELECT is((SELECT fee FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Nowak Anna'),   180::NUMERIC, 'ACTREV.03 two counted pairs: the two-weapon fee');
SELECT is((SELECT fee FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Zolty Lukasz'), 300::NUMERIC, 'ACTREV.03 three counted pairs: the three-weapon fee (3 x 100)');

-- ---------------------------------------------------------------------------
-- ACTREV.04 · DNF and DNQ pay, DNS and EXCLUDED do not
-- ---------------------------------------------------------------------------
SELECT is((SELECT n FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Nowak Anna'), 2, 'ACTREV.04 a DNF pair is a counted weapon');
SELECT is((SELECT n FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Zolty Lukasz'), 3, 'ACTREV.04 a DNQ pair is a counted weapon');
SELECT is((SELECT count(*)::INT FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name IN ('Nieobecny Adam', 'Wykluczony Ewa')), 0,
  'ACTREV.04 a fencer with only a DNS or an EXCLUDED pair pays nothing');
SELECT is((SELECT n FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer WHERE name = 'Kowalski Jan'), 1, 'ACTREV.04 a DNS pair adds no weapon');

-- ---------------------------------------------------------------------------
-- ACTREV.05–07 · the refund list
-- ---------------------------------------------------------------------------
SELECT is((SELECT x FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund WHERE name = 'BRAKOWY Piotr'),
  jsonb_build_object('name', 'BRAKOWY Piotr', 'weapons', jsonb_build_array('FOIL'),
                     'num_declared', 100, 'num_counted', 0, 'num_refund', 100),
  'ACTREV.05 an entry with no counted pair gets its full declared fee back');
SELECT is((SELECT x FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund WHERE name = 'NOWAK Anna'),
  jsonb_build_object('name', 'NOWAK Anna', 'weapons', jsonb_build_array('SABRE'),
                     'num_declared', 300, 'num_counted', 180, 'num_refund', 120),
  'ACTREV.06 three weapons entered, two counted: the difference of the two tiers');
SELECT is((SELECT (x->>'num_refund')::NUMERIC FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund WHERE name = 'NIEOBECNY Adam'), 100::NUMERIC,
  'ACTREV.07 an entry whose only pair is DNS is in the refund list');

-- ---------------------------------------------------------------------------
-- ACTREV.08 · took part with no entry
-- ---------------------------------------------------------------------------
SELECT is((SELECT j->'no_entry' FROM (SELECT :'rep'::JSONB AS j) t_rep),
  jsonb_build_array(jsonb_build_object('name', 'Obcy Hans', 'country', 'GER', 'weapons', jsonb_build_array('FOIL'))),
  'ACTREV.08 a counted pair with no entry is in the list "took part, no entry"');

-- ---------------------------------------------------------------------------
-- ACTREV.09 · an excluded pair is only in the list of the source exclusions
-- ---------------------------------------------------------------------------
SELECT is((SELECT j->'excluded' FROM (SELECT :'rep'::JSONB AS j) t_rep),
  jsonb_build_array(jsonb_build_object('name', 'Wykluczony Ewa', 'country', 'POL', 'weapon', 'EPEE')),
  'ACTREV.09 the excluded pair is in the third list');
SELECT is((SELECT count(*)::INT FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund WHERE name = 'WYKLUCZONY Ewa'), 0,
  'ACTREV.09 the entry of the excluded fencer is not in the refund list');

-- ---------------------------------------------------------------------------
-- ACTREV.10 · Polish letters and capitals: one person
-- ---------------------------------------------------------------------------
SELECT is((SELECT count(*)::INT FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund WHERE name = 'ŻÓŁTY Łukasz'), 0,
  'ACTREV.10 ŻÓŁTY Łukasz of the entry is Zolty Lukasz of the list: no refund');
SELECT is((SELECT count(*)::INT FROM (SELECT :'rep'::JSONB AS j) t_rep, jsonb_array_elements(j->'no_entry') x WHERE x->>'name' = 'Zolty Lukasz'), 0,
  'ACTREV.10 and he is not in "took part, no entry"');

-- ---------------------------------------------------------------------------
-- ACTREV.11 · the entries do not change the fencers or the total
-- ---------------------------------------------------------------------------
SELECT is((SELECT sum(fee) FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer), 680::NUMERIC, 'ACTREV.11 the total of the four fencers is 680');
DELETE FROM tbl_registration WHERE txt_surname = 'KOWALSKI'
   AND id_event = (SELECT id_event FROM tbl_event WHERE txt_code = 'REV166EV');
SELECT is((SELECT jsonb_array_length(fn_event_actual_revenue_report(t.id_event, t.uuid_token)->'fencers')
             FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'REV166EV' AND t.ts_revoked IS NULL), 4,
  'ACTREV.11 after the removal of an entry: still four fencers');
SELECT is((SELECT sum((f->>'num_fee')::NUMERIC)
             FROM tbl_event_report_token t JOIN tbl_event e USING (id_event),
                  jsonb_array_elements(fn_event_actual_revenue_report(t.id_event, t.uuid_token)->'fencers') f
            WHERE e.txt_code = 'REV166EV' AND t.ts_revoked IS NULL), 680::NUMERIC,
  'ACTREV.11 and the same total');

-- ---------------------------------------------------------------------------
-- ACTREV.12 · each object has exactly its keys
-- ---------------------------------------------------------------------------
SELECT is((SELECT array_agg(k ORDER BY k) FROM (SELECT :'rep'::JSONB AS j) t_rep, jsonb_object_keys(j) k),
  ARRAY['currency', 'event_status', 'excluded', 'fees', 'fencers', 'has_list', 'no_entry', 'refunds', 'scratched', 'ts_generated', 'ts_list'],
  'ACTREV.12 the answer has exactly its keys');
SELECT is((SELECT array_agg(DISTINCT k ORDER BY k) FROM (SELECT f->>'name' AS name, (f->>'num_fee')::NUMERIC AS fee, jsonb_array_length(f->'weapons') AS n, f FROM jsonb_array_elements(:'rep'::JSONB->'fencers') f) t_fencer, jsonb_object_keys(f) k),
  ARRAY['category', 'country', 'gender', 'marks', 'name', 'num_fee', 'weapons'],
  'ACTREV.12 a fencer has no birth year, club, fencer id or e-mail hash');
SELECT is((SELECT array_agg(DISTINCT k ORDER BY k) FROM (SELECT x->>'name' AS name, x FROM jsonb_array_elements(:'rep'::JSONB->'refunds') x) t_refund, jsonb_object_keys(x) k),
  ARRAY['name', 'num_counted', 'num_declared', 'num_refund', 'weapons'],
  'ACTREV.12 a refund has exactly its keys');
SELECT is((SELECT array_agg(DISTINCT k ORDER BY k) FROM (SELECT :'rep'::JSONB AS j) t_rep, jsonb_array_elements(j->'scratched') x, jsonb_object_keys(x) k),
  ARRAY['country', 'name', 'took_part', 'weapon'],
  'ACTREV.12 a scratched pair has exactly its keys');
SELECT is((SELECT j->>'event_status' FROM (SELECT :'rep'::JSONB AS j) t_rep), 'COMPLETED', 'ACTREV.12 the answer has the status of the event');

-- ---------------------------------------------------------------------------
-- ACTREV.13 · a visitor calls the report, not the marks
-- ---------------------------------------------------------------------------
SELECT ok(has_function_privilege('anon', 'fn_event_actual_revenue_report(integer, uuid)', 'EXECUTE'),
  'ACTREV.13 a visitor can call the report function');
SELECT ok(NOT has_function_privilege('anon', 'fn_entry_participation_marks(integer)', 'EXECUTE'),
  'ACTREV.13 a visitor cannot call the marks function');
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
SELECT is(fn_event_actual_revenue_report(1, gen_random_uuid()), NULL,
  'ACTREV.13 a visitor with a wrong key gets nothing, and no error');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

-- ---------------------------------------------------------------------------
-- ACTREV.14 · the marks of each entry and weapon, for an administrator
-- ---------------------------------------------------------------------------
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000166"}', TRUE);
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_entry_participation_marks((SELECT id_event FROM tbl_event WHERE txt_code = 'REV166EV'))::TEXT AS marks \gset
SELECT is((SELECT took_part FROM (SELECT m->>'weapon' AS weapon, (m->>'took_part')::BOOLEAN AS took_part, r.txt_surname FROM jsonb_array_elements(:'marks'::JSONB) m JOIN tbl_registration r ON r.id_registration = (m->>'id_registration')::INT) t_mark WHERE txt_surname = 'NOWAK' AND weapon = 'FOIL'), TRUE,
  'ACTREV.14 a weapon with a counted pair: took part');
SELECT is((SELECT took_part FROM (SELECT m->>'weapon' AS weapon, (m->>'took_part')::BOOLEAN AS took_part, r.txt_surname FROM jsonb_array_elements(:'marks'::JSONB) m JOIN tbl_registration r ON r.id_registration = (m->>'id_registration')::INT) t_mark WHERE txt_surname = 'NOWAK' AND weapon = 'SABRE'), FALSE,
  'ACTREV.14 a weapon with no pair: no mention');
SELECT is(fn_entry_participation_marks((SELECT id_event FROM tbl_event WHERE txt_code = 'REV166NONE')), NULL,
  'ACTREV.14 an event with no list has no marks');
RESET ROLE;
SET LOCAL ROLE anon;
SELECT set_config('request.jwt.claims', '{"role":"anon"}', TRUE);
SELECT throws_ok($$SELECT fn_entry_participation_marks(1)$$, '42501', NULL,
  'ACTREV.14 a visitor gets no marks');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

-- ---------------------------------------------------------------------------
-- ACTREV.27 · the list of the pairs scratched in Fencing Time
-- ---------------------------------------------------------------------------
SELECT is((SELECT j->'scratched' FROM (SELECT :'rep'::JSONB AS j) t_rep),
  jsonb_build_array(
    jsonb_build_object('name', 'Kowalski Jan',   'country', 'POL', 'weapon', 'FOIL',  'took_part', FALSE),
    jsonb_build_object('name', 'Nieobecny Adam', 'country', 'POL', 'weapon', 'SABRE', 'took_part', FALSE),
    jsonb_build_object('name', 'Zolty Lukasz',   'country', 'POL', 'weapon', 'SABRE', 'took_part', TRUE)),
  'ACTREV.27 each scratched pair, with "took part in the weapon", and no amount');

-- ---------------------------------------------------------------------------
-- ACTREV.29–32 · one person: the name words with no title, in any order, and the age category
-- ---------------------------------------------------------------------------
-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT fn_event_actual_revenue_report(t.id_event, t.uuid_token)::TEXT AS rep2
  FROM tbl_event_report_token t JOIN tbl_event e USING (id_event)
 WHERE e.txt_code = 'REV166NAME' AND t.ts_revoked IS NULL \gset
SELECT is((SELECT count(*)::INT FROM jsonb_array_elements(:'rep2'::JSONB->'refunds') x WHERE x->>'name' = 'ODWROTNY Jan'), 0,
  'ACTREV.29 the surname and the first name the other way round are one person: no refund');
SELECT is((SELECT count(*)::INT FROM jsonb_array_elements(:'rep2'::JSONB->'refunds') x WHERE x->>'name' = 'Dr. TYTULOWY Adam'), 0,
  'ACTREV.30 a title in the surname of the entry is not a word of the name: no refund');
SELECT is((SELECT count(*)::INT FROM jsonb_array_elements(:'rep2'::JSONB->'refunds') x WHERE x->>'name' = 'KRAJOWY Piotr'), 0,
  'ACTREV.31 another country is the same person: no refund');
SELECT is((SELECT count(*)::INT FROM jsonb_array_elements(:'rep2'::JSONB->'refunds') x WHERE x->>'name' = 'INNY Ewa'), 1,
  'ACTREV.31 another age category is another person: the entry is in the refund list');
SELECT is((SELECT array_agg(x->>'name' ORDER BY x->>'name') FROM jsonb_array_elements(:'rep2'::JSONB->'no_entry') x), ARRAY['Inny Ewa'],
  'ACTREV.29–31 only the pair of another age category is in "took part, no entry"');
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-4000-8000-000000000166"}', TRUE);
SELECT is((SELECT bool_and((m->>'took_part')::BOOLEAN) FROM jsonb_array_elements(fn_entry_participation_marks((SELECT id_event FROM tbl_event WHERE txt_code = 'REV166NAME'))) m
            JOIN tbl_registration r ON r.id_registration = (m->>'id_registration')::INT
           WHERE r.txt_surname IN ('ODWROTNY', 'Dr. TYTULOWY', 'KRAJOWY')), TRUE,
  'ACTREV.32 the marks use the same rule: the three entries took part');
RESET ROLE;
DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{}', TRUE); END $$;

SELECT * FROM finish();
ROLLBACK;
