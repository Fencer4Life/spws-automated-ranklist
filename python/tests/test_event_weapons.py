"""WEAPON.EVENT — an international event is read for its own weapons (ADR-119 G52 A).

doc/plans/partial-ingest-promote-results-sync-2026-10-31.html, G52.

The event's weapons are `arr_weapons`, else its PEW code's letters (ADR-046; the rule
the Phase 5 runner keeps, INTL.WPN.01, decision F A of 2 Oct 2026). Jabłonna
2025 is two EVF events on one FTL schedule: PEW7es-2024-2025 (épée and sabre)
and PEW8f-2024-2025 (foil). The reader took every bracket the organiser
published, so a re-read of either would store the other's brackets, and a
bracket dated after the end date kept the event IN_PROGRESS. The reader now
keeps to the event's weapons: a bracket of another weapon is skipped, before it
is fetched, refused or asked whether it is final, with the reason
"not a weapon of this event"; it never holds the event open, and G42's
source-consistency report names it. A code without letters (MSW-2026-2027,
IMEW-2023-2024, the legacy PEW3-2024-2025) names no weapon, so every weapon is
the event's.

  WEAPON.EVENT.01  the event's weapons, by that one rule;
  WEAPON.EVENT.02  an FTL schedule: another weapon's brackets, finished or not,
                   categorised or not, are skipped and never fetched;
  WEAPON.EVENT.03  Engarde: another weapon's competition, running or done, is
                   skipped and never holds the event;
  WEAPON.EVENT.04  EVF's results: another weapon's brackets are skipped;
  WEAPON.EVENT.05  the daily close's re-read classifies as the ingest's read
                   (the schedule hash), given the event's row.

Plan ftl-results-api-reader rev 8, 03.9 (Q14 A, the user, 28 Nov 2026: the route
ingests each weapon of the source) replaces G52 A: a listing of a weapon that the
event does not have is skipped only when a second event holds one of the same
result links and names that weapon; then the listing belongs to that event. The
tests WEAPON.EVENT.02-05 model Jabłonna 2025, two events on one link, so each
names the second event's weapons (`weapons_of_others`).

  INTL.WEAPON.01   Engarde: a weapon that no second event names is read;
  INTL.WEAPON.02   EVF's results: the same;
  INTL.WEAPON.03   the event's own weapon is read, also when a second event
                   names it;
  INTL.WEAPON.04   the excluded weapons: the second events' weapons that the
                   event does not have (arr_weapons, else the code letters);
  INTL.WEAPON.05   the ingest asks its connector for the events on the same
                   link, and promote's plan asks PROD through the recorder;
  INTL.WEAPON.06   the daily close reads the events on the same link with the
                   event, and re-reads as the ingest read;
  INTL.WEAPON.07   the results sync reads them with the event's row.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from python.pipeline import international_sources as src
from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.promotion import lifecycle
from python.pipeline.promotion.run_record import schedule_sha256

SCHEDULE = (
    "https://www.fencingtimelive.com/tournaments/eventSchedule/D050FA69743A43B590473A6442DF7AF7"
)
ENGARDE = "https://engarde-service.com/tournament/hunfencing/2026_budapest"
ALL = {"EPEE", "FOIL", "SABRE"}


@pytest.mark.parametrize(
    ("event", "weapons"),
    [
        ({"txt_code": "PEW7es-2024-2025"}, {"EPEE", "SABRE"}),
        ({"txt_code": "PEW8f-2024-2025"}, {"FOIL"}),
        ({"txt_code": "PEW2efs-2026-2027"}, {"EPEE", "FOIL", "SABRE"}),
        ({"txt_code": "PEW3ef-2026-2027", "arr_weapons": None}, {"EPEE", "FOIL"}),
        ({"txt_code": "PEW3ef-2026-2027", "arr_weapons": ["EPEE"]}, {"EPEE"}),  # stored first
        ({"txt_code": "MSW-2026-2027"}, ALL),
        ({"txt_code": "IMEW-2023-2024"}, ALL),
        ({"txt_code": "PEW3-2024-2025"}, ALL),
        (None, ALL),
    ],
)
def test_WEAPON_EVENT_01_the_event_s_weapons_by_the_one_rule(event, weapons):
    """The rule the Phase 5 runner keeps (INTL.WPN.01): arr_weapons, else a PEW
    code's letters; none named, the three weapons (WEAPON.ALL, I105)."""
    assert src.weapons_of(event) == frozenset(weapons)


# --------------------------------------------------------------------------
# WEAPON.ALL.01-04 — an event with no weapons has all weapons (plan
# ftl-results-api-reader rev 11, I105). The user, 29 Nov 2026: "An event with
# no weapons means ALL WEAPONS. lets implement that". One reader gives the
# weapons of an event (source_identity.event_weapons), so each place follows.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "event",
    [
        {"txt_code": "MSW-2026-2027", "arr_weapons": None},
        {"txt_code": "IMEW-2026-2027", "arr_weapons": []},
        {"txt_code": "PEW3-2024-2025"},
        {},
    ],
)
def test_WEAPON_ALL_01_no_weapons_and_no_letters_give_the_three_weapons(event):
    from python.pipeline.source_identity import event_weapons

    assert event_weapons(event) == ALL


def test_WEAPON_ALL_02_the_rule_of_a_run_expects_the_three_weapons():
    """A run that read FOIL only, of an event with no weapons: EPEE and SABRE are
    absent from the source (03.12)."""
    from python.pipeline.promotion import lifecycle
    from python.pipeline.promotion.run_record import ListingLog

    log = ListingLog()
    log.add_schedule([{"uuid": "A" * 32, "name": "Mens Foil", "finished": True}], [])
    log.rounds.append(
        {"name": "Mens Foil", "uuid": "A" * 32, "weapon": "FOIL", "status": "committed"}
    )
    event = {"txt_code": "MSW-2026-2027", "dt_end": "2026-11-01", "arr_weapons": None}
    v = lifecycle.run_verdict(object(), event, log.listings(), date(2026, 11, 2))
    assert v is not None
    assert (
        "not final yet: the weapon EPEE (absent from the source), "
        "the weapon SABRE (absent from the source)"
    ) in v.reasons


def test_WEAPON_ALL_03_each_weapon_belongs_to_an_event_with_no_weapons():
    """Step 14 (Q14 A): an event with no weapons has each weapon, so no listing on
    its link is a second event's; a second event with no weapons names each one."""
    blank = {"txt_code": "MSW-2026-2027", "arr_weapons": None}
    foil = {"txt_code": "PEW8f-2024-2025", "arr_weapons": None}
    assert src.excluded_weapons(src.with_others(blank, [foil])) is None
    assert src.excluded_weapons(
        src.with_others({"txt_code": "PEW7es-2024-2025"}, [blank])
    ) == frozenset({"FOIL"})


def test_WEAPON_ALL_04_an_event_with_no_weapons_gets_no_new_weapon():
    """03.11: each weapon is already a weapon of the event, so the header stays."""
    from python.pipeline.source_identity import header_change

    read = [{"weapon": "SABRE"}, {"weapon": "FOIL"}]
    assert header_change({"id_event": 9, "txt_code": "MSW-2026-2027"}, read) is None


class _Resp:
    def __init__(self, text="", js=None):
        self.text = text
        self._js = js

    def raise_for_status(self):
        pass

    def json(self):
        return self._js


class _Client:
    def __init__(self, data):
        self.data = data
        self.got: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url):
        self.got.append(url)
        if "eventSchedule" in url:
            return _Resp(text="<schedule/>")
        if "/events/results/data/" not in url:
            # The listing's results page (G65 R2): every bracket here has a DE round.
            return _Resp(text='<a href="/tableaus/scores/X/Y">Table of 16</a>')
        return _Resp(js=self.data[url.rsplit("/", 1)[-1]])


def _rows(n):
    return [
        {
            "id": f"f{p}",
            "name": f"SURNAME{p} Jan",
            "place": str(3 if p == 4 else p),
            "country": "POL",
        }
        for p in range(1, n + 1)
    ]


# Jabłonna 2025's schedule, as PEW7es-2024-2025 (épée and sabre) reads it.
LISTED = [
    {"uuid": "E1", "name": "Vet-40 Men's Epee", "finished": True, "day": "2025-03-29"},
    {"uuid": "F1", "name": "Vet-40 Men's Foil", "finished": True, "day": "2025-03-30"},
    {"uuid": "S2", "name": "Vet-50 Women's Sabre", "finished": True, "day": "2025-03-29"},
    {
        "uuid": "F9",
        "name": "Women's Foil Category 1 and 2 Combined",
        "finished": True,
        "day": "2025-03-30",
    },
    {"uuid": "F3", "name": "Vet-60 Men's Foil", "finished": False, "day": "2025-03-30"},
    {"uuid": "E3", "name": "Vet-60 Men's Epee", "finished": False, "day": "2025-03-29"},
]
TEAMS = [{"uuid": "T1", "name": "Vet Team Men's Epee", "reason": "team event"}]


def _patched(client):
    return (
        patch("python.scrapers.ftl_auth.get_authed_ftl_client", return_value=client),
        patch("python.scrapers.ftl_auth.normalize_ftl_url", side_effect=lambda u: u),
        patch(
            "python.tools.scrape_ftl_event_urls.parse_event_schedule",
            return_value=([dict(x) for x in LISTED], [dict(x) for x in TEAMS]),
        ),
    )


# PEW8f-2024-2025 holds the same link and names foil (Jabłonna 2025).
JABLONNA_OTHERS = ["FOIL"]


# ADR-130 §2: a run reads the content of each final listing of the event.
DATA = {"E1": _rows(29), "S2": _rows(9), "F1": _rows(5), "F9": _rows(6)}


def _read_ftl(code="PEW7es-2024-2025", others=JABLONNA_OTHERS):
    client = _Client(dict(DATA))
    a, b, c = _patched(client)
    with a, b, c:
        event = {"txt_code": code, "weapons_of_others": others}
        return src.read_brackets(event, [SCHEDULE]), client


@pytest.mark.old_reader
def test_WEAPON_EVENT_02_another_weapons_ftl_brackets_are_skipped_unfetched():
    (recs, kept, skipped), client = _read_ftl()
    assert [(r["uuid"], r["weapon"]) for r in recs] == [("E1", "EPEE"), ("S2", "SABRE")]
    assert [k["uuid"] for k in kept] == ["E1", "S2"]
    assert [(s["uuid"], s["reason"]) for s in skipped[:-1]] == [
        ("T1", "team event"),
        ("F1", src.OTHER_WEAPON),
        ("F9", src.OTHER_WEAPON),  # uncategorised, but not this event's: no refusal
        ("F3", src.OTHER_WEAPON),  # not finished, but not this event's: holds nothing
    ]
    # This event's own unfinished bracket still holds it, as before.
    assert skipped[-1]["uuid"] == "E3" and lifecycle.is_not_final(skipped[-1]["reason"])
    assert not any(u.endswith(("F1", "F9", "F3")) for u in client.got)


@pytest.mark.old_reader
def test_WEAPON_EVENT_02_a_code_without_letters_reads_every_weapon():
    # No second event holds MSW's link: each foil bracket is this event's. A
    # name of two age categories is one tournament under the younger (ADR-130 §6).
    (recs, _kept, _skipped), _ = _read_ftl("MSW-2026-2027", others=[])
    assert [(r["uuid"], r["weapon"], r["cats"]) for r in recs] == [
        ("E1", "EPEE", ["V1"]),
        ("F1", "FOIL", ["V1"]),
        ("S2", "SABRE", ["V2"]),
        ("F9", "FOIL", ["V1"]),
    ]


def _parsed(weapon: str, category: str = "V1") -> ParsedTournament:
    url = f"https://engarde-service.com/competition/hunfencing/2026_budapest/{weapon.lower()}{category}"
    return ParsedTournament(
        source_kind=SourceKind.ENGARDE,
        results=[ParsedResult(source_row_id="1", fencer_name="NOWAK Jan", place=1)],
        raw_pool_size=12,
        weapon=weapon,
        gender="M",
        category_hint=category,
        source_url=url,
        tournament_name=f"{weapon} {category}",
        parsed_date=date(2026, 11, 14),
    )


RUNNING_SABRE = {
    "weapon": "SABRE",
    "name": "SABRE MALE 2",
    "url": "https://engarde-service.com/competition/hunfencing/2026_budapest/sabremale2",
    "reason": "not completed (tableau)",
    "finished": False,
    "state": "tableau",
}


def test_WEAPON_EVENT_03_another_weapons_engarde_competition_never_holds_the_event():
    fetcher = MagicMock()
    fetcher.fetch_event_url_with_skips.return_value = (
        [_parsed("EPEE"), _parsed("SABRE")],
        [dict(RUNNING_SABRE)],
    )
    recs, kept, skipped = src.read_brackets(
        {"txt_code": "PEW3ef-2026-2027", "weapons_of_others": ["SABRE"]},
        [ENGARDE],
        fetcher=fetcher,
        finality=src.SETTLED,
    )
    assert [r["weapon"] for r in recs] == ["EPEE"]
    assert len(kept) == 1
    assert [(s["name"], s["reason"]) for s in skipped] == [
        ("SABRE MALE 2", src.OTHER_WEAPON),
        ("SABRE V1", src.OTHER_WEAPON),
    ]
    assert not any(lifecycle.is_not_final(s["reason"]) for s in skipped)


def test_WEAPON_EVENT_04_another_weapons_evf_brackets_are_skipped():
    def scrape(_id):
        return [
            {"weapon": "FOIL", "gender": "M", "category": "V1", "fencer_name": "A B", "place": 1},
            {"weapon": "SABRE", "gender": "M", "category": "V1", "fencer_name": "C D", "place": 1},
        ]

    recs, _kept, skipped = src.read_brackets(
        {"txt_code": "PEW8f-2024-2025", "id_evf_event": 77, "weapons_of_others": ["EPEE", "SABRE"]},
        ["evf:77"],
        evf_scrape=scrape,
        finality=src.SETTLED,
    )
    assert [r["weapon"] for r in recs] == ["FOIL"]
    assert [(s["name"], s["reason"]) for s in skipped] == [("EVF SABRE M V1", src.OTHER_WEAPON)]


@pytest.mark.old_reader
def test_WEAPON_EVENT_05_the_close_re_reads_as_the_ingest_read():
    (_recs, kept, skipped), _ = _read_ftl()
    client = _Client(dict(DATA))  # the close reads the content as the ingest read it
    a, b, c = _patched(client)
    with a, b, c:
        again_kept, again_skipped = src.read_schedule(
            [SCHEDULE], event={"txt_code": "PEW7es-2024-2025", "weapons_of_others": ["FOIL"]}
        )
    final, not_final = lifecycle.split_final(again_kept)
    assert schedule_sha256(final, [*again_skipped, *not_final]) == schedule_sha256(kept, skipped)


# --------------------------------------------------------------------------
# INTL.WEAPON.01-07 — the route reads each weapon of the source (Q14 A)
# --------------------------------------------------------------------------


def test_INTL_WEAPON_01_engarde_a_weapon_that_no_second_event_names_is_read():
    fetcher = MagicMock()
    fetcher.fetch_event_url_with_skips.return_value = (
        [_parsed("EPEE"), _parsed("SABRE")],
        [dict(RUNNING_SABRE)],
    )
    recs, kept, skipped = src.read_brackets(
        {"txt_code": "PEW3ef-2026-2027"}, [ENGARDE], fetcher=fetcher, finality=src.SETTLED
    )
    assert [r["weapon"] for r in recs] == ["EPEE", "SABRE"]
    assert len(kept) == 2
    # The running sabre bracket is the event's now: it holds the event.
    assert [s["name"] for s in skipped] == ["SABRE MALE 2"]
    assert lifecycle.is_not_final(skipped[0]["reason"])


def test_INTL_WEAPON_02_evf_a_weapon_that_no_second_event_names_is_read():
    def scrape(_id):
        return [
            {"weapon": "FOIL", "gender": "M", "category": "V1", "fencer_name": "A B", "place": 1},
            {"weapon": "SABRE", "gender": "M", "category": "V1", "fencer_name": "C D", "place": 1},
        ]

    recs, _kept, skipped = src.read_brackets(
        {"txt_code": "PEW8f-2024-2025", "id_evf_event": 77},
        ["evf:77"],
        evf_scrape=scrape,
        finality=src.SETTLED,
    )
    assert [r["weapon"] for r in recs] == ["FOIL", "SABRE"]
    assert skipped == []


def test_INTL_WEAPON_03_the_events_own_weapon_is_read_when_a_second_event_names_it():
    def scrape(_id):
        return [
            {"weapon": "FOIL", "gender": "M", "category": "V1", "fencer_name": "A B", "place": 1},
        ]

    recs, _kept, skipped = src.read_brackets(
        {"txt_code": "PEW8f-2024-2025", "id_evf_event": 77, "weapons_of_others": ["FOIL"]},
        ["evf:77"],
        evf_scrape=scrape,
        finality=src.SETTLED,
    )
    assert [r["weapon"] for r in recs] == ["FOIL"]
    assert skipped == []


@pytest.mark.parametrize(
    ("event", "excluded"),
    [
        ({"txt_code": "PEW7es-2024-2025", "weapons_of_others": ["foil"]}, {"FOIL"}),
        ({"txt_code": "PEW7es-2024-2025", "weapons_of_others": ["FOIL", "EPEE"]}, {"FOIL"}),
        ({"txt_code": "PEW7es-2024-2025", "weapons_of_others": ["EPEE"]}, None),
        ({"txt_code": "PEW7es-2024-2025"}, None),
        ({"txt_code": "MSW-2026-2027", "weapons_of_others": ["SABRE"]}, None),  # I105
        (
            {
                "txt_code": "PEW3ef-2026-2027",
                "arr_weapons": ["EPEE"],
                "weapons_of_others": ["FOIL"],
            },
            {"FOIL"},
        ),
        (None, None),
    ],
)
def test_INTL_WEAPON_04_the_excluded_weapons(event, excluded):
    """The weapons that a second event on the same link names and this event
    does not have; an event with no weapons and a code without letters has each
    weapon (I105), so it excludes none."""
    assert src.excluded_weapons(event) == (None if excluded is None else frozenset(excluded))


def test_INTL_WEAPON_04b_the_second_events_weapons_by_the_one_rule():
    rows = [
        {"txt_code": "PEW8f-2024-2025", "arr_weapons": None},
        {"txt_code": "PEW9-2024-2025", "arr_weapons": ["sabre"]},
    ]
    event = {"txt_code": "PEW7es-2024-2025"}
    assert src.with_others(event, rows) == {**event, "weapons_of_others": ["FOIL", "SABRE"]}
    assert src.with_others(event, []) == {**event, "weapons_of_others": []}


def test_INTL_WEAPON_05_the_ingest_and_promotes_plan_ask_for_the_events_on_the_same_link():
    from python.pipeline.promotion.plan import PASS_THROUGH, RecordingConnector

    db = MagicMock()
    db.events_sharing_a_link.return_value = [{"txt_code": "PEW8f-2024-2025", "arr_weapons": None}]
    assert src.events_sharing_a_link(db, {"txt_code": "PEW7es-2024-2025"}) == [
        {"txt_code": "PEW8f-2024-2025", "arr_weapons": None}
    ]
    db.events_sharing_a_link.assert_called_once_with("PEW7es-2024-2025")
    assert "events_sharing_a_link" in PASS_THROUGH
    recorder = RecordingConnector(db, created=[])
    assert recorder.events_sharing_a_link("PEW7es-2024-2025")[0]["txt_code"] == "PEW8f-2024-2025"
    assert recorder.ops == []


def test_INTL_WEAPON_05b_the_connector_reads_them_through_one_database_function():
    from python.pipeline.db_connector import DbConnector

    db = DbConnector.__new__(DbConnector)
    db._sb = MagicMock()
    db._sb.rpc.return_value.execute.return_value.data = [{"txt_code": "X", "arr_weapons": None}]
    assert db.events_sharing_a_link("PEW7es-2024-2025") == [{"txt_code": "X", "arr_weapons": None}]
    db._sb.rpc.assert_called_once_with("fn_events_sharing_a_link", {"p_code": "PEW7es-2024-2025"})


@pytest.mark.old_reader
def test_INTL_WEAPON_06_the_daily_close_reads_the_events_on_the_same_link_with_the_event():
    from python.pipeline.promotion import close

    transport = MagicMock()
    close.SqlEnv("cert", transport).event("PEW7es-2024-2025")
    (sql,) = transport.fetch_json.call_args.args
    assert "'events_sharing_a_link', fn_events_sharing_a_link(txt_code)" in sql

    (_recs, kept, skipped), _ = _read_ftl()
    seen = {}

    def read_sources(urls, *, event):
        seen.update(event)
        return src.read_schedule(urls, event=event, fetcher=None)

    log_listings = {
        "sources": [{"slot": "url_event", "url": SCHEDULE}],
        "schedule": {"sha256": schedule_sha256(kept, skipped)},
    }
    env = MagicMock()
    env.event.return_value = {
        "status": "IN_PROGRESS",
        "dt_end": "2025-03-30",
        "arr_weapons": None,
        "events_sharing_a_link": [{"txt_code": "PEW8f-2024-2025", "arr_weapons": None}],
    }
    env.latest_finished_run.return_value = {"listings": log_listings}
    client = _Client(dict(DATA))
    a, b, c = _patched(client)
    with a, b, c:
        reasons = close.check(
            "PEW7es-2024-2025",
            env,
            env,
            read_schedule=MagicMock(side_effect=AssertionError("not the FTL-only reader")),
            today=date(2025, 4, 2),
            read_sources=read_sources,
        )
    assert seen["weapons_of_others"] == ["FOIL"]
    assert not any("schedule changed" in r for r in reasons), reasons


def test_INTL_WEAPON_07_the_results_sync_reads_them_with_the_events_row():
    from python.pipeline.promotion import results_sync as rs

    db = MagicMock()
    db.find_event_by_code.return_value = {"txt_code": "PEW7es-2024-2025", "arr_weapons": None}
    db.events_sharing_a_link.return_value = [{"txt_code": "PEW8f-2024-2025", "arr_weapons": None}]
    with patch("python.pipeline.db_connector.create_db_connector", return_value=db):
        row = rs._event_for("PEW7es-2024-2025")()
    assert row is not None and row["weapons_of_others"] == ["FOIL"]

    seen = {}

    def read_sources(urls, *, event):
        seen.update(event)
        return [], []

    previous = {"listings": {"sources": [{"url": SCHEDULE}]}}
    with patch.object(src, "event_sources", return_value=[{"slot": "url_event", "url": SCHEDULE}]):
        rs.schedule_unchanged("PEW7es-2024-2025", row, previous, read_sources=read_sources)
    assert seen["weapons_of_others"] == ["FOIL"]
