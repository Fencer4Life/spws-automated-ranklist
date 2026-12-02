-- =============================================================================
-- BYRANGE — a fencer's birth year lies inside the registration rule (FR-182)
-- =============================================================================
-- Plan doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html,
-- release 1 (I10, Q5). On 22 Nov 2026 a signed-in admin saved the birth year of
-- one fencer as -1972 and tbl_fencer accepted it; the next drain filed her
-- results under V4. The registration table already refuses such a year
-- (RFYEAR, 131_registration_birth_year.sql). The fencers table now applies the
-- same rule, with the same bounds function: the oldest year is this year minus
-- 120, the youngest is the newest season's later year minus 30.
--
-- Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(14);

-- The edges, computed where they are used (the checker sees only the live
-- schema, so no temp table carries them): the oldest is this year minus 120,
-- the youngest is the newest season's later year minus 30.

-- ---------------------------------------------------------------------------
-- BYRANGE.03 — the stored fencers are all inside the range (checked first,
-- before any fixture changes the edges).
-- ---------------------------------------------------------------------------
SELECT is(
  (SELECT count(*)::INT
     FROM tbl_fencer f
    WHERE f.int_birth_year < extract(year FROM current_date)::INT - 120
       OR f.int_birth_year > (SELECT extract(year FROM max(dt_end))::INT - 30 FROM tbl_season)),
  0,
  'BYRANGE.03 no stored fencer lies outside the range');

-- ---------------------------------------------------------------------------
-- BYRANGE.01 — the insert path.
-- ---------------------------------------------------------------------------
SELECT throws_like(
  $$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEA', 'Anna', -1972)$$,
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%',
  'BYRANGE.01 insert refuses a negative year');

SELECT throws_like(
  format($$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEB', 'Anna', %s)$$,
         (SELECT extract(year FROM max(dt_end))::INT - 30 + 1 FROM tbl_season)),
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%',
  'BYRANGE.01 insert refuses a year younger than V0');

SELECT throws_like(
  format($$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEC', 'Anna', %s)$$,
         extract(year FROM current_date)::INT - 120 - 1),
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%',
  'BYRANGE.01 insert refuses a year more than 120 years ago');

SELECT lives_ok(
  format($$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year)
           VALUES ('BYRANGEYOUNG', 'Anna', %s), ('BYRANGEOLD', 'Olga', %s), ('BYRANGENONE', 'Ewa', NULL)$$,
         (SELECT extract(year FROM max(dt_end))::INT - 30 FROM tbl_season),
         extract(year FROM current_date)::INT - 120),
  'BYRANGE.01 both edges and NULL are accepted');

-- ---------------------------------------------------------------------------
-- BYRANGE.02 — the refusal names the value and the range, and changes no row.
-- ---------------------------------------------------------------------------
SELECT throws_like(
  $$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGED', 'Anna', -1972)$$,
  format('%%FENCER_BIRTH_YEAR_OUT_OF_RANGE: -1972 outside %s–%s%%',
         extract(year FROM current_date)::INT - 120,
         (SELECT extract(year FROM max(dt_end))::INT - 30 FROM tbl_season)),
  'BYRANGE.02 the refusal names the value and the range');

INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEUPD', 'Maria', 1970);

SELECT throws_like(
  $$UPDATE tbl_fencer SET int_birth_year = -1972 WHERE txt_surname = 'BYRANGEUPD'$$,
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%',
  'BYRANGE.04 a direct update of the year outside the range is refused');

SELECT is(
  (SELECT int_birth_year::INT FROM tbl_fencer WHERE txt_surname = 'BYRANGEUPD'),
  1970,
  'BYRANGE.02 the refused update changed no row');

-- ---------------------------------------------------------------------------
-- BYRANGE.04 — the paths that write a year: the function of the admin screen,
-- and an update that leaves the year alone.
-- ---------------------------------------------------------------------------
SELECT throws_like(
  $$SELECT fn_update_fencer_birth_year((SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'BYRANGEUPD'), -1972, FALSE)$$,
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%',
  'BYRANGE.04 fn_update_fencer_birth_year refuses a negative year');

SELECT lives_ok(
  $$SELECT fn_update_fencer_birth_year((SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'BYRANGEUPD'), 1971, TRUE)$$,
  'BYRANGE.04 fn_update_fencer_birth_year accepts a year inside the range');

SELECT lives_ok(
  $$UPDATE tbl_fencer SET txt_club = 'BYRANGE club' WHERE txt_surname = 'BYRANGEUPD'$$,
  'BYRANGE.04 an update that leaves the year alone is unaffected');

SELECT lives_ok(
  $$SELECT fn_update_fencer_birth_year((SELECT id_fencer FROM tbl_fencer WHERE txt_surname = 'BYRANGEUPD'), 1971, FALSE)$$,
  'BYRANGE.04 the same year saved again is unaffected');

-- ---------------------------------------------------------------------------
-- BYRANGE.05 — the edge moves with the seasons: a later season moves the
-- youngest year with it, as it does for a registration.
-- ---------------------------------------------------------------------------
SELECT fn_create_season('BYRANGE2099', DATE '2098-09-01', DATE '2099-06-30');

SELECT lives_ok(
  $$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEFUTURE', 'Ada', 2069)$$,
  'BYRANGE.05 a season ending in 2099 accepts 2069, its V0 edge');

SELECT throws_like(
  $$INSERT INTO tbl_fencer (txt_surname, txt_first_name, int_birth_year) VALUES ('BYRANGEFUTURE2', 'Ada', 2070)$$,
  '%FENCER_BIRTH_YEAR_OUT_OF_RANGE%2070%',
  'BYRANGE.05 and refuses 2070');

SELECT * FROM finish();
ROLLBACK;
