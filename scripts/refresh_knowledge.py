#!/usr/bin/env python3
"""Refresh the graph and rebuild the RAG before a commit and before a push.

The user's rule of 8 Dec 2026: "make RAG updates part of the preflight along with
the graph update!! ALWAYS. EVERYTIME you prepare to commit a document change you
update the RAG". Before it, preflight touched neither, and a worktree that the
session start had not seeded could not rebuild the RAG at all.

Two modes, one set of steps (the steps of scripts/session_start.py, not a copy):

    scripts/refresh_knowledge.py          preflight gate. Seed the worker (graph,
                                          shared links), refresh the graph, rebuild
                                          the RAG. Exit 1 when either one fails.
    scripts/refresh_knowledge.py --hook   the PreToolUse hook on Bash. For a
                                          `git commit` only: refresh the graph, and
                                          rebuild the RAG when a file under doc/
                                          differs from HEAD (staged, unstaged or
                                          new). Exit 2 blocks the commit.

The RAG is rebuilt only from a checkout that is not behind origin/main: the ingest
deletes what its tree lacks, so a stale tree would remove newer documents from every
session. Behind main the gate FAILS and says how to fix it.

Tests: python/tests/test_refresh_knowledge.py (KNOW.01-09).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("spws_session_start", HERE / "session_start.py")
assert _spec and _spec.loader
ss = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ss  # its dataclasses look the module up
_spec.loader.exec_module(ss)

# `git commit`, `git -C <dir> commit`, also after `&&`, `;` or a newline.
COMMIT = re.compile(r"(?:^|[;&|(\s])git(?:\s+-C\s+\S+)?\s+commit\b")
BUSY_WAIT_SECONDS = 180


def docs_changed(work: Path) -> bool:
    """A file under doc/ differs from HEAD: staged, unstaged or new."""
    status = ss.git(work, "status", "--porcelain", "--untracked-files=all", "--", "doc")
    return bool(status.stdout.strip())


def refresh(cwd: Path, *, rag: bool) -> tuple[bool, list[str]]:
    found = ss.locate(cwd)
    if found is None:
        return False, [f"Not a git checkout: {cwd}"]
    root, primary, integration = found
    notes: list[str] = []
    if ss.real(root) != ss.real(primary):
        try:
            ss.seed_worktree(
                root, [primary] + ([integration] if integration else []), primary, notes
            )
        except OSError as exc:
            notes.append(f"Worker: graph and shared links NOT seeded ({exc}).")

    ok = True
    graph = ss.run_graph(root, primary, notes)
    if graph in ("missing", "FAILED"):
        ok = False

    if rag:
        ss.git(root, "fetch", "-q", "origin", "main", timeout=60)
        counts = ss.ahead_behind(root)
        behind = counts[1] if counts else None
        deadline = time.time() + BUSY_WAIT_SECONDS
        while True:
            result = ss.run_rag(root, behind, notes)
            if result != "busy" or time.time() > deadline:
                break
            notes.pop()  # "another session is re-indexing": wait for it, then rebuild
            time.sleep(5)
        if not result.endswith("chunks"):
            ok = False
            if behind:
                notes.append(
                    "Fix: git rebase origin/main (or merge it), then run "
                    "scripts/refresh_knowledge.py again."
                )
    return ok, notes


def hook() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not COMMIT.search(command):
        return 0
    cwd = Path(payload.get("cwd") or os.getcwd())
    with_rag = docs_changed(cwd)
    ok, notes = refresh(cwd, rag=with_rag)
    if ok:
        print("Before the commit: " + " ".join(notes))
        return 0
    print(
        "Commit blocked: the graph or the RAG could not be refreshed"
        + (
            " (a document under doc/ changed, so the RAG must be rebuilt first)."
            if with_rag
            else "."
        )
        + "\n"
        + "\n".join(notes),
        file=sys.stderr,
    )
    return 2


def main() -> int:
    if "--hook" in sys.argv[1:]:
        return hook()
    ok, notes = refresh(Path.cwd(), rag=True)
    print("\n".join(notes))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
