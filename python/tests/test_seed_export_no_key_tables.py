"""SEEDKEY.01: the PROD seed file never holds a key table.

The repository is public, and the export writes the PROD seed file into it
(``python/pipeline/export_seed.py``). The export names each table that it reads.
A key table (the revenue forecast key, the letter key of FR-205) must not be one
of them: a key in a public file opens a private page.

Plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3, note N1.
"""

from pathlib import Path

EXPORT = Path(__file__).resolve().parents[1] / "pipeline" / "export_seed.py"
KEY_TABLES = ("tbl_event_report_token", "tbl_event_letter_token")


def test_seedkey_01_export_names_no_key_table() -> None:
    source = EXPORT.read_text(encoding="utf-8")
    assert "tbl_event" in source, "the guard reads the export module"
    for table in KEY_TABLES:
        assert table not in source, f"{table} must stay out of the PROD seed export"
