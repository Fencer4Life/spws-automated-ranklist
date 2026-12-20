"""PROMO.REFRESH.01–28 — CERT starts from PROD's master data with identical fencer ids.

ADR-108 §2–§3. The administrator's rule: the fencer id is the same on LOCAL, CERT
and PROD, and nothing is guessed. `python.pipeline.promotion.refresh`:

  - pairs every target fencer with its PROD row, per folded surname and first
    name: one fencer of the name on each side is the same person; namesakes are
    paired only by an equal confirmed birth year; a name only on PROD is created
    at PROD's id; a name only on the target is deleted when nothing refers to it;
    anything else stops the refresh before it writes, listed for a decision that
    is recorded in doc/overrides/fencer-alignment.yaml;
  - reads PROD only inside read-only transactions;
  - writes only LOCAL or CERT, through fn_align_fencers_to,
    fn_replace_event_registrations and fn_copy_event_result_links (CALURL.20,
    the event's results links from PROD), with a database dry run first;
  - drains the target's recompute queue to empty, then re-reads the roster and
    requires it to equal PROD's.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from python.pipeline.promotion import refresh as rf


def _f(
    id_fencer, surname, first, by, *, estimated=False, gender="M", aliases=None, nat="PL", club=None
):
    return {
        "id_fencer": id_fencer,
        "txt_surname": surname,
        "txt_first_name": first,
        "int_birth_year": by,
        "bool_birth_year_estimated": estimated,
        "enum_gender": gender,
        "txt_nationality": nat,
        "txt_club": club,
        "json_name_aliases": aliases,
        "json_revoked_aliases": [],
        "json_user_confirmed_aliases": [],
        "ts_created": "2026-01-01T00:00:00+00:00",
        "ts_updated": "2026-01-01T00:00:00+00:00",
    }


def _ids(pairs):
    return {(p.cert_id, p.prod_id) for p in pairs}


class TestPairing:
    def test_one_fencer_of_a_name_on_each_side_is_the_same_person(self):
        """PROMO.REFRESH.01 — whatever the ids and birth years; diacritics fold."""
        target = [_f(37, "CHUDY", "Tomasz", 1980), _f(5, "BARANSKI", "Lukasz", 1970)]
        prod = [_f(38, "CHUDY", "Tomasz", 1977), _f(6, "BARAŃSKI", "Łukasz", 1970)]
        plan = rf.pair_rosters(target, prod, references={})
        assert plan.ready
        assert _ids(plan.pairs) == {(37, 38), (5, 6)}
        assert {p.rule for p in plan.pairs} == {"one_each"}

    def test_namesakes_pair_by_an_equal_confirmed_birth_year(self):
        """PROMO.REFRESH.02 — the two KRAWCZYK Paweł, under each other's ids."""
        target = [_f(355, "KRAWCZYK", "Paweł", 1989), _f(356, "KRAWCZYK", "Paweł", 1954)]
        prod = [_f(354, "KRAWCZYK", "Paweł", 1989), _f(355, "KRAWCZYK", "Paweł", 1954)]
        plan = rf.pair_rosters(target, prod, references={355: 3, 356: 9})
        assert plan.ready
        assert _ids(plan.pairs) == {(355, 354), (356, 355)}
        assert {p.rule for p in plan.pairs} == {"namesake_birth_year"}

    def test_namesakes_the_birth_year_does_not_decide_stop_the_refresh(self):
        """PROMO.REFRESH.03 — an estimated year, or no equal year, is never a match."""
        target = [_f(1, "NOWAK", "Jan", 1970, estimated=True), _f(2, "NOWAK", "Jan", 1980)]
        prod = [_f(1, "NOWAK", "Jan", 1970), _f(2, "NOWAK", "Jan", 1981)]
        plan = rf.pair_rosters(target, prod, references={1: 1, 2: 1})
        assert not plan.ready
        assert plan.pairs == ()
        assert {(u.side, u.id_fencer) for u in plan.unpaired} == {
            ("target", 1),
            ("target", 2),
            ("prod", 1),
            ("prod", 2),
        }

    def test_a_leftover_namesake_on_one_side_only_is_created_or_deleted(self):
        """PROMO.REFRESH.04 — leftovers on one side cannot be anyone on the other.

        A PROD namesake left over while every target namesake is paired is a new
        person, created at PROD's id. Leftovers on both sides might be the same
        person under different years, so they stop the refresh.
        """
        target = [_f(10, "MŁYNEK", "Janusz", 1951)]
        prod = [_f(197, "MŁYNEK", "Janusz", 1951), _f(356, "MŁYNEK", "Janusz", 1984)]
        plan = rf.pair_rosters(target, prod, references={10: 4})
        assert plan.ready
        assert _ids(plan.pairs) == {(10, 197)}
        assert plan.creates == (356,)

        target = [_f(10, "MŁYNEK", "Janusz", 1951), _f(11, "MŁYNEK", "Janusz", 1985)]
        plan = rf.pair_rosters(target, prod, references={10: 4, 11: 1})
        assert not plan.ready
        assert {(u.side, u.id_fencer) for u in plan.unpaired} == {("target", 11), ("prod", 356)}

    def test_a_name_only_on_prod_is_created_at_prods_id(self):
        """PROMO.REFRESH.05"""
        plan = rf.pair_rosters([], [_f(368, "NOWA", "Ewa", 1990, gender="F")], references={})
        assert plan.ready
        assert plan.creates == (368,)

    def test_a_name_only_on_the_target_is_deleted_only_when_nothing_refers_to_it(self):
        """PROMO.REFRESH.06"""
        plan = rf.pair_rosters([_f(400, "TESTOWY", "Test", 1970)], [], references={})
        assert plan.ready
        assert plan.deletes == (400,)

        plan = rf.pair_rosters([_f(400, "TESTOWY", "Test", 1970)], [], references={400: 2})
        assert not plan.ready
        assert plan.unpaired[0].side == "target"
        assert "2" in plan.unpaired[0].why


class TestRecordedDecisions:
    def test_a_recorded_pair_holds_only_while_the_target_row_still_matches(self, tmp_path: Path):
        """PROMO.REFRESH.07 — a name corrected on PROD, paired by a written decision.

        Target ids change after an alignment, so each record names the target row
        by id and identity; a record that no longer matches stops the refresh.
        """
        target = [_f(41, "KOWALSKY", "Jan", 1970)]
        prod = [_f(42, "KOWALSKI", "Jan", 1970)]
        assert not rf.pair_rosters(target, prod, references={41: 3}).ready

        recorded = (
            rf.RecordedPair(
                cert_id=41, surname="KOWALSKY", first_name="Jan", birth_year=1970, prod_id=42
            ),
        )
        plan = rf.pair_rosters(target, prod, references={41: 3}, recorded=recorded)
        assert plan.ready
        assert {(p.cert_id, p.prod_id, p.rule) for p in plan.pairs} == {(41, 42, "recorded")}

        stale = (
            rf.RecordedPair(
                cert_id=41, surname="KOWALSKY", first_name="Jan", birth_year=1971, prod_id=42
            ),
        )
        plan = rf.pair_rosters(target, prod, references={41: 3}, recorded=stale)
        assert not plan.ready
        assert any("no longer matches" in u.why for u in plan.unpaired)

    def test_the_decisions_file_holds_complete_pair_entries_only(self, tmp_path: Path):
        """PROMO.REFRESH.08"""
        good = tmp_path / "fencer-alignment.yaml"
        good.write_text(
            "pair:\n  - {cert_id: 41, surname: KOWALSKY, first_name: Jan, birth_year: 1970, prod_id: 42}\n"
        )
        assert rf.load_recorded_pairs(good) == (
            rf.RecordedPair(
                cert_id=41, surname="KOWALSKY", first_name="Jan", birth_year=1970, prod_id=42
            ),
        )
        assert rf.load_recorded_pairs(tmp_path / "missing.yaml") == ()

        for bad in (
            "merge:\n  - {cert_id: 1}\n",
            "pair:\n  - {cert_id: 41, surname: KOWALSKY, prod_id: 42}\n",
            "pair: 7\n",
        ):
            good.write_text(bad)
            with pytest.raises(rf.RefreshError):
                rf.load_recorded_pairs(good)


class TestPayloadAndReport:
    def test_the_payload_covers_every_paired_fencer_and_prods_whole_roster(self):
        """PROMO.REFRESH.09"""
        target = [_f(1, "A", "A", 1970), _f(2, "B", "B", 1971), _f(9, "Z", "Z", 1972)]
        prod = [_f(1, "A", "A", 1970), _f(3, "B", "B", 1971), _f(4, "C", "C", 1973)]
        plan = rf.pair_rosters(target, prod, references={})
        payload = plan.payload(prod, prod_sequence=370)
        assert sorted((p["cert_id"], p["prod_id"]) for p in payload["p_pairs"]) == [(1, 1), (2, 3)]
        assert payload["p_prod_roster"] == prod
        assert payload["p_deletes"] == [9]
        assert payload["p_prod_sequence"] == 370

    def test_the_report_counts_and_names_what_will_change(self):
        """PROMO.REFRESH.10"""
        target = [
            _f(37, "CHUDY", "Tomasz", 1980),
            _f(1, "STAŁY", "Adam", 1970),
            _f(400, "TESTOWY", "Test", 1970),
            _f(77, "NOWAK", "Jan", 1970, estimated=True),
            _f(78, "NOWAK", "Jan", 1980),
        ]
        prod = [
            _f(38, "CHUDY", "Tomasz", 1977),
            _f(1, "STAŁY", "Adam", 1970),
            _f(368, "NOWA", "Ewa", 1990, gender="F"),
            _f(77, "NOWAK", "Jan", 1970),
            _f(78, "NOWAK", "Jan", 1981),
        ]
        plan = rf.pair_rosters(target, prod, references={77: 1, 78: 1})
        report = rf.describe(plan, target, prod)
        assert report.counts == {
            "target_fencers": 5,
            "prod_fencers": 5,
            "paired": 2,
            "renumbered": 1,
            "same_id": 1,
            "created": 1,
            "deleted": 1,
            "values_changed": 1,
            "unpaired": 4,
        }
        text = "\n".join(report.lines)
        assert "37 → 38" in text and "chudy tomasz" in text.lower()
        assert "int_birth_year: target 1980, PROD 1977" in text
        assert "NOWAK Jan" in text


class _FakeTransport:
    """Answers each query by the first key found in it; records every statement."""

    def __init__(
        self,
        answers: dict[str, Any],
        *,
        read_only: bool = False,
        errors: dict[str, str] | None = None,
    ):
        self.answers = answers
        self.read_only = read_only
        self.errors = errors or {}
        self.sql: list[str] = []

    def fetch_json(self, sql: str) -> Any:
        self.sql.append(sql)
        for key, message in self.errors.items():
            if key in sql:
                raise rf.SqlError(message)
        for key, value in self.answers.items():
            if key in sql:
                return value
        raise AssertionError(f"unexpected query: {sql[:120]}")


class TestTransports:
    def test_prod_is_read_only_inside_a_read_only_transaction(self):
        """PROMO.REFRESH.11 — the database itself refuses a write on PROD.

        The Management API returns the SELECT's rows from inside
        BEGIN TRANSACTION READ ONLY … COMMIT, and PostgreSQL refuses any write
        there (probed on PROD with a temp table, 3 Oct 2026).
        """
        with pytest.raises(rf.RefreshError):
            rf.ProdReader(_FakeTransport({}, read_only=False))

        sent: list[str] = []

        class _Resp:
            status_code = 200
            text = ""

            def json(self):
                return [{"j": [1]}]

        def post(url, headers, json):  # noqa: A002
            sent.append(json["query"])
            return _Resp()

        t = rf.ManagementTransport("ref", "token", read_only=True, post=post)
        assert t.fetch_json("SELECT 1 AS j") == [1]
        assert sent == ["BEGIN TRANSACTION READ ONLY; SELECT 1 AS j; COMMIT;"]

    def test_only_local_and_cert_can_be_written(self):
        """PROMO.REFRESH.12"""
        for name in ("prod", "PROD", "staging"):
            with pytest.raises(rf.RefreshError):
                rf.TargetDb(name, _FakeTransport({}))
        assert rf.TargetDb("cert", _FakeTransport({})).name == "cert"

    def test_registrations_are_read_without_hash_token_or_consent(self):
        """PROMO.REFRESH.17 — what PROD sends is only what the ingestion reads."""
        sql = rf.registrations_sql("PPW1-2026-2027")
        for never in ("txt_email_hash", "uuid_edit_token", "ts_consent", "txt_consent_version"):
            assert never not in sql
        for column in (
            "txt_surname",
            "txt_first_name",
            "enum_gender",
            "int_birth_year",
            "arr_weapons",
            "txt_ftl_name",
            "txt_club",
            "id_fencer",
        ):
            assert column in sql

    def test_club_20_the_copy_reads_the_club_of_the_entry(self):
        """CLUB.20 (FR-199) — the PROD → CERT copy carries the club ID of the
        entry. A club has the same ID in each environment, because the ID comes
        from the club list file. The consent stamp stays on PROD."""
        assert "id_club" in rf.REGISTRATION_COLUMNS
        sql = rf.registrations_sql("PPW1-2026-2027")
        assert "'id_club', r.id_club" in sql
        assert "txt_consent_version" not in sql

    def test_rfctry_21_the_copy_reads_the_declared_country(self):
        """RFCTRY.21 (FR-169) — the PROD → CERT copy carries the entry's country."""
        assert "txt_country" in rf.REGISTRATION_COLUMNS
        assert "r.txt_country" in rf.registrations_sql("PPW1-2026-2027")

    def test_rfac_34_the_copy_reads_how_the_name_arrived(self):
        """RFAC.34 (FR-173, I28) — the PROD → CERT copy carries how the entry's name arrived."""
        assert "txt_name_source" in rf.REGISTRATION_COLUMNS
        assert "r.txt_name_source" in rf.registrations_sql("PPW1-2026-2027")

    def test_an_event_code_is_an_exact_code(self):
        """PROMO.REFRESH.18 — nothing but a code reaches the SQL text."""
        for bad in ("PPW1'; DROP TABLE tbl_fencer; --", "PPW1 2026", "", "PPW1%"):
            with pytest.raises(rf.RefreshError):
                rf.registrations_sql(bad)

    def test_the_database_dry_run_answer_is_read_as_a_summary(self):
        """PROMO.REFRESH.19 — ALIGN_DRY_RUN_OK carries the summary; anything else fails."""
        summary = {
            "renumbered": 344,
            "created": 0,
            "deleted": 0,
            "values_changed": 10,
            "sequence": 367,
        }
        ok = _FakeTransport(
            {}, errors={"fn_align_fencers_to": f"ERROR:  ALIGN_DRY_RUN_OK {json.dumps(summary)}"}
        )
        assert (
            rf.TargetDb("cert", ok).align(
                {"p_pairs": [], "p_prod_roster": [], "p_deletes": [], "p_prod_sequence": 1},
                dry_run=True,
            )
            == summary
        )
        bad = _FakeTransport({}, errors={"fn_align_fencers_to": "ERROR:  ALIGN_UNPAIRED: 400"})
        with pytest.raises(rf.RefreshError, match="ALIGN_UNPAIRED: 400"):
            rf.TargetDb("cert", bad).align(
                {"p_pairs": [], "p_prod_roster": [], "p_deletes": [], "p_prod_sequence": 1},
                dry_run=True,
            )

    def test_the_drain_runs_only_against_the_target(self):
        """PROMO.REFRESH.20 — the queue drained is the target's, never PROD's."""
        rf.check_drain_target("local", "http://127.0.0.1:54321")
        rf.check_drain_target("cert", f"https://{rf.CERT_REF}.supabase.co")
        for target, url in (
            ("cert", f"https://{rf.PROD_REF}.supabase.co"),
            ("local", f"https://{rf.CERT_REF}.supabase.co"),
            ("cert", ""),
        ):
            with pytest.raises(rf.RefreshError):
                rf.check_drain_target(target, url)


def _world(target_rows, prod_rows, *, refs=None, after=None, waiting=None):
    prod = _FakeTransport(
        {
            "p.id_event = e.id_prior_event": [
                {"code": "PEW5efs-2026-2027", "prior": "PEW6efs-2025-2026"}
            ],
            "FROM tbl_fencer f": prod_rows,
            "tbl_fencer_id_fencer_seq": 367,
            "FROM tbl_event e WHERE e.txt_code": {
                "url_event": "https://www.fencingtimelive.com/tournaments/eventSchedule/B5472ECF655843AA8065B6DF3FFAEFD8#today",
                "url_event_2": None,
                "url_event_3": None,
                "url_event_4": None,
                "url_event_5": None,
            },
            "FROM tbl_registration": [
                {
                    "txt_surname": "CHUDY",
                    "txt_first_name": "Tomasz",
                    "enum_gender": "M",
                    "int_birth_year": 1977,
                    "arr_weapons": ["EPEE"],
                    "txt_ftl_name": None,
                    "txt_club": None,
                    "id_fencer": 38,
                }
            ],
            # PLIST.32 (FR-196, D2 A): the switch of the event on PROD.
            "bool_use_spws_registration, FALSE)) AS j FROM tbl_event": True,
        },
        read_only=True,
    )
    rosters = [target_rows, after if after is not None else prod_rows]

    class _Target(_FakeTransport):
        def fetch_json(self, sql: str) -> Any:
            if "FROM tbl_fencer f" in sql:
                self.sql.append(sql)
                return rosters.pop(0)
            return super().fetch_json(sql)

    target = _Target(
        {
            "pg_constraint": [{"tbl": "tbl_result", "col": "id_fencer"}],
            "AS n FROM": refs or {},
            "fn_replace_event_registrations": {"deleted": 8, "inserted": 1},
            "fn_copy_event_result_links": {"changed": True},
            "fn_fill_event_prior_events": {
                "filled": [{"code": "PEW5efs-2026-2027", "prior": "PEW6efs-2025-2026"}],
                "different": [],
                "not_filled": [],
            },
            "fn_fencers_made_by_ingest": waiting or [],
            "fn_set_event_registration_on_prod": {"event": "PEW5efs-2026-2027", "on_prod": True},
            "fn_align_fencers_to(": {
                "renumbered": 1,
                "created": 0,
                "deleted": 0,
                "values_changed": 1,
                "sequence": 367,
            },
        },
        errors={"p_dry_run => true": 'ERROR:  ALIGN_DRY_RUN_OK {"renumbered": 1}'},
    )
    return rf.ProdReader(prod), rf.TargetDb("local", target), target


class TestRun:
    def test_an_unpaired_fencer_stops_before_any_write(self):
        """PROMO.REFRESH.13"""
        prod, target, t = _world([_f(400, "TESTOWY", "Test", 1970)], [], refs={"400": 2})
        out = rf.run_refresh(prod, target, mode="apply", event_code="PPW1-2026-2027")
        assert out.status == "stopped_unpaired"
        assert not any("fn_align_fencers_to" in s or "fn_replace_event" in s for s in t.sql)

    def test_plan_mode_only_reads(self):
        """PROMO.REFRESH.14 — the report for a sign-off, before the function exists."""
        prod, target, t = _world(
            [_f(37, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(prod, target, mode="plan")
        assert out.status == "planned"
        assert out.report.counts["renumbered"] == 1
        assert not any("fn_" in s for s in t.sql)

    def test_dry_run_mode_runs_the_database_dry_run_only(self):
        """PROMO.REFRESH.15"""
        prod, target, t = _world(
            [_f(37, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(prod, target, mode="dry-run")
        assert out.status == "dry_run"
        assert out.align_summary == {"renumbered": 1}
        assert [s for s in t.sql if "fn_" in s and "p_dry_run => false" in s] == []
        assert not any("fn_replace_event_registrations" in s for s in t.sql)

    def test_apply_aligns_copies_registrations_drains_and_verifies(self):
        """PROMO.REFRESH.16 — and a roster that still differs afterwards fails loudly."""
        drained: list[int] = []

        def drain():
            drained.append(1)
            return [12] if len(drained) == 1 else []

        prod, target, t = _world(
            [_f(37, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(prod, target, mode="apply", event_code="PPW1-2026-2027", drain=drain)
        assert out.status == "applied"
        calls = [s for s in t.sql if "fn_" in s]
        assert "p_dry_run => true" in calls[0] and "p_dry_run => false" in calls[1]
        assert "fn_replace_event_registrations('PPW1-2026-2027'" in calls[2]
        assert len(drained) == 2
        assert out.registrations == {"deleted": 8, "inserted": 1}

        prod, target, _ = _world(
            [_f(37, "CHUDY", "Tomasz", 1980)],
            [_f(38, "CHUDY", "Tomasz", 1977)],
            after=[_f(38, "CHUDY", "Tomasz", 1980)],
        )
        with pytest.raises(rf.RefreshError, match="int_birth_year"):
            rf.run_refresh(prod, target, mode="apply", drain=lambda: [])

    def test_the_automatic_refresh_stops_before_renumbering_anyone(self):
        """ROUTE.REFRESH.01 (ADR-113 Q4 A) `ingest` runs the refresh first and
        applies it on its own only when nobody is renumbered; a renumbering
        waits for the administrator's sign-off (ADR-108 §2), nothing written."""
        prod, target, t = _world(
            [_f(37, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(
            prod, target, mode="apply", event_code="MSW-2026-2027", refuse_renumbering=True
        )
        assert out.status == "stopped_renumbering"
        assert not any("fn_align_fencers_to" in s or "fn_replace_event" in s for s in t.sql)

    def test_the_automatic_refresh_applies_values_without_renumbering(self):
        """ROUTE.REFRESH.02 the same ids on both sides: PROD's values are
        copied and the event's registrations replaced, as a manual apply does."""
        prod, target, t = _world(
            [_f(38, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(
            prod,
            target,
            mode="apply",
            event_code="MSW-2026-2027",
            drain=lambda: [],
            refuse_renumbering=True,
        )
        assert out.status == "applied"
        assert any("p_dry_run => false" in s for s in t.sql)

    def test_the_cli_auto_flag_exits_3_on_a_renumbering(self, monkeypatch, tmp_path):
        """ROUTE.REFRESH.03 `--auto` is the flag ingest-event.yml passes."""
        out = rf.RefreshOutcome("stopped_renumbering", MagicMock(), rf.Report({}, []))
        seen = {}

        def fake_run(*a, **k):
            seen.update(k)
            return out

        monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "x")
        monkeypatch.setenv("SUPABASE_URL", f"https://{rf.CERT_REF}.supabase.co")
        monkeypatch.setattr(rf, "run_refresh", fake_run)
        monkeypatch.setattr(rf, "ManagementTransport", MagicMock())
        code = rf.main(
            [
                "--target",
                "cert",
                "--mode",
                "apply",
                "--event",
                "MSW-2026-2027",
                "--snapshot",
                str(tmp_path / "s.json"),
                "--auto",
            ]
        )
        assert code == 3 and seen["refuse_renumbering"] is True


class TestResultLinks:
    """CALURL.20 (D2 A, ADR-117 amendment): the refresh `ingest` runs first
    also copies the event's results links (URL wyników) from PROD, so a plain
    `ingest <code>` reads the link an administrator set in PROD's Admin."""

    def test_apply_copies_the_events_results_links_after_the_registrations(self):
        """CALURL.20"""
        prod, target, t = _world(
            [_f(38, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(
            prod, target, mode="apply", event_code="PPS1f-2026-2027", drain=lambda: []
        )
        assert out.status == "applied"
        calls = [s for s in t.sql if "fn_" in s]
        assert "fn_replace_event_registrations('PPS1f-2026-2027'" in calls[2]
        assert "fn_copy_event_result_links('PPS1f-2026-2027'" in calls[3]
        assert (
            "https://www.fencingtimelive.com/tournaments/eventSchedule/B5472ECF655843AA8065B6DF3FFAEFD8#today"
            in calls[3]
        )
        assert out.result_links == {"changed": True}

    def test_without_an_event_or_a_write_nothing_is_copied(self):
        """CALURL.20: plan, dry run, a stopped refresh and an apply without
        an event copy no link."""
        for mode, event in (
            ("plan", "PPS1f-2026-2027"),
            ("dry-run", "PPS1f-2026-2027"),
            ("apply", None),
        ):
            prod, target, t = _world(
                [_f(38, "CHUDY", "Tomasz", 1980)], [_f(38, "CHUDY", "Tomasz", 1977)]
            )
            out = rf.run_refresh(prod, target, mode=mode, event_code=event, drain=lambda: [])
            assert not any("fn_copy_event_result_links" in s for s in t.sql), mode
            assert out.result_links is None
        prod, target, t = _world([_f(400, "TESTOWY", "Test", 1970)], [], refs={"400": 2})
        rf.run_refresh(prod, target, mode="apply", event_code="PPS1f-2026-2027")
        assert not any("fn_copy_event_result_links" in s for s in t.sql)

    def test_the_prod_read_takes_an_exact_code_only(self):
        """CALURL.20"""
        with pytest.raises(rf.RefreshError):
            rf.result_links_sql("PPS1f-2026-2027'; DROP TABLE tbl_event; --")
        assert "WHERE e.txt_code = 'PPS1f-2026-2027'" in rf.result_links_sql("PPS1f-2026-2027")


class TestRestore:
    def test_apply_saves_the_restore_point_before_it_writes(self):
        """PROMO.REFRESH.21 — the target's roster and the pairing, before the real call."""
        saved: list[dict[str, Any]] = []
        prod, target, t = _world(
            [_f(37, "CHUDY", "Tomasz", 1980), _f(400, "TESTOWY", "Test", 1970)],
            [_f(38, "CHUDY", "Tomasz", 1977), _f(368, "NOWA", "Ewa", 1990, gender="F")],
        )

        def snapshot(point: dict[str, Any]) -> None:
            assert not any("p_dry_run => false" in s for s in t.sql), "saved after the write"
            saved.append(point)

        rf.run_refresh(prod, target, mode="apply", drain=lambda: [], snapshot=snapshot)
        point = saved[0]
        assert [r["id_fencer"] for r in point["target_roster"]] == [37, 400]
        assert point["pairs"] == [{"cert_id": 37, "prod_id": 38}]
        assert point["created"] == [368]
        assert point["target"] == "local"

    def test_restore_sends_the_inverse_pairing_and_the_saved_roster(self):
        """PROMO.REFRESH.22 — the alignment undone by the same function.

        The created fencers are deleted (they must still be unreferenced) and the
        deleted ones come back from the saved roster; then the roster must equal
        the saved one.
        """
        point = {
            "target": "cert",
            "target_roster": [_f(37, "CHUDY", "Tomasz", 1980), _f(400, "TESTOWY", "Test", 1970)],
            "pairs": [{"cert_id": 37, "prod_id": 38}],
            "created": [368],
        }
        target_t = _FakeTransport(
            {
                "FROM tbl_fencer f": point["target_roster"],
                "fn_align_fencers_to(": {"renumbered": 1},
            },
            errors={"p_dry_run => true": 'ERROR:  ALIGN_DRY_RUN_OK {"renumbered": 1}'},
        )
        out = rf.run_restore(rf.TargetDb("cert", target_t), point)
        assert out == {"renumbered": 1}
        real = next(s for s in target_t.sql if "p_dry_run => false" in s)
        assert '"cert_id": 38, "prod_id": 37' in real
        assert "[368]" in real
        with pytest.raises(rf.RefreshError, match="restore point was taken on cert"):
            rf.run_restore(rf.TargetDb("local", target_t), point)

    def test_apply_and_restore_need_a_restore_point_path(self, monkeypatch: pytest.MonkeyPatch):
        """PROMO.REFRESH.23 — refused before anything is read or written."""
        monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "not-a-real-token")
        assert rf.main(["--target", "cert", "--mode", "apply"]) == 1
        assert rf.main(["--target", "cert", "--mode", "restore"]) == 1


_REG = {
    "txt_surname": "CHUDY",
    "txt_first_name": "Tomasz",
    "enum_gender": "M",
    "int_birth_year": 1977,
    "arr_weapons": ["EPEE"],
    "txt_ftl_name": None,
    "txt_club": "AZS AWF Warszawa",
    "id_fencer": 38,
    "txt_consent_version": "v1.0",
}


def _mirror_world(target_roster, *, target_part="aa11", prod_events=None):
    """PROD with entries in two events; a LOCAL target whose roster and registrations
    part are given. The registered-events key comes first: the fake answers by the
    first key found, and that query also reads tbl_registration."""
    prod = _FakeTransport(
        {
            "SELECT DISTINCT e.txt_code": prod_events
            if prod_events is not None
            else ["PEW5efs-2026-2027", "PPW1-2026-2027"],
            "FROM tbl_registration": [_REG],
            "fn_event_input_fingerprint": "aa11",
            "FROM tbl_fencer f": [_f(38, "CHUDY", "Tomasz", 1977)],
        },
        read_only=True,
    )
    target = _FakeTransport(
        {
            "fn_replace_event_registrations": {"deleted": 0, "inserted": 1},
            "fn_event_input_fingerprint": target_part,
            "FROM tbl_fencer f": target_roster,
        }
    )
    return rf.ProdReader(prod), target, prod


class TestMirrorRegistrations:
    """ADR-036 §3: the LOCAL mirror loads registrations by the refresh's own copy, so
    LOCAL's registrations part of the input fingerprint equals PROD's (the 3 Oct
    rehearsal stopped at input.registrations after mirror-prod-local.sh)."""

    def test_only_local_mirrors_every_event(self, monkeypatch: pytest.MonkeyPatch):
        """PROMO.REFRESH.24 — CERT copies one event in the refresh apply (ADR-108 §2);
        the every-event copy is refused for it before anything is read or written."""
        prod, target_t, prod_t = _mirror_world([_f(38, "CHUDY", "Tomasz", 1977)])
        with pytest.raises(rf.RefreshError, match="LOCAL"):
            rf.run_copy_registrations(prod, rf.TargetDb("cert", target_t))
        assert target_t.sql == [] and prod_t.sql == []
        monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "not-a-real-token")
        assert rf.main(["--target", "cert", "--mode", "registrations"]) == 1

    def test_a_roster_that_differs_from_prods_stops_the_copy(self):
        """PROMO.REFRESH.25 — the entries carry PROD's fencer ids, so the roster must
        equal PROD's id for id before any is written."""
        prod, target_t, _ = _mirror_world([_f(38, "CHUDY", "Tomasz", 1980)])
        with pytest.raises(rf.RefreshError, match="roster differs"):
            rf.run_copy_registrations(prod, rf.TargetDb("local", target_t))
        assert not any("fn_replace_event_registrations" in s for s in target_t.sql)

    def test_every_prod_event_is_copied_by_the_refreshs_call(self):
        """PROMO.REFRESH.26 — one fn_replace_event_registrations per PROD event with
        entries, carrying only what the ingestion reads: the club and FTL name, never
        the consent stamp. `event_code` narrows the copy to one event."""
        prod, target_t, prod_t = _mirror_world([_f(38, "CHUDY", "Tomasz", 1977)])
        out = rf.run_copy_registrations(prod, rf.TargetDb("local", target_t))
        assert out == {
            "PEW5efs-2026-2027": {"deleted": 0, "inserted": 1},
            "PPW1-2026-2027": {"deleted": 0, "inserted": 1},
        }
        calls = [s for s in target_t.sql if "fn_replace_event_registrations" in s]
        assert [c.split("'")[1] for c in calls] == ["PEW5efs-2026-2027", "PPW1-2026-2027"]
        for call in calls:
            assert "AZS AWF Warszawa" in call and '"txt_ftl_name"' in call
            assert "txt_consent_version" not in call and "v1.0" not in call
        assert not any("INSERT" in s.upper() for s in prod_t.sql)

        prod, target_t, _ = _mirror_world([_f(38, "CHUDY", "Tomasz", 1977)])
        out = rf.run_copy_registrations(
            prod, rf.TargetDb("local", target_t), event_code="PPW1-2026-2027"
        )
        assert list(out) == ["PPW1-2026-2027"]

    def test_the_copy_ends_with_prods_registrations_part(self):
        """PROMO.REFRESH.27 — afterwards each event's registrations part of
        fn_event_input_fingerprint equals PROD's; a difference names the event."""
        prod, target_t, _ = _mirror_world([_f(38, "CHUDY", "Tomasz", 1977)], target_part="bb22")
        with pytest.raises(rf.RefreshError, match="PEW5efs-2026-2027, PPW1-2026-2027"):
            rf.run_copy_registrations(prod, rf.TargetDb("local", target_t))
        parts = [s for s in target_t.sql if "fn_event_input_fingerprint" in s]
        assert len(parts) == 2 and all("'registrations'" in s for s in parts)


def test_the_mirror_loads_registrations_through_the_refresh():
    """PROMO.REFRESH.28 — mirror-prod-local.sh writes no registration SQL of its own:
    its registration step is the refresh's every-event copy on LOCAL."""
    script = (Path(__file__).resolve().parents[2] / "scripts" / "mirror-prod-local.sh").read_text()
    assert "python.pipeline.promotion.refresh --target local --mode registrations" in script
    assert "INSERT INTO tbl_registration" not in script
    assert "txt_consent_version" not in script


# --------------------------------------------------------------------------
# LOG.PRIV.06 — the refresh names no one in a public log (G48 A)
# --------------------------------------------------------------------------

NAMED_LINES = [
    "renumber 5 → 7 · 7 PRZYKŁADOWA Anna (1975) (exact name and birth year)",
    "create 9 · WZORCOWY Jan (1980)",
    "  12 TESTOWA Ewa (1969) · json_user_confirmed_aliases: target [], PROD ['TESTOWA E.']",
]
LEAKS = ("PRZYKŁADOWA", "WZORCOWY", "TESTOWA", "1975", "1980", "1969")


class TestPublicLog:
    """LOG.PRIV.06 (G48 A): in a GitHub Actions job, whose log is public, the
    refresh prints its head only (status and counts) and names no fencer and
    no birth year; the named lines go to the report file and to CERT's
    private staging-reports bucket. A terminal keeps the whole report."""

    def _main(
        self, monkeypatch, tmp_path, *, actions=True, status="applied", raises=None, broken=False
    ):
        monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "x")
        monkeypatch.setenv("SUPABASE_URL", f"https://{rf.CERT_REF}.supabase.co")
        if actions:
            monkeypatch.setenv("GITHUB_ACTIONS", "true")
        else:
            monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        counts = {"paired": 3, "renumbered": 1, "created": 1, "values_changed": 1}
        outcome = rf.RefreshOutcome(status, MagicMock(), rf.Report(counts, list(NAMED_LINES)))

        def fake_run(*a, **k):
            if raises is not None:
                raise raises
            return outcome

        stored: list[tuple[str, str]] = []

        def store(code, text, stamp):
            if broken:
                raise RuntimeError("storage down")
            stored.append((code, text))
            return f"PEW2efs-2026-2027/refresh/{stamp}.md"

        monkeypatch.setattr(rf, "run_refresh", fake_run)
        monkeypatch.setattr(rf, "ManagementTransport", MagicMock())
        monkeypatch.setattr(rf, "store_report", store)
        report = tmp_path / "refresh-report.md"
        argv = ["--target", "cert", "--mode", "apply", "--event", "PEW2efs-2026-2027"]
        argv += ["--snapshot", str(tmp_path / "s.json"), "--auto", "--report", str(report)]
        code = rf.main([*argv, "--report-storage"])
        return code, report, stored

    @pytest.mark.parametrize("status", ["applied", "stopped_renumbering"])
    def test_LOG_PRIV_06_an_actions_log_has_the_head_only(
        self, monkeypatch, tmp_path, capsys, status
    ):
        _, report, stored = self._main(monkeypatch, tmp_path, status=status)
        out = capsys.readouterr()
        text = out.out + out.err
        assert f"status: {status}" in text and '"renumbered": 1' in text
        for leak in LEAKS:
            assert leak not in text, leak
        assert "3 change line(s)" in text
        assert "stored: staging-reports/PEW2efs-2026-2027/refresh/" in text
        written = report.read_text()
        assert all(line in written for line in NAMED_LINES)
        assert "stored: staging-reports/PEW2efs-2026-2027/refresh/" in written
        ((code, uploaded),) = stored
        assert code == "PEW2efs-2026-2027" and all(line in uploaded for line in NAMED_LINES)

    def test_LOG_PRIV_06_a_terminal_keeps_the_whole_report(self, monkeypatch, tmp_path, capsys):
        """The administrator's own terminal is not public: `--mode plan` shows
        the pairing there, as the runbook says."""
        self._main(monkeypatch, tmp_path, actions=False)
        text = capsys.readouterr().out
        assert all(line in text for line in NAMED_LINES)

    @pytest.mark.parametrize(
        ("message", "kind"),
        [
            ("ALIGN_VCAT: 12 TESTOWA Ewa (1969), PEW2efs-2026-2027", "ALIGN_VCAT"),
            # CERT answers through the Management API, which wraps the
            # database's text: the marker is found inside it.
            (
                "Failed to run sql query: ERROR:  P0001: ALIGN_VCAT: 12 TESTOWA Ewa (1969)\n"
                "CONTEXT:  PL/pgSQL function fn_align_fencers_to(jsonb) line 160 at RAISE",
                "ALIGN_VCAT",
            ),
            (
                'Failed to run sql query: ERROR:  23505: duplicate key value violates "uq_x"\n'
                "DETAIL:  Key (txt_surname, int_birth_year)=(TESTOWA, 1969) already exists.",
                "database error 23505",
            ),
            (
                "after the refresh the roster differs from PROD's:\n  12 TESTOWA Ewa (1969)",
                "after the refresh the roster differs from PROD's",
            ),
        ],
        ids=["marker", "marker-in-api-text", "sqlstate", "own-message"],
    )
    def test_LOG_PRIV_06_a_refusal_logs_its_kind_and_keeps_its_text_in_the_report(
        self, monkeypatch, tmp_path, capsys, message, kind
    ):
        """The align function's ALIGN_VCAT names the fencer it refuses."""
        code, report, _ = self._main(monkeypatch, tmp_path, raises=rf.RefreshError(message))
        out = capsys.readouterr()
        text = out.out + out.err
        assert code == 1
        assert f"REFRESH STOPPED: {kind}\n" in text
        for leak in LEAKS:
            assert leak not in text, leak
        written = report.read_text()
        assert f"status: refused\nreason: {kind}\n" in written and "TESTOWA" in written

    def test_LOG_PRIV_06_a_refusal_is_stored_and_the_log_says_where(
        self, monkeypatch, tmp_path, capsys
    ):
        """A results-sync cycle sends no failure message of its own: the
        stored report is where the administrator reads a refusal."""
        refusal = rf.RefreshError("ALIGN_VCAT: 12 TESTOWA Ewa (1969), PEW2efs-2026-2027")
        _, report, stored = self._main(monkeypatch, tmp_path, raises=refusal)
        text = capsys.readouterr().err
        assert "stored: staging-reports/PEW2efs-2026-2027/refresh/" in text
        ((code, uploaded),) = stored
        assert code == "PEW2efs-2026-2027" and "TESTOWA Ewa (1969)" in uploaded
        assert "stored: staging-reports/PEW2efs-2026-2027/refresh/" in report.read_text()

    def test_LOG_PRIV_06_a_store_failure_is_said_and_never_fails_the_refresh(
        self, monkeypatch, tmp_path, capsys
    ):
        code, report, _ = self._main(monkeypatch, tmp_path, broken=True)
        assert code == 0
        assert "stored: not stored (RuntimeError)" in capsys.readouterr().out
        assert all(line in report.read_text() for line in NAMED_LINES)


def test_LOG_PRIV_06_the_report_is_uploaded_beside_the_staging_report():
    """`staging-reports/<event>/refresh/<stamp>.md`, append-only, in CERT's
    private bucket (the staging report's own)."""
    from python.pipeline.storage_md import StorageMdHandler

    sb = MagicMock()
    path = StorageMdHandler(sb).upload_refresh("PEW2efs-2026-2027", b"x", "20261101-142900Z")
    assert path == "PEW2efs-2026-2027/refresh/20261101-142900Z.md"
    sb.storage.from_.assert_called_with("staging-reports")
    args, kwargs = sb.storage.from_.return_value.upload.call_args
    assert args[0] == path and kwargs["file_options"]["upsert"] == "false"
    with pytest.raises(ValueError):
        StorageMdHandler(sb).upload_refresh("PEW2efs-2026-2027", b"x", "today")


class TestPriorEvents:
    """PRIOR.01-04 (ADR-129 release 3, R13): the refresh fills an empty prior
    event of the target from PROD, for the events of the season of the ingest.
    Without it the gate check input.event blocks each promote of such an event,
    and no refresh clears it (the ingest of PEW5efs-2026-2027, 15 Dec 2026)."""

    def test_apply_fills_the_prior_events_after_the_results_links(self):
        """PRIOR.01"""
        prod, target, t = _world(
            [_f(38, "WYMYŚLONY", "Tomasz", 1980)], [_f(38, "WYMYŚLONY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(
            prod, target, mode="apply", event_code="PEW5efs-2026-2027", drain=lambda: []
        )
        assert out.status == "applied"
        calls = [s for s in t.sql if "fn_" in s]
        assert "fn_copy_event_result_links('PEW5efs-2026-2027'" in calls[3]
        assert "fn_fill_event_prior_events('PEW5efs-2026-2027'" in calls[4]
        assert '"prior": "PEW6efs-2025-2026"' in calls[4]
        assert out.prior_events == {
            "filled": [{"code": "PEW5efs-2026-2027", "prior": "PEW6efs-2025-2026"}],
            "different": [],
            "not_filled": [],
        }

    def test_without_an_event_or_a_write_nothing_is_filled(self):
        """PRIOR.02: plan, dry run, a stopped refresh and an apply without an
        event fill no prior event."""
        for mode, event in (
            ("plan", "PEW5efs-2026-2027"),
            ("dry-run", "PEW5efs-2026-2027"),
            ("apply", None),
        ):
            prod, target, t = _world(
                [_f(38, "WYMYŚLONY", "Tomasz", 1980)], [_f(38, "WYMYŚLONY", "Tomasz", 1977)]
            )
            out = rf.run_refresh(prod, target, mode=mode, event_code=event, drain=lambda: [])
            assert not any("fn_fill_event_prior_events" in s for s in t.sql), mode
            assert out.prior_events is None
        prod, target, t = _world([_f(400, "TESTOWY", "Test", 1970)], [], refs={"400": 2})
        rf.run_refresh(prod, target, mode="apply", event_code="PEW5efs-2026-2027")
        assert not any("fn_fill_event_prior_events" in s for s in t.sql)

    def test_the_prod_read_takes_an_exact_code_only(self):
        """PRIOR.03: the read gives the events of the season of the event that
        have a prior event, by code."""
        with pytest.raises(rf.RefreshError):
            rf.prior_events_sql("PEW5efs-2026-2027'; DROP TABLE tbl_event; --")
        sql = rf.prior_events_sql("PEW5efs-2026-2027")
        assert "WHERE s.txt_code = 'PEW5efs-2026-2027'" in sql
        assert "p.id_event = e.id_prior_event" in sql

    def test_the_report_line_of_the_prior_events(self):
        """PRIOR.04: the head of the report says what the fill did, and names
        a different value."""
        assert rf.prior_events_line(None) == "prior events: -"
        assert rf.prior_events_line({"filled": [], "different": [], "not_filled": []}) == (
            "prior events: equal to PROD"
        )
        line = rf.prior_events_line(
            {
                "filled": [{"code": "PEW5efs-2026-2027", "prior": "PEW6efs-2025-2026"}],
                "different": [{"code": "PEW9fs-2026-2027", "prior": "A", "prod": "B"}],
                "not_filled": [{"code": "PEW1f-2026-2027", "prod": "C", "reason": "why"}],
            }
        )
        assert "filled PEW5efs-2026-2027 ← PEW6efs-2025-2026" in line
        assert "DIFFERENT PEW9fs-2026-2027: here A, PROD B" in line
        assert "not filled PEW1f-2026-2027 ← C (why)" in line


class TestWaitingFencers:
    """NFWT.01-03 (ADR-129 release 3, R10): a refresh that stops on a new
    fencer of an ingest says where the administrator finds him. The text names
    no fencer: it goes to the public log and to the cycle's line."""

    def test_the_stop_names_the_view_when_an_unpaired_fencer_waits(self):
        """NFWT.01"""
        prod, target, _ = _world(
            [_f(400, "TESTOWY", "Test", 1970), _f(401, "DRUGI", "Test", 1971)],
            [],
            refs={"400": 1, "401": 1},
            waiting=[{"id_fencer": 400}],
        )
        out = rf.run_refresh(prod, target, mode="apply", event_code="PEW5efs-2026-2027")
        assert out.status == "stopped_unpaired"
        reason = rf.waiting_reason(out.plan, target.waiting_fencers())
        assert reason is not None
        assert reason.startswith("1 new fencer waits in the view Fencers on CERT (Nowo zaczytani).")
        assert "TESTOWY" not in reason and "400" not in reason

    def test_no_text_when_no_unpaired_fencer_waits(self):
        """NFWT.02"""
        prod, target, _ = _world([_f(400, "TESTOWY", "Test", 1970)], [], refs={"400": 1})
        out = rf.run_refresh(prod, target, mode="apply", event_code="PEW5efs-2026-2027")
        assert rf.waiting_reason(out.plan, target.waiting_fencers()) is None
        assert rf.waiting_reason(out.plan, {999}) is None

    def test_the_read_asks_only_for_the_fencers_that_wait(self):
        """NFWT.03"""
        _, target, t = _world([], [], waiting=[{"id_fencer": 7}, {"id_fencer": 9}])
        assert target.waiting_fencers() == {7, 9}
        assert "fn_fencers_made_by_ingest() m WHERE m.bool_waits" in t.sql[-1]


class TestRegistrationOnProd:
    """PLIST.32 (FR-196, D2 A of doc/plans/participation-list-source-facts-2026-12-19.html):
    the refresh reads the registration switch of PROD and keeps it as a fact on
    the target. It writes no switch: the switch of CERT is off by design
    (migration 20260902000002)."""

    def test_apply_reads_the_switch_of_prod_and_writes_the_fact(self):
        """PLIST.32"""
        prod, target, t = _world(
            [_f(38, "WYMYŚLONY", "Tomasz", 1980)], [_f(38, "WYMYŚLONY", "Tomasz", 1977)]
        )
        out = rf.run_refresh(
            prod, target, mode="apply", event_code="PEW5efs-2026-2027", drain=lambda: []
        )
        assert out.status == "applied"
        prod_t = prod.transport
        assert isinstance(prod_t, _FakeTransport)
        read = [
            s for s in prod_t.sql if "bool_use_spws_registration, FALSE)) AS j FROM tbl_event" in s
        ]
        assert len(read) == 1 and "'PEW5efs-2026-2027'" in read[0]
        calls = [s for s in t.sql if "fn_set_event_registration_on_prod" in s]
        assert calls == ["SELECT fn_set_event_registration_on_prod('PEW5efs-2026-2027', TRUE) AS j"]
        assert not any("UPDATE" in s.upper() and "bool_use_spws_registration" in s for s in t.sql)
        assert out.registration_on_prod == {"event": "PEW5efs-2026-2027", "on_prod": True}

    def test_without_an_event_or_a_write_no_fact_is_written(self):
        """PLIST.32"""
        for mode in ("plan", "dry-run"):
            prod, target, t = _world(
                [_f(38, "WYMYŚLONY", "Tomasz", 1980)], [_f(38, "WYMYŚLONY", "Tomasz", 1977)]
            )
            out = rf.run_refresh(prod, target, mode=mode, event_code="PEW5efs-2026-2027")
            assert not any("fn_set_event_registration_on_prod" in s for s in t.sql), mode
            assert out.registration_on_prod is None

    def test_the_read_takes_an_exact_event_code_only(self):
        """PLIST.32"""
        with pytest.raises(rf.RefreshError):
            rf.registration_on_prod_sql("PEW5efs-2026-2027'; DROP TABLE tbl_event; --")


_PARTICIPANT = {
    "weapon": "EPEE",
    "name": "WZORCOWY Jan",
    "country": "POL",
    "gender": "M",
    "category": "V2",
    "mark": None,
    "key": "wzorcowy jan|POL",
    "url": "https://example.test/b",
}


class TestMirrorParticipants:
    """PLIST.37 (FR-196): the LOCAL mirror copies the participation list of each
    PROD event, as it copies the entries; the list is not in the seed file."""

    def test_each_prod_list_is_copied_to_local(self):
        """PLIST.37"""
        prod_t = _FakeTransport(
            {
                "jsonb_agg(DISTINCT e.txt_code": ["PEW5efs-2026-2027", "PPW1-2026-2027"],
                "'mark', p.txt_mark": [_PARTICIPANT],
            },
            read_only=True,
        )
        target_t = _FakeTransport({"fn_replace_event_participants": 1})
        out = rf.run_copy_participants(rf.ProdReader(prod_t), rf.TargetDb("local", target_t))
        assert out == {"PEW5efs-2026-2027": 1, "PPW1-2026-2027": 1}
        calls = [s for s in target_t.sql if "fn_replace_event_participants" in s]
        assert [c.split("'")[1] for c in calls] == ["PEW5efs-2026-2027", "PPW1-2026-2027"]
        assert all('"wzorcowy jan|POL"' in c for c in calls)
        assert not any("INSERT" in s.upper() for s in prod_t.sql)

    def test_only_local_mirrors_the_lists(self):
        """PLIST.37 — CERT gets its list from its own ingest."""
        prod_t = _FakeTransport({}, read_only=True)
        with pytest.raises(rf.RefreshError, match="LOCAL"):
            rf.run_copy_participants(rf.ProdReader(prod_t), rf.TargetDb("cert", _FakeTransport({})))
        assert prod_t.sql == []

    def test_the_mirror_step_copies_the_lists(self):
        """PLIST.37 — the registrations step of the mirror runs the copy."""
        import inspect

        assert "run_copy_participants(" in inspect.getsource(rf.main)


def _outer_alias(statement: str) -> str | None:
    """The name PostgreSQL gives the last column of the outer SELECT: the last
    `AS name` at depth 0 before the first FROM at depth 0 (quotes skipped)."""
    import re

    sql = statement.removeprefix("BEGIN TRANSACTION READ ONLY; ").removesuffix("; COMMIT;")
    depth, i, alias = 0, 0, None
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            i += 1
            while i < len(sql) and not (sql[i] == "'" and sql[i + 1 : i + 2] != "'"):
                i += 2 if sql[i] == "'" else 1
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and sql[i - 1 : i].isspace():
            if re.match(r"FROM\s", sql[i:], re.I):
                break
            m = re.match(r"AS\s+([a-z_][a-z0-9_]*)", sql[i:], re.I)
            if m:
                alias = m.group(1)
        i += 1
    return alias


class _NamedColumnTransport(rf.ManagementTransport):
    """The real Management transport with a fake API that names the column of
    each answer as PostgreSQL does: by the alias of the outer SELECT."""

    def __init__(self, answers: list[Any], *, read_only: bool):
        self.answers = list(answers)
        self.aliases: list[str | None] = []

        class _Resp:
            status_code = 200
            text = ""

            def __init__(self, body: Any):
                self.body = body

            def json(self) -> Any:
                return self.body

        def post(url, headers, json):  # noqa: A002
            alias = _outer_alias(json["query"])
            self.aliases.append(alias)
            return _Resp([{alias or "?column?": self.answers.pop(0)}])

        super().__init__("ref", "token", read_only=read_only, post=post)


class TestEveryReadNamesItsColumnJ:
    """PLIST.41 (I10) — each read and write of the refresh goes through the real
    Management transport, which takes column j. A SQL text with any other
    column name stops the CERT ingest with KeyError: 'j' (run 50515447415)."""

    CODE = "PEW5efs-2095-2096"

    def _prod(self, *answers: Any) -> tuple[rf.ProdReader, _NamedColumnTransport]:
        t = _NamedColumnTransport(list(answers), read_only=True)
        return rf.ProdReader(t), t

    def _target(self, *answers: Any) -> tuple[rf.TargetDb, _NamedColumnTransport]:
        t = _NamedColumnTransport(list(answers), read_only=False)
        return rf.TargetDb("cert", t), t

    def test_alias_reader_follows_postgresql(self):
        assert _outer_alias("SELECT 1 AS j") == "j"
        assert (
            _outer_alias("SELECT to_jsonb(x) AS on_prod FROM tbl_event r WHERE r.c = 'a AS b'")
            == "on_prod"
        )
        assert (
            _outer_alias("SELECT coalesce(jsonb_agg(s.code), '[]') AS j FROM (SELECT 1 AS code) s")
            == "j"
        )

    def test_each_prod_read(self):
        c = self.CODE
        reads = [
            (lambda p: p.roster(), []),
            (lambda p: p.sequence(), 7),
            (lambda p: p.registrations(c), []),
            (lambda p: p.registered_events(), []),
            (lambda p: p.registrations_part(c), "abc"),
            (lambda p: p.result_links(c), {}),
            (lambda p: p.prior_events(c), []),
            (lambda p: p.registration_on_prod(c), True),
            (lambda p: p.participant_events(), []),
            (lambda p: p.participants(c), []),
        ]
        for call, answer in reads:
            prod, t = self._prod(answer)
            call(prod)
            assert t.aliases == ["j"], t.aliases

    def test_each_target_read_and_write(self):
        c = self.CODE
        payload = {"p_pairs": [], "p_prod_roster": [], "p_deletes": [], "p_prod_sequence": 1}
        calls = [
            (lambda d: d.roster(), [[]]),
            (lambda d: d.registrations_part(c), ["abc"]),
            (lambda d: d.references(), [[], {}]),
            (lambda d: d.align(payload, dry_run=False), [{}]),
            (lambda d: d.replace_registrations(c, []), [{}]),
            (lambda d: d.copy_result_links(c, {}), [{}]),
            (lambda d: d.fill_prior_events(c, []), [{}]),
            (lambda d: d.set_registration_on_prod(c, True), [{}]),
            (lambda d: d.replace_participants(c, []), [0]),
            (lambda d: d.waiting_fencers(), [[]]),
        ]
        for call, answers in calls:
            target, t = self._target(*answers)
            call(target)
            assert t.aliases == ["j"] * len(answers), t.aliases


class TestMirrorCopiesEveryFieldOfAPair:
    """PLIST.42 (I11) — the LOCAL mirror reads each field that
    fn_replace_event_participants writes, the Fencing Time status included."""

    def test_the_read_of_prod_names_each_field_of_the_write(self):
        import re

        migration = (
            Path(__file__).resolve().parents[2]
            / "supabase/migrations/20261223000001_event_participant.sql"
        ).read_text()
        cols = re.search(r"AS x\(([^)]*)\)", migration)
        assert cols is not None
        fields = [c.split()[0] for c in cols.group(1).split(",")]
        assert "status" in fields
        sql = rf.participants_sql("PEW5efs-2095-2096")
        missing = [f for f in fields if f"'{f}', p." not in sql]
        assert missing == []
        assert "'status', p.txt_ftl_status" in sql
