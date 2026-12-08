"""The daily size check of CERT and PROD (D9).

Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
signed by the user in chat on 8 Dec 2026. Release 3.
Tests: python/tests/test_db_size_check.py (AUDSZ.29-31),
supabase/tests/154_audit_log_size_check.sql (AUDSZ.28).

The Supabase Free plan counts the databases of all projects of the
organization together, CERT and PROD, against 0.5 GB (D1). Each day the
workflow event-close.yml reads fn_size_report of each environment and sends one
Telegram message if a value is above its limit:

1. the databases of CERT and PROD together are above limit_db_mb,
2. the files of CERT and PROD together are above limit_files_mb,
3. one environment wrote more than limit_audit_day_kb of audit rows in one day.

The limits are in tbl_audit_archive_config of PROD. MB and kB are 1,000,000
and 1,000 bytes, as the Usage page counts.

Example:
  python -m python.tools.db_size_check
"""

from __future__ import annotations

import os
import sys
from typing import Any, Protocol

MB = 1_000_000
KB = 1_000


class Notifier(Protocol):
    def warning(self, message: str) -> None: ...


def evaluate(cert: dict, prod: dict) -> list[str]:
    """One line for each limit that a value passes. The limits come from PROD."""
    breaches: list[str] = []
    db_mb = (int(cert["db_bytes"]) + int(prod["db_bytes"])) / MB
    if db_mb > prod["limit_db_mb"]:
        breaches.append(
            f"Databases CERT + PROD: {db_mb:.0f} MB, above the limit of {prod['limit_db_mb']} MB "
            f"(the Free plan stops at 500 MB)."
        )
    files_mb = (int(cert["files_bytes"]) + int(prod["files_bytes"])) / MB
    if files_mb > prod["limit_files_mb"]:
        breaches.append(
            f"Files CERT + PROD: {files_mb:.0f} MB, above the limit of {prod['limit_files_mb']} MB "
            f"(the Free plan stops at 1 GB)."
        )
    for name, report in (("CERT", cert), ("PROD", prod)):
        day_kb = int(report["audit_day_bytes"]) / KB
        if day_kb > prod["limit_audit_day_kb"]:
            breaches.append(
                f"Audit rows of the last day on {name}: {day_kb:.0f} kB in "
                f"{report['audit_day_rows']} rows, above the limit of {prod['limit_audit_day_kb']} kB."
            )
    return breaches


def check(cert: dict, prod: dict, notifier: Notifier) -> list[str]:
    """Evaluate, and send one Telegram message for all the limits passed."""
    breaches = evaluate(cert, prod)
    if breaches:
        notifier.warning("Database size check:\n" + "\n".join(f"• {b}" for b in breaches))
    return breaches


def _report(url: str, key: str) -> dict:
    from python.pipeline.db_connector import make_supabase_client

    data: Any = make_supabase_client(url, key).rpc("fn_size_report", {}).execute().data
    return dict(data)


def main() -> int:
    from python.pipeline.notifications import TelegramNotifier

    cert = _report(os.environ["SUPABASE_CERT_URL"], os.environ["SUPABASE_CERT_KEY"])
    prod = _report(os.environ["SUPABASE_PROD_URL"], os.environ["SUPABASE_PROD_KEY"])
    notifier = TelegramNotifier(
        os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    )
    breaches = check(cert, prod, notifier)
    print(
        f"Databases CERT + PROD: {(cert['db_bytes'] + prod['db_bytes']) / MB:.1f} MB "
        f"(limit {prod['limit_db_mb']} MB). Files: {(cert['files_bytes'] + prod['files_bytes']) / MB:.1f} MB "
        f"(limit {prod['limit_files_mb']} MB). Audit rows of the last day: "
        f"CERT {cert['audit_day_bytes'] / KB:.0f} kB, PROD {prod['audit_day_bytes'] / KB:.0f} kB "
        f"(limit {prod['limit_audit_day_kb']} kB)."
    )
    print(f"{len(breaches)} limit(s) passed." if breaches else "No limit passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
