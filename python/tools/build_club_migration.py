"""The data migration of the club table, written from the club list file (FR-199).

The club list file supabase/club_list/fencing_clubs.csv is the source of
tbl_fencing_club. A person adds or corrects a row in the file. This tool writes
a data migration from the file, and the release applies it. A club keeps the ID
of the file, so LOCAL, CERT and PROD have the same ID for the same club (an
entry moves from PROD to CERT with its club ID).

A row with no short name stays in the file and stays out of the migration: the
club waits for a short name from a person (plan
doc/plans/club-in-registration-form-plan-2026-12-20.html rev 3, decision P3).

Usage:
    python -m python.tools.build_club_migration --check
    python -m python.tools.build_club_migration --write supabase/migrations/<stamp>_fencing_club_data.sql

``--check`` reads the file, prints each error and compares the newest data
migration with the file. It writes nothing. The tests CLUB.31 and CLUB.32
(python/tests/test_club_list.py) do the same checks.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLUB_LIST = ROOT / "supabase" / "club_list" / "fencing_clubs.csv"
MIGRATIONS = ROOT / "supabase" / "migrations"
DATA_MIGRATION = "*_fencing_club_data*.sql"

# The limit of the user (20 Dec 2026), and the CHECK of tbl_fencing_club. The longest
# club name that we read in a Fencing Time event has 33 characters.
SHORT_NAME_LIMIT = 45

COLUMNS: tuple[str, ...] = (
    "id_club",
    "country",
    "source_name",
    "short_name",
    "long_name",
    "short_name_latin",
    "long_name_latin",
    "code",
    "town",
    "source",
)
# The columns of tbl_fencing_club, and the column of the file that fills each.
TABLE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("txt_country", "country"),
    ("txt_short_name", "short_name"),
    ("txt_long_name", "long_name"),
    ("txt_short_name_latin", "short_name_latin"),
    ("txt_long_name_latin", "long_name_latin"),
    ("txt_code", "code"),
    ("txt_town", "town"),
    ("txt_source", "source"),
)
_NO_MARK = str.maketrans("ŁłØøĐđ", "LlOoDd")


def fold(name: str) -> str:
    """The fold of fn_fold_name: one space, no space at a hyphen, no accent,
    capital letters."""
    text = re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", name.strip()))
    text = unicodedata.normalize("NFD", text.translate(_NO_MARK))
    return "".join(c for c in text if not "\u0300" <= c <= "\u036f").upper()


def read_club_list(path: Path) -> list[dict[str, str]]:
    """The rows of the club list file, each value without outer spaces."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path.name}: the columns must be {', '.join(COLUMNS)}")
        return [{k: (v or "").strip() for k, v in row.items()} for row in reader]


def check_club_list(rows: list[dict[str, str]]) -> list[str]:
    """Each error of the club list file. An empty list: the file is correct."""
    errors: list[str] = []
    ids = Counter(row["id_club"] for row in rows)
    for value, count in sorted(ids.items()):
        if not value.isdigit() or int(value) < 1:
            errors.append(f"id_club {value!r} is not a positive number")
        elif count > 1:
            errors.append(f"id_club {value} is on {count} rows")
    short_names: Counter[tuple[str, str]] = Counter()
    for row in rows:
        where = f"id_club {row['id_club']}"
        for column in ("country", "source_name", "source"):
            if not row[column]:
                errors.append(f"{where}: the column {column} is empty")
        if not row["short_name"]:
            for column in ("long_name", "short_name_latin", "long_name_latin"):
                if row[column]:
                    errors.append(f"{where}: {column} has a value and short_name is empty")
            continue
        for column in ("short_name", "short_name_latin"):
            if len(row[column]) > SHORT_NAME_LIMIT:
                errors.append(
                    f"{where}: {column} has {len(row[column])} characters, the limit is {SHORT_NAME_LIMIT}"
                )
        short_names[(row["country"], fold(row["short_name"]))] += 1
    for (country, name), count in sorted(short_names.items()):
        if count > 1:
            errors.append(f"R8: {count} clubs of {country} have the short name {name!r}")
    return errors


def _literal(value: str) -> str:
    return "NULL" if value == "" else "'" + value.replace("'", "''") + "'"


def migration_sql(rows: list[dict[str, str]]) -> str:
    """The text of the data migration: each club that has a short name, with
    the ID of the file. A second run changes nothing (ON CONFLICT)."""
    loaded = sorted((r for r in rows if r["short_name"]), key=lambda r: int(r["id_club"]))
    names = ", ".join(column for column, _ in TABLE_COLUMNS)
    values = ",\n".join(
        f"  ({int(row['id_club'])}, "
        + ", ".join(_literal(row[source]) for _, source in TABLE_COLUMNS)
        + ")"
        for row in loaded
    )
    updates = ",\n".join(f"  {column} = EXCLUDED.{column}" for column, _ in TABLE_COLUMNS)
    return (
        "-- The clubs of tbl_fencing_club (FR-199). Written by\n"
        "-- python/tools/build_club_migration.py from supabase/club_list/fencing_clubs.csv.\n"
        "-- Do not edit this file: correct the club list file and write a new data migration.\n"
        f"-- Clubs: {len(loaded)}. A club that is not active stays not active (bool_active is not written).\n"
        "\n"
        "SET lock_timeout = '2s';\n"
        "\n"
        f"INSERT INTO tbl_fencing_club (id_club, {names}) VALUES\n"
        f"{values}\n"
        "ON CONFLICT (id_club) DO UPDATE SET\n"
        f"{updates};\n"
    )


def newest_data_migration(folder: Path) -> Path | None:
    """The newest data migration of the club table, or None."""
    found = sorted(folder.glob(DATA_MIGRATION))
    return found[-1] if found else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check", action="store_true", help="check the file and the newest data migration"
    )
    mode.add_argument("--write", type=Path, metavar="PATH", help="write the data migration to PATH")
    args = parser.parse_args(argv)

    rows = read_club_list(CLUB_LIST)
    errors = check_club_list(rows)
    for error in errors:
        print(f"ERROR {error}")
    if errors:
        print(f"{CLUB_LIST.name}: {len(errors)} error(s). Nothing is written.")
        return 1
    sql = migration_sql(rows)
    if args.write is not None:
        args.write.write_text(sql, encoding="utf-8")
        print(f"wrote {args.write.name}: {sum(1 for r in rows if r['short_name'])} clubs")
        return 0
    newest = newest_data_migration(MIGRATIONS)
    if newest is None or newest.read_text(encoding="utf-8") != sql:
        print(
            f"ERROR the newest data migration is not the text of {CLUB_LIST.name}: write a new one"
        )
        return 1
    print(f"{CLUB_LIST.name} and {newest.name} agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
