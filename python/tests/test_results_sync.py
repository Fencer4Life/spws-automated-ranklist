"""SYNC — the hourly results sync (ADR-119 §4, D5–D9, D12, G7).

doc/plans/partial-ingest-promote-results-sync-2026-10-31.html, release 3 (§03e).

Every hour an event in its window is read, compared with the latest finished
CERT run, ingested on CERT when its listings changed and promoted to PROD. These
are the parts of a cycle and the command line's three steps, with fake SQL and
outputs, no database and no network:

  SYNC.SEL.01  the window by the due moment: first day to the day after the
               end date, in Warsaw, in both DST states;
  SYNC.SEL.02  COMPLETED and CANCELLED are never selected;
  SYNC.SEL.03  the link is the switch (G7): a link on CERT or PROD, or an EVF
               results id on the international route; a manual code is taken
               out of its window, and refused with one line without a link;
  SYNC.SEL.04  a paused event is not selected; a manual code lifts its pause;
  SYNC.SEL.05  the matrix and its count; RESULTS_SYNC=off ends a scheduled
               select and not a manual one;
  SYNC.DUE.01  scheduled_moment reads an hour range (the daily form unchanged:
               PZSZ.SL.10 stays green);
  SYNC.CYCLE.01-04  the compare: nothing changed, promote only, changed, and
               two reads of an unchanged source compare equal;
  SYNC.CYCLE.05  the one line of each outcome (§04.6);
  SYNC.PAUSE.01  every failure pauses the event, with a reason free of names,
               and the database takes exactly the cycle's verdicts;
  SYNC.PAUSE.05  the ☀ line names every event in window, paused or not;
  SYNC.PZSZ.01-02  a start list's hash is part of the compare;
  SYNC.PAUSE.06  RESULTS_SYNC=off ends a scheduled select silently;
  SYNC.CYCLE.08  the compare reads as the ingest reads (G35 A);
  SYNC.CYCLE.09  a dry run says what the cycle would do (G36 A);
  SYNC.BOT.01-03  the Telegram bot's hourly trigger starts a scheduled cycle
               (G47 A): its slot is the UTC hour it runs in, it works on the
               moment it runs, obeys RESULTS_SYNC and sends the ☀ line in the
               08 UTC hour, and outside the cycles' hours runs none;
  SYNC.DEDUP.01-04  a scheduled cycle that begins within 20 minutes of the
               last ends at its select, the day's ☀ line is sent once, and a
               manual run or a dry run records no start;
  SYNC.FTL.01, SYNC.SEL.06-09, SYNC.CYCLE.10-16  an event read only from
               FencingTimeLive (ADR-120): taken by each cycle of its window,
               as every other event (FR-186, Q6 A of 4 Dec 2026), compared
               by its schedule alone, a cycle stopped by the daily cap
               records "budget" and pauses nothing, and a sent line carries
               the day's count from 80% of the cap;
  SYNC.DAY.03  the first morning cycle writes the count of the events it
               takes on CERT, and no other cycle writes it (FR-186);
  SYNC.CRON.01  results-sync.yml keeps one cron line, the morning line.

The morning cycle is told by the cron line that fired (G28 A), or by the hour
the bot runs in (G47 A), and the select sends the ☀ line (G29 A).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.promotion import results_sync as rs

UTC = dt.UTC
CRON = "13 8-20 * * *"
PPW = "PPW2-2026-2027"  # domestic
PPS = "PPS2e-2026-2027"  # roster (PZSz)
PEW = "PEW3ef-2026-2027"  # international


def _event(
    code: str = PEW,
    start: str = "2026-11-14",
    end: str | None = "2026-11-15",
    status: str = "PLANNED",
    **links,
):
    return {"txt_code": code, "enum_status": status, "dt_start": start, "dt_end": end, **links}


# --------------------------------------------------------------------------
# SYNC.SEL.01 / SYNC.DUE.01 — the window, by the moment the cron was due
# --------------------------------------------------------------------------


class TestWindow:
    def test_SYNC_SEL_01_a_two_day_event_from_its_first_day_to_the_day_after_its_end(self):
        row = _event(start="2026-11-14", end="2026-11-15")
        days = {d: rs.in_window(row, dt.date(2026, 11, d)) for d in (13, 14, 15, 16, 17)}
        assert days == {13: False, 14: True, 15: True, 16: True, 17: False}

    def test_SYNC_SEL_01_a_one_day_event(self):
        for end in (None, "", "2026-11-22"):
            row = _event(code=PPS, start="2026-11-22", end=end)
            got = [rs.in_window(row, dt.date(2026, 11, d)) for d in (21, 22, 23, 24)]
            assert got == [False, True, True, False], end

    def test_SYNC_SEL_01_winter_a_late_evening_run_after_midnight_is_the_day_it_was_due(self):
        # Due 20:13 UTC on 16 Nov (21:13 Warsaw), started 23:40 UTC (00:40 Warsaw, 17 Nov).
        day = rs.due_day(CRON, dt.datetime(2026, 11, 16, 23, 40, tzinfo=UTC))
        assert day == dt.date(2026, 11, 16)
        assert rs.in_window(_event(), day)

    def test_SYNC_SEL_01_summer_the_last_cycle_of_the_day_after_the_end(self):
        row = _event(start="2027-06-12", end="2027-06-13")
        # Due 20:13 UTC on 14 June (22:13 Warsaw), started 22:30 UTC (00:30 Warsaw, 15 June).
        late = rs.due_day(CRON, dt.datetime(2027, 6, 14, 22, 30, tzinfo=UTC))
        assert late == dt.date(2027, 6, 14) and rs.in_window(row, late)
        # The first cycle on 15 June (10:13 Warsaw) is out.
        morning = rs.due_day(CRON, dt.datetime(2027, 6, 15, 8, 20, tzinfo=UTC))
        assert morning == dt.date(2027, 6, 15) and not rs.in_window(row, morning)

    def test_SYNC_SEL_01_a_manual_run_reads_the_warsaw_clock(self):
        assert rs.due_day(None, dt.datetime(2026, 11, 16, 23, 40, tzinfo=UTC)) == dt.date(
            2026, 11, 17
        )


class TestDueMoment:
    """SYNC.DUE.01: the latest moment at or before now that matches the cron's
    minute and one of its hours in UTC, read in Warsaw."""

    @staticmethod
    def _due(now: dt.datetime) -> dt.datetime:
        from python.scrapers.pzsz_start_list_store import scheduled_moment

        return scheduled_moment(CRON, now).astimezone(UTC)

    def test_SYNC_DUE_01_inside_the_range_the_latest_slot(self):
        assert self._due(dt.datetime(2026, 11, 14, 10, 5, tzinfo=UTC)) == dt.datetime(
            2026, 11, 14, 9, 13, tzinfo=UTC
        )
        assert self._due(dt.datetime(2026, 11, 14, 8, 13, tzinfo=UTC)) == dt.datetime(
            2026, 11, 14, 8, 13, tzinfo=UTC
        )

    def test_SYNC_DUE_01_after_the_range_the_evening_slot(self):
        assert self._due(dt.datetime(2026, 11, 14, 23, 59, tzinfo=UTC)) == dt.datetime(
            2026, 11, 14, 20, 13, tzinfo=UTC
        )

    def test_SYNC_DUE_01_before_the_range_yesterdays_evening_slot(self):
        assert self._due(dt.datetime(2026, 11, 15, 8, 12, tzinfo=UTC)) == dt.datetime(
            2026, 11, 14, 20, 13, tzinfo=UTC
        )
        assert self._due(dt.datetime(2026, 11, 15, 0, 30, tzinfo=UTC)) == dt.datetime(
            2026, 11, 14, 20, 13, tzinfo=UTC
        )

    def test_SYNC_DUE_01_the_daily_form_is_unchanged(self):
        from python.scrapers.pzsz_start_list_store import scheduled_moment

        moment = scheduled_moment("11 9 * * *", dt.datetime(2026, 10, 25, 12, 41, tzinfo=UTC))
        assert (moment.date(), moment.hour, moment.minute) == (dt.date(2026, 10, 25), 10, 11)

    def test_SYNC_DUE_01_a_range_that_is_not_hours_of_one_day_is_refused(self):
        from python.scrapers.pzsz_start_list_store import scheduled_moment

        for cron in ("13 20-8 * * *", "13 8-24 * * *", "60 8 * * *", "13 8-20/2 * * *"):
            with pytest.raises(ValueError):
                scheduled_moment(cron, dt.datetime(2026, 11, 14, 10, 5, tzinfo=UTC))


# --------------------------------------------------------------------------
# SYNC.SEL.02-05 — which events a cycle takes
# --------------------------------------------------------------------------

DAY = dt.date(2026, 11, 14)


def _select(cert, prod=None, pauses=None, **kw):
    kw.setdefault("day", DAY)
    return rs.select(cert, prod or {}, pauses or {}, **kw)


class TestSelect:
    def test_SYNC_SEL_02_completed_and_cancelled_are_never_selected(self):
        rows = [
            _event(code=f"PEW{n}ef-2026-2027", status=s, url_event="https://e/1")
            for n, s in enumerate(
                ("PLANNED", "SCHEDULED", "IN_PROGRESS", "COMPLETED", "CANCELLED"), start=3
            )
        ]
        assert _select(rows).events == ["PEW3ef-2026-2027", "PEW4ef-2026-2027", "PEW5ef-2026-2027"]

    def test_SYNC_SEL_03_the_link_is_the_switch(self):
        rows = [
            _event(code=PPW, url_event="https://ftl/1"),
            _event(code="PPW3-2026-2027"),  # its link is on PROD only
            _event(code="PPW4-2026-2027"),  # no link anywhere
            _event(code=PEW, url_event_3="https://engarde/1"),
            _event(code="PEW4ef-2026-2027", id_evf_event=85),
            _event(code="PPW5-2026-2027", id_evf_event=85),  # domestic: no EVF id route
            _event(code=PPS, url_event="  "),
        ]
        prod = {"PPW3-2026-2027": {"url_event": "https://ftl/3"}}
        got = _select(rows, prod)
        assert got.events == ["PEW3ef-2026-2027", "PEW4ef-2026-2027", PPW, "PPW3-2026-2027"]
        assert got.no_link == [PPS, "PPW4-2026-2027", "PPW5-2026-2027"]
        assert got.refused is None

    def test_SYNC_SEL_03_a_manual_code_is_taken_outside_its_window(self):
        rows = [_event(code=PEW, start="2026-12-01", end="2026-12-02", url_event="https://e/1")]
        got = _select(rows, code=PEW, scheduled=False)
        assert (got.events, got.refused) == ([PEW], None)

    def test_SYNC_SEL_03_a_manual_code_without_a_link_is_refused_and_not_paused(self):
        got = _select([_event(code=PEW)], code=PEW, scheduled=False)
        assert got.events == [] and got.resume == []
        assert got.refused == (
            f"{PEW}: no results link on CERT or PROD; set it in Admin, then sync again"
        )

    @pytest.mark.parametrize("status", ["COMPLETED", "CANCELLED"])
    def test_SYNC_SEL_03_a_manual_code_still_never_takes_a_closed_event(self, status):
        got = _select(
            [_event(code=PEW, status=status, url_event="https://e/1")], code=PEW, scheduled=False
        )
        assert got.events == [] and got.refused == f"{PEW} is {status}: the sync does not take it"

    def test_SYNC_SEL_03_a_manual_code_the_select_does_not_know_is_refused(self):
        got = _select([], code=PEW, scheduled=False)
        assert got.events == []
        assert got.refused == f"{PEW} is not an event of the active season on the route"

    def test_SYNC_SEL_04_a_paused_event_is_not_selected(self):
        rows = [
            _event(code=PEW, url_event="https://e/1"),
            _event(code=PPW, url_event="https://f/1"),
        ]
        pause = {
            "paused_at": "2026-11-13T16:13:00+00:00",
            "paused_reason": "identity, Women's Foil V1",
            "paused_by_run": "https://github.com/o/r/actions/runs/9",
        }
        got = _select(rows, pauses={PEW: pause})
        assert got.events == [PPW]
        assert got.paused == [{"code": PEW, **pause}]
        assert got.resume == []

    def test_SYNC_SEL_04_a_manual_code_lifts_its_pause_first(self):
        pause = {"paused_at": "2026-11-13T16:13:00+00:00", "paused_reason": "x"}
        got = _select(
            [_event(code=PEW, url_event="https://e/1")],
            pauses={PEW: pause},
            code=PEW,
            scheduled=False,
        )
        assert (got.events, got.resume, got.paused) == ([PEW], [PEW], [])

    def test_SYNC_SEL_05_the_matrix_and_its_count(self):
        got = _select([_event(code=PEW, url_event="https://e/1"), _event(code=PPW, url_event="u")])
        # Each cycle is told its event and season end year (ingest-event.yml needs both).
        assert (json.loads(got.matrix()), got.count) == (
            [
                {"event_code": PEW, "season_end_year": 2027},
                {"event_code": PPW, "season_end_year": 2027},
            ],
            2,
        )
        empty = _select([_event(code=PEW, start="2026-12-01", url_event="https://e/1")])
        assert (json.loads(empty.matrix()), empty.count) == ([], 0)

    @pytest.mark.parametrize("value", ["off", "OFF", " off "])
    def test_SYNC_SEL_05_the_switch_ends_a_scheduled_select(self, value):
        rows = [_event(code=PEW, url_event="https://e/1")]
        got = _select(rows, switch=value)
        assert (got.events, got.off) == ([], True)
        manual = _select(rows, switch=value, scheduled=False)
        assert (manual.events, manual.off) == ([PEW], False)

    @pytest.mark.parametrize("value", [None, "", "on", "of"])
    def test_SYNC_SEL_05_absent_or_anything_else_is_on(self, value):
        got = _select([_event(code=PEW, url_event="https://e/1")], switch=value)
        assert (got.events, got.off) == ([PEW], False)


# --------------------------------------------------------------------------
# SYNC.CYCLE.01-04, SYNC.PZSZ.01-02 — the compare
# --------------------------------------------------------------------------


def _parsed(places=(1, 2, 3), url="https://o/1"):
    return ParsedTournament(
        source_kind=SourceKind.FTL,
        results=[
            ParsedResult(source_row_id=f"r{p}", fencer_name=f"FENCER{p} Jan", place=p)
            for p in places
        ],
        raw_pool_size=len(places),
        weapon="EPEE",
        gender="M",
        category_hint="V2",
        source_url=url,
        tournament_name="EPEE M V2",
    )


def _rec(name="Men's Epee V2", uuid="u2", places=(1, 2, 3), start_list=None):
    rec = {
        "name": name,
        "uuid": uuid,
        "url": f"https://ftl/{uuid}",
        "count": len(places),
        "has_de": True,
        "weapon": "EPEE",
        "gender": "M",
        "cats": ["V2"],
        "_base": _parsed(places, url=f"https://ftl/{uuid}"),
    }
    if start_list:
        rec["start_list_sha256"] = start_list
    return rec


def _read(recs, skipped=(), sources=None, pzsz_event=None):
    from python.pipeline.ingest_cli import EventRead

    return EventRead(
        route="domestic",
        kept=[{"uuid": r["uuid"], "name": r["name"]} for r in recs],
        skipped=list(skipped),
        unparseable=[],
        listings=list(recs),
        decisions=[{"status": "committed", "reason": "", "commit_cats": ["V2"]} for _ in recs],
        overrides=None,
        sources=sources,
        pzsz_event=pzsz_event,
    )


def _run_of(read, run_id=14, fingerprint="a" * 64):
    """The latest FINISHED run, as the CERT row stores what the read logged.
    The commit changes a round's verdict; the compare must not read it."""
    from python.pipeline.promotion.run_record import ListingLog

    log = ListingLog()
    log.add_read(read)
    listings = json.loads(json.dumps(log.listings(), default=str))
    for r in listings["rounds"]:
        r["status"] = "dropped"
    return {"id": run_id, "listings": listings, "result_fingerprint": fingerprint}


WAITING = {
    "uuid": "u5",
    "name": "Women's Foil V1",
    "reason": "not final (its schedule row does not say Finished)",
}


class TestCompare:
    def test_SYNC_CYCLE_01_nothing_changed_and_prod_current(self):
        read = _read([_rec()], [WAITING])
        got = rs.compare(read, _run_of(read), "a" * 64)
        assert got == rs.Comparison(changed=False, promote_only=False, previous_run=14, new=[])

    def test_SYNC_CYCLE_02_the_same_hashes_and_prod_behind(self):
        read = _read([_rec()])
        for prod in ("b" * 64, None):
            got = rs.compare(read, _run_of(read), prod)
            assert (got.changed, got.promote_only, got.previous_run) == (False, True, 14)

    def test_SYNC_CYCLE_03_a_first_run_is_a_change(self):
        got = rs.compare(_read([_rec(), _rec("Men's Epee V3", "u3", (1, 2))]), None, None)
        assert (got.changed, got.promote_only, got.previous_run) == (True, False, None)
        assert got.new == [("Men's Epee V2", 3), ("Men's Epee V3", 2)]

    def test_SYNC_CYCLE_03_a_listing_whose_rows_changed(self):
        before = _read([_rec(), _rec("Men's Epee V3", "u3", (1, 2))])
        now = _read([_rec(), _rec("Men's Epee V3", "u3", (1, 2, 3))])
        got = rs.compare(now, _run_of(before), "a" * 64)
        assert (got.changed, got.new) == (True, [("Men's Epee V3", 3)])

    def test_SYNC_CYCLE_03_a_new_round(self):
        before = _read([_rec()], [WAITING])
        now = _read([_rec(), _rec("Women's Foil V1", "u5", (1, 2, 3, 4))])
        got = rs.compare(now, _run_of(before), "a" * 64)
        assert (got.changed, got.new) == (True, [("Women's Foil V1", 4)])

    def test_SYNC_CYCLE_03_the_schedule_alone(self):
        before = _read([_rec()])
        now = _read([_rec()], [WAITING])
        got = rs.compare(now, _run_of(before), "a" * 64)
        assert (got.changed, got.new) == (True, [])

    def test_SYNC_CYCLE_03_the_result_slots_alone(self):
        before = _read([_rec()], sources=[{"slot": "url_event", "url": "https://e/1"}])
        now = _read(
            [_rec()],
            sources=[
                {"slot": "url_event", "url": "https://e/1"},
                {"slot": "url_event_2", "url": "https://e/2"},
            ],
        )
        assert rs.compare(now, _run_of(before), "a" * 64).changed

    def test_SYNC_PZSZ_01_the_compare_reads_the_start_lists_hash(self):
        """§04.9: a PZSz round's start-list hash is part of the comparison."""
        before = _read([_rec(start_list="1" * 64)], pzsz_event=4588)
        same = _read([_rec(start_list="1" * 64)], pzsz_event=4588)
        assert not rs.compare(same, _run_of(before), "a" * 64).changed

    def test_SYNC_PZSZ_02_a_new_stored_start_list_alone_is_a_change(self):
        before = _read([_rec(start_list="1" * 64)], pzsz_event=4588)
        now = _read([_rec(start_list="2" * 64)], pzsz_event=4588)
        got = rs.compare(now, _run_of(before), "a" * 64)
        assert (got.changed, got.new) == (True, [("Men's Epee V2", 3)])

    @pytest.mark.parametrize(
        "url",
        [
            "https://www.4fence.it/FIS/Risultati/2026-11-14-07_Napoli/index.php",
            "https://fencingworldwide.com/en/12345-2026/tournament/",
            "https://dartagnan.live/2026/salzburg/en/index.html",
        ],
    )
    def test_SYNC_CYCLE_04_two_reads_of_an_unchanged_source_compare_equal(self, url):
        """A bracket waiting on the 60-minute rule is skipped with a reason that
        carries no clock, so cycle after cycle the schedule hashes the same."""
        from python.pipeline import international_sources as src

        parsed = _parsed(url="https://o/1")
        fetcher = MagicMock()
        fetcher.fetch_event_url_with_skips.return_value = ([parsed], [])
        first = dt.datetime(2026, 11, 14, 9, 13, tzinfo=UTC)

        def read_at(now: dt.datetime):
            recs, _kept, skipped = src.read_brackets(
                {"txt_code": PEW},
                [url],
                fetcher=fetcher,
                finality=src.Sightings(lambda _k, _s: first, now=now, ended=False),
            )
            assert recs == [] and len(skipped) == 1
            return _read([], skipped, sources=[{"slot": "url_event", "url": url}])

        early = read_at(first + dt.timedelta(minutes=1))
        later = read_at(first + dt.timedelta(minutes=58))
        got = rs.compare(later, _run_of(early), "a" * 64)
        assert (got.changed, got.promote_only) == (False, False)


# --------------------------------------------------------------------------
# SYNC.CYCLE.05, SYNC.PAUSE.01 — what a cycle says, and when it pauses
# --------------------------------------------------------------------------

MOMENT = dt.datetime(2026, 11, 14, 13, 13, tzinfo=UTC)  # 14:13 Warsaw
RUN_URL = "https://github.com/Fencer4Life/SPWSranklist/actions/runs/77"
REFUSAL = "KOWALSKA Anna declared 1979, the bracket allows 1966–1975"  # a name: Telegram only


def _cycle(**kw):
    kw.setdefault("code", PPW)
    kw.setdefault("moment", MOMENT)
    kw.setdefault("run_url", RUN_URL)
    return rs.Cycle(**kw)


def _new_run(status="FINISHED", run_id=15, rounds=(), skipped=(), **kw):
    return {
        "id": run_id,
        "status": status,
        "listings": {
            "schedule": {"skipped": [{"name": n, "reason": r} for n, r in skipped]},
            "rounds": list(rounds),
            **kw.pop("listings", {}),
        },
        **kw,
    }


CHANGED = rs.Comparison(changed=True, promote_only=False, previous_run=14, new=[])


def _lines(cycle) -> list[str]:
    line = rs.cycle_line(cycle)
    assert line is not None
    return line.splitlines()


class TestCycleLine:
    def test_SYNC_CYCLE_05_a_quiet_cycle_says_nothing_and_does_not_pause(self):
        cycle = _cycle(comparison=rs.Comparison(False, False, 14, []))
        assert (rs.cycle_line(cycle), rs.verdict(cycle), rs.pause_for(cycle)) == (
            None,
            "unchanged",
            None,
        )

    def test_SYNC_CYCLE_05_promoted(self):
        cycle = _cycle(
            comparison=rs.Comparison(
                True, False, 14, [("Men's Epee V2", 18), ("Men's Epee V3", 11)]
            ),
            run=_new_run(
                skipped=[("A", "not final (its schedule row does not say Finished)")] * 5
                + [("Team", "team event")],
                gate={"passed": True, "findings": []},
                promote={"outcome": "applied", "fingerprint": "f" * 64},
            ),
            promote={"result": "success", "writes": 41},
        )
        assert rs.cycle_line(cycle) == (
            f"✅ {PPW} · cycle 14:13 · CERT run 15 · promoted to PROD (41 writes)\n"
            "   new: Men's Epee V2 (18), Men's Epee V3 (11) · 5 listings not final: A, A, A, A, A"
            f" · report: staging-reports/{PPW}/full.md"
        )
        assert (rs.verdict(cycle), rs.pause_for(cycle)) == ("promoted", None)

    def test_SYNC_CYCLE_05_promote_only_names_the_run_it_promoted(self):
        cycle = _cycle(
            comparison=rs.Comparison(False, True, 14, []),
            run=_new_run(run_id=14, promote={"outcome": "applied", "fingerprint": "f" * 64}),
            promote={"result": "success", "writes": 1},
        )
        assert rs.cycle_line(cycle) == (
            f"✅ {PPW} · cycle 14:13 · CERT run 14 · promoted to PROD (1 write)\n"
            f"   report: staging-reports/{PPW}/full.md"
        )

    def test_SYNC_CYCLE_05_a_refused_listing(self):
        cycle = _cycle(
            code=PEW,
            moment=dt.datetime(2026, 11, 14, 16, 13, tzinfo=UTC),
            comparison=CHANGED,
            prod_holds_previous=True,
            run=_new_run(
                status="FAILED",
                error=f"ListingRefused: {REFUSAL}",
                listings={
                    "refusal": {
                        "listing": "Women's Foil V1",
                        "kind": "identity",
                        "message": REFUSAL,
                    }
                },
            ),
        )
        assert rs.cycle_line(cycle) == (
            f"❌ {PEW} · cycle 17:13 · CERT run 15 FAILED, CERT unchanged (run 14 stands), "
            "PROD keeps run 14\n"
            f"   ListingRefused [identity] Women's Foil V1: {REFUSAL}\n"
            f"   PAUSED. Fix it, then send: sync {PEW}"
        )
        assert rs.verdict(cycle) == "failed"
        assert rs.pause_for(cycle) == (
            "identity, Women's Foil V1: a row fits no single roster fencer",
            RUN_URL,
        )  # REFUSAL.SAY (G60 A): what the refusal means, still no name

    def test_SYNC_CYCLE_05_a_failed_first_run(self):
        cycle = _cycle(
            comparison=rs.Comparison(True, False, None, []),
            prod_holds_previous=False,
            run=_new_run(status="FAILED", error="ApplyRefused: The apply of X refused"),
        )
        assert _lines(cycle) == [
            f"❌ {PPW} · cycle 14:13 · CERT run 15 FAILED, CERT unchanged, PROD unchanged",
            "   ApplyRefused: The apply of X refused",
            f"   PAUSED. Fix it, then send: sync {PPW}",
        ]
        assert rs.pause_for(cycle) == ("ApplyRefused", RUN_URL)

    def test_SYNC_CYCLE_05_the_gate_blocks(self):
        cycle = _cycle(
            comparison=CHANGED,
            run=_new_run(
                gate={
                    "passed": False,
                    "findings": [
                        {
                            "check": "birth years",
                            "kind": "identity",
                            "message": "NOWAK Jan: estimated",
                        },
                        {"check": "scores", "kind": "information", "message": "fine"},
                    ],
                }
            ),
        )
        assert _lines(cycle) == [
            f"❌ {PPW} · cycle 14:13 · CERT run 15 · the gate blocks promote, PROD keeps run 14",
            "   [identity] birth years: NOWAK Jan: estimated",
            f"   PAUSED. Fix it, then send: sync {PPW}",
        ]
        assert (rs.verdict(cycle), rs.pause_for(cycle)) == (
            "blocked",
            ("gate: 1 identity", RUN_URL),
        )

    def test_SYNC_CYCLE_05_promote_refused(self):
        cycle = _cycle(
            comparison=CHANGED,
            run=_new_run(
                gate={"passed": True, "findings": []},
                promote={"outcome": "refused", "reason": "The source changed since the CERT run."},
            ),
            promote={"result": "failure"},
        )
        assert _lines(cycle) == [
            f"❌ {PPW} · cycle 14:13 · CERT run 15 · promote to PROD refused, PROD unchanged",
            "   The source changed since the CERT run.",
            f"   PAUSED. Fix it, then send: sync {PPW}",
        ]
        assert (rs.verdict(cycle), rs.pause_for(cycle)) == ("refused", ("promote refused", RUN_URL))

    def test_SYNC_CYCLE_05_promote_failed_without_a_ledger_entry(self):
        cycle = _cycle(
            comparison=CHANGED,
            run=_new_run(gate={"passed": True, "findings": []}),
            promote={"result": "failure"},
        )
        assert _lines(cycle) == [
            f"❌ {PPW} · cycle 14:13 · CERT run 15 · promote to PROD failed, PROD unchanged",
            f"   the promote job failed: {RUN_URL}",
            f"   PAUSED. Fix it, then send: sync {PPW}",
        ]
        assert rs.pause_for(cycle) == ("promote failed", RUN_URL)

    def test_SYNC_CYCLE_05_the_refresh_stopped(self):
        report = (
            "# Refresh cert from PROD · apply · 2026-11-14 09:13 UTC\n\n"
            "status: stopped_renumbering\n"
            'counts: {"renumbered": 2}\n'
        )
        cycle = _cycle(code=PPS, comparison=CHANGED, refresh=report)
        assert _lines(cycle) == [
            f"⏸ {PPS} · cycle 14:13 · nothing written",
            "   the PROD→CERT refresh needs the administrator (stopped_renumbering; 2 renumbered)",
            f"   PAUSED. Apply the refresh, then send: sync {PPS}",
        ]
        assert (rs.verdict(cycle), rs.pause_for(cycle)) == (
            "stopped",
            ("refresh: stopped_renumbering", RUN_URL),
        )

    def test_LOG_PRIV_06_the_stopped_line_names_the_stored_report(self):
        """G48 A: the refresh's named lines are in CERT's staging-reports
        bucket, and the ⏸ line says where."""
        report = (
            "status: stopped_renumbering\n"
            'counts: {"renumbered": 2}\n'
            f"stored: staging-reports/{PPS}/refresh/20261114-091300Z.md\n"
        )
        cycle = _cycle(code=PPS, comparison=CHANGED, refresh=report)
        assert _lines(cycle)[1] == (
            "   the PROD→CERT refresh needs the administrator (stopped_renumbering; 2 renumbered);"
            f" its report: staging-reports/{PPS}/refresh/20261114-091300Z.md"
        )

    def test_LOG_PRIV_06_the_outcome_hands_the_stored_report_to_the_line(self):
        """The outcome job reads the stored place from SYNC_REFRESH_REPORT."""
        sent: list[str] = []
        cert, prod = MagicMock(), MagicMock()
        cert.run.return_value = None
        rs.run_outcome(
            PPS,
            cert=cert,
            prod=prod,
            moment=MOMENT,
            comparison=CHANGED,
            run_id=None,
            error=None,
            refresh={
                "status": "stopped_renumbering",
                "counts": '{"renumbered": 2}',
                "stored": f"staging-reports/{PPS}/refresh/20261114-091300Z.md",
            },
            promote={},
            run_url=RUN_URL,
            send=sent.append,
        )
        assert f"its report: staging-reports/{PPS}/refresh/20261114-091300Z.md" in sent[0]

    def test_LOG_PRIV_06_a_refused_refresh_names_its_kind_and_stored_report(self):
        """A refusal (the align function's ALIGN_VCAT names a fencer) is said by
        its kind, with the place of its stored report, not as a cycle that
        ended before a CERT run."""
        report = (
            "status: refused\n"
            "reason: ALIGN_VCAT\n"
            f"stored: staging-reports/{PPS}/refresh/20261114-091300Z.md\n"
        )
        cycle = _cycle(code=PPS, comparison=CHANGED, refresh=report)
        assert _lines(cycle) == [
            f"❌ {PPS} · cycle 14:13 · nothing written, CERT and PROD unchanged",
            "   the PROD→CERT refresh refused (ALIGN_VCAT);"
            f" its report: staging-reports/{PPS}/refresh/20261114-091300Z.md",
            f"   PAUSED. Fix it, then send: sync {PPS}",
        ]
        assert rs.verdict(cycle) == "failed"
        assert rs.pause_for(cycle) == ("refresh refused: ALIGN_VCAT", RUN_URL)

    def test_LOG_PRIV_06_the_outcome_hands_a_refusal_to_the_line(self):
        """The outcome job reads the refusal's kind from SYNC_REFRESH_REASON."""
        sent: list[str] = []
        cert = MagicMock()
        cert.run.return_value = None
        rs.run_outcome(
            PPS,
            cert=cert,
            prod=MagicMock(),
            moment=MOMENT,
            comparison=CHANGED,
            run_id=None,
            error=None,
            refresh={
                "status": "refused",
                "counts": "",
                "reason": "ALIGN_VCAT",
                "stored": f"staging-reports/{PPS}/refresh/20261114-091300Z.md",
            },
            promote={},
            run_url=RUN_URL,
            send=sent.append,
        )
        assert "the PROD→CERT refresh refused (ALIGN_VCAT); its report: staging-reports/" in sent[0]

    def test_SYNC_CYCLE_05_a_read_that_failed_before_a_run_opened(self):
        cycle = _cycle(comparison=None, error="FtlAuthError: the FTL session was refused")
        assert _lines(cycle) == [
            f"❌ {PPW} · cycle 14:13 · nothing written, CERT and PROD unchanged",
            "   FtlAuthError: the FTL session was refused",
            f"   PAUSED. Fix it, then send: sync {PPW}",
        ]
        assert rs.pause_for(cycle) == ("read failed: FtlAuthError", RUN_URL)

    def test_SYNC_CYCLE_05_nothing_final_yet(self):
        cycle = _cycle(
            comparison=CHANGED,
            run=_new_run(skipped=[("A", "not final (its schedule row does not say Finished)")] * 3),
        )
        assert rs.cycle_line(cycle) == (
            f"⏳ {PPW} · cycle 14:13 · CERT run 15 · nothing final yet, nothing written"
            " · 3 listings not final: A, A, A\n"
            "   FencingTimeLive gives a result up to 14 hours after the final."
        )
        assert (rs.verdict(cycle), rs.pause_for(cycle)) == ("nothing_final", None)

    def test_SYNC_PAUSE_01_no_pause_reason_names_a_fencer(self):
        """D12: the reason is shown in the ☀ line and the Actions log; the
        refusal's message stays on the run row and in Telegram."""
        cycle = _cycle(
            comparison=CHANGED,
            run=_new_run(
                status="FAILED",
                error=f"ListingRefused: {REFUSAL}",
                listings={
                    "refusal": {
                        "listing": "Women's Foil V1",
                        "kind": "identity",
                        "message": REFUSAL,
                    }
                },
            ),
        )
        pause = rs.pause_for(cycle)
        assert pause is not None
        reason, _ = pause
        assert "KOWALSKA" not in reason and "1979" not in reason


def test_SYNC_PAUSE_01_the_database_takes_exactly_the_cycles_verdicts():
    """The latest migration's CHECK on txt_last_verdict lists every verdict a
    cycle can record, and nothing else (ADR-120 added "budget")."""
    import re
    from pathlib import Path

    migrations = sorted((Path(__file__).resolve().parents[2] / "supabase/migrations").glob("*.sql"))
    checks = [
        found
        for path in migrations
        if (found := re.search(r"txt_last_verdict IN \(([^)]*)\)", path.read_text("utf-8")))
    ]
    assert checks
    assert tuple(re.findall(r"'([a-z_]+)'", checks[-1].group(1))) == rs.VERDICTS


class TestMorningLine:
    def test_SYNC_PAUSE_05_the_morning_line_names_every_event_in_window(self):
        rows = [
            _event(code=PPW, url_event="https://f/1"),
            _event(code=PEW, url_event="https://e/1"),
            _event(code=PPS),
        ]
        pause = {
            "paused_at": "2026-11-13T16:13:00+00:00",
            "paused_reason": "identity, Women's Foil V1",
        }
        selection = _select(rows, pauses={PEW: pause})
        moment = dt.datetime(2026, 11, 14, 8, 13, tzinfo=UTC)  # 09:13 Warsaw
        assert rs.morning_line(moment, selection) == (
            f"☀ 09:13 · in window: {PPW} (syncing) · "
            f"{PEW} (PAUSED since yesterday 17:13: identity, Women's Foil V1) · "
            f"{PPS} (no results link)"
        )

    def test_SYNC_PAUSE_05_an_empty_window(self):
        assert rs.morning_line(MOMENT, _select([])) == "☀ 14:13 · nothing in window"


# --------------------------------------------------------------------------
# The command line: select, compare and outcome against fake CERT and PROD
# --------------------------------------------------------------------------

RUN_URL_77 = "https://github.com/Fencer4Life/SPWSranklist/actions/runs/77"


class _Sql:
    """CERT or PROD for the sync's command line: what it reads, and every
    write it makes, in order."""

    def __init__(
        self,
        events=(),
        pauses=None,
        links=None,
        runs=None,
        latest=None,
        fingerprints=None,
        begun=None,
        ftl=None,
        weapons=None,
        ends=None,
        last_cycles=None,
    ):
        self._events = [dict(e) for e in events]
        self._last_cycles = dict(last_cycles or {})
        self._weapons = dict(weapons or {})
        self._ends = dict(ends or {})
        self._pauses = dict(pauses or {})
        self._links = dict(links or {})
        self._runs = dict(runs or {})
        self._latest = dict(latest or {})
        self._fps = dict(fingerprints or {})
        self._begun = begun
        self._ftl = ftl
        self.writes: list[tuple] = []

    def ftl_today(self, _day):
        return self._ftl

    def event_weapons(self, code):
        return self._weapons.get(code)

    def event_end(self, code):
        return self._ends.get(code)

    def last_cycle(self, code):
        return self._last_cycles.get(code)

    def begin(self, trigger, morning, day):
        self.writes.append(("begin", trigger, morning, day))
        return self._begun or {"begun": True, "morning_line": morning}

    def morning_count(self, day, count):
        self.writes.append(("morning_count", day, count))

    def events(self):
        return [dict(e) for e in self._events]

    def pauses(self):
        return dict(self._pauses)

    def links(self):
        return dict(self._links)

    def resume(self, code):
        self.writes.append(("resume", code))
        return code in self._pauses

    def pause(self, code, reason, run_url):
        self.writes.append(("pause", code, reason, run_url))

    def cycle(self, code, verdict):
        self.writes.append(("cycle", code, verdict))

    def latest_finished_run(self, code):
        return self._latest.get(code)

    def run(self, run_id):
        return self._runs.get(run_id)

    def result_fingerprint(self, code):
        return self._fps.get(code)


class _Out:
    def __init__(self):
        self.values: dict[str, str] = {}

    def __call__(self, **values):
        self.values.update({k: str(v) for k, v in values.items()})


PAUSED = {
    "paused_at": "2026-11-13T16:13:00+00:00",
    "paused_reason": "identity, Women's Foil V1",
    "paused_by_run": RUN_URL_77,
}
LATE_MORNING = dt.datetime(2026, 11, 14, 9, 40, tzinfo=UTC)  # due 08:13 UTC, 09:13 Warsaw
HOURLY_NOW = dt.datetime(2026, 11, 14, 13, 20, tzinfo=UTC)


def _cli_select(cert, prod=None, **kw):
    sent: list[str] = []
    out = _Out()
    kw.setdefault("now", HOURLY_NOW)
    kw.setdefault("cron", rs.HOURLY)
    code = rs.run_select(cert, prod or _Sql(), send=sent.append, output=out, **kw)
    return code, sent, out.values


class TestMorningCycle:
    def test_SYNC_DUE_01_the_morning_cycle_is_told_by_the_line_that_fired(self):
        """G28 A: the same thirteen cycles as two cron lines; GitHub names the
        line that fired, so a morning run started late is still the morning's."""
        assert (rs.MORNING, rs.HOURLY) == ("13 8 * * *", "13 9-20 * * *")
        assert rs.is_morning(rs.MORNING)
        assert not rs.is_morning(rs.HOURLY) and not rs.is_morning(None)
        from python.scrapers.pzsz_start_list_store import scheduled_moment

        due = scheduled_moment(rs.MORNING, LATE_MORNING)
        assert due.astimezone(UTC) == dt.datetime(2026, 11, 14, 8, 13, tzinfo=UTC)


class TestSelectCli:
    def test_SYNC_SEL_05_the_outputs_of_a_scheduled_select(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        code, sent, out = _cli_select(cert)
        assert code == 0 and sent == []
        assert json.loads(out["events"]) == [{"event_code": PEW, "season_end_year": 2027}]
        assert out["count"] == "1"
        assert dt.datetime.fromisoformat(out["moment"]).astimezone(UTC) == dt.datetime(
            2026, 11, 14, 13, 13, tzinfo=UTC
        )
        # G47 A: a scheduled select records that its cycle began. D7 A (ADR-124):
        # it also writes the count of the events that it takes.
        assert cert.writes == [("begin", "cron", False, DAY), ("morning_count", DAY, 1)]

    def test_SYNC_PAUSE_05_the_select_sends_the_morning_line_on_the_morning_cycle(self):
        """G29 A: the select sees every event in window, so it sends the ☀
        line, even when everything is paused and nothing cycles."""
        cert = _Sql([_event(code=PEW, url_event="https://e/1")], pauses={PEW: PAUSED})
        code, sent, out = _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING)
        assert (code, out["count"]) == (0, "0")
        assert sent == [
            f"☀ 09:13 · in window: {PEW} (PAUSED since yesterday 17:13: identity, Women's Foil V1)"
        ]

    def test_SYNC_PAUSE_05_no_morning_line_on_another_cycle_or_a_dry_run(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        assert _cli_select(cert)[1] == []
        assert _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING, dry_run=True)[1] == []

    def test_SYNC_SEL_04_a_manual_code_lifts_its_pause_on_cert(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")], pauses={PEW: PAUSED})
        code, sent, out = _cli_select(cert, cron=None, code=PEW)
        assert (code, sent, out["count"]) == (0, [], "1")
        assert cert.writes == [("resume", PEW)]

    def test_SYNC_SEL_04_a_dry_run_lifts_nothing(self, capsys):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")], pauses={PEW: PAUSED})
        assert _cli_select(cert, cron=None, code=PEW, dry_run=True)[0] == 0
        assert cert.writes == []
        assert f"(dry run) would lift the pause of {PEW}" in capsys.readouterr().out

    def test_SYNC_SEL_03_a_refused_manual_code_is_told_once_and_fails(self):
        cert = _Sql([_event(code=PEW)])
        code, sent, out = _cli_select(cert, cron=None, code=PEW)
        assert (code, out["count"]) == (1, "0")
        assert sent == [f"{PEW}: {rs.NO_LINK}"]
        assert out["reported"] == "true"  # the failure alert does not say it again
        assert cert.writes == []

    def test_SYNC_PAUSE_06_the_switch_ends_a_scheduled_select_silently(self, capsys):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        code, sent, out = _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING, switch="off")
        assert (code, sent, out["count"]) == (0, [], "0")
        assert capsys.readouterr().out.strip() == "RESULTS_SYNC=off: no scheduled cycle runs"


# --------------------------------------------------------------------------
# SYNC.BOT, SYNC.DEDUP — the bot starts the hourly cycle (G47 A)
# --------------------------------------------------------------------------

BOT_MORNING = dt.datetime(2026, 11, 14, 8, 41, tzinfo=UTC)  # 09:41 Warsaw
BOT_HOURLY = dt.datetime(2026, 11, 14, 13, 41, tzinfo=UTC)


class TestBotCycle:
    """GitHub starts this repository's crons hours late or not at all; the
    Telegram bot's hourly trigger dispatches the sync as a scheduled cycle."""

    def test_SYNC_BOT_01_the_slot_is_the_utc_hour_the_bot_runs_in(self):
        slots = {h: rs.bot_slot(dt.datetime(2026, 11, 14, h, 41, tzinfo=UTC)) for h in range(24)}
        assert slots[8] == rs.MORNING
        assert {h for h, s in slots.items() if s == rs.HOURLY} == set(range(9, 21))
        assert {h for h, s in slots.items() if s is None} == set(range(8)) | {21, 22, 23}
        # by the UTC hour, whatever zone the clock is read in
        warsaw = dt.datetime(2026, 11, 14, 9, 41, tzinfo=rs.lifecycle.WARSAW)
        assert rs.bot_slot(warsaw) == rs.MORNING

    def test_SYNC_BOT_01_a_bot_cycle_works_on_the_moment_it_runs(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        code, sent, out = _cli_select(cert, now=BOT_HOURLY, cron=None, by_bot=True)
        assert (code, sent, out["count"]) == (0, [], "1")
        assert dt.datetime.fromisoformat(out["moment"]) == BOT_HOURLY
        # ADR-124, D7 A: each scheduled cycle that began writes its count.
        assert cert.writes == [("begin", "bot", False, DAY), ("morning_count", DAY, 1)]

    def test_SYNC_BOT_02_the_bot_morning_cycle_sends_the_morning_line(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        code, sent, out = _cli_select(cert, now=BOT_MORNING, cron=None, by_bot=True)
        assert (code, out["count"]) == (0, "1")
        assert sent == [f"☀ 09:41 · in window: {PEW} (syncing)"]
        assert cert.writes == [("begin", "bot", True, DAY), ("morning_count", DAY, 1)]

    def test_SYNC_BOT_02_the_switch_ends_a_bot_cycle_silently(self, capsys):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        code, sent, out = _cli_select(cert, now=BOT_MORNING, cron=None, by_bot=True, switch="off")
        assert (code, sent, out["count"]) == (0, [], "0")
        assert cert.writes == []
        assert capsys.readouterr().out.strip() == "RESULTS_SYNC=off: no scheduled cycle runs"

    def test_SYNC_BOT_03_outside_the_cycles_hours_a_bot_dispatch_runs_no_cycle(self, capsys):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        late = dt.datetime(2026, 11, 14, 21, 5, tzinfo=UTC)
        code, sent, out = _cli_select(cert, now=late, cron=None, by_bot=True)
        assert (code, sent, out["count"], out["events"]) == (0, [], "0", "[]")
        assert cert.writes == []
        assert capsys.readouterr().out.strip() == (
            "no cycle is due at 21:05 UTC: the cycles run in the UTC hours 08 to 20"
        )

    def test_SYNC_BOT_03_a_bot_cycle_takes_no_event_code(self, capsys):
        with pytest.raises(SystemExit):
            rs.main(["select", "--scheduled", "--code", PEW])
        assert "a scheduled cycle takes no event code" in capsys.readouterr().err


class TestOneCycleAtATime:
    """G47 A: GitHub's two cron lines stay as a backstop, so a scheduled cycle
    may start twice for one hour; the second ends at its select."""

    def test_SYNC_DEDUP_01_within_20_minutes_of_the_last_a_scheduled_cycle_ends(self, capsys):
        cert = _Sql(
            [_event(code=PEW, url_event="https://e/1")], begun={"begun": False, "minutes": 7}
        )
        code, sent, out = _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING)
        assert (code, sent, out["count"], out["events"]) == (0, [], "0", "[]")
        assert cert.writes == [("begin", "cron", True, DAY)]
        assert capsys.readouterr().out.strip() == (
            "a scheduled cycle began 7 minute(s) ago: this one ends here"
        )

    def test_SYNC_DEDUP_02_the_days_morning_line_is_sent_once(self):
        """GitHub's morning run arriving hours after the bot's morning cycle
        still syncs, and sends no second ☀ line."""
        cert = _Sql(
            [_event(code=PEW, url_event="https://e/1")],
            begun={"begun": True, "morning_line": False},
        )
        late = dt.datetime(2026, 11, 14, 11, 19, tzinfo=UTC)
        code, sent, out = _cli_select(cert, now=late, cron=rs.MORNING)
        assert (code, sent, out["count"]) == (0, [], "1")
        # Not the day's first morning cycle: FR-186 wrote no count for it. ADR-124
        # (D7 A) replaces that rule: each scheduled cycle that began writes it.
        assert cert.writes == [("begin", "cron", True, DAY), ("morning_count", DAY, 1)]

    def test_SYNC_DEDUP_03_a_manual_run_or_a_dry_run_records_no_start(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")])
        _cli_select(cert, cron=None)
        _cli_select(cert, cron=None, code=PEW)
        _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING, dry_run=True)
        _cli_select(cert, now=BOT_HOURLY, cron=None, by_bot=True, dry_run=True)
        assert cert.writes == []

    def test_SYNC_DEDUP_04_the_start_is_recorded_on_cert_by_one_function(self):
        transport = MagicMock()
        transport.fetch_json.return_value = {"begun": True, "morning_line": True}
        got = rs.SyncSql(transport).begin("bot", True, DAY)
        assert got == {"begun": True, "morning_line": True}
        (sql,), _ = transport.fetch_json.call_args
        assert (
            "fn_results_sync_begin(p->>'trigger', (p->>'morning')::boolean, (p->>'day')::date)"
            in sql
        )
        assert '{"trigger": "bot", "morning": true, "day": "2026-11-14"}' in sql


class TestCompareCli:
    def _run(self, read, latest=None, prod_fp=None):
        out = _Out()
        cert = _Sql(latest={PPW: latest} if latest else None)
        prod = _Sql(fingerprints={PPW: prod_fp})
        code = rs.run_compare(PPW, read=read, cert=cert, prod=prod, output=out)
        return code, out.values, cert

    def test_SYNC_CYCLE_01_an_unchanged_event_outputs_nothing_to_do(self):
        read = _read([_rec()])
        code, out, cert = self._run(lambda: read, _run_of(read), "a" * 64)
        assert code == 0 and cert.writes == []
        assert (out["changed"], out["promote_only"], out["previous_run"]) == (
            "false",
            "false",
            "14",
        )
        assert json.loads(out["new"]) == []

    def test_SYNC_CYCLE_02_prod_behind_outputs_promote_only(self):
        read = _read([_rec()])
        _, out, _ = self._run(lambda: read, _run_of(read), "b" * 64)
        assert (out["changed"], out["promote_only"]) == ("false", "true")

    def test_SYNC_CYCLE_03_a_change_outputs_the_new_rounds(self):
        _, out, _ = self._run(lambda: _read([_rec()]), None, None)
        assert (out["changed"], out["previous_run"]) == ("true", "")
        assert json.loads(out["new"]) == [["Men's Epee V2", 3]]

    def test_SYNC_CYCLE_05_a_read_that_fails_outputs_its_kind_only(self):
        from python.scrapers.ftl_auth import FtlAuthError

        def refused():
            raise FtlAuthError("the FTL session was refused")

        def leaking():
            raise ValueError("row 7: KOWALSKA Anna 1979 could not be parsed")

        code, out, _ = self._run(refused)
        assert (code, out["error"]) == (1, "FtlAuthError: the FTL session was refused")
        code, out, _ = self._run(leaking)
        assert (code, out["error"]) == (1, "ValueError")

    def test_SYNC_CYCLE_08_the_compare_reads_as_the_ingest_reads(self, monkeypatch):
        """G35 A: the compare's read is the recorded ingest's own read, through
        the step's CERT connector and with none of promote's plan inputs
        (`sources`, `finality`, stored start lists). So it stores what that read
        stores, and only that: the first sighting of a bracket from an engine
        without a finished signal, which the 60-minute rule counts from, and a
        PZSz start list it captured. It writes no result."""
        from types import SimpleNamespace

        from python.pipeline import db_connector, ingest_cli

        link = "https://www.fencingtimelive.com/tournaments/eventSchedule/" + "a" * 32
        event = {"txt_code": PPW, "url_event": link}
        db = SimpleNamespace(find_event_by_code=lambda code: dict(event) if code == PPW else None)
        calls = []
        monkeypatch.setattr(db_connector, "create_db_connector", lambda: db)
        monkeypatch.setattr(
            ingest_cli, "read_event", lambda *a, **kw: calls.append((a, kw)) or "the read"
        )
        assert rs._read_for(PPW, 2027)() == "the read"
        [(args, kwargs)] = calls
        assert args == (event, PPW, 2027, link, None)
        assert kwargs == {"db": db}


class TestOutcomeCli:
    def _run(self, *, run=None, comparison=None, refresh=None, promote=None, error=None, **kw):
        sent: list[str] = []
        runs = {r["id"]: r for r in ([run] if run else [])}
        runs.setdefault(14, {"id": 14, "status": "FINISHED", "result_fingerprint": "a" * 64})
        cert = _Sql(runs=runs)
        prod = _Sql(fingerprints={PPW: "a" * 64})
        code = rs.run_outcome(
            PPW,
            cert=cert,
            prod=prod,
            moment=MOMENT,
            comparison=comparison if comparison is not None else CHANGED,
            run_id=run["id"] if run else None,
            error=error,
            refresh=refresh,
            promote=promote,
            run_url=RUN_URL_77,
            send=sent.append,
            **kw,
        )
        return code, sent, cert.writes

    def test_SYNC_CYCLE_01_a_quiet_cycle_is_recorded_and_says_nothing(self):
        code, sent, writes = self._run(comparison=rs.Comparison(False, False, 14, []))
        assert (code, sent, writes) == (0, [], [("cycle", PPW, "unchanged")])

    def test_SYNC_CYCLE_05_a_promoted_cycle_says_its_line(self):
        """G30 A: the count is the one the called promote handed back."""
        run = _new_run(
            gate={"passed": True, "findings": []},
            promote={"outcome": "applied", "fingerprint": "f" * 64},
        )
        _, sent, writes = self._run(run=run, promote={"result": "success", "writes": "41"})
        assert writes == [("cycle", PPW, "promoted")]
        assert sent[0].startswith(
            f"✅ {PPW} · cycle 14:13 · CERT run 15 · promoted to PROD (41 writes)"
        )

    def test_SYNC_PAUSE_01_a_failed_run_pauses_with_its_reason_and_run(self, capsys):
        run = _new_run(
            status="FAILED",
            error=f"ListingRefused: {REFUSAL}",
            listings={
                "refusal": {"listing": "Women's Foil V1", "kind": "identity", "message": REFUSAL}
            },
        )
        _, sent, writes = self._run(run=run)
        assert writes == [
            ("cycle", PPW, "failed"),
            (
                "pause",
                PPW,
                "identity, Women's Foil V1: a row fits no single roster fencer",
                RUN_URL_77,
            ),
        ]
        assert len(sent) == 1 and REFUSAL in sent[0]
        log = capsys.readouterr()
        assert "KOWALSKA" not in log.out + log.err and "1979" not in log.out + log.err

    def test_SYNC_PAUSE_02_a_refresh_stop_pauses(self):
        refresh = {"status": "stopped_unpaired", "counts": '{"unpaired": 1}'}
        writes = self._run(refresh=refresh)[2]
        assert writes[-1] == ("pause", PPW, "refresh: stopped_unpaired", RUN_URL_77)

    def test_SYNC_PAUSE_03_a_gate_block_and_a_promote_refusal_pause(self):
        blocked_run = _new_run(
            gate={"passed": False, "findings": [{"check": "c", "kind": "identity", "message": "m"}]}
        )
        assert self._run(run=blocked_run)[2][-1] == ("pause", PPW, "gate: 1 identity", RUN_URL_77)
        refused_run = _new_run(
            gate={"passed": True, "findings": []},
            promote={"outcome": "refused", "reason": "the source changed"},
        )
        writes = self._run(run=refused_run, promote={"result": "failure", "writes": ""})[2]
        assert writes[-1] == ("pause", PPW, "promote refused", RUN_URL_77)

    def test_SYNC_PZSZ_03_no_stored_start_list_pauses_with_the_store_command(self):
        error = "StoredStartListError: no start list of EPEE/F stored; store it with: python -m x"
        _, sent, writes = self._run(comparison=None, error=error)
        assert writes[-1] == ("pause", PPW, "read failed: StoredStartListError", RUN_URL_77)
        assert "store it with" in sent[0]

    def test_SYNC_CYCLE_05_a_dry_run_writes_and_sends_nothing(self):
        run = _new_run(status="FAILED", error="ApplyRefused: x")
        assert self._run(run=run, dry_run=True)[1:] == ([], [])

    def test_SYNC_CYCLE_09_a_dry_run_says_what_the_cycle_would_do(self, capsys):
        """G36 A: a dry run never refreshes, ingests or promotes, so it has no
        CERT run to judge. Its outcome says what the cycle would do, from the
        compare alone, and a failed read as a real cycle reports it, since the
        read is the same. It writes and sends nothing (SYNC.CYCLE.05)."""
        would = "would refresh CERT, ingest, and promote once the run finishes and its gate passes"
        two_new = rs.Comparison(True, False, 14, [("Men's Epee V2", 3), ("Women's Foil V1", 5)])
        cases = [
            (rs.Comparison(False, False, 14, []), None, "unchanged"),
            (rs.Comparison(False, True, 14, []), None, "would promote CERT run 14 to PROD"),
            (two_new, None, f"{would}: 2 new listing(s)"),
            (CHANGED, None, would),
            (
                None,
                "FtlAuthError: the FTL session was refused",
                "would fail and pause: read failed: FtlAuthError",
            ),
        ]
        for comparison, error, said in cases:
            sent: list[str] = []
            cert = _Sql(runs={14: {"id": 14, "status": "FINISHED", "result_fingerprint": "a" * 64}})
            code = rs.run_outcome(
                PPW,
                cert=cert,
                prod=_Sql(fingerprints={PPW: "a" * 64}),
                moment=MOMENT,
                comparison=comparison,
                run_id=None,
                error=error,
                refresh=None,
                promote=None,
                run_url=RUN_URL_77,
                send=sent.append,
                dry_run=True,
            )
            assert (code, sent, cert.writes) == (0, [], [])
            assert capsys.readouterr().out.strip() == f"(dry run) {PPW}: {said}"


def test_SYNC_CYCLE_05_the_public_error_of_a_failure_that_opened_no_run():
    from python.pipeline.promotion.cert_apply import GateUnavailable
    from python.scrapers.ftl_auth import FtlAuthError

    assert rs.public_error(FtlAuthError("refused\nagain")) == "FtlAuthError: refused again"
    assert rs.public_error(GateUnavailable("token")) == "GateUnavailable: token"
    assert rs.public_error(KeyError("KOWALSKA Anna")) == "KeyError"


# --------------------------------------------------------------------------
# SYNC.FTL — FencingTimeLive is read rarely (ADR-120 §3)
#
# An event whose every source is an FTL schedule is taken only in the cycles
# of the UTC hours 08, 12, 16 and 20, and its compare reads the schedule alone
# (1 request) and compares its hash with the latest finished CERT run's, as the
# daily close does. A PZSz event keeps its full compare (start lists, G35);
# every other engine compares as before. FTL's daily cap reached is a cycle of
# its own ("budget"), which pauses nothing.
# --------------------------------------------------------------------------

FTL_SCHEDULE = "https://www.fencingtimelive.com/tournaments/eventSchedule/" + "A" * 32
ENGARDE = "https://engarde-service.com/competition/x/y"


class TestFtlOnly:
    def test_SYNC_FTL_01_an_event_is_ftl_only_when_every_source_is_an_ftl_schedule(self):
        assert rs.ftl_only(PPW, {"url_event": FTL_SCHEDULE})
        assert rs.ftl_only(PPS, {"url_event": FTL_SCHEDULE})
        assert not rs.ftl_only(PPW, {"url_event": ENGARDE})
        assert not rs.ftl_only(PPW, {})
        assert rs.ftl_only(PEW, {"url_event": FTL_SCHEDULE, "url_event_2": FTL_SCHEDULE + "B"})
        assert not rs.ftl_only(PEW, {"url_event": FTL_SCHEDULE, "url_event_2": ENGARDE})
        assert not rs.ftl_only(PEW, {"id_evf_event": 85})


class TestFtlEveryCycle:
    """FR-186, Q6 A (4 Dec 2026): an FTL event follows the cycles of every
    other event. The four FTL hours of ADR-120 §3 are gone; the compare of one
    request (TestScheduleOnlyCompare) and the daily cap stay. ADR-124 (D2 A):
    the window of an FTL-only event starts on the day after its first day
    (DELAY.04), so the FTL event of these tests started on 13 Nov."""

    def _rows(self):
        return [
            _event(code=PPW, start="2026-11-13", url_event=FTL_SCHEDULE),
            _event(code=PEW, url_event=ENGARDE),
        ]

    def test_SYNC_SEL_06_an_ftl_event_is_taken_by_each_cycle_of_its_window(self):
        assert not hasattr(rs, "FTL_HOURS")
        assert not hasattr(rs.Selection(), "deferred")
        assert _select(self._rows()).events == [PEW, PPW]

    def test_SYNC_SEL_07_no_hour_of_a_cycle_holds_an_ftl_event_back(self, capsys):
        for hour in range(8, 21):
            now = dt.datetime(2026, 11, 14, hour, 41, tzinfo=UTC)
            assert (
                _cli_select(_Sql(self._rows()), now=now, cron=None, by_bot=True)[2]["count"] == "2"
            )
        assert "wait" not in capsys.readouterr().out

    def test_SYNC_SEL_08_a_manual_code_is_always_taken(self):
        got = _select(self._rows(), code=PPW, scheduled=False)
        assert got.events == [PPW]

    def test_SYNC_SEL_09_a_late_cron_cycle_and_a_manual_cycle_take_it_too(self):
        late = dt.datetime(2026, 11, 14, 13, 40, tzinfo=UTC)  # the 12:13 cycle, started late
        assert _cli_select(_Sql(self._rows()), now=late, cron="13 12 * * *")[2]["count"] == "2"
        assert _cli_select(_Sql(self._rows()))[2]["count"] == "2"  # due 13:13 UTC
        assert _cli_select(_Sql(self._rows()), cron=None)[2]["count"] == "2"  # manual


class TestEventDays:
    """FR-186 (plan results-sync-hourly-only-on-event-days, signed 4 Dec 2026,
    Q2 A and Q4 A): the day's first morning cycle writes on CERT the count of
    the events it takes. The bot reads it before each hourly dispatch
    (fn_results_sync_hourly_due, pgTAP SYNC.DAY.01-02, GAS.SYNC.05-06)."""

    def test_SYNC_DAY_03_the_first_morning_cycle_writes_its_count(self):
        cert = _Sql(
            [
                _event(code=PEW, url_event="https://e/1"),
                # Its second day: ADR-124 (D2 A) takes an FTL-only event from the
                # day after its first day; DELAY.07 counts the first day.
                _event(code=PPW, start="2026-11-13", url_event=FTL_SCHEDULE),
                _event(code=PPS),  # no link: not counted
            ]
        )
        _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING)
        assert cert.writes == [("begin", "cron", True, DAY), ("morning_count", DAY, 2)]
        # D7 A (ADR-124): each scheduled cycle writes its count (DELAY.18). No
        # other cycle writes one: a manual run, a manual code, a dry run, or a
        # morning cycle that ends at once.
        cert.writes.clear()
        _cli_select(cert, cron=None)
        _cli_select(cert, cron=None, code=PEW)
        _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING, dry_run=True)
        assert [w for w in cert.writes if w[0] == "morning_count"] == []
        ended = _Sql(
            [_event(code=PEW, url_event="https://e/1")], begun={"begun": False, "minutes": 3}
        )
        _cli_select(ended, now=LATE_MORNING, cron=rs.MORNING)
        assert ended.writes == [("begin", "cron", True, DAY)]

    def test_SYNC_DAY_03_a_paused_event_is_not_counted(self):
        cert = _Sql([_event(code=PEW, url_event="https://e/1")], pauses={PEW: PAUSED})
        _cli_select(cert, now=BOT_MORNING, cron=None, by_bot=True)
        assert cert.writes == [("begin", "bot", True, DAY), ("morning_count", DAY, 0)]

    def test_SYNC_DAY_03_the_count_is_written_on_cert_by_one_function(self):
        transport = MagicMock()
        transport.fetch_json.return_value = True
        rs.SyncSql(transport).morning_count(DAY, 2)
        (sql,), _ = transport.fetch_json.call_args
        assert "fn_results_sync_morning_count((p->>'day')::date, (p->>'count')::int)" in sql


def test_SYNC_CRON_01_the_workflow_keeps_one_cron_line_the_morning_line():
    """Q5 A: the hourly cron line is gone. GitHub started it hours late, at
    night. The bot starts the hourly cycles; the morning line is the backstop."""
    import yaml

    spec = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / ".github/workflows/results-sync.yml").read_text(
            encoding="utf-8"
        )
    )
    on = spec.get("on", spec.get(True))
    assert [s["cron"] for s in on["schedule"]] == [rs.MORNING] == ["13 8 * * *"]


def _ftl_run(run_id=14, fingerprint="a" * 64, sha="s" * 64, url: str | None = FTL_SCHEDULE):
    return {
        "id": run_id,
        "url_event": url,
        "listings": {"schedule": {"sha256": sha}, "rounds": []},
        "result_fingerprint": fingerprint,
    }


class TestScheduleOnlyCompare:
    def _run(self, latest, prod_fp="a" * 64, same=True):
        out = _Out()
        cert = _Sql(latest={PPW: latest} if latest else None)
        prod = _Sql(fingerprints={PPW: prod_fp})

        def read():
            raise AssertionError("an FTL-only compare reads the schedule alone")

        code = rs.run_compare(
            PPW,
            read=read,
            cert=cert,
            prod=prod,
            output=out,
            event=lambda: {"txt_code": PPW, "url_event": FTL_SCHEDULE},
            unchanged=lambda code, row, previous: same,
        )
        return code, out.values

    def test_SYNC_CYCLE_10_an_unchanged_schedule_is_nothing_to_do(self, capsys):
        code, out = self._run(_ftl_run())
        assert code == 0
        assert (out["changed"], out["promote_only"], out["previous_run"]) == (
            "false",
            "false",
            "14",
        )
        assert "nothing to do (FTL schedule only" in capsys.readouterr().out

    def test_SYNC_CYCLE_10_an_unchanged_schedule_with_prod_behind_promotes_only(self):
        _, out = self._run(_ftl_run(), prod_fp="b" * 64)
        assert (out["changed"], out["promote_only"]) == ("false", "true")

    def test_SYNC_CYCLE_11_a_changed_schedule_is_changed_without_reading_the_listings(self):
        _, out = self._run(_ftl_run(), same=False)
        assert (out["changed"], out["previous_run"], json.loads(out["new"])) == ("true", "14", [])

    def test_SYNC_CYCLE_12_no_finished_run_is_changed_without_reading(self):
        _, out = self._run(None)
        assert (out["changed"], out["previous_run"]) == ("true", "")

    def test_SYNC_CYCLE_12_a_pzsz_event_and_another_engine_read_in_full(self):
        for code, row in ((PPS, {"url_event": FTL_SCHEDULE}), (PPW, {"url_event": ENGARDE})):
            read = _read([_rec()])
            out = _Out()
            got = rs.run_compare(
                code,
                read=lambda read=read: read,
                cert=_Sql(),
                prod=_Sql(),
                output=out,
                event=lambda row=row: row,
                unchanged=lambda *a: pytest.fail("not schedule-only"),
            )
            assert got == 0 and json.loads(out.values["new"]) == [["Men's Epee V2", 3]]


class TestScheduleUnchanged:
    def test_SYNC_CYCLE_13_the_schedule_hash_decides_as_the_close_does(self):
        from python.pipeline.promotion.run_record import schedule_sha256

        kept = [{"uuid": "u1", "name": "Men's Epee V2", "finished": True}]
        sha = schedule_sha256(kept, [])
        row = {"txt_code": PPW, "url_event": FTL_SCHEDULE}

        def read(_url):
            return list(kept), []

        assert rs.schedule_unchanged(PPW, row, _ftl_run(sha=sha), read_ftl=read)
        assert not rs.schedule_unchanged(PPW, row, _ftl_run(sha="x" * 64), read_ftl=read)

    def test_SYNC_CYCLE_13_a_link_changed_since_the_run_is_a_change_without_a_read(self):
        row = {"txt_code": PPW, "url_event": FTL_SCHEDULE + "B"}

        def read(_url):
            raise AssertionError("no read")

        assert not rs.schedule_unchanged(PPW, row, _ftl_run(), read_ftl=read)

    def test_SYNC_CYCLE_13_an_international_event_reads_its_sources_schedules(self):
        from python.pipeline.promotion.run_record import schedule_sha256

        kept = [{"uuid": "u1", "name": "Men's Epee Cat 2", "finished": True}]
        run = _ftl_run(sha=schedule_sha256(kept, []), url=None)
        run["listings"]["sources"] = [{"slot": "url_event", "url": FTL_SCHEDULE}]
        row = {"txt_code": PEW, "url_event": FTL_SCHEDULE, "arr_weapons": ["EPEE"]}
        seen = []

        def read_sources(urls, *, event):
            seen.append((urls, event))
            return list(kept), []

        assert rs.schedule_unchanged(PEW, row, run, read_sources=read_sources)
        # Q14 A: the event's row also gives the weapons of the events on the same link.
        assert seen == [
            (
                [FTL_SCHEDULE],
                {"txt_code": PEW, "arr_weapons": ["EPEE"], "weapons_of_others": None},
            )
        ]
        moved = {**row, "url_event_2": FTL_SCHEDULE + "B"}
        assert not rs.schedule_unchanged(PEW, moved, run, read_sources=read_sources)
        assert len(seen) == 1

    def test_SYNC_CYCLE_13_the_run_query_carries_its_link(self):
        transport = MagicMock()
        transport.fetch_json.return_value = None
        rs.SyncSql(transport).latest_finished_run(PPW)
        (sql,), _ = transport.fetch_json.call_args
        assert "'url_event', url_event" in sql


class TestFtlOutcome:
    def _run(
        self,
        *,
        run=None,
        comparison: rs.Comparison | None = CHANGED,
        error=None,
        ftl=None,
        weapons=None,
        ends=None,
    ):
        sent: list[str] = []
        previous = {
            "id": 14,
            "status": "FINISHED",
            "result_fingerprint": "a" * 64,
            "listings": {
                "rounds": [{"name": "Men's Epee V2", "uuid": "u2", "sha256": "h2", "count": 3}]
            },
        }
        runs = {14: previous, **({run["id"]: run} if run else {})}
        cert = _Sql(runs=runs, ftl=ftl, weapons=weapons, ends=ends)
        rs.run_outcome(
            PPW,
            cert=cert,
            prod=_Sql(fingerprints={PPW: "a" * 64}),
            moment=MOMENT,
            comparison=comparison,
            run_id=run["id"] if run else None,
            error=error,
            refresh=None,
            promote={"result": "success", "writes": "12"} if run else None,
            run_url=RUN_URL_77,
            send=sent.append,
        )
        return sent, cert.writes

    def _promoted(self):
        return _new_run(
            rounds=[
                {"name": "Men's Epee V2", "uuid": "u2", "sha256": "h2", "count": 3},
                {"name": "Women's Foil V1", "uuid": "u5", "sha256": "h5", "count": 5},
            ],
            gate={"passed": True, "findings": []},
            promote={"outcome": "applied", "fingerprint": "f" * 64},
        )

    def test_SYNC_CYCLE_14_the_new_listings_come_from_the_runs_when_the_compare_had_none(self):
        sent, writes = self._run(run=self._promoted())
        assert writes == [("cycle", PPW, "promoted")]
        assert "new: Women's Foil V1 (5)" in sent[0]

    def test_SYNC_CYCLE_15_the_daily_cap_is_a_cycle_of_its_own_and_pauses_nothing(self):
        error = (
            "FtlBudgetSpent: FTL daily cap reached: 120/120 requests, 1/2 sign-ins today; "
            "nothing was sent (ADR-120: the next day reads it)"
        )
        sent, writes = self._run(comparison=None, error=error)
        assert writes == [("cycle", PPW, "budget")]
        assert sent[0].startswith(f"⏸ {PPW} · cycle 14:13 · FTL's daily cap is reached")
        assert "120/120 requests" in sent[0] and "PAUSED" not in sent[0]

    @pytest.mark.old_reader
    def test_SYNC_CYCLE_16_from_80_percent_a_sent_line_carries_the_days_count(self):
        """The count of the old reader (FTL_SOURCE=web_scrape, LOCAL only)."""
        sent, _ = self._run(run=self._promoted(), ftl={"used_requests": 97, "used_sign_ins": 1})
        assert sent[0].endswith("· FTL today: 97/120 requests, 1/2 sign-ins")
        quiet = self._run(run=self._promoted(), ftl={"used_requests": 95, "used_sign_ins": 0})[0]
        assert "FTL today" not in quiet[0]

    def test_SYNC_CYCLE_19_the_line_names_a_weapon_of_the_event_with_no_listing_read(self):
        """Plan ftl-results-api-reader rev 8, 03.7 (Q13 A): on the day after the end
        date the line names what the close leaves out, a weapon with no listing too."""
        run = self._promoted()
        for r in run["listings"]["rounds"]:
            r.update(weapon="EPEE" if "Epee" in r["name"] else "FOIL", status="committed")
        sent, _ = self._run(run=run, weapons={PPW: ["EPEE", "FOIL", "SABRE"]})
        assert "1 listing not final: the weapon SABRE (absent from the source)" in sent[0]
        # A run that read each weapon of the event names none. An event with no
        # weapons has all three (I105), so the event names its two weapons here.
        quiet, _ = self._run(run=run, weapons={PPW: ["EPEE", "FOIL"]})
        assert "not final" not in quiet[0]

    def _two_weapons_read(self):
        run = self._promoted()
        for r in run["listings"]["rounds"]:
            r.update(weapon="EPEE" if "Epee" in r["name"] else "FOIL", status="committed")
        return run

    def test_SYNC_CYCLE_20_a_cycle_that_ingested_sends_the_error_also_during_the_event(self):
        """Plan ftl-results-api-reader rev 11, 03.12 (Q21 B, the user, 29 Nov 2026:
        "send a Telegram error. let the admin look"). ADR-124 (decision 5, D4 A)
        replaces Q21 B for an engine with a delay: the cycle runs on 14 Nov, in the
        safe delay window of the FencingTimeLive run, so its message says that the
        event waits, after its own text. An engine with no delay keeps Q21 B
        (FINAL_WPN_13 below); the error after the window is DELAY.12."""
        sent, writes = self._run(
            run=self._two_weapons_read(),
            weapons={PPW: ["EPEE", "FOIL", "SABRE"]},
            ends={PPW: "2026-11-15"},
        )
        assert writes == [("cycle", PPW, "promoted")]
        assert "❌" not in sent[0]
        head, wait = sent[0].split("\n⏳ ", 1)
        assert head.startswith(f"✅ {PPW}")
        assert wait == (
            f"{PPW}: the source gives no listing of SABRE yet. FencingTimeLive gives a result "
            "up to 14 hours after the final, so the event waits for it to 2026-11-16 14:00 Warsaw."
        )

    def test_FINAL_WPN_13_a_cycle_of_an_event_with_no_ftl_link_sends_one_sentence(self):
        """Plan fixes-after-munich-trial (D6 A): the sentence about a person at the
        event is true for FencingTimeLive only. A run that read an Ophardt link
        sends one sentence."""
        run = self._two_weapons_read()
        run["listings"]["sources"] = [
            {
                "slot": "url_event",
                "url": "https://www.fencingworldwide.com/en/34654-2026/tournament/",
            }
        ]
        sent, _ = self._run(
            run=run, weapons={PPW: ["EPEE", "FOIL", "SABRE"]}, ends={PPW: "2026-11-15"}
        )
        _, error = sent[0].split("\n❌ ", 1)
        assert error == (
            f"{PPW}: the source gives no source bracket of SABRE, a weapon of the event.\n"
            "The event waits for it through 2026-11-16."
        )

    def test_OPH_ROW_05_a_cycle_that_ingested_sends_the_error_of_the_dropped_rows(self):
        """Plan fixes-after-munich-trial (D4 B): the ingest of the sync is quiet, so
        the cycle's line carries the one error of the rows that the reader dropped.
        The run record holds the counts. The error changes no verdict and no pause."""
        dropped = {"kind": "dropped rows", "detail": "1 row with a place and no athlete link"}
        run = self._promoted()
        run["listings"]["rounds"][1]["source_disagreements"] = [dropped]
        sent, writes = self._run(run=run)
        assert writes == [("cycle", PPW, "promoted")]
        head, error = sent[0].split("\n❌ ", 1)
        assert head.startswith(f"✅ {PPW}")
        assert error == (
            f"{PPW}: the reader dropped rows of the source. The run took each other row.\n"
            "Women's Foil V1: 1 row with a place and no athlete link"
        )
        # A cycle that only promotes ingested nothing: it sends no error.
        promote_only = rs.Comparison(changed=False, promote_only=True, previous_run=14, new=[])
        sent, _ = self._run(run=run, comparison=promote_only)
        assert "❌" not in sent[0]

    def test_FAGE_19_a_cycle_that_ingested_sends_the_error_of_a_fencer_with_no_birth_year(self):
        """ADR-129 R18, source 5 (the user's rule of 17 Dec 2026): the ingest of the
        sync is quiet, so the cycle's line carries the error of a new fencer whose
        birth year no data gives. The error has the name, the four facts, the
        bracket with its age categories and the link to its results. It changes no
        verdict and no pause."""
        made = {
            "id_fencer": 901,
            "txt_surname": "BEZDANYCH",
            "txt_first_name": "Irena",
            "birth_year": None,
            "birth_year_source": "none",
            "bracket_categories": ["V1", "V2"],
        }
        run = self._promoted()
        run["listings"]["rounds"][1]["url"] = "https://o/results/u5"
        run["listings"]["rounds"][1]["identity"] = {"created": [made]}
        sent, writes = self._run(run=run)
        assert writes == [("cycle", PPW, "promoted")]
        head, error = sent[0].split("\n❌ ", 1)
        assert head.startswith(f"✅ {PPW}")
        assert error.startswith(f"{PPW}: the birth year of BEZDANYCH Irena cannot be estimated")
        assert 'the bracket "Women\'s Foil V1" holds more than one age category (V1, V2)' in error
        assert "https://o/results/u5" in error
        # A fencer whose year has a source gives no error.
        made["birth_year"], made["birth_year_source"] = 1981, "age mark"
        sent, _ = self._run(run=run)
        assert "❌" not in sent[0]
        # A cycle that only promotes ingested nothing: it sends no error.
        made["birth_year"], made["birth_year_source"] = None, "none"
        promote_only = rs.Comparison(changed=False, promote_only=True, previous_run=14, new=[])
        sent, _ = self._run(run=run, comparison=promote_only)
        assert "❌" not in sent[0]

    def test_SYNC_CYCLE_21_a_cycle_that_only_promotes_and_a_run_that_read_each_weapon_send_none(
        self,
    ):
        promote_only = rs.Comparison(changed=False, promote_only=True, previous_run=14, new=[])
        sent, _ = self._run(
            run=self._two_weapons_read(),
            comparison=promote_only,
            weapons={PPW: ["EPEE", "FOIL", "SABRE"]},
            ends={PPW: "2026-11-15"},
        )
        assert "❌" not in sent[0]
        sent, _ = self._run(
            run=self._two_weapons_read(),
            weapons={PPW: ["EPEE", "FOIL"]},
            ends={PPW: "2026-11-15"},
        )
        assert "❌" not in sent[0]

    def test_SYNC_CYCLE_22_the_line_names_the_weapon_the_old_code_and_the_new_code(self):
        """Plan ftl-results-api-reader rev 11, 03.13 (Q22 A): in the results sync the
        ingest is quiet, and the cycle's line is the one message. A run that gave the
        event a weapon and a new code keeps the change (jsonb_listings.event_weapons),
        and the line gives the text that a manual CERT ingest sends. It changes no
        verdict and no pause."""
        from python.pipeline.promotion import cert_apply

        run = self._promoted()
        change = {
            "old_code": "PEW3ef-2026-2027",
            "new_code": "PEW3efs-2026-2027",
            "weapons": ["EPEE", "FOIL", "SABRE"],
            "added": ["SABRE"],
        }
        run["listings"]["event_weapons"] = change
        sent, writes = self._run(run=run)
        assert writes == [("cycle", PPW, "promoted")]
        head, said = sent[0].split("\n⚠ ", 1)
        assert head.startswith(f"✅ {PPW}")
        assert (
            said
            == cert_apply.change_text("CERT", change)
            == (
                "PEW3ef-2026-2027 on CERT: the results hold SABRE, a weapon that the event "
                "did not have. The event now has the weapons EPEE, FOIL, SABRE and the code "
                "PEW3efs-2026-2027."
            )
        )
        # A run that changed nothing adds no line.
        assert "⚠" not in self._run(run=self._promoted())[0][0]

    def test_SYNC_CYCLE_17_the_daily_cap_of_the_api_is_a_cycle_of_its_own(self):
        """Plan ftl-results-api-reader rev 8, step 12: the FTL_API reader has its
        own cap (Q5 A); a run at the cap is the cycle "budget", as for the old reader."""
        error = (
            "FtlApiBudgetSpent: the daily cap of the FTL_API reader is reached: "
            "1200/1200 requests today; Get Tournament Events was not sent "
            "(ADR-120: the next day reads it)"
        )
        sent, writes = self._run(comparison=None, error=error)
        assert writes == [("cycle", PPW, "budget")]
        assert sent[0].startswith(f"⏸ {PPW} · cycle 14:13 · FTL's daily cap is reached")
        assert "1200/1200 requests" in sent[0] and "PAUSED" not in sent[0]

    def test_SYNC_CYCLE_18_with_the_api_a_sent_line_carries_the_count_of_the_api(self):
        """The reader in use is the FTL_API reader: the line gives its count and cap."""
        busy = {"used_requests": 0, "used_sign_ins": 0, "used_api_requests": 1000}
        sent, _ = self._run(run=self._promoted(), ftl=busy)
        assert sent[0].endswith("· FTL API today: 1000/1200 requests")
        calm = {"used_requests": 119, "used_sign_ins": 2, "used_api_requests": 950}
        quiet = self._run(run=self._promoted(), ftl=calm)[0]
        assert "FTL" not in quiet[0].split("·")[-1]


# --------------------------------------------------------------------------
# DELAY.04-07, DELAY.12-13, DELAY.17-20, DELAY.22 — the results sync reads an
# engine with a delay after the delay (ADR-124; plan
# doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html rev 5,
# signed by the user in chat on 6 Dec 2026, D1 A to D11 A). FencingTimeLive
# gives a final bracket about 13 hours after its final; the safe delay window
# is 14 hours (D1 A).
# --------------------------------------------------------------------------

FOURFENCE = "https://www.4fence.it/FIS/Risultati/2026-11-14-07_Napoli/index.php"
OPHARDT = "https://fencingworldwide.com/en/12345-2026/tournament/"
DARTAGNAN = "https://dartagnan.live/2026/salzburg/en/index.html"
ENGARDE_EVENT = "https://engarde-service.com/tournament/evf/madrid2026"
ONE_PAGE = "https://example.org/results/one-bracket.html"
DELAY_CAUSE = "FencingTimeLive gives a result up to 14 hours after the final."
LOCAL_FILE = "local file of the listing (ADR-122)"


def _days_taken(code, row):
    return [
        d for d in range(12, 19) if rs.in_window(row, dt.date(2026, 11, d), rs.delay_of(code, row))
    ]


class TestDelayDays:
    def test_DELAY_04_the_sync_takes_an_ftl_only_event_from_the_day_after_its_first_day(self):
        one_day = _event(code=PPW, start="2026-11-14", end="2026-11-14", url_event=FTL_SCHEDULE)
        two_days = _event(code=PPS, start="2026-11-14", end="2026-11-15", url_event=FTL_SCHEDULE)
        evf = _event(code=PEW, url_event=FTL_SCHEDULE, url_event_2=FTL_SCHEDULE + "B")
        assert rs.delay_of(PPW, one_day) == 14
        assert _days_taken(PPW, one_day) == [15]
        assert _days_taken(PPS, two_days) == [15, 16]
        assert _days_taken(PEW, evf) == [15, 16]

    def test_DELAY_05_a_second_engine_or_any_other_engine_keeps_the_days_of_today(self):
        mixed = _event(code=PEW, url_event=FTL_SCHEDULE, url_event_2=ENGARDE)
        assert rs.delay_of(PEW, mixed) == 0
        assert _days_taken(PEW, mixed) == [14, 15, 16]
        for links in (
            {"url_event": ENGARDE_EVENT},
            {"url_event": FOURFENCE},
            {"url_event": OPHARDT},
            {"url_event": DARTAGNAN},
            {"id_evf_event": 85},
            {"url_event": ONE_PAGE},
        ):
            row = {**_event(code=PEW), **links}
            assert rs.delay_of(PEW, row) == 0, links
            assert _days_taken(PEW, row) == [14, 15, 16], links
        # An event with no link has no delay: the select names it "no results link".
        assert rs.delay_of(PPW, _event(code=PPW)) == 0

    def test_DELAY_06_the_select_of_a_first_day_waits_for_the_delay_and_a_manual_code_takes_it(
        self,
    ):
        rows = [_event(code=PPW, url_event=FTL_SCHEDULE), _event(code=PEW, url_event=ENGARDE)]
        got = _select(rows)
        assert got.events == [PEW]
        assert got.delayed == [{"code": PPW, "engine": "FencingTimeLive", "hours": 14}]
        assert _select(rows, day=DAY + dt.timedelta(days=1)).events == [PEW, PPW]
        manual = _select(rows, code=PPW, scheduled=False)
        assert (manual.events, manual.refused) == ([PPW], None)

    def test_DELAY_07_the_morning_line_names_the_event_and_the_cause_and_the_count_omits_it(
        self,
    ):
        cert = _Sql([_event(code=PPW, url_event=FTL_SCHEDULE), _event(code=PEW, url_event=ENGARDE)])
        code, sent, out = _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING)
        assert (code, out["count"]) == (0, "1")
        assert sent == [
            f"☀ 09:13 · in window: {PEW} (syncing) · {PPW} (from tomorrow: {DELAY_CAUSE})"
        ]
        assert ("morning_count", DAY, 1) in cert.writes


class TestDelayCount:
    def test_DELAY_18_each_scheduled_cycle_writes_the_count_of_the_events_it_takes(self):
        """D7 A: FR-186 wrote the count of the morning cycle only, so the bot started
        each hourly cycle to 20 UTC on a day with an event, also after the last
        event was COMPLETED (I9)."""
        done = _Sql([_event(code=PPW, status="COMPLETED", url_event=FTL_SCHEDULE)])
        _cli_select(done)  # an hourly cron cycle
        _cli_select(done, now=BOT_HOURLY, cron=None, by_bot=True)
        assert [w for w in done.writes if w[0] == "morning_count"] == [
            ("morning_count", DAY, 0),
            ("morning_count", DAY, 0),
        ]
        busy = _Sql([_event(code=PEW, url_event="https://e/1")])
        _cli_select(busy, now=BOT_HOURLY, cron=None, by_bot=True)
        assert busy.writes == [("begin", "bot", False, DAY), ("morning_count", DAY, 1)]
        # A manual run, a manual code and a dry run write no count.
        manual = _Sql([_event(code=PEW, url_event="https://e/1")])
        _cli_select(manual, cron=None)
        _cli_select(manual, cron=None, code=PEW)
        _cli_select(manual, dry_run=True)
        assert [w for w in manual.writes if w[0] == "morning_count"] == []


def _no_result_rows():
    """PLANNED events with a link: their end dates 1, 2, 7 and 8 days before DAY."""
    return [
        _event(
            code="PPW5-2026-2027", start="2026-11-13", end="2026-11-13", url_event="https://f/5"
        ),
        _event(
            code="PPW6-2026-2027", start="2026-11-12", end="2026-11-12", url_event="https://f/6"
        ),
        _event(
            code="PPW7-2026-2027", start="2026-11-07", end="2026-11-07", url_event="https://f/7"
        ),
        _event(
            code="PPW8-2026-2027", start="2026-11-06", end="2026-11-06", url_event="https://f/8"
        ),
        _event(
            code="PPW9-2026-2027",
            start="2026-11-10",
            end="2026-11-10",
            status="IN_PROGRESS",
            url_event="https://f/9",
        ),
        _event(code="PPW10-2026-2027", start="2026-11-10", end="2026-11-10"),  # no link
    ]


class TestNoResult:
    def test_DELAY_19_the_select_lists_an_event_with_a_link_and_no_result_for_7_days(self):
        """D8 A (I3): an event with a link, the status PLANNED and an end date 2 to
        7 days before the day. An event with a result is IN_PROGRESS or COMPLETED."""
        got = _select(_no_result_rows())
        assert got.no_result == [
            {"code": "PPW6-2026-2027", "dt_end": "2026-11-12"},
            {"code": "PPW7-2026-2027", "dt_end": "2026-11-07"},
        ]
        assert got.events == ["PPW5-2026-2027"]  # the day after its end: in window

    def test_DELAY_20_the_morning_line_names_each_event_with_its_end_date_on_each_day(self):
        cert = _Sql([r for r in _no_result_rows() if r["txt_code"] != "PPW5-2026-2027"])
        code, sent, _ = _cli_select(cert, now=LATE_MORNING, cron=rs.MORNING)
        assert code == 0
        assert sent == [
            "☀ 09:13 · nothing in window · no result after the end date: "
            "PPW6-2026-2027 (ended 2026-11-12) · PPW7-2026-2027 (ended 2026-11-07)"
        ]


DAY_AFTER = "2026-11-15"  # the end date of the events of these cycles is 15 Nov
IN_WINDOW = dt.datetime(2026, 11, 16, 12, 13, tzinfo=UTC)  # 13:13 Warsaw, the day after
AFTER_WINDOW = dt.datetime(2026, 11, 16, 13, 13, tzinfo=UTC)  # 14:13 Warsaw
LATER = dt.datetime(2026, 11, 16, 14, 13, tzinfo=UTC)  # 15:13 Warsaw
SABRE_ERROR = (
    f"{PPW}: the source gives no listing of SABRE, a weapon of the event. "
    "A person at the event possibly did not mark its tournaments finished.\n"
    "The event waits for it through 2026-11-16."
)
SABRE_WAIT = (
    f"{PPW}: the source gives no listing of SABRE yet. FencingTimeLive gives a result "
    "up to 14 hours after the final, so the event waits for it to 2026-11-16 14:00 Warsaw."
)


def _two_weapons_run(**kw):
    return _new_run(
        rounds=[
            {
                "name": "Men's Epee V2",
                "uuid": "u2",
                "sha256": "h2",
                "count": 3,
                "weapon": "EPEE",
                "status": "committed",
            },
            {
                "name": "Women's Foil V1",
                "uuid": "u5",
                "sha256": "h5",
                "count": 5,
                "weapon": "FOIL",
                "status": "committed",
            },
        ],
        gate={"passed": True, "findings": []},
        promote={"outcome": "applied", "fingerprint": "f" * 64},
        **kw,
    )


def _outcome(*, moment, run=None, comparison=CHANGED, last_cycle=None, previous=None):
    """One outcome of PPW, an event with the weapons EPEE, FOIL and SABRE that ends
    on 15 Nov, read from FencingTimeLive."""
    sent: list[str] = []
    runs = {14: previous or {"id": 14, "status": "FINISHED", "result_fingerprint": "a" * 64}}
    if run:
        runs[run["id"]] = run
    cert = _Sql(
        runs=runs,
        weapons={PPW: ["EPEE", "FOIL", "SABRE"]},
        ends={PPW: DAY_AFTER},
        last_cycles={PPW: last_cycle} if last_cycle else None,
    )
    rs.run_outcome(
        PPW,
        cert=cert,
        prod=_Sql(fingerprints={PPW: "a" * 64}),
        moment=moment,
        comparison=comparison,
        run_id=run["id"] if run else None,
        error=None,
        refresh=None,
        promote={"result": "success", "writes": "12"} if run else None,
        run_url=RUN_URL_77,
        send=sent.append,
    )
    return sent, cert.writes


class TestDelayCycle:
    def test_DELAY_12_a_cycle_in_the_window_says_that_the_event_waits_and_sends_no_error(self):
        sent, writes = _outcome(moment=IN_WINDOW, run=_two_weapons_run())
        assert writes == [("cycle", PPW, "promoted")]
        assert "❌" not in sent[0]
        assert sent[0].endswith(f"\n⏳ {SABRE_WAIT}")
        sent, _ = _outcome(moment=AFTER_WINDOW, run=_two_weapons_run())
        assert sent[0].endswith(f"\n❌ {SABRE_ERROR}")

    def test_DELAY_13_the_first_cycle_after_the_window_sends_the_error_one_time(self):
        """The compare is unchanged: the run of the morning holds EPEE and FOIL.
        The time of the last cycle of the event decides "first"."""
        unchanged = rs.Comparison(False, False, 14, [])
        previous = {**_two_weapons_run(run_id=14), "result_fingerprint": "a" * 64}
        before = {"at": "2026-11-16T12:20:00+00:00", "verdict": "unchanged"}
        sent, writes = _outcome(
            moment=AFTER_WINDOW, comparison=unchanged, last_cycle=before, previous=previous
        )
        assert writes == [("cycle", PPW, "unchanged")]
        assert len(sent) == 1 and sent[0].endswith(f"\n{SABRE_ERROR}")
        assert sent[0].startswith(f"❌ {PPW} · cycle 14:13 · CERT run 14, unchanged")
        after = {"at": "2026-11-16T13:20:00+00:00", "verdict": "unchanged"}
        sent, _ = _outcome(moment=LATER, comparison=unchanged, last_cycle=after, previous=previous)
        assert sent == []
        # In the window an unchanged cycle says nothing, as today.
        sent, _ = _outcome(moment=IN_WINDOW, comparison=unchanged, previous=previous)
        assert sent == []

    def test_DELAY_17_a_cycle_with_nothing_final_names_the_delay(self):
        nothing = _new_run(listings={"rounds": []})
        sent, writes = _outcome(moment=IN_WINDOW, run=nothing)
        assert writes == [("cycle", PPW, "nothing_final")]
        assert f"\n   {DELAY_CAUSE}" in sent[0]
        assert LOCAL_FILE not in sent[0]
        # An international run that read FencingTimeLive: the local file too.
        line = rs.cycle_line(
            _cycle(
                code=PEW,
                comparison=CHANGED,
                run=_new_run(listings={"rounds": [], "sources": [{"url": FTL_SCHEDULE}]}),
            )
        )
        assert line is not None and DELAY_CAUSE in line and LOCAL_FILE in line
        # A run of an engine with no delay: no cause.
        other = rs.cycle_line(
            _cycle(
                code=PEW,
                comparison=CHANGED,
                run=_new_run(listings={"rounds": [], "sources": [{"url": OPHARDT}]}),
            )
        )
        assert other is not None and "hours after the final" not in other

    def test_DELAY_22_the_first_refusal_for_a_changed_source_does_not_pause(self):
        """D11 A: promote reads the source a second time. A tournament that came
        between the two reads makes it refuse; the next cycle reads the event again."""
        refused = _new_run(
            gate={"passed": True, "findings": []},
            promote={
                "outcome": "refused",
                "kind": "source_changed",
                "reason": f"The source of {PPW} changed since the CERT run: re-ingest CERT "
                "and promote again.",
            },
        )
        sent, writes = _outcome(moment=IN_WINDOW, run=refused)
        assert writes == [("cycle", PPW, "source_changed")]
        assert "PAUSED" not in sent[0]
        assert "the next cycle reads the event again" in sent[0]
        # The same refusal in the next cycle pauses the event.
        last = {"at": "2026-11-16T11:20:00+00:00", "verdict": "source_changed"}
        sent, writes = _outcome(moment=IN_WINDOW, run=refused, last_cycle=last)
        assert ("cycle", PPW, "refused") in writes
        assert ("pause", PPW, "promote refused", RUN_URL_77) in writes
        assert f"PAUSED. Fix it, then send: sync {PPW}" in sent[0]
