-- =============================================================================
-- pgTAP — FTL.APILEDGER: the count of the FTL_API reader and the kept
-- Tournament Events List
-- =============================================================================
-- Verifies migration 20261129000001_ftl_api_ledger_and_kept_events_list.sql
-- (plan doc/plans/ftl-results-api-reader-2026-11-27.html, rev 8, step 12).
--
-- The count: each request of the FTL_API reader is drawn from the row of its
-- Warsaw day in tbl_ftl_read_ledger, in its own column, up to the cap that the
-- caller names (1200, Q5 A). The count of the old reader is not changed.
--
-- The kept list: the Tournament Events List of one event goes out a maximum of
-- one time in 15 minutes (the API document). The reader keeps the last list
-- with the time of CERT, and CERT gives it again only while it is younger than
-- the age that the caller names (Q17 A). The kept list holds master data only:
-- six fields of each entry, no fencer.
--
-- Far-future days keep the test clear of real rows; everything rolls back.
-- =============================================================================

BEGIN;

SELECT plan(26);

-- 142.1 — service_role only (ADR-083)
SELECT ok(
  (SELECT relrowsecurity FROM pg_class WHERE relname = 'tbl_ftl_events_list'),
  '142.1a — RLS is on for the kept list'
);
SELECT ok(
  NOT has_table_privilege('anon', 'tbl_ftl_events_list', 'SELECT')
  AND NOT has_table_privilege('authenticated', 'tbl_ftl_events_list', 'SELECT'),
  '142.1b — anon and authenticated cannot read the kept list'
);
SELECT ok(
  NOT has_function_privilege('anon', 'fn_ftl_api_ledger_take(date, integer, integer)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_ftl_api_ledger_take(date, integer, integer)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_ftl_api_ledger_give_back(date, integer)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_ftl_api_ledger_give_back(date, integer)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_ftl_events_list_get(text, integer)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_ftl_events_list_get(text, integer)', 'EXECUTE')
  AND NOT has_function_privilege('anon', 'fn_ftl_events_list_put(text, jsonb)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_ftl_events_list_put(text, jsonb)', 'EXECUTE'),
  '142.1c — anon and authenticated cannot draw, give back, read or keep'
);

-- 142.2 — the first draw of a day is granted whole, in the column of the API
SELECT is(
  fn_ftl_api_ledger_take(DATE '2087-11-29', 10, 1200),
  '{"requests": 10, "used_requests": 10, "cap_requests": 1200}'::jsonb,
  '142.2a — a draw of 10 on a fresh day grants 10'
);
SELECT is(
  (SELECT int_requests FROM tbl_ftl_read_ledger WHERE dt_day = DATE '2087-11-29'),
  0,
  '142.2b — the count of the old reader stays 0'
);

-- 142.3 — a draw near the cap is granted up to it
UPDATE tbl_ftl_read_ledger SET int_api_requests = 1195 WHERE dt_day = DATE '2087-11-29';
SELECT is(
  fn_ftl_api_ledger_take(DATE '2087-11-29', 10, 1200),
  '{"requests": 5, "used_requests": 1200, "cap_requests": 1200}'::jsonb,
  '142.3 — at 1195 of 1200, a draw of 10 grants 5'
);

-- 142.4 — at the cap nothing is granted
SELECT is(
  fn_ftl_api_ledger_take(DATE '2087-11-29', 10, 1200) ->> 'requests',
  '0',
  '142.4 — at the cap a draw grants 0'
);

-- 142.5 — a draw of the old reader does not change the count of the API
SELECT is(
  fn_ftl_ledger_take(DATE '2087-11-29', 10, 0, 120, 2) ->> 'used_requests',
  '10',
  '142.5a — the old reader draws from its own count'
);
SELECT is(
  (SELECT int_api_requests FROM tbl_ftl_read_ledger WHERE dt_day = DATE '2087-11-29'),
  1200,
  '142.5b — the count of the API stays 1200'
);

-- 142.6 — what a run did not use is given back, never below zero
SELECT is(
  fn_ftl_api_ledger_give_back(DATE '2087-11-29', 7) ->> 'used_requests',
  '1193',
  '142.6a — giving back 7 of 1200 leaves 1193'
);
SELECT is(
  fn_ftl_api_ledger_give_back(DATE '2087-11-29', 5000) ->> 'used_requests',
  '0',
  '142.6b — giving back more than was used leaves 0'
);

-- 142.7 — a draw names what it wants and the cap it obeys
SELECT throws_ok(
  $$SELECT fn_ftl_api_ledger_take(DATE '2087-11-29', -1, 1200)$$,
  'P0001',
  'FTL_LEDGER: a draw takes no negative or missing amounts, and names its cap',
  '142.7 — a negative draw is refused'
);

-- 142.8 — a kept list goes out again while it is younger than the age
SELECT is(
  fn_ftl_events_list_put(
    'abcdef0123456789abcdef0123456789',
    '[{"event_id": "1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A", "name": "Vet-50 Men''s Epee", "gender": "Mens", "finished": true, "date": "2087-11-29", "weapon": "Epee"}]'::jsonb),
  '{"kept": true, "entries": 1}'::jsonb,
  '142.8a — a list of one entry is kept'
);
SELECT is(
  fn_ftl_events_list_get('ABCDEF0123456789ABCDEF0123456789', 900) -> 0 ->> 'name',
  'Vet-50 Men''s Epee',
  '142.8b — the kept list goes out again at once, and the ID is kept in capital letters'
);
SELECT is(
  fn_ftl_events_list_get('00000000000000000000000000000000', 900),
  NULL,
  '142.8c — an event with no kept list gives NULL'
);

-- 142.9 — the age decides, by the clock of CERT
UPDATE tbl_ftl_events_list SET ts_read_at = now() - interval '16 minutes'
 WHERE txt_tournament_id = 'ABCDEF0123456789ABCDEF0123456789';
SELECT is(
  fn_ftl_events_list_get('ABCDEF0123456789ABCDEF0123456789', 900),
  NULL,
  '142.9a — a list read 16 minutes ago does not go out again'
);
UPDATE tbl_ftl_events_list SET ts_read_at = now() - interval '14 minutes'
 WHERE txt_tournament_id = 'ABCDEF0123456789ABCDEF0123456789';
SELECT is(
  jsonb_array_length(fn_ftl_events_list_get('ABCDEF0123456789ABCDEF0123456789', 900)),
  1,
  '142.9b — a list read 14 minutes ago goes out again'
);

-- 142.10 — a newer list replaces the older one, with a new time
SELECT is(
  fn_ftl_events_list_put('ABCDEF0123456789ABCDEF0123456789', '[]'::jsonb) ->> 'entries',
  '0',
  '142.10a — an empty list is kept'
);
SELECT is(
  (SELECT jsonb_build_array(count(*), bool_and(ts_read_at > now() - interval '1 minute'))
     FROM tbl_ftl_events_list
    WHERE txt_tournament_id = 'ABCDEF0123456789ABCDEF0123456789'),
  '[1, true]'::jsonb,
  '142.10b — one row for the event, with the time of the newer list'
);

-- 142.11 — the kept list holds master data only
SELECT throws_ok(
  $$SELECT fn_ftl_events_list_put('ABCDEF0123456789ABCDEF0123456789',
      '[{"event_id": "1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A", "fencers": [{"last_name": "Przykładowy"}]}]'::jsonb)$$,
  'P0001',
  'FTL_EVENTS_LIST: a kept list is an array of entries with the fields event_id, name, gender, finished, date, weapon, age and size only, for a 32-character ID',
  '142.11 — an entry with a field out of the eight is refused'
);

-- 142.11b, 142.11c — the fields age and size of the reader (ADR-121 §4, amendment
-- of 17 Dec 2026). ADR-130 gave the reader the two fields, and the function
-- accepted six: the first ingest after that release stopped.
SELECT is(
  fn_ftl_events_list_put(
    'ABCDEF0123456789ABCDEF0123456789',
    '[{"event_id": "1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A", "name": "V1-2 Women''s foil direct", "gender": "Mixed", "finished": true, "date": "2087-11-29", "weapon": "Foil", "age": "Veteran", "size": 6}]'::jsonb),
  '{"kept": true, "entries": 1}'::jsonb,
  '142.11b — an entry with the eight fields of the reader is kept'
);
SELECT throws_ok(
  $$SELECT fn_ftl_events_list_put('ABCDEF0123456789ABCDEF0123456789',
      '[{"event_id": "1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A1A", "age": "Veteran", "size": 6, "club": "x"}]'::jsonb)$$,
  'P0001',
  'FTL_EVENTS_LIST: a kept list is an array of entries with the fields event_id, name, gender, finished, date, weapon, age and size only, for a 32-character ID',
  '142.11c — a ninth field is refused'
);

-- 142.12 — the events that hold one of the result links of an event (Q14 A)
DO $setup$
DECLARE
  v_season INT := fn_create_season('WPN142', '2098-09-01', '2099-06-30');
  v_evf    INT := (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'EVF');
BEGIN
  PERFORM fn_create_event('WPN142A', 'Weapons 142 A', v_season, v_evf, NULL, '2099-01-15', '2099-01-16');
  PERFORM fn_create_event('WPN142B', 'Weapons 142 B', v_season, v_evf, NULL, '2099-01-15', '2099-01-16');
  PERFORM fn_create_event('WPN142C', 'Weapons 142 C', v_season, v_evf, NULL, '2099-01-15', '2099-01-16');
  UPDATE tbl_event SET url_event = 'https://www.fencingtimelive.com/tournaments/eventSchedule/ABCDEF0123456789ABCDEF0123456789',
                       arr_weapons = ARRAY['EPEE', 'SABRE']::enum_weapon_type[]
   WHERE txt_code = 'WPN142A';
  UPDATE tbl_event SET url_event_2 = 'https://fencingtimelive.com/tournaments/eventSchedule/abcdef0123456789abcdef0123456789#today',
                       arr_weapons = ARRAY['FOIL']::enum_weapon_type[]
   WHERE txt_code = 'WPN142B';
END
$setup$;

SELECT is(
  fn_events_sharing_a_link('WPN142A'),
  '[{"txt_code": "WPN142B", "arr_weapons": ["FOIL"]}]'::jsonb,
  '142.12a — the second event on the same link, in another slot, with another host form, case and part after #'
);
SELECT is(
  fn_events_sharing_a_link('WPN142B') -> 0 ->> 'txt_code',
  'WPN142A',
  '142.12b — the first event, seen from the second'
);
SELECT is(
  fn_events_sharing_a_link('WPN142C'),
  '[]'::jsonb,
  '142.12c — an event with no result link shares none'
);
SELECT ok(
  NOT has_function_privilege('anon', 'fn_events_sharing_a_link(text)', 'EXECUTE')
  AND NOT has_function_privilege('authenticated', 'fn_events_sharing_a_link(text)', 'EXECUTE'),
  '142.12d — anon and authenticated cannot read it'
);

SELECT * FROM finish();
ROLLBACK;
