"""The brackets of an international event (ADR-113), and when each one is final (ADR-119 §1).

An EVF or FIE event, or any federation's on the international route, is read
from every result URL it holds (`url_event` … `url_event_5`), or, when it holds
none, from EVF's own results (ADR-105 §1.5: the organiser's results first,
EVF's only when nothing else exists):

- an FTL schedule is read here, so each listing keeps FTL's Finished flag
  (ADR-108 §7);
- any other URL (Engarde, 4fence, Ophardt, d'Artagnan, one results page) is
  read by the reader the Phase 5 runner uses, `Fetcher.fetch_event_url_with_skips`;
- EVF's results come from `evf_results.scrape_event_results`, one bracket per
  weapon, gender and category.

**The engine contract (D14 A).** Every engine answers one question per
bracket: is it final? `ENGINES` says which engines answer it themselves: FTL
(the schedule row says Finished) and Engarde (the competition's state is
"completed"). A bracket such an engine shows unfinished is skipped with a
reason that starts "not final", which keeps the event IN_PROGRESS. The other
engines say nothing, so a `Finality` decides (D2 B): the live ingest records
when it first saw each bracket's content and takes it once that content is 60
minutes old or the event's end date has passed (`Sightings`); promote's plan
takes exactly what the CERT run took (`TakenByRun`); the daily close, which
runs after the end date, takes everything published (`SETTLED`). A new engine
is one entry in `ENGINES`, its reader, and its row in
``doc/handbook/reference/organizers-and-engines.html``.

Each bracket is one listing in the shape the run record keeps (ADR-108 §4):
its name, its key (`uuid`: FTL's id, or the bracket's own results URL), its
weapon, gender and single category, its row count, the parse, and `finished`.
Team brackets are skipped (ADR-105 §5.5). A bracket without one V0–V4
category, or two sources for one bracket, refuses the event before anything is
written (ADR-105 §5.3, §5.4).

**The weapons of a listing (Q14 A).** The route reads each listing of the
source (plan ftl-results-api-reader rev 8, 03.9; the user, 28 Nov 2026: the
route ingests each weapon of the source). A listing of a weapon that the event
does not have (its arr_weapons, else the letters of its PEW code, ADR-046)
belongs to a second event only when that event holds one of the same result
links and names the weapon (`excluded_weapons`): Jabłonna 2025 is two EVF events
on one FTL schedule (PEW7es and PEW8f). Such a listing is skipped before it is
fetched, refused or asked whether it is final, with the reason `OTHER_WEAPON`:
it never holds the event open and is never stored. This replaces ADR-119 G52 A,
which skipped each weapon that the event does not have.

Ingest on CERT, promote's plan on PROD and the daily close all read the event
through here, source by source in the same order, so a schedule hashes the
same in all three.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Protocol

from python.pipeline.content_validation import PAGE_POOL_ROUND
from python.pipeline.core.contract import REFUSAL_MEANING, SourceRefused
from python.pipeline.ir import ParsedResult, ParsedTournament, SourceKind
from python.pipeline.promotion import lifecycle
from python.scrapers.ftl_source import FTL_RESULTS

SLOTS = ("url_event", "url_event_2", "url_event_3", "url_event_4", "url_event_5")
CATEGORIES = ("V0", "V1", "V2", "V3", "V4")
EVF_SOURCE = "evf:"
UNPARSEABLE = "unparseable name"
OTHER_WEAPON = "a weapon of a second event with the same result link"
# The weapons of the other events with one of the same result links (Q14 A).
OTHERS_KEY = "weapons_of_others"
# The reason of the page rule (ADR-076): the old reader, the interactive
# review and a local file.
POOL_ROUND = PAGE_POOL_ROUND
SETTLE_MINUTES = 60


def weapons_of(event: Mapping[str, Any] | None) -> frozenset[str] | None:
    """The event's weapons by the rule the Phase 5 runner keeps (INTL.WPN.01,
    decision F A, 2 Oct 2026): `arr_weapons`, else a PEW code's letters
    (ADR-046: PEW7es-2024-2025 is épée and sabre). When neither names a weapon
    (MSW-2026-2027, IMEW-2023-2024, a legacy PEW3-2024-2025), all three: the
    user, 29 Nov 2026, "An event with no weapons means ALL WEAPONS" (I105)."""
    from python.pipeline.source_identity import event_weapons

    return frozenset(event_weapons(dict(event or {}))) or None


def excluded_weapons(event: Mapping[str, Any] | None) -> frozenset[str] | None:
    """The weapons whose listings belong to a second event (Q14 A): those that
    an event with one of the same result links names (`weapons_of_others`) and
    this event does not have. None when there is none."""
    others = frozenset(str(w).upper() for w in (event or {}).get(OTHERS_KEY) or [] if w)
    return (others - (weapons_of(event) or frozenset())) or None


def with_others(event: Mapping[str, Any], rows: Iterable[Mapping[str, Any]]) -> dict:
    """The event's row with the weapons of the other events that hold one of
    its result links (`rows`: {txt_code, arr_weapons}), each by the one rule
    of `weapons_of`."""
    from python.pipeline.source_identity import event_weapons

    named = set().union(*(event_weapons(dict(r)) for r in rows)) if rows else set()
    return {**event, OTHERS_KEY: sorted(named)}


def events_sharing_a_link(db: Any, event: Mapping[str, Any]) -> list[dict]:
    """The other events that hold one of the event's result links, through the
    connector (fn_events_sharing_a_link). Promote's plan asks PROD through its
    recorder; a connector of a test without the read gives none."""
    if not hasattr(db, "events_sharing_a_link"):
        return []
    return list(db.events_sharing_a_link(str(event.get("txt_code") or "")) or [])


def _foreign(excluded: frozenset[str] | None, weapon: Any) -> bool:
    """A listing of a weapon whose listings belong to a second event (Q14 A)."""
    return bool(excluded) and weapon is not None and str(weapon).upper() in (excluded or ())


def _other_weapon(uuid: Any, name: Any, url: Any, weapon: Any) -> dict:
    return {"uuid": uuid, "name": name, "url": url, "weapon": weapon, "reason": OTHER_WEAPON}


# --------------------------------------------------------------------------
# The engine contract
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Engine:
    name: str
    label: str
    # True: the engine says itself when a bracket is final.
    signal: bool
    # The hours after the final within which the engine possibly gives no final
    # bracket yet (ADR-124, D1 A). The Final Results API of FencingTimeLive gives
    # a tournament about 13 hours after its final (measured 6 Dec 2026); the safe
    # delay window is 14 hours. An engine has no delay until a measurement gives
    # it one.
    delay_hours: int = 0


ENGINES: dict[str, Engine] = {
    e.name: e
    for e in (
        Engine("ftl", "FencingTimeLive", True, delay_hours=14),
        Engine("engarde", "Engarde", True),
        Engine("fourfence", "4fence", False),
        Engine("ophardt", "Ophardt", False),
        Engine("dartagnan", "d'Artagnan", False),
        Engine("evf", "EVF results", False),
        Engine("page", "a single results page", False),
    )
}


def engine_of(url: str) -> str:
    """The engine a result URL is read with, as `Fetcher` dispatches it."""
    from python.pipeline.review_cli import (
        _is_dartagnan_index,
        _is_fourfence_event,
        _is_ophardt_tournament,
    )
    from python.scrapers.engarde import engarde_tournament

    if (url or "").startswith(EVF_SOURCE):
        return "evf"
    if _is_ftl_schedule(url):
        return "ftl"
    if engarde_tournament(url) is not None:
        return "engarde"
    if _is_fourfence_event(url):
        return "fourfence"
    if _is_ophardt_tournament(url):
        return "ophardt"
    if _is_dartagnan_index(url):
        return "dartagnan"
    return "page"


# The host of each results engine. `engine_of` knows the link of an event (a
# schedule, a tournament page, an index). The link of one source bracket (a
# results page) has the same host and a different path.
_ENGINE_HOSTS = (
    ("fencingtimelive.com", "ftl"),
    ("engarde-service.com", "engarde"),
    ("4fence.it", "fourfence"),
    ("fencingworldwide.com", "ophardt"),
    ("dartagnan.live", "dartagnan"),
)


def engine_label(url: str | None) -> str:
    """The name of the results engine of a link, for a report (STG.INTL.05):
    the label of `ENGINES` for the link of an event or of one source bracket.
    A link of no engine of the list gets its host. No link gets "source"."""
    from urllib.parse import urlsplit

    if not url:
        return "source"
    engine = engine_of(url)
    if engine == "page":
        host = (urlsplit(url).hostname or "").lower()
        engine = next((e for h, e in _ENGINE_HOSTS if host == h or host.endswith("." + h)), "page")
        if engine == "page":
            return host.removeprefix("www.") or "source"
    return ENGINES[engine].label


_FTL_ID = re.compile(r"[0-9A-Fa-f]{32}")


def skip_url(skip: Mapping[str, Any]) -> str | None:
    """The link of a skipped entry, for a report and for the display record
    of the event (STG.INTL.05, F13): its own link. An entry of FencingTimeLive
    with no link gets the results link of its id. The key of an entry of a
    second engine is a link or a name, never an id of FencingTimeLive, so it
    gets no FencingTimeLive link."""
    if skip.get("url"):
        return str(skip["url"])
    uuid = str(skip.get("uuid") or "")
    return f"{FTL_RESULTS}{uuid}" if _FTL_ID.fullmatch(uuid) else None


class Finality(Protocol):
    def settled(self, key: str, sha256: str) -> bool: ...


class _Settled:
    """Every published bracket is final: the event is over (the daily close)."""

    def settled(self, key: str, sha256: str) -> bool:
        del key, sha256  # every bracket, whatever its content
        return True


SETTLED = _Settled()


class Sightings:
    """The live ingest's rule (D2 B): a bracket is final once its content was
    first seen at least `SETTLE_MINUTES` ago, or once the event has ended.
    `record(key, sha256)` stores the sighting and answers its first time."""

    def __init__(
        self,
        record: Callable[[str, str], dt.datetime | str],
        *,
        now: dt.datetime,
        ended: bool,
    ):
        self.record = record
        self.now = now
        self.ended = ended

    def settled(self, key: str, sha256: str) -> bool:
        if self.ended:
            return True
        seen = self.record(key, sha256)
        first = (
            dt.datetime.fromisoformat(seen.replace("Z", "+00:00"))
            if isinstance(seen, str)
            else seen
        )
        return self.now - first >= dt.timedelta(minutes=SETTLE_MINUTES)


class TakenByRun:
    """Promote's plan: a bracket is final when the CERT run took exactly this
    content of it (ADR-108 §6). The plan never reads or writes a sighting."""

    def __init__(self, rounds: Iterable[Mapping[str, Any]]):
        self.taken = {str(r.get("uuid")): r.get("sha256") for r in rounds if r.get("sha256")}

    def settled(self, key: str, sha256: str) -> bool:
        return self.taken.get(key) == sha256


def sightings_for(
    db: Any, event: Mapping[str, Any], *, now: dt.datetime | None = None
) -> Sightings:
    """The live ingest's finality for an event: sightings stored through the
    connector, and ended once today in Warsaw is past the end date."""
    now = now or dt.datetime.now(dt.UTC)
    end = event.get("dt_end") or event.get("dt_start")
    ended = bool(end) and lifecycle.warsaw_today(now) > lifecycle.as_date(end)
    code = str(event.get("txt_code"))
    return Sightings(
        lambda key, sha: db.record_listing_sighting(code, key, sha), now=now, ended=ended
    )


# --------------------------------------------------------------------------
# The event's sources
# --------------------------------------------------------------------------


def event_sources(event: Mapping[str, Any], override: str | None = None) -> list[dict]:
    """The event's result slots and URLs in slot order, blanks and repeated
    URLs dropped. An operator's override URL replaces them all, as the
    event's `url_event`. An event with none reads EVF's results, recorded as
    the source `evf:<EVF event id>` so promote and the daily close read the
    same thing (Q3 A)."""
    if override:
        return [{"slot": "url_event", "url": override}]
    out: list[dict] = []
    for slot in SLOTS:
        url = (event.get(slot) or "").strip()
        if url and url not in (s["url"] for s in out):
            out.append({"slot": slot, "url": url})
    if not out and event.get("id_evf_event"):
        out.append({"slot": "evf", "url": f"{EVF_SOURCE}{int(event['id_evf_event'])}"})
    return out


def event_source_urls(event: Mapping[str, Any], override: str | None = None) -> list[str]:
    """The event's result URLs in slot order (`event_sources`)."""
    return [s["url"] for s in event_sources(event, override)]


def read_brackets(
    event: Mapping[str, Any],
    urls: list[str],
    *,
    fetcher: Any = None,
    evf_scrape: Callable[[int], list[dict]] | None = None,
    finality: Finality | None = None,
    reports: list | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Every final bracket of the event: (listings, schedule entries, skipped).

    `reports` takes the report of the content validation of each FencingTimeLive
    link (ADR-130). The read does not stop at a finding: the run stops before
    its write (`content_validation.require_no_findings`).

    The schedule entries are what the run record hashes as the event's
    schedule; the skipped entries are listed in the staging report. A source
    without a finished signal needs `finality`. A listing of a weapon that a
    second event on the same link names, and the event does not have, belongs
    to that event (`excluded_weapons`, Q14 A)."""
    recs: list[dict] = []
    kept: list[dict] = []
    skipped: list[dict] = []
    if not urls:
        raise SourceRefused(
            "no_link",
            f"Event {event.get('txt_code')!r} has no result URL and no EVF event to read "
            "EVF's results from. Set the organiser's results URL on the event (Admin).",
        )
    excluded = excluded_weapons(event)
    for url in urls:
        if url.startswith(EVF_SOURCE):
            r, s = _evf_brackets(int(url[len(EVF_SOURCE) :]), evf_scrape, finality, excluded)
            k = [{"uuid": x["uuid"], "name": x["name"], "finished": True} for x in r]
        elif _is_ftl_schedule(url):
            r, k, s = _ftl_schedule(url, excluded, event=event, reports=reports)
        else:
            r, k, s = _other_source(url, fetcher, finality, excluded)
        recs += r
        kept += k
        skipped += s
    _refuse_two_sources(event, recs)
    return recs, kept, skipped


def read_schedule(
    urls: list[str],
    *,
    fetcher: Any = None,
    evf_scrape: Callable[[int], list[dict]] | None = None,
    finality: Finality = SETTLED,
    event: Mapping[str, Any] | None = None,
) -> tuple[list[dict], list[dict]]:
    """What the daily close re-reads for an international run (ADR-108 §7,
    ADR-113): each source classified as `read_brackets` classifies it, in the
    same order and with the same excluded weapons (the `event` row's), so the pair hashes
    as the run recorded it. The close runs after the end date, so by default
    every published bracket is settled."""
    kept: list[dict] = []
    skipped: list[dict] = []
    excluded = excluded_weapons(event)
    for url in urls:
        if url.startswith(EVF_SOURCE):
            recs, s = _evf_brackets(int(url[len(EVF_SOURCE) :]), evf_scrape, finality, excluded)
            kept += [{"uuid": r["uuid"], "name": r["name"], "finished": True} for r in recs]
            skipped += s
        elif _is_ftl_schedule(url):
            from python.scrapers import ftl_source

            # The rules of the ingest, through the reader of the run (I94): the
            # close hashes the Tournament Events List as the run hashed it.
            with ftl_source.open_reader() as reader:
                _named, final, skips = _classify_ftl(
                    reader, url, excluded, refuse=False, event=event
                )
            kept += final
            skipped += skips
        else:
            _recs, k, s = _other_source(url, fetcher, finality, excluded)
            kept += k
            skipped += s
    return kept, skipped


def _is_ftl_schedule(url: str) -> bool:
    from python.pipeline.review_cli import _is_ftl_event_schedule

    return _is_ftl_event_schedule(url)


def _listing(parsed: ParsedTournament, *, name: str, uuid: str) -> dict:
    return {
        "name": name,
        "uuid": uuid,
        "url": parsed.source_url,
        "weapon": parsed.weapon,
        "gender": parsed.gender,
        "cats": [parsed.category_hint],
        "count": len(parsed.results),
        "has_de": True,
        "finished": True,
        "_base": parsed,
    }


def _settled(rec: Mapping[str, Any], engine: str, finality: Finality | None) -> bool:
    """For an engine without a signal: may this bracket be taken now?"""
    from python.pipeline.promotion.run_record import listing_sha256

    if finality is None:
        raise ValueError(
            f"{rec['name']!r} comes from {ENGINES[engine].label}, which gives no finished "
            "signal; the sightings rule (a Finality) must decide whether it is final, and "
            "none was given (ADR-119 §1)."
        )
    sha = listing_sha256(rec["name"], rec["uuid"], rec["has_de"], rec["_base"].results)
    return finality.settled(str(rec["uuid"]), sha)


def _waiting(rec: Mapping[str, Any]) -> dict:
    """The skip for a bracket from an engine without a signal, not yet settled."""
    return {
        "uuid": rec["uuid"],
        "name": rec["name"],
        "url": rec["url"],
        "weapon": rec["weapon"],
        "reason": lifecycle.SEEN_ONCE,
    }


def _refuse_uncategorised(name: str, url: str | None, category: str | None) -> None:
    if category not in CATEGORIES:
        raise SourceRefused(
            "combined",
            f"International bracket {name!r} ({url}) has no single source category "
            f"({category!r}); its results are filed under the bracket's own category and "
            "none is derived from birth years (ADR-105). Nothing was written.",
            public=f"{REFUSAL_MEANING['combined']}: {name!r}",
        )


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _split_weapons(
    listed: list[dict], excluded: frozenset[str] | None
) -> tuple[list[dict], list[dict]]:
    """An FTL schedule's listings, and the skips of the listings that belong to
    a second event on the same link (Q14 A), in schedule order; a name not
    understood stays (it is skipped as unparseable later, as before)."""
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    ours: list[dict] = []
    others: list[dict] = []
    for b in listed:
        pn = parse_tournament_name(b["name"])
        weapon = None if pn is None else (pn[0][0] if isinstance(pn, list) else pn[0])
        if _foreign(excluded, weapon):
            others.append(_other_weapon(b["uuid"], b["name"], f"{FTL_RESULTS}{b['uuid']}", weapon))
        else:
            ours.append(b)
    return ours, others


# The skip rules of a name that say "pool round" or "a second list of one
# direct elimination". The name is a hint (ADR-130 §1): the run reads such an
# entry too, and no fencer of it can be lost (check C4).
NAME_HINT_REASONS = (
    "mixed-gender pool (not a per-gender tournament)",
    "qualification / eliminations pool (pools-only — no DE)",
    "DE sub-event (the parent bracket is the result)",
)


def _event_over(event: Mapping[str, Any] | None) -> bool:
    """False while a listing that is not final holds the event open (through
    the day after its end date, lifecycle.holds_open). An event row with no end
    date is over."""
    end = _day((event or {}).get("dt_end"))
    return end is None or not lifecycle.holds_open(end, lifecycle.warsaw_today())


def hinted_by_name(skipped: Iterable[Mapping[str, Any]]) -> list[dict]:
    """The final entries that a skip rule of the name calls a pool round or a
    second list of one direct elimination: the run reads them too."""
    return [
        dict(s)
        for s in skipped
        if s.get("reason") in NAME_HINT_REASONS and s.get("finished") is True
    ]


def organizer_of_event(event: Mapping[str, Any] | None, route: str | None = None) -> str:
    """The code of the organizer of an event, for the rule of the content
    validation (ADR-130 §3): the organizer of the event row, else the organizer
    of the code family. A run with no event record is on the international
    route and has the rule of EVF. An event record with no organizer is refused
    before a read of the content of an entry, and before a write (CV.ORG.02). `route` is the organizer of a
    route with one organizer (the roster route of PZSz), for an event code of
    no family."""
    if event is None:
        return "EVF"
    from python.pipeline import organizers

    row = event.get("tbl_organizer")
    code = event.get("txt_organizer") or (row.get("txt_code") if isinstance(row, Mapping) else None)
    code = code or organizers.organizer_of(event.get("txt_code"))
    if code == "UNKNOWN":
        code = route
    if not code or code == "UNKNOWN":
        raise ValueError(
            f"EVENT_HAS_NO_ORGANIZER: the event {event.get('txt_code')!r} has no organizer, "
            "and the content validation takes its rule from the organizer. The run read no entry "
            "and wrote nothing."
        )
    return str(code)


def _validated(
    reader: Any,
    final: list[dict],
    hinted: list[dict],
    event: Any,
    *,
    international: bool = True,
    route_organizer: str | None = None,
) -> Any:
    """C1 and C2 to C8 (ADR-130): the content of each final entry, read through
    the reader of the run, then the report of the content validation."""
    from python.pipeline import content_validation

    organizer = organizer_of_event(event, route_organizer)
    entries = [content_validation.describe(b, reader.content(b["uuid"])) for b in final]
    entries += [
        content_validation.describe(s, reader.content(s["uuid"]), skip_reason=s["reason"])
        for s in hinted
    ]
    return content_validation.validate(
        entries,
        event_over=_event_over(event),
        overrides=(event or {}).get("json_source_overrides"),
        international=international,
        organizer=organizer,
    )


def _classify_ftl(
    reader: Any,
    url: str,
    excluded: frozenset[str] | None,
    *,
    refuse: bool = True,
    event: Mapping[str, Any] | None = None,
    reports: list | None = None,
) -> tuple[list[tuple[dict, str, str, str | None]], list[dict], list[dict]]:
    """The rules of the international route for one Tournament Events List:
    (the final listings to read with their weapon, gender and category, the
    final listings, the skipped entries). The ingest and the daily close use
    this one function, so the close hashes the list as the run hashed it (I94).

    ADR-130: the content decides what an entry is. The run reads the fencers
    and the places of each final entry, and the content validation gives the
    kind: a pool round and an entry with no place are skipped, an entry with
    results is kept under the youngest age category that its name gives. A
    field of the source decides nothing. `reports` takes the report.

    The close gives `refuse=False`: a kept listing with no age category in its
    name then stays, and the hash shows the change; the ingest refuses it."""
    from python.pipeline import content_validation as cv
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    listed, skipped = reader.tournament_events_list(url)
    listed, others = _split_weapons(listed, excluded)
    skipped = [*skipped, *others]
    final, not_final = lifecycle.split_final(listed)
    report = _validated(reader, final, hinted_by_name(skipped), event)
    if reports is not None:
        reports.append(report)

    named: list[tuple[dict, str, str, str | None]] = []
    kept: list[dict] = []
    for b in final:
        v = report.verdict(b["uuid"])
        link = f"{FTL_RESULTS}{b['uuid']}"
        if v.state == cv.KEPT:
            pn = parse_tournament_name(b["name"])
            first = pn[0] if isinstance(pn, list) else pn
            if first is None:  # the validation keeps only a name that the route reads
                raise ValueError(f"{b['name']!r} was kept, and its name is not understood")
            weapon, gender, _ = first
            if refuse:
                _refuse_uncategorised(b["name"], link, v.category)
            named.append((b, weapon, gender, v.category))
            kept.append(b)
        elif v.state == cv.NOT_KEPT and v.entry.skip_reason == UNPARSEABLE:
            # As before: the entry stays a final listing, and the run records
            # that its name was not understood.
            skipped.append({"uuid": b["uuid"], "name": b["name"], "reason": UNPARSEABLE})
            kept.append(b)
        elif v.state == cv.WAITS:
            skipped.append({**b, "reason": v.reason})
        else:
            skipped.append({"uuid": b["uuid"], "name": b["name"], "url": link, "reason": v.reason})
    return named, kept, [*skipped, *not_final]


def _ftl_schedule(
    url: str,
    excluded: frozenset[str] | None = None,
    *,
    event: Mapping[str, Any] | None = None,
    reports: list | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    from python.scrapers import ftl_source

    recs: list[dict] = []
    # The reader of the run (python/scrapers/ftl_source.py): the FTL_API reader,
    # or the old reader when one run on LOCAL names it.
    with ftl_source.open_reader() as reader:
        named, final, skipped = _classify_ftl(reader, url, excluded, event=event, reports=reports)
        for b, weapon, gender, category in named:
            base = reader.results(b["uuid"])
            parsed = replace(
                base,
                raw_pool_size=len(base.results),
                weapon=weapon,
                gender=gender,
                category_hint=category,
                source_url=f"{FTL_RESULTS}{b['uuid']}",
                tournament_name=b["name"],
                parsed_date=_day(b.get("day")),
            )
            recs.append(_listing(parsed, name=b["name"], uuid=b["uuid"]))
    given = {str(b["uuid"]).upper() for b in final} | {
        str(s["uuid"]).upper()
        for s in skipped
        if s.get("uuid") and not lifecycle.is_not_final(str(s.get("reason") or ""))
    }
    recs += _local_files(url, excluded, given, recs)
    return recs, final, skipped


def _local_files(
    schedule_url: str,
    excluded: frozenset[str] | None,
    given: set[str],
    recs: list[dict],
) -> list[dict]:
    """The listings of the local files of one Tournament Events List
    (`local_listings`; plan budapest-listings-from-screenshots-2026-11-29.html
    rev 2). They join the listings of the API in the same run, and they do not
    change the list that the run record hashes. Q3 A: the API wins. A file of a
    listing that the API gives (`given`) is not read, and the API listing names
    the file. A file of a weapon of a second event is not read (Q14 A). A file
    holds one listing of one age category."""
    from python.pipeline import local_listings
    from python.tools.scrape_ftl_event_urls import parse_tournament_name

    schedule_id = local_listings.tournament_id(schedule_url)
    if schedule_id is None:
        return []
    by_uuid = {str(r["uuid"]).upper(): r for r in recs}
    out: list[dict] = []
    for found in local_listings.read_folder(schedule_id):
        if found.uuid in given:
            if found.uuid in by_uuid:
                by_uuid[found.uuid]["superseded_file"] = found.file
            print(f"  local file {found.file}: the API gives {found.title!r}; the file is not read")
            continue
        pn = parse_tournament_name(found.title)
        if pn is None or isinstance(pn, list):
            raise SourceRefused(
                "local_file",
                f"The title of the local file {found.file} ({found.title!r}) names no single "
                "weapon, gender and age category. A file holds one listing of one age category.",
            )
        weapon, gender, category = pn
        if _foreign(excluded, weapon):
            print(f"  local file {found.file}: {OTHER_WEAPON}; the file is not read")
            continue
        _refuse_uncategorised(found.title, found.url, category)
        parsed = replace(
            found.parsed,
            raw_pool_size=len(found.parsed.results),
            weapon=weapon,
            gender=gender,
            category_hint=category,
            tournament_name=found.title,
        )
        rec = _listing(parsed, name=found.title, uuid=found.uuid)
        rec.update(source=local_listings.SOURCE, file=found.file, problems=list(found.problems))
        out.append(rec)
    return out


def _other_source(
    url: str, fetcher: Any, finality: Finality | None, excluded: frozenset[str] | None = None
) -> tuple[list[dict], list[dict], list[dict]]:
    if fetcher is None:
        from python.pipeline.review_cli import Fetcher

        fetcher = Fetcher()
    engine = engine_of(url)
    parsed_list, reader_skips = fetcher.fetch_event_url_with_skips(url)
    skipped: list[dict] = []
    for s in reader_skips:
        if _foreign(excluded, s.get("weapon")):
            # A second event's competition, running or not, holds nothing (Q14 A).
            s = _other_weapon(s.get("uuid"), s.get("name"), s.get("url"), s.get("weapon"))
        elif s.get("finished") is False:
            # The engine shows the bracket unfinished (Engarde's state).
            s = {**s, "reason": lifecycle.not_final_at(ENGINES[engine].label, s.get("state"))}
        skipped.append(s)
    recs: list[dict] = []
    for parsed in parsed_list:
        category = getattr(parsed, "category_hint", None)
        name = parsed.tournament_name or f"{parsed.weapon} {parsed.gender} {category}"
        if _foreign(excluded, parsed.weapon):
            skipped.append(
                _other_weapon(parsed.source_url or name, name, parsed.source_url, parsed.weapon)
            )
            continue
        _refuse_uncategorised(name, parsed.source_url, category)
        rec = _listing(parsed, name=name, uuid=parsed.source_url or name)
        if not ENGINES[engine].signal and not _settled(rec, engine, finality):
            skipped.append(_waiting(rec))
            continue
        recs.append(rec)
    kept = [{"uuid": r["uuid"], "name": r["name"], "finished": True} for r in recs]
    return recs, kept, skipped


def _evf_brackets(
    id_evf_event: int,
    evf_scrape: Callable[[int], list[dict]] | None,
    finality: Finality | None,
    excluded: frozenset[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    if evf_scrape is None:
        from python.scrapers.evf_results import scrape_event_results

        evf_scrape = scrape_event_results
    groups: dict[tuple, list[dict]] = {}
    for row in evf_scrape(id_evf_event):
        key = (row.get("weapon"), row.get("gender"), row.get("category"))
        groups.setdefault(key, []).append(row)
    recs: list[dict] = []
    skipped: list[dict] = []
    for (weapon, gender, category), rows in groups.items():
        name = f"EVF {weapon} {gender} {category}"
        uuid = f"evf:{id_evf_event}:{weapon}:{gender}:{category}"
        if _foreign(excluded, weapon):
            skipped.append(_other_weapon(uuid, name, None, weapon))
            continue
        _refuse_uncategorised(name, uuid, category)
        parsed = ParsedTournament(
            source_kind=SourceKind.EVF_API,
            results=[
                ParsedResult(
                    source_row_id=f"{uuid}:{i}",
                    fencer_name=r["fencer_name"],
                    place=int(r["place"]),
                    fencer_country=r.get("country"),
                )
                for i, r in enumerate(rows)
            ],
            raw_pool_size=len(rows),
            weapon=weapon,
            gender=gender,
            category_hint=category,
            tournament_name=name,
            source_disagreements=_evf_disagreements(rows, weapon, gender),
        )
        rec = _listing(parsed, name=name, uuid=uuid)
        if not _settled(rec, "evf", finality):
            skipped.append(_waiting(rec))
            continue
        recs.append(rec)
    return recs, skipped


def _evf_disagreements(rows: list[dict], weapon: Any, gender: Any) -> list[dict]:
    """SRC.CONS.07 (ADR-119 G42 A, G58 A): an EVF bracket's rows against their
    competitions. A known `weapon_abbr` naming another weapon than its
    competition wins, as before, and is counted; an unknown one keeps the
    competition's weapon and its gender is guessed. The details count rows and
    name no fencer."""
    from python.pipeline import source_consistency as sc
    from python.scrapers.evf_results import WEAPON_ABBR_MAP

    found: list[dict] = []
    declared: dict[str, int] = {}
    unknown: list[str] = []
    for r in rows:
        abbr = r.get("weapon_abbr")
        if abbr is None:
            continue  # a row from before SRC.CONS.07 carries no abbreviation
        if abbr not in WEAPON_ABBR_MAP:
            unknown.append(str(abbr))
        elif r.get("declared_weapon") not in (None, "?", weapon):
            declared[str(r["declared_weapon"])] = declared.get(str(r["declared_weapon"]), 0) + 1
    for said, n in sorted(declared.items()):
        found.append(
            {
                "kind": sc.WEAPON,
                "detail": f"{n} row(s) whose weapon_abbr says {weapon}; "
                f"their competition declared {said}; the abbreviation wins",
            }
        )
    if unknown:
        found.append(
            {
                "kind": sc.GENDER,
                "detail": f"{len(unknown)} row(s) with an unknown weapon_abbr "
                f"({', '.join(repr(a) for a in sorted(set(unknown)))}): "
                f"the competition's weapon is kept and the gender guessed {gender}",
            }
        )
    return found


def _refuse_two_sources(event: Mapping[str, Any], recs: list[dict]) -> None:
    seen: dict[tuple, str] = {}
    for r in recs:
        key = (r["weapon"], r["gender"], r["cats"][0])
        if key in seen:
            bracket = "/".join(str(k) for k in key)
            raise SourceRefused(
                "two_sources",
                f"Event {event.get('txt_code')!r} has two sources for one bracket "
                f"{bracket}: {seen[key]} and {r['url'] or r['uuid']}. "
                "A tournament holds one source bracket's N (ADR-105 §5.4); keep one URL. "
                "Nothing was written.",
                public=f"{REFUSAL_MEANING['two_sources']} {bracket}",
            )
        seen[key] = r["url"] or r["uuid"]
