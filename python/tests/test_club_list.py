"""The club list file and its data migration (FR-199; plan
doc/plans/club-in-registration-form-plan-2026-12-20.html rev 3, signed 20 Dec 2026).

The club list file supabase/club_list/fencing_clubs.csv is the source of the
club table. A tool writes the data migration from the file, so a club has the
same ID on LOCAL, CERT and PROD.
"""

from __future__ import annotations

from pathlib import Path

from python.tools import build_club_migration as tool

ROOT = Path(__file__).resolve().parents[2]


def _row(**fields: str) -> dict[str, str]:
    row = dict.fromkeys(tool.COLUMNS, "")
    row.update({"id_club": "1", "country": "POL", "source_name": "Klub Zmyślony", "source": "test"})
    row.update(fields)
    return row


def test_data_migration_has_each_row_of_the_club_list_file() -> None:
    """CLUB.31 the newest data migration is the text that the tool makes from
    the club list file: each club with a short name, with the ID of the file."""
    rows = tool.read_club_list(tool.CLUB_LIST)
    migration = tool.newest_data_migration(ROOT / "supabase" / "migrations")
    assert migration is not None, "no data migration of the club table"
    assert migration.read_text(encoding="utf-8") == tool.migration_sql(rows)
    loaded = [r for r in rows if r["short_name"]]
    assert loaded, "the club list file has no club with a short name"
    for row in (loaded[0], loaded[-1]):
        assert f"({int(row['id_club'])}, " in migration.read_text(encoding="utf-8")


def test_club_list_file_has_no_error() -> None:
    """CLUB.32 the club list file of the repository obeys each rule."""
    assert tool.check_club_list(tool.read_club_list(tool.CLUB_LIST)) == []


def test_two_rows_with_one_id_are_an_error() -> None:
    """CLUB.32 no two rows have one ID."""
    errors = tool.check_club_list([_row(short_name="KS Pierwszy"), _row(short_name="KS Drugi")])
    assert any("id_club 1" in e for e in errors)


def test_short_name_above_the_limit_is_an_error() -> None:
    """CLUB.32 a short name has 45 characters at most (the user, 20 Dec 2026)."""
    assert tool.check_club_list([_row(short_name="K" * 45)]) == []
    errors = tool.check_club_list([_row(short_name="K" * 46)])
    assert any("45" in e for e in errors)
    errors = tool.check_club_list([_row(short_name="Клуб", short_name_latin="K" * 46)])
    assert any("45" in e for e in errors)


def test_same_short_name_in_one_country_is_an_error() -> None:
    """CLUB.32 rule R8: in one country, no two clubs have the same short name.
    The comparison ignores case and accents."""
    rows = [_row(short_name="KS Łódź"), _row(id_club="2", short_name="ks lodz")]
    assert any("R8" in e for e in tool.check_club_list(rows))
    rows[1]["country"] = "GER"
    assert tool.check_club_list(rows) == []


def test_row_with_no_short_name_stays_out_of_the_migration() -> None:
    """CLUB.31 a club with no approved short name stays in the file, and the
    data migration does not have it (decision P3)."""
    sql = tool.migration_sql(
        [_row(short_name="KS Pierwszy"), _row(id_club="2", source_name="Bardzo długa nazwa")]
    )
    assert "(1, 'POL', 'KS Pierwszy'" in sql
    assert "Bardzo długa nazwa" not in sql


def test_migration_text_escapes_a_quotation_mark() -> None:
    """CLUB.31 a name with an apostrophe is correct SQL."""
    sql = tool.migration_sql(
        [_row(short_name="CE d'Antibes", long_name="Cercle d'Escrime d'Antibes")]
    )
    assert "'CE d''Antibes', 'Cercle d''Escrime d''Antibes'" in sql


def test_fold_is_the_fold_of_the_database() -> None:
    """CLUB.32 the fold of the tool gives what fn_fold_name gives for a club name."""
    assert tool.fold("  KS  Łódź - Śródmieście ") == "KS LODZ-SRODMIESCIE"
    assert tool.fold("ДЮСШ «Динамівець»") == "ДЮСШ «ДИНАМІВЕЦЬ»"
