"""The run record, the gate of the promote and Telegram read the report of the
content validation (ADR-130 §8).

RUN.CV.05–07  a recorded run: a finding fails the run with its report, and
              Telegram gets the summary
GATE.CV.*     the gate refuses a run with an open finding, and compares the
              write with the read (check C10)
PROMOTE.CV.*  the plan of the promote stops at a finding

Each name of a fencer is invented.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from python.pipeline import content_validation as cv
from python.pipeline.promotion import gate as g
from python.tests.cert_apply_fakes import cert_state, recorded
from python.tests.test_promotion_gate import _checks, _eval, _kinds, _run

SCHEDULE = (
    "https://www.fencingtimelive.com/tournaments/eventSchedule/ABCDEF0123456789ABCDEF0123456789"
)
URL = "https://www.fencingtimelive.com/events/results/"
CODE = "MSW-2026-2027"
NAMES = [f"Wymyślony{c} Jan" for c in "abcdef"]


def _entry(uuid, name, places, *, country="POL"):
    rows = tuple(
        cv.Row(name=n, place=p, place_text=str(p), country=country)
        for n, p in zip(NAMES, places, strict=False)
    )
    return cv.Entry(
        uuid=uuid,
        name=name,
        url=URL + uuid,
        weapon="EPEE",
        gender="M",
        categories=("V2",),
        rows=rows,
    )


def _report(*, finding: bool):
    """One entry of six fencers: the places of a pool round (a finding after
    the event), or the places of a direct elimination."""
    places = [1, 2, 3, 4, 5, 6] if finding else [1, 2, 3, 3, 5, 6]
    return cv.validate([_entry("X1", "V2 Men's épée", places)], event_over=True)


def _db():
    db = MagicMock()
    db.find_event_by_code.return_value = {
        "id_event": 77,
        "txt_code": CODE,
        "url_event": SCHEDULE,
        "dt_start": "2026-10-09",
        "dt_end": "2026-10-17",
    }
    db.open_ingest_run.return_value = 5
    db.finish_ingest_run.return_value = {}
    return cert_state(db)


def _ingest(db, report, notifier, order):
    from python.pipeline import ingest_cli

    def read(_event, _urls, *, finality=None, reports: list | None = None):
        assert reports is not None
        reports.append(report)
        return [], [], []

    with (
        patch("python.pipeline.international_sources.read_brackets", side_effect=read),
        patch("python.pipeline.ingest_cli._fire_staging_report", return_value=None),
        patch("python.pipeline.ingest_cli._after_event_run"),
        recorded(order=order),
    ):
        return ingest_cli.ingest_event_from_url(
            event_code=CODE, season_end_year=2027, db=db, record_run="cert", notifier=notifier
        )


# ---------------------------------------------------------------------------
# RUN.CV · a recorded run
# ---------------------------------------------------------------------------


def test_RUN_CV_05_a_recorded_run_with_a_finding_fails_with_its_report_and_writes_nothing():
    db, notifier, order = _db(), MagicMock(), []
    with pytest.raises(cv.ContentFindings):
        _ingest(db, _report(finding=True), notifier, order)

    db.open_ingest_run.assert_called_once()
    db.finish_ingest_run.assert_not_called()
    assert "apply" not in order
    _run_id, error, listings = db.fail_ingest_run.call_args.args
    assert error.startswith("ContentFindings")
    assert listings["refusal"]["kind"] == "content"
    assert "Wymyślony" not in listings["refusal"]["public"]
    assert [f["check"] for f in listings["content_validation"]["findings"]] == ["C3"]


def test_RUN_CV_06_telegram_gets_the_summary_and_each_finding_and_no_name_of_a_fencer():
    db, notifier, order = _db(), MagicMock(), []
    with pytest.raises(cv.ContentFindings):
        _ingest(db, _report(finding=True), notifier, order)

    (text,) = notifier.error.call_args.args
    assert CODE in text and "CERT" in text
    assert "[C3]" in text and "V2 Men's épée" in text
    assert "nothing was written" in text.lower()
    assert "Wymyślony" not in text


def test_RUN_CV_07_a_run_with_warnings_only_says_so_on_telegram_and_goes_on():
    report = cv.validate(
        [
            cv.Entry(
                uuid="X1",
                name="V2 Men's épée",
                url=URL + "X1",
                weapon="EPEE",
                gender="M",
                categories=("V2",),
                rows=_entry("X1", "x", [1, 2, 3, 3, 5, 6]).rows,
                hints={"gender": "Mixed", "weapon": "Foil", "age": None},
            )
        ],
        event_over=True,
    )
    db, notifier, order = _db(), MagicMock(), []
    _ingest(db, report, notifier, order)

    db.fail_ingest_run.assert_not_called()
    texts = [c.args[0] for c in notifier.warning.call_args_list]
    said = next(t for t in texts if "Content validation" in t)
    assert CODE in said and "Warnings: 3" in said
    assert "1 gender" in said and "1 weapon" in said and "1 age" in said
    errors = [c.args[0] for c in notifier.error.call_args_list]
    assert not any("content validation" in e.lower() for e in errors)


def test_RUN_CV_08_a_run_with_no_warning_sends_no_message_about_the_content():
    db, notifier, order = _db(), MagicMock(), []
    _ingest(db, _report(finding=False), notifier, order)
    texts = [c.args[0] for c in [*notifier.warning.call_args_list, *notifier.info.call_args_list]]
    assert not any("Content validation" in t for t in texts)


# ---------------------------------------------------------------------------
# GATE.CV · the gate of the promote
# ---------------------------------------------------------------------------

INTL = "PEW9e-2026-2027"
T_URL = URL + "K1"


def _intl_run(report_entries, *, findings=(), status="FINISHED", refusal=None, rows=None):
    run = _run(txt_event_code=INTL, txt_status=status)
    listings = run["jsonb_listings"]
    listings["rounds"] = [
        {
            "name": "V2 Men's épée",
            "uuid": "K1",
            "url": T_URL,
            "status": "committed",
            "rows": rows if rows is not None else [[1, NAMES[0]], [2, NAMES[1]], [3, NAMES[2]]],
            "outcome": {
                "skipped": False,
                "tournaments": [{"category": "V2", "n": 3}],
                "faults": [],
            },
            "identity": {"created": [], "reconciled": [], "conflicts": [], "pending": []},
        }
    ]
    listings["content_validation"] = {
        "entries": report_entries,
        "findings": list(findings),
        "warnings": [],
        "summary": {},
    }
    if refusal:
        listings["refusal"] = refusal
    return run


def _kept_entry(**over):
    entry = {
        "uuid": "K1",
        "name": "V2 Men's épée",
        "url": T_URL,
        "kind": cv.RESULTS,
        "state": cv.KEPT,
        "placed": 3,
        "pol": [NAMES[0], NAMES[1]],
    }
    entry.update(over)
    return entry


def _stored(results=None, n=3, url=T_URL):
    return [
        {
            "tournament": "PEW9e-V2-M-EPEE-2026-2027",
            "url": url,
            "category": "V2",
            "n": n,
            "order": None,
            "results": results
            if results is not None
            else [
                {"scraped_name": NAMES[0], "place": 1, "id_fencer": 1},
                {"scraped_name": NAMES[1], "place": 2, "id_fencer": 3},
            ],
        }
    ]


def _content(result):
    return [(f.kind, f.check) for f in result.findings if f.check.startswith("content.")]


def test_GATE_CV_01_a_run_that_stopped_at_a_finding_blocks_with_the_kind_content():
    finding = {"check": "C3", "uuid": "K1", "name": "V2 Men's épée", "text": "the text of C3"}
    run = _intl_run(
        [],
        findings=[finding],
        status="FAILED",
        refusal={"listing": None, "kind": "content", "message": "m", "public": "p"},
    )
    result = _eval(run=run, checks=_checks(event=INTL, stored=[]))
    assert (g.CONTENT, "content.finding") in _kinds(result)
    assert not result.passed
    text = next(f.message for f in result.findings if f.check == "content.finding")
    assert "the text of C3" in text and "event form of Admin" in text
    # The precondition "the run is FAILED" is not said a second time.
    assert (g.PRECONDITION, "run.finished") not in _kinds(result)


def test_GATE_CV_02_a_finished_run_with_an_open_finding_blocks_too():
    finding = {"check": "C5", "uuid": "K1", "name": "V2 Men's épée", "text": "the text of C5"}
    run = _intl_run([_kept_entry()], findings=[finding])
    result = _eval(run=run, checks=_checks(event=INTL, stored=_stored()))
    assert _content(result) == [(g.CONTENT, "content.finding")]


def test_GATE_CV_03_the_write_equals_the_read_gives_no_finding():
    result = _eval(run=_intl_run([_kept_entry()]), checks=_checks(event=INTL, stored=_stored()))
    assert _content(result) == []
    assert result.passed


def test_GATE_CV_04_a_kept_entry_with_a_pol_row_and_no_tournament_is_a_finding():
    result = _eval(run=_intl_run([_kept_entry()]), checks=_checks(event=INTL, stored=[]))
    assert (g.CONTENT, "content.entry_without_tournament") in _kinds(result)
    assert not result.passed


def test_GATE_CV_05_a_pol_row_with_no_result_is_a_finding_and_a_fold_of_the_name_is_none():
    one = [{"scraped_name": NAMES[0].upper(), "place": 1, "id_fencer": 1}]
    result = _eval(
        run=_intl_run([_kept_entry()]), checks=_checks(event=INTL, stored=_stored(results=one))
    )
    assert _content(result) == [(g.CONTENT, "content.pol_row_without_result")]
    text = result.findings[-1].message
    assert "1 of 2" in text and "V2 Men's épée" in text


def test_GATE_CV_06_two_tournaments_for_one_international_entry_is_a_finding():
    stored = [*_stored(), {**_stored()[0], "tournament": "PEW9e-V3-M-EPEE-2026-2027"}]
    result = _eval(run=_intl_run([_kept_entry()]), checks=_checks(event=INTL, stored=stored))
    assert (g.CONTENT, "content.entry_with_two_tournaments") in _kinds(result)


def test_GATE_CV_07_n_differs_from_the_placed_fencers_of_the_entry_is_a_finding():
    result = _eval(
        run=_intl_run([_kept_entry(placed=4)]), checks=_checks(event=INTL, stored=_stored())
    )
    assert (g.CONTENT, "content.n") in _kinds(result)


def test_GATE_CV_08_a_kept_entry_with_no_pol_row_has_no_tournament_and_that_is_no_finding():
    """A source bracket with no fencer of ours is not stored (ADR-119 G62 A)."""
    result = _eval(run=_intl_run([_kept_entry(pol=[])]), checks=_checks(event=INTL, stored=[]))
    assert _content(result) == []


def test_GATE_CV_09_a_pool_round_and_an_entry_with_no_place_are_not_compared():
    entries = [
        _kept_entry(),
        _kept_entry(uuid="P1", url=URL + "P1", kind=cv.POOL_ROUND, state=cv.POOL_ROUND, pol=[]),
        _kept_entry(uuid="N1", url=URL + "N1", kind=cv.NO_PLACE, state=cv.NO_PLACE, pol=[]),
    ]
    result = _eval(run=_intl_run(entries), checks=_checks(event=INTL, stored=_stored()))
    assert _content(result) == []


def test_GATE_CV_10_a_domestic_run_is_compared_by_its_tournaments_only():
    """A domestic listing gives a tournament for each age category, and each
    fencer is of ours: only "a kept entry has a tournament" holds for it."""
    run = _run()
    run["jsonb_listings"]["content_validation"] = {
        "entries": [
            _kept_entry(uuid="U1", url=run["jsonb_listings"]["rounds"][0]["url"], placed=2)
        ],
        "findings": [],
        "warnings": [],
        "summary": {},
    }
    assert _content(_eval(run=run)) == []
    assert (g.CONTENT, "content.entry_without_tournament") in _kinds(
        _eval(run=run, checks=_checks(stored=[]))
    )


def test_GATE_CV_11_a_run_of_before_the_content_validation_has_no_report_and_no_finding():
    assert _content(_eval()) == []


# ---------------------------------------------------------------------------
# PROMOTE.CV · the plan of the promote
# ---------------------------------------------------------------------------


def test_PROMOTE_CV_01_a_finding_in_the_plan_of_the_promote_is_a_refusal_of_the_plan():
    """The promote reads the source again. A finding there stops the promote
    before a write on PROD."""
    from python.pipeline.promotion import replay

    def plan(*_a, **_k):
        raise cv.ContentFindings(_report(finding=True))

    with pytest.raises(replay.PromoteRefused) as e:
        replay.planned(plan)
    assert e.value.kind == "plan"
    assert "[content]" in str(e.value) and "C3" in str(e.value)
