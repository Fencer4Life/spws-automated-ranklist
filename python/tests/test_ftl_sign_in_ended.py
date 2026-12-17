"""FTLAUTH.END.* — the sign-in to FencingTimeLive ended (ADR-130 §10, D6 A).

On 16 Dec 2026 the user ordered the removal of each stored e-mail and password
pair of FencingTimeLive. The sign-in function refuses each call, no variable
turns it on, and no workflow names the two secrets. Each read goes through the
FTL_API reader. The test values of this file are invented.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("reads", [None, "on", "off"])
@pytest.mark.parametrize("force", [False, True])
def test_FTLAUTH_END_01_the_sign_in_function_refuses_each_call(monkeypatch, reads, force):
    from python.scrapers import ftl_auth

    monkeypatch.setenv("FTL_USERNAME", "invented@example.test")
    monkeypatch.setenv("FTL_PASSWORD", "invented-value")
    if reads is None:
        monkeypatch.delenv("FTL_READS", raising=False)
    else:
        monkeypatch.setenv("FTL_READS", reads)

    def no_store():
        raise AssertionError("the ledger was asked")

    with (
        patch.object(ftl_auth, "_stores", no_store),
        patch.object(ftl_auth.httpx, "Client", side_effect=AssertionError("a client was made")),
        pytest.raises(ftl_auth.FtlAuthError, match="sign-in to FencingTimeLive ended") as e,
    ):
        with ftl_auth.get_authed_ftl_client(force_login=force):
            raise AssertionError("the sign-in gave a client")
    assert "nothing was sent" in str(e.value)
    assert "invented" not in str(e.value)


def test_FTLAUTH_END_02_no_workflow_names_the_two_secrets():
    named = [
        path.name
        for path in sorted((ROOT / ".github/workflows").glob("*.yml"))
        if "FTL_USERNAME" in path.read_text(encoding="utf-8")
        or "FTL_PASSWORD" in path.read_text(encoding="utf-8")
    ]
    assert named == []


def test_FTLAUTH_END_03_the_old_reader_cannot_open(monkeypatch):
    """One run on LOCAL can name the old reader (FTL_SOURCE=web_scrape). It
    stops when it opens, before a request."""
    from python.scrapers import ftl_auth, ftl_source

    monkeypatch.setenv("FTL_SOURCE", "web_scrape")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ftl_auth.FtlAuthError, match="sign-in to FencingTimeLive ended"):
        with ftl_source.open_reader():
            raise AssertionError("the old reader opened")


def test_FTLAUTH_END_04_the_reader_in_use_is_the_ftl_api_reader():
    from python.scrapers import ftl_source

    assert ftl_source.IN_USE == ftl_source.FINAL_RESULTS_API
    assert ftl_source.configured_source({}) == ftl_source.FINAL_RESULTS_API
