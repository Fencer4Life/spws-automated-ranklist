-- =============================================================================
-- The promote record holds the status and the write count (I144)
-- =============================================================================
-- Plan doc/plans/event-status-planned-to-completed-2026-11-29.html rev 12,
-- Q9 A, signed by the user in chat on 30 November 2026 ("Q9 as recommended").
--
-- On 30 November 2026 the promote of PPS2s-2026-2027 (Actions run
-- 46368872369) skipped the results: PROD held the result fingerprint of CERT
-- run 20, because neither held a result. fn_promote_event_apply still wrote
-- the record of the listings and set COMPLETED. tbl_ingest_run.jsonb_promote
-- said only {outcome: skipped}, so a reader could not see that PROD changed.
--
-- The definition of 20261031000005_ingest_run_writers.sql with two more
-- fields: `status`, the status of the plan that the apply sets (IN_PROGRESS or
-- COMPLETED), and `writes`, the write count of the apply (a whole number of 0
-- or more). A refusal records neither. A CERT run from before this release
-- replays its own code (promote.yml checks out the run's commit), and that
-- code sends neither field: the writer then stores NULL for each and refuses
-- nothing. The meaning of `skipped` does not change, and the daily close still
-- reads only `refused` (python/pipeline/promotion/close.py).
--
-- pgTAP: supabase/tests/148_promote_record_status_writes.sql (LEDGER.07);
-- supabase/tests/121_ingest_run_promote.sql (LEDGER.01) still holds.
-- pytest: LEDGER.02 and LEDGER.06 (python/tests/test_promotion_replay.py).
-- =============================================================================

COMMENT ON COLUMN tbl_ingest_run.jsonb_promote IS
  'ADR-119 §3 (D10): the latest promote of this CERT run on PROD: {outcome: applied|skipped|refused, fingerprint, reason, status, writes, run_url, ts}. skipped: PROD already held the run''s result; status and writes still show what the apply set and wrote (I144, NULL for a run from before 20261130000001, none for a refusal). Written by fn_ingest_run_promote; the daily close quotes it.';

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

  UPDATE tbl_ingest_run
     SET jsonb_promote = jsonb_build_object('outcome', v_outcome, 'fingerprint', v_fp, 'reason', v_reason,
                                            'status', v_status, 'writes', (v_writes #>> '{}')::INT,
                                            'run_url', v_url, 'ts', now())
   WHERE id_ingest_run = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'INGEST_RUN_NOT_FOUND: %', p_id;
  END IF;
END;
$$;

COMMENT ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) IS
  'ADR-119 §3 (D10): record the outcome of the latest promote of a CERT run on PROD on its row (the ledger), with the status the apply set and the writes it made (I144, NULL from an older run); the time is the database''s.';

REVOKE ALL ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_ingest_run_promote(BIGINT, JSONB) TO service_role;
