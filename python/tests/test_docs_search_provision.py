"""tools/docs-search/provision_key.py registers the read-only key for the PRIMARY checkout.

On 8 Dec 2026 a from-scratch rebuild ran setup.sh from a worker worktree. The new key
went into a new ~/.claude.json entry for the worktree's path, and the primary's entry,
the one that the sessions read, kept the old key, which the rebuild had deleted. The
`spws-docs` search then failed for every session (DOCRAG.02-03).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/docs-search/provision_key.py"


@pytest.fixture
def provision(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    spec = importlib.util.spec_from_file_location("docs_search_provision", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.pathlib.Path, "home", staticmethod(lambda: tmp_path))
    return module


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_the_primary_checkout_of_a_worktree(provision, tmp_path: Path) -> None:
    """DOCRAG.02 — from a worker worktree the project is the primary checkout."""
    primary = tmp_path / "primary"
    primary.mkdir()
    git("init", "-q", "-b", "main", cwd=primary)
    git(
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "user.name=T",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "seed",
        cwd=primary,
    )
    worker = tmp_path / "worker"
    git("worktree", "add", "-q", "-b", "w", str(worker), cwd=primary)
    assert provision.primary_checkout(worker) == primary.resolve()
    assert provision.primary_checkout(primary) == primary.resolve()


def test_register_writes_the_primary_and_drops_a_worktree_entry(provision, tmp_path: Path) -> None:
    """DOCRAG.03 — the key goes to the primary's entry, and an entry that an earlier run
    made for the worker loses its spws-docs server; other servers stay."""
    primary, worker = tmp_path / "primary", tmp_path / "worker"
    cfg = tmp_path / ".claude.json"
    cfg.write_text(
        json.dumps(
            {
                "projects": {
                    str(primary): {
                        "mcpServers": {"spws-docs": {"env": {"MEILI_MASTER_KEY": "old"}}}
                    },
                    str(worker): {"mcpServers": {"spws-docs": {}, "other": {"x": 1}}},
                }
            }
        )
    )
    provision.register("new", primary=primary, here=worker)
    data = json.loads(cfg.read_text())
    assert (
        data["projects"][str(primary)]["mcpServers"]["spws-docs"]["env"]["MEILI_MASTER_KEY"]
        == "new"
    )
    assert "spws-docs" not in data["projects"][str(worker)]["mcpServers"]
    assert data["projects"][str(worker)]["mcpServers"]["other"] == {"x": 1}
