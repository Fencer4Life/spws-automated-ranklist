-- =============================================================================
-- ADR-124: the results sync reads FencingTimeLive after its delay
-- =============================================================================
-- Plan doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html
-- rev 5, signed by the user in chat on 6 Dec 2026 ("I accept it. all decisions
-- as recommended"). The Final Results API of FencingTimeLive gives a tournament
-- about 13 hours after its final; the safe delay window is 14 hours (D1 A).
--
-- Three parts, one release:
--   1. D7 A: each scheduled cycle that began writes the count of the events
--      that it takes, not only the morning cycle. The function does not change;
--      its comment does.
--   2. D11 A: the verdict source_changed. Promote reads the results engine a
--      second time, and a tournament can come between the two reads. The first
--      such refusal does not pause the event; the next cycle reads it again.
--   3. D11 A: the promote ledger keeps the kind of a refusal. The definition of
--      20261130000001_promote_record_status_and_writes.sql with one more field,
--      `kind`: a refusal only, lower-case letters and underscores. A CERT run
--      from before this release replays its own code (promote.yml checks out
--      the run's commit) and sends no kind: the writer stores NULL.
--
-- pgTAP: supabase/tests/151_results_sync_delay.sql (DELAY.18, DELAY.21, DELAY.22);
-- 148_promote_record_status_writes.sql (LEDGER.07) and 121 (LEDGER.01) still hold.
-- pytest: SYNC.PAUSE.01 reads the CHECK below and compares it with VERDICTS.
-- =============================================================================

-- The file runs as one transaction (scripts/apply-migrations.sh sends it as one
-- query), so SET LOCAL holds for all of it. tbl_results_sync_event holds a row
-- for each event that the sync saw (tens): the exclusive lock of one ALTER is
-- brief, and a blocked deploy fails fast instead of waiting.
SET LOCAL lock_timeout = '2s';

-- 1 · D7 A ---------------------------------------------------------------------
COMMENT ON FUNCTION fn_results_sync_morning_count(DATE, INTEGER) IS
  'FR-186, ADR-124 D7 A: each scheduled cycle that began (the morning cycle and each hourly cycle) writes the count of the events that it takes to the morning record of the day; the bot reads it before each hourly dispatch. False when the day has no morning record.';

-- 3 · D11 A: the ledger keeps the kind of a refusal ------------------------------
-- (Part 2, the ALTER of tbl_results_sync_event, is the last statement of the
-- file: no statement runs while its exclusive lock is held.)
COMMENT ON COLUMN tbl_ingest_run.jsonb_promote IS
  'ADR-119 §3 (D10): the latest promote of this CERT run on PROD: {outcome: applied|skipped|refused, fingerprint, reason, kind, status, writes, run_url, ts}. skipped: PROD already held the run''s result; status and writes still show what the apply set and wrote (I144, NULL for a run from before 20261130000001, none for a refusal). kind: the check that refused (ADR-124 D11 A; source_changed is a source that changed after the CERT run), a refusal only, NULL for a run from before 20261206000001. Written by fn_ingest_run_promote; the daily close quotes it.';

CREATE OR REPLACE FUNCTION fn_ingest_run_promote(p_id BIGINT, p_promote JSONB)
RETURNS VOID
LANGUAGE plpgsql VOLATILE
SET search_path = public
AS $$
DECLARE
  v_outcome TEXT := p_promote->>'outcome';
  v_fp      TEXT := p_promote->>'fingerprint';
  v_reason  TEXT := NULLIF(btrim(COALESCE(p_promote->>'reason', '')), '');
  v_url     TEXT := p_promote->>'run_url';
  v_status  TEXT := p_promote->>'status';
  v_writes  JSONB := NULLIF(p_promote->'writes', 'null'::JSONB);
  v_kind    TEXT := p_promote->>'kind';
BEGIN
  IF v_outcome IS NULL OR v_outcome NOT IN ('applied', 'skipped', 'refused') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_OUTCOME: % is not applied, skipped or refused', v_outcome;
  END IF;
  IF v_outcome = 'refused' AND v_reason IS NULL THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_REASON: a refusal names its reason';
  END IF;
  IF v_outcome IN ('applied', 'skipped') AND (v_fp IS NULL OR v_fp !~ '^[0-9a-f]{64}$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_FINGERPRINT: % is not the fingerprint PROD holds', v_fp;
  END IF;
  IF v_url IS NOT NULL AND v_url !~ '^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+$' THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_URL: % is not an Actions run', v_url;
  END IF;
  -- I144: the status the apply set and the writes it made; a refusal set nothing.
  IF v_outcome = 'refused' AND (v_status IS NOT NULL OR v_writes IS NOT NULL) THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_STATUS: a refusal records no status and no writes';
  END IF;
  IF v_status IS NOT NULL AND v_status NOT IN ('IN_PROGRESS', 'COMPLETED') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_STATUS: % is not IN_PROGRESS or COMPLETED', v_status;
  END IF;
  IF v_writes IS NOT NULL
     AND (jsonb_typeof(v_writes) <> 'number' OR (v_writes #>> '{}') !~ '^[0-9]+$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_WRITES: % is not a whole number of 0 or more', v_writes;
  END IF;
  -- ADR-124 D11 A: the check that refused; a refusal only.
  IF v_kind IS NOT NULL AND (v_outcome <> 'refused' OR v_kind !~ '^[a-z_]+$') THEN
    RAISE EXCEPTION 'INGEST_RUN_PROMOTE_KIND: % is not the kind of a refusal', v_kind;
  END IF;

  UPDATE tbl_ingest_run
     SET jsonb_promote = jsonb_build_object('outcome', v_outcome, 'fingerprint', v_fp, 'reason', v_reason,
                                            'kind', v_kind,
                                            'status', v_status, 'writes', (v_writes #>> '{}')::INT,
                                            'run_url', v_url, 'ts', now())
   WHERE id_ingest_run = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_NOT_FOUND: %', p_id;
  END IF;
END;
$$;

COMMENT ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) IS
  'ADR-119 §3 (D10): record the outcome of the latest promote of a CERT run on PROD on its row (the ledger), with the status the apply set and the writes it made (I144, NULL from an older run), and the kind of a refusal (ADR-124 D11 A, NULL from an older run); the time is the database''s.';

REVOKE ALL ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) TO service_role;

-- 2 · D11 A: the verdict source_changed ------------------------------------------
ALTER TABLE tbl_results_sync_event
  DROP CONSTRAINT IF EXISTS ck_results_sync_last_verdict,
  ADD CONSTRAINT ck_results_sync_last_verdict
    CHECK (txt_last_verdict IN ('unchanged', 'promoted', 'nothing_final', 'failed',
                                'blocked', 'refused', 'stopped', 'budget', 'source_changed'));
