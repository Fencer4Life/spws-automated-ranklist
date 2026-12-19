-- =============================================================================
-- FR-195 — the entry list of a started event is for the administrator only
-- =============================================================================
-- Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
-- release 1 (signed 2026-12-19). The user's decision D2: "this should be
-- available to loged in Admin only".
--
-- Before: vw_registration_entry_list gave each row to each caller, and only the
-- page hid the link after the start day. Now the view itself gives no row of a
-- started event to the role anon. A started event is an event whose start date
-- is the Warsaw date of today or before, or an event with no start date: the
-- rule hasStarted of frontend/src/lib/calendarMonths.ts.
--
-- A signed-in administrator (the role authenticated) reads each row at each
-- date. The database owner, the service role and the SECURITY DEFINER readers
-- (fn_event_revenue_report, fn_ftl_export_entries) are not the role anon, so
-- they do not change. The columns do not change: still no birth year and no
-- club (pgTAP PASTEL.06, 49.15–16).
-- =============================================================================

BEGIN;

CREATE OR REPLACE VIEW vw_registration_entry_list AS
SELECT r.id_registration,
       r.id_event,
       r.txt_surname,
       r.txt_first_name,
       r.enum_gender,
       r.arr_weapons,
       fn_age_category(r.int_birth_year::INT, EXTRACT(year FROM s.dt_end)::INT) AS enum_age_category,
       r.txt_country
  FROM tbl_registration r
  JOIN tbl_event e ON e.id_event = r.id_event
  JOIN tbl_season s ON s.id_season = e.id_season
 WHERE current_user <> 'anon'
    OR e.dt_start > (now() AT TIME ZONE 'Europe/Warsaw')::DATE;

COMMENT ON VIEW vw_registration_entry_list IS
  'The public entry list (FR-123): name, gender, weapons, age category and country of each entry; never a birth year or a club. FR-195: the role anon reads only the rows of an event whose start date is after the Warsaw date of today; a signed-in administrator reads each row.';

COMMIT;
