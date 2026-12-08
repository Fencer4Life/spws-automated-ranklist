"""AUDSZ.29–31 — the daily size check and the monthly move.

Plan doc/plans/db-size-audit-log-analysis-and-remedy-2026-12-08.html rev 2,
signed by the user in chat on 8 Dec 2026. Release 3: D7 (a monthly move at the
days of one configuration row) and D9 (a daily check with three limits). The
reports are invented numbers, in the shape of fn_size_report (migration
20261209000003). MB is 1,000,000 bytes, as the Supabase Usage page counts.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from python.tools import audit_archive as aa
from python.tools import db_size_check as sc

ROOT = Path(__file__).resolve().parents[2]
MB = 1_000_000


def _report(db_mb: float = 80, files_mb: float = 3, day_kb: float = 50, **limits) -> dict:
    return {
        "db_bytes": int(db_mb * MB),
        "files_bytes": int(files_mb * MB),
        "audit_day_bytes": int(day_kb * 1000),
        "audit_day_rows": 40,
        "keep_days": 90,
        "limit_db_mb": limits.get("limit_db_mb", 250),
        "limit_files_mb": limits.get("limit_files_mb", 500),
        "limit_audit_day_kb": limits.get("limit_audit_day_kb", 2000),
    }


class FakeNotifier:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, message: str) -> None:
        self.warnings.append(message)


def test_AUDSZ_29a_below_each_limit_no_message():
    """AUDSZ.29a — below the three limits the check sends nothing."""
    notifier = FakeNotifier()
    assert sc.check(_report(88), _report(70), notifier) == []
    assert notifier.warnings == []


def test_AUDSZ_29b_the_sum_of_the_two_databases_counts():
    """AUDSZ.29b — limit 1 is on CERT + PROD together: 150 + 120 MB is above 250 MB,
    although each database alone is below it (D1)."""
    breaches = sc.evaluate(_report(150), _report(120))
    assert len(breaches) == 1
    assert "270" in breaches[0] and "250" in breaches[0]


def test_AUDSZ_29c_the_files_limit():
    """AUDSZ.29c — limit 2: the files of CERT and PROD together above 500 MB."""
    breaches = sc.evaluate(_report(files_mb=300), _report(files_mb=250))
    assert len(breaches) == 1 and "500" in breaches[0]


def test_AUDSZ_29d_one_day_of_audit_rows_names_its_environment():
    """AUDSZ.29d — limit 3: one day wrote more than 2 MB of audit rows on CERT."""
    breaches = sc.evaluate(_report(day_kb=2500), _report())
    assert len(breaches) == 1 and "CERT" in breaches[0] and "PROD" not in breaches[0]


def test_AUDSZ_29e_three_limits_one_message():
    """AUDSZ.29e — three limits passed at once give one Telegram message with three lines."""
    notifier = FakeNotifier()
    breaches = sc.check(_report(200, 300, 2500), _report(100, 300), notifier)
    assert len(breaches) == 3
    assert len(notifier.warnings) == 1
    assert all(b in notifier.warnings[0] for b in breaches)


def test_AUDSZ_29f_the_limits_come_from_the_prod_row():
    """AUDSZ.29f — the limits are in the configuration row of PROD, not in the code."""
    assert sc.evaluate(_report(60), _report(60, limit_db_mb=100)) != []
    assert sc.evaluate(_report(60, limit_db_mb=100), _report(60)) == []


class _KeepDaysDb:
    def __init__(self, days: int) -> None:
        self.days = days

    def rpc(self, name: str, params: dict):
        assert name == "fn_audit_archive_keep_days" and params == {}
        days = self.days

        class _Call:
            def execute(self):
                class _Resp:
                    data = days

                return _Resp()

        return _Call()


def test_AUDSZ_30_the_move_reads_its_days_from_the_row():
    """AUDSZ.30 — without --days, the monthly move takes the days of the
    configuration row (D7); with --days, the number given."""
    assert aa.resolve_days(_KeepDaysDb(45), None) == 45
    assert aa.resolve_days(_KeepDaysDb(45), 10) == 10


def _event_close_job() -> dict:
    spec = yaml.safe_load((ROOT / ".github/workflows/event-close.yml").read_text(encoding="utf-8"))
    return spec["jobs"]["audit"]


def test_AUDSZ_31_event_close_checks_each_day_and_moves_on_the_first():
    """AUDSZ.31 — the daily workflow event-close.yml runs the size check each day,
    and the move on CERT and PROD only on the first day of a month."""
    job = _event_close_job()
    text = "\n".join(
        str(step.get("run", "")) + "\n" + "\n".join(map(str, (step.get("env") or {}).values()))
        for step in job["steps"]
    )
    assert "python -m python.tools.db_size_check" in text
    assert "python -m python.tools.audit_archive --target storage archive --apply" in text
    assert '"$(date -u +%d)" = "01"' in text
    for secret in (
        "SUPABASE_CERT_URL",
        "SUPABASE_CERT_SERVICE_ROLE_KEY",
        "SUPABASE_PROD_URL",
        "SUPABASE_PROD_SERVICE_ROLE_KEY",
    ):
        assert secret in text
