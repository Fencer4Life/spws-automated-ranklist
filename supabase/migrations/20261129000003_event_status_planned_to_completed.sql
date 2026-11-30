-- =============================================================================
-- PLANNED → COMPLETED is a valid event status transition (I139)
-- =============================================================================
-- Plan doc/plans/event-status-planned-to-completed-2026-11-29.html, Q1 A,
-- signed by the user in chat on 29 November 2026 ("fix this trigger. complete
-- is only set when promoting to PROD.. we never set IN PROGRESS").
--
-- PPS2s-2026-2027, 29 November 2026: the rule of ADR-111 kept nobody of ours,
-- so the CERT ingest's apply (fn_promote_event_apply) wrote no result and then
-- set COMPLETED on a PLANNED event. fn_validate_event_transition refused the
-- pair, and the apply wrote nothing (run record 19, ApplyRefused). An event
-- with results passed only because fn_ingest_tournament_results sets
-- IN_PROGRESS for a moment inside the same transaction. No event of CERT or
-- PROD holds IN_PROGRESS.
--
-- The definition of 20260828000011_retire_scheduled_changed.sql with one
-- change: the pair PLANNED → COMPLETED is valid. Every other pair stays, so
-- CREATED → COMPLETED and CANCELLED → COMPLETED stay refused. The trigger
-- trg_validate_event_transition and fn_guard_evf_event_weapons_known (which
-- keeps a PEW event with no weapons in its code from leaving PLANNED for any
-- status but CANCELLED) are unchanged. lifecycle.steps() writes the same pair
-- in one step (python/pipeline/promotion/lifecycle.py).
--
-- Tests: pgTAP 1.21 and 1.24b (01_database_foundation.sql), STATUS.PC.01–04
-- (147_planned_to_completed.sql), pytest PROMO.LIFE.10 and PROMO.LIFE.12.
-- =============================================================================

BEGIN;

SET LOCAL lock_timeout = '2s';

CREATE OR REPLACE FUNCTION public.fn_validate_event_transition()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_valid BOOLEAN := FALSE;
BEGIN
    v_valid := CASE
        -- From CREATED (new, Phase 1B)
        WHEN OLD.enum_status = 'CREATED'      AND NEW.enum_status = 'PLANNED'     THEN TRUE
        WHEN OLD.enum_status = 'CREATED'      AND NEW.enum_status = 'CANCELLED'   THEN TRUE
        -- From PLANNED
        WHEN OLD.enum_status = 'PLANNED'      AND NEW.enum_status = 'IN_PROGRESS' THEN TRUE
        WHEN OLD.enum_status = 'PLANNED'      AND NEW.enum_status = 'COMPLETED'   THEN TRUE  -- I139: closed in one write
        WHEN OLD.enum_status = 'PLANNED'      AND NEW.enum_status = 'CANCELLED'   THEN TRUE
        WHEN OLD.enum_status = 'PLANNED'      AND NEW.enum_status = 'CREATED'     THEN TRUE  -- Phase 1B rollback
        -- From IN_PROGRESS
        WHEN OLD.enum_status = 'IN_PROGRESS'  AND NEW.enum_status = 'SCORED'      THEN TRUE  -- Phase 1B
        WHEN OLD.enum_status = 'IN_PROGRESS'  AND NEW.enum_status = 'COMPLETED'   THEN TRUE
        WHEN OLD.enum_status = 'IN_PROGRESS'  AND NEW.enum_status = 'PLANNED'     THEN TRUE
        WHEN OLD.enum_status = 'IN_PROGRESS'  AND NEW.enum_status = 'CANCELLED'   THEN TRUE
        -- From SCORED (new, Phase 1B)
        WHEN OLD.enum_status = 'SCORED'       AND NEW.enum_status = 'COMPLETED'   THEN TRUE
        WHEN OLD.enum_status = 'SCORED'       AND NEW.enum_status = 'IN_PROGRESS' THEN TRUE  -- rollback
        -- From COMPLETED
        WHEN OLD.enum_status = 'COMPLETED'    AND NEW.enum_status = 'SCORED'      THEN TRUE  -- Phase 1B rollback
        WHEN OLD.enum_status = 'COMPLETED'    AND NEW.enum_status = 'IN_PROGRESS' THEN TRUE
        WHEN OLD.enum_status = 'COMPLETED'    AND NEW.enum_status = 'PLANNED'     THEN TRUE
        -- Phase 1B universal rollback to CREATED skeleton (admin reset / season-init reuse)
        WHEN NEW.enum_status = 'CREATED'      AND OLD.enum_status IN
             ('PLANNED','SCHEDULED','CHANGED','IN_PROGRESS','SCORED','COMPLETED','CANCELLED') THEN TRUE
        -- SCHEDULED and CHANGED remain listed above only so any legacy row
        -- could still be reset; no branch can REACH either state any more.
        ELSE FALSE
    END;

    IF NOT v_valid THEN
        RAISE EXCEPTION 'Invalid event status transition: % → %',
            OLD.enum_status, NEW.enum_status;
    END IF;

    RETURN NEW;
END;
$function$;

COMMENT ON FUNCTION public.fn_validate_event_transition() IS
  'The lifecycle of tbl_event.enum_status: refuses each pair its table does not name. PLANNED → COMPLETED is valid since 2026-11-29 (I139): an event that holds no result of ours closes in one write.';

COMMIT;
