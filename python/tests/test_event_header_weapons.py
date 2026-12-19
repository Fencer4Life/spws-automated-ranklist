"""EVENT.HEADER — a weapon that the event does not have (plan
ftl-results-api-reader rev 9, 03.11, Q18 B).

The user, 29 Nov 2026: "one weapon is missing in the event header. now we found
it in the results, so we update it on the event level. add sabre and change the
event code to reflect it".

An ingest reads a listing of a weapon that the event does not have, and no
second event on one of the same result links names it (step 14). The weapons of
the event get the weapon; a code with the weapon letters of ADR-046 gets the
letter (PEW3ef-2026-2027 becomes PEW3efs-2026-2027); a code with no letters
stays. One plan operation, `set_event_weapons`, writes both, on CERT by the
ingest and on PROD by promote (ADR-108, ADR-119 §3).

  EVENT.HEADER.01  the code of ADR-046 for the weapons, as
                   fn_event_code_with_weapons gives it (pgTAP 143,
                   EVENT.WEAPONS.01-02);
  EVENT.HEADER.02  the change: the weapons of the listings read that the event
                   does not have;
  EVENT.HEADER.03  the recorder writes the operation and answers for the new
                   code from the code that the target holds;
  EVENT.HEADER.04  the ingest records the operation before the commit, and
                   commits under the new code;
  EVENT.HEADER.05  the reference apply writes it through the connector, and
                   sets the status under the new code;
  EVENT.HEADER.06  the database connector calls fn_set_event_weapons.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

OLD = "PEW3ef-2026-2027"
NEW = "PEW3efs-2026-2027"
EVENT = {"id_event": 7, "txt_code": OLD, "arr_weapons": ["EPEE", "FOIL"]}


@pytest.mark.parametrize(
    ("code", "weapons", "expected"),
    [
        (OLD, ["SABRE", "EPEE", "FOIL"], NEW),
        ("PEW12s-2026-2027", ["SABRE", "EPEE"], "PEW12es-2026-2027"),
        ("PPS1f-2026-2027", ["FOIL", "SABRE"], "PPS1fs-2026-2027"),
        ("IMEW-2026-2027", ["EPEE", "FOIL", "SABRE"], "IMEW-2026-2027"),
        ("PPW1-2026-2027", ["EPEE", "FOIL", "SABRE"], "PPW1-2026-2027"),
        ("MSW-2026-2027", ["epee"], "MSW-2026-2027"),
    ],
)
def test_EVENT_HEADER_01_the_code_of_adr_046_for_the_weapons(code, weapons, expected):
    from python.pipeline.source_identity import code_with_weapons

    assert code_with_weapons(code, weapons) == expected


def test_EVENT_HEADER_02_the_change_is_the_weapons_read_that_the_event_does_not_have():
    from python.pipeline.source_identity import header_change

    read = [{"weapon": "FOIL"}, {"weapon": "SABRE"}, {"weapon": "sabre"}, {"weapon": None}, {}]
    assert header_change(EVENT, read) == {
        "old_code": OLD,
        "new_code": NEW,
        "weapons": ["EPEE", "FOIL", "SABRE"],
        "added": ["SABRE"],
    }
    assert header_change(EVENT, [{"weapon": "EPEE"}, {"weapon": "FOIL"}]) is None
    assert header_change(EVENT, []) is None
    # No weapons and no letters: nobody set them (pgTAP 71.4), so no weapon is
    # missing from the header, and nothing changes.
    assert header_change({"id_event": 9, "txt_code": "PPW4-2026-2027"}, read) is None
    # arr_weapons blank: the letters of the code are the weapons of the event.
    assert header_change({**EVENT, "arr_weapons": None}, read)["new_code"] == NEW  # type: ignore[index]
    # A code with no letters keeps its code; only the weapons change.
    imew = {"id_event": 8, "txt_code": "IMEW-2026-2027", "arr_weapons": ["EPEE", "FOIL"]}
    assert header_change(imew, read) == {
        "old_code": "IMEW-2026-2027",
        "new_code": "IMEW-2026-2027",
        "weapons": ["EPEE", "FOIL", "SABRE"],
        "added": ["SABRE"],
    }


class _Target:
    """The database that the recorder reads: it holds the event under OLD."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def find_event_by_code(self, code: str) -> dict | None:
        self.asked.append(code)
        return dict(EVENT, enum_status="PLANNED") if code == OLD else None

    def fetch_registration_birth_years(self, code: str) -> list[dict]:
        self.asked.append(code)
        return [{"id_fencer": 1, "int_birth_year": 1970}] if code == OLD else []


def test_EVENT_HEADER_03_the_recorder_writes_the_operation_and_answers_for_the_new_code():
    from python.pipeline.promotion.plan import RecordingConnector

    target = _Target()
    rec = RecordingConnector(target, None, target="CERT")
    rec.set_event_weapons(7, OLD, NEW, ["SABRE", "EPEE", "FOIL"])
    assert rec.ops == [
        {
            "op": "set_event_weapons",
            "id_event": 7,
            "old_code": OLD,
            "new_code": NEW,
            "weapons": ["EPEE", "FOIL", "SABRE"],
        }
    ]
    event = rec.find_event_by_code(NEW)
    assert event is not None
    assert (event["txt_code"], event["arr_weapons"]) == (NEW, ["EPEE", "FOIL", "SABRE"])
    assert rec.fetch_registration_birth_years(NEW) == [{"id_fencer": 1, "int_birth_year": 1970}]
    assert target.asked == [OLD, OLD]


def test_EVENT_HEADER_04_the_ingest_records_the_operation_before_the_commit(monkeypatch):
    from python.pipeline import ingest_cli, organizers
    from python.pipeline.promotion.plan import RecordingConnector

    committed: list[str] = []

    def commit(_read, event_code, _season_end_year, *, db, run):
        del db, run
        committed.append(event_code)
        return []

    monkeypatch.setattr(ingest_cli, "_commit_event", commit)
    decision = {
        "name": "Vet-50 Mens Sabre",
        "url": "https://www.fencingtimelive.com/events/results/" + "AB" * 16,
        "weapon": "SABRE",
        "status": "committed",
    }
    read = ingest_cli.EventRead(
        organizers.INTERNATIONAL,
        kept=[],
        skipped=[],
        unparseable=[],
        listings=[{"name": "Vet-50 Mens Sabre", "weapon": "SABRE"}],
        decisions=[decision],
        overrides=None,
    )
    event = dict(EVENT)
    rec = RecordingConnector(_Target(), None, target="CERT")
    ingest_cli._ingest_event_rounds(
        event,
        OLD,
        2027,
        None,
        None,
        db=rec,
        notifier=None,
        replace=False,
        send_telegram=False,
        md_target="local",
        run=None,
        post_run=False,
        read=read,
    )
    # FR-198: the event holds an entry, so the run records the link after the results.
    assert [op["op"] for op in rec.ops] == [
        "set_event_weapons",
        "set_event_ingest_sources",
        "link_event_registrations",
    ]
    assert rec.ops[0]["new_code"] == NEW
    assert committed == [NEW]
    assert (event["txt_code"], event["arr_weapons"]) == (NEW, ["EPEE", "FOIL", "SABRE"])


def test_EVENT_HEADER_05_the_reference_apply_writes_it_and_sets_the_status_under_the_new_code():
    from python.pipeline.promotion.plan import apply_plan

    db = MagicMock()
    db.set_event_weapons.return_value = {"event": NEW, "changed": True}
    db.find_event_by_code.return_value = {"id_event": 7, "enum_status": "PLANNED"}
    op = {
        "op": "set_event_weapons",
        "id_event": 7,
        "old_code": OLD,
        "new_code": NEW,
        "weapons": ["EPEE", "FOIL", "SABRE"],
    }
    apply_plan([op], db, status="IN_PROGRESS", event_code=OLD)
    db.set_event_weapons.assert_called_once_with(7, OLD, NEW, ["EPEE", "FOIL", "SABRE"])
    db.find_event_by_code.assert_called_once_with(NEW)
    db.set_event_status.assert_called_once_with(7, "IN_PROGRESS")


def test_EVENT_HEADER_06_the_connector_calls_one_database_function():
    from python.pipeline.db_connector import DbConnector

    db = DbConnector.__new__(DbConnector)
    db._sb = MagicMock()
    db._sb.rpc.return_value.execute.return_value.data = {"event": NEW, "changed": True}
    assert db.set_event_weapons(7, OLD, NEW, ["EPEE", "FOIL", "SABRE"]) == {
        "event": NEW,
        "changed": True,
    }
    db._sb.rpc.assert_called_once_with(
        "fn_set_event_weapons",
        {
            "p_id_event": 7,
            "p_old_code": OLD,
            "p_new_code": NEW,
            "p_weapons": ["EPEE", "FOIL", "SABRE"],
        },
    )


def _sabre_read():
    from python.pipeline import ingest_cli, organizers

    return ingest_cli.EventRead(
        organizers.INTERNATIONAL,
        kept=[],
        skipped=[],
        unparseable=[],
        listings=[{"name": "Vet-50 Mens Sabre", "weapon": "SABRE"}],
        decisions=[{"name": "Vet-50 Mens Sabre", "url": "u", "status": "committed"}],
        overrides=None,
    )


def test_EVENT_HEADER_07_a_code_that_a_second_event_holds_stops_the_run_before_a_write(
    monkeypatch,
):
    """Rev 9, 03.11: the run stops before a write, and Telegram names the two events."""
    from python.pipeline import ingest_cli
    from python.pipeline.promotion import cert_apply

    monkeypatch.setattr(cert_apply, "supabase_access_token", lambda: "token")
    monkeypatch.setattr(ingest_cli, "read_event", lambda *a, **k: _sabre_read())
    db = MagicMock()
    db.find_event_by_code.side_effect = lambda code: (
        {"id_event": 9, "txt_code": NEW} if code == NEW else None
    )
    notifier = MagicMock()
    with pytest.raises(cert_apply.EventCodeTaken) as refused:
        cert_apply.ingest_recorded(
            dict(EVENT), OLD, 2027, None, None, db=db, environment="cert", notifier=notifier
        )
    assert refused.value.reported
    db.open_ingest_run.assert_not_called()
    db.set_event_url_event.assert_not_called()
    (message,) = notifier.error.call_args.args
    assert OLD in message and NEW in message and "SABRE" in message
    assert "Nothing was written" in message


def test_EVENT_HEADER_08_the_message_gives_the_weapon_the_old_code_and_the_new_code():
    from python.pipeline.promotion import cert_apply

    op = {
        "op": "set_event_weapons",
        "id_event": 7,
        "old_code": OLD,
        "new_code": NEW,
        "weapons": ["EPEE", "FOIL", "SABRE"],
    }
    assert cert_apply.weapons_message("CERT", op, EVENT) == (
        f"{OLD} on CERT: the results hold SABRE, a weapon that the event did not have. "
        f"The event now has the weapons EPEE, FOIL, SABRE and the code {NEW}."
    )
    imew = {**op, "old_code": "IMEW-2026-2027", "new_code": "IMEW-2026-2027"}
    assert cert_apply.weapons_message("CERT", imew, {**EVENT, "txt_code": "IMEW-2026-2027"}) == (
        "IMEW-2026-2027 on CERT: the results hold SABRE, a weapon that the event did not have. "
        "The event now has the weapons EPEE, FOIL, SABRE; its code stays."
    )


def _evf(cal_id, start, weapons):
    return {
        "name": f"EVF {cal_id}",
        "dt_start": start,
        "evf_calendar_id": cal_id,
        "weapons": weapons,
        "is_cancelled": False,
    }


def test_EVENT_HEADER_09_the_evf_sync_keeps_the_weapon_of_the_results_that_we_hold():
    """Rev 9, 03.11: a new first rung of ADR-086, the results that we hold. With
    no change, the sync wants PEW3ef again, and for an event with results it
    then stops (ADR-043)."""
    from python.scrapers.evf_calendar import plan_calendar_codes

    events = [
        _evf(10, "2026-09-12", ["FOIL"]),
        _evf(20, "2026-10-03", ["SABRE"]),
        _evf(30, "2026-11-20", ["FOIL", "EPEE"]),
    ]
    existing = [
        {
            "id_event": 300,
            "id_evf_calendar_event": 30,
            "txt_code": "PEW3efs-2026-2027",
            "num_registrations": 4,
            "num_results": 22,
            "arr_result_weapons": ["EPEE", "FOIL", "SABRE"],
        },
        {
            "id_event": 100,
            "id_evf_calendar_event": 10,
            "txt_code": "PEW1f-2026-2027",
            "num_registrations": 0,
            "num_results": 0,
            "arr_result_weapons": [],
        },
    ]
    planned = plan_calendar_codes(events, existing, "SPWS-2026-2027")
    assert [e["desired_code"] for e in planned] == [
        "PEW1f-2026-2027",
        "PEW2s-2026-2027",
        "PEW3efs-2026-2027",
    ]
    assert sorted(planned[2]["weapons"]) == ["EPEE", "FOIL", "SABRE"]
    assert planned[0]["weapons"] == ["FOIL"]


def test_EVENT_HEADER_10_the_roster_of_the_evf_sync_gives_the_weapons_of_the_results():
    import inspect

    from python.scrapers import evf_sync

    source = inspect.getsource(evf_sync)
    assert "AS arr_result_weapons" in source
    assert (
        "JOIN tbl_result" in source.split("AS arr_result_weapons")[0].rsplit("AS num_results", 1)[1]
    )


_OVERRIDE = "identity:\n  - scraped_name: TESTOWY Jan\n    id_fencer: 99999\n"


def test_EVENT_HEADER_11_the_override_file_of_the_old_code_stays_the_file_of_the_event(tmp_path):
    """Rev 9, 03.11: with no file of the new code, load_for_event takes the file
    of the old code. Its number and season are the same."""
    from python.pipeline.overrides import load_for_event

    (tmp_path / f"{OLD}.yaml").write_text(_OVERRIDE)
    (tmp_path / "PEW31f-2026-2027.yaml").write_text("identity: []\n")
    (tmp_path / "PEW3ef-2025-2026.yaml").write_text("identity: []\n")
    found = load_for_event(NEW, tmp_path)
    assert [o.scraped_name for o in found.identity] == ["TESTOWY Jan"]
    # A file of the new code wins.
    (tmp_path / f"{NEW}.yaml").write_text("identity: []\n")
    assert load_for_event(NEW, tmp_path).identity == []


def test_EVENT_HEADER_12_two_files_of_the_number_or_a_code_with_no_letters_take_none(tmp_path):
    from python.pipeline.overrides import load_for_event

    (tmp_path / f"{OLD}.yaml").write_text(_OVERRIDE)
    (tmp_path / "PEW3e-2026-2027.yaml").write_text(_OVERRIDE)
    assert load_for_event(NEW, tmp_path).identity == []
    (tmp_path / "MSW-2025-2026.yaml").write_text(_OVERRIDE)
    assert load_for_event("MSW-2026-2027", tmp_path).identity == []


# --------------------------------------------------------------------------
# EVENT.HEADER.13-16 — Q22 A (plan rev 11, 03.13): the event and each of its
# records get the new code; the run keeps the old code as a fact of the change;
# promote uses the new code and finds the PROD event by it, else by the old code.
# --------------------------------------------------------------------------

CHANGE = {
    "old_code": OLD,
    "new_code": NEW,
    "weapons": ["EPEE", "FOIL", "SABRE"],
    "added": ["SABRE"],
}
OP = {
    "op": "set_event_weapons",
    "id_event": 7,
    "old_code": OLD,
    "new_code": NEW,
    "weapons": ["EPEE", "FOIL", "SABRE"],
}


def test_EVENT_HEADER_13_the_run_keeps_the_old_code_as_a_fact_of_the_change(monkeypatch):
    from python.pipeline import ingest_cli
    from python.pipeline.promotion.plan import RecordingConnector
    from python.pipeline.promotion.run_record import ListingLog

    monkeypatch.setattr(ingest_cli, "_commit_event", lambda *a, **k: [])
    log = ListingLog()
    log.add_read = lambda read: None  # the fixture's listings carry the weapon only
    ingest_cli._ingest_event_rounds(
        dict(EVENT),
        OLD,
        2027,
        None,
        None,
        db=RecordingConnector(_Target(), None, target="CERT"),
        notifier=None,
        replace=False,
        send_telegram=False,
        md_target="local",
        run=log,
        post_run=False,
        read=_sabre_read(),
    )
    assert log.listings()["event_weapons"] == CHANGE
    assert "event_weapons" not in ListingLog().listings()


class _RenamingApplier:
    """fn_promote_event_apply whose plan renamed the event: it returns the new code."""

    def __init__(self, state: dict):
        self.state = state

    def apply(self, params: dict) -> dict:
        self.state["applied"] = True
        return {"event": NEW, "fingerprint": "f" * 64, "writes": 2, "status": params["p_status"]}


def test_EVENT_HEADER_14_after_the_apply_the_cert_ingest_uses_the_new_code(monkeypatch, tmp_path):
    """The gate reads the run by the new code on CERT, and PROD by the code that
    PROD holds: the old one, until promote gives PROD the change."""
    from python.pipeline import ingest_cli
    from python.pipeline.promotion import cert_apply
    from python.pipeline.promotion import plan as pl
    from python.tests.cert_apply_fakes import cert_state, recorded

    state = {"applied": False}

    def find(code):
        if code == (NEW if state["applied"] else OLD):
            return dict(EVENT, txt_code=code)
        return None

    db = cert_state(MagicMock())
    db.find_event_by_code.side_effect = find
    planned = pl.Plan(
        OLD, "", ops=[OP], listings={"rounds": [], "event_weapons": CHANGE}, status="IN_PROGRESS"
    )
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(ingest_cli, "read_event", lambda *a, **k: _sabre_read())
    monkeypatch.setattr(pl, "plan_event", lambda *a, **k: planned)
    monkeypatch.setattr(ingest_cli, "_fire_staging_report", lambda *a, **k: None)
    monkeypatch.setattr(ingest_cli, "_after_event_run", lambda *a, **k: None)
    notifier = MagicMock()
    with recorded(applier=_RenamingApplier(state)) as calls:
        cert_apply.ingest_recorded(
            dict(EVENT), OLD, 2027, None, None, db=db, environment="cert", notifier=notifier
        )
    assert calls["gate"] == [(NEW, "cert", {"prod_code": OLD})]
    db.resume_results_sync.assert_called_with(NEW)
    assert f"event_code={NEW}" in out.read_text().splitlines()
    (warning,) = [c.args[0] for c in notifier.warning.call_args_list]
    assert warning == cert_apply.weapons_message("CERT", OP, EVENT)


def _replay_sides(prod_holds: str, *, renamed_by_this_run: bool = True):
    from python.tests import test_promotion_replay as tr

    listings = tr._listings(A="h1", B="h2")
    if renamed_by_this_run:
        listings = {**listings, "event_weapons": CHANGE}

    class Side(tr.FakeSide):
        def __init__(self, name, holds, **over):
            super().__init__(name, **over)
            self.holds = holds

        def event_state(self, code):
            return self.state if code == self.holds else None

        def fingerprints(self, codes):
            return {c: tr.FP for c in codes}

    cert = Side(
        "cert",
        NEW,
        events=[NEW],
        run=tr._run(txt_event_code=NEW, jsonb_listings=listings),
        olds=None if renamed_by_this_run else [OLD],
    )
    prod = Side("prod", prod_holds, run=None)
    return cert, prod, listings


def test_EVENT_HEADER_15_promote_finds_the_prod_event_by_the_old_code_of_the_run():
    from python.pipeline.promotion.gate import GateResult
    from python.tests import test_promotion_replay as tr

    cert, prod, listings = _replay_sides(OLD)
    seen: list[tuple] = []

    def gate(code, target, prod_t, *, main_commit, environment, prod_code=None):
        seen.append((code, prod_code))
        return GateResult([])

    plan_fn = tr._plan_fn(tr._plan(event_code=OLD, listings=listings))
    applier = tr.FakeApplier()
    outcome, _ = tr._replay(
        code=NEW, cert=cert, prod=prod, gate_fn=gate, plan_fn=plan_fn, applier=applier
    )
    assert seen == [(NEW, OLD)]
    assert [c["code"] for c in plan_fn.calls] == [OLD]
    assert {c["p_event_code"] for c in applier.calls} == {OLD}
    assert (outcome.event_code, outcome.differences) == (NEW, [])


def test_EVENT_HEADER_16_a_prod_event_with_the_new_code_is_promoted_by_it():
    """The event mirror can give PROD the new code first (I107): then promote
    uses the new code on PROD too, and the gate reads PROD by it."""
    from python.pipeline.promotion.gate import GateResult
    from python.tests import test_promotion_replay as tr

    cert, prod, listings = _replay_sides(NEW)
    seen: list[tuple] = []

    def gate(code, target, prod_t, *, main_commit, environment, prod_code=None):
        seen.append((code, prod_code))
        return GateResult([])

    plan_fn = tr._plan_fn(tr._plan(event_code=NEW, listings=listings))
    applier = tr.FakeApplier()
    tr._replay(code=NEW, cert=cert, prod=prod, gate_fn=gate, plan_fn=plan_fn, applier=applier)
    assert seen == [(NEW, None)]
    assert [c["code"] for c in plan_fn.calls] == [NEW]
    assert {c["p_event_code"] for c in applier.calls} == {NEW}


# --------------------------------------------------------------------------
# EVENT.HEADER.17-18 — I110, inside Q22 A: a second CERT ingest can run before
# PROD gets the new code, for example after the admin repairs a blocked gate.
# That run gave the event no new code, but an earlier run did and keeps the old
# code. The gate and promote read PROD by the first code that PROD holds.
# --------------------------------------------------------------------------


class _GateTarget:
    """CERT as the gate reads it: the latest run, its checks, the roster, and the
    old codes that the run records of the event keep."""

    read_only = False

    def __init__(self, olds: list[str]):
        self.olds = olds
        self.sql: list[str] = []

    def fetch_json(self, sql: str):
        from python.tests import test_promotion_gate as tg

        self.sql.append(sql)
        if "event_weapons" in sql:
            return list(self.olds)
        if "FROM tbl_ingest_run" in sql:
            return tg._run(txt_event_code=NEW)
        if "fn_promote_gate_checks" in sql:
            return tg._checks()
        if "fn_roster_snapshot" in sql:
            return tg.ROSTER
        if "fn_ingest_run_gate" in sql:
            return None
        raise AssertionError(sql)


class _GateProd:
    """PROD read only: it holds the event under `holds`."""

    read_only = True

    def __init__(self, holds: set[str]):
        self.holds = holds
        self.read_by: list[str] = []
        self.sql: list[str] = []

    def fetch_json(self, sql: str):
        from python.tests import test_promotion_gate as tg

        self.sql.append(sql)
        if "fn_event_input_fingerprint" in sql:
            self.read_by.append(sql.split("'")[1])
            return {"fingerprint": "f", "parts": dict(tg.PARTS)}
        if "FROM tbl_fencer" in sql:
            return []
        if "FROM tbl_event" in sql:
            return sorted(c for c in self.holds if f"'{c}'" in sql)
        raise AssertionError(sql)


@pytest.mark.parametrize(
    ("prod_code", "olds", "holds", "read_by"),
    [
        (OLD, [], {OLD}, OLD),
        (None, [OLD], {OLD}, OLD),
        (None, [OLD], {NEW}, NEW),
        (None, ["PEW3e-2026-2027", OLD], {OLD}, OLD),
        (None, [], {OLD}, NEW),
    ],
    ids=["given", "an earlier rename", "prod renamed", "two renames", "no rename"],
)
def test_EVENT_HEADER_17_the_gate_reads_prod_by_the_code_that_prod_holds(
    prod_code, olds, holds, read_by
):
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target, prod = _GateTarget(olds), _GateProd(holds)
    other = {"prod_code": prod_code} if prod_code else {}
    g.run_gate(NEW, target, prod, main_commit=tg.COMMIT, environment="cert", **other)
    assert prod.read_by == [read_by]
    runs = [s for s in target.sql if "FROM tbl_ingest_run" in s and "event_weapons" not in s]
    assert runs and f"'{NEW}'" in runs[0]
    if prod_code or not olds:
        assert not [s for s in prod.sql if "FROM tbl_event " in s]


def test_EVENT_HEADER_17_a_prod_code_that_is_not_an_exact_code_is_refused():
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    with pytest.raises(g.GateError):
        g.run_gate(
            NEW,
            _GateTarget([]),
            _GateProd({OLD}),
            main_commit=tg.COMMIT,
            environment="cert",
            prod_code="x'; --",
        )


def test_EVENT_HEADER_18_a_later_run_finds_the_prod_event_by_an_earlier_rename():
    from python.pipeline.promotion.gate import GateResult
    from python.tests import test_promotion_replay as tr

    cert, prod, listings = _replay_sides(OLD, renamed_by_this_run=False)
    seen: list[tuple] = []

    def gate(code, target, prod_t, *, main_commit, environment, prod_code=None):
        seen.append((code, prod_code))
        return GateResult([])

    plan_fn = tr._plan_fn(tr._plan(event_code=OLD, listings=listings))
    applier = tr.FakeApplier()
    outcome, _ = tr._replay(
        code=NEW, cert=cert, prod=prod, gate_fn=gate, plan_fn=plan_fn, applier=applier
    )
    assert seen == [(NEW, OLD)]
    assert [c["code"] for c in plan_fn.calls] == [OLD]
    assert {c["p_event_code"] for c in applier.calls} == {OLD}
    assert outcome.event_code == NEW


# --------------------------------------------------------------------------
# GATE.RENAME.01-04 — I129 (plan renamed-event-gate-mirror-dry-run-and-report
# rev 3, Q1 A): the part event of the input fingerprint hashes the code. The
# gate hashes the event of PROD with the code that the CERT run hashed, so a
# rename alone gives no input.event. EVENT.HEADER.17 checked only by which
# code the gate reads PROD; these tests compare the real part event.
# --------------------------------------------------------------------------


class _RenameTarget(_GateTarget):
    """CERT with one run record: the code that its input hashed, its own
    rename (or none), and the old codes that the run records keep."""

    def __init__(
        self, olds: list[str], *, hashed: str, column: bool = True, own_old: str | None = None
    ):
        super().__init__(olds)
        from python.tests import test_promotion_gate as tg

        listings = dict(tg._run()["jsonb_listings"])
        if own_old:
            listings["event_weapons"] = {
                "old_code": own_old,
                "new_code": NEW,
                "weapons": ["EPEE", "FOIL", "SABRE"],
                "added": ["SABRE"],
            }
        self.run = tg._run(
            txt_event_code=NEW,
            jsonb_input_parts={**tg.PARTS, "event": f"event:{hashed}"},
            jsonb_listings=listings,
            **({"txt_input_event_code": hashed} if column else {}),
        )

    def fetch_json(self, sql: str):
        if "FROM tbl_ingest_run" in sql and "event_weapons" not in sql:
            self.sql.append(sql)
            return self.run
        return super().fetch_json(sql)


class _HashProd(_GateProd):
    """PROD that hashes its part event as the code given, else as its own."""

    def fetch_json(self, sql: str):
        import re

        from python.tests import test_promotion_gate as tg

        if "fn_event_input_fingerprint" in sql:
            self.sql.append(sql)
            args = re.findall(r"'([^']*)'", sql.split("fn_event_input_fingerprint(", 1)[1])
            self.read_by.append(args[0])
            return {"fingerprint": "f", "parts": {**tg.PARTS, "event": f"event:{args[-1]}"}}
        return super().fetch_json(sql)


def _input_findings(result) -> list[str]:
    return [f.check for f in result.findings if f.check.startswith("input.")]


def _fingerprint_reads(prod: _HashProd) -> list[str]:
    return [s for s in prod.sql if "fn_event_input_fingerprint" in s]


def test_GATE_RENAME_01_a_later_cert_run_passes_while_prod_holds_the_old_code():
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target, prod = _RenameTarget([OLD], hashed=NEW), _HashProd({OLD})
    result = g.run_gate(NEW, target, prod, main_commit=tg.COMMIT, environment="cert")
    assert _input_findings(result) == []
    assert _fingerprint_reads(prod) == [f"SELECT fn_event_input_fingerprint('{OLD}', '{NEW}') AS j"]


def test_GATE_RENAME_02_the_run_that_renamed_the_event_passes_after_the_mirror():
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target = _RenameTarget([OLD], hashed=OLD, own_old=OLD)
    prod = _HashProd({NEW})
    result = g.run_gate(NEW, target, prod, main_commit=tg.COMMIT, environment="cert")
    assert _input_findings(result) == []
    assert _fingerprint_reads(prod) == [f"SELECT fn_event_input_fingerprint('{NEW}', '{OLD}') AS j"]


@pytest.mark.parametrize(
    ("own_old", "holds", "expected"),
    [
        (OLD, {NEW}, f"SELECT fn_event_input_fingerprint('{NEW}', '{OLD}') AS j"),
        (None, {OLD}, f"SELECT fn_event_input_fingerprint('{OLD}', '{NEW}') AS j"),
    ],
    ids=["its own rename", "no own rename"],
)
def test_GATE_RENAME_03_a_run_from_before_the_fix_takes_its_own_old_code_else_its_code(
    own_old, holds, expected
):
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target = _RenameTarget([OLD], hashed=own_old or NEW, column=False, own_old=own_old)
    prod = _HashProd(holds)
    result = g.run_gate(NEW, target, prod, main_commit=tg.COMMIT, environment="cert")
    assert _input_findings(result) == []
    assert _fingerprint_reads(prod) == [expected]


def test_GATE_RENAME_03_the_code_that_the_run_hashed():
    from python.pipeline.promotion.run_record import input_event_code

    assert input_event_code({"txt_input_event_code": OLD, "txt_event_code": NEW}) == OLD
    own = {"jsonb_listings": {"event_weapons": {"old_code": OLD}}, "txt_event_code": NEW}
    assert input_event_code(own) == OLD
    assert input_event_code({"jsonb_listings": {}, "txt_event_code": NEW}) == NEW
    assert input_event_code({}) is None


def test_GATE_RENAME_03_a_hashed_code_that_is_not_an_exact_code_is_refused():
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target = _RenameTarget([OLD], hashed="x'; --")
    with pytest.raises(g.GateError):
        g.run_gate(NEW, target, _HashProd({OLD}), main_commit=tg.COMMIT, environment="cert")


def test_GATE_RENAME_04_with_no_rename_the_gate_sends_the_same_single_read_as_before():
    from python.pipeline.promotion import gate as g
    from python.tests import test_promotion_gate as tg

    target, prod = _RenameTarget([], hashed=NEW), _HashProd({NEW})
    result = g.run_gate(NEW, target, prod, main_commit=tg.COMMIT, environment="cert")
    assert _input_findings(result) == []
    assert _fingerprint_reads(prod) == [f"SELECT fn_event_input_fingerprint('{NEW}') AS j"]
    assert not [s for s in prod.sql if "FROM tbl_event " in s]


# GATE.RENAME.05 — I132 (Q4 A): the apply on PROD compares the part event too.
# The replay sends the code that the CERT run hashed as the key as_code of
# p_expected_inputs, only when that code differs from the code on PROD.


@pytest.mark.parametrize(
    ("prod_holds", "renamed_by_this_run", "as_code"),
    [
        (OLD, True, None),
        (NEW, True, OLD),
        (OLD, False, NEW),
        (NEW, False, None),
    ],
    ids=[
        "this run renamed, prod old",
        "this run renamed, mirror first",
        "later run, prod old",
        "later run, prod renamed",
    ],
)
def test_GATE_RENAME_05_the_replay_sends_as_code_only_when_the_codes_differ(
    prod_holds, renamed_by_this_run, as_code
):
    from python.pipeline.promotion.gate import GateResult
    from python.tests import test_promotion_replay as tr

    cert, prod, listings = _replay_sides(prod_holds, renamed_by_this_run=renamed_by_this_run)

    def gate(code, target, prod_t, *, main_commit, environment, prod_code=None):
        return GateResult([])

    plan_fn = tr._plan_fn(tr._plan(event_code=prod_holds, listings=listings))
    applier = tr.FakeApplier()
    tr._replay(code=NEW, cert=cert, prod=prod, gate_fn=gate, plan_fn=plan_fn, applier=applier)
    assert applier.calls
    for call in applier.calls:
        sent = dict(call["p_expected_inputs"])
        assert sent.pop("as_code", None) == as_code
        assert sent == tr.INPUTS
        assert call["p_event_code"] == prod_holds
