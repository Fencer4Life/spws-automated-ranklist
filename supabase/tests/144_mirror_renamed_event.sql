-- =============================================================================
-- MIRROR.RENAME — the event mirror gives a renamed event's tournaments the new
-- code (plan ftl-results-api-reader rev 11, 03.13, Q22 A, part (a); I107)
-- =============================================================================
-- An ingest on CERT that reads a weapon that the event does not have gives the
-- event the weapon and the code of ADR-046 (03.11). Each morning the event
-- mirror copies the events of CERT to PROD (fn_mirror_events_to_prod,
-- ADR-081), and it can reach PROD before promote. It renamed the event but kept
-- the codes of its tournaments, so each later promote reached a different
-- result fingerprint. Now a rename also rebuilds the codes of the tournaments
-- (fn_rebuild_tournament_codes, ADR-096). An update that keeps the code leaves
-- them. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(4);

INSERT INTO tbl_season (txt_code, dt_start, dt_end) VALUES ('SPWS-2086-2087', DATE '2086-09-01', DATE '2087-06-30');
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end, enum_status, arr_weapons)
SELECT v.c, 'MIRROR.RENAME fixture', (SELECT id_season FROM tbl_season WHERE txt_code = 'SPWS-2086-2087'),
       (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF'), DATE '2086-11-20', DATE '2086-11-22',
       'IN_PROGRESS', '{EPEE,FOIL}'
  FROM (VALUES ('PEW5ef-2086-2087'), ('PEW6ef-2086-2087')) v(c);
INSERT INTO tbl_tournament (id_event, txt_code, txt_name, enum_type, enum_weapon, enum_gender, enum_age_category,
                            dt_tournament, int_participant_count, enum_import_status)
SELECT e.id_event, replace(e.txt_code, '-2086-2087', '') || '-V2-M-' || w || '-2086-2087', 'r', 'PEW',
       w::enum_weapon_type, 'M', 'V2', DATE '2086-11-20', 2, 'IMPORTED'
  FROM tbl_event e CROSS JOIN (VALUES ('FOIL'), ('EPEE')) v(w)
 WHERE e.txt_code IN ('PEW5ef-2086-2087', 'PEW6ef-2086-2087');

-- pgt-ignore syntax: psql \gset meta-command; pg_prove runs this file through psql
SELECT id_event AS ev FROM tbl_event WHERE txt_code = 'PEW5ef-2086-2087' \gset

SELECT lives_ok(format($$SELECT fn_mirror_events_to_prod('[]'::JSONB, %L::JSONB, '[]'::JSONB)$$,
                       jsonb_build_array(jsonb_build_object('id_event', :ev::INT, 'txt_code', 'PEW5efs-2086-2087'))),
  'MIRROR.RENAME.01 the mirror renames the event');
SELECT is((SELECT array_agg(txt_code ORDER BY txt_code) FROM tbl_tournament WHERE id_event = :ev),
  ARRAY['PEW5efs-V2-M-EPEE-2086-2087', 'PEW5efs-V2-M-FOIL-2086-2087'],
  'MIRROR.RENAME.02 and gives its tournaments the new code (ADR-096)');
SELECT is((SELECT array_agg(t.txt_code ORDER BY t.txt_code) FROM tbl_tournament t JOIN tbl_event e USING (id_event)
            WHERE e.txt_code = 'PEW6ef-2086-2087'),
  ARRAY['PEW6ef-V2-M-EPEE-2086-2087', 'PEW6ef-V2-M-FOIL-2086-2087'],
  'MIRROR.RENAME.03 a second event keeps its codes');

SELECT fn_mirror_events_to_prod('[]'::JSONB,
  jsonb_build_array(jsonb_build_object('id_event', :ev::INT, 'txt_code', 'PEW5efs-2086-2087', 'txt_name', 'MIRROR.RENAME again')),
  '[]'::JSONB);
SELECT is((SELECT array_agg(txt_code ORDER BY txt_code) FROM tbl_tournament WHERE id_event = :ev),
  ARRAY['PEW5efs-V2-M-EPEE-2086-2087', 'PEW5efs-V2-M-FOIL-2086-2087'],
  'MIRROR.RENAME.04 an update that keeps the code leaves the codes of the tournaments');

SELECT * FROM finish();
ROLLBACK;
