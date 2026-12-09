"""ADR-094 — Release skips deployment when a CI run carried documentation only.

`release.yml` is driven by `workflow_run` on CI, whose payload has no `before`
SHA, so the deployable/non-deployable decision is made by
`scripts/release-gate.sh` over an explicit commit range. These tests pin both
the classifier's behaviour and the workflow wiring that consumes it.

The gate fails OPEN: anything it cannot classify with confidence deploys.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/release-gate.sh"
TRACKING = ROOT / "scripts/update-tracking.sh"
RELEASE = ROOT / ".github/workflows/release.yml"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _commit(repo: Path, paths: list[str], message: str) -> str:
    """Write every path (creating parents) and commit them; return the SHA."""
    for relative in paths:
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"{message}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A throwaway git repo with one baseline commit."""
    work = tmp_path / "repo"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "test@example.invalid")
    _git(work, "config", "user.name", "Test")
    _commit(work, ["README.md", "python/app.py"], "baseline")
    return work


def _run_gate_outputs(
    repo: Path, tmp_path: Path, env_overrides: dict[str, str], *, summary: bool = True
) -> tuple[dict[str, str], str, str | None]:
    """Run the gate in `repo`; return (its outputs, combined log, its run-summary text).

    The summary always goes to a file of the test's own: pytest runs inside GitHub
    Actions in CI, where GITHUB_STEP_SUMMARY is set, and the gate would otherwise write
    into the CI run's page. With summary=False the variable is unset, as on a laptop."""
    output_file = tmp_path / "github_output"
    output_file.write_text("")
    summary_file = tmp_path / "step_summary"
    summary_file.unlink(missing_ok=True)
    env = {
        **os.environ,
        "GITHUB_OUTPUT": str(output_file),
        "RELEASE_GATE_EVENT": "workflow_run",
        **env_overrides,
    }
    env.pop("GITHUB_STEP_SUMMARY", None)
    if summary:
        env["GITHUB_STEP_SUMMARY"] = str(summary_file)
    completed = subprocess.run(
        ["bash", str(GATE)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    log = completed.stdout + completed.stderr
    assert completed.returncode == 0, log
    values = dict(
        line.split("=", 1) for line in output_file.read_text().splitlines() if "=" in line
    )
    written = summary_file.read_text() if summary_file.exists() else None
    return values, log, written


def _run_gate(repo: Path, tmp_path: Path, **env_overrides: str) -> tuple[str, str]:
    """Run the gate in `repo`; return (deploy output value, combined log)."""
    values, log, _ = _run_gate_outputs(repo, tmp_path, env_overrides)
    return values.get("deploy", ""), log


def _range_env(base: str, head: str) -> dict[str, str]:
    return {"RELEASE_GATE_BASE_SHA": base, "RELEASE_GATE_HEAD_SHA": head}


# ─── Classifier behaviour ────────────────────────────────────────────


def test_documentation_only_range_skips_deployment(repo: Path, tmp_path: Path) -> None:
    """A range touching only doc/ and root Markdown must not deploy."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(
        repo,
        ["doc/handbook/index.html", "doc/adr/094-release-gate.md", "CLAUDE.md"],
        "docs only",
    )
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "false", log


def test_generated_html_twin_only_range_skips_deployment(repo: Path, tmp_path: Path) -> None:
    """The generated HTML side of the Markdown-source docs standard (ADR-082)
    is still under doc/ and still non-deployable — with NO .md file in the
    range, to prove the classifier keys on path prefix, not extension."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(
        repo,
        ["doc/handbook/index.html", "doc/adr/index.html", "doc/governance/index.html"],
        "regenerate HTML twins",
    )
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "false", log


def test_release_tracking_files_only_range_skips_deployment(repo: Path, tmp_path: Path) -> None:
    """deployed_migrations.json and release-manifest.json are CI-generated
    bookkeeping the Release workflow's own deploy-cert/deploy-prod/build jobs
    commit after every run. They carry no code or schema effect, but they
    live at the repo root, not under doc/ — so before this fix they always
    forced a redeploy whenever they fell inside a later range, silently
    defeating the docs-only skip for any push that followed a recent Release
    run (observed 2026-09-13: a pure-documentation push was gated as
    deployable solely because these two files were in the diff)."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(
        repo,
        ["doc/handbook/index.html", "deployed_migrations.json", "release-manifest.json"],
        "docs plus release tracking bookkeeping",
    )
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "false", log


def test_agent_tooling_only_range_skips_deployment(repo: Path, tmp_path: Path) -> None:
    """NAMING.07 (plan doc/plans/branch-names-and-merge-messages-2026-10-31.html
    §10, N2 A): .claude/ and .agents/ hold the agents' skills and settings,
    which nothing builds or deploys. Before this, a change to them alone ran
    the whole Release and asked for PROD approval (main 32214f5c, 31 Oct)."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(
        repo,
        [
            ".claude/skills/release/SKILL.md",
            ".claude/settings.json",
            ".agents/skills/release/SKILL.md",
            "doc/plans/branch-names-and-merge-messages-2026-10-31.html",
        ],
        "agent skills and their plan",
    )
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "false", log


def test_root_files_named_like_agent_tooling_still_deploy(repo: Path, tmp_path: Path) -> None:
    """NAMING.07: the exemption is the two directories, not every root name
    that starts the same way."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, [".claude-notes.md", ".agentsrc"], "lookalike root files")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "true", log


def test_mixed_documentation_and_code_deploys(repo: Path, tmp_path: Path) -> None:
    """One deployable path in the range is enough to release."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, ["doc/handbook/index.html", "python/app.py"], "docs plus code")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "true", log


def test_migration_only_deploys(repo: Path, tmp_path: Path) -> None:
    """Schema changes are the whole point of the pipeline."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, ["supabase/migrations/20260913000001_x.sql"], "migration")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "true", log


def test_published_static_page_under_frontend_deploys(repo: Path, tmp_path: Path) -> None:
    """frontend/public/*.html is shipped to Pages — it is not documentation."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, ["frontend/public/tabela-punktacji.html"], "annex page edit")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "true", log


def test_workflow_file_change_deploys(repo: Path, tmp_path: Path) -> None:
    """Changing the pipeline itself must exercise the pipeline."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, [".github/workflows/release.yml"], "workflow edit")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(base, head))
    assert deploy == "true", log


# ─── Fail-open guarantees ────────────────────────────────────────────


def test_manual_dispatch_always_deploys(repo: Path, tmp_path: Path) -> None:
    """An operator asking for a release gets one, whatever the diff says."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    deploy, log = _run_gate(
        repo,
        tmp_path,
        RELEASE_GATE_EVENT="workflow_dispatch",
        **_range_env(base, head),
    )
    assert deploy == "true", log


def test_unresolvable_base_fails_open(repo: Path, tmp_path: Path) -> None:
    """No usable base commit means no confident verdict — deploy."""
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    deploy, log = _run_gate(
        repo,
        tmp_path,
        RELEASE_GATE_BASE_SHA="0000000000000000000000000000000000000000",
        RELEASE_GATE_HEAD_SHA=head,
    )
    assert deploy == "true", log


def test_empty_base_fails_open(repo: Path, tmp_path: Path) -> None:
    """An unset base (first run, pruned history) deploys rather than guessing."""
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    deploy, log = _run_gate(
        repo,
        tmp_path,
        RELEASE_GATE_BASE_SHA="",
        RELEASE_GATE_HEAD_SHA=head,
    )
    assert deploy == "true", log


def test_empty_diff_fails_open(repo: Path, tmp_path: Path) -> None:
    """Base equal to head yields no evidence of a docs-only change."""
    head = _git(repo, "rev-parse", "HEAD")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(head, head))
    assert deploy == "true", log


def test_base_not_an_ancestor_of_head_fails_open(repo: Path, tmp_path: Path) -> None:
    """A base off the head's history (a rewritten or foreign commit) proves nothing, even
    when the two trees differ only in documentation."""
    root = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side")
    side = _commit(repo, ["doc/side.html"], "side branch, docs only")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "reset", "-q", "--hard", root)
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    deploy, log = _run_gate(repo, tmp_path, **_range_env(side, head))
    assert deploy == "true", log


# ─── Base: the commit PROD last deployed (ADR-094 amendment 2026-10-24) ─────


def _record_prod_deploy(repo: Path, sha: str) -> str:
    """Commit deployed_migrations.json saying PROD last deployed `sha`, as deploy-prod does."""
    (repo / "deployed_migrations.json").write_text(
        f'{{"cert": {{"last_sha": "{sha}"}}, "prod": {{"last_sha": "{sha}"}}}}\n'
    )
    _git(repo, "add", "deployed_migrations.json")
    _git(repo, "commit", "-q", "-m", "chore: update PROD tracking [skip ci]")
    return _git(repo, "rev-parse", "HEAD")


def test_code_that_never_deployed_is_deployed_by_the_next_docs_only_change(
    repo: Path, tmp_path: Path
) -> None:
    """PROD deployed X; code A never deployed (its CI red, or its release cancelled while
    waiting); then a docs-only B. Measured from the last CI run, B's range held only docs
    and A stayed undeployed. Measured from PROD's last deploy, A is in the range."""
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    _commit(repo, ["python/app.py"], "code A, never deployed")
    head = _commit(repo, ["doc/handbook/index.html"], "docs B")
    deploy, log = _run_gate(repo, tmp_path, RELEASE_GATE_HEAD_SHA=head)
    assert deploy == "true", log


def test_docs_only_change_after_the_last_deploy_skips(repo: Path, tmp_path: Path) -> None:
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    deploy, log = _run_gate(repo, tmp_path, RELEASE_GATE_HEAD_SHA=head)
    assert deploy == "false", log


# ─── The range and the verdict on the run's page (RELNOTES.12–13) ──────────
#
# Plan doc/plans/release-notes-on-every-release-run-2026-11-01.html (R2 A): the gate
# hands the notes job the range it measured and writes its verdict onto the Release
# run's Summary page. Every decision above stays as it is.


def test_RELNOTES_12_the_gate_outputs_the_range_it_measured(repo: Path, tmp_path: Path) -> None:
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    head = _commit(repo, ["python/app.py"], "code")
    values, log, _ = _run_gate_outputs(repo, tmp_path, {"RELEASE_GATE_HEAD_SHA": head})
    assert (values["deploy"], values["base"], values["head"]) == ("true", deployed, head), log


def test_RELNOTES_12_a_manual_start_measures_up_to_main(repo: Path, tmp_path: Path) -> None:
    """A manual start has no CI run, so the head is main as the gate checked it out."""
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    values, log, _ = _run_gate_outputs(
        repo, tmp_path, {"RELEASE_GATE_EVENT": "workflow_dispatch", "RELEASE_GATE_HEAD_SHA": ""}
    )
    assert (values["deploy"], values["base"], values["head"]) == ("true", deployed, head), log


def test_RELNOTES_13_a_docs_only_verdict_is_written_with_its_paths(
    repo: Path, tmp_path: Path
) -> None:
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    head = _commit(repo, ["doc/handbook/index.html", "doc/adr/index.html"], "docs only")
    values, log, written = _run_gate_outputs(repo, tmp_path, {"RELEASE_GATE_HEAD_SHA": head})
    assert values["deploy"] == "false", log
    assert written is not None, "the gate wrote no summary"
    assert "Release gate: nothing to deploy" in written
    assert deployed[:8] in written
    for path in ("doc/handbook/index.html", "doc/adr/index.html", "deployed_migrations.json"):
        assert path in written, path


def test_RELNOTES_13_a_deploying_verdict_names_the_deployable_paths(
    repo: Path, tmp_path: Path
) -> None:
    deployed = _git(repo, "rev-parse", "HEAD")
    _record_prod_deploy(repo, deployed)
    head = _commit(repo, ["doc/handbook/index.html", "python/app.py"], "docs plus code")
    values, log, written = _run_gate_outputs(repo, tmp_path, {"RELEASE_GATE_HEAD_SHA": head})
    assert values["deploy"] == "true", log
    assert written is not None and "Release gate: deploys" in written
    assert "python/app.py" in written
    assert "doc/handbook/index.html" not in written


def test_RELNOTES_13_a_manual_start_says_so(repo: Path, tmp_path: Path) -> None:
    _, log, written = _run_gate_outputs(
        repo, tmp_path, {"RELEASE_GATE_EVENT": "workflow_dispatch", "RELEASE_GATE_HEAD_SHA": ""}
    )
    assert written is not None and "Release gate: deploys" in written, log
    assert "Started by hand" in written


def test_RELNOTES_13_without_a_summary_file_the_gate_writes_none(
    repo: Path, tmp_path: Path
) -> None:
    """Run on a laptop, GITHUB_STEP_SUMMARY is unset: the gate still decides."""
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, ["doc/handbook/index.html"], "docs only")
    values, log, written = _run_gate_outputs(repo, tmp_path, _range_env(base, head), summary=False)
    assert values["deploy"] == "false", log
    assert written is None


# ─── Workflow wiring contract ────────────────────────────────────────


def test_release_workflow_gates_build_on_the_relevance_job() -> None:
    """release.yml must run the gate and hang the build off its verdict."""
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "scripts/release-gate.sh" in workflow
    assert "gate:" in workflow
    assert "needs: gate" in workflow
    assert "needs.gate.outputs.deploy == 'true'" in workflow
    # The base is the commit PROD last deployed, which the gate reads from
    # deployed_migrations.json; it no longer asks the Actions API for the
    # previous CI run, so the workflow needs no `actions: read`.
    assert "actions/workflows/ci.yml/runs" not in workflow
    assert "RELEASE_GATE_BASE_SHA" not in workflow
    assert "actions: read" not in workflow
    # The CI-conclusion condition moved onto the gate; build must not keep a
    # second copy that could let it run when the gate said no.
    assert workflow.count("github.event.workflow_run.conclusion == 'success'") == 1


def test_deploy_jobs_inherit_the_gate_through_build() -> None:
    """Every deploying job depends on build, so skipping build skips them all."""
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "needs: build" in workflow
    # ADR-128: deploy-prod also needs the live check, which itself needs build.
    assert "needs: [build, deploy-cert, deploy-pages, live-check]" in workflow
    assert "needs: [build, deploy-pages, deploy-cert]" in workflow
    assert "needs: [build, deploy-prod]" in workflow


# ─── Every deploy records its commit (ADR-094 amendment 2026-10-24) ──────────
#
# The gate's base is .prod.last_sha. ADR-094's alternative 4 rejected that base
# while the tracking steps ran only for a release that applied a migration: after
# a migration-free release the range would only grow, and every docs-only change
# would deploy. So every deploy now records the commit it deployed.


def _release_jobs() -> dict[str, Any]:
    spec: dict[str, Any] = yaml.safe_load(RELEASE.read_text())
    return spec["jobs"]


def _tracking_steps(job: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = _release_jobs()[job]["steps"]
    return [step for step in steps if "scripts/commit-tracking.sh" in str(step.get("run", ""))]


@pytest.mark.parametrize("job", ["deploy-cert", "deploy-prod"])
def test_every_deploy_records_the_commit_it_deployed(job: str) -> None:
    """The record itself, the CERT manifest included, is tested by running the script:
    test_release_tracking_commit.py RELTRACK.02-05."""
    steps = _tracking_steps(job)
    assert len(steps) == 1, f"{job} has no step recording its deploy"
    assert "has_new_migrations" not in str(steps[0].get("if", "")), (
        f"{job} records its commit only when a migration applied"
    )


def test_tracking_with_no_new_migrations_moves_the_deployed_commit(tmp_path: Path) -> None:
    """A migration-free deploy passes '[]': the commit and time move, the list stays."""
    before = {
        "cert": {"last_sha": "c0", "applied": ["a.sql"], "schema_fingerprint": "f0"},
        "prod": {"last_sha": "p0", "applied": ["a.sql"], "schema_fingerprint": "f0"},
    }
    (tmp_path / "deployed_migrations.json").write_text(json.dumps(before))
    completed = subprocess.run(
        ["bash", str(TRACKING), "prod", "p1", "f1", "[]"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    after: dict[str, dict[str, Any]] = json.loads(
        (tmp_path / "deployed_migrations.json").read_text()
    )
    assert after["prod"]["last_sha"] == "p1"
    assert after["prod"]["applied"] == ["a.sql"]
    assert after["prod"]["schema_fingerprint"] == "f1"
    assert after["cert"] == before["cert"]
