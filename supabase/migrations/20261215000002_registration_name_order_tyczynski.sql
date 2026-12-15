-- =============================================================================
-- One registration with its two name words in the wrong fields (ADR-129 D9)
-- =============================================================================
-- Plan doc/plans/pol-result-gets-pending-fencer-entry-plan-2026-12-15.html
-- rev 9, D9, signed by the user in chat on 15 December 2026: "we need to flip
-- MICHAŁ Tyczyński, his result will come reversed at ingestion".
--
-- The registration for PEW5efs-2026-2027 (Łomianki) holds the first name in
-- the surname field and the surname in the first-name field. The new fencer of
-- ADR-129 §2 takes the source's word order, and step 3 of §1 fits a reversed
-- registration too; this fix makes the registration itself right, for the
-- entry list and the seed files.
--
-- The row is found by its values, because its id differs between CERT and
-- PROD. Idempotent: a second run finds no reversed row and changes nothing.
-- More than one reversed row stops the migration, and nothing changes.
-- LOCAL holds no registrations, so it changes nothing there.
-- =============================================================================

DO $$
DECLARE
  v_rows INT;
BEGIN
  SELECT count(*) INTO v_rows
    FROM tbl_registration
   WHERE txt_surname = 'MICHAŁ' AND txt_first_name = 'Tyczyński'
     AND int_birth_year = 1993 AND enum_gender = 'M';
  IF v_rows > 1 THEN
    RAISE EXCEPTION 'REGISTRATION_NAME_ORDER: % reversed rows, expected at most 1', v_rows;
  END IF;

  UPDATE tbl_registration
     SET txt_surname = 'TYCZYŃSKI', txt_first_name = 'Michał'
   WHERE txt_surname = 'MICHAŁ' AND txt_first_name = 'Tyczyński'
     AND int_birth_year = 1993 AND enum_gender = 'M';

  IF EXISTS (SELECT 1 FROM tbl_registration
              WHERE txt_surname = 'MICHAŁ' AND txt_first_name = 'Tyczyński') THEN
    RAISE EXCEPTION 'REGISTRATION_NAME_ORDER: a reversed row remains';
  END IF;
END;
$$;
