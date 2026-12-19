"""PLIST.17–19, 31, 33, 36 — the ingest writes the participation list (FR-196).

Plan doc/plans/participation-list-and-actual-revenue-report-plan-2026-12-19.html,
release 2, with D2 = A of doc/plans/participation-list-source-facts-2026-12-19.html:
the run records the operation only when the registration switch of the event
is on on PROD. On CERT the refresh keeps PROD's switch as a fact
(`fetch_registration_on_prod`); with no fact (PROD in promote, LOCAL as the
mirror of PROD) the switch of the run's own event decides. All names are
invented.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from python.pipeline import content_validation as cv
from python.pipeline import ingest_cli, organizers
from python.pipeline.plugins.staging_formatter import participation_lines
from python.pipeline.promotion import plan as pl
from python.pipeline.promotion.run_record import ListingLog


def _entry(uuid: str, rows) -> cv.Entry:
    return cv.Entry(
        uuid=uuid,
        name=f"V2 Men's épée {uuid}",
        url=f"https://example.test/{uuid}",
        weapon="EPEE",
        gender="M",
        categories=("V2",),
        rows=tuple(rows),
    )


def _report() -> cv.Report:
    rows = [
        cv.Row(name="WZORCOWY Jan", place=1, place_text="1", country="POL"),
        cv.Row(name="PRZYKLAD Adam", place=None, place_text="DNS", country="POL"),
    ]
    return cv.validate([_entry("b", rows)], event_over=True)


def _read(report: Any) -> ingest_cli.EventRead:
    return ingest_cli.EventRead(
        organizers.DOMESTIC,
        kept=[],
        skipped=[],
        unparseable=[],
        listings=[],
        decisions=[],
        overrides=None,
        validation=report,
    )


class _Target:
    """The database that the recorder reads."""

    def __init__(self, on_prod: bool | None) -> None:
        self.on_prod = on_prod

    def fetch_registration_on_prod(self, id_event: int) -> bool | None:
        return self.on_prod

    def fetch_registration_birth_years(self, event_code: str) -> list[dict]:
        return []


def _run(*, own: bool, on_prod: bool | None, report: Any = None) -> tuple[list[dict], ListingLog]:
    rec = pl.RecordingConnector(_Target(on_prod), created=[])
    log = ListingLog()
    event = {"id_event": 7, "txt_code": "PPW9-2093-2094", "bool_use_spws_registration": own}
    ingest_cli._write_participants(rec, event, _read(report or _report()), log)
    return rec.ops, log


class TestTheOperation:
    def test_switch_on_on_prod_records_the_operation(self) -> None:
        """PLIST.17"""
        ops, _ = _run(own=False, on_prod=True)
        assert [op["op"] for op in ops] == ["replace_event_participants"]
        assert ops[0]["id_event"] == 7
        assert [(r["name"], r["mark"]) for r in ops[0]["rows"]] == [
            ("PRZYKLAD Adam", "DNS"),
            ("WZORCOWY Jan", None),
        ]

    def test_a_route_with_no_validation_records_none(self) -> None:
        """PLIST.17 — a route that reads no Fencing Time link has no list."""
        rec = pl.RecordingConnector(_Target(True), created=[])
        event = {"id_event": 7, "txt_code": "PPW9-2093-2094", "bool_use_spws_registration": True}
        ingest_cli._write_participants(rec, event, _read(None), ListingLog())
        assert rec.ops == []

    def test_two_runs_give_the_same_operation(self) -> None:
        """PLIST.18"""
        assert _run(own=True, on_prod=None)[0] == _run(own=True, on_prod=None)[0]

    def test_switch_off_on_prod_records_none_also_with_the_own_switch_on(self) -> None:
        """PLIST.31 — D2 A: PROD decides, whatever the run's own event has."""
        ops, log = _run(own=True, on_prod=False)
        assert ops == []
        assert log.listings()["participation"] == {
            "registration_on_prod": False,
            "line": "no list: registration off on PROD",
        }

    def test_switch_on_on_prod_and_off_here_records_the_operation(self) -> None:
        """PLIST.33 — D2 A: the switch of CERT is off by design."""
        ops, _ = _run(own=False, on_prod=True)
        assert len(ops) == 1

    def test_with_no_fact_the_own_switch_decides(self) -> None:
        """PLIST.33 — PROD in promote and LOCAL as its mirror keep no fact."""
        assert len(_run(own=True, on_prod=None)[0]) == 1
        assert _run(own=False, on_prod=None)[0] == []


class TestTheRunRecord:
    def test_the_run_record_has_the_counts_and_no_name(self) -> None:
        """PLIST.19"""
        _, log = _run(own=True, on_prod=True)
        rec = log.listings()["participation"]
        assert rec == {
            "registration_on_prod": True,
            "weapons": {
                "EPEE": {
                    "names": 2,
                    "pairs": 2,
                    "counted": 1,
                    "dns": 1,
                    "excluded": 0,
                    "scratched": 0,
                }
            },
        }
        assert "WZORCOWY" not in repr(rec) and "PRZYKLAD" not in repr(rec)


class TestTheStagingReport:
    def test_one_line_for_each_weapon(self) -> None:
        """PLIST.36"""
        lines = participation_lines(
            {
                "registration_on_prod": True,
                "weapons": {
                    "EPEE": {
                        "names": 2,
                        "pairs": 2,
                        "counted": 1,
                        "dns": 1,
                        "excluded": 0,
                        "scratched": 1,
                    }
                },
            }
        )
        assert lines == [
            "**Participation list (FR-196):**",
            "- EPEE: 2 names from the API, 2 pairs, 1 counted, 1 DNS, 0 EXCLUDED, 1 scratched",
        ]

    def test_the_line_when_the_registration_is_off(self) -> None:
        """PLIST.36"""
        assert participation_lines(
            {"registration_on_prod": False, "line": "no list: registration off on PROD"}
        ) == ["**Participation list (FR-196):** no list: registration off on PROD"]
        assert participation_lines(None) == []

    def test_PLIST_40_the_counts_have_the_scratched_pairs(self) -> None:
        """PLIST.40 — rev 4."""
        scratched = cv.Row(name="WYCOFANY Jan", place=None, place_text="Scratched", country="POL")
        entry = replace(
            _entry("b", [cv.Row(name="WZORCOWY Jan", place=1, place_text="1", country="POL")]),
            no_result_rows=(scratched,),
        )
        report = cv.validate([entry], event_over=True)
        _, log = _run(own=True, on_prod=True, report=report)
        assert log.listings()["participation"]["weapons"]["EPEE"]["scratched"] == 1


class TestTheIngestNamesThePools:
    def test_a_pool_round_gives_no_category_before_a_bracket(self) -> None:
        """PLIST.45 (I13) — the ingest tells the builder which entries are pool
        rounds (the verdict of the content validation), so a pool with the name
        of one category does not give its category before a bracket."""
        pool = cv.Entry(
            uuid="p",
            name="V1 Men's épée",
            url="https://example.test/p",
            weapon="EPEE",
            gender=None,
            categories=("V1",),
            rows=(cv.Row(name="MLODY Jan", place=3, place_text="3", country="POL"),),
        )
        bracket = cv.Entry(
            uuid="b",
            name="V0 Men's épée direct",
            url="https://example.test/b",
            weapon="EPEE",
            gender="M",
            categories=("V0",),
            rows=(cv.Row(name="MLODY Jan", place=1, place_text="1", country="POL"),),
        )
        report = cv.Report(
            verdicts=[cv.Verdict(entry=pool, kind=cv.POOL_ROUND), cv.Verdict(entry=bracket)]
        )
        ops, _ = _run(own=True, on_prod=True, report=report)
        rows = next(o for o in ops if o["op"] == "replace_event_participants")["rows"]
        assert [r["category"] for r in rows] == ["V0"]
