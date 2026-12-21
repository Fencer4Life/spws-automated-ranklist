-- =============================================================================
-- FR-205 / ADR-133 (amendment 2026-12-21): the letter key of an event
-- =============================================================================
-- The Parts page (register.html?view=parts) gives the organizer the ready parts
-- of the invitation letter. The page is for the organizer only: it opens only
-- with the live letter key of the event in its link (&k=<uuid>).
--
--   tbl_event_letter_token       one live key per event; replaced, never deleted
--   fn_issue_event_letter_token  a signed-in administrator makes or replaces it
--   fn_event_letter_key_ok       the Parts page asks: is this the live key?
--
-- The key is not the revenue forecast key (tbl_event_report_token, FR-176):
-- that key opens the money page, and it needs our registration. The letter key
-- works for each event, also with the registration of the organizer.
--
-- Plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3
-- (E4 B, K1 A), signed 21 Dec 2026.
-- =============================================================================

SET lock_timeout = '2s';

CREATE TABLE IF NOT EXISTS tbl_event_letter_token (
  uuid_token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_event   INT NOT NULL REFERENCES tbl_event (id_event) ON DELETE CASCADE,
  ts_created TIMESTAMPTZ NOT NULL DEFAULT now(),
  ts_revoked TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_event_letter_token_live
  ON tbl_event_letter_token (id_event) WHERE ts_revoked IS NULL;
CREATE INDEX IF NOT EXISTS ix_event_letter_token_event
  ON tbl_event_letter_token (id_event);
ALTER TABLE tbl_event_letter_token ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Admin reads event letter tokens" ON tbl_event_letter_token;
CREATE POLICY "Admin reads event letter tokens" ON tbl_event_letter_token
  FOR SELECT USING ((SELECT auth.role()) = 'authenticated');
REVOKE ALL ON TABLE tbl_event_letter_token FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE tbl_event_letter_token TO authenticated, service_role;
COMMENT ON TABLE tbl_event_letter_token IS
  'FR-205: the per-event key that opens the Parts page of the invitation letter. One live row per event (ts_revoked IS NULL); a replaced key is stamped, never deleted. A signed-in administrator reads it; it is written only by fn_issue_event_letter_token.';

-- A signed-in administrator makes the key of the event, or replaces it.
CREATE OR REPLACE FUNCTION fn_issue_event_letter_token(p_id_event INT)
RETURNS UUID LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE v_token UUID;
BEGIN
  IF auth.role() IS DISTINCT FROM 'authenticated' THEN
    RAISE EXCEPTION 'LETTER_TOKEN_ADMIN_ONLY' USING ERRCODE = '42501';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tbl_event e WHERE e.id_event = p_id_event) THEN
    RAISE EXCEPTION 'LETTER_TOKEN_EVENT_NOT_FOUND' USING ERRCODE = 'P0002';
  END IF;
  UPDATE tbl_event_letter_token SET ts_revoked = now()
   WHERE id_event = p_id_event AND ts_revoked IS NULL;
  INSERT INTO tbl_event_letter_token (id_event) VALUES (p_id_event)
  RETURNING uuid_token INTO v_token;
  RETURN v_token;
END; $$;
REVOKE ALL ON FUNCTION fn_issue_event_letter_token(INT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fn_issue_event_letter_token(INT) TO authenticated, service_role;
COMMENT ON FUNCTION fn_issue_event_letter_token(INT) IS
  'FR-205: a signed-in administrator makes the letter key of the event, or replaces it (the old key is stamped ts_revoked). Works with our registration on or off. Not visitor-callable.';

-- What the Parts page asks. TRUE only for the live key of this event.
CREATE OR REPLACE FUNCTION fn_event_letter_key_ok(p_id_event INT, p_token UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p_id_event IS NOT NULL AND p_token IS NOT NULL AND EXISTS (
    SELECT 1 FROM tbl_event_letter_token t
     WHERE t.uuid_token = p_token AND t.id_event = p_id_event AND t.ts_revoked IS NULL);
$$;
REVOKE ALL ON FUNCTION fn_event_letter_key_ok(INT, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_event_letter_key_ok(INT, UUID) TO anon, authenticated, service_role;
COMMENT ON FUNCTION fn_event_letter_key_ok(INT, UUID) IS
  'FR-205: TRUE only if the key is the live letter key of this event. It gives no other data. Visitor-callable, because the organizer has no account.';
