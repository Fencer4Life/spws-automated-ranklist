-- =============================================================================
-- A PZSz senior tournament is SENIOR only (RSEN.07–15)
-- =============================================================================
-- ADR-100, amendment of 2026-12-18; plan
-- doc/plans/pzsz-tournament-senior-only-guard-plan-2026-12-18.html (signed
-- 18 Dec 2026: G1 = A, G2 = A).
--
-- On 17 Dec 2026 a recompute after five birth-year saves filed the nine
-- results of the senior event PPS2e-2026-2027 by the age category of the
-- fencer. It asked fn_find_or_create_tournament for five tournaments of the
-- type PPS with the categories V0, V1 and V2, and the database wrote them, on
-- CERT and on PROD. The code is corrected (ADR-072, amendment of 2026-12-17).
-- This guard closes each other write path too:
--
--   rule 1  a tournament of a PZSz senior type (PPS, MPS) has the age
--           category SENIOR and no other;
--   rule 2  a tournament of each other type does not have the age category
--           SENIOR. SENIOR is not a veteran category, and the ranking has no
--           SENIOR list.
--
-- fn_roster_tournament_types() is the one place of the type list in the
-- database. It mirrors the roster route of the organizer registry
-- (python/pipeline/organizers.py, roster_types()); RSEN.07 and RSEN.08 fail
-- when the two lists differ.
--
-- The trigger has the form of trg_tournament_type_matches_code (TT.CODE): it
-- refuses the row on each write path with a sentence that names the
-- tournament, its type and its age category. It runs as its owner, so a writer
-- needs no EXECUTE on the type list, which stays off the anon allowlist.
-- =============================================================================

CREATE OR REPLACE FUNCTION fn_roster_tournament_types()
RETURNS enum_tournament_type[]
LANGUAGE sql
IMMUTABLE
SET search_path = public
AS $$
  SELECT ARRAY['PPS', 'MPS']::enum_tournament_type[]
$$;

COMMENT ON FUNCTION fn_roster_tournament_types() IS
  'The tournament types of a PZSz senior event: one SENIOR tournament holds the whole senior field (ADR-100). Mirrors roster_types() of python/pipeline/organizers.py (RSEN.07, RSEN.08).';

-- The rows that exist are checked before the guard is made: a wrong row stops
-- the migration with its code, and nothing changes.
DO $$
DECLARE
  v_wrong TEXT;
BEGIN
  SELECT string_agg(t.txt_code || ' (' || t.enum_type || ', ' || t.enum_age_category || ')', '; '
                    ORDER BY t.txt_code)
    INTO v_wrong
    FROM tbl_tournament t
   WHERE (t.enum_type = ANY (fn_roster_tournament_types())) <> (t.enum_age_category = 'SENIOR');
  IF v_wrong IS NOT NULL THEN
    RAISE EXCEPTION 'a PZSz senior tournament is SENIOR only, and no other tournament is SENIOR; these rows break the rule: %', v_wrong
      USING ERRCODE = 'check_violation';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION fn_guard_tournament_senior_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_roster enum_tournament_type[] := fn_roster_tournament_types();
BEGIN
  IF NEW.enum_type = ANY (v_roster) AND NEW.enum_age_category <> 'SENIOR' THEN
    RAISE EXCEPTION 'tournament % has the type % and the age category %: a PZSz senior tournament is SENIOR only (ADR-100)',
      NEW.txt_code, NEW.enum_type, NEW.enum_age_category
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.enum_age_category = 'SENIOR' AND NOT (NEW.enum_type = ANY (v_roster)) THEN
    RAISE EXCEPTION 'tournament % has the type % and the age category SENIOR: only a PZSz senior tournament (%) is SENIOR (ADR-100)',
      NEW.txt_code, NEW.enum_type, array_to_string(v_roster, ', ')
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

COMMENT ON FUNCTION fn_guard_tournament_senior_only() IS
  'Refuses a tournament of a PZSz senior type with an age category other than SENIOR, and SENIOR in a tournament of each other type (ADR-100, amendment of 2026-12-18; RSEN.09–15).';

DROP TRIGGER IF EXISTS trg_tournament_senior_only ON tbl_tournament;
CREATE TRIGGER trg_tournament_senior_only
  BEFORE INSERT OR UPDATE OF enum_type, enum_age_category ON tbl_tournament
  FOR EACH ROW EXECUTE FUNCTION fn_guard_tournament_senior_only();

REVOKE ALL ON FUNCTION fn_roster_tournament_types() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_roster_tournament_types() TO service_role;
REVOKE ALL ON FUNCTION fn_guard_tournament_senior_only() FROM PUBLIC, anon, authenticated;
