-- FR-199: an entry refers to a club of the club table. NOT VALID: the statement
-- does not read the entries while it holds the lock. The column is new and each
-- value is NULL; the migration that follows validates the constraint.

SET lock_timeout = '2s';

ALTER TABLE tbl_registration
  ADD CONSTRAINT tbl_registration_id_club_fkey
  FOREIGN KEY (id_club) REFERENCES tbl_fencing_club (id_club) NOT VALID;
