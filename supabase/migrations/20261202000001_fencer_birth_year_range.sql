-- =============================================================================
-- FR-182: a fencer's birth year lies inside the registration rule's range
-- (ADR-123 draft, amends ADR-079; plan
-- doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html,
-- release 1, I10, Q5)
-- =============================================================================
-- On 22 Nov 2026 a signed-in admin saved the birth year of one fencer as -1972.
-- tbl_fencer and fn_update_fencer_birth_year accepted it, and the next drain
-- filed her results under V4 (I7). The same typo had reached a registration
-- entry the day before; since 21 Nov the registration table refuses it
-- (FR-168, 20261121000003). This migration gives the fencers table the same rule.
--
-- The rule is the registration rule, not a copy of it: the same bounds function
-- (fn_registration_birth_year_bounds) with today's date. The oldest year is this
-- year minus 120. The youngest year is the later year of the NEWEST season minus
-- 30, the V0 rule itself. A fencer row has no season of its own. The newest
-- season is never younger than the season of any event, so this rule is never
-- stricter than the registration rule: a fencer who registers for an event of
-- the next season, before that season starts, can still be created.
--
-- Two triggers, not one: an update is checked only when the year changes, so a
-- stored year that is outside the range today (none is: PROD and CERT hold
-- 1929 to 1996, 9 fencers hold none) never blocks an unrelated update. NULL
-- stays allowed. With no season row the youngest year is NULL and nothing is
-- refused.
--
-- Checked read-only before release: no fencer on PROD (373), CERT (373) or LOCAL
-- is outside the range of 1906 to 1997.
--
-- Tests: supabase/tests/149_fencer_birth_year_range.sql (BYRANGE.01-05).
-- =============================================================================

CREATE OR REPLACE FUNCTION fn_fencer_birth_year_range()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_oldest INT;
  v_youngest INT;
BEGIN
  SELECT b.int_oldest, b.int_youngest
    INTO v_oldest, v_youngest
    FROM (SELECT extract(year FROM max(dt_end))::INT AS int_season_end_year FROM tbl_season) s
   CROSS JOIN LATERAL fn_registration_birth_year_bounds(s.int_season_end_year, current_date) b;

  -- A NULL youngest year (no season row) makes the second test NULL: nothing is refused.
  IF NEW.int_birth_year < v_oldest OR NEW.int_birth_year > v_youngest THEN
    RAISE EXCEPTION 'FENCER_BIRTH_YEAR_OUT_OF_RANGE: % outside %–%', NEW.int_birth_year, v_oldest, v_youngest
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

COMMENT ON FUNCTION fn_fencer_birth_year_range() IS
  'FR-182: refuses a fencer birth year outside the registration rule (newest season''s later year − 30 … this year − 120).';

REVOKE EXECUTE ON FUNCTION fn_fencer_birth_year_range() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS trg_fencer_birth_year_range_insert ON tbl_fencer;
CREATE TRIGGER trg_fencer_birth_year_range_insert
  BEFORE INSERT ON tbl_fencer
  FOR EACH ROW WHEN (NEW.int_birth_year IS NOT NULL)
  EXECUTE FUNCTION fn_fencer_birth_year_range();

DROP TRIGGER IF EXISTS trg_fencer_birth_year_range_update ON tbl_fencer;
CREATE TRIGGER trg_fencer_birth_year_range_update
  BEFORE UPDATE OF int_birth_year ON tbl_fencer
  FOR EACH ROW WHEN (NEW.int_birth_year IS DISTINCT FROM OLD.int_birth_year)
  EXECUTE FUNCTION fn_fencer_birth_year_range();
