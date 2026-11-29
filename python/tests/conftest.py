"""Fixtures shared by every test under python/tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def staging_writes_stay_in_the_test(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-119 G25: the 3-way diff and the staging report fall back to the
    repository's own doc/staging when they are given no folder, so a test that
    gave none rewrote a committed file. Both fallbacks now point at the test's
    own temporary folder; a test that names a folder is unaffected (P3.D13)."""
    from python.pipeline import md_writer, three_way_diff

    monkeypatch.setattr(three_way_diff, "_project_root", lambda: tmp_path)
    monkeypatch.setattr(md_writer, "DEFAULT_STAGING_DIR", tmp_path / "doc" / "staging")


@pytest.fixture(autouse=True)
def local_listing_files_stay_out_of_the_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The local files of a listing (python/pipeline/local_listings.py) name fencers
    and stay on the operator's computer. A test reads none of them: the folder is
    the test's own temporary folder (plan budapest-listings-from-screenshots rev 2)."""
    from python.pipeline import local_listings

    monkeypatch.setattr(local_listings, "ROOT", tmp_path / "local-inputs" / "ftl")


@pytest.fixture(autouse=True)
def the_checkouts_token_stays_out_of_the_test(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every Supabase token reader takes the checkout's .env before the environment
    (python/supabase_token.py, scripts/supabase-token.sh), so a test that sets or
    removes SUPABASE_ACCESS_TOKEN would be handed the real token instead, and send it
    wherever the test points. Here both readers, and every process a test starts,
    read a .env that does not exist; a module marked real_dotenv (the LOCAL = PROD
    check) reads the real one (ENVTOKEN.07)."""
    if request.node.get_closest_marker("real_dotenv") is None:
        monkeypatch.setenv("SUPABASE_TOKEN_ENV_FILE", str(tmp_path / "no-such.env"))


@pytest.fixture(autouse=True)
def the_api_key_stays_out_of_the_test(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The FTL_API reader takes the key of Fencing Time's Final Results API from
    the checkout's .env before the environment (python/scrapers/ftl_api.py), and a
    run names its reader with FTL_SOURCE. Here the reader reads a .env that does
    not exist and the environment holds none of the names, so a test that injects
    no response opens no reader and sends nothing to the real API (FTLAPI.09).

    A test marked old_reader reads through the old reader, as FTL_SOURCE=web_scrape
    does for one run on LOCAL. GitHub Actions refuses that variable, so such a test
    runs as on LOCAL there too."""
    monkeypatch.setenv("FTL_API_ENV_FILE", str(tmp_path / "no-such-api.env"))
    for name in ("FTL_API_KEY", "FTL_API_BASE", "FTL_SOURCE"):
        monkeypatch.delenv(name, raising=False)
    if request.node.get_closest_marker("old_reader") is not None:
        monkeypatch.setenv("FTL_SOURCE", "web_scrape")
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


@pytest.fixture(autouse=True)
def each_test_signs_in_to_ftl_afresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-119 G71: a refused FTL sign-in is remembered for the rest of the
    process, so one test's refusal would answer the next test's sign-in. Each
    test starts with no session, no refusal and no ledger (FTL.REFUSED.*,
    ADR-120), and with no pause between FTL requests (FTL.PACE.01 sets one).
    Without a token in the environment, no test can build CERT's ledger and
    reach the real CERT (the file reader already reads a .env that does not
    exist); a test that needs a token sets its own."""
    from python.scrapers.ftl_auth import reset_session_cache

    monkeypatch.setenv("FTL_PACE_SECONDS", "0")
    monkeypatch.delenv("SUPABASE_ACCESS_TOKEN", raising=False)
    reset_session_cache()
