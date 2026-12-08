"""Tests for scripts/session_start.py — the session-start protocol.

Plan: doc/plans/session-start-protocol-2026-10-03.html (signed off 3 Oct 2026,
D2 = 30 days). Every test builds a real, throwaway Git setup — a bare origin,
a primary checkout on a claude/* branch, a registered integration checkout and,
where needed, worker worktrees — and runs the script exactly as the hook does:
hook JSON on stdin, hook JSON on stdout. The graph refresh and the RAG ingest
are replaced by stand-in commands so the tests stay fast and offline.

Cleanup deletes things, so its safety rules are pinned one by one: a worktree
is removed only when it is Claude's, clean (untracked files included), wholly
contained in origin/main and not in use (ended, or idle for 30 days).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "session_start.py"
START_AGENT = REPO / "scripts" / "start-agent-worktree.sh"
DAY = 86_400


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@dataclass
class Setup:
    tmp: Path
    origin: Path
    primary: Path
    integration: Path

    def worker(self, name: str, *, agent: str = "claude") -> Path:
        """A worker worktree on <agent>/<name>, cut from origin/main."""
        path = self.tmp / f"SPWSranklist-{agent}-{name}"
        git(
            "worktree",
            "add",
            "-q",
            "-b",
            f"{agent}/{name}",
            str(path),
            "origin/main",
            cwd=self.primary,
        )
        return path

    def advance_main(self) -> None:
        """Land a new commit on origin/main and fetch it everywhere."""
        seed = self.tmp / "seed"
        (seed / "CHANGELOG").write_text(f"{time.time()}\n")
        git("add", "CHANGELOG", cwd=seed)
        git("commit", "-q", "-m", "advance main", cwd=seed)
        git("push", "-q", "origin", "main", cwd=seed)
        git("fetch", "-q", "origin", cwd=self.primary)

    def age(self, worktree: Path, days: int) -> None:
        """Make a worktree look untouched for `days` days."""
        gitdir = Path(git("rev-parse", "--absolute-git-dir", cwd=worktree))
        when = time.time() - days * DAY
        for name in ("index", "HEAD", "logs/HEAD"):
            target = gitdir / name
            if target.exists():
                os.utime(target, (when, when))


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return build_setup(tmp_path)


def build_setup(tmp_path: Path) -> Setup:
    """The Git setup of each test; test_refresh_knowledge.py builds the same one."""
    origin = tmp_path / "origin.git"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)

    seed = tmp_path / "seed"
    seed.mkdir()
    git("init", "-q", "-b", "main", cwd=seed)
    git("config", "user.email", "t@example.invalid", cwd=seed)
    git("config", "user.name", "Test", cwd=seed)
    (seed / "scripts").mkdir()
    shutil.copy2(START_AGENT, seed / "scripts" / "start-agent-worktree.sh")
    (seed / "README").write_text("seed\n")
    # The real repository's ignore rules for everything the protocol seeds or links.
    (seed / ".gitignore").write_text(".env\n.venv/\nnode_modules/\ngraphify-out/\n")
    git("add", ".", cwd=seed)
    git("commit", "-q", "-m", "seed", cwd=seed)
    git("remote", "add", "origin", str(origin), cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)

    primary = tmp_path / "SPWSranklist"
    git("clone", "-q", str(origin), str(primary), cwd=tmp_path)
    git("config", "user.email", "t@example.invalid", cwd=primary)
    git("config", "user.name", "Test", cwd=primary)
    git("checkout", "-q", "-b", "claude/work", cwd=primary)

    integration = tmp_path / "SPWSranklist-integration"
    git(
        "worktree",
        "add",
        "-q",
        "-b",
        "integration/main",
        str(integration),
        "origin/main",
        cwd=primary,
    )
    git("config", "spws.integrationWorktree", str(integration.resolve()), cwd=primary)
    return Setup(tmp_path, origin, primary, integration)


def run(
    setup: Setup,
    cwd: Path,
    *,
    source: str = "startup",
    session: str = "abc123def456",
    end: bool = False,
    env: dict[str, str] | None = None,
) -> dict:
    rag_marker = setup.tmp / "rag-ran"
    full_env = (
        os.environ
        | {
            "SPWS_GRAPH_CMD": "true",
            "SPWS_RAG_CMD": f"touch '{rag_marker}' && echo \"Indexed. 7 documents in 'spws_docs'.\"",
            "SPWS_RAG_LOCK": str(setup.tmp / "rag.lock"),
        }
        | (env or {})
    )
    payload = {
        "session_id": session,
        "source": source,
        "cwd": str(cwd),
        "hook_event_name": "SessionEnd" if end else "SessionStart",
    }
    args = [sys.executable, str(SCRIPT)] + (["--end"] if end else [])
    done = subprocess.run(
        args,
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=cwd,
        env=full_env,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def context(out: dict) -> str:
    return out["hookSpecificOutput"]["additionalContext"]


def worktree_paths(setup: Setup) -> list[str]:
    listing = git("worktree", "list", "--porcelain", cwd=setup.primary)
    return [line.split(" ", 1)[1] for line in listing.splitlines() if line.startswith("worktree ")]


def branches(setup: Setup) -> list[str]:
    return git("branch", "--format=%(refname:short)", cwd=setup.primary).splitlines()


# --- isolation --------------------------------------------------------------


def test_startup_in_primary_gets_its_own_worktree(setup: Setup):
    """SS.01 — a session starting in the primary checkout gets a new worker from origin/main."""
    out = run(setup, setup.primary)
    made = [p for p in worktree_paths(setup) if "SPWSranklist-claude-session-" in p]
    assert len(made) == 1
    new = Path(made[0])
    assert git("rev-parse", "HEAD", cwd=new) == git("rev-parse", "origin/main", cwd=setup.primary)
    assert git("branch", "--show-current", cwd=new).startswith("claude/session-")
    assert "EnterWorktree" in context(out) and str(new) in context(out)
    assert out["systemMessage"].startswith("SPWS session")


def test_resume_never_creates_a_worktree(setup: Setup):
    """SS.02 — resume keeps the session where it was."""
    run(setup, setup.primary, source="resume")
    assert not any("session-" in p for p in worktree_paths(setup))


def test_startup_inside_a_worker_stays_there(setup: Setup):
    """SS.03 — a session opened in a worker worktree is not moved."""
    worker = setup.worker("task-a")
    out = run(setup, worker)
    assert not any("session-" in p for p in worktree_paths(setup))
    assert "EnterWorktree" not in context(out)


def test_clear_in_primary_starts_a_fresh_worktree(setup: Setup):
    """SS.04 — /clear in a shared checkout means a new task (decision D5)."""
    run(setup, setup.primary, source="clear")
    assert any("SPWSranklist-claude-session-" in p for p in worktree_paths(setup))


def test_dirty_integration_checkout_leaves_the_session_in_place(setup: Setup):
    """SS.05 — start-agent-worktree.sh refuses; the report says so and nothing breaks."""
    (setup.integration / "stray.txt").write_text("x")
    out = run(setup, setup.primary)
    assert not any("session-" in p for p in worktree_paths(setup))
    assert "not isolated" in context(out).lower()


def test_new_worktree_has_shared_venv_and_stays_clean(setup: Setup):
    """SS.06 — .venv is symlinked from the primary and excluded, so cleanup can still see it as clean."""
    (setup.primary / ".venv").mkdir()
    graph = setup.primary / "graphify-out"
    graph.mkdir()
    for name in (
        "graph.json",
        "manifest.json",
        ".graphify_labels.json",
        "GRAPH_REPORT.md",
        ".graphify_root",
        ".graphify_python",
        "cost.json",
    ):
        (graph / name).write_text("{}")
    run(setup, setup.primary)
    new = next(Path(p) for p in worktree_paths(setup) if "session-" in p)
    assert (new / ".venv").is_symlink()
    assert git("status", "--porcelain", cwd=new) == ""
    # Handbook (claude-codex-collaboration, "Give each worker its own Graphify cache"):
    # only the portable baseline files travel; .graphify_root would point the
    # worker's graph tools back at the primary checkout.
    seeded = sorted(p.name for p in (new / "graphify-out").iterdir())
    assert seeded == [".graphify_labels.json", "GRAPH_REPORT.md", "graph.json", "manifest.json"]


def test_new_worktree_links_the_primarys_env(setup: Setup):
    """SS.18 — the primary's .env is linked, not copied, so scripts that read
    it (cloud-sql.sh) use the one current credential; the link stays out of
    git status (25 Oct 2026, a worktree without .env got a 401)."""
    (setup.primary / ".env").write_text("PLACEHOLDER=1\n")
    run(setup, setup.primary)
    new = next(Path(p) for p in worktree_paths(setup) if "session-" in p)
    assert (new / ".env").is_symlink()
    assert (new / ".env").resolve() == (setup.primary / ".env").resolve()
    assert git("status", "--porcelain", cwd=new) == ""


# --- frontend packages follow the worker's own lock file ---------------------
# Mailbox errors plan of 2026-11-28, E8, D7 A: a worker linked the primary's
# frontend/node_modules, and the primary checkout was older than the commit that
# added fflate, so vitest and svelte-check failed in every new worker.


def _lock_on_main(setup: Setup, text: str) -> None:
    """Commit frontend/package-lock.json on origin/main and fetch it."""
    seed = setup.tmp / "seed"
    (seed / "frontend").mkdir(exist_ok=True)
    (seed / "frontend" / "package-lock.json").write_text(text)
    git("add", "frontend/package-lock.json", cwd=seed)
    git("commit", "-q", "-m", "lock", cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)
    git("fetch", "-q", "origin", cwd=setup.primary)


def _primary_packages(
    setup: Setup, lock: str, installed: str | None = '{"packages": {}}\n'
) -> None:
    """The primary's lock file, and npm's record of what it installed
    (`node_modules/.package-lock.json`); None leaves the record out (I164)."""
    (setup.primary / "frontend" / "node_modules").mkdir(parents=True)
    (setup.primary / "frontend" / "package-lock.json").write_text(lock)
    if installed is not None:
        (setup.primary / "frontend" / "node_modules" / ".package-lock.json").write_text(installed)


def _npm_lock(**versions: str) -> str:
    """A lock file in npm's form: the root entry, each package, and one optional
    package for another platform, which npm does not install here."""
    packages: dict[str, dict[str, object]] = {"": {"name": "frontend"}}
    packages.update({f"node_modules/{n}": {"version": v} for n, v in versions.items()})
    packages["node_modules/@rollup/rollup-linux-x64-gnu"] = {"version": "4.0.0", "optional": True}
    return json.dumps({"lockfileVersion": 3, "packages": packages}) + "\n"


def _npm_record(**versions: str) -> str:
    """npm's record of what it installed: no root entry, no other platform's package."""
    packages = {f"node_modules/{n}": {"version": v} for n, v in versions.items()}
    return json.dumps({"lockfileVersion": 3, "packages": packages}) + "\n"


INSTALL = "mkdir node_modules && touch node_modules/.from-npm-ci"
OLD_PACKAGES = (
    "frontend/node_modules: installed with npm ci, because the primary's installed "
    "packages do not match this checkout's lock file."
)


def test_a_worker_installs_its_own_packages_when_the_lock_files_differ(setup: Setup):
    """SS.19 — when the primary's frontend/package-lock.json differs from the worker's,
    the worker gets no link: npm ci installs the worker's own packages, the worktree
    stays clean, and the session-start report says so."""
    _lock_on_main(setup, '{"lock": "main"}\n')
    _primary_packages(setup, '{"lock": "older"}\n')
    install = "mkdir node_modules && touch node_modules/.from-npm-ci"
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": install})
    new = next(Path(p) for p in worktree_paths(setup) if "session-" in p)
    modules = new / "frontend" / "node_modules"
    assert modules.is_dir() and not modules.is_symlink()
    assert (modules / ".from-npm-ci").exists()
    assert git("status", "--porcelain", cwd=new) == ""
    assert "frontend/node_modules: installed with npm ci" in context(out)


def test_a_worker_links_the_primarys_packages_when_the_lock_files_match(setup: Setup):
    """SS.20 — equal lock files keep the link, and npm ci does not run."""
    _lock_on_main(setup, '{"lock": "main"}\n')
    _primary_packages(setup, '{"lock": "main"}\n')
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": "touch ../npm-ci-ran"})
    new = next(Path(p) for p in worktree_paths(setup) if "session-" in p)
    modules = new / "frontend" / "node_modules"
    assert modules.is_symlink()
    assert modules.resolve() == (setup.primary / "frontend" / "node_modules").resolve()
    assert not (new / "npm-ci-ran").exists()
    assert "npm ci" not in context(out)


def test_a_failed_npm_ci_is_reported_and_the_session_starts(setup: Setup):
    """SS.21 — a failed npm ci, for example without a network, leaves no link, names
    the command to run in the report, and does not stop the session start."""
    _lock_on_main(setup, '{"lock": "main"}\n')
    _primary_packages(setup, '{"lock": "older"}\n')
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": "echo 'npm ERR! network' >&2; exit 1"})
    new = next(Path(p) for p in worktree_paths(setup) if "session-" in p)
    assert not os.path.lexists(new / "frontend" / "node_modules")
    text = context(out)
    assert "frontend/node_modules: npm ci FAILED (exit 1: npm ERR! network)" in text
    assert "npm ci" in text and str(new / "frontend") in text


# I164 (plan evf-seed-files-lomianki rev 2, option A signed 2026-11-30): equal
# lock files are not enough. After a fast-forward of the primary checkout its lock
# file is new and its node_modules old, so the link also needs npm's record of
# what it installed to hold every package of the lock file at its version.


def _new_modules(setup: Setup) -> Path:
    return (
        next(Path(p) for p in worktree_paths(setup) if "session-" in p)
        / "frontend"
        / "node_modules"
    )


def test_a_worker_installs_its_own_packages_when_the_primary_lacks_one(setup: Setup):
    """SS.22 — equal lock files, but the primary's installed record has no package
    the lock file names (fflate, 30 Nov 2026): no link, npm ci, and the report says why."""
    lock = _npm_lock(vite="8.0.0", fflate="0.8.2")
    _lock_on_main(setup, lock)
    _primary_packages(setup, lock, installed=_npm_record(vite="8.0.0"))
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": INSTALL})
    modules = _new_modules(setup)
    assert modules.is_dir() and not modules.is_symlink()
    assert (modules / ".from-npm-ci").exists()
    assert OLD_PACKAGES in context(out)


def test_a_worker_installs_its_own_packages_when_a_version_differs(setup: Setup):
    """SS.23 — a package installed at another version than the lock file's: npm ci."""
    lock = _npm_lock(vite="8.0.0")
    _lock_on_main(setup, lock)
    _primary_packages(setup, lock, installed=_npm_record(vite="7.3.1"))
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": INSTALL})
    assert not _new_modules(setup).is_symlink()
    assert OLD_PACKAGES in context(out)


def test_a_worker_installs_its_own_packages_when_the_primary_has_no_record(setup: Setup):
    """SS.24 — node_modules with no npm record (never installed by npm 7 or later):
    nothing proves what is there, so npm ci."""
    lock = _npm_lock(vite="8.0.0")
    _lock_on_main(setup, lock)
    _primary_packages(setup, lock, installed=None)
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": INSTALL})
    assert not _new_modules(setup).is_symlink()
    assert OLD_PACKAGES in context(out)


def test_a_worker_links_packages_that_match_its_lock_file(setup: Setup):
    """SS.25 — equal lock files and a record that holds each package at its version
    keep the link; the optional package of another platform is not required."""
    lock = _npm_lock(vite="8.0.0", fflate="0.8.2")
    _lock_on_main(setup, lock)
    _primary_packages(setup, lock, installed=_npm_record(vite="8.0.0", fflate="0.8.2"))
    out = run(setup, setup.primary, env={"SPWS_NPM_CI_CMD": "touch ../npm-ci-ran"})
    modules = _new_modules(setup)
    assert modules.is_symlink()
    assert modules.resolve() == (setup.primary / "frontend" / "node_modules").resolve()
    assert "npm ci" not in context(out)


# --- cleanup ----------------------------------------------------------------


def test_ended_clean_merged_claude_worktree_is_removed_with_its_branch(setup: Setup):
    """SS.07 — the one case cleanup acts on immediately."""
    worker = setup.worker("done-task")
    run(setup, worker, end=True)
    run(setup, setup.primary, source="resume")
    assert str(worker) not in worktree_paths(setup)
    assert "claude/done-task" not in branches(setup)


def test_untracked_file_keeps_a_worktree(setup: Setup):
    """SS.08 — an untracked plan is exactly what cleanup must never lose."""
    worker = setup.worker("has-plan")
    (worker / "plan.html").write_text("<p>draft</p>")
    run(setup, worker, end=True)
    out = run(setup, setup.primary, source="resume")
    assert str(worker) in worktree_paths(setup)
    # The script's own rule must hold it back; git's refusal is only the second lock.
    assert "claude/has-plan" in context(out)
    assert "uncommitted or untracked files" in context(out)
    assert "git refused removal" not in context(out)


def test_unmerged_commit_keeps_a_worktree(setup: Setup):
    """SS.09 — a commit missing from origin/main is never thrown away."""
    worker = setup.worker("unmerged")
    (worker / "work.txt").write_text("x")
    git("add", "work.txt", cwd=worker)
    git("commit", "-q", "-m", "work", cwd=worker)
    run(setup, worker, end=True)
    run(setup, setup.primary, source="resume")
    assert str(worker) in worktree_paths(setup)
    assert "claude/unmerged" in branches(setup)


def test_codex_worktrees_are_never_touched(setup: Setup):
    """SS.10 — Codex owns its worktrees (decision D3), however old and clean."""
    codex = setup.worker("old-codex", agent="codex")
    setup.age(codex, 90)
    out = run(setup, setup.primary, source="resume")
    assert str(codex) in worktree_paths(setup)
    assert "codex/old-codex" in branches(setup)
    assert "1 codex/* worktree(s) never touched" in context(out)


def test_idle_threshold_is_thirty_days(setup: Setup):
    """SS.11 — without an end record, a clean merged worktree goes at 30 days idle, not 29."""
    young = setup.worker("idle-29")
    old = setup.worker("idle-31")
    setup.age(young, 29)
    setup.age(old, 31)
    run(setup, setup.primary, source="resume")
    paths = worktree_paths(setup)
    assert str(young) in paths
    assert str(old) not in paths


def test_the_sessions_own_worktree_is_never_removed(setup: Setup):
    """SS.12 — starting in an ended, clean, merged worktree re-claims it instead."""
    worker = setup.worker("reopened")
    run(setup, worker, end=True)
    run(setup, worker, source="resume")
    assert str(worker) in worktree_paths(setup)
    run(setup, setup.primary, source="resume")
    assert str(worker) in worktree_paths(setup)


def test_an_idle_worktree_the_session_starts_in_is_kept(setup: Setup):
    """SS.16 — clean, merged and 31 days idle, but it is where this session works."""
    worker = setup.worker("old-but-mine")
    setup.age(worker, 31)
    run(setup, worker, source="resume")
    assert str(worker) in worktree_paths(setup)


def test_shared_checkouts_are_never_cleanup_candidates(setup: Setup):
    """SS.17 — the primary is on a claude/* branch and looks removable; it is never a candidate."""
    setup.age(setup.primary, 31)
    setup.age(setup.integration, 31)
    worker = setup.worker("launcher")
    out = run(setup, worker, source="resume")
    assert str(setup.primary) in worktree_paths(setup)
    assert str(setup.integration) in worktree_paths(setup)
    assert "claude/work" not in context(out)


# --- baseline and RAG ---------------------------------------------------------


def test_rag_is_not_rebuilt_from_a_checkout_behind_main(setup: Setup):
    """SS.13 — the shared index is only ever rebuilt from an up-to-date tree."""
    worker = setup.worker("behind")
    (worker / "mine.txt").write_text("x")
    git("add", "mine.txt", cwd=worker)
    git("commit", "-q", "-m", "mine", cwd=worker)
    setup.advance_main()
    out = run(setup, worker)
    assert not (setup.tmp / "rag-ran").exists()
    assert "not re-indexed" in context(out).lower()
    assert "STALE" in context(out)


def test_rag_is_rebuilt_from_an_up_to_date_checkout(setup: Setup):
    """SS.14 — not behind origin/main: the index is rebuilt and its size reported."""
    worker = setup.worker("current")
    out = run(setup, worker)
    assert (setup.tmp / "rag-ran").exists()
    assert "7" in out["systemMessage"]


def test_clean_worker_with_no_commits_is_fast_forwarded(setup: Setup):
    """SS.15 — nothing of its own to lose, so it is brought up to origin/main."""
    worker = setup.worker("ff")
    setup.advance_main()
    run(setup, worker)
    assert git("rev-parse", "HEAD", cwd=worker) == git(
        "rev-parse", "origin/main", cwd=setup.primary
    )


# --- the token rule -----------------------------------------------------------


def test_every_session_is_told_the_token_reader(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """ENVTOKEN.09 — the context the hook adds names both SUPABASE_ACCESS_TOKEN readers,
    on its normal path and on its failure path, so every session reads the token
    through them (doc/plans/supabase-token-read-from-env-first-2026-11-01.html, T1 A)."""
    normal = context(run(setup, setup.worker("token")))

    spec = importlib.util.spec_from_file_location("session_start_under_test", SCRIPT)
    assert spec and spec.loader
    hook = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, hook)  # its dataclasses look it up
    spec.loader.exec_module(hook)

    def broken(_payload: dict) -> dict:
        raise RuntimeError("stand-in failure")

    monkeypatch.setattr(hook, "start", broken)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])
    assert hook.main() == 0
    failed = context(json.loads(capsys.readouterr().out))
    assert "FAILED" in failed

    for text in (normal, failed):
        assert "python/supabase_token.py" in text
        assert "scripts/supabase-token.sh" in text


def test_the_integration_checkout_gets_the_primarys_env(setup: Setup):
    """ENVTOKEN.10 — a session start links the primary's .env files into the registered
    integration checkout when it lacks them, as a new worker gets them, so a preflight
    there reads .env's token and not a stale one in the environment; the checkout stays
    clean for the integrate script (doc/plans/integration-checkout-env-link-and-release-
    records-2026-11-01.html, E1 A)."""
    (setup.primary / ".env").write_text("PLACEHOLDER=1\n")
    (setup.primary / "tools" / "docs-search").mkdir(parents=True)
    (setup.primary / "tools" / "docs-search" / ".env").write_text("PLACEHOLDER=2\n")
    (setup.integration / "tools" / "docs-search").mkdir(parents=True)
    out = run(setup, setup.worker("linking"))
    for rel in (".env", "tools/docs-search/.env"):
        assert (setup.integration / rel).is_symlink(), rel
        assert (setup.integration / rel).resolve() == (setup.primary / rel).resolve()
    assert git("status", "--porcelain", cwd=setup.integration) == ""
    assert "Integration checkout: linked .env, tools/docs-search/.env from the primary." in context(
        out
    )


def test_the_integration_checkouts_own_files_are_kept(setup: Setup):
    """ENVTOKEN.11 — a file, directory or link already at a shared path in the
    integration checkout stays exactly as it was, a broken link included, and nothing
    is reported for it."""
    (setup.primary / ".env").write_text("PRIMARY=1\n")
    (setup.primary / ".venv").mkdir()
    (setup.primary / "frontend" / "node_modules").mkdir(parents=True)
    (setup.integration / ".env").write_text("OWN=1\n")
    (setup.integration / ".venv").mkdir()
    (setup.integration / "frontend").mkdir()
    gone = setup.tmp / "gone"
    (setup.integration / "frontend" / "node_modules").symlink_to(gone)
    out = run(setup, setup.worker("keeping"))
    assert not (setup.integration / ".env").is_symlink()
    assert (setup.integration / ".env").read_text() == "OWN=1\n"
    assert not (setup.integration / ".venv").is_symlink()
    assert (setup.integration / "frontend" / "node_modules").readlink() == gone
    assert "Integration checkout:" not in context(out)


def test_a_worker_made_outside_the_protocol_gets_the_graph_and_the_links(setup: Setup):
    """SS.26 — a worktree that the session start did not create (EnterWorktree, or a
    worktree made by hand) gets the primary's graph and shared links at its first
    session start, as a worker that the protocol creates. On 8 Dec 2026 such a worktree
    had no graph, no .venv and no tools/docs-search/.env, so the RAG was not rebuilt and
    nobody saw it."""
    (setup.primary / ".env").write_text("PLACEHOLDER=1\n")
    (setup.primary / "tools" / "docs-search").mkdir(parents=True)
    (setup.primary / "tools" / "docs-search" / ".env").write_text("PLACEHOLDER=2\n")
    (setup.primary / "graphify-out").mkdir()
    (setup.primary / "graphify-out" / "graph.json").write_text('{"nodes": []}')
    worker = setup.worker("outside")
    (worker / "tools" / "docs-search").mkdir(parents=True)
    run(setup, worker, source="resume")
    for rel in (".env", "tools/docs-search/.env"):
        assert (worker / rel).is_symlink(), rel
        assert (worker / rel).resolve() == (setup.primary / rel).resolve()
    assert (worker / "graphify-out" / "graph.json").is_file()
    assert git("status", "--porcelain", cwd=worker) == ""
