"""Tests for scripts/refresh_knowledge.py — the graph and the RAG before a commit and a push.

The user's rule of 8 Dec 2026: "make RAG updates part of the preflight along with the
graph update!! ALWAYS. EVERYTIME you prepare to commit a document change you update
the RAG". Before it, preflight touched neither, and a worktree without the shared
links could not rebuild the RAG at all.

The script runs in two places:
  * preflight (`scripts/refresh_knowledge.py`): refresh the graph, rebuild the RAG,
    fail when either one cannot be done;
  * the PreToolUse hook on a `git commit` (`--hook`, the hook JSON on stdin): the same,
    and the RAG only when a file under doc/ differs from HEAD. Exit 2 blocks the commit.

The graph refresh and the ingest are stand-in commands (SPWS_GRAPH_CMD, SPWS_RAG_CMD),
as in test_session_start.py, so the tests stay fast and offline.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from python.tests.test_session_start import Setup, build_setup

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "refresh_knowledge.py"


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return build_setup(tmp_path)


def knowledge(
    s: Setup,
    cwd: Path,
    *args: str,
    stdin: str = "",
    rag: str | None = None,
    graph: str = "true",
) -> subprocess.CompletedProcess[str]:
    marker = s.tmp / "rag-ran"
    env = os.environ | {
        "SPWS_GRAPH_CMD": f"touch '{s.tmp / 'graph-ran'}' && {graph}",
        "SPWS_RAG_CMD": rag or f"touch '{marker}' && echo \"Indexed. 7 documents in 'spws_docs'.\"",
        "SPWS_RAG_LOCK": str(s.tmp / "rag.lock"),
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        timeout=120,
    )


def commit_hook(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def test_preflight_refreshes_the_graph_and_the_rag(setup: Setup):
    """KNOW.01 — an up-to-date worker: both run, and the script says so."""
    worker = setup.worker("fresh")
    done = knowledge(setup, worker)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (setup.tmp / "graph-ran").exists()
    assert (setup.tmp / "rag-ran").exists()
    assert "RAG: re-indexed" in done.stdout
    assert "Graph: refreshed" in done.stdout


def test_preflight_fails_behind_main_and_does_not_strip_the_index(setup: Setup):
    """KNOW.02 — behind origin/main the shared index is not rebuilt (it would lose newer
    documents), and the gate FAILS with the fix, instead of passing quietly."""
    worker = setup.worker("behind")
    setup.advance_main()
    done = knowledge(setup, worker)
    assert done.returncode == 1
    assert not (setup.tmp / "rag-ran").exists()
    assert "behind origin/main" in done.stdout
    assert "git rebase origin/main" in done.stdout


def test_preflight_fails_when_the_ingest_fails(setup: Setup):
    """KNOW.03 — a failed ingest (Meilisearch down, no key) fails the gate."""
    worker = setup.worker("ingest-fails")
    done = knowledge(setup, worker, rag="echo 'no key' >&2; exit 1")
    assert done.returncode == 1
    assert "RAG: re-index FAILED" in done.stdout


def test_preflight_fails_when_the_graph_refresh_fails(setup: Setup):
    """KNOW.04 — a failed graph refresh fails the gate."""
    worker = setup.worker("graph-fails")
    done = knowledge(setup, worker, graph="exit 3")
    assert done.returncode == 1
    assert "Graph: refresh FAILED" in done.stdout


def test_preflight_links_the_shared_files_first(setup: Setup):
    """KNOW.05 — a worker without the RAG key gets the primary's link before the ingest."""
    (setup.primary / "tools" / "docs-search").mkdir(parents=True)
    (setup.primary / "tools" / "docs-search" / ".env").write_text("PLACEHOLDER=2\n")
    worker = setup.worker("unlinked")
    (worker / "tools" / "docs-search").mkdir(parents=True)
    done = knowledge(setup, worker)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (worker / "tools" / "docs-search" / ".env").is_symlink()


def test_hook_ignores_a_command_that_is_not_a_commit(setup: Setup):
    """KNOW.06 — the hook does nothing for any other Bash command."""
    worker = setup.worker("not-commit")
    done = knowledge(setup, worker, "--hook", stdin=commit_hook("git status --short"))
    assert done.returncode == 0
    assert not (setup.tmp / "graph-ran").exists()
    assert not (setup.tmp / "rag-ran").exists()


def test_hook_rebuilds_the_rag_for_a_commit_of_a_document(setup: Setup):
    """KNOW.07 — a commit with a changed file under doc/ rebuilds the RAG first, also when
    the same command stages it (`git add -- doc/x && git commit`)."""
    worker = setup.worker("doc-commit")
    (worker / "doc").mkdir()
    (worker / "doc" / "x.md").write_text("new\n")
    done = knowledge(
        setup, worker, "--hook", stdin=commit_hook("git add -- doc/x.md && git commit -m x")
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert (setup.tmp / "rag-ran").exists()
    assert (setup.tmp / "graph-ran").exists()


def test_hook_skips_the_rag_for_a_commit_without_a_document(setup: Setup):
    """KNOW.08 — a commit with no change under doc/ refreshes the graph only."""
    worker = setup.worker("code-commit")
    (worker / "a.py").write_text("x = 1\n")
    done = knowledge(setup, worker, "--hook", stdin=commit_hook("git commit -am code"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (setup.tmp / "graph-ran").exists()
    assert not (setup.tmp / "rag-ran").exists()


def test_hook_blocks_a_document_commit_when_the_rag_cannot_be_rebuilt(setup: Setup):
    """KNOW.09 — exit 2 blocks the commit, and stderr says why and what to do."""
    worker = setup.worker("doc-blocked")
    (worker / "doc").mkdir()
    (worker / "doc" / "x.md").write_text("new\n")
    done = knowledge(
        setup,
        worker,
        "--hook",
        stdin=commit_hook("git commit -m x"),
        rag="echo 'down' >&2; exit 1",
    )
    assert done.returncode == 2
    assert "RAG" in done.stderr
