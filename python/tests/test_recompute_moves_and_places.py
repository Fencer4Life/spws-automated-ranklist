"""RORD — a recompute reports the results it moves and checks the places (FR-183).

Plan doc/plans/recompute-keeps-fenced-order-on-vcat-move-2026-12-02.html,
release 1 (H14, I8, I11). On 14 Jul 2026 a birth-year confirmation moved one
fencer from V0 to V1 in two SPWS events. Nobody saw the move, and her old place
collided with another fencer's place. Release 1 changes no place. It makes the
move visible and checks the places after each recompute:

- RORD.08  the move report names the fencer id and both tournament codes,
           and the job log holds counts only;
- RORD.03  one message for the SPWS event, whatever the number of moves;
- RORD.07  the place check reports a gap and a new repeated place, and never
           raises.

The report and the check never raise and never block a write (the rule of
29 Nov 2026: unexpected data is accepted and reported).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from python.pipeline import run as run_module
from python.pipeline.core.contract import Services
from python.pipeline.engine.flows import Flow, FlowParams
from python.pipeline.recompute import worker

EVENT = {"id_event": 9, "txt_code": "PPW1-2024-2025", "id_season": 3}
V0 = "PPW1-V0-F-EPEE-2024-2025"
V1 = "PPW1-V1-F-EPEE-2024-2025"


def _row(fencer, place, vcat, by, *, tid, code, n=3):
    return {
        "id_fencer": fencer,
        "place": place,
        "enum_age_category": vcat,
        "int_birth_year": by,
        "weapon": "EPEE",
        "gender": "F",
        "date": "2025-06-14",
        "id_tournament": tid,
        "tournament_code": code,
        "participant_count": n,
    }


def _tournaments(*pairs):
    return [
        {
            "id_tournament": tid,
            "enum_weapon": "EPEE",
            "enum_gender": "F",
            "enum_age_category": vcat,
            "enum_type": "PPW",
            "txt_code": code,
        }
        for tid, vcat, code in pairs
    ]


def _db(rows, tournaments_before, tournaments_after=None):
    db = MagicMock()
    db.get_type_engine.return_value = "EVF_CLASSIC_V1_2025_2026"
    db.fetch_event_results.return_value = rows
    db.fetch_birth_years_batch.return_value = {r["id_fencer"]: r["int_birth_year"] for r in rows}
    db.fetch_event_tournaments.side_effect = [
        tournaments_before,
        tournaments_after if tournaments_after is not None else tournaments_before,
    ]
    ids = {"V0": 11, "V1": 12}
    db.find_or_create_tournament.side_effect = lambda ev, w, g, v, d, t, **kw: ids[v]
    db.ingest_results.return_value = {"ok": True}
    return db


def _recompute(db):
    cfg = {"id_event": 9, "season_end_year": 2025, "event": EVENT}
    return run_module.run_flow(
        FlowParams(Flow.RECOMPUTE_DOMESTIC, id_event=9), svc=Services(db=db, config=cfg)
    )


# Fencer 260 (born 1985) is stored under V0, but 2025 - 1985 = 40 is V1.
MOVER = _row(260, 2, "V0", 1985, tid=11, code=V0)
V0_STAYS = _row(82, 1, "V0", 1990, tid=11, code=V0)
V1_STAYS = _row(118, 1, "V1", 1980, tid=12, code=V1)


# ---------------------------------------------------------------------------
# RORD.08 — the move report in Commit._commit_recompute
# ---------------------------------------------------------------------------


class TestMoveReport:
    def test_a_result_that_changes_vcat_is_listed(self):
        """RORD.08 the entry names the fencer id, the place and both tournament codes."""
        db = _db(
            [MOVER, V0_STAYS, V1_STAYS],
            _tournaments((11, "V0", V0), (12, "V1", V1)),
        )
        committed = _recompute(db).get("committed")
        assert committed["moved"] == [
            {
                "id_fencer": 260,
                "place": 2,
                "weapon": "EPEE",
                "gender": "F",
                "from_vcat": "V0",
                "to_vcat": "V1",
                "from_tournament": V0,
                "to_tournament": V1,
            }
        ]

    def test_nothing_is_listed_when_no_result_moves(self):
        """RORD.08 a recompute that changes no category reports no move."""
        db = _db(
            [V0_STAYS, V1_STAYS],
            _tournaments((11, "V0", V0), (12, "V1", V1)),
        )
        assert _recompute(db).get("committed")["moved"] == []

    def test_a_tournament_the_move_creates_is_named(self):
        """RORD.08 the target bracket did not exist before the write: its code is read after."""
        db = _db(
            [MOVER, V0_STAYS],
            _tournaments((11, "V0", V0)),
            _tournaments((11, "V0", V0), (12, "V1", V1)),
        )
        (move,) = _recompute(db).get("committed")["moved"]
        assert (move["from_tournament"], move["to_tournament"]) == (V0, V1)

    def test_the_module_is_recorded_for_the_place_check(self):
        """RORD.07 the place check applies to the classic module only; the commit says which ran."""
        db = _db([V0_STAYS], _tournaments((11, "V0", V0)))
        assert _recompute(db).get("committed")["module"] == "PER_CATEGORY_RENUMBER"

    def test_a_failing_code_lookup_never_blocks_the_write(self):
        """RORD.08 the report is built after the writes; a failed lookup names no code, nothing else."""
        db = _db([MOVER, V0_STAYS], _tournaments((11, "V0", V0)))
        db.fetch_event_tournaments.side_effect = [
            _tournaments((11, "V0", V0)),
            RuntimeError("database down"),
        ]
        committed = _recompute(db).get("committed")
        assert committed["persisted"] is True
        (move,) = committed["moved"]
        assert (move["id_fencer"], move["from_vcat"], move["to_vcat"]) == (260, "V0", "V1")
        assert move["to_tournament"] is None
        assert db.ingest_results.call_count == 2


# ---------------------------------------------------------------------------
# RORD.08 / RORD.03 — the message and the job log in the worker
# ---------------------------------------------------------------------------


class _Ctx:
    """The one thing the worker reads from a finished flow: ctx.get(key)."""

    def __init__(self, **data):
        self._data = data

    def get(self, key, default=None):
        return self._data.get(key, default)


def _move(fencer=260, place=2, frm=V0, to=V1):
    return {
        "id_fencer": fencer,
        "place": place,
        "weapon": "EPEE",
        "gender": "F",
        "from_vcat": "V0",
        "to_vcat": "V1",
        "from_tournament": frm,
        "to_tournament": to,
    }


def _run_worker(moves, *, notifier, rows_before=(), rows_after=(), module="PER_CATEGORY_RENUMBER"):
    db = MagicMock()
    db.find_event_by_id.return_value = EVENT
    db.fetch_event_results.side_effect = [list(rows_before), list(rows_after)]
    ctx = _Ctx(committed={"persisted": True, "moved": moves, "module": module})
    with (
        patch("python.pipeline.run.run_flow", return_value=ctx),
        patch("python.pipeline.joined_brackets.joining_check.run_joining_check"),
    ):
        worker._default_run_recompute(9, db=db, svc=Services(db=db, notifier=notifier))
    return db


class TestMoveMessage:
    def test_one_message_names_fencer_codes_and_place(self):
        """RORD.08 the message gives the fencer id, both tournament codes and the place."""
        notifier = MagicMock()
        _run_worker([_move()], notifier=notifier)
        assert notifier.warning.call_count == 1
        text = notifier.warning.call_args.args[0]
        for part in ("PPW1-2024-2025", "260", V0, V1, "place 2"):
            assert part in text

    def test_two_moves_of_one_event_are_one_message(self):
        """RORD.03 one message for the SPWS event, whatever the number of moves."""
        notifier = MagicMock()
        _run_worker([_move(260, 2), _move(275, 4)], notifier=notifier)
        assert notifier.warning.call_count == 1
        text = notifier.warning.call_args.args[0]
        assert "260" in text and "275" in text

    def test_no_message_when_nothing_moved(self):
        """RORD.08 a recompute without a move sends nothing."""
        notifier = MagicMock()
        _run_worker([], notifier=notifier)
        notifier.warning.assert_not_called()

    def test_the_job_log_holds_counts_only(self, capsys):
        """RORD.08 the CI job log is public: a count, no fencer id and no tournament code."""
        _run_worker([_move()], notifier=MagicMock())
        out = capsys.readouterr().out
        assert "moved 1" in out
        assert "260" not in out
        assert V0 not in out and V1 not in out

    def test_a_failing_notifier_never_raises(self):
        """RORD.08 a lost message never fails the recompute."""
        notifier = MagicMock()
        notifier.warning.side_effect = RuntimeError("telegram down")
        _run_worker([_move()], notifier=notifier)

    def test_without_a_notifier_nothing_raises(self):
        """RORD.08 LOCAL has no Telegram token: the move is counted in the log only."""
        _run_worker([_move()], notifier=None)


# ---------------------------------------------------------------------------
# RORD.07 — the place check
# ---------------------------------------------------------------------------


def _places(code, *places, tid=12):
    return [
        {"id_fencer": 1000 + i, "place": p, "id_tournament": tid, "tournament_code": code}
        for i, p in enumerate(places)
    ]


class TestPlaceCheck:
    def test_a_gap_is_reported(self):
        """RORD.07 places 1, 2, 4: no place 3."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            rows_before=_places(V1, 1, 2, 3),
            rows_after=_places(V1, 1, 2, 4),
        )
        assert notifier.warning.call_count == 1
        text = notifier.warning.call_args.args[0]
        assert V1 in text and "no place 3" in text

    def test_a_new_repeated_place_is_reported(self):
        """RORD.07 two results hold place 2 after the recompute and did not before."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            rows_before=_places(V1, 1, 2, 3),
            rows_after=_places(V1, 1, 2, 2),
        )
        text = notifier.warning.call_args.args[0]
        assert V1 in text and "place 2" in text and "2 results" in text

    def test_a_repeated_place_that_was_there_before_is_silent(self):
        """RORD.07 a tie the tournament already had is not news."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            rows_before=_places(V1, 1, 2, 3, 3),
            rows_after=_places(V1, 1, 2, 3, 3),
        )
        notifier.warning.assert_not_called()

    def test_a_tie_without_a_gap_is_silent_when_it_is_not_new(self):
        """RORD.07 places 1, 2, 2, 3 are dense: no gap."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            rows_before=_places(V1, 1, 2, 2, 3),
            rows_after=_places(V1, 1, 2, 2, 3),
        )
        notifier.warning.assert_not_called()

    def test_a_new_tournament_with_a_repeated_place_is_reported(self):
        """RORD.07 the move created the bracket: it had no repeated place before."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            rows_before=_places(V0, 1, 2, 3, tid=11),
            rows_after=_places(V0, 1, 2, 3, tid=11) + _places(V1, 1, 2, 2),
        )
        assert V1 in notifier.warning.call_args.args[0]

    def test_a_joined_bracket_keeps_its_gaps(self):
        """RORD.07 under the 2026/27 engine a category keeps the joined places: gaps are normal."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            module="JOINED_BRACKET_CATEGORY_PLACE",
            rows_before=_places(V1, 1, 2, 5),
            rows_after=_places(V1, 1, 2, 5),
        )
        notifier.warning.assert_not_called()

    def test_an_international_tournament_is_not_checked(self):
        """RORD.07 an international result keeps the source place (ADR-105)."""
        notifier = MagicMock()
        _run_worker(
            [],
            notifier=notifier,
            module="SOURCE_FIELD_PLACE",
            rows_before=_places(V1, 3, 7),
            rows_after=_places(V1, 3, 7),
        )
        notifier.warning.assert_not_called()

    def test_a_failing_read_never_raises(self):
        """RORD.07 the check reports only; a database error ends it quietly."""
        db = MagicMock()
        db.find_event_by_id.return_value = EVENT
        db.fetch_event_results.side_effect = RuntimeError("database down")
        ctx = _Ctx(committed={"persisted": True, "moved": [], "module": "PER_CATEGORY_RENUMBER"})
        with (
            patch("python.pipeline.run.run_flow", return_value=ctx),
            patch("python.pipeline.joined_brackets.joining_check.run_joining_check"),
        ):
            worker._default_run_recompute(9, db=db, svc=Services(db=db, notifier=MagicMock()))

    def test_a_skipped_commit_is_not_checked(self):
        """RORD.07 a flow that wrote nothing (skipped commit) leaves the places alone."""
        notifier = MagicMock()
        db = MagicMock()
        db.find_event_by_id.return_value = EVENT
        db.fetch_event_results.side_effect = [_places(V1, 1, 2, 4), _places(V1, 1, 2, 4)]
        ctx = _Ctx(committed={"skipped": True})
        with (
            patch("python.pipeline.run.run_flow", return_value=ctx),
            patch("python.pipeline.joined_brackets.joining_check.run_joining_check"),
        ):
            worker._default_run_recompute(9, db=db, svc=Services(db=db, notifier=notifier))
        notifier.warning.assert_not_called()


# ---------------------------------------------------------------------------
# RORD.08 — the code of the stored tournament travels with the row
# ---------------------------------------------------------------------------


class TestStoredTournamentCode:
    def test_the_fetch_returns_the_tournament_code(self):
        """RORD.08 fetch_event_results selects txt_code and returns it per row."""
        from python.pipeline.db_connector import DbConnector

        sb = MagicMock()
        tournaments, results = MagicMock(), MagicMock()
        tournaments.data = [
            {
                "id_tournament": 11,
                "txt_code": V0,
                "enum_weapon": "EPEE",
                "enum_gender": "F",
                "enum_age_category": "V0",
                "dt_tournament": "2025-06-14",
                "int_participant_count": 3,
                "url_results": None,
                "txt_joined_order": None,
            }
        ]
        results.data = [{"id_fencer": 260, "int_place": 2, "id_tournament": 11}]
        sb.table.return_value.select.return_value.eq.return_value.execute.return_value = tournaments
        sb.table.return_value.select.return_value.in_.return_value.execute.return_value = results
        db = DbConnector(sb)
        db.fetch_birth_years_batch = MagicMock(return_value={260: 1985})
        (row,) = db.fetch_event_results(9)
        selected = " ".join(str(c.args[0]) for c in sb.table.return_value.select.call_args_list)
        assert "txt_code" in selected
        assert row["tournament_code"] == V0

    def test_the_event_tournaments_select_the_code(self):
        """RORD.08 fetch_event_tournaments names each tournament's code."""
        from python.pipeline.db_connector import DbConnector

        sb = MagicMock()
        sb.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []
        DbConnector(sb).fetch_event_tournaments(9)
        assert "txt_code" in sb.table.return_value.select.call_args.args[0]

    def test_load_committed_carries_the_code(self):
        """RORD.08 the loader puts the stored tournament's code on each match."""
        from python.pipeline.core.contract import Context
        from python.pipeline.plugins.recompute import LoadCommitted

        db = _db([MOVER], _tournaments((11, "V0", V0)))
        ctx = Context()
        plugin = LoadCommitted()
        ctx._begin(plugin)
        plugin.run(ctx, Services(db=db, config={"id_event": 9, "season_end_year": 2025}))
        ctx._end()
        (match,) = ctx.get("matches")
        assert match.stored_tournament_code == V0
