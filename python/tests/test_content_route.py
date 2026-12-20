"""The routes decide with the content validation (ADR-130 §1 to §8).

INTL.CV.*  the international route: python/pipeline/international_sources.py
DOM.CV.*   the domestic route: python/pipeline/ingest_cli.py (_read_domestic)
RUN.CV.*   a finding stops the run before a write, and the run record keeps the report

The event is the test event of 35 entries (python/tests/content_event.py). No
test sends a request, and each name of a fencer is invented.
"""

from __future__ import annotations

import datetime as dt
from unittest.mock import patch

import pytest

from python.pipeline import content_validation as cv
from python.tests import content_event as ev
from python.tests.test_ftl_api_reader import Api, _reader

OVER = dt.date(2026, 12, 20)
EVENT = {
    "txt_code": "PEW9efs-2026-2027",
    "arr_weapons": ["EPEE", "FOIL", "SABRE"],
    "dt_start": "2026-12-12",
    "dt_end": "2026-12-13",
}


def _read(api: Api, event: dict | None = None, *, today: dt.date = OVER, reports=None):
    from python.pipeline import international_sources as src
    from python.pipeline.promotion import lifecycle
    from python.scrapers import ftl_source

    with (
        patch.object(ftl_source, "open_reader", return_value=_reader(api)),
        patch.object(lifecycle, "warsaw_today", return_value=today),
    ):
        return src.read_brackets(event or EVENT, [ev.SCHEDULE], reports=reports)


def _reasons(skipped):
    return {s["name"]: s["reason"] for s in skipped}


# ---------------------------------------------------------------------------
# INTL.CV · the international route
# ---------------------------------------------------------------------------


def test_INTL_CV_01_the_route_keeps_each_entry_with_results_whatever_its_fields_say():
    """The event that showed the defect: the run kept 6 of 23 entries with
    results. With the content rule it keeps the 23."""
    api = Api(ev.bodies())
    reports: list = []
    recs, kept, skipped = _read(api, reports=reports)

    assert sorted(r["name"] for r in recs) == sorted(ev.names_of(ev.RES))
    assert len(recs) == 23 and len(kept) == 23 and len(skipped) == 12
    reasons = _reasons(skipped)
    for name in ev.names_of(ev.POOL):
        assert reasons[name].startswith("pool round"), name
    for name in ev.names_of(ev.DNF):
        assert reasons[name].startswith("no result"), name
    # C1: one request for the list, two for each entry, and no second read.
    assert len(api.requests) == 1 + 2 * 35
    assert len(reports) == 1 and reports[0].findings == []


def test_INTL_CV_02_an_entry_with_two_categories_in_its_name_is_one_tournament_of_the_youngest():
    recs, _kept, _skipped = _read(Api(ev.bodies()))
    by_name = {r["name"]: r for r in recs}
    two = by_name["V1-2 Women’s foil direct"]
    assert (two["weapon"], two["gender"], two["cats"], two["count"]) == ("FOIL", "F", ["V1"], 6)
    assert two["_base"].category_hint == "V1" and two["_base"].raw_pool_size == 6
    assert by_name["V3-4 Women's Sabre"]["cats"] == ["V3"]
    assert by_name["V3 Men’s épée direct"]["cats"] == ["V3"]
    assert by_name["V3 Men’s épée direct"]["count"] == 23


def test_INTL_CV_03_no_pool_round_and_no_dnf_entry_gives_a_listing():
    recs, _kept, _skipped = _read(Api(ev.bodies()))
    names = {r["name"] for r in recs}
    assert not names & set(ev.names_of(ev.POOL))
    assert not names & set(ev.names_of(ev.DNF))
    lone = next(r for r in recs if r["name"] == "V1 Women’s épée direct")
    assert lone["count"] == 9  # the fencer with DNF elsewhere has this one result


def test_INTL_CV_04_a_finding_does_not_stop_the_read_and_the_report_has_it():
    """The read gives the report. The run stops before the write (RUN.CV.01)."""
    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    reports: list = []
    recs, _kept, skipped = _read(Api(ev.bodies(only=names)), reports=reports)
    assert [f["check"] for f in reports[0].findings] == ["C3"]
    assert "V3-4 Men’s épée" not in {r["name"] for r in recs}
    assert "V3-4 Men’s épée" in _reasons(skipped)


def test_INTL_CV_05_while_the_event_holds_open_a_pool_round_with_no_proof_waits():
    from python.pipeline.promotion import lifecycle

    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    reports: list = []
    recs, kept, skipped = _read(
        Api(ev.bodies(only=names)), today=dt.date(2026, 12, 14), reports=reports
    )
    assert reports[0].findings == []
    reason = _reasons(skipped)["V3-4 Men’s épée"]
    assert lifecycle.is_not_final(reason)  # it holds the event open
    assert len(recs) == 22 and len(kept) == 22


def test_INTL_CV_06_the_administrator_answers_with_the_source_choices_of_the_event():
    """`json_source_overrides` of the event: skip a link, process a link."""
    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    link = ev.RESULTS + ev.uuid_by_name("V3-4 Men’s épée")

    reports: list = []
    recs, _k, _s = _read(
        Api(ev.bodies(only=names)),
        {**EVENT, "json_source_overrides": {"process": [link]}},
        reports=reports,
    )
    # "process" keeps it, and then the 7 fencers of V4 have two results: a finding.
    assert "V3-4 Men’s épée" in {r["name"] for r in recs}
    assert [f["check"] for f in reports[0].findings] == ["C5"]

    reports = []
    recs, _k, skipped = _read(
        Api(ev.bodies(only=names)),
        {**EVENT, "json_source_overrides": {"skip": [link]}},
        reports=reports,
    )
    assert reports[0].findings == []
    assert _reasons(skipped)["V3-4 Men’s épée"] == cv.ADMIN_SKIP
    assert len(recs) == 22


def test_INTL_CV_07_the_close_reads_the_event_as_the_ingest_read_it():
    from python.pipeline import international_sources as src
    from python.pipeline.promotion import lifecycle
    from python.pipeline.promotion.run_record import schedule_sha256
    from python.scrapers import ftl_source

    _recs, kept, skipped = _read(Api(ev.bodies()))
    api = Api(ev.bodies())
    with (
        patch.object(ftl_source, "open_reader", return_value=_reader(api)),
        patch.object(lifecycle, "warsaw_today", return_value=OVER),
    ):
        again_kept, again_skipped = src.read_schedule([ev.SCHEDULE], event=EVENT)
    assert schedule_sha256(again_kept, again_skipped) == schedule_sha256(kept, skipped)
    assert len(again_kept) == 23


def test_INTL_CV_08_an_entry_with_results_and_no_category_in_its_name_is_refused_as_before():
    """ADR-105 §5.3 stays: no age category comes from a birth year."""
    from python.pipeline.core.contract import SourceRefused

    def rename(name, entry, _rows):
        if name == "V3 Men’s foil direct":
            entry["name"] = "Men’s foil direct"

    with pytest.raises(SourceRefused) as e:
        _read(Api(ev.bodies(change=rename)))
    assert e.value.kind == "combined"


def test_INTL_CV_09_a_read_that_fails_stops_the_run():
    from python.scrapers.ftl_api import FtlApiError

    bodies = ev.bodies()
    del bodies[f"/v2/events/{ev.uuid_by_name('V3-4 Men’s épée')}/results"]
    with pytest.raises(FtlApiError):
        _read(Api(bodies))


def test_INTL_CV_10_a_name_skip_rule_is_a_hint_and_its_entry_is_read():
    """An entry that a skip rule of the name takes out ("Mixed") is read. Its
    fencers have no final place in a kept entry: a finding (C4)."""

    def rename(name, entry, _rows):
        if name == "V3 Men’s épée direct":
            entry["name"] = "Mixed épée direct"

    reports: list = []
    _recs, _kept, skipped = _read(Api(ev.bodies(change=rename)), reports=reports)
    assert "C4" in [f["check"] for f in reports[0].findings]
    assert (
        _reasons(skipped)["Mixed épée direct"] == "mixed-gender pool (not a per-gender tournament)"
    )


def test_INTL_CV_11_a_team_entry_is_not_read():
    def team(name, entry, _rows):
        if name == "V4 Women’s épée direct":
            entry["name"] = "Vet Team Women’s épée"

    api = Api(ev.bodies(change=team))
    _recs, _kept, skipped = _read(api)
    uuid = ev.uuid_by_name("V4 Women’s épée direct")
    assert f"/v2/events/{uuid}/results" not in api.paths
    assert _reasons(skipped)["Vet Team Women’s épée"] == "team event (not an individual result)"


# ---------------------------------------------------------------------------
# RUN.CV · the read of an event, the run record and the stop
# ---------------------------------------------------------------------------


class _Db:
    """The reads that `_read_international` makes on a connector."""

    def first_sightings(self, *_a, **_k):
        return {}

    def record_sightings(self, *_a, **_k):
        return None


def _read_event(api: Api, *, today: dt.date = OVER, event: dict | None = None):
    from python.pipeline import ingest_cli, international_sources
    from python.pipeline.promotion import lifecycle
    from python.scrapers import ftl_source

    row = {**(event or EVENT), "id_event": 1, "url_event": ev.SCHEDULE}
    with (
        patch.object(ftl_source, "open_reader", return_value=_reader(api)),
        patch.object(lifecycle, "warsaw_today", return_value=today),
        patch.object(international_sources, "sightings_for", return_value=None),
    ):
        return ingest_cli.read_event(row, row["txt_code"], 2027, ev.SCHEDULE, None, db=_Db())


def test_RUN_CV_01_the_read_of_an_event_carries_the_report():
    read = _read_event(Api(ev.bodies()))
    assert read.validation is not None and read.validation.findings == []
    assert read.validation.summary()["kept"] == 23
    assert len(read.listings) == 23


def test_RUN_CV_02_the_listing_log_keeps_the_report_and_a_finding_stops_before_the_commit():
    from python.pipeline import ingest_cli
    from python.pipeline.promotion.run_record import ListingLog

    names = {s[0] for s in ev.SPEC} - {"V3 Men’s épée direct"}
    read = _read_event(Api(ev.bodies(only=names)))
    log = ListingLog()
    committed: list = []
    with (
        patch.object(ingest_cli, "_commit_event", side_effect=lambda *a, **k: committed.append(1)),
        pytest.raises(cv.ContentFindings) as e,
    ):
        ingest_cli._ingest_event_rounds(
            {"id_event": 1, **EVENT},
            EVENT["txt_code"],
            2027,
            ev.SCHEDULE,
            None,
            db=_Db(),
            notifier=None,
            replace=False,
            send_telegram=False,
            md_target="local",
            run=log,
            read=read,
        )
    assert committed == []  # nothing is written
    assert e.value.kind == "content"
    assert "Zmyślon" not in str(e.value) and "Zmyślon" not in (e.value.public or "")
    record = log.listings()["content_validation"]
    assert [f["check"] for f in record["findings"]] == ["C3"]
    assert record["summary"]["entries"] == 34


def test_RUN_CV_03_a_run_with_no_finding_keeps_the_report_too():
    from python.pipeline.promotion.run_record import ListingLog

    read = _read_event(Api(ev.bodies()))
    log = ListingLog()
    log.add_read(read)
    record = log.listings()["content_validation"]
    assert record["summary"] == {
        "entries": 35,
        "kept": 23,
        "pool_rounds": 8,
        "no_place": 4,
        "waiting": 0,
        "findings": 0,
        "warnings": 72,
    }


def test_RUN_CV_04_the_report_does_not_change_the_hash_of_the_source():
    """`source_differences` of the promote compares the hashes of the schedule
    and of each listing. The report is not a part of them."""
    from python.pipeline.promotion.replay import source_differences
    from python.pipeline.promotion.run_record import ListingLog

    one, two = ListingLog(), ListingLog()
    one.add_read(_read_event(Api(ev.bodies())))
    two.add_read(_read_event(Api(ev.bodies())))
    changed = two.listings()
    changed["content_validation"]["warnings"] = []
    assert source_differences(one.listings(), changed) == []


# ---------------------------------------------------------------------------
# DOM.CV · the domestic route
# ---------------------------------------------------------------------------

D = "DDDDDDDD0123456789ABCDEF01234567"
DOM_SCHEDULE = f"https://www.fencingtimelive.com/tournaments/eventSchedule/{D}"
MEN = [f"Wymyślony{c}" for c in "abcdefghij"]
WOMEN = [f"Zmyślona{c}" for c in "abcdef"]


def _dom_bodies(*, pool_gender="Mens", men_gender="Mixed"):
    """An SPWS event: one pool round of all fencers of the weapon, and the
    direct elimination of each gender. The field gender is wrong on purpose:
    the pool round says "Mens" and the men's direct elimination says "Mixed"."""

    def people(names, first, mark):
        return [(f"{n} ({mark})", first) for n in names]

    def entry(uuid, name, gender, size):
        return {
            "event_id": uuid,
            "name": name,
            "age": "",
            "gender": gender,
            "weapon": "Epee",
            "date": "2026-11-21",
            "time": "09:00",
            "size": size,
            "started": True,
            "finished": True,
            "is_team": False,
        }

    def answers(uuid, who, places):
        return {
            f"/v2/events/{uuid}/fencers": [
                {
                    "competitor_id": f"{uuid[:2]}{i}",
                    "first_name": first,
                    "last_name": last,
                    "country": "POL",
                }
                for i, (last, first) in enumerate(who)
            ],
            f"/v2/events/{uuid}/results": [
                {"competitor_id": f"{uuid[:2]}{i}", "place": p, "excluded": False}
                for i, p in enumerate(places)
            ],
        }

    men = people(MEN, "Jan", 2)
    women = people(WOMEN, "Anna", 2)
    pool, m, w = "A1" * 16, "B2" * 16, "C3" * 16
    de = lambda n: ["1", "2", "3T", "3T", *(str(i) for i in range(5, n + 1))]  # noqa: E731
    return {
        f"/v2/tournaments/{D}/events": [
            entry(pool, "Szpada kat. 2", pool_gender, 16),
            entry(m, "Szpada Mężczyzn kat. 2", men_gender, 10),
            entry(w, "Szpada Kobiet kat. 2", "Womens", 6),
        ],
        **answers(pool, men + women, [str(i) for i in range(1, 17)]),
        **answers(m, men, de(10)),
        **answers(w, women, de(6)),
    }


def _read_domestic(api: Api, *, today: dt.date = OVER):
    from python.pipeline import ingest_cli
    from python.pipeline.promotion import lifecycle
    from python.scrapers import ftl_source

    event = {
        "id_event": 2,
        "txt_code": "PPW9-2026-2027",
        "dt_start": "2026-11-21",
        "dt_end": "2026-11-21",
        "url_event": DOM_SCHEDULE,
    }
    with (
        patch.object(ftl_source, "open_reader", return_value=_reader(api)),
        patch.object(lifecycle, "warsaw_today", return_value=today),
    ):
        return ingest_cli._read_domestic(event, "PPW9-2026-2027", 2027, DOM_SCHEDULE)


def test_DOM_CV_01_the_pool_round_of_an_spws_event_is_found_by_its_fencers():
    api = Api(_dom_bodies())
    read = _read_domestic(api)
    by_name = {d["name"]: d for d in read.decisions}
    assert by_name["Szpada kat. 2"]["status"] == "dropped"
    assert by_name["Szpada kat. 2"]["reason"].startswith("pool round")
    assert by_name["Szpada Mężczyzn kat. 2"]["status"] == "committed"  # its field says Mixed
    assert by_name["Szpada Kobiet kat. 2"]["status"] == "committed"
    assert read.validation.findings == []
    hints = [w["hint"] for w in read.validation.warnings if w["check"] == "C7"]
    assert hints.count("gender") == 2  # the two wrong fields are warnings
    assert len(api.requests) == 1 + 2 * 3


def test_DOM_CV_02_the_rule_of_the_field_gender_ended_on_the_domestic_route():
    """The fields agree with the old rule, and the content still decides: a
    direct elimination with the field Mixed is kept."""
    read = _read_domestic(Api(_dom_bodies(pool_gender="Mixed", men_gender="Mixed")))
    by_name = {d["name"]: d["status"] for d in read.decisions}
    assert by_name == {
        "Szpada kat. 2": "dropped",
        "Szpada Mężczyzn kat. 2": "committed",
        "Szpada Kobiet kat. 2": "committed",
    }


POOL_ALONE = "Szpada kobiet i mężczyzn"


def _only_the_pool_round():
    """Only the pool round is final, and its name has a pool sign (a word for
    both genders). ADR-130 §3, amendment of 20 Dec 2026: an SPWS entry alone in its
    weapon waits by the sign in its name, not by the count at place 3."""
    bodies = _dom_bodies()
    listed = bodies[f"/v2/tournaments/{D}/events"]
    bodies[f"/v2/tournaments/{D}/events"] = [{**listed[0], "name": POOL_ALONE}]
    return bodies


def test_DOM_CV_03_a_pool_round_with_no_direct_elimination_yet_waits():
    from python.pipeline.promotion import lifecycle

    bodies = _only_the_pool_round()
    read = _read_domestic(Api(bodies), today=dt.date(2026, 11, 22))
    assert read.listings == [] and read.validation.findings == []
    waits = [s for s in read.skipped if s["name"] == POOL_ALONE]
    assert len(waits) == 1 and lifecycle.is_not_final(waits[0]["reason"])
    assert read.kept == []


def test_DOM_CV_04_after_the_event_such_an_entry_is_a_finding():
    read = _read_domestic(Api(_only_the_pool_round()))
    assert [f["check"] for f in read.validation.findings] == ["C3"]


def test_DOM_CV_05_an_entry_alone_in_its_weapon_that_names_a_category_waits_too():
    """ADR-130 §3, amendment of 20 Dec 2026 (D9 A): the name „Szpada kat. 2”
    has no pool sign. The entry is alone in its weapon, so the source is not
    complete: it waits while the event is open, and the run writes nothing."""
    from python.pipeline.promotion import lifecycle

    bodies = _dom_bodies()
    bodies[f"/v2/tournaments/{D}/events"] = bodies[f"/v2/tournaments/{D}/events"][:1]
    read = _read_domestic(Api(bodies), today=dt.date(2026, 11, 22))
    assert read.listings == [] and read.kept == [] and read.validation.findings == []
    waits = [s for s in read.skipped if s["name"] == "Szpada kat. 2"]
    assert len(waits) == 1 and lifecycle.is_not_final(waits[0]["reason"])


def test_DOM_CV_05_after_the_event_such_an_entry_holds_results():
    bodies = _dom_bodies()
    bodies[f"/v2/tournaments/{D}/events"] = bodies[f"/v2/tournaments/{D}/events"][:1]
    read = _read_domestic(Api(bodies))
    assert read.validation.findings == []
    assert [d["status"] for d in read.decisions] == ["committed"]
