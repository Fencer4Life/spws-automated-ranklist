-- =============================================================================
-- RSEN.09–15 — a PZSz senior tournament is SENIOR only (ADR-100, amendment of
-- 2026-12-18)
-- =============================================================================
-- On 17 Dec 2026 a recompute asked for the tournament PPS2e-V1-M-EPEE-2026-2027
-- and four more: it filed the nine results of a PZSz senior event by the age
-- category of the fencer. The code is corrected (ADR-072, amendment of
-- 2026-12-17). This guard refuses the row on each write path:
--
--   rule 1  a tournament of a PZSz senior type (PPS, MPS) is SENIOR only;
--   rule 2  a tournament of each other type is never SENIOR.
--
-- The list of the PZSz senior types is fn_roster_tournament_types(). RSEN.07
-- and RSEN.08 (pytest) compare it with the organizer registry of the pipeline.
-- All codes are invented.
-- =============================================================================

BEGIN;

SELECT plan(9);

-- Fixture events to write tournaments under. The code family gives the type
-- (TT.CODE): PPS9e is PPS, MPS is MPS, PPW9 is PPW.
INSERT INTO tbl_event (txt_code, txt_name, id_season, id_organizer, enum_status)
SELECT c, 'RSEN fixture',
       (SELECT id_season FROM tbl_season ORDER BY id_season DESC LIMIT 1),
       (SELECT id_organizer FROM tbl_organizer ORDER BY id_organizer LIMIT 1),
       'PLANNED'
  FROM (VALUES ('PPS9e-2097-2098'), ('MPS-2097-2098'), ('PPW9-2097-2098')) v(c);

SELECT throws_like(
  $$INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
    SELECT id_event, 'PPS9e-V1-M-EPEE-2097-2098', 'PPS', 'EPEE', 'M', 'V1', '2097-11-12'
      FROM tbl_event WHERE txt_code = 'PPS9e-2097-2098'$$,
  '%tournament PPS9e-V1-M-EPEE-2097-2098 has the type PPS and the age category V1: a PZSz senior tournament is SENIOR only%',
  'RSEN.09 a new PPS tournament with the category V1 is refused, with the sentence');

SELECT throws_like(
  $$INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
    SELECT id_event, 'MPS-V0-F-FOIL-2097-2098', 'MPS', 'FOIL', 'F', 'V0', '2097-11-12'
      FROM tbl_event WHERE txt_code = 'MPS-2097-2098'$$,
  '%tournament MPS-V0-F-FOIL-2097-2098 has the type MPS and the age category V0: a PZSz senior tournament is SENIOR only%',
  'RSEN.10 a new MPS tournament with the category V0 is refused');

SELECT lives_ok(
  $$INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
    SELECT id_event, 'PPS9e-SENIOR-M-EPEE-2097-2098', 'PPS', 'EPEE', 'M', 'SENIOR', '2097-11-12'
      FROM tbl_event WHERE txt_code = 'PPS9e-2097-2098'$$,
  'RSEN.13 a new PPS tournament with the category SENIOR is written');

SELECT throws_like(
  $$UPDATE tbl_tournament SET enum_age_category = 'V2' WHERE txt_code = 'PPS9e-SENIOR-M-EPEE-2097-2098'$$,
  '%has the type PPS and the age category V2: a PZSz senior tournament is SENIOR only%',
  'RSEN.11 a change of a SENIOR tournament of the type PPS to the category V2 is refused');

-- The call of 17 Dec 2026: the recompute asked this function for a PPS
-- tournament of an age category.
SELECT throws_like(
  $$SELECT fn_find_or_create_tournament(
      (SELECT id_event FROM tbl_event WHERE txt_code = 'PPS9e-2097-2098'),
      'EPEE', 'M', 'V1', DATE '2097-11-12', 'PPS')$$,
  '%has the type PPS and the age category V1: a PZSz senior tournament is SENIOR only%',
  'RSEN.12a fn_find_or_create_tournament with PPS and V1 is refused');

SELECT is(
  (SELECT count(*) FROM tbl_tournament t JOIN tbl_event e ON e.id_event = t.id_event
    WHERE e.txt_code = 'PPS9e-2097-2098'),
  1::BIGINT,
  'RSEN.12b the refused call wrote no row: the event has its SENIOR tournament only');

SELECT throws_like(
  $$INSERT INTO tbl_tournament (id_event, txt_code, enum_type, enum_weapon, enum_gender, enum_age_category, dt_tournament)
    SELECT id_event, 'PPW9-SENIOR-M-EPEE-2097-2098', 'PPW', 'EPEE', 'M', 'SENIOR', '2097-11-12'
      FROM tbl_event WHERE txt_code = 'PPW9-2097-2098'$$,
  '%tournament PPW9-SENIOR-M-EPEE-2097-2098 has the type PPW and the age category SENIOR: only a PZSz senior tournament (PPS, MPS) is SENIOR%',
  'RSEN.14 a new PPW tournament with the category SENIOR is refused');

SELECT is(
  (SELECT count(*) FROM tbl_tournament t
    WHERE (t.enum_type = ANY (fn_roster_tournament_types())) <> (t.enum_age_category = 'SENIOR')),
  0::BIGINT,
  'RSEN.15 no row of the tournament table breaks a rule');

SELECT is(
  fn_roster_tournament_types()::TEXT[],
  ARRAY['PPS', 'MPS'],
  'RSEN.15b the PZSz senior types of the guard are PPS and MPS');

SELECT * FROM finish();
ROLLBACK;
