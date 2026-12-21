-- FR-200, rev 5: the comment of tbl_event.bool_short_links (the column comes
-- from 20261227000001). Plan doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html rev 5.

SET lock_timeout = '2s';

COMMENT ON COLUMN tbl_event.bool_short_links IS
  'FR-200 rev 5: the administrator''s switch „Krótkie linki i kody QR” of the event. On: the PROD Event form gives '
  'the short links and the QR codes; off: the long links. Per environment, never mirrored. The Short pages do not read it.';
