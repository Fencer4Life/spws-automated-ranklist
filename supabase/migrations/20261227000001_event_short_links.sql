-- =============================================================================
-- FR-200, rev 5 — the switch of the event for short links
-- =============================================================================
-- Plan doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html,
-- rev 5, signed 2026-12-20 (E1–E5 = A). ADR-079 amendment of 2026-12-20.
--
-- On, the PROD Event form gives the short links (/reg/, /lst/, /rev/) and the
-- QR codes of the event; off, the long links as today. The stored links
-- url_registration and url_entry_list do not change either way (E2 A), and the
-- Short pages do not read the switch, so the long and the short links of an
-- event always both work (E4 A).
--
-- Per environment, as bool_show_seed (FR-175): fn_mirror_events_to_prod names
-- its columns one by one and not this one, so CERT never writes PROD's switch
-- (E3 A, SLINK.16). The table's own policy lets only a signed-in administrator
-- write it; a visitor cannot (SLINK.16). The comment of the column is in the
-- next migration, so this statement holds its lock alone (as FR-199 did).
-- =============================================================================

SET lock_timeout = '2s';

ALTER TABLE tbl_event
  ADD COLUMN IF NOT EXISTS bool_short_links BOOLEAN NOT NULL DEFAULT FALSE;
