"""REPO.01 — dependency folders are installed, never tracked.

G1 A on doc/plans/evf-closed-events-differences-2026-10-25.html (25 Oct 2026): 4,577
files of frontend/node_modules were tracked (added in 3b029e44, 02550d90 and
323d685e) although .gitignore lists node_modules/. Every new worktree checked out
that partial copy, without @supabase/supabase-js, so Vitest and svelte-check failed
there, and scripts/session_start.py could not link the shared folder in its place,
because the path already existed. CI and the release install with `npm ci`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_REPO_01_no_dependency_folder_is_tracked():
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\0")
    offenders = [
        path
        for path in tracked
        if "node_modules" in Path(path).parts or Path(path).parts[:1] == (".venv",)
    ]
    assert offenders == [], f"{len(offenders)} tracked, e.g. {offenders[:3]}"


def _ignored(path: str) -> bool:
    return (
        subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT, check=False
        ).returncode
        == 0
    )


def test_REPO_02_git_ignores_the_reports_of_an_event_in_staging():
    """REPO.02 (plan ftl-results-api-reader rev 14, Q24 A, I117): a LOCAL ingest writes the
    report of an event and its diff, which names fencers (ADR-119 G19 B), to the top of
    doc/staging/. Git ignores both. The files that Git holds there stay tracked."""
    assert _ignored("doc/staging/PPW1-2026-2027.20261129-131543Z.md")
    assert _ignored("doc/staging/PPW1-2026-2027.20261129-131543Z.diff.md")


def test_REPO_03_the_reconcile_reports_stay_in_git():
    """REPO.03: the event mirror commits its reports to doc/staging/reconcile/."""
    assert not _ignored("doc/staging/reconcile/2026-2027.20261129-120000Z.md")


def test_REPO_04_git_ignores_the_local_files_of_a_listing():
    """REPO.04 (plan budapest-listings-from-screenshots rev 2, Q4 and Q7 A): the local
    file of a listing that the API does not give names fencers. It stays in
    local-inputs/ of the checkout, and git ignores each path there."""
    assert _ignored("local-inputs/ftl/0123456789ABCDEF0123456789ABCDEF/vet50-womens-foil.json")
    assert _ignored("local-inputs/notes.txt")
