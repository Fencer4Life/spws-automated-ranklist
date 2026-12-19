-- LOCAL only: removes the invented event of demo-event.sql (cascades to its
-- entries, its participation list and its report key).
DELETE FROM tbl_event WHERE txt_code = 'DEMO1-2026-2027';
