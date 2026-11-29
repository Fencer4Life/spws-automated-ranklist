"""LFILE.READ (plan budapest-listings-from-screenshots-2026-11-29.html rev 2, signed
29 Nov 2026): the reader of the local files of an event.

A listing of Fencing Time without the status Finished is absent from the Final
Results API (I79). Its rows come from a JSON file in
local-inputs/ftl/<the ID of the Tournament Events List>/ of this checkout, which
git ignores. The file holds the title of the listing, the URL of its results page
as the operator pasted it, and its rows. The names below are test names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.pipeline import local_listings
from python.pipeline.core.contract import SourceRefused
from python.pipeline.ir import SourceKind

SCHEDULE = "0123456789ABCDEF0123456789ABCDEF"
LISTING = "FEDCBA9876543210FEDCBA9876543210"
SECOND = "AAAABBBBCCCCDDDDEEEEFFFF00001111"
URL = f"https://www.fencingtimelive.com/events/results/{LISTING}"
ROWS = [
    {"place": 1, "name": "ALPHA Anna", "country": "HUN"},
    {"place": 2, "name": "BETA Ola", "country": "POL"},
    {"place": 3, "name": "GAMMA Eva", "country": "GER"},
    {"place": 3, "name": "DELTA Ida", "country": "ITA"},
]


def _write(root: Path, name: str, data: dict, schedule: str = SCHEDULE) -> Path:
    folder = root / schedule
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _file(title: str | None = "Vet-50 Women's Foil", url: str | None = URL) -> dict:
    data: dict = {"results": ROWS}
    if title is not None:
        data["title"] = title
    if url is not None:
        data["url"] = url
    return data


def test_LFILE_READ_01_one_file_gives_one_listing(tmp_path):
    _write(tmp_path, "vet50-womens-foil.json", _file())

    [listing] = local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert listing.title == "Vet-50 Women's Foil"
    assert listing.url == URL
    assert listing.uuid == LISTING
    assert listing.file == "vet50-womens-foil.json"
    assert listing.problems == []
    assert listing.parsed.source_kind == SourceKind.FILE_IMPORT
    assert listing.parsed.source_url == URL
    assert [(r.place, r.fencer_name, r.fencer_country) for r in listing.parsed.results] == [
        (1, "ALPHA Anna", "HUN"),
        (2, "BETA Ola", "POL"),
        (3, "GAMMA Eva", "GER"),
        (3, "DELTA Ida", "ITA"),
    ]


def test_LFILE_READ_02_no_folder_gives_no_listing(tmp_path):
    assert local_listings.read_folder(SCHEDULE, root=tmp_path) == []


def test_LFILE_READ_03_the_files_in_the_order_of_their_names(tmp_path):
    _write(tmp_path, "b.json", _file("Vet-60 Men's Epee", f"{URL[:-32]}{SECOND}"))
    _write(tmp_path, "a.json", _file("Vet-40 Men's Epee"))
    (tmp_path / SCHEDULE / "notes.txt").write_text("not a listing", encoding="utf-8")

    titles = [x.title for x in local_listings.read_folder(SCHEDULE, root=tmp_path)]

    assert titles == ["Vet-40 Men's Epee", "Vet-60 Men's Epee"]


def test_LFILE_READ_04_the_url_text_stays_as_written(tmp_path):
    """The stored URL text stays as the operator entered it (the user, 29 Nov:
    stay away from the URL text). Only the tournament ID is read from it."""
    pasted = f"https://fencingtimelive.com/events/view/{LISTING.lower()}#today"
    _write(tmp_path, "a.json", _file(url=pasted))

    [listing] = local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert listing.url == pasted
    assert listing.parsed.source_url == pasted
    assert listing.uuid == LISTING


def test_LFILE_READ_05_a_file_with_no_url_still_gives_its_rows(tmp_path):
    """The user's rule: unexpected source data is taken whole, with an error for
    the admin. The listing then has no URL to write."""
    _write(tmp_path, "x.json", _file(url=None))

    [listing] = local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert listing.url is None
    assert listing.parsed.source_url is None
    assert listing.uuid == "file:x"
    assert len(listing.parsed.results) == 4
    assert len(listing.problems) == 1
    assert "x.json" in listing.problems[0]
    assert "no URL" in listing.problems[0]


def test_LFILE_READ_06_a_url_with_no_tournament_id_is_refused(tmp_path):
    _write(tmp_path, "a.json", _file(url="https://www.fencingtimelive.com/events/results/"))

    with pytest.raises(SourceRefused) as refused:
        local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert refused.value.kind == "local_file"
    assert "a.json" in str(refused.value)


def test_LFILE_READ_07_a_file_with_no_title_is_refused(tmp_path):
    _write(tmp_path, "a.json", _file(title=None))

    with pytest.raises(SourceRefused) as refused:
        local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert refused.value.kind == "local_file"
    assert "a.json" in str(refused.value)


def test_LFILE_READ_08_two_files_of_one_tournament_are_refused(tmp_path):
    _write(tmp_path, "a.json", _file())
    _write(tmp_path, "b.json", _file())

    with pytest.raises(SourceRefused) as refused:
        local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert refused.value.kind == "local_file"
    assert "a.json" in str(refused.value) and "b.json" in str(refused.value)


def test_LFILE_READ_09_a_refusal_names_no_fencer(tmp_path):
    """A refusal prints in a public log (SourceRefused): it names the file, never a fencer."""
    _write(tmp_path, "a.json", _file(title=None))

    with pytest.raises(SourceRefused) as refused:
        local_listings.read_folder(SCHEDULE, root=tmp_path)

    assert all(row["name"] not in str(refused.value) for row in ROWS)


def test_LFILE_READ_10_the_folder_is_local_inputs_ftl_of_the_checkout():
    """The conftest points ROOT at the folder of each test, so no test reads a real file."""
    root = Path(__file__).resolve().parents[2]

    assert root / "local-inputs" / "ftl" == local_listings.DEFAULT_ROOT
    assert local_listings.DEFAULT_ROOT != local_listings.ROOT


def test_LFILE_READ_11_the_public_summary_of_the_refusal():
    refused = SourceRefused("local_file", "The local file a.json has no title of its listing.")

    assert refused.summary == "a local file of a listing cannot be read"


# ---------------------------------------------------------------------------
# LFILE.ROUTE · the international route reads the API and the files in one run
# ---------------------------------------------------------------------------

FILE_ID = "9C" * 16
FILE_URL = f"https://www.fencingtimelive.com/events/results/{FILE_ID}"
FILE_ROWS = [
    {"place": 1, "name": "EPSILON Ula", "country": "HUN"},
    {"place": 2, "name": "ZETA Iga", "country": "POL"},
]


def _route(tmp_path, monkeypatch, files: dict[str, dict], event: dict | None = None):
    """read_brackets of the test event, with the fake Final Results API of
    test_ftl_api_reader and the local files in a temporary folder."""
    from unittest.mock import patch

    from python.pipeline import international_sources as src
    from python.scrapers import ftl_source
    from python.tests.test_ftl_api_reader import SABRE_ELSEWHERE, SCHEDULE, Api, T, _reader

    for name, data in files.items():
        _write(tmp_path, name, data, schedule=T)
    monkeypatch.setattr(local_listings, "ROOT", tmp_path)
    api = Api()
    with patch.object(ftl_source, "open_reader", return_value=_reader(api)):
        recs, kept, skipped = src.read_brackets(event or SABRE_ELSEWHERE, [SCHEDULE])
    return api, recs, kept, skipped


def _one(title: str, url: str | None = FILE_URL, rows: list | None = None) -> dict:
    data: dict = {"title": title, "results": FILE_ROWS if rows is None else rows}
    if url is not None:
        data["url"] = url
    return data


def test_LFILE_ROUTE_01_one_run_reads_the_api_and_the_files(tmp_path, monkeypatch):
    from python.tests.test_ftl_api_reader import U_V2, U_W3

    api, recs, kept, _ = _route(
        tmp_path, monkeypatch, {"w60-epee.json": _one("Vet-60 Womens Epee")}
    )

    assert [r["uuid"] for r in recs] == [U_V2, U_W3, FILE_ID]
    rec = recs[-1]
    assert (rec["weapon"], rec["gender"], rec["cats"], rec["count"]) == ("EPEE", "F", ["V3"], 2)
    assert rec["url"] == FILE_URL
    assert rec["source"] == local_listings.SOURCE
    assert rec["file"] == "w60-epee.json"
    assert rec["has_de"] is True
    assert rec["finished"] is True
    base = rec["_base"]
    assert base.source_kind == SourceKind.FILE_IMPORT
    assert base.source_url == FILE_URL
    assert base.tournament_name == "Vet-60 Womens Epee"
    assert base.raw_pool_size == 2
    assert [k["uuid"] for k in kept] == [U_V2, U_W3]  # the Tournament Events List only
    assert all(FILE_ID not in str(p) for p in api.paths)  # no request for the ID of the file


def test_LFILE_ROUTE_02_the_files_do_not_change_the_tournament_events_list(tmp_path, monkeypatch):
    """The schedule that the run record hashes is the list of Fencing Time. Thus
    the daily close (read_schedule, with no local files) hashes it alike."""
    _, _, kept_with, skipped_with = _route(
        tmp_path / "with", monkeypatch, {"a.json": _one("Vet-60 Womens Epee")}
    )
    _, _, kept_without, skipped_without = _route(tmp_path / "without", monkeypatch, {})

    assert kept_with == kept_without
    assert skipped_with == skipped_without


def test_LFILE_ROUTE_03_the_listing_of_the_api_wins_over_a_file(tmp_path, monkeypatch):
    """Q3 A: the API gives a listing that a file holds too. The run reads the API
    listing, does not read the file, and names the file."""
    from python.tests.test_ftl_api_reader import RESULTS, U_V2, U_W3

    _, recs, _, _ = _route(
        tmp_path, monkeypatch, {"old.json": _one("Vet-50 Mens Epee", url=RESULTS + U_V2)}
    )

    assert [r["uuid"] for r in recs] == [U_V2, U_W3]
    assert recs[0]["_base"].source_kind == SourceKind.FTL
    assert recs[0]["superseded_file"] == "old.json"


@pytest.mark.parametrize("title", ["Vet-40-50 Mens Epee", "Open Championship of the City"])
def test_LFILE_ROUTE_04_a_file_must_name_one_age_category(tmp_path, monkeypatch, title):
    with pytest.raises(SourceRefused) as refused:
        _route(tmp_path, monkeypatch, {"a.json": _one(title)})

    assert refused.value.kind == "local_file"
    assert "a.json" in str(refused.value)


def test_LFILE_ROUTE_05_a_file_of_a_weapon_of_a_second_event_is_not_read(tmp_path, monkeypatch):
    """Q14 A: a listing of a weapon that a second event on the same URL names
    belongs to that event, from the API or from a file."""
    from python.tests.test_ftl_api_reader import EVENT

    event = {**EVENT, "weapons_of_others": ["SABRE"]}
    _, recs, _, _ = _route(tmp_path, monkeypatch, {"a.json": _one("Vet-60 Mens Sabre")}, event)

    assert FILE_ID not in [r["uuid"] for r in recs]


def test_LFILE_ROUTE_06_the_run_record_names_the_file_listing(tmp_path, monkeypatch):
    """The run record keeps the file listing as a listing of the run, with its URL
    and its hash, so promote compares it (ADR-108 §6). An API listing has no source key."""
    from python.pipeline.promotion.run_record import ListingLog, listing_sha256

    _, recs, _, _ = _route(tmp_path, monkeypatch, {"a.json": _one("Vet-60 Womens Epee")})
    log = ListingLog()
    for rec in recs:
        log.add_round(rec, {"status": "committed", "commit_cats": rec["cats"]})

    api_entry, _, file_entry = log.rounds
    assert "source" not in api_entry
    assert file_entry["source"] == local_listings.SOURCE
    assert file_entry["file"] == "a.json"
    assert file_entry["url"] == FILE_URL
    assert file_entry["sha256"] == listing_sha256(
        "Vet-60 Womens Epee", FILE_ID, True, recs[-1]["_base"].results
    )


def test_LFILE_ROUTE_07_a_file_with_no_url_gives_its_rows_and_a_problem(tmp_path, monkeypatch):
    _, recs, _, _ = _route(tmp_path, monkeypatch, {"x.json": _one("Vet-60 Womens Epee", url=None)})

    rec = recs[-1]
    assert rec["uuid"] == "file:x"
    assert rec["url"] is None
    assert rec["count"] == 2
    assert rec["problems"]
    assert "x.json" in rec["problems"][0]


# ---------------------------------------------------------------------------
# LFILE.NOTE and LFILE.STOP · the recorded run (cert_apply.ingest_recorded)
# ---------------------------------------------------------------------------


class _Notifier:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warning(self, message: str) -> None:
        self.warnings.append(message)


def _api_rec(uuid: str, **extra) -> dict:
    return {"name": "Vet-50 Mens Epee", "uuid": uuid, **extra}


def _file_rec(**extra) -> dict:
    return {
        "name": "Vet-60 Womens Epee",
        "uuid": FILE_ID,
        "source": local_listings.SOURCE,
        "file": "a.json",
        **extra,
    }


def test_LFILE_NOTE_01_telegram_gets_an_error_for_a_file_with_no_url():
    from types import SimpleNamespace

    from python.pipeline.promotion import cert_apply

    problem = "The local file x.json (Vet-60 Womens Epee) has no URL of its results page."
    read = SimpleNamespace(listings=[_api_rec("A" * 32), _file_rec(problems=[problem])])
    notifier = _Notifier()

    cert_apply._send_file_notes("PEW9ef-2026-2027", read, notifier)

    assert len(notifier.errors) == 1
    assert "PEW9ef-2026-2027" in notifier.errors[0]
    assert problem in notifier.errors[0]
    assert notifier.warnings == []


def test_LFILE_NOTE_02_telegram_names_a_file_that_the_api_replaces():
    """Q3 A: the run reads the API listing, does not read the file, and Telegram names the file."""
    from types import SimpleNamespace

    from python.pipeline.promotion import cert_apply

    read = SimpleNamespace(listings=[_api_rec("A" * 32, superseded_file="old.json")])
    notifier = _Notifier()

    cert_apply._send_file_notes("PEW9ef-2026-2027", read, notifier)

    assert notifier.errors == []
    assert len(notifier.warnings) == 1
    assert "old.json" in notifier.warnings[0]
    assert "Vet-50 Mens Epee" in notifier.warnings[0]


class _Runs:
    def __init__(self, last: dict | None) -> None:
        self.last = last
        self.asked: list[tuple[str, str]] = []

    def last_finished_run(self, event_code: str, environment: str) -> dict | None:
        self.asked.append((event_code, environment))
        return self.last


def _last(rounds: list[dict]) -> dict:
    return {"id_ingest_run": 41, "jsonb_listings": {"rounds": rounds}}


def test_LFILE_STOP_01_a_run_without_the_files_of_the_last_run_stops(capsys):
    """I121: the apply deletes each tournament that the plan does not name (ADR-119
    §3 b). A run without the files of the last run would delete their tournaments."""
    from types import SimpleNamespace

    from python.pipeline.promotion import cert_apply

    runs = _Runs(
        _last(
            [{**_file_rec(), "status": "committed"}, {**_api_rec("A" * 32), "status": "committed"}]
        )
    )
    read = SimpleNamespace(listings=[_api_rec("A" * 32)])
    notifier = _Notifier()

    with pytest.raises(cert_apply.LocalFilesAbsent) as stopped:
        cert_apply._refuse_absent_files("PEW9ef-2026-2027", read, runs, notifier, "CERT")

    assert runs.asked == [("PEW9ef-2026-2027", "cert")]
    message = str(stopped.value)
    assert "a.json" in message
    assert "Vet-60 Womens Epee" in message
    assert "Nothing was written" in message
    assert notifier.errors == [message]
    assert stopped.value.reported is True
    assert message in capsys.readouterr().out


@pytest.mark.parametrize(
    "now",
    [
        [_api_rec("A" * 32), _file_rec()],  # the run has the file
        [_api_rec("A" * 32), _api_rec(FILE_ID)],  # the API gives the listing now (Q3 A)
    ],
)
def test_LFILE_STOP_02_a_run_that_reads_each_listing_of_the_files_goes_on(now):
    from types import SimpleNamespace

    from python.pipeline.promotion import cert_apply

    runs = _Runs(_last([{**_file_rec(), "status": "committed"}]))
    notifier = _Notifier()

    cert_apply._refuse_absent_files(
        "PEW9ef-2026-2027", SimpleNamespace(listings=now), runs, notifier, "LOCAL"
    )

    assert runs.asked == [("PEW9ef-2026-2027", "local")]
    assert notifier.errors == []


@pytest.mark.parametrize("last", [None, _last([{**_api_rec("A" * 32), "status": "committed"}])])
def test_LFILE_STOP_03_no_stop_when_the_last_run_read_no_file(last):
    from types import SimpleNamespace

    from python.pipeline.promotion import cert_apply

    cert_apply._refuse_absent_files(
        "PEW9ef-2026-2027", SimpleNamespace(listings=[]), _Runs(last), _Notifier(), "CERT"
    )


def test_LFILE_STOP_04_the_connector_reads_the_last_finished_run_of_the_event():
    from unittest.mock import MagicMock

    from python.pipeline.db_connector import DbConnector

    sb = MagicMock()
    query = sb.table.return_value.select.return_value
    chain = (
        query.eq.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value
    )
    chain.execute.return_value.data = [{"id_ingest_run": 41, "jsonb_listings": {"rounds": []}}]

    got = DbConnector(sb).last_finished_run("PEW9ef-2026-2027", "cert")

    assert got == {"id_ingest_run": 41, "jsonb_listings": {"rounds": []}}
    sb.table.assert_called_with("tbl_ingest_run")
    query.eq.assert_called_with("txt_event_code", "PEW9ef-2026-2027")
    query.eq.return_value.eq.assert_called_with("txt_environment", "cert")
    query.eq.return_value.eq.return_value.eq.assert_called_with("txt_status", "FINISHED")
    query.eq.return_value.eq.return_value.eq.return_value.order.assert_called_with(
        "id_ingest_run", desc=True
    )


def test_LFILE_STOP_05_the_recorded_run_stops_before_it_opens_a_run(monkeypatch):
    """The stop comes after the read and before the run record opens: nothing is written."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from python.pipeline import ingest_cli
    from python.pipeline.promotion import cert_apply

    read = SimpleNamespace(listings=[_api_rec("A" * 32)])
    monkeypatch.setattr(cert_apply, "require_gate", lambda _env: None)
    monkeypatch.setattr(ingest_cli, "read_event", lambda *a, **k: read)
    monkeypatch.setattr(cert_apply, "_refuse_a_taken_code", lambda *a, **k: None)
    db = MagicMock()
    db.last_finished_run.return_value = _last([{**_file_rec(), "status": "committed"}])

    with pytest.raises(cert_apply.LocalFilesAbsent):
        cert_apply.ingest_recorded(
            {"txt_code": "PEW9ef-2026-2027", "id_event": 9},
            "PEW9ef-2026-2027",
            2027,
            "https://www.fencingtimelive.com/tournaments/eventSchedule/" + "B" * 32,
            None,
            db=db,
            environment="cert",
        )

    db.open_ingest_run.assert_not_called()
    db.set_event_url_event.assert_not_called()


# ---------------------------------------------------------------------------
# LFILE.PROMOTE · promote reads the same files (ADR-108 §6)
# ---------------------------------------------------------------------------


def _listings(tmp_path, monkeypatch, files: dict[str, dict]) -> dict:
    """The listings of a run record: the read of the route, as the run logs it."""
    from python.pipeline.promotion.run_record import ListingLog

    _, recs, kept, skipped = _route(tmp_path, monkeypatch, files)
    log = ListingLog()
    log.add_schedule(kept, skipped)
    for rec in recs:
        log.add_round(rec, {"status": "committed", "commit_cats": rec["cats"]})
    return log.listings()


def test_LFILE_PROMOTE_01_the_same_files_give_no_difference(tmp_path, monkeypatch):
    from python.pipeline.promotion.replay import source_differences

    files = {"a.json": _one("Vet-60 Womens Epee")}
    cert = _listings(tmp_path / "cert", monkeypatch, files)
    prod = _listings(tmp_path / "prod", monkeypatch, files)

    assert source_differences(cert, prod) == []


def test_LFILE_PROMOTE_02_promote_with_no_file_stops(tmp_path, monkeypatch):
    """A workflow of GitHub Actions does not hold the files: promote stops, because
    a listing of the CERT run is not found now."""
    from python.pipeline.promotion.replay import source_differences

    cert = _listings(tmp_path / "cert", monkeypatch, {"a.json": _one("Vet-60 Womens Epee")})
    prod = _listings(tmp_path / "prod", monkeypatch, {})

    assert source_differences(cert, prod) == [
        "Vet-60 Womens Epee: read by the CERT run, not found now."
    ]


def test_LFILE_PROMOTE_03_a_changed_file_stops_promote(tmp_path, monkeypatch):
    from python.pipeline.promotion.replay import source_differences

    cert = _listings(tmp_path / "cert", monkeypatch, {"a.json": _one("Vet-60 Womens Epee")})
    changed = _one(
        "Vet-60 Womens Epee", rows=[FILE_ROWS[1] | {"place": 1}, FILE_ROWS[0] | {"place": 2}]
    )
    prod = _listings(tmp_path / "prod", monkeypatch, {"a.json": changed})

    assert source_differences(cert, prod) == [
        "Vet-60 Womens Epee: the listing changed since the CERT run."
    ]


def test_LFILE_PROMOTE_04_the_plan_carries_the_url_text_of_the_file_to_prod():
    """The apply of promote takes url_results from the operation of each tournament
    (20261017000003_promote_apply_source_slots.sql), so PROD gets the same URL text."""
    from unittest.mock import MagicMock

    from python.pipeline.promotion.plan import RecordingConnector

    pasted = f"https://fencingtimelive.com/events/view/{FILE_ID.lower()}#today"
    prod = MagicMock()
    prod.fetch_event_tournaments.return_value = []
    recorder = RecordingConnector(prod, [], target="PROD")

    recorder.find_or_create_tournament(
        9, "EPEE", "F", "V3", "2026-11-15", "PEW", url_results=pasted
    )

    assert recorder.ops[-1]["op"] == "find_or_create_tournament"
    assert recorder.ops[-1]["url_results"] == pasted
