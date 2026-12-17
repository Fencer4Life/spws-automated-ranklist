"""DOM.API.* — the SPWS route reads FencingTimeLive through the reader contract.

Plan: doc/plans/ftl-results-api-reader-2026-11-27.html rev 8, step 6, signed by
the user in chat on 28 Nov 2026 ("the pipeline needs to work through the API",
issue I87). The route `ingest_cli._read_domestic` opens the reader of the run
(python/scrapers/ftl_source.py) and uses its operations. The rules of the route
do not change, so the two readers of one event give one plan: the same listings,
the same categories, the same counts, the same keep-rule verdicts and the same
hashes. The record of the old reader is FTLOLD.01 (test_ftl_old_reader_record.py).

DOM.API.05 is issue I77: one entry of the override file serves the two forms of
a name (the page gives the surname in capital letters, the API in title case).

The made form of the event comes from the saved pages of the repository: the
FTL_API reader gets the same entries and the same rows, in the form of the API.
No test sends a request.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from python.pipeline.promotion.lifecycle import is_not_final
from python.pipeline.promotion.run_record import canonical_name, listing_sha256, schedule_sha256
from python.tests.test_ftl_api_reader import Api, _reader
from python.tests.test_ftl_old_reader_record import (
    DATA_JSON,
    SCHED_ID,
    SCHEDULE,
    SCHEDULE_HTML,
    Pages,
    _kept,
)

EVENT = {"dt_start": "2025-10-25"}
CODE = "PPW9-2025-2026"


def _gender(name: str) -> str:
    upper = name.upper()
    if "MIKS" in upper:
        return "Mixed"
    return "Womens" if "KOBIE" in upper else "Mens"


def _split(name: str) -> tuple[str, str]:
    """A name of the page, "SURNAME Given", in the form of the API."""
    words = name.split()
    n = next((i for i, w in enumerate(words) if w != w.upper()), len(words))
    return " ".join(words[:n]).title(), " ".join(words[n:])


def made_api(*, pool_round: str | None = None) -> Api:
    """The saved event in the form of the API. `pool_round` names one kept
    listing that the API marks as a pool round of all participants."""
    from python.tools.scrape_ftl_event_urls import schedule_rows

    entries = [
        {
            "event_id": row["uuid"],
            "name": row["name"],
            "gender": "Mixed" if row["uuid"] == pool_round else _gender(row["name"]),
            "date": row["day"],
            "finished": row["finished"],
            "is_team": False,
        }
        for row in schedule_rows(SCHEDULE_HTML)
    ]
    fencers, results = [], []
    for i, row in enumerate(reversed(DATA_JSON)):  # the API has its own sequence
        last, first = _split(row["name"])
        fencers.append(
            {
                "competitor_id": str(i),
                "last_name": last,
                "first_name": first,
                "country": row["country"],
            }
        )
        results.append(
            {"competitor_id": str(i), "place": row["place"], "excluded": row["excluded"]}
        )
    bodies: dict = {f"/v2/tournaments/{SCHED_ID}/events": entries}
    # ADR-130 §2: a run reads the content of each final entry, also of an entry
    # that the name calls a pool round ("MIKST").
    for entry in entries:
        bodies[f"/v2/events/{entry['event_id']}/fencers"] = fencers
        bodies[f"/v2/events/{entry['event_id']}/results"] = results
    return Api(bodies)


def _read_with_api(api: Api, **kw):
    from python.pipeline import ingest_cli
    from python.scrapers import ftl_api

    reader = _reader(api, **kw)
    with patch.object(ftl_api, "open_api_reader", return_value=reader):
        return ingest_cli._read_domestic(EVENT, CODE, 2026, SCHEDULE + "#today"), reader


def _read_with_pages(monkeypatch):
    from python.pipeline import ingest_cli

    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        read = ingest_cli._read_domestic(EVENT, CODE, 2026, SCHEDULE + "#today")
    monkeypatch.delenv("FTL_SOURCE")
    return read, pages


def _plan(read) -> dict:
    """What the commit and the run record take from a read."""
    return {
        "kept": sorted((k["uuid"], canonical_name(k["name"])) for k in read.kept),
        "skipped": sorted(
            (s["uuid"], canonical_name(s["name"]), is_not_final(s.get("reason")))
            for s in read.skipped
        ),
        "schedule": schedule_sha256(read.kept, read.skipped),
        "listings": [
            (
                r["uuid"],
                r["url"],
                r["weapon"],
                r["gender"],
                tuple(r["cats"]),
                r["count"],
                r["has_de"],
                listing_sha256(r["name"], r["uuid"], r["has_de"], r["_base"].results),
            )
            for r in read.listings
        ],
        "decisions": [(d["status"], tuple(d.get("commit_cats") or ())) for d in read.decisions],
        "commit": [
            (
                r["_commit"]["parsed"].category_hint,
                r["_commit"]["parsed"].raw_pool_size,
                r["_commit"]["parsed"].organizer_hint,
                r["_commit"]["parsed"].source_url,
            )
            for r in read.listings
        ],
    }


def test_DOM_API_01_the_two_readers_of_one_event_give_one_plan(monkeypatch):
    by_page, _pages = _read_with_pages(monkeypatch)
    by_api, _reader_used = _read_with_api(made_api())

    assert len(by_api.listings) == 24
    assert _plan(by_api) == _plan(by_page)
    names = {r.fencer_name for r in by_api.listings[0]["_base"].results}
    assert names != {r.fencer_name for r in by_page.listings[0]["_base"].results}


def test_DOM_API_02_the_route_sends_the_requests_of_the_ftl_api_reader():
    """The Tournament Events List, then the fencers and the results of each
    final listing, and of each final entry that the name calls a pool round
    (ADR-130 §1: the name is a hint, and the content decides). The rows of an
    entry are read one time."""
    from python.tools.scrape_ftl_event_urls import parse_event_schedule

    api = made_api()
    _read, reader = _read_with_api(api)

    _listed, skipped = parse_event_schedule(SCHEDULE_HTML, with_skips=True)
    expected = [f"/v2/tournaments/{SCHED_ID}/events"]
    for k in [*_kept(), *skipped]:
        expected += [f"/v2/events/{k['uuid']}/fencers", f"/v2/events/{k['uuid']}/results"]
    assert api.paths == expected
    assert reader.sent == 1 + 2 * (24 + 3)


def test_DOM_API_03_the_field_gender_decides_nothing():
    """ADR-130 §1 supersedes the rule of 28 Nov 2026 ("gender Mixed is the pool
    round of all participants"). A listing with results whose field says Mixed
    is read and committed as each other listing. DOM.CV.01 to DOM.CV.04
    (test_content_route.py) show how the content finds the pool round."""
    marked = _kept()[0]["uuid"]
    read, _reader_used = _read_with_api(made_api(pool_round=marked))
    plain, _ = _read_with_api(made_api())

    listing = next(r for r in read.listings if r["uuid"] == marked)
    assert listing["has_de"] is True
    assert _plan(read) == _plan(plain)
    warned = [w["name"] for w in read.validation.warnings if w.get("hint") == "gender"]
    assert listing["name"] in warned  # the field is a hint: a warning for the administrator


def test_DOM_API_04_the_route_closes_the_reader_when_a_request_is_refused():
    from python.scrapers import ftl_api

    api = made_api()
    first = _kept()[0]["uuid"]
    api.bodies[f"/v2/events/{first}/results"] = (403, {"message": "Forbidden"})
    with pytest.raises(ftl_api.FtlApiError, match="Get Event Results: HTTP 403"):
        _read_with_api(api)
    assert api.requests and api.requests[-1].url.path.endswith(f"{first}/results")


@pytest.mark.parametrize("given", ["WZORCOWY Jan", "Wzorcowy Jan", "wzorcowy jan"])
def test_DOM_API_05_one_splitter_entry_serves_each_form_of_a_name(given):
    """I77: the splitter entries of the override file match a name in any case,
    as an identity entry does (Overrides.identity_for)."""
    from python.pipeline.types import SplitterOverrides

    so = SplitterOverrides(
        birth_year_overrides={"WZORCOWY Jan": 1965}, vcat_overrides={"Wzorcowy Jan": "V2"}
    )
    assert so.birth_year_for(given) == 1965
    assert so.vcat_for(given) == "V2"
    assert so.vcat_for("Przykładowy Jan") is None
    assert so.birth_year_for("Przykładowy Jan") is None


def test_DOM_API_06_the_split_stage_uses_a_splitter_entry_of_the_page_form():
    """I77 in the stage: the API gives title case, the entry has the page form."""
    from unittest.mock import MagicMock

    from python.pipeline.stages import s4_split_via_batch
    from python.pipeline.types import Overrides, SplitterOverrides
    from python.tests.test_pipeline_stages import _make_ctx, _make_parsed, _make_result

    results = [
        _make_result("Wzorcowy Jan", 1, birth_year=None, raw_age_marker="v0v1"),
        _make_result("Przykładowy Piotr", 2, birth_year=None, raw_age_marker="v0v1"),
    ]
    ovr = Overrides(
        splitter=SplitterOverrides(
            vcat_overrides={"WZORCOWY Jan": "V1"}, birth_year_overrides={"PRZYKŁADOWY Piotr": 1965}
        )
    )
    ctx = _make_ctx(parsed=_make_parsed(results=results), overrides=ovr)
    ctx.is_combined_pool = True
    db = MagicMock()
    db.call_age_categories_batch.return_value = {1965: "V3"}

    s4_split_via_batch(ctx, db)

    assert db.call_age_categories_batch.call_args[0][0] == [1965]
    assert ctx.splits is not None
    assert [r.fencer_name for r in ctx.splits["V1"]] == ["Wzorcowy Jan"]
    assert [r.fencer_name for r in ctx.splits["V3"]] == ["Przykładowy Piotr"]


# ---------------------------------------------------------------------------
# PZSZ.API.01–02 · the PZSz route (plan rev 8, step 7)
# ---------------------------------------------------------------------------

PZSZ_EVENT = {"dt_start": "2025-10-25", "id_pzsz_event": 7}
PZSZ_CODE = "PZSZ9-2025-2026"


def _start_lists() -> dict:
    """A stored version of the PZSz start data for each weapon and gender of the
    saved event (ADR-112): promote's plan gives these, and the route reads no page
    of pzszerm.pl."""
    from types import SimpleNamespace

    from python.pipeline import ingest_cli

    pairs = {ingest_cli._pzsz_weapon_gender(k["name"]) for k in _kept()}
    return {pair: SimpleNamespace(starters=[]) for pair in pairs if pair}


def _read_pzsz_with_api(api: Api):
    from python.pipeline import ingest_cli
    from python.scrapers import ftl_api

    with patch.object(ftl_api, "open_api_reader", return_value=_reader(api)):
        return ingest_cli._read_pzsz(
            PZSZ_EVENT, PZSZ_CODE, 2026, SCHEDULE, db=None, pzsz_start_lists=_start_lists()
        )


def test_PZSZ_API_01_the_two_readers_of_one_pzsz_event_give_one_plan(monkeypatch):
    from python.pipeline import ingest_cli

    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    pages = Pages()
    with patch("python.scrapers.ftl_auth.get_authed_ftl_client", lambda *a, **k: pages):
        by_page = ingest_cli._read_pzsz(
            PZSZ_EVENT, PZSZ_CODE, 2026, SCHEDULE, db=None, pzsz_start_lists=_start_lists()
        )
    monkeypatch.delenv("FTL_SOURCE")
    by_api = _read_pzsz_with_api(made_api())

    assert len(by_api.listings) == 24
    assert _plan(by_api) == _plan(by_page)
    assert [r["start_list_sha256"] for r in by_api.listings] == [
        r["start_list_sha256"] for r in by_page.listings
    ]
    assert {r["_commit"]["parsed"].organizer_hint for r in by_api.listings} == {"PZSz"}


def test_PZSZ_API_02_the_pzsz_route_sends_the_requests_of_the_ftl_api_reader():
    from python.tools.scrape_ftl_event_urls import parse_event_schedule

    api = made_api()
    _read_pzsz_with_api(api)

    _listed, skipped = parse_event_schedule(SCHEDULE_HTML, with_skips=True)
    expected = [f"/v2/tournaments/{SCHED_ID}/events"]
    for k in [*_kept(), *skipped]:  # ADR-130 §2: each final entry is read
        expected += [f"/v2/events/{k['uuid']}/fencers", f"/v2/events/{k['uuid']}/results"]
    assert api.paths == expected
