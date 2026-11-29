"""GATE.ENV.05 (plan ftl-results-api-reader rev 14, Q24 A, I116): the stop message of a
recorded run names the environment of the run. The LOCAL proof of 29 Nov printed
"the rows are named on the CERT run's row" for a LOCAL run."""

from __future__ import annotations

import sys

import pytest

from python.pipeline import ingest_cli
from python.pipeline.promotion.cert_apply import GateBlocked


@pytest.mark.parametrize(("environment", "name"), [("local", "LOCAL"), ("cert", "CERT")])
def test_GATE_ENV_05_the_stop_message_names_the_environment(monkeypatch, capsys, environment, name):
    def _blocked(**_kw):
        raise GateBlocked("The gate blocks promote of PPW1-2026-2027: 2 precondition")

    monkeypatch.setattr(ingest_cli, "ingest_event_from_url", _blocked)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ingest_cli",
            "--flow",
            "ingest_domestic",
            "--event-code",
            "PPW1-2026-2027",
            "--season-end-year",
            "2027",
            "--from-url",
            "--record-run",
            environment,
            "--quiet",
        ],
    )
    with pytest.raises(SystemExit) as stop:
        ingest_cli.main()
    assert stop.value.code == 1
    assert f"(the rows are named on the {name} run's row)" in capsys.readouterr().err
