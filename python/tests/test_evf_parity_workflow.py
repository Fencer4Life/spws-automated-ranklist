"""EVFCHK.46–48 — the workflow, the commit script and the handbook page of the EVF check (FR-207)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, cast

import yaml

from python.pipeline.evf_parity_record import OUTCOMES
from python.pipeline.evf_parity_sweep import (
    EXIT_DAMAGED_RECORD,
    EXIT_FAILED_READ,
    EXIT_NOT_SENT,
)

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "evf-parity-sweep.yml"
SCRIPT = ROOT / "scripts" / "commit-check-records.sh"
PAGE = ROOT / "doc" / "handbook" / "subsystems" / "evf_parity_sweep.html"
INPUTS = ("max_age_days", "accept_event", "difference", "reopen_event")


def _spec() -> dict[Any, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _inputs() -> dict[str, Any]:
    spec = _spec()
    return cast(dict, spec.get("on", spec.get(True)))["workflow_dispatch"]["inputs"]


def _steps() -> list[dict[str, Any]]:
    return _spec()["jobs"]["parity-sweep"]["steps"]


def _step(step_id: str) -> dict[str, Any]:
    [step] = [s for s in _steps() if s.get("id") == step_id]
    return step


def test_EVFCHK_46_the_workflow_has_the_scope_the_inputs_and_the_rights():
    spec = _spec()
    assert tuple(_inputs()) == INPUTS
    assert _inputs()["max_age_days"]["default"] == "21"
    assert spec["permissions"] == {"contents": "read"}
    assert spec["jobs"]["parity-sweep"]["permissions"] == {"contents": "write"}
    [checkout] = [s for s in _steps() if "actions/checkout" in s.get("uses", "")]
    assert checkout["with"]["ref"] == "main"


def _examine(**env: str) -> int:
    full = {
        "PATH": os.environ["PATH"],
        "MAX_AGE_DAYS": "21",
        "ACCEPT_EVENT": "",
        "DIFFERENCE": "",
        "REOPEN_EVENT": "",
    }
    return subprocess.run(
        ["bash", "-e", "-c", _step("examine")["run"]],
        env=full | env,
        capture_output=True,
        timeout=30,
    ).returncode


def test_EVFCHK_46_a_step_examines_each_input():
    assert _examine() == 0
    assert _examine(ACCEPT_EVENT="PEW5efs-2098-2099", DIFFERENCE="3f9a2c1d") == 0
    assert _examine(REOPEN_EVENT="PEW5efs-2098-2099") == 0
    assert _examine(ACCEPT_EVENT="x; rm -rf /") != 0
    assert _examine(ACCEPT_EVENT="../../x") != 0
    assert _examine(DIFFERENCE="$(id)") != 0
    assert _examine(MAX_AGE_DAYS="21 --x") != 0
    assert _examine(ACCEPT_EVENT="A", REOPEN_EVENT="B") != 0


def _check(code: int, tmp_path: Path) -> tuple[int, str]:
    """Run the check step with a python that gives ``code``."""
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "python").write_text(f"#!/bin/sh\nexit {code}\n", encoding="utf-8")
    (fake / "python").chmod(0o755)
    output = tmp_path / f"output-{code}"
    output.touch()
    env = {
        "PATH": f"{fake}:{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(output),
        "RUNNER_TEMP": str(tmp_path),
        "MAX_AGE_DAYS": "21",
        "ACCEPT_EVENT": "",
        "DIFFERENCE": "",
        "REOPEN_EVENT": "",
        "ACTOR": "x",
    }
    ran = subprocess.run(
        ["bash", "-e", "-c", _step("check")["run"]], env=env, capture_output=True, timeout=30
    )
    return ran.returncode, output.read_text(encoding="utf-8")


def test_EVFCHK_48_only_a_good_run_or_a_failed_read_reaches_the_commit(tmp_path):
    assert _check(0, tmp_path)[0] == 0
    code, output = _check(EXIT_FAILED_READ, tmp_path)
    assert code == 0 and "failed_read=true" in output
    assert _check(EXIT_DAMAGED_RECORD, tmp_path)[0] != 0
    assert _check(1, tmp_path)[0] != 0  # a crash


def test_EVFCHK_48_the_files_go_to_main_before_the_messages():
    ids = [s.get("id") for s in _steps() if s.get("id")]
    assert ids == ["examine", "check", "commit", "send", "commit_due", "verdict"]
    for step_id in ("commit", "send"):  # a green step before it is the default condition
        assert "always()" not in str(_step(step_id).get("if", ""))
        assert "failure()" not in str(_step(step_id).get("if", ""))
        assert not _step(step_id).get("continue-on-error")
    for step_id in ("commit", "commit_due"):
        assert "scripts/commit-check-records.sh" in _step(step_id)["run"]
    assert "not_sent" in _step("commit_due")["if"]
    verdict = _step("verdict")["if"]
    assert "failed_read" in verdict and "not_sent" in verdict
    assert _steps()[-1]["if"] == "failure()"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, timeout=60
    ).stdout


def test_EVFCHK_46_the_commit_script_pushes_changes_and_deletions(tmp_path):
    origin, runner, other = tmp_path / "origin.git", tmp_path / "runner", tmp_path / "other"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(runner))
    for name, value in (("user.name", "t"), ("user.email", "t@example.org")):
        _git(runner, "config", name, value)
    _git(runner, "checkout", "-q", "-B", "main")
    old = runner / "doc/staging/evf-parity/SPWS-2097-2098/OLD.json"
    old.parent.mkdir(parents=True)
    old.write_text("{}", encoding="utf-8")
    _git(runner, "add", "-A")
    _git(runner, "commit", "-q", "-m", "start")
    _git(runner, "push", "-q", "origin", "main")
    # another workflow pushes to main meanwhile
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    for name, value in (("user.name", "o"), ("user.email", "o@example.org")):
        _git(other, "config", name, value)
    (other / "else.txt").write_text("x", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-q", "-m", "other")
    _git(other, "push", "-q", "origin", "main")

    old.unlink()
    old.parent.rmdir()
    new = runner / "doc/staging/evf-parity/SPWS-2098-2099/NEW.json"
    new.parent.mkdir(parents=True)
    new.write_text("{}", encoding="utf-8")
    (runner / "stray.txt").write_text("not mine", encoding="utf-8")
    env = os.environ | {"COMMIT_CHECK_RECORDS_PAUSE": "0"}
    command = ["bash", str(SCRIPT), "chore: EVF check records"]
    subprocess.run(command, cwd=runner, env=env, check=True, capture_output=True, timeout=60)

    _git(other, "pull", "-q", "origin", "main")
    names = _git(other, "ls-files").split()
    assert "doc/staging/evf-parity/SPWS-2098-2099/NEW.json" in names
    assert "doc/staging/evf-parity/SPWS-2097-2098/OLD.json" not in names
    assert "stray.txt" not in names and "else.txt" in names
    assert "[skip ci]" in _git(other, "log", "-1", "--format=%s")
    # nothing changed: green, and no new commit
    head = _git(runner, "rev-parse", "HEAD")
    subprocess.run(command, cwd=runner, env=env, check=True, capture_output=True, timeout=60)
    assert _git(runner, "rev-parse", "HEAD") == head


def test_EVFCHK_46_the_commit_script_tries_five_times():
    assert "COMMIT_CHECK_RECORDS_ATTEMPTS:-5" in SCRIPT.read_text(encoding="utf-8")


def test_EVFCHK_47_the_handbook_page_says_what_the_code_does():
    page = PAGE.read_text(encoding="utf-8")
    for name in (*OUTCOMES, *_inputs()):
        assert f"<code>{name}</code>" in page, name
    for command in ("accept", "reopen"):
        assert f"<code>{command}</code>" in page
    for code in (0, EXIT_DAMAGED_RECORD, EXIT_FAILED_READ, EXIT_NOT_SENT):
        assert f'<td class="exit-code">{code}</td>' in page, code
    assert "EVF check · &lt;event code&gt; · &lt;fingerprint&gt;" in page
    assert _inputs()["max_age_days"]["default"] + " days" in page
