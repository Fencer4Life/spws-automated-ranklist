"""PROMO.REPLAY.01–28 — promote replays a verified CERT run on PROD (ADR-108 §6, build step 12).

Promote copies nothing from CERT. It takes the exact event code, the latest CERT
run of the event (whose commit must be the one checked out), re-runs the gate,
checks what PROD holds, plans the same ingestion against PROD (reads only),
compares the plan with the CERT run (listing hashes, created fencers, birth-year
moves), and applies it through fn_promote_event_apply: a dry run that must report
the CERT run's result fingerprint, then the apply. After the commit it reports,
drains PROD's recompute queue and compares every event the drain touched with
CERT. A refusal names what to do and writes nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from python.pipeline.promotion import replay
from python.pipeline.promotion.gate import Finding, GateResult
from python.pipeline.promotion.plan import Plan, PlanRefused
from python.pipeline.promotion.run_record import start_list_sha256
from python.scrapers.pzsz_start_list import Starter

CODE = "PPW1-2026-2027"
COMMIT = "a" * 40
FP = "f" * 64
FP_DAY1 = "d" * 64
INPUTS = {"schema": "s", "roster": "r", "registrations": "g", "season": "n", "event": "e"}
ROOT = Path(__file__).parents[2]


def _listings(**hashes: str) -> dict:
    rounds = [
        {"name": n, "uuid": f"u-{n}", "status": "committed", "sha256": h} for n, h in hashes.items()
    ]
    return {"schedule": {"sha256": "sched", "kept": len(rounds), "skipped": []}, "rounds": rounds}


def _run(**over: Any) -> dict:
    run = {
        "id_ingest_run": 7,
        "txt_event_code": CODE,
        "txt_status": "FINISHED",
        "txt_git_commit": COMMIT,
        "int_season_end_year": 2027,
        "url_event": "https://www.fencingtimelive.com/tournaments/eventSchedule/X",
        "jsonb_input_parts": INPUTS,
        "jsonb_listings": _listings(A="h1", B="h2"),
        "jsonb_master_data": {
            "created": [{"id_fencer": 900, "surname": "NOWAK", "first_name": "Jan"}],
            "birth_year_moved": [
                {"id_fencer": 12, "from": 1970, "to": 1968, "estimated_to": False}
            ],
        },
        "txt_result_fingerprint": FP,
    }
    run.update(over)
    return run


def _plan(**over: Any) -> Plan:
    plan = Plan(
        event_code=CODE,
        url_event=_run()["url_event"],
        ops=[
            {"op": "insert_fencer", "id_fencer": 900, "fencer": {"txt_surname": "NOWAK"}},
            {
                "op": "update_fencer_birth_year",
                "id_fencer": 12,
                "birth_year": 1968,
                "estimated": False,
            },
            {"op": "ingest_results", "tournament": -1, "rows": []},
        ],
        created=[{"id_fencer": 900, "surname": "NOWAK", "first_name": "Jan"}],
        listings=_listings(A="h1", B="h2"),
        status="IN_PROGRESS",
    )
    for k, v in over.items():
        setattr(plan, k, v)
    return plan


class FakeSide:
    """One database as replay reads it, without SQL."""

    def __init__(self, name: str, **over: Any):
        self.name = name
        self.transport = object()
        self.events = over.pop("events", [CODE, "PPW2-2026-2027"])
        self.run = over.pop("run", _run())
        self.earlier = over.pop("earlier", [])
        self.state = over.pop(
            "state", {"status": "PLANNED", "fingerprint": "0" * 64, "has_results": False}
        )
        self.ids = over.pop("ids", {})
        self.fps = over.pop("fps", {})
        self.stored = over.pop("stored", [])
        self.olds = over.pop("olds", None)
        self.sends = over.pop("sends", {})
        self.calls: list[str] = []

    def codes(self, text: str) -> tuple[bool, list[str]]:
        return text in self.events, sorted(c for c in self.events if c.startswith(text))

    def latest_run(self, code: str) -> dict | None:
        self.calls.append("latest_run")
        return self.run

    def earlier_fingerprints(self, code: str, before: int) -> list[str]:
        return list(self.earlier)

    def open_fencer_sends(self, code: str, run_id: int) -> dict[str, list[str]]:
        """The fencer sends of the run that are not done (PRWAIT, ADR-129 R23)."""
        self.calls.append("open_fencer_sends")
        return {k: list(self.sends.get(k, [])) for k in ("waiting", "sending", "after")}

    def old_codes(self, code: str) -> list[str]:
        """The old codes of the event (Q22 A): `olds`, else the one that the
        latest run keeps when it gave the event its code."""
        if self.olds is not None:
            return list(self.olds)
        change = ((self.run or {}).get("jsonb_listings") or {}).get("event_weapons") or {}
        return [change["old_code"]] if change.get("old_code") else []

    def event_state(self, code: str) -> dict | None:
        return self.state

    def codes_of(self, ids: list[int]) -> list[str]:
        return sorted(self.ids[i] for i in ids if i in self.ids)

    def fingerprints(self, codes: list[str]) -> dict[str, str]:
        return {c: self.fps.get(c, FP if c == CODE else "x") for c in codes}

    def start_list(self, pzsz_event: int, weapon: str, gender: str, sha256: str) -> dict | None:
        self.calls.append(f"start_list {weapon}/{gender}")
        return next(
            (
                r
                for r in self.stored
                if (r["id_pzsz_event"], r["enum_weapon"], r["enum_gender"], r["txt_sha256"])
                == (pzsz_event, weapon, gender, sha256)
            ),
            None,
        )


class FakeProdDb:
    def __init__(self, before: dict[int, tuple[int, bool]] | None = None):
        self.before = before if before is not None else {12: (1970, False)}

    def fetch_fencer_basics_batch(self, ids: list[int]) -> dict[int, dict]:
        return {
            i: {"int_birth_year": self.before[i][0], "bool_birth_year_estimated": self.before[i][1]}
            for i in ids
            if i in self.before
        }


class FakeApplier:
    def __init__(self, dry: str | None = f"PROMOTE_DRY_RUN_OK {FP}", real: Any = None):
        self.dry = dry
        self.real = (
            real if real is not None else {"skipped": False, "writes": 58, "fingerprint": FP}
        )
        self.calls: list[dict] = []

    def apply(self, params: dict) -> dict:
        self.calls.append(params)
        if params["p_dry_run"]:
            if self.dry is None:
                return {"returned": True}
            raise replay.ApplyError(self.dry)
        if isinstance(self.real, Exception):
            raise self.real
        return self.real


class FakeAfter:
    def __init__(self, rounds: list[list[int]] | None = None):
        self.rounds = list(rounds if rounds is not None else [[31, 32], []])
        self.order: list[str] = []

    def report(self, plan: Plan, code: str) -> None:
        self.order.append("report")

    def drain(self) -> list[int]:
        self.order.append("drain")
        return self.rounds.pop(0) if self.rounds else []


class _Gate:
    def __init__(self, passed: bool = True):
        self.passed = passed
        self.seen: list[dict] = []

    def __call__(self, code, target, prod, *, main_commit, environment):
        self.seen.append({"code": code, "main_commit": main_commit, "environment": environment})
        if self.passed:
            return GateResult([])
        return GateResult([Finding("identity.pending", "identity", "PENDING row for X")])


def _gate(passed: bool = True) -> _Gate:
    return _Gate(passed)


class _PlanFn:
    def __init__(self, plan: Plan | Exception | None = None):
        self.plan = plan
        self.calls: list[dict] = []

    def __call__(
        self,
        code,
        season_end_year,
        prod_db,
        *,
        url_event,
        created,
        pzsz_event=None,
        pzsz_start_lists=None,
        sources=None,
        taken=None,
    ):
        self.calls.append(
            {
                "code": code,
                "season": season_end_year,
                "url": url_event,
                "created": created,
                "pzsz_event": pzsz_event,
                "pzsz_start_lists": pzsz_start_lists,
                "sources": sources,
                "taken": taken,
            }
        )
        if isinstance(self.plan, Exception):
            raise self.plan
        return self.plan if self.plan is not None else _plan()


_SL_HASH = start_list_sha256([Starter("Testowy Jan", 1971)])


def _stored_row() -> dict:
    return {
        "id_pzsz_start_list": 1,
        "id_pzsz_event": 4588,
        "id_pzsz_tournament": 10628,
        "enum_weapon": "SABRE",
        "enum_gender": "M",
        "txt_sha256": _SL_HASH,
        "jsonb_starters": [["Testowy Jan", 1971]],
        "txt_source": "pzszerm.pl",
        "ts_captured": "2026-10-01T06:00:00+00:00",
    }


def _pzsz_listings() -> dict:
    """A PZSz run's listings: one round, with the start list it used."""
    listings = _listings(A="h1")
    listings["rounds"][0].update(weapon="SABRE", gender="M", start_list_sha256=_SL_HASH)
    listings["pzsz_event"] = 4588
    return listings


def _pzsz_cert(stored: list[dict]) -> FakeSide:
    """CERT holding a PZSz run that used one start list, and what is stored."""
    return FakeSide("cert", run=_run(jsonb_listings=_pzsz_listings()), stored=stored)


def _plan_fn(plan: Plan | Exception | None = None) -> _PlanFn:
    return _PlanFn(plan)


def _replay(**over: Any) -> tuple[replay.Outcome, dict]:
    parts = {
        "cert": over.pop("cert", FakeSide("cert")),
        "prod": over.pop("prod", FakeSide("prod", run=None)),
        "prod_db": over.pop("prod_db", FakeProdDb()),
        "applier": over.pop("applier", FakeApplier()),
        "after": over.pop("after", FakeAfter()),
        "gate_fn": over.pop("gate_fn", _gate()),
        "plan_fn": over.pop("plan_fn", _plan_fn()),
    }
    code = over.pop("code", CODE)
    outcome = replay.replay(code, commit=over.pop("commit", COMMIT), **parts, **over)
    return outcome, parts


def _refused(**over: Any) -> tuple[replay.PromoteRefused, dict]:
    parts = {
        "applier": over.pop("applier", FakeApplier()),
        "after": over.pop("after", FakeAfter()),
        "plan_fn": over.pop("plan_fn", _plan_fn()),
    }
    with pytest.raises(replay.PromoteRefused) as e:
        _replay(**parts, **over)
    return e.value, parts


class TestCode:
    def test_an_exact_code_is_used_and_a_prefix_is_answered_with_the_codes(self):
        """PROMO.REPLAY.01 — promote takes an exact code; a prefix or an unknown code refuses,
        listing the codes it matches."""
        assert replay.resolve_code(CODE, True, [CODE]) == CODE
        with pytest.raises(replay.PromoteRefused) as e:
            replay.resolve_code("PPW", False, [CODE, "PPW2-2026-2027"])
        assert "PPW1-2026-2027" in str(e.value) and "PPW2-2026-2027" in str(e.value)
        with pytest.raises(replay.PromoteRefused, match="no event"):
            replay.resolve_code("XYZ", False, [])

    def test_the_run_must_be_the_checked_out_commit(self):
        """PROMO.REPLAY.02 — the CERT run's commit is the code that runs; otherwise nothing is planned."""
        e, parts = _refused(commit="b" * 40)
        assert "checked out" in str(e) and COMMIT in str(e)
        assert parts["plan_fn"].calls == [] and parts["applier"].calls == []

    def test_no_recorded_run_refuses(self):
        """PROMO.REPLAY.03 — no CERT run of the event: ingest CERT first."""
        e, _ = _refused(cert=FakeSide("cert", run=None))
        assert "ingest-event.yml" in str(e)


class TestGateAndProd:
    def test_the_gate_runs_again_read_only_and_a_block_refuses(self):
        """PROMO.REPLAY.04 — every gate check runs again; a blocking finding refuses and is listed."""
        gate_fn = _gate(passed=False)
        e, parts = _refused(gate_fn=gate_fn)
        assert gate_fn.seen == [{"code": CODE, "main_commit": COMMIT, "environment": "cert"}]
        assert "PENDING row for X" in "\n".join(e.lines)
        assert parts["plan_fn"].calls == []

    def test_a_run_without_a_result_fingerprint_refuses(self):
        """PROMO.REPLAY.05 — a run with no recorded result fingerprint cannot be compared."""
        e, _ = _refused(cert=FakeSide("cert", run=_run(txt_result_fingerprint=None)))
        assert "fingerprint" in str(e)

    @pytest.mark.parametrize(
        ("state", "earlier", "prior"),
        [
            ({"status": "PLANNED", "fingerprint": "0" * 64, "has_results": False}, [], None),
            (
                {"status": "IN_PROGRESS", "fingerprint": FP_DAY1, "has_results": True},
                [FP_DAY1],
                FP_DAY1,
            ),
            (
                {"status": "COMPLETED", "fingerprint": FP_DAY1, "has_results": True},
                [FP_DAY1],
                FP_DAY1,
            ),
            ({"status": "COMPLETED", "fingerprint": FP, "has_results": True}, [], None),
        ],
    )
    def test_prod_holds_nothing_the_previous_promote_or_this_run(self, state, earlier, prior):
        """PROMO.REPLAY.06 — PROD holds nothing, an earlier CERT run's result (day 2 or a
        correction), or this run's (idempotent; the apply skips its writes)."""
        assert replay.prior_fingerprint(CODE, run_fp=FP, state=state, earlier=earlier) == prior

    @pytest.mark.parametrize(
        ("state", "needle"),
        [
            (None, "does not exist on PROD"),
            ({"status": "CANCELLED", "fingerprint": "0", "has_results": False}, "CANCELLED"),
            (
                {"status": "IN_PROGRESS", "fingerprint": "9" * 64, "has_results": True},
                "no FINISHED CERT run",
            ),
        ],
    )
    def test_prod_holding_anything_else_refuses(self, state, needle):
        """PROMO.REPLAY.07 — results no CERT run produced are never overwritten."""
        with pytest.raises(replay.PromoteRefused, match=needle):
            replay.prior_fingerprint(CODE, run_fp=FP, state=state, earlier=[FP_DAY1])

    def test_prod_holding_what_cert_held_when_the_run_began_is_the_prior(self):
        """PROMO.REPLAY.32 (ADR-119 G17) — a recompute moved CERT and PROD away
        from every earlier run's fingerprint (PPW1 2026/27, 4 Oct). PROD holding
        exactly the prior the run started from is accepted: the apply makes the
        change CERT made, from the same start. Anything else still refuses."""
        moved = "7" * 64
        state = {"status": "COMPLETED", "fingerprint": moved, "has_results": True}
        assert (
            replay.prior_fingerprint(
                CODE, run_fp=FP, state=state, earlier=[FP_DAY1], run_prior=moved
            )
            == moved
        )
        for other in (None, "8" * 64):
            with pytest.raises(replay.PromoteRefused, match="no FINISHED CERT run"):
                replay.prior_fingerprint(
                    CODE, run_fp=FP, state=state, earlier=[FP_DAY1], run_prior=other
                )


class TestPlanCompare:
    def test_a_plan_refusal_refuses_promote(self):
        """PROMO.REPLAY.08 — plan mode's refusal (identity or precondition) stops promote."""
        e, parts = _refused(
            plan_fn=_plan_fn(PlanRefused("identity", "PROD would create KOWAL Ewa"))
        )
        assert "KOWAL Ewa" in str(e) and "identity" in str(e)
        assert parts["applier"].calls == []

    def test_the_plan_reads_prod_with_the_runs_url_and_created_fencers(self):
        """PROMO.REPLAY.09 — the plan replays the CERT run: its URL, season and created fencers."""
        _, parts = _replay()
        assert parts["plan_fn"].calls == [
            {
                "code": CODE,
                "season": 2027,
                "url": _run()["url_event"],
                "created": _run()["jsonb_master_data"]["created"],
                "pzsz_event": None,
                "pzsz_start_lists": None,
                "sources": None,
                # ADR-119 §1: what the run took, for engines without a signal.
                "taken": _run()["jsonb_listings"]["rounds"],
            }
        ]

    def test_the_plan_reads_the_sources_an_international_run_read(self):
        """ROUTE.PLAN.06 (ADR-113) — an international run records its result
        slots and URLs; the plan reads exactly them on PROD."""
        sources = [
            {"slot": "url_event", "url": "https://a.example/s"},
            {"slot": "url_event_2", "url": "https://b.example/e"},
        ]
        listings = {**_listings(A="h1", B="h2"), "sources": sources}
        _, parts = _replay(cert=FakeSide("cert", run=_run(jsonb_listings=listings)))
        assert parts["plan_fn"].calls[0]["sources"] == sources

    def test_the_plan_takes_what_the_cert_run_took(self):
        """FINAL.04e (ADR-119 §1) — replay hands the plan the run's rounds, so a
        bracket from an engine without a finished signal is taken on PROD
        exactly when the CERT run took the same content."""
        listings = _listings(A="h1", B="h2")
        _, parts = _replay(cert=FakeSide("cert", run=_run(jsonb_listings=listings)))
        assert parts["plan_fn"].calls[0]["taken"] == listings["rounds"]

    def test_the_plan_gets_the_pzsz_event_the_cert_run_read(self):
        """PZSZ.ROUTE.02 — a PZSz run records the PZSz event whose start lists
        it read; the plan reads the same ones on PROD (ADR-111 §6)."""
        listings = {**_listings(A="h1", B="h2"), "pzsz_event": 4588}
        _, parts = _replay(cert=FakeSide("cert", run=_run(jsonb_listings=listings)))
        assert parts["plan_fn"].calls[0]["pzsz_event"] == 4588

    def test_the_plan_is_given_the_stored_start_lists_the_cert_run_used(self):
        """PROMO.REPLAY.29 (ADR-112 §4) — each round's start list is read from
        CERT by the run's PZSz event, weapon, gender and hash, and handed to
        the plan; promote never fetches pzszerm.pl."""
        _, parts = _replay(
            cert=_pzsz_cert(stored=[_stored_row()]),
            plan_fn=_plan_fn(_plan(listings=_pzsz_listings())),
        )
        lists = parts["plan_fn"].calls[0]["pzsz_start_lists"]
        assert set(lists) == {("SABRE", "M")}
        assert lists[("SABRE", "M")].starters == (Starter("Testowy Jan", 1971),)
        assert lists[("SABRE", "M")].sha256 == _SL_HASH

    def test_a_start_list_not_stored_on_cert_refuses(self):
        """PROMO.REPLAY.30 — the version the CERT run used is not on CERT."""
        e, parts = _refused(cert=_pzsz_cert(stored=[]))
        assert "not stored" in str(e)
        assert parts["plan_fn"].calls == []

    def test_a_stored_start_list_that_does_not_match_its_hash_refuses(self):
        """PROMO.REPLAY.31 — a stored row whose starters no longer hash to its
        recorded hash is never replayed."""
        row = _stored_row()
        row["jsonb_starters"] = [["Ktoś Inny", 1999]]
        e, parts = _refused(cert=_pzsz_cert(stored=[row]))
        assert "does not match its hash" in str(e)
        assert parts["plan_fn"].calls == []

    def test_the_sql_side_reads_a_start_list_by_all_four_keys(self):
        """PROMO.REPLAY.29 — the CERT read names the event, weapon, gender and
        hash, read-only; a key that is not one is refused before any SQL."""
        seen: list[str] = []

        class _T:
            read_only = True

            def fetch_json(self, sql: str):
                seen.append(sql)
                return None

        side = replay.SqlSide("cert", _T())
        assert side.start_list(4588, "SABRE", "M", _SL_HASH) is None
        for needle in (
            "id_pzsz_event = 4588",
            "enum_weapon = 'SABRE'",
            "enum_gender = 'M'",
            _SL_HASH,
        ):
            assert needle in seen[0]
        with pytest.raises(replay.PromoteRefused):
            side.start_list(4588, "SABRE' OR 'x", "M", _SL_HASH)
        with pytest.raises(replay.PromoteRefused):
            side.start_list(4588, "SABRE", "M", "not-a-hash")
        assert len(seen) == 1

    def test_source_differences(self):
        """PROMO.REPLAY.10 — a listing changed, added or gone since the CERT run, or a changed
        schedule, is named."""
        run = _listings(A="h1", B="h2")
        assert replay.source_differences(run, _listings(A="h1", B="h2")) == []
        changed = replay.source_differences(run, _listings(A="h1", B="other"))
        assert len(changed) == 1 and "B" in changed[0]
        gone = replay.source_differences(run, _listings(A="h1"))
        assert len(gone) == 1 and "B" in gone[0]
        added = replay.source_differences(run, _listings(A="h1", B="h2", C="h3"))
        assert len(added) == 1 and "C" in added[0]
        moved = _listings(A="h1", B="h2")
        moved["schedule"]["sha256"] = "other"
        assert any("schedule" in d for d in replay.source_differences(run, moved))

    def test_a_source_difference_refuses_before_anything_is_written(self):
        """PROMO.REPLAY.11 — the source check refuses with nothing written."""
        e, parts = _refused(plan_fn=_plan_fn(_plan(listings=_listings(A="h1", B="new"))))
        assert any("B" in line for line in e.lines)
        assert parts["applier"].calls == []

    def test_master_differences(self):
        """PROMO.REPLAY.12 — created fencers and birth-year moves must equal the CERT run's, id
        for id; a birth-year write that leaves PROD's value is not a move."""
        master = _run()["jsonb_master_data"]
        before = {12: {"int_birth_year": 1970, "bool_birth_year_estimated": False}}
        assert replay.master_differences(master, _plan(), before) == []
        other_id = _plan(created=[{"id_fencer": 901, "surname": "NOWAK", "first_name": "Jan"}])
        assert any("901" in d for d in replay.master_differences(master, other_id, before))
        other_year = _plan(
            ops=[
                {
                    "op": "update_fencer_birth_year",
                    "id_fencer": 12,
                    "birth_year": 1969,
                    "estimated": False,
                }
            ]
        )
        assert any("#12" in d for d in replay.master_differences(master, other_year, before))
        no_move = {**master, "birth_year_moved": []}
        same = _plan(
            ops=[
                {
                    "op": "update_fencer_birth_year",
                    "id_fencer": 12,
                    "birth_year": 1970,
                    "estimated": False,
                }
            ]
        )
        assert replay.master_differences(no_move, same, before) == []

    def test_a_master_difference_refuses(self):
        """PROMO.REPLAY.13 — a different birth-year move refuses before the apply."""
        e, parts = _refused(prod_db=FakeProdDb({12: (1968, False)}))
        assert any("#12" in line for line in e.lines)
        assert parts["applier"].calls == []

    def test_a_plan_that_commits_nothing_refuses(self):
        """PROMO.REPLAY.14 — no status from the lifecycle rule means the plan commits nothing."""
        e, parts = _refused(plan_fn=_plan_fn(_plan(status=None)))
        assert "commits nothing" in str(e)
        assert parts["applier"].calls == []


class TestApply:
    def test_dry_run_then_apply_with_the_runs_fingerprint_and_inputs(self):
        """PROMO.REPLAY.15 — a dry run, then the apply, with the CERT run's fingerprint, its input
        parts, PROD's prior result and the plan's status."""
        outcome, parts = _replay()
        dry, real = parts["applier"].calls
        assert dry["p_dry_run"] is True and real["p_dry_run"] is False
        assert {k: v for k, v in dry.items() if k != "p_dry_run"} == {
            k: v for k, v in real.items() if k != "p_dry_run"
        }
        assert real["p_event_code"] == CODE
        assert real["p_expected_fingerprint"] == FP
        assert real["p_expected_inputs"] == INPUTS
        assert real["p_prior_fingerprint"] is None
        assert real["p_status"] == "IN_PROGRESS"
        assert real["p_plan"]["event_code"] == CODE and len(real["p_plan"]["ops"]) == 3
        assert outcome.applied and outcome.fingerprint == FP and outcome.writes == 58

    def test_the_runs_recorded_prior_reaches_the_apply(self):
        """PROMO.REPLAY.33 (ADR-119 G17) — the run row's prior is what promote
        accepts PROD holding, and the apply is called with it."""
        moved = "7" * 64
        cert = FakeSide("cert", run=_run(txt_prior_fingerprint=moved), earlier=[FP_DAY1])
        prod = FakeSide(
            "prod",
            run=None,
            state={"status": "COMPLETED", "fingerprint": moved, "has_results": True},
        )
        outcome, parts = _replay(cert=cert, prod=prod)
        _, real = parts["applier"].calls
        assert real["p_prior_fingerprint"] == moved and outcome.applied

    @pytest.mark.parametrize(
        ("dry", "needle"),
        [
            (f"PROMOTE_DRY_RUN_OK {'e' * 64}", "dry run"),
            ("PROMOTE_FINGERPRINT_MISMATCH: expected f, PROD would hold e", "FINGERPRINT_MISMATCH"),
            (None, "returned"),
        ],
    )
    def test_a_dry_run_that_does_not_report_the_runs_fingerprint_refuses(self, dry, needle):
        """PROMO.REPLAY.16 — the real apply never runs after a failed dry run."""
        applier = FakeApplier(dry=dry)
        e, _ = _refused(applier=applier)
        assert needle in str(e) + "\n".join(e.lines)
        assert [c["p_dry_run"] for c in applier.calls] == [True]

    def test_a_failed_apply_writes_nothing_and_refuses(self):
        """PROMO.REPLAY.17 — the apply's own refusal rolls it back; nothing after it runs."""
        applier = FakeApplier(real=replay.ApplyError("PROMOTE_INPUT_CHANGED: roster differs"))
        after = FakeAfter()
        e, _ = _refused(applier=applier, after=after)
        assert "PROMOTE_INPUT_CHANGED" in str(e) and "nothing was written" in str(e)
        assert after.order == []

    def test_the_apis_time_limit_refuses_with_nothing_written(self):
        """PROMO.REPLAY.27 — the API's statement or lock timeout cancels the call and
        PostgreSQL rolls it back: promote refuses, says so, and names the way out."""
        applier = FakeApplier(
            real=replay.ApplyError("canceling statement due to statement timeout")
        )
        e, _ = _refused(applier=applier)
        assert "nothing was written" in str(e)
        assert any("time limit" in line for line in e.lines)

    @pytest.mark.parametrize(("held", "applied"), [(FP, True), ("0" * 64, False)])
    def test_a_call_without_an_answer_reads_prod_again(self, held, applied):
        """PROMO.REPLAY.28 — when the apply's call ends without an answer, promote reads
        PROD again: holding the run's result, the apply committed; otherwise it refuses and
        says to run promote again, which is idempotent. It never claims nothing was written."""
        states = iter(
            [
                {"status": "PLANNED", "fingerprint": "0" * 64, "has_results": False},
                {"status": "IN_PROGRESS", "fingerprint": held, "has_results": True},
            ]
        )

        class Prod(FakeSide):
            def event_state(self, code):
                return next(states)

        applier = FakeApplier(real=replay.ApplyError("read timed out", uncertain=True))
        if applied:
            outcome, parts = _replay(prod=Prod("prod", run=None), applier=applier)
            assert outcome.applied and parts["after"].order[0] == "report"
        else:
            e, parts = _refused(prod=Prod("prod", run=None), applier=applier)
            assert "again" in str(e) and "nothing was written" not in str(e)
            assert parts["after"].order == []

    def test_a_dry_run_promote_stops_after_the_dry_apply(self):
        """PROMO.REPLAY.18 — `--dry-run` plans, compares and dry-applies, and writes nothing."""
        outcome, parts = _replay(write=False)
        assert [c["p_dry_run"] for c in parts["applier"].calls] == [True]
        assert parts["after"].order == []
        assert not outcome.applied


class TestAfterCommit:
    def test_report_then_drain_to_empty_then_compare_with_cert(self):
        """PROMO.REPLAY.19 — the report goes out, PROD's queue drains to empty, and every
        drained event and the promoted one are compared with CERT."""
        prod = FakeSide("prod", run=None, ids={31: "PPW1-2025-2026", 32: "PPW2-2025-2026"})
        outcome, parts = _replay(prod=prod)
        assert parts["after"].order == ["report", "drain", "drain"]
        assert outcome.drained == ["PPW1-2025-2026", "PPW2-2025-2026"]
        assert outcome.differences == []

    def test_a_difference_after_the_drain_is_reported_not_rolled_back(self):
        """PROMO.REPLAY.20 — a drained event that differs from CERT is listed in the outcome."""
        prod = FakeSide(
            "prod", run=None, ids={31: "PPW1-2025-2026"}, fps={"PPW1-2025-2026": "p" * 64}
        )
        cert = FakeSide("cert", fps={"PPW1-2025-2026": "c" * 64})
        outcome, _ = _replay(prod=prod, cert=cert, after=FakeAfter([[31], []]))
        assert outcome.applied
        assert len(outcome.differences) == 1 and "PPW1-2025-2026" in outcome.differences[0]

    def test_an_idempotent_promote_still_reports_drains_and_compares(self):
        """PROMO.REPLAY.21 — PROD already holding the run: the apply skips its writes, the rest runs."""
        prod = FakeSide(
            "prod",
            run=None,
            state={"status": "IN_PROGRESS", "fingerprint": FP, "has_results": True},
        )
        applier = FakeApplier(real={"skipped": True, "writes": 0, "fingerprint": FP})
        outcome, parts = _replay(prod=prod, applier=applier)
        assert outcome.skipped and parts["after"].order[0] == "report"


class TestConnections:
    def test_the_apply_goes_through_the_service_role_api(self):
        """PROMO.REPLAY.22 — the apply is one call of fn_promote_event_apply through the
        target's API with the service-role key (decision B, 3 Oct); a database error is
        certain (PostgreSQL rolled it back), a call that ends without an answer is not."""
        from postgrest.exceptions import APIError

        class Call:
            def __init__(self, outcome):
                self.outcome = outcome

            def execute(self):
                if isinstance(self.outcome, Exception):
                    raise self.outcome
                return type("R", (), {"data": self.outcome})()

        class Client:
            def __init__(self, outcome):
                self.outcome, self.calls = outcome, []

            def rpc(self, fn, params):
                self.calls.append((fn, params))
                return Call(self.outcome)

        params = {
            "p_event_code": CODE,
            "p_plan": {"ops": []},
            "p_expected_fingerprint": FP,
            "p_expected_inputs": INPUTS,
            "p_prior_fingerprint": None,
            "p_status": "IN_PROGRESS",
            "p_dry_run": False,
        }
        ok = Client({"writes": 3})
        assert replay.ApiApplier(type("Db", (), {"_sb": ok})()).apply(params) == {"writes": 3}
        assert ok.calls == [("fn_promote_event_apply", params)]

        refused = APIError(
            {"message": "PROMOTE_DRY_RUN_OK " + FP, "code": "P0001", "details": '{"writes": 0}'}
        )
        applier = replay.ApiApplier(type("Db", (), {"_sb": Client(refused)})())
        with pytest.raises(replay.ApplyError) as e:
            applier.apply({**params, "p_dry_run": True})
        assert str(e.value) == "PROMOTE_DRY_RUN_OK " + FP
        assert e.value.detail == '{"writes": 0}' and not e.value.uncertain

        dropped = replay.ApiApplier(
            type("Db", (), {"_sb": Client(TimeoutError("read timed out"))})()
        )
        with pytest.raises(replay.ApplyError) as e:
            dropped.apply(params)
        assert e.value.uncertain

    @pytest.mark.parametrize(
        ("target", "url", "ok"),
        [
            ("local", "http://127.0.0.1:54321", True),
            ("local", f"https://{replay.CERT_REF}.supabase.co", False),
            ("prod", f"https://{replay.PROD_REF}.supabase.co", True),
            ("prod", f"https://{replay.CERT_REF}.supabase.co", False),
            ("prod", "http://127.0.0.1:54321", False),
        ],
    )
    def test_promote_writes_only_the_database_it_was_asked_to(self, target, url, ok):
        """PROMO.REPLAY.23 — the API the apply calls must be the target's."""
        if ok:
            replay.check_target(target, url)
        else:
            with pytest.raises(replay.PromoteRefused):
                replay.check_target(target, url)

    def test_the_rehearsal_reads_local_in_a_read_only_session(self, monkeypatch):
        """PROMO.REPLAY.25 — LOCAL standing in for PROD is read in a read-only session, and the
        replay's readers refuse a transport that could write."""
        from python.pipeline.promotion import refresh

        commands: list[list[str]] = []

        class Done:
            returncode, stdout, stderr = 0, "1", ""

        monkeypatch.setattr(
            refresh.subprocess, "run", lambda cmd, **kw: commands.append(cmd) or Done()
        )
        refresh.LocalTransport(read_only=True).fetch_json("SELECT 1 AS j")
        refresh.LocalTransport().fetch_json("SELECT 1 AS j")
        assert "PGOPTIONS=-c default_transaction_read_only=on" in commands[0]
        assert not any("PGOPTIONS" in c for c in commands[1])
        with pytest.raises(replay.PromoteRefused):
            replay.SqlSide("prod", refresh.LocalTransport())


class TestWiring:
    def test_workflows_gas_and_telegram_take_an_exact_code(self):
        """PROMO.REPLAY.24 — promote.yml resolves the run's commit, checks it out and replays it
        in prod-write, then exports the seed as its own job; ingest-event.yml refuses PROD and
        joins cert-write with the CERT drain; the hint and /help name an exact code."""
        import yaml

        def wf(name: str) -> dict:
            return yaml.safe_load((ROOT / ".github/workflows" / name).read_text())

        promote = wf("promote.yml")
        jobs = promote["jobs"]
        assert set(jobs) == {"resolve", "promote", "seed", "notify"}
        assert "concurrency" not in promote
        assert jobs["promote"]["concurrency"] == {
            "group": "prod-write",
            "cancel-in-progress": False,
            "queue": "max",
        }
        checkout = next(s for s in jobs["promote"]["steps"] if "checkout" in str(s.get("uses")))
        assert checkout["with"]["ref"] == "${{ needs.resolve.outputs.commit }}"
        runs = " ".join(s.get("run") or "" for s in jobs["promote"]["steps"])
        assert "python -m python.pipeline.promotion.replay" in runs
        replay_step = next(s for s in jobs["promote"]["steps"] if s.get("id") == "replay")
        assert replay_step["env"]["SUPABASE_URL"] == "${{ secrets.SUPABASE_PROD_URL }}"
        assert "SUPABASE_PROD_DB_URL" not in (ROOT / ".github/workflows/promote.yml").read_text()
        assert jobs["seed"]["continue-on-error"] is True

        # The resolve job imports the same module (and its notifier), so it installs the same packages.
        def installs(job: str) -> str:
            return next(
                s["run"] for s in jobs[job]["steps"] if s.get("name") == "Install dependencies"
            )

        assert installs("resolve") == installs("promote")
        assert "rebase" in " ".join(s.get("run") or "" for s in jobs["seed"]["steps"])

        ingest = wf("ingest-event.yml")
        assert ingest["jobs"]["ingest-event"]["concurrency"]["group"] == "cert-write"
        validate = next(
            s for s in ingest["jobs"]["ingest-event"]["steps"] if s.get("name") == "Validate inputs"
        )
        assert "promote" in validate["run"] and '"$TARGET_ENV" == "prod"' in validate["run"]
        assert wf("recompute-drain.yml")["jobs"]["drain"]["concurrency"]["group"] == "cert-write"

        from python.pipeline import ingest_cli

        sent: list[dict] = []

        class N:
            def send_staging_report(self, **kw):
                sent.append(kw)

            def send_document(self, *a, **kw):
                pass

        ingest_cli._send_staging_via_telegram(N(), CODE, {"_rendered_md": "# r"})
        assert sent[0]["extras"]["promote_hint"] == f"reply `promote {CODE}` to push to PROD"
        gas = (ROOT / "scripts/gas_telegram_bot.js").read_text()
        assert "promote &lt;exact code&gt;" in gas


# ---------------------------------------------------------------------------
# LEDGER.02–03, 05 — the promote ledger on the CERT run row (ADR-119 §3, D10)
# ---------------------------------------------------------------------------


class FakeLedger:
    def __init__(self, fail: Exception | None = None):
        self.entries: list[tuple[int, dict]] = []
        self.fail = fail

    def record(self, run_id: int, entry: dict) -> None:
        if self.fail is not None:
            raise self.fail
        self.entries.append((run_id, entry))


class TestLedger:
    def test_an_applied_promote_is_recorded_on_the_run_it_replayed(self):
        """LEDGER.02"""
        ledger = FakeLedger()
        _replay(ledger=ledger)
        assert ledger.entries == [
            (
                7,
                {
                    "outcome": "applied",
                    "fingerprint": FP,
                    "reason": None,
                    "status": "IN_PROGRESS",
                    "writes": 58,
                    "linked": 0,
                },
            )
        ]

    def test_a_skipped_promote_is_recorded(self):
        """LEDGER.02 — PROD already held the run."""
        ledger = FakeLedger()
        prod = FakeSide(
            "prod",
            run=None,
            state={"status": "IN_PROGRESS", "fingerprint": FP, "has_results": True},
        )
        applier = FakeApplier(real={"skipped": True, "writes": 0, "fingerprint": FP})
        _replay(prod=prod, applier=applier, ledger=ledger)
        assert ledger.entries == [
            (
                7,
                {
                    "outcome": "skipped",
                    "fingerprint": FP,
                    "reason": None,
                    "status": "IN_PROGRESS",
                    "writes": 0,
                    "linked": 0,
                },
            )
        ]

    def test_a_skipped_promote_records_the_status_and_the_writes_it_made(self):
        """LEDGER.06 (I144, Q9 A) — PPS2s-2026-2027 on 30 Nov 2026: PROD held no
        result and neither did the CERT run, so the apply skipped the results.
        It still wrote the record of the listings and set COMPLETED, and the
        entry shows both."""
        ledger = FakeLedger()
        prod = FakeSide(
            "prod", run=None, state={"status": "PLANNED", "fingerprint": FP, "has_results": False}
        )
        applier = FakeApplier(real={"skipped": True, "writes": 1, "fingerprint": FP})
        plan = _plan(status="COMPLETED")
        _replay(prod=prod, applier=applier, plan_fn=_plan_fn(plan), ledger=ledger)
        ((run_id, entry),) = ledger.entries
        assert run_id == 7 and entry["outcome"] == "skipped"
        assert (entry["status"], entry["writes"]) == ("COMPLETED", 1)

    def test_a_refusal_records_no_status_and_no_writes(self):
        """LEDGER.06 (I144, Q9 A) — a refused promote set nothing on PROD."""
        ledger = FakeLedger()
        _refused(gate_fn=_gate(False), ledger=ledger)
        ((_, entry),) = ledger.entries
        assert "status" not in entry and "writes" not in entry

    @pytest.mark.parametrize(
        "over, needle",
        [
            ({"gate_fn": _gate(False)}, "The gate blocks promote"),
            ({"plan_fn": _plan_fn(PlanRefused("precondition", "the url differs"))}, "url differs"),
            ({"applier": FakeApplier(real=replay.ApplyError("PROMOTE_PRIOR: x"))}, "PROMOTE_PRIOR"),
        ],
    )
    def test_a_refusal_is_recorded_with_its_reason(self, over, needle):
        """LEDGER.02 — by the gate, the plan or the apply."""
        ledger = FakeLedger()
        e, _ = _refused(ledger=ledger, **over)
        ((run_id, entry),) = ledger.entries
        assert run_id == 7 and entry["outcome"] == "refused" and entry["fingerprint"] is None
        assert needle in entry["reason"] and entry["reason"] == str(e)

    def test_a_refusal_before_a_run_is_found_records_nothing(self):
        """LEDGER.02 — no run, no row to write on."""
        ledger = FakeLedger()
        _refused(cert=FakeSide("cert", run=None), ledger=ledger)
        assert ledger.entries == []

    def test_a_ledger_that_cannot_be_written_never_fails_a_promote(self, capsys):
        """LEDGER.03"""
        broken = FakeLedger(fail=RuntimeError("CERT unreachable"))
        outcome, _ = _replay(ledger=broken)
        assert outcome.applied
        assert "promote ledger not written: RuntimeError: CERT unreachable" in (
            capsys.readouterr().out
        )
        e, _ = _refused(gate_fn=_gate(False), ledger=FakeLedger(fail=RuntimeError("x")))
        assert "The gate blocks promote" in str(e)

    def test_a_dry_run_records_nothing(self):
        """LEDGER.05 (B8)"""
        ledger = FakeLedger()
        _replay(ledger=ledger, write=False)
        assert ledger.entries == []

    def test_only_a_promote_to_prod_writes_the_ledger(self):
        """LEDGER.05 (B8) — not a rehearsal on LOCAL, not a dry run."""
        assert replay.ledger_for("local", dry_run=False, token="t") is None
        assert replay.ledger_for("prod", dry_run=True, token="t") is None
        ledger = replay.ledger_for("prod", dry_run=False, token="t")
        assert isinstance(ledger, replay.CertLedger)
        assert ledger.transport.read_only is False

    def test_the_cert_ledger_writes_one_call_with_the_actions_run(self, monkeypatch):
        """LEDGER.02 — the row write: fn_ingest_run_promote, with the run URL."""
        monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
        monkeypatch.setenv("GITHUB_REPOSITORY", "Fencer4Life/SPWSranklist")
        monkeypatch.setenv("GITHUB_RUN_ID", "99")
        seen: list[str] = []

        class T:
            read_only = False

            def fetch_json(self, sql: str):
                seen.append(sql)
                return {"recorded": True}

        replay.CertLedger(T()).record(7, {"outcome": "refused", "fingerprint": None, "reason": "x"})
        (sql,) = seen
        assert "fn_ingest_run_promote(7, " in sql
        assert '"run_url": "https://github.com/Fencer4Life/SPWSranklist/actions/runs/99"' in sql

    def test_the_cert_ledger_refuses_a_read_only_transport(self):
        """LEDGER.02 — the one write needs the writable transport."""

        class T:
            read_only = True

            def fetch_json(self, sql: str):
                raise AssertionError(f"a read-only ledger wrote: {sql}")

        with pytest.raises(replay.PromoteRefused, match="writable"):
            replay.CertLedger(T())


# --------------------------------------------------------------------------
# Release 3 (ADR-119 §4): promote called by the results sync
# --------------------------------------------------------------------------

NAMED_PROMOTE_REFUSAL = "PROD holds NOWAK Adam (1970) where the CERT run created him"


class TestPromoteCli:
    """LOG.PRIV.03 (G33 A), SYNC.CYCLE.06 (quiet) and the `writes` output (G30 A),
    through promote's `main()`."""

    def _main(self, monkeypatch, tmp_path, *flags, outcome=None, refused=None):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        from python.pipeline.promotion import replay as rp

        monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "token")
        out = tmp_path / "github_output"
        out.write_text("")
        monkeypatch.setenv("GITHUB_OUTPUT", str(out))
        notifier = MagicMock()
        done = outcome or SimpleNamespace(
            applied=True,
            event_code="PPW4-2026-2027",
            run_id=41,
            writes=41,
            linked=0,
            skipped=False,
            status="IN_PROGRESS",
            drained=[],
            differences=[],
            fingerprint="f" * 64,
        )
        with (
            patch("python.pipeline.notifications.TelegramNotifier", return_value=notifier),
            patch("python.pipeline.promotion.refresh.ManagementTransport"),
            patch("python.pipeline.db_connector.create_db_connector"),
            patch.object(rp, "SqlSide"),
            patch.object(rp, "check_target"),
            patch.object(rp, "ledger_for", return_value=None),
            patch.object(rp, "_head", return_value="c" * 40),
            patch.object(
                rp,
                "replay",
                side_effect=rp.PromoteRefused(refused) if refused else None,
                return_value=done,
            ),
        ):
            code = rp.main(["--event", "PPW4-2026-2027", *flags])
        values = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
        return code, notifier, values

    def test_LOG_PRIV_03_a_refusal_logs_no_name(self, monkeypatch, tmp_path, capsys):
        """G33 A: the log says it was refused and where the reason is."""
        code, notifier, values = self._main(monkeypatch, tmp_path, refused=NAMED_PROMOTE_REFUSAL)
        log = capsys.readouterr()
        assert (code, values["applied"]) == (1, "false")
        assert "NOWAK" not in log.out + log.err and "1970" not in log.out + log.err
        assert "refused (the reason is in Telegram and on the CERT run's row)" in log.err
        (call,) = notifier.error.call_args_list
        assert NAMED_PROMOTE_REFUSAL in call.args[0]

    def test_SYNC_CYCLE_06_a_quiet_promote_sends_nothing(self, monkeypatch, tmp_path):
        code, notifier, _ = self._main(monkeypatch, tmp_path, "--quiet", refused="x")
        assert code == 1 and notifier.method_calls == []
        code, notifier, _ = self._main(monkeypatch, tmp_path, "--quiet")
        assert code == 0 and notifier.method_calls == []

    def test_SYNC_CYCLE_05_promote_outputs_its_writes(self, monkeypatch, tmp_path):
        """G30 A: the outcome job reads the count from the called promote."""
        _, _, values = self._main(monkeypatch, tmp_path, "--quiet")
        assert (values["applied"], values["writes"]) == ("true", "41")


# --------------------------------------------------------------------------
# DELAY.21 — the kind of a refusal (ADR-124, D11 A; plan
# doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html rev 5)
# --------------------------------------------------------------------------


class TestTheKindOfARefusal:
    """Promote reads the results engine a second time. A source that changed
    after the CERT run is no error of the data: the results sync reads the event
    again in its next cycle. Thus the refusal and the ledger entry name the kind."""

    def test_DELAY_21_a_changed_source_is_the_kind_source_changed(self):
        ledger = FakeLedger()
        e, parts = _refused(
            plan_fn=_plan_fn(_plan(listings=_listings(A="h1", B="new"))), ledger=ledger
        )
        assert e.kind == "source_changed"
        assert parts["applier"].calls == []
        ((_, entry),) = ledger.entries
        assert entry["kind"] == "source_changed" and entry["outcome"] == "refused"

    def test_DELAY_21_a_different_refusal_has_its_own_kind(self):
        ledger = FakeLedger()
        e, _ = _refused(gate_fn=_gate(False), ledger=ledger)
        assert e.kind == "gate"
        ((_, entry),) = ledger.entries
        assert entry["kind"] == "gate"
        # A refusal raised with no kind has the kind "refused".
        assert replay.PromoteRefused("x").kind == "refused"


# --------------------------------------------------------------------------
# PRWAIT.01-05 — promote waits for the fencer sends of the run (ADR-129,
# plan doc/plans/promote-waits-for-fencer-sends-plan-2026-12-18.html, D3 A, D5 A)
# --------------------------------------------------------------------------


class TestPromoteWaitsForFencerSends:
    """A promote that replays a run made before the fencer sends of that run
    is refused before the gate, with one sentence that names the fencers."""

    def test_PRWAIT_01_a_waiting_fencer_refuses_before_the_gate(self):
        gate = _gate()
        cert = FakeSide("cert", sends={"waiting": ["NOWAK Jan"]})
        e, parts = _refused(cert=cert, gate_fn=gate)
        assert e.kind == "fencer_sends"
        assert "NOWAK Jan" in str(e) and "Nowo zaczytani" in str(e)
        assert gate.seen == [] and parts["applier"].calls == []

    def test_PRWAIT_02_a_send_in_progress_refuses(self):
        cert = FakeSide("cert", sends={"sending": ["NOWAK Jan"]})
        e, _ = _refused(cert=cert)
        assert e.kind == "fencer_sends" and "NOWAK Jan" in str(e)

    def test_PRWAIT_03_a_send_written_after_the_run_started_refuses(self):
        """The case of 18 Dec 2026: the run was made before the sends."""
        cert = FakeSide("cert", sends={"after": ["NOWAK Jan"]})
        e, _ = _refused(cert=cert)
        assert e.kind == "fencer_sends"
        assert "NOWAK Jan" in str(e) and "ingest" in str(e).lower()

    def test_PRWAIT_04_no_open_send_lets_the_gate_run(self):
        gate = _gate()
        cert = FakeSide("cert")
        _replay(cert=cert, gate_fn=gate)
        assert "open_fencer_sends" in cert.calls and len(gate.seen) == 1

    def test_PRWAIT_05_the_row_of_a_refusal_keeps_the_gate_lines(self):
        ledger = FakeLedger()
        e, _ = _refused(gate_fn=_gate(False), ledger=ledger)
        ((_, entry),) = ledger.entries
        assert entry["lines"] == list(e.lines)
        assert any("identity.pending" in line for line in entry["lines"])
