-- =============================================================================
-- FR-186: hourly results-sync cycles only on a day with an event
-- =============================================================================
-- Plan doc/plans/results-sync-hourly-only-on-event-days-2026-12-02.html, signed
-- 4 Dec 2026 ("All as recommended"), Q2 A and Q4 A. ADR-119 §4 (G47 A) is
-- amended.
--
-- The Telegram bot dispatched 13 cycles a day, 08 to 20 UTC, on each day of
-- the week, and most of them took no event. Now the day's first morning cycle
-- writes the count of the events that it takes (in their window, with a
-- results link, not COMPLETED, not CANCELLED, not paused) into the new column
-- tbl_results_sync_cycle.int_events_in_window; every other cycle leaves it
-- NULL. Before each hourly dispatch, the bot asks fn_results_sync_hourly_due on
-- CERT. A count of 0 stops the hourly cycles of that day. A missing record or
-- a missing count lets them run, so a failed morning cycle never removes the
-- cycles of a day with an event. The day is the Warsaw date, as the select's
-- dt_day is.
--
-- Tests: supabase/tests/150_results_sync_event_days.sql (SYNC.DAY.01-02).
-- =============================================================================

SET lock_timeout = '2s';

-- ---------------------------------------------------------------------------
-- 1. The two functions. They are PL/pgSQL, so they are created before the
--    column that they name; the column is the last statement of this file
--    (as in migration 20261129000001), so nothing runs while its lock is held.
-- ---------------------------------------------------------------------------

-- Writes the count of the day's first morning cycle (the row with the ☀ line).
CREATE OR REPLACE FUNCTION fn_results_sync_morning_count(
  p_day   DATE,
  p_count INTEGER)
RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
BEGIN
  UPDATE tbl_results_sync_cycle
     SET int_events_in_window = p_count
   WHERE dt_day = p_day AND bool_morning_line;
  RETURN FOUND;
END;
$$;

COMMENT ON FUNCTION fn_results_sync_morning_count(DATE, INTEGER) IS
  'FR-186: the day''s first morning cycle writes the count of the events that it takes; false when the day has no morning record.';

REVOKE ALL ON FUNCTION fn_results_sync_morning_count(DATE, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_results_sync_morning_count(DATE, INTEGER) TO service_role;

-- Answers the bot before an hourly dispatch: does the day have an event?
CREATE OR REPLACE FUNCTION fn_results_sync_hourly_due(p_now TIMESTAMPTZ)
RETURNS BOOLEAN
LANGUAGE plpgsql STABLE
SET search_path = public
AS $$
DECLARE
  v_count INTEGER;
BEGIN
  SELECT int_events_in_window INTO v_count
    FROM tbl_results_sync_cycle
   WHERE dt_day = (p_now AT TIME ZONE 'Europe/Warsaw')::date
     AND bool_morning_line
   LIMIT 1;
  RETURN v_count IS NULL OR v_count > 0;
END;
$$;

COMMENT ON FUNCTION fn_results_sync_hourly_due(TIMESTAMPTZ) IS
  'FR-186: true when the morning cycle of that Warsaw day took an event, or when its record or count is missing (fail open); false for a count of 0.';

REVOKE ALL ON FUNCTION fn_results_sync_hourly_due(TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_results_sync_hourly_due(TIMESTAMPTZ) TO service_role;

-- The morning count is an UPDATE of the cycle's own row (service_role only;
-- the table had SELECT, INSERT and DELETE since migration 20261101000002).
GRANT UPDATE ON tbl_results_sync_cycle TO service_role;

-- ---------------------------------------------------------------------------
-- 2. The column, last.
-- ---------------------------------------------------------------------------

ALTER TABLE tbl_results_sync_cycle
  ADD COLUMN IF NOT EXISTS int_events_in_window INTEGER
  CONSTRAINT ck_results_sync_cycle_events_in_window CHECK (int_events_in_window >= 0);
