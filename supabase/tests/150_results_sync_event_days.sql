-- =============================================================================
-- pgTAP — SYNC.DAY: hourly results-sync cycles only on a day with an event (FR-186)
-- =============================================================================
-- Verifies migration 20261204000001_results_sync_event_days.sql. Plan
-- doc/plans/results-sync-hourly-only-on-event-days-2026-12-02.html, signed
-- 4 Dec 2026 ("All as recommended"), Q2 A and Q4 A.
--
-- The day's first morning cycle writes the count of the events that it takes
-- (fn_results_sync_morning_count). Before each hourly dispatch, the Telegram
-- bot asks fn_results_sync_hourly_due: true for a count above 0, and true when
-- the morning record or its count is missing, so a failed morning cycle never
-- removes the cycles of an event day. The day is the Warsaw date. Both
-- functions are service_role only. Everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(16);

-- 150.1 — the column, and who may call the functions (ADR-083)
SELECT col_is_null('tbl_results_sync_cycle', 'int_events_in_window',
  '150.1a — int_events_in_window allows NULL (a cycle that is not the morning cycle)');
SELECT throws_ok(
  $$INSERT INTO tbl_results_sync_cycle (txt_trigger, dt_day, bool_morning_line, int_events_in_window)
    VALUES ('bot', DATE '2087-03-01', TRUE, -1)$$,
  '23514', NULL,
  '150.1b — a count below 0 is refused');
SELECT ok(
  NOT has_function_privilege('anon', 'fn_results_sync_morning_count(date, integer)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_results_sync_morning_count(date, integer)', 'EXECUTE')
  AND has_function_privilege('service_role', 'fn_results_sync_morning_count(date, integer)', 'EXECUTE'),
  '150.1c — only service_role writes the count');
SELECT ok(
  NOT has_function_privilege('anon', 'fn_results_sync_hourly_due(timestamp with time zone)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_results_sync_hourly_due(timestamp with time zone)', 'EXECUTE')
  AND has_function_privilege('service_role', 'fn_results_sync_hourly_due(timestamp with time zone)', 'EXECUTE'),
  '150.1d — only service_role asks the question');

-- SYNC.DAY.01 — the count of the morning cycle decides the hourly cycles
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-03-02 09:41+00'),
  'SYNC.DAY.01a — no morning record yet: the bot dispatches (fail open)');

INSERT INTO tbl_results_sync_cycle (txt_trigger, dt_day, bool_morning_line)
VALUES ('bot', DATE '2087-03-02', TRUE), ('bot', DATE '2087-03-02', FALSE);
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-03-02 09:41+00'),
  'SYNC.DAY.01b — a morning record without a count: the bot dispatches (fail open)');

SELECT ok(
  fn_results_sync_morning_count(DATE '2087-03-02', 0),
  'SYNC.DAY.01c — the count is written to the morning record of the day');
SELECT is(
  (SELECT array_agg(int_events_in_window ORDER BY bool_morning_line)
     FROM tbl_results_sync_cycle WHERE dt_day = DATE '2087-03-02'),
  ARRAY[NULL, 0]::int[],
  'SYNC.DAY.01d — only the morning record holds it');
SELECT ok(
  NOT fn_results_sync_hourly_due(TIMESTAMPTZ '2087-03-02 13:41+00'),
  'SYNC.DAY.01e — a count of 0: no hourly cycle that day');

-- Two statements: a STABLE function reads the snapshot of its statement.
SELECT ok(
  fn_results_sync_morning_count(DATE '2087-03-02', 2),
  'SYNC.DAY.01f — a later count replaces the count of the morning record');
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-03-02 13:41+00'),
  'SYNC.DAY.01g — a count above 0: the hourly cycles run');

SELECT ok(
  NOT fn_results_sync_morning_count(DATE '2087-03-03', 1),
  'SYNC.DAY.01h — a day without a morning record: nothing is written');
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-03-03 13:41+00'),
  'SYNC.DAY.01i — the next day is asked by its own record, here none');

-- SYNC.DAY.02 — the day is the Warsaw date, in winter and in summer
INSERT INTO tbl_results_sync_cycle (txt_trigger, dt_day, bool_morning_line, int_events_in_window)
VALUES ('cron', DATE '2087-01-14', TRUE, 0),
       ('cron', DATE '2087-01-15', TRUE, 3),
       ('cron', DATE '2087-07-14', TRUE, 0),
       ('cron', DATE '2087-07-15', TRUE, 1);
SELECT ok(
  NOT fn_results_sync_hourly_due(TIMESTAMPTZ '2087-01-14 22:30+00'),
  'SYNC.DAY.02a — 22:30 UTC in winter is 23:30 in Warsaw: the day of 14 Jan');
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-01-14 23:30+00'),
  'SYNC.DAY.02b — 23:30 UTC in winter is 00:30 in Warsaw: the day of 15 Jan');
SELECT ok(
  fn_results_sync_hourly_due(TIMESTAMPTZ '2087-07-14 22:30+00'),
  'SYNC.DAY.02c — 22:30 UTC in summer is 00:30 in Warsaw: the day of 15 Jul');

SELECT * FROM finish();
ROLLBACK;
