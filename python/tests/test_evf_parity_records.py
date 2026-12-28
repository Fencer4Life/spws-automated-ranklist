"""EVFCHK.19–61 — the daily EVF check stops for a settled event (FR-207).

The check keeps one record file for each event. After a match, or after the admin
accepts the differences, it sends no request to EVF for the event while PROD holds the
same results. Every event and every fencer here is invented.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

import python.pipeline.evf_parity_sweep as sweep
from python.pipeline.evf_parity_record import read_records
from python.pipeline.evf_parity_sweep import (
    EXIT_DAMAGED_RECORD,
    EXIT_FAILED_READ,
    EXIT_NOT_SENT,
    accept_event,
    reopen_event,
    run_record_check,
    send_outbox,
)
from python.scrapers.evf_results import EvfAccessBlocked

SEASON = "SPWS-2098-2099"
OLD_SEASON = "SPWS-2097-2098"
CODE = "PEW2efs-2098-2099"
OTHER = "PEW3efs-2098-2099"
END = date(2098, 11, 1)
DAY = date(2098, 11, 5)

OURS = [
    {"w": "EPEE", "g": "M", "v": "V2", "n": 12, "p": 3, "surname": "TESTOWSKI", "pts": 50.0},
    {"w": "FOIL", "g": "F", "v": "V1", "n": 9, "p": 1, "surname": "PRZYKŁADOWA", "pts": 64.0},
]
EVF: list[dict[str, Any]] = [
    dict(OURS[0], surname="Testowski", country="POL"),
    dict(OURS[1], surname="Przykladowa", country="POL"),
]
V0 = {"w": "EPEE", "g": "M", "v": "V0", "n": 2, "p": 1, "surname": "ZEROWY", "pts": 10.0}


def _event(code: str = CODE, end: date = END, season: str = SEASON, start: date | None = None):
    return {
        "txt_code": code,
        "season": season,
        "dt_start": str(start or end - timedelta(days=1)),
        "dt_end": str(end),
    }


class World:
    """PROD, EVF and the record folder of a run; it counts every read."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.outbox = folder.parent / "outbox.json"
        self.events: list[dict] = [_event()]
        self.results: dict[str, list[dict]] = {CODE: list(OURS)}
        self.seasons: tuple[list[str], str | None] | Exception = ([OLD_SEASON, SEASON], SEASON)
        self.evf_events: list[dict] | Exception = [self.evf_event(501, "2098-10-31")]
        self.evf_rows: dict[int, Any] = {501: list(EVF)}
        self.discovered = 0
        self.reads: list[int] = []

    @staticmethod
    def evf_event(evf_id: int, day: str) -> dict:
        return {
            "evf_id": evf_id,
            "date": day,
            "has_results": True,
            "weapons": ["FOIL", "EPEE", "SABRE"],
        }

    # what the check reads from PROD
    def evf_events_for_check(self) -> list[dict]:
        return self.events

    def seasons_for_check(self) -> tuple[list[str], str | None]:
        if isinstance(self.seasons, Exception):
            raise self.seasons
        return self.seasons

    def evf_results_for_check(self, code: str) -> list[dict]:
        return self.results.get(code, [])

    # what the check reads from EVF
    def discover(self, _start: str, _end: str) -> list[dict]:
        self.discovered += 1
        if isinstance(self.evf_events, Exception):
            raise self.evf_events
        return self.evf_events

    def read_evf(self, evf_id: int) -> list[dict]:
        self.reads.append(evf_id)
        rows = self.evf_rows[evf_id]
        if isinstance(rows, Exception):
            raise rows
        return rows

    def run(self, today: date = DAY, days: int = 21) -> int:
        return run_record_check(
            db=self,
            discover=self.discover,
            read_evf=self.read_evf,
            folder=self.folder,
            outbox=self.outbox,
            max_age_days=days,
            today=today,
        )

    def messages(self) -> list[dict]:
        return json.loads(self.outbox.read_text(encoding="utf-8"))

    def texts(self) -> list[str]:
        return [m["text"] for m in self.messages()]

    def record(self, code: str = CODE):
        return read_records(self.folder)[code]

    def files(self) -> dict[str, str]:
        return {
            str(p.relative_to(self.folder)): p.read_text(encoding="utf-8")
            for p in sorted(self.folder.rglob("*.json"))
        }

    def differ(self) -> None:
        self.results[CODE] = [*OURS, V0]


@pytest.fixture
def world(tmp_path: Path) -> World:
    folder = tmp_path / "evf-parity"
    folder.mkdir()
    return World(folder)


def _last(text: str) -> str:
    return text.splitlines()[-1]


# --- the scope -------------------------------------------------------------


def test_EVFCHK_19_the_scope_ends_21_days_after_the_end(world):
    world.run(today=END + timedelta(days=22))
    assert world.files() == {} and world.discovered == 0
    world.run(today=END + timedelta(days=21))
    assert world.record().outcome == "matched"


def test_EVFCHK_20_an_event_that_did_not_start_is_not_in_scope(world, capsys):
    world.events = [_event(end=DAY + timedelta(days=9))]
    assert world.run() == 0
    assert world.files() == {} and world.discovered == 0
    assert "in_scope=0" in capsys.readouterr().out


def _outcome(world: World, outcome: str) -> None:
    if outcome == "not_compared":
        world.evf_rows[501] = []
    elif outcome in ("differs", "accepted"):
        world.differ()
    world.run()
    if outcome == "accepted":
        accept_event(CODE, "", folder=world.folder, outbox=world.outbox, by="x", today=DAY)
    assert world.record().outcome == outcome
    world.evf_rows[501] = list(EVF)


@pytest.mark.parametrize("outcome", ["not_compared", "matched", "differs", "accepted"])
def test_EVFCHK_21_new_results_open_an_event_again_for_21_days(world, outcome):
    _outcome(world, outcome)
    late = END + timedelta(days=40)
    world.reads.clear()
    world.run(today=late)
    assert world.reads == []  # out of scope, nothing new
    world.results[CODE] = [dict(OURS[0], pts=49.0), OURS[1]]
    world.run(today=late)
    assert world.reads == [501]
    assert world.record().opened_on == late
    assert world.record().outcome == "differs"
    world.run(today=late + timedelta(days=21))
    assert world.reads == [501, 501]
    world.run(today=late + timedelta(days=22))
    assert world.reads == [501, 501]


# --- the outcomes and the messages -----------------------------------------


def test_EVFCHK_23_nothing_from_evf_is_not_compared_and_silent(world):
    world.evf_events = []
    assert world.run() == 0
    assert world.record().outcome == "not_compared"
    assert "EVF" in (world.record().reason or "")
    assert world.messages() == []


def test_EVFCHK_24_a_match_is_recorded_and_told(world):
    world.run()
    record = world.record()
    assert record.outcome == "matched" and record.prod_fingerprint and record.evf_event == 501
    assert record.settled_on == DAY
    assert len(world.texts()) == 1
    assert _last(world.texts()[0]) == f"EVF check · {CODE}"


def test_EVFCHK_25_a_settled_event_costs_no_request(world):
    world.run()
    before = world.files()
    world.discovered = 0
    world.reads.clear()
    assert world.run(today=DAY + timedelta(days=1)) == 0
    assert world.discovered == 0 and world.reads == []
    assert world.files() == before and world.messages() == []


def test_EVFCHK_26_new_results_of_a_settled_event_are_compared(world):
    world.run()
    world.differ()
    world.run(today=DAY + timedelta(days=1))
    assert world.reads == [501, 501]
    assert world.record().outcome == "differs"


def test_EVFCHK_27_a_new_difference_is_recorded_and_told_with_the_way_to_accept(world):
    world.differ()
    world.run()
    record = world.record()
    assert record.outcome == "differs" and record.differences == 1
    assert record.first_reported == DAY
    [text] = world.texts()
    assert "ZEROWY" in text and "1 difference, first reported today." in text
    assert text.splitlines()[-2] == "To accept, reply to this message with: accept"
    assert record.difference_fingerprint
    assert _last(text) == f"EVF check · {CODE} · {record.difference_fingerprint[:8]}"


def test_EVFCHK_28_the_same_difference_is_silent(world):
    world.differ()
    world.run()
    before = world.files()
    world.run(today=DAY + timedelta(days=1))
    assert world.reads == [501, 501]
    assert world.messages() == [] and world.files() == before


def test_EVFCHK_29_a_different_difference_is_told_again(world):
    world.differ()
    world.run()
    first = _last(world.texts()[0])
    world.results[CODE] = [dict(OURS[0], pts=1.0), OURS[1], V0]
    world.run(today=DAY + timedelta(days=1))
    [text] = world.texts()
    assert "2 differences" in text and _last(text) != first


def test_EVFCHK_52_two_evf_events_are_told_one_time(world):
    world.evf_events = [world.evf_event(501, "2098-10-31"), world.evf_event(502, "2098-11-01")]
    world.run()
    assert world.record().outcome == "not_compared"
    assert "501" in (world.record().reason or "") and "502" in (world.record().reason or "")
    [text] = world.texts()
    assert "501" in text and "502" in text
    world.run(today=DAY + timedelta(days=1))
    assert world.messages() == []


def test_EVFCHK_53_a_fencer_evf_lists_without_a_place_is_named_with_the_match(world):
    unplaced = dict(EVF[0], p=9999, surname="Bezmiejsca", country="GER", pts=0.0)
    world.evf_rows[501] = [dict(EVF[0], n=13, pts=51.0), EVF[1], unplaced]
    world.evf_rows[501] += [
        dict(EVF[0], n=13, p=p, surname=f"Obcy{p}", country="GER") for p in range(1, 13) if p != 3
    ]
    world.run()
    assert world.record().outcome == "matched"
    assert "Bezmiejsca" in world.texts()[0]


def test_EVFCHK_54_an_event_with_no_result_on_prod_never_matches(world):
    world.results = {}
    world.evf_rows[501] = [dict(EVF[0], country="GER")]
    world.run()
    world.run(today=DAY + timedelta(days=1))
    assert world.record().outcome == "not_compared" and world.reads == [501, 501]


def test_EVFCHK_54_an_event_that_is_not_over_and_has_no_result_is_not_read(world):
    world.results = {}
    world.run(today=END)
    assert world.record().outcome == "not_compared" and world.discovered == 0


def test_EVFCHK_55_a_lost_event_is_a_difference(world):
    world.results = {}
    world.run()
    assert world.record().outcome == "differs"
    assert len(world.texts()) == 1


def test_EVFCHK_51_a_long_list_keeps_the_last_lines(world):
    world.results[CODE] = [dict(V0, p=i, n=110, surname=f"DŁUGIENAZWISKO{i}") for i in range(110)]
    world.run()
    [text] = [t for t in world.texts() if "To accept" in t]
    assert len(text) <= 4096
    assert "more differences" in text
    assert text.splitlines()[-2] == "To accept, reply to this message with: accept"
    assert _last(text).startswith(f"EVF check · {CODE} · ")


def test_EVFCHK_58_only_a_message_with_differences_has_a_fingerprint(world):
    world.differ()
    world.run()
    assert _last(world.texts()[0]).count("·") == 2
    accept_event(CODE, "", folder=world.folder, outbox=world.outbox, by="x", today=DAY)
    assert _last(world.texts()[0]) == f"EVF check · {CODE}"


# --- accept and reopen -----------------------------------------------------


def _accept(world: World, code: str = CODE, difference: str = "", day: date = DAY) -> int:
    return accept_event(
        code, difference, folder=world.folder, outbox=world.outbox, by="admin-login", today=day
    )


def test_EVFCHK_30_accept_settles_the_event(world):
    world.differ()
    world.run()
    fingerprint = world.record().difference_fingerprint
    assert fingerprint
    world.discovered = 0
    assert _accept(world, difference=fingerprint[:8]) == 0
    record = world.record()
    assert (record.outcome, record.settled_on, record.settled_by) == (
        "accepted",
        DAY,
        "admin-login",
    )
    assert "1 difference accepted" in world.texts()[0]
    world.run(today=DAY + timedelta(days=1))
    assert world.discovered == 0


def test_EVFCHK_31_accept_refuses_the_differences_of_an_old_message(world):
    world.differ()
    world.run()
    before = world.files()
    assert _accept(world, difference="00000000") == 0
    assert world.files() == before
    assert "not accepted" in world.texts()[0]


@pytest.mark.parametrize("outcome", ["none", "not_compared", "matched", "accepted"])
def test_EVFCHK_32_accept_refuses_an_event_with_nothing_to_accept(world, outcome):
    if outcome != "none":
        _outcome(world, outcome)
    before = world.files()
    assert _accept(world) == 0
    assert world.files() == before
    assert "not accepted" in world.texts()[0]


def test_EVFCHK_33_accept_with_no_fingerprint_takes_the_difference_of_the_record(world):
    world.differ()
    world.run()
    _accept(world)
    assert world.record().outcome == "accepted"


def test_EVFCHK_34_one_acceptance_holds_for_the_same_difference(world):
    world.differ()
    world.run()
    _accept(world)
    first = world.record().prod_fingerprint
    world.results[CODE] = [OURS[0], V0]  # a new fingerprint, the same difference
    world.evf_rows[501] = [EVF[0]]
    world.run(today=DAY + timedelta(days=1))
    assert world.record().outcome == "accepted" and world.record().prod_fingerprint != first
    assert world.messages() == []


@pytest.mark.parametrize("outcome", ["not_compared", "matched", "differs", "accepted"])
def test_EVFCHK_35_reopen_gives_a_new_comparison_and_a_new_message(world, outcome):
    _outcome(world, outcome)
    late = END + timedelta(days=60)
    assert reopen_event(CODE, folder=world.folder, outbox=world.outbox, today=late) == 0
    record = world.record()
    assert record.outcome == "not_compared"
    assert record.prod_fingerprint is None and record.difference_fingerprint is None
    assert "reopened" in world.texts()[0]
    world.reads.clear()
    world.run(today=late)
    assert world.reads == [501] and len(world.messages()) == 1


def test_EVFCHK_59_reopen_refuses_an_event_with_no_record(world):
    assert reopen_event("PEW9-2098-2099", folder=world.folder, outbox=world.outbox, today=DAY) == 0
    assert world.files() == {}
    assert "not reopened" in world.texts()[0]


def test_EVFCHK_56_a_refusal_is_still_told(world):
    _accept(world, code="PEW9-2098-2099")
    [message] = world.messages()
    assert "no check record" in message["text"]


# --- the last-day notice ---------------------------------------------------


def _notices(world: World) -> list[str]:
    return [m["text"] for m in world.messages() if m["kind"] == "notice"]


def test_EVFCHK_36_the_last_day_notice_goes_out_one_time(world):
    world.events = [_event(start=END, end=END)]
    world.evf_events = []
    world.run(today=END)
    world.run(today=END + timedelta(days=20))
    assert _notices(world) == []
    world.run(today=END + timedelta(days=21))
    assert len(_notices(world)) == 1 and CODE in _notices(world)[0]
    world.run(today=END + timedelta(days=22))
    assert _notices(world) == []


def test_EVFCHK_36_a_day_with_no_run_does_not_lose_the_notice(world):
    world.events = [_event(start=END, end=END)]
    world.evf_events = []
    world.run(today=END)
    world.run(today=END + timedelta(days=24))
    assert len(_notices(world)) == 1


def test_EVFCHK_36_an_event_that_opens_again_gets_a_second_notice(world):
    world.events = [_event(start=END, end=END)]
    world.evf_events = []
    world.run(today=END)
    world.run(today=END + timedelta(days=21))
    late = END + timedelta(days=32)
    world.results[CODE] = OURS[:1]
    world.run(today=late)
    assert world.record().notice_on is None
    world.run(today=late + timedelta(days=21))
    assert len(_notices(world)) == 1


def test_EVFCHK_37_a_record_stays_after_the_scope(world):
    world.run()
    world.run(today=END + timedelta(days=90))
    assert world.record().outcome == "matched"


# --- failed reads ----------------------------------------------------------


def test_EVFCHK_38_the_first_blocked_run_is_green_and_the_second_is_red(world, capsys):
    good = world.evf_events
    world.evf_events = EvfAccessBlocked("bot check")
    assert world.run() == 0
    assert world.record().read_blocked_on == DAY and world.messages() == []
    assert world.run(today=DAY + timedelta(days=1)) == EXIT_FAILED_READ
    assert "EvfAccessBlocked" in capsys.readouterr().out
    world.evf_events = good
    assert world.run(today=DAY + timedelta(days=2)) == 0
    assert world.record().read_blocked_on is None and world.record().outcome == "matched"
    world.differ()
    world.evf_events = EvfAccessBlocked("bot check")
    assert world.run(today=DAY + timedelta(days=3)) == 0


def _two_events(world: World) -> None:
    world.events = [_event(), _event(OTHER, END - timedelta(days=12))]
    world.results[OTHER] = list(OURS)
    world.evf_events = [world.evf_event(501, "2098-10-31"), world.evf_event(502, "2098-10-20")]
    world.evf_rows[502] = RuntimeError("row TESTOWSKI broke")


def test_EVFCHK_39_a_failed_read_is_red_at_once_and_the_other_records_are_written(world, capsys):
    _two_events(world)
    assert world.run() == EXIT_FAILED_READ
    assert world.record().outcome == "matched"
    assert world.record(OTHER).outcome == "not_compared"
    out = capsys.readouterr().out
    assert f"Read failed: {OTHER}: RuntimeError" in out and "TESTOWSKI" not in out


def test_EVFCHK_49_a_failed_read_does_not_lose_a_new_difference(world):
    _two_events(world)
    world.differ()
    assert world.run() == EXIT_FAILED_READ
    assert world.record().outcome == "differs"
    assert [m["kind"] for m in world.messages()] == ["difference"]


def test_EVFCHK_60_the_fingerprint_is_written_only_after_a_good_read(world):
    world.run()
    settled = world.record().prod_fingerprint
    world.differ()
    good = world.evf_events
    world.evf_events = RuntimeError("down")
    world.run(today=DAY + timedelta(days=1))
    assert world.record().prod_fingerprint == settled
    world.evf_events = good
    world.run(today=DAY + timedelta(days=2))
    assert world.record().outcome == "differs"


def test_EVFCHK_60_the_opened_date_does_not_move_while_the_results_stay(world):
    world.evf_events = []
    world.run()
    world.results[CODE] = OURS[:1]
    world.run(today=DAY + timedelta(days=1))
    world.run(today=DAY + timedelta(days=2))
    assert world.record().opened_on == DAY + timedelta(days=1)


def test_EVFCHK_61_no_exit_code_is_the_code_of_a_crash():
    codes = {EXIT_DAMAGED_RECORD, EXIT_FAILED_READ, EXIT_NOT_SENT}
    assert codes == {2, 3, 4}


def test_EVFCHK_41_a_damaged_record_stops_the_run_before_a_write(world, capsys):
    (world.folder / SEASON).mkdir()
    (world.folder / SEASON / f"{OTHER}.json").write_text("{broken", encoding="utf-8")
    before = world.files()
    assert world.run() == EXIT_DAMAGED_RECORD
    assert f"{SEASON}/{OTHER}.json" in capsys.readouterr().out
    assert world.files() == before and world.discovered == 0 and not world.outbox.exists()


# --- privacy ---------------------------------------------------------------


def test_EVFCHK_40_no_surname_reaches_a_file_or_the_run_log(world, capsys):
    world.differ()
    world.run()
    out = capsys.readouterr().out
    assert f"{CODE} differs" in out
    for surname in ("TESTOWSKI", "PRZYKŁADOWA", "ZEROWY", "Testowski"):
        assert surname not in out
        assert surname not in "".join(world.files().values())


# --- the season folder -----------------------------------------------------


def _old_season(world: World) -> str:
    code = "PEW9efs-2097-2098"
    world.events = [_event(code, season=OLD_SEASON)]
    world.results = {code: list(OURS)}
    world.run()
    assert (world.folder / OLD_SEASON / f"{code}.json").is_file()
    return code


def test_EVFCHK_42_and_43_the_folder_goes_after_the_last_scope_of_its_season(world):
    (world.folder / "README.txt").write_text("what this folder is", encoding="utf-8")
    _old_season(world)  # the new season is active already
    world.run(today=END + timedelta(days=21))
    assert (world.folder / OLD_SEASON).is_dir()
    world.run(today=DAY + timedelta(days=22))
    assert not (world.folder / OLD_SEASON).exists()
    assert (world.folder / "README.txt").is_file()


def test_EVFCHK_42_the_folder_of_the_active_season_stays(world):
    world.run()
    world.run(today=END + timedelta(days=200))
    assert (world.folder / SEASON).is_dir()


def test_EVFCHK_44_no_folder_goes_without_a_known_active_season(world, capsys):
    _old_season(world)
    late = END + timedelta(days=90)
    world.seasons = ([OLD_SEASON, SEASON], None)
    assert world.run(today=late) == 0
    assert (world.folder / OLD_SEASON).is_dir()
    world.seasons = RuntimeError("down")
    assert world.run(today=late) == EXIT_FAILED_READ
    assert (world.folder / OLD_SEASON).is_dir()
    world.seasons = ([SEASON], SEASON)
    world.run(today=late)
    assert (world.folder / OLD_SEASON).is_dir()
    assert f"{OLD_SEASON} is not the code of a season" in capsys.readouterr().out


# --- the send step ---------------------------------------------------------


def test_EVFCHK_50_the_send_step_sends_each_message_and_logs_no_text(world, capsys):
    world.differ()
    world.run()
    [text] = world.texts()
    sent: list[str] = []

    def send(message: str) -> bool:
        sent.append(message)
        return True

    assert send_outbox(world.outbox, world.folder, send, pause=0) == 0
    assert sent == [text]
    assert "ZEROWY" not in capsys.readouterr().out


def test_EVFCHK_57_a_refused_message_is_due_in_the_next_run(world):
    world.differ()
    world.run()
    tries: list[str] = []

    def refuse(message: str) -> bool:
        tries.append(message)
        return False

    assert send_outbox(world.outbox, world.folder, refuse, pause=0) == EXIT_NOT_SENT
    assert len(tries) == 3
    assert world.record().message_due == "difference"
    world.run(today=DAY + timedelta(days=1))
    assert "ZEROWY" in world.texts()[0] and "To accept" in world.texts()[0]
    assert world.record().message_due is None


def test_EVFCHK_57_a_due_message_of_a_settled_event_costs_no_request(world):
    world.run()
    send_outbox(world.outbox, world.folder, lambda _: False, pause=0)
    assert world.record().message_due == "match"
    world.discovered = 0
    world.run(today=DAY + timedelta(days=1))
    [text] = world.texts()
    assert CODE in text and "matched" in text and world.discovered == 0
    assert world.record().message_due is None


def test_EVFCHK_57_a_refusal_with_no_record_is_red(world):
    _accept(world, code="PEW9-2098-2099")
    assert send_outbox(world.outbox, world.folder, lambda _: False, pause=0) == EXIT_NOT_SENT
    assert world.files() == {}


# --- the program with no records -------------------------------------------


def test_EVFCHK_45_without_records_the_program_is_the_program_of_before(monkeypatch, tmp_path):
    import python.pipeline.db_connector as db_connector

    seen: dict[str, Any] = {}

    def run_check(**kwargs):
        seen.update(kwargs)
        return sweep.CheckCounters(checked=1)

    monkeypatch.setattr(sweep, "run_check", run_check)
    monkeypatch.setattr(db_connector, "create_db_connector", lambda: "db")
    monkeypatch.setattr("sys.argv", ["evf_parity_sweep"])
    monkeypatch.chdir(tmp_path)
    assert sweep.main() == 0
    assert seen["max_age_days"] == 60 and seen["evf_empty_stop_days"] == 30
    assert seen["db"] == "db"
    assert list(tmp_path.iterdir()) == []


def test_EVFCHK_45_the_program_with_records_uses_the_record_check(monkeypatch, tmp_path):
    import python.pipeline.db_connector as db_connector

    seen: dict[str, Any] = {}

    def run(**kwargs):
        seen.update(kwargs)
        return 3

    monkeypatch.setattr(sweep, "run_record_check", run)
    monkeypatch.setattr(db_connector, "create_db_connector", lambda: "db")
    monkeypatch.setattr(
        "sys.argv",
        ["evf_parity_sweep", "--records", str(tmp_path), "--outbox", str(tmp_path / "o.json")],
    )
    assert sweep.main() == 3
    assert seen["max_age_days"] == 21 and seen["folder"] == tmp_path
