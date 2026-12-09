"""VERSTAMP.02 — the Release workflow gives each build its stamp and checks it.

ADR-127; plan doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.1.
The two build steps of the job ``build`` get ``SPWS_BUILD`` with the SHA of the
commit that the job checked out (I13).
The step "Verify the build stamp" runs after the CE merge and before
``configure-pages``. It stops the release if ``version.json``, ``main.ce.js`` or the
github.io app does not hold the SHA, so a page never compares against a wrong stamp.

The tests RUN the step's own script, taken from release.yml, against throwaway
copies of ``frontend/dist``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/release.yml"
SHA = "473bd1dd0c5e8f0a9b1d2c3e4f5a6b7c8d9e0f1a"
OTHER = "84286ed3aaaabbbbccccddddeeeeffff00001111"
CHECK = "Verify the build stamp"
# I13 (plan doc/plans/playwright-in-ci-brainstorm-2026-12-09.html): the job ``build``
# checks out the newest main, so the stamp is the commit it checked out, not
# ``github.sha``, the commit that started the run.
BUILT = "${{ steps.head.outputs.sha }}"


def _steps() -> list[dict[str, Any]]:
    workflow: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text())
    return workflow["jobs"]["build"]["steps"]


def _index(steps: list[dict[str, Any]], predicate: Any) -> int:
    hits = [i for i, step in enumerate(steps) if predicate(step)]
    assert len(hits) == 1, hits
    return hits[0]


def _named(name: str) -> Any:
    return lambda step: step.get("name") == name


def test_both_build_steps_get_the_commit_sha() -> None:
    steps = _steps()
    for name in ("Build frontend", "Build + merge register.html (CE bundle)"):
        step = steps[_index(steps, _named(name))]
        assert step.get("env", {}).get("SPWS_BUILD") == BUILT, name


def test_the_check_runs_after_the_merge_and_before_configure_pages() -> None:
    steps = _steps()
    merge = _index(steps, _named("Build + merge register.html (CE bundle)"))
    check = _index(steps, _named(CHECK))
    pages = _index(
        steps, lambda step: str(step.get("uses", "")).startswith("actions/configure-pages@")
    )
    assert merge < check < pages
    assert steps[check]["env"]["SHA"] == BUILT


def _write_dist(root: Path, *, version: str | None, ce: str, app: str) -> None:
    dist = root / "frontend/dist"
    (dist / "assets").mkdir(parents=True)
    if version is not None:
        (dist / "version.json").write_text(version)
    (dist / "assets/main.ce.js").write_text(f'const b="{ce}";')
    (dist / "assets/index-AbC123_x.js").write_text(f'const b="{app}";')
    (dist / "index.html").write_text(
        '<script type="module" src="./assets/index-AbC123_x.js"></script>'
    )


def _run_check(root: Path) -> subprocess.CompletedProcess[str]:
    steps = _steps()
    script = steps[_index(steps, _named(CHECK))]["run"]
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=root,
        env={"SHA": SHA, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_correct_build_passes(tmp_path: Path) -> None:
    _write_dist(tmp_path, version=f'{{"build":"{SHA}"}}\n', ce=SHA, app=SHA)
    result = _run_check(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("case", "version", "ce", "app"),
    [
        ("no version.json", None, SHA, SHA),
        ("version.json of another commit", f'{{"build":"{OTHER}"}}\n', SHA, SHA),
        ("version.json of a dev build", '{"build":"dev"}\n', SHA, SHA),
        ("main.ce.js with no stamp", f'{{"build":"{SHA}"}}\n', "dev", SHA),
        ("the github.io app with no stamp", f'{{"build":"{SHA}"}}\n', SHA, "dev"),
    ],
)
def test_a_wrong_stamp_stops_the_release(
    tmp_path: Path, case: str, version: str | None, ce: str, app: str
) -> None:
    _write_dist(tmp_path, version=version, ce=ce, app=app)
    result = _run_check(tmp_path)
    assert result.returncode != 0, case
    assert "::error::" in result.stdout, case
