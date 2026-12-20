-- CV.ORG.01 (fix I9; plan doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html
-- rev 9, signed 2026-12-20, D8): an event always has an organizer. The content
-- validation takes its rule from the organizer of the event (ADR-130 §3).
BEGIN;
SELECT plan(4);

SELECT col_not_null('public', 'tbl_event', 'id_organizer',
  'CV.ORG.01 tbl_event.id_organizer is NOT NULL');

SELECT fk_ok('public', 'tbl_event', 'id_organizer', 'public', 'tbl_organizer', 'id_organizer',
  'CV.ORG.01 tbl_event.id_organizer refers to tbl_organizer');

SELECT throws_ok(
  $$INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, dt_start, dt_end)
    SELECT 'ORG167-2098-2099', 'Wymyślony turniej', min(id_season), NULL, '2098-05-15', '2098-05-16'
      FROM tbl_season$$,
  '23502', NULL,
  'CV.ORG.01 an event with no organizer is refused');

-- CV.C3.17: each organizer of the database has a rule in the content validation.
-- python/tests/test_content_validation.py compares this list with ORGANIZER_RULES.
SELECT is_empty(
  $$SELECT txt_code FROM tbl_organizer
     WHERE txt_code NOT IN ('EVF', 'SPWS', 'PZSz', 'FIE')$$,
  'CV.C3.17 each organizer of tbl_organizer has a rule of the content validation');

SELECT * FROM finish();
ROLLBACK;
