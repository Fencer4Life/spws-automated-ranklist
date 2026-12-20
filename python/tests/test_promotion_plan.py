"""PROMO.PLAN.01–13 — plan mode: the recording connector (ADR-108 §6, build step 8).

Promote runs the CERT run's ingestion again, against PROD, with a recording
connector in place of the database connector. It reads PROD and records every
write; a read of something the run itself wrote is answered from the record,
so the flow decides exactly what a live run would. A new fencer takes the id
the CERT run gave it (ADR-108 §2). The plan is the ordered list of writes, and
`apply_plan` is the reference apply that fn_promote_event_apply (build step 9)
reproduces in one transaction.

The acceptance test is "plan, then apply, equals a live run". Here it runs the
real INGEST_DOMESTIC flow on an in-memory database with the connector's
semantics (PROMO.PLAN.10–11); on LOCAL against FTL it is
`python -m python.pipeline.promotion.plan_check`.
"""

from __future__ import annotations

import copy
import json
from unittest.mock import patch

import pytest

from python.pipeline.promotion import plan as pl
from python.pipeline.stages import vcat_for_age

# These tests drive a route with fakes of the client of the old reader of
# FencingTimeLive, so they read through the old reader, as FTL_SOURCE=web_scrape
# does for one run on LOCAL (conftest.py). The FTL_API reader of the same routes
# has its own tests (DOM.API.*, INTL.API.*; plan ftl-results-api-reader rev 8).
pytestmark = pytest.mark.old_reader

SCHEDULE = "https://www.fencingtimelive.com/tournaments/eventSchedule/ABC"

SEASONS = [
    {
        "id_season": 1,
        "txt_code": "SPWS-2025-2026",
        "dt_start": "2025-09-01",
        "dt_end": "2026-08-31",
        "engine": "EVF_CLASSIC_V1_2025_2026",
    },
    {
        "id_season": 2,
        "txt_code": "SPWS-2026-2027",
        "dt_start": "2026-09-01",
        "dt_end": "2027-08-31",
        "engine": "SPWS_EVF_JOINED_V1_2026_2027",
    },
]

# The fixture source has one bracket for each weapon and no pool round. An SPWS
# event has a pool round for each weapon, so a lone bracket waits while the
# event is open (ADR-130 §3, amendment of 20 Dec 2026, D9 A). For the content
# validation of these runs, the event is over. CV.C3.18 and DOM.CV.05 test the wait.
LONE_BRACKETS_ARE_FINAL = "python.pipeline.international_sources._event_over"


def _fencer(id_, surname, first, by, *, estimated=False, gender="M") -> dict:
    return {
        "id_fencer": id_,
        "txt_surname": surname,
        "txt_first_name": first,
        "int_birth_year": by,
        "bool_birth_year_estimated": estimated,
        "txt_nationality": "PL",
        "enum_gender": gender,
        "json_name_aliases": [],
    }


def _event(id_, code, start, season, url=SCHEDULE) -> dict:
    return {
        "id_event": id_,
        "txt_code": code,
        "dt_start": start,
        "dt_end": start,
        "id_season": season,
        "url_event": url,
        "json_source_overrides": None,
        "json_ingest_sources": None,
        "enum_status": "PLANNED",
    }


class MemoryDb:
    """The connector's surface over in-memory tables, with the database's
    semantics: SERIAL ids that explicit inserts do not advance, find-or-create
    on (event, weapon, gender, category), and a results write that replaces
    the tournament's rows."""

    WRITES = (
        "insert_fencer",
        "update_fencer_birth_year",
        "find_or_create_tournament",
        "ingest_results",
        "set_event_url_event",
        "set_event_ingest_sources",
        "link_event_registrations",
        "set_event_status",
    )

    def __init__(self, fencers, events, registrations=(), tournaments=()):
        self.fencers = {f["id_fencer"]: dict(f) for f in fencers}
        self.events = {e["id_event"]: dict(e) for e in events}
        self.registrations = [dict(r) for r in registrations]
        self.tournaments = {t["id_tournament"]: dict(t) for t in tournaments}
        self.results: dict[int, list[dict]] = {}
        self.inserted: list[int] = []
        self._seq = 1000
        self._tseq = 500
        self.status_writes: list[str] = []
        self.linked: list[int] = []

    # reads
    def fetch_spws_starter_ids(self):
        return set()

    def fetch_fencer_db(self):
        return [copy.deepcopy(f) for f in self.fencers.values()]

    def fetch_registration_birth_years(self, event_code):
        return [
            {k: r[k] for k in ("txt_surname", "txt_first_name", "int_birth_year")}
            for r in self.registrations
            if r["event"] == event_code
        ]

    def find_event_by_code(self, event_code):
        for e in self.events.values():
            if e["txt_code"] == event_code:
                return copy.deepcopy(e)
        return None

    def find_event_by_date(self, _date):
        return None

    def find_seasons_containing_dates(self, start, end):
        return [
            {k: s[k] for k in ("id_season", "txt_code", "dt_start", "dt_end")}
            for s in SEASONS
            if s["dt_start"] <= start and end <= s["dt_end"]
        ]

    def fetch_event_tournaments(self, id_event):
        return [
            {
                k: t[k]
                for k in (
                    "id_tournament",
                    "enum_weapon",
                    "enum_gender",
                    "enum_age_category",
                    "enum_type",
                )
            }
            for t in self.tournaments.values()
            if t["id_event"] == id_event
        ]

    def fetch_genders_batch(self, ids):
        return {i: self.fencers[i]["enum_gender"] for i in ids if i in self.fencers}

    def fetch_birth_years_batch(self, ids):
        return {i: self.fencers[i]["int_birth_year"] for i in ids if i in self.fencers}

    def fetch_fencer_basics_batch(self, ids):
        return {i: copy.deepcopy(self.fencers[i]) for i in ids if i in self.fencers}

    def call_age_categories_batch(self, birth_years, season_end_year):
        return {by: vcat_for_age(season_end_year - by) for by in birth_years}

    def get_type_engine(self, id_season, _ttype):
        return next(s["engine"] for s in SEASONS if s["id_season"] == id_season)

    # writes
    def insert_fencer(self, payload):
        id_ = payload.get("id_fencer")
        if id_ is None:
            id_ = self._seq
            self._seq += 1
        if id_ in self.fencers:
            raise ValueError(f"duplicate key id_fencer={id_}")
        row = {
            "json_name_aliases": [],
            "enum_gender": None,
            "txt_nationality": "PL",
            "bool_birth_year_estimated": False,
        }
        row.update(payload)
        row["id_fencer"] = id_
        self.fencers[id_] = row
        self.inserted.append(id_)
        return id_

    def update_fencer_birth_year(self, fencer_id, birth_year, estimated=False):
        self.fencers[fencer_id]["int_birth_year"] = birth_year
        self.fencers[fencer_id]["bool_birth_year_estimated"] = estimated

    def find_or_create_tournament(
        self, event_id, weapon, gender, category, date, tournament_type, url_results=None
    ):
        for t in self.tournaments.values():
            if (t["id_event"], t["enum_weapon"], t["enum_gender"], t["enum_age_category"]) == (
                event_id,
                weapon,
                gender,
                category,
            ):
                if url_results is not None:
                    t["url_results"] = url_results
                return t["id_tournament"]
        tid = self._tseq
        self._tseq += 1
        self.tournaments[tid] = {
            "id_tournament": tid,
            "id_event": event_id,
            "enum_weapon": weapon,
            "enum_gender": gender,
            "enum_age_category": category,
            "enum_type": tournament_type,
            "dt_tournament": date,
            "url_results": url_results,
            "int_participant_count": 0,
            "txt_joined_order": None,
        }
        return tid

    def ingest_results(
        self, tournament_id, results_json, participant_count=None, joined_order=None
    ):
        if not results_json:
            raise ValueError("empty results")
        t = self.tournaments[tournament_id]
        self.results[tournament_id] = copy.deepcopy(results_json)
        t["int_participant_count"] = participant_count or len(results_json)
        t["txt_joined_order"] = joined_order
        return {"inserted": len(results_json)}

    def set_event_url_event(self, id_event, url_event):
        self.events[id_event]["url_event"] = url_event

    def set_event_ingest_sources(self, id_event, sources):
        self.events[id_event]["json_ingest_sources"] = copy.deepcopy(sources)

    def link_event_registrations(self, id_event):
        # FR-198: the rule itself is the database's (pgTAP 164); here, the call.
        self.linked.append(id_event)
        return 0

    def set_event_status(self, id_event, status):
        self.events[id_event]["enum_status"] = status
        self.status_writes.append(status)

    def state(self) -> dict:
        """Everything a run can change, keyed by what does not depend on
        generated tournament ids."""
        tournaments = {}
        for tid, t in self.tournaments.items():
            key = f"{t['id_event']}/{t['enum_weapon']}/{t['enum_gender']}/{t['enum_age_category']}"
            body = {k: v for k, v in t.items() if k != "id_tournament"}
            body["results"] = sorted(
                self.results.get(tid, []), key=lambda r: (r["int_place"], r["id_fencer"])
            )
            tournaments[key] = body
        return {
            "fencers": copy.deepcopy(self.fencers),
            "events": copy.deepcopy(self.events),
            "tournaments": tournaments,
        }


class _ReadOnly:
    """PROD as plan mode sees it: a write is a test failure."""

    def __init__(self, db: MemoryDb):
        self._db = db

    def __getattr__(self, name):
        if name in MemoryDb.WRITES:
            raise AssertionError(f"plan mode wrote to PROD: {name}")
        return getattr(self._db, name)


def _created(*pairs) -> list[dict]:
    return [{"id_fencer": i, "surname": s, "first_name": f} for i, s, f in pairs]


def _classic_db() -> MemoryDb:
    return MemoryDb(
        [
            _fencer(101, "KOWALSKI", "Jan", 1972),
            _fencer(102, "NOWAK", "Adam", 1970, estimated=True),
            _fencer(103, "WIŚNIEWSKI", "Piotr", 1968),
        ],
        [_event(7, "PPW3-2025-2026", "2026-03-14", 1)],
        registrations=[
            {
                "event": "PPW3-2025-2026",
                "txt_surname": "NOWAK",
                "txt_first_name": "Adam",
                "int_birth_year": 1971,
            }
        ],
    )


# ---------------------------------------------------------------------------
# The recording connector
# ---------------------------------------------------------------------------


class TestRecordingConnector:
    def test_reads_pass_through_and_a_write_is_only_recorded(self):
        """PROMO.PLAN.01"""
        db = _classic_db()
        rec = pl.RecordingConnector(_ReadOnly(db), created=[])
        assert rec.fetch_fencer_db() == db.fetch_fencer_db()
        assert rec.find_event_by_code("PPW3-2025-2026") == db.find_event_by_code("PPW3-2025-2026")
        rec.update_fencer_birth_year(102, 1971, estimated=False)
        assert rec.ops == [
            {
                "op": "update_fencer_birth_year",
                "id_fencer": 102,
                "birth_year": 1971,
                "estimated": False,
            }
        ]
        assert db.fencers[102]["int_birth_year"] == 1970

    def test_a_new_fencer_takes_the_cert_runs_id_and_later_reads_see_it(self):
        """PROMO.PLAN.02 — ids stay identical; a second listing finds the fencer."""
        db = _classic_db()
        rec = pl.RecordingConnector(_ReadOnly(db), created=_created((368, "ZIELIŃSKI", "Marek")))
        new = rec.insert_fencer(
            {
                "txt_surname": "ZIELIŃSKI",
                "txt_first_name": "Marek",
                "int_birth_year": 1971,
                "bool_birth_year_estimated": True,
                "txt_nationality": "PL",
                "enum_gender": "M",
            }
        )
        assert new == 368
        assert [f["id_fencer"] for f in rec.fetch_fencer_db()][-1] == 368
        assert rec.fetch_birth_years_batch([101, 368]) == {101: 1972, 368: 1971}
        assert rec.fetch_genders_batch([368]) == {368: "M"}
        assert rec.fetch_fencer_basics_batch([368])[368]["txt_surname"] == "ZIELIŃSKI"
        assert rec.ops[0]["op"] == "insert_fencer" and rec.ops[0]["id_fencer"] == 368
        assert rec.created == [{"id_fencer": 368, "surname": "ZIELIŃSKI", "first_name": "Marek"}]

    def test_a_fencer_the_cert_run_did_not_create_refuses(self):
        """PROMO.PLAN.03 — PROD diverged from CERT; nothing has been written."""
        rec = pl.RecordingConnector(_ReadOnly(_classic_db()), created=[])
        with pytest.raises(pl.PlanRefused, match="ZIELIŃSKI Marek") as e:
            rec.insert_fencer(
                {"txt_surname": "ZIELIŃSKI", "txt_first_name": "Marek", "int_birth_year": 1971}
            )
        assert e.value.kind == "identity"

    def test_a_cert_id_taken_on_prod_refuses(self):
        """PROMO.PLAN.04"""
        rec = pl.RecordingConnector(
            _ReadOnly(_classic_db()), created=_created((103, "ZIELIŃSKI", "Marek"))
        )
        with pytest.raises(pl.PlanRefused, match="103") as e:
            rec.insert_fencer(
                {"txt_surname": "ZIELIŃSKI", "txt_first_name": "Marek", "int_birth_year": 1971}
            )
        assert e.value.kind == "precondition"

    def test_a_moved_birth_year_is_what_later_reads_return(self):
        """PROMO.PLAN.05"""
        rec = pl.RecordingConnector(_ReadOnly(_classic_db()), created=[])
        rec.update_fencer_birth_year(102, 1971, estimated=False)
        row = next(f for f in rec.fetch_fencer_db() if f["id_fencer"] == 102)
        assert (row["int_birth_year"], row["bool_birth_year_estimated"]) == (1971, False)
        assert rec.fetch_birth_years_batch([102]) == {102: 1971}
        assert rec.fetch_fencer_basics_batch([102])[102]["int_birth_year"] == 1971

    def test_a_tournament_is_prods_or_a_placeholder_and_every_call_is_recorded(self):
        """PROMO.PLAN.06"""
        db = _classic_db()
        db.find_or_create_tournament(7, "EPEE", "M", "V2", "2026-03-14", "PPW")
        rec = pl.RecordingConnector(_ReadOnly(db), created=[])
        assert rec.find_or_create_tournament(7, "EPEE", "M", "V2", "2026-03-14", "PPW") == 500
        new = rec.find_or_create_tournament(
            7, "SABRE", "M", "V2", "2026-03-14", "PPW", url_results="u"
        )
        assert new < 0
        assert rec.find_or_create_tournament(7, "SABRE", "M", "V2", "2026-03-14", "PPW") == new
        assert [o["ref"] for o in rec.ops] == [500, new, new]
        assert rec.ops[1]["url_results"] == "u"
        rec.ingest_results(new, [{"id_fencer": 101, "int_place": 1}], participant_count=1)
        assert rec.ops[-1] == {
            "op": "ingest_results",
            "tournament": new,
            "rows": [{"id_fencer": 101, "int_place": 1}],
            "participant_count": 1,
            "joined_order": None,
        }

    def test_writes_outside_a_domestic_ingestion_are_refused(self):
        """PROMO.PLAN.07 — and the alias write-back stays absent, as on the live connector."""
        rec = pl.RecordingConnector(_ReadOnly(_classic_db()), created=[])
        for call in (
            lambda: rec.merge_fencers(101, 102),
            lambda: rec.clear_tournament_results(500),
            lambda: rec.set_tournament_participant_count(500, 3),
            lambda: rec.upsert_joining_check(7, "EPEE", "M", True, {}),
        ):
            with pytest.raises(pl.PlanRefused) as e:
                call()
            assert e.value.kind == "precondition"
        assert not hasattr(rec, "update_fencer_aliases")
        assert not hasattr(rec, "_sb")

    def test_the_event_reads_back_its_url_and_sources(self):
        """PROMO.PLAN.08"""
        db = _classic_db()
        db.events[7]["url_event"] = None
        rec = pl.RecordingConnector(_ReadOnly(db), created=[])
        rec.set_event_url_event(7, SCHEDULE)
        rec.set_event_ingest_sources(7, [{"name": "Szpada", "status": "committed"}])
        ev = rec.find_event_by_code("PPW3-2025-2026")
        assert ev is not None
        assert ev["url_event"] == SCHEDULE
        assert ev["json_ingest_sources"] == [{"name": "Szpada", "status": "committed"}]
        assert db.events[7]["url_event"] is None


class TestApply:
    def test_apply_maps_placeholders_and_keeps_explicit_ids(self):
        """PROMO.PLAN.09"""
        db = _classic_db()
        rec = pl.RecordingConnector(_ReadOnly(db), created=_created((368, "ZIELIŃSKI", "Marek")))
        rec.insert_fencer(
            {"txt_surname": "ZIELIŃSKI", "txt_first_name": "Marek", "int_birth_year": 1971}
        )
        ref = rec.find_or_create_tournament(7, "SABRE", "M", "V2", "2026-03-14", "PPW")
        rec.ingest_results(ref, [{"id_fencer": 368, "int_place": 1}], participant_count=1)
        refs = pl.apply_plan(rec.ops, db)
        assert db.inserted == [368]
        assert refs == {ref: 500}
        assert db.results[500] == [{"id_fencer": 368, "int_place": 1}]

    def test_apply_refuses_a_tournament_that_moved_since_the_plan(self):
        """PROMO.PLAN.09 — a PROD tournament id the plan read must still be the one found."""
        db = _classic_db()
        db.find_or_create_tournament(7, "EPEE", "M", "V2", "2026-03-14", "PPW")
        rec = pl.RecordingConnector(_ReadOnly(db), created=[])
        rec.find_or_create_tournament(7, "EPEE", "M", "V2", "2026-03-14", "PPW")
        db.tournaments[501] = dict(db.tournaments.pop(500), id_tournament=501)
        with pytest.raises(pl.PlanRefused, match="500"):
            pl.apply_plan(rec.ops, db)


# ---------------------------------------------------------------------------
# Plan, then apply, equals a live run — through the real INGEST_DOMESTIC flow
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, text="", js=None):
        self.text = text
        self._js = js or []

    def raise_for_status(self):
        pass

    def json(self):
        return self._js


class _Ftl:
    """FTL as the driver reads it: a schedule and one data page per listing."""

    def __init__(self, listings: dict[str, tuple[str, list[tuple[str, int]]]]):
        self.listings = listings

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url):
        if "/results/data/" in url:
            uuid = url.rsplit("/", 1)[-1]
            return _Resp(
                js=[
                    {"id": f"{uuid}{p}", "name": n, "place": str(p), "country": "POL"}
                    for n, p in self.listings[uuid][1]
                ]
            )
        # The listing's results page: a DE round, as its round links say (G65 R2).
        return _Resp(text='<a href="/tableaus/scores/X/Y">Tableau</a>')


def _drive(ftl: _Ftl, fn, *args, **kwargs):
    kept = [
        {"uuid": u, "name": name, "finished": True, "day": None}
        for u, (name, _) in ftl.listings.items()
    ]
    with (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=ftl),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
        patch(LONE_BRACKETS_ARE_FINAL, return_value=True),
        patch("python.tools.scrape_ftl_event_urls.parse_event_schedule", return_value=(kept, [])),
        patch("python.pipeline.ingest_cli._fire_staging_report", return_value=None) as staging,
        patch("python.pipeline.ingest_cli._after_event_run") as joining,
    ):
        out = fn(*args, **kwargs)
    return out, staging, joining


def _live(db: MemoryDb, ftl: _Ftl, event_code: str, season_end: int) -> None:
    from python.pipeline import ingest_cli

    _drive(
        ftl,
        ingest_cli.ingest_event_from_url,
        event_code=event_code,
        season_end_year=season_end,
        db=db,
    )


def _plan_then_apply(db: MemoryDb, ftl: _Ftl, event_code: str, season_end: int, created) -> pl.Plan:
    before = db.state()
    plan, staging, joining = _drive(
        ftl,
        pl.plan_event,
        event_code,
        season_end,
        _ReadOnly(db),
        url_event=SCHEDULE,
        created=created,
    )
    assert db.state() == before, "planning wrote to the database"
    staging.assert_not_called()
    joining.assert_not_called()
    payload = json.loads(json.dumps(plan.to_json()))
    pl.apply_plan(payload["ops"], db, status=payload["status"], event_code=event_code)
    return plan


def _created_by(db: MemoryDb) -> list[dict]:
    return [
        {
            "id_fencer": i,
            "surname": db.fencers[i]["txt_surname"],
            "first_name": db.fencers[i]["txt_first_name"],
        }
        for i in db.inserted
    ]


class TestPlanThenApplyEqualsLive:
    def test_per_category_engine_with_a_new_fencer_and_a_declared_year(self):
        """PROMO.PLAN.10 — 2025/26: the second listing finds the fencer the
        first created, and Stage 0's declared year is read back."""
        ftl = _Ftl(
            {
                "U1": (
                    "Szpada Mężczyzn kat. 2",
                    [("KOWALSKI Jan", 1), ("ZIELIŃSKI Marek", 2), ("NOWAK Adam", 3)],
                ),
                "U2": (
                    "Szabla Mężczyzn kat. 2",
                    [("ZIELIŃSKI Marek", 1), ("WIŚNIEWSKI Piotr", 2), ("NOWAK Adam", 3)],
                ),
            }
        )
        live = _classic_db()
        _live(live, ftl, "PPW3-2025-2026", 2026)
        assert len(live.inserted) == 1, "the fixture must create exactly one fencer"
        assert live.fencers[102]["int_birth_year"] == 1971, "the fixture must move a declared year"

        planned = _classic_db()
        plan = _plan_then_apply(planned, ftl, "PPW3-2025-2026", 2026, _created_by(live))
        assert planned.state() == live.state()
        assert [o["op"] for o in plan.ops].count("insert_fencer") == 1
        assert [r["status"] for r in plan.listings["rounds"]] == ["committed", "committed"]

    def test_joined_engine_keeps_the_order_and_the_joined_n(self):
        """PROMO.PLAN.11 — 2026/27: one combined listing, both slices with the
        listing's order."""

        def db() -> MemoryDb:
            return MemoryDb(
                [_fencer(201, "ADAMSKI", "Jan", 1980), _fencer(202, "BORSUK", "Adam", 1972)],
                [_event(8, "PPW4-2026-2027", "2027-02-13", 2)],
            )

        ftl = _Ftl({"U3": ("Szpada Mężczyzn kat. 1-2", [("BORSUK Adam", 1), ("ADAMSKI Jan", 2)])})
        live = db()
        _live(live, ftl, "PPW4-2026-2027", 2027)
        orders = {t["txt_joined_order"] for t in live.tournaments.values()}
        assert orders == {"21"}, "the fixture must write the joined order"

        planned = db()
        plan = _plan_then_apply(planned, ftl, "PPW4-2026-2027", 2027, [])
        assert planned.state() == live.state()
        assert {o["joined_order"] for o in plan.ops if o["op"] == "ingest_results"} == {"21"}


# ---------------------------------------------------------------------------
# plan_event: what promote calls
# ---------------------------------------------------------------------------


class TestPlanEvent:
    FTL = _Ftl({"U1": ("Szpada Mężczyzn kat. 2", [("KOWALSKI Jan", 1), ("WIŚNIEWSKI Piotr", 2)])})

    def test_a_blank_prod_url_takes_the_cert_runs_url(self):
        """PROMO.PLAN.12 — ADR-086's fill-blank tier."""
        db = _classic_db()
        db.events[7]["url_event"] = None
        plan, _, _ = _drive(
            self.FTL,
            pl.plan_event,
            "PPW3-2025-2026",
            2026,
            _ReadOnly(db),
            url_event=SCHEDULE,
            created=[],
        )
        assert {"op": "set_event_url_event", "id_event": 7, "url_event": SCHEDULE} in plan.ops
        assert plan.url_event == SCHEDULE

    def test_an_equal_url_is_left_alone(self):
        """PROMO.PLAN.12"""
        plan, _, _ = _drive(
            self.FTL,
            pl.plan_event,
            "PPW3-2025-2026",
            2026,
            _ReadOnly(_classic_db()),
            url_event=SCHEDULE,
            created=[],
        )
        assert all(o["op"] != "set_event_url_event" for o in plan.ops)

    def test_a_different_prod_url_refuses(self):
        """PROMO.PLAN.12"""
        db = _classic_db()
        db.events[7]["url_event"] = SCHEDULE + "X"
        with pytest.raises(pl.PlanRefused, match="url_event") as e:
            _drive(
                self.FTL,
                pl.plan_event,
                "PPW3-2025-2026",
                2026,
                _ReadOnly(db),
                url_event=SCHEDULE,
                created=[],
            )
        assert e.value.kind == "precondition"

    def test_an_unknown_event_refuses(self):
        """PROMO.PLAN.12 (amended by ADR-113: an international event is planned,
        ROUTE.PLAN.01)"""
        db = _classic_db()
        with pytest.raises(pl.PlanRefused, match="PPW9-2025-2026"):
            pl.plan_event("PPW9-2025-2026", 2026, _ReadOnly(db), url_event=SCHEDULE, created=[])

    def test_the_local_check_reports_a_failed_live_run_and_exits_3(self, tmp_path, monkeypatch):
        """PROMO.PLAN.13 — an event whose live run failed has nothing to compare:
        whatever plan mode then raises is reported, and the exit is 3, never 1
        ("different")."""
        from python.pipeline.promotion import plan_check

        state = tmp_path / "s.json"
        state.write_text(
            json.dumps(
                {
                    "events": ["PPW3-2025-2026"],
                    "created": {"PPW3-2025-2026": []},
                    "errors": {"PPW3-2025-2026": "APIError: refused"},
                    "snapshot": {},
                }
            )
        )
        monkeypatch.setattr(plan_check, "_local_db", _classic_db)
        for raised in (RuntimeError("same error"), pl.PlanRefused("identity", "diverged")):

            def boom(*a, raised=raised, **k):
                raise raised

            monkeypatch.setattr(pl, "plan_event", boom)
            assert plan_check.plan(state) == 3

    def test_the_local_check_plans_a_pzsz_event_from_the_stored_lists(self, tmp_path, monkeypatch):
        """PROMO.PLAN.14 (ADR-119 G15) — a PZSz event is planned from the start
        lists the live half read: LOCAL's newest stored version of each weapon
        and gender, as promote reads the CERT run's (ADR-112 §4). Plan mode
        never fetches pzszerm.pl, and an event of another route is given none."""
        from python.pipeline.promotion import plan_check
        from python.pipeline.promotion.run_record import start_list_sha256
        from python.scrapers.pzsz_start_list import Starter

        old = [Starter("Wzorcowy Jan", 1970)]
        new = [Starter("Wzorcowy Jan", 1971)]

        def row(id_, starters):
            return {
                "id_pzsz_start_list": id_,
                "id_pzsz_event": 4596,
                "id_pzsz_tournament": 0,
                "enum_weapon": "EPEE",
                "enum_gender": "M",
                "txt_sha256": start_list_sha256(starters),
                "jsonb_starters": [[s.name, s.birth_year] for s in starters],
                "txt_source": "saved page",
            }

        class _Db:
            def find_event_by_code(self, code):
                if code == "PPS1e-2026-2027":
                    return {"url_event": SCHEDULE, "id_pzsz_event": 4596}
                return {"url_event": SCHEDULE, "id_pzsz_event": None}

            def fetch_pzsz_start_lists(self, id_pzsz_event):
                assert id_pzsz_event == 4596
                return [row(1, old), row(2, new)]

        given: dict[str, object] = {}

        class _Stop(Exception):
            pass

        def capture(code, *_a, **k):
            given[code] = k.get("pzsz_start_lists")
            raise _Stop

        monkeypatch.setattr(plan_check, "_local_db", _Db)
        monkeypatch.setattr(pl, "plan_event", capture)
        for code in ("PPS1e-2026-2027", "PPW1-2026-2027"):
            state = tmp_path / f"{code}.json"
            state.write_text(json.dumps({"events": [code], "created": {code: []}}))
            with pytest.raises(_Stop):
                plan_check.plan(state)
        lists = given["PPS1e-2026-2027"]
        assert isinstance(lists, dict) and set(lists) == {("EPEE", "M")}
        assert list(lists[("EPEE", "M")].starters) == new
        assert given["PPW1-2026-2027"] is None

    def test_the_sql_apply_names_the_prior_the_live_half_started_from(self, tmp_path, monkeypatch):
        """PROMO.PLAN.15 (ADR-119 G18) — `live` records each event's result
        fingerprint before its run (None when it held no results), and the SQL
        apply names it as the prior, dry run and apply alike, as promote names
        PROD's. Without it an event that already holds results is refused."""
        from python.pipeline import ingest_cli
        from python.pipeline.promotion import plan_check

        held = {
            "PPW1-2026-2027": {"fingerprint": "b" * 64, "has_results": True},
            "PPW2-2026-2027": {"fingerprint": "0" * 64, "has_results": False},
        }

        class _Db:
            def fetch_fencer_db(self):
                return []

            def event_result_state(self, code):
                return held[code]

        applies: list[dict] = []

        def rpc(_db, fn, params):
            if fn == "fn_event_input_fingerprint":
                return {"parts": {"schema": "s"}}
            if fn == "fn_event_result_fingerprint":
                return "f" * 64
            applies.append(params)
            if params["p_dry_run"]:
                raise RuntimeError(f"PROMOTE_DRY_RUN_OK {'f' * 64}")
            return {"skipped": False}

        class _Plan:
            status = "COMPLETED"

            def to_json(self):
                return {"event_code": "PPW1-2026-2027", "ops": []}

        monkeypatch.setattr(plan_check, "_local_db", _Db)
        monkeypatch.setattr(plan_check, "_rpc", rpc)
        monkeypatch.setattr(plan_check, "snapshot", lambda _db, _codes: {})
        monkeypatch.setattr(ingest_cli, "ingest_event_from_url", lambda *_a, **_k: None)
        out = tmp_path / "s.json"
        plan_check.live(list(held), out)
        state = json.loads(out.read_text())
        assert state["priors"] == {"PPW1-2026-2027": "b" * 64, "PPW2-2026-2027": None}
        plan_check._sql_apply(_Db(), _Plan(), state, "PPW1-2026-2027")
        assert [a["p_prior_fingerprint"] for a in applies] == ["b" * 64, "b" * 64]

    MUNICH = "PEW4fs-2026-2027"
    OPHARDT = "https://www.fencingworldwide.com/en/34654-2026/tournament/"
    OPHARDT_SOURCE = {"slot": "url_event", "url": OPHARDT}
    OPHARDT_BRACKET = "https://www.fencingworldwide.com/en/903540-2026/results/"

    def test_PLANCHK_01_live_saves_the_sources_and_the_content_of_its_run(
        self, tmp_path, monkeypatch
    ):
        """PLANCHK.01 (D7 A of doc/plans/fixes-after-munich-trial-staging-report-
        ophardt-reader-tools-2026-12-05.html) — the live half keeps the result
        slots and URLs that its run read, and the key and the hash of each
        listing: what promote takes from the CERT run. The state names no fencer
        for them."""
        from python.pipeline import ingest_cli
        from python.pipeline.promotion import plan_check

        class _Db:
            def fetch_fencer_db(self):
                return []

            def event_result_state(self, code):
                return {"fingerprint": "0" * 64, "has_results": False}

        def ingest(code, season_end, *, db, md_target, listing_log):
            assert (code, season_end, md_target) == (self.MUNICH, 2027, "none")
            listing_log.add_sources([self.OPHARDT_SOURCE])
            listing_log.rounds.append(
                {
                    "name": "Foil Men's O50",
                    "uuid": self.OPHARDT_BRACKET,
                    "sha256": "a" * 64,
                    "status": "committed",
                    "rows": [[3, "SURNAME First"]],
                }
            )
            listing_log.add_unparseable("a name not understood", "U9")

        def rpc(_db, fn, _params):
            return {"parts": {"schema": "s"}} if fn == "fn_event_input_fingerprint" else "f" * 64

        monkeypatch.setattr(plan_check, "_local_db", _Db)
        monkeypatch.setattr(plan_check, "_rpc", rpc)
        monkeypatch.setattr(plan_check, "snapshot", lambda _db, _codes: {})
        monkeypatch.setattr(ingest_cli, "ingest_event_from_url", ingest)
        out = tmp_path / "s.json"

        plan_check.live([self.MUNICH], out)

        state = json.loads(out.read_text())
        assert state["listings"] == {
            self.MUNICH: {
                "sources": [self.OPHARDT_SOURCE],
                "rounds": [{"uuid": self.OPHARDT_BRACKET, "sha256": "a" * 64}],
            }
        }
        assert "SURNAME" not in json.dumps(state["listings"])

    def test_PLANCHK_02_plan_gives_the_saved_sources_and_content_to_plan_event(
        self, tmp_path, monkeypatch
    ):
        """PLANCHK.02 — before D7 A the plan half gave plan_event no sources and
        no content. A state file of an earlier version has none: it plans as
        before."""
        from python.pipeline.promotion import plan_check

        saved = {
            "sources": [self.OPHARDT_SOURCE],
            "rounds": [{"uuid": self.OPHARDT_BRACKET, "sha256": "a" * 64}],
        }

        class _Db:
            def find_event_by_code(self, code):
                return {"url_event": TestPlanEvent.OPHARDT, "id_pzsz_event": None}

        given: list[tuple] = []

        class _Stop(Exception):
            pass

        def capture(_code, *_a, **k):
            given.append((k.get("sources"), k.get("taken")))
            raise _Stop

        monkeypatch.setattr(plan_check, "_local_db", _Db)
        monkeypatch.setattr(pl, "plan_event", capture)
        code = self.MUNICH
        for name, state in (
            ("new", {"events": [code], "created": {code: []}, "listings": {code: saved}}),
            ("old", {"events": [code], "created": {code: []}}),
        ):
            path = tmp_path / f"{name}.json"
            path.write_text(json.dumps(state))
            with pytest.raises(_Stop):
                plan_check.plan(path)
        assert given == [(saved["sources"], saved["rounds"]), (None, None)]

    def test_PLANCHK_02_with_the_saved_content_the_plan_takes_each_source_bracket(self):
        """PLANCHK.02 — Ophardt gives no finished signal. Promote's plan takes a
        source bracket exactly when the run took the same content (TakenByRun,
        ADR-119 §1). With no content from the run, no source bracket is final:
        that was the plan half before D7 A."""
        from python.pipeline import international_sources as src
        from python.pipeline.promotion import lifecycle, plan_check
        from python.pipeline.promotion.run_record import ListingLog
        from python.tests import test_ophardt_dartagnan_event_readers as oph

        event = {"txt_code": self.MUNICH}
        served = {
            oph.TWO_BANDS: oph._tournament_page(("1-2026", oph.O60)),
            f"{oph.FWW}/en/1-2026/results/": oph._results_page(
                oph._results_row("1.", 11), oph._results_row("2.", 12), cid="1-2026"
            ),
        }

        def read(finality):
            return src.read_brackets(
                event, [oph.TWO_BANDS], fetcher=oph._fetcher(served), finality=finality
            )

        # The live run: the event is over, so each source bracket is final.
        recs, _, _ = read(src.SETTLED)
        log = ListingLog()
        log.add_sources([{"slot": "url_event", "url": oph.TWO_BANDS}])
        for rec in recs:
            log.add_round(rec, {"status": "committed"})
        content = plan_check.run_content(log)
        assert content["sources"] == [{"slot": "url_event", "url": oph.TWO_BANDS}]

        none, _, waits = read(src.TakenByRun([]))
        assert none == [] and [s["reason"] for s in waits] == [lifecycle.SEEN_ONCE]

        taken, _, skipped = read(src.TakenByRun(content["rounds"]))
        assert [(r["name"], r["count"]) for r in taken] == [("Sabre Women's O60", 2)]
        assert skipped == []

    def test_the_plan_carries_every_listings_hash(self):
        """PROMO.PLAN.12 — promote compares them with the CERT run's."""
        plan, _, _ = _drive(
            self.FTL,
            pl.plan_event,
            "PPW3-2025-2026",
            2026,
            _ReadOnly(_classic_db()),
            url_event=SCHEDULE,
            created=[],
        )
        (round_,) = plan.listings["rounds"]
        assert len(round_["sha256"]) == 64
        assert plan.listings["schedule"]["kept"] == 1
        assert json.loads(json.dumps(plan.to_json()))["event_code"] == "PPW3-2025-2026"
