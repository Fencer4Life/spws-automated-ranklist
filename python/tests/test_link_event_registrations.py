"""ENTLINK.07–08 — the ingest writes the fencer into the entry (FR-198).

Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
release 4 (rev 3, signed 2026-12-19). The run records one plan operation,
link_event_registrations, for an event with entries; the database function
fn_link_event_registrations decides the links on each target (pgTAP 164).
All names are invented.
"""

from __future__ import annotations

from typing import Any

from python.pipeline import ingest_cli
from python.pipeline.promotion import plan as pl
from python.pipeline.promotion import refresh as rf


class _Target:
    """A read-only target with the entries of one event, by code."""

    def __init__(self, entries_by_code: dict[str, list[dict]]):
        self.entries_by_code = entries_by_code
        self.linked: list[int] = []

    def fetch_registration_birth_years(self, event_code: str) -> list[dict]:
        return list(self.entries_by_code.get(event_code, []))

    def link_event_registrations(self, id_event: int) -> int:
        self.linked.append(id_event)
        return 1


ENTRY = {"txt_surname": "WZORCOWY", "txt_first_name": "Jan", "int_birth_year": 1970}


class TestTheOperation:
    def test_the_recording_connector_records_one_operation(self) -> None:
        """ENTLINK.07 — the operation names the event and no entry."""
        rec = pl.RecordingConnector(_Target({}), created=[])
        rec.link_event_registrations(7)
        assert rec.ops == [{"op": "link_event_registrations", "id_event": 7}]

    def test_apply_plan_applies_the_operation(self) -> None:
        """ENTLINK.07 — the reference apply calls the connector."""
        target = _Target({})
        pl.apply_plan([{"op": "link_event_registrations", "id_event": 7}], target)
        assert target.linked == [7]


class TestTheIngest:
    def _run(self, entries: dict[str, list[dict]], code: str = "PPW9-2093-2094") -> list[dict]:
        rec = pl.RecordingConnector(_Target(entries), created=[])
        ingest_cli._link_event_registrations(rec, {"id_event": 7, "txt_code": code}, code)
        return rec.ops

    def test_an_event_with_entries_records_the_operation(self) -> None:
        """ENTLINK.07"""
        assert self._run({"PPW9-2093-2094": [ENTRY]}) == [
            {"op": "link_event_registrations", "id_event": 7}
        ]

    def test_an_event_with_no_entry_records_none(self) -> None:
        """ENTLINK.07"""
        assert self._run({}) == []

    def test_two_runs_record_the_same_operation(self) -> None:
        """ENTLINK.07"""
        entries = {"PPW9-2093-2094": [ENTRY]}
        assert self._run(entries) == self._run(entries)

    def test_a_renamed_event_finds_its_entries_under_the_old_code(self) -> None:
        """ENTLINK.07 — Q18 B: the target still holds the old code while the plan is made."""
        rec = pl.RecordingConnector(_Target({"PEW9e-2093-2094": [ENTRY]}), created=[])
        rec.set_event_weapons(7, "PEW9e-2093-2094", "PEW9ef-2093-2094", ["EPEE", "FOIL"])
        ingest_cli._link_event_registrations(
            rec, {"id_event": 7, "txt_code": "PEW9ef-2093-2094"}, "PEW9ef-2093-2094"
        )
        assert rec.ops[-1] == {"op": "link_event_registrations", "id_event": 7}

    def test_a_connector_without_the_write_records_nothing(self) -> None:
        """ENTLINK.07 — a read-only tool connector is left alone."""

        class _NoWrite:
            def fetch_registration_birth_years(self, event_code: str) -> list[dict]:
                del event_code
                return [ENTRY]

        db: Any = _NoWrite()
        ingest_cli._link_event_registrations(db, {"id_event": 7, "txt_code": "X"}, "X")


class TestTheRefresh:
    def test_the_refresh_copies_the_fencer_link(self) -> None:
        """ENTLINK.08 — the copy from PROD carries id_fencer, so a link reaches the target."""
        assert "id_fencer" in rf.REGISTRATION_COLUMNS
        assert "r.id_fencer" in rf.registrations_sql("PPW1-2026-2027")


class TestTheCount:
    def test_promote_gives_the_count_of_linked_entries(self) -> None:
        """ENTLINK.10 — the answer of the apply has the count; promote keeps it and logs it."""
        from python.tests import test_promotion_replay as tr

        lines: list[str] = []
        applier = tr.FakeApplier(
            real={"skipped": False, "writes": 3, "fingerprint": tr.FP, "linked": 2}
        )
        outcome, _ = tr._replay(applier=applier, log=lines.append)
        assert outcome.linked == 2
        assert any("2 entries linked to their fencer" in line for line in lines)

    def test_an_older_apply_with_no_count_gives_zero(self) -> None:
        """ENTLINK.10 — an apply from before the migration has no key linked."""
        from python.tests import test_promotion_replay as tr

        outcome, _ = tr._replay(log=lambda _line: None)
        assert outcome.linked == 0

    def test_the_line_of_the_ingest_gives_the_count(self) -> None:
        """ENTLINK.10 — the applied line of the CERT ingest names the count."""
        from python.pipeline.promotion import cert_apply

        line = cert_apply.applied_line(
            {"writes": 5, "deleted": 0, "linked": 1}, "CERT", "abc", "COMPLETED"
        )
        assert "1 entry linked to its fencer" in line
        assert "0 entries linked" in cert_apply.applied_line(
            {"writes": 5}, "CERT", "abc", "COMPLETED"
        )


class TestTheCountIsKept:
    def test_the_run_record_keeps_the_count(self) -> None:
        """ENTLINK.12 — D1 A: the CERT run record gets the count of the apply."""
        from python.pipeline.promotion.run_record import RunRecord

        class _Db:
            def __init__(self) -> None:
                self.calls: list[tuple[int, int]] = []

            def set_ingest_run_linked(self, run_id: int, linked: int) -> None:
                self.calls.append((run_id, linked))

        db = _Db()
        RunRecord(db, 41).set_linked(2)
        assert db.calls == [(41, 2)]

    def test_a_db_without_the_write_is_left_alone(self) -> None:
        """ENTLINK.12 — a test or tool connector with no such write."""
        from python.pipeline.promotion.run_record import RunRecord

        RunRecord(object(), 41).set_linked(2)

    def test_the_promote_ledger_keeps_the_count(self) -> None:
        """ENTLINK.12 — D1 A: the ledger entry of promote names the count."""
        from python.tests import test_promotion_replay as tr

        ledger = tr.FakeLedger()
        applier = tr.FakeApplier(
            real={"skipped": False, "writes": 3, "fingerprint": tr.FP, "linked": 2}
        )
        tr._replay(applier=applier, ledger=ledger, log=lambda _line: None)
        assert ledger.entries[0][1]["linked"] == 2

    def test_the_staging_report_names_the_count(self) -> None:
        """ENTLINK.12 — D1 A: the staging report has one line with the count."""
        from python.pipeline.plugins.staging_formatter import linked_entries_lines

        assert linked_entries_lines(2) == ["**Entries linked to their fencer (FR-198):** 2"]
        assert linked_entries_lines(None) == []
