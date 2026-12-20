-- =============================================================================
-- FR-199 — the club of an entry is a club of the club table
-- (plan doc/plans/club-in-registration-form-plan-2026-12-20.html rev 3, signed
-- 2026-12-20; ADR-080 amendment of 2026-12-20).
--
-- The registration form had a free text box for the club. The text went into
-- the seed files for eleven days in September 2026 and came out again: one club
-- arrived in three spellings. Now the fencer selects a club from a table, so a
-- club has one spelling, and the seed files carry it again.
--
-- 1. tbl_fencing_club: the clubs. The data migration that follows this file
--    fills it from supabase/club_list/fencing_clubs.csv. A club has the ID of
--    that file, so LOCAL, CERT and PROD have the same ID for the same club.
-- 2. fn_fencing_club_suggestions: the search of the club box. It is the only
--    way a visitor reads the table.
-- 3. fn_consent_version_at_least, and the column tbl_registration.id_club.
--
-- The migrations after the data migration link the column to the club table
-- and change the functions that read or write the club of an entry.
--
-- The column tbl_registration.txt_club stays, with the texts of before this
-- release. No function writes it now. A later release removes it (decision D14).
-- =============================================================================

SET lock_timeout = '2s';

-- ---------------------------------------------------------------------------
-- 1. The club table.
-- ---------------------------------------------------------------------------
CREATE TABLE tbl_fencing_club (
  -- The ID of the club list file. No sequence: a club never gets an ID here.
  id_club              INT         PRIMARY KEY,
  txt_country          TEXT        NOT NULL,
  -- The club value: the form shows it after a pick, and the seed files carry it.
  txt_short_name       TEXT        NOT NULL,
  -- A guide in the list of the form.
  txt_long_name        TEXT,
  -- For a club whose source uses a different alphabet (decision D12).
  txt_short_name_latin TEXT,
  txt_long_name_latin  TEXT,
  -- A code of the source, for example 'AFM'. It is not a name (decision D15).
  txt_code             TEXT,
  txt_town             TEXT,
  txt_source           TEXT        NOT NULL,
  -- FALSE hides a club from the search. An entry that has the club keeps it.
  bool_active          BOOLEAN     NOT NULL DEFAULT TRUE,
  ts_created           TIMESTAMPTZ NOT NULL DEFAULT now(),
  -- Each name and the code, folded as fn_fold_name folds a name of a person:
  -- capital letters, no accent. The search reads only this column.
  txt_search           TEXT GENERATED ALWAYS AS (
    fn_fold_name(txt_short_name || ' ' || COALESCE(txt_long_name, '') || ' ' ||
                 COALESCE(txt_short_name_latin, '') || ' ' || COALESCE(txt_long_name_latin, '') || ' ' ||
                 COALESCE(txt_code, ''))
  ) STORED,
  -- 45 characters: the limit of the user (20 Dec 2026). The longest club name that we
  -- read in a Fencing Time event has 33 characters; a longer name is not proven there.
  CONSTRAINT tbl_fencing_club_short_name_check
    CHECK (btrim(txt_short_name) <> '' AND char_length(txt_short_name) <= 45),
  CONSTRAINT tbl_fencing_club_short_name_latin_check
    CHECK (txt_short_name_latin IS NULL
           OR (btrim(txt_short_name_latin) <> '' AND char_length(txt_short_name_latin) <= 45)),
  CONSTRAINT tbl_fencing_club_country_check CHECK (btrim(txt_country) <> '')
);

COMMENT ON TABLE tbl_fencing_club IS
  'FR-199: the fencing clubs that a fencer can select in the registration form. The source is supabase/club_list/fencing_clubs.csv; a data migration writes the rows. A visitor reads it only through fn_fencing_club_suggestions; a signed-in administrator can read it.';

-- Rule R8: in one country, no two clubs have the same short name.
CREATE UNIQUE INDEX tbl_fencing_club_country_short_name_key
  ON tbl_fencing_club (txt_country, fn_fold_name(txt_short_name));

ALTER TABLE tbl_fencing_club ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tbl_fencing_club FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON tbl_fencing_club TO service_role;
-- A signed-in administrator reads the club of an entry in the admin entry list
-- (fetchAdminEntryDetails embeds tbl_fencing_club). A visitor gets no grant and
-- reads clubs only through fn_fencing_club_suggestions. Nobody but the data
-- migration writes the table.
GRANT SELECT ON tbl_fencing_club TO authenticated;
CREATE POLICY "Admin read clubs" ON tbl_fencing_club FOR SELECT USING (auth.role() = 'authenticated');

-- ---------------------------------------------------------------------------
-- 2. The search of the club box.
-- ---------------------------------------------------------------------------
CREATE FUNCTION fn_fencing_club_suggestions(p_typed TEXT, p_country TEXT DEFAULT NULL)
RETURNS TABLE (
  id_club              INT,
  txt_short_name       TEXT,
  txt_long_name        TEXT,
  txt_short_name_latin TEXT,
  txt_long_name_latin  TEXT,
  txt_town             TEXT,
  txt_country          TEXT
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  WITH q AS (
    SELECT fn_fold_name(p_typed) AS k
  )
  SELECT c.id_club, c.txt_short_name, c.txt_long_name, c.txt_short_name_latin, c.txt_long_name_latin,
         c.txt_town, c.txt_country
    FROM tbl_fencing_club c
    CROSS JOIN q
   WHERE c.bool_active
     AND char_length(q.k) >= 2
     -- position, not LIKE: a percent sign of the typed text is a letter.
     AND position(q.k IN c.txt_search) > 0
   ORDER BY
     -- The clubs of the country of the form first (decision P4).
     (c.txt_country IS NOT DISTINCT FROM p_country) DESC,
     -- Then a match at the start of the short name (rule R7).
     (   left(fn_fold_name(c.txt_short_name), char_length(q.k)) = q.k
      OR left(fn_fold_name(COALESCE(c.txt_short_name_latin, '')), char_length(q.k)) = q.k) DESC,
     fn_fold_name(c.txt_short_name), fn_fold_name(c.txt_country)
   LIMIT 8;
$$;

COMMENT ON FUNCTION fn_fencing_club_suggestions(TEXT, TEXT) IS
  'FR-199: at most 8 active clubs whose short name, long name, Latin name or code contains the typed text (2 letters or more, case and accents ignored). The clubs of p_country come first.';

REVOKE ALL ON FUNCTION fn_fencing_club_suggestions(TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_fencing_club_suggestions(TEXT, TEXT) TO anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 3. The comparison of two consent versions, and the club of an entry.
-- ---------------------------------------------------------------------------
-- A version is 'v' + two numbers. As text, 'v1.10' is before 'v1.5'.
CREATE FUNCTION fn_consent_version_at_least(p_version TEXT, p_minimum TEXT)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
AS $$
  SELECT COALESCE(
    (SELECT (v.m[1]::INT, v.m[2]::INT) >= (n.m[1]::INT, n.m[2]::INT)
       FROM (SELECT regexp_match(p_version, '^v(\d{1,4})\.(\d{1,4})$') AS m) v,
            (SELECT regexp_match(p_minimum, '^v(\d{1,4})\.(\d{1,4})$') AS m) n
      WHERE v.m IS NOT NULL AND n.m IS NOT NULL),
    FALSE);
$$;

COMMENT ON FUNCTION fn_consent_version_at_least(TEXT, TEXT) IS
  'FR-199 rule R10: TRUE if the consent version p_version (vMAJOR.MINOR) is p_minimum or later. No version, or a text of a different form, gives FALSE.';

REVOKE ALL ON FUNCTION fn_consent_version_at_least(TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_consent_version_at_least(TEXT, TEXT) TO service_role;

-- The last statement of this file, so that no statement runs while the table
-- is locked. The link to the club table comes in the migration after the data.
ALTER TABLE tbl_registration
  ADD COLUMN id_club INT;
