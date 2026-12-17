-- =============================================================================
-- The kept Tournament Events List accepts the fields age and size (ADR-121 §4,
-- amendment of 17 Dec 2026; ADR-130, correction K3; fix plan
-- doc/plans/kept-events-list-accepts-age-and-size-fix-plan-2026-12-17.html,
-- signed 17 Dec 2026).
-- =============================================================================
-- ADR-130 release 1 gave the FTL_API reader two more fields of each entry: age
-- (a hint for the content validation) and size (the competitor count of the
-- entry). The reader keeps them in the list (python/scrapers/ftl_api.py,
-- KEPT_FIELDS). fn_ftl_events_list_put of 20261129000001 accepted six fields,
-- so it refused the list, and the first ingest after the release stopped
-- before it read a result (PEW5efs-2026-2027, 17 Dec 2026). It wrote nothing.
--
-- The function accepts the eight fields of the reader now. It still refuses
-- each other field: that guard keeps a fencer out of the kept list. The two
-- new fields are master data of an entry, as the six are.
--
-- The list of fields is in two places: here and in KEPT_FIELDS. The tests
-- FTLAPI.KEPT.08 (pytest) and FTLAPI.KEPT.09 (the LOCAL database) fail when
-- the two differ.
--
-- Tests: supabase/tests/142_ftl_api_ledger_and_kept_list.sql (142.11, 142.11b,
-- 142.11c).
-- =============================================================================

CREATE OR REPLACE FUNCTION fn_ftl_events_list_put(
  p_tournament_id TEXT,
  p_entries       JSONB)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_id TEXT := upper(p_tournament_id);
BEGIN
  IF v_id IS NULL
     OR v_id !~ '^[0-9A-F]{32}$'
     OR p_entries IS NULL
     OR jsonb_typeof(p_entries) <> 'array'
     OR EXISTS (
       SELECT 1
         FROM jsonb_array_elements(p_entries) AS e(entry)
        WHERE jsonb_typeof(e.entry) <> 'object'
           OR EXISTS (
             SELECT 1
               FROM jsonb_object_keys(e.entry) AS k(field)
              WHERE k.field NOT IN ('event_id', 'name', 'gender', 'finished', 'date', 'weapon', 'age', 'size')))
  THEN
    RAISE EXCEPTION 'FTL_EVENTS_LIST: a kept list is an array of entries with the fields event_id, name, gender, finished, date, weapon, age and size only, for a 32-character ID';
  END IF;

  INSERT INTO tbl_ftl_events_list (txt_tournament_id, jsonb_entries, ts_read_at)
  VALUES (v_id, p_entries, now())
  ON CONFLICT (txt_tournament_id) DO UPDATE
    SET jsonb_entries = EXCLUDED.jsonb_entries,
        ts_read_at = EXCLUDED.ts_read_at;

  RETURN jsonb_build_object('kept', TRUE, 'entries', jsonb_array_length(p_entries));
END;
$$;

COMMENT ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) IS
  'Keep the Tournament Events List of one event (eight fields of each entry, no fencer) in place of the older one, with the time of CERT.';

COMMENT ON TABLE tbl_ftl_events_list IS
  'The last Tournament Events List of each event from Fencing Time''s Final Results API, with the time of CERT; given again while younger than 15 minutes (the API document). Master data only: eight fields of each entry, no fencer; CERT only.';

REVOKE ALL ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ftl_events_list_put(TEXT, JSONB) TO service_role;
