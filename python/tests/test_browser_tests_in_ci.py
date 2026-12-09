"""PWCI.01–09 — the browser tests (Playwright) run in CI, in the preflight and on the live sites.

Plan: doc/plans/playwright-in-ci-brainstorm-2026-12-09.html (rev 5, signed 9 Dec 2026).

- P1 A: one job of ci.yml for each browser. A red job fails CI, and the Release
  starts only after a green CI.
- P2 A: the same tests are a gate of the full preflight. ``--fast`` skips the gate.
- P3 B: Chromium and WebKit.
- P4 B, P7 A: a live check of the CERT and PROD pages. Check 1 runs after
  deploy-pages and deploy-cert, and deploy-prod needs it. Check 2 runs after
  deploy-prod and sends a Telegram message on a failure.
- I13: the build stamp is the commit that the job ``build`` checks out
  (``steps.head.outputs.sha``), not the commit that started the run.
- I14: a red CI job sends no Telegram message by itself, so each browser job
  sends its own.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github/workflows/ci.yml"
RELEASE = ROOT / ".github/workflows/release.yml"
PW_CONFIG = ROOT / "frontend/playwright.config.ts"
LIVE_CONFIG = ROOT / "frontend/playwright.live.config.ts"
PREFLIGHT = ROOT / "scripts/preflight.sh"
BROWSERS = ["chromium", "webkit"]
HEAD_SHA = "${{ steps.head.outputs.sha }}"
LIVE_SHA = "${{ needs.build.outputs.sha }}"


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _step(steps: list[dict[str, Any]], predicate: Any) -> tuple[int, dict[str, Any]]:
    hits = [(i, s) for i, s in enumerate(steps) if predicate(s)]
    assert len(hits) == 1, [s.get("name") for _, s in hits]
    return hits[0]


def _runs(fragment: str) -> Any:
    return lambda s: fragment in str(s.get("run", ""))


def _uses(prefix: str) -> Any:
    return lambda s: str(s.get("uses", "")).startswith(prefix)


def _a_browser_job(job: dict[str, Any], *, config: str | None) -> list[dict[str, Any]]:
    """The steps that each browser job has, in CI and in the Release."""
    assert job["runs-on"] == "ubuntu-24.04"
    strategy = job["strategy"]
    assert strategy["fail-fast"] is False
    assert strategy["matrix"]["browser"] == BROWSERS
    steps: list[dict[str, Any]] = job["steps"]

    _, node = _step(steps, _uses("actions/setup-node@"))
    assert node["with"]["node-version"] == "24"
    _, cache = _step(steps, _uses("actions/cache@"))
    assert cache["with"]["path"] == "~/.cache/ms-playwright"
    assert "${{ matrix.browser }}" in cache["with"]["key"]
    assert "hashFiles('frontend/package-lock.json')" in cache["with"]["key"]
    i_install, install = _step(steps, _runs("npx playwright install"))
    assert install["run"].strip() == "npx playwright install --with-deps ${{ matrix.browser }}"
    i_test, test = _step(steps, _runs("npx playwright test"))
    command = "npx playwright test --project=${{ matrix.browser }}"
    if config is not None:
        command = f"npx playwright test --config {config} --project=${{{{ matrix.browser }}}}"
    assert test["run"].strip() == command
    assert test.get("working-directory") == "frontend"
    assert i_install < i_test

    # The report of a red run stays 7 days, for the trace of the failure.
    _, upload = _step(steps, _uses("actions/upload-artifact@"))
    assert upload["if"] == "failure()"
    assert upload["with"]["retention-days"] == 7

    # I14: the job sends its own message. A message that follows a failed step
    # runs before the summary, which stays last (CISUM.06).
    i_alert, alert = _step(steps, _runs("telegram-send.sh"))
    assert alert["if"] == "failure()"
    assert alert["env"]["TELEGRAM_BOT_TOKEN"] == "${{ secrets.TELEGRAM_BOT_TOKEN }}"
    assert alert["env"]["TELEGRAM_CHAT_ID"] == "${{ secrets.TELEGRAM_CHAT_ID }}"
    assert "${{" not in alert["run"], "values reach the message through env: only"
    assert i_test < i_alert
    return steps


# ─── ci.yml ──────────────────────────────────────────────────────────


def test_PWCI_01_ci_runs_the_browser_tests_in_each_browser() -> None:
    job = _load(CI)["jobs"]["test-browser"]
    steps = _a_browser_job(job, config=None)
    _, checkout = _step(steps, _uses("actions/checkout@"))
    assert "with" not in checkout, "CI tests the commit of the push"


def test_PWCI_02_ci_names_each_failed_test_in_the_summary() -> None:
    steps = _load(CI)["jobs"]["test-browser"]["steps"]
    last = steps[-1]
    assert last["if"] == "always()"
    run = str(last["run"])
    assert "scripts/ci_summary.py" in run and "--junit" in run
    assert "${{" not in run


# ─── frontend/playwright.config.ts ───────────────────────────────────


def test_PWCI_03_the_config_has_a_project_for_each_browser() -> None:
    text = PW_CONFIG.read_text(encoding="utf-8")
    for name, device in (("chromium", "Desktop Chrome"), ("webkit", "Desktop Safari")):
        assert re.search(rf"name: '{name}',\s*use: \{{ \.\.\.devices\['{device}'\] \}}", text), name
    # One retry in CI, and the trace of that retry shows the cause (plan, section 6).
    assert "retries: process.env.CI ? 1 : 0" in text
    assert "trace: 'on-first-retry'" in text
    # CI never tests a server that was already there: the job builds its own.
    assert "reuseExistingServer: !process.env.CI" in text
    # The junit file feeds the summary of the job (PWCI.02).
    assert "['junit', { outputFile: 'playwright-junit.xml' }]" in text


# ─── scripts/preflight.sh ────────────────────────────────────────────


def test_PWCI_04_the_full_preflight_runs_both_browsers_and_fast_skips_them() -> None:
    text = PREFLIGHT.read_text(encoding="utf-8")
    gate = 'gate "playwright chromium + webkit (CI)"'
    assert text.count(gate) == 1
    line = next(ln for ln in text.splitlines() if gate in ln)
    assert "npx playwright test --project=chromium --project=webkit" in line
    # The gate sits inside the --fast branch: the full run has it, --fast says SKIP.
    block = text[text.index("if [[ $FAST -eq 1 ]]; then") :]
    block = block[: block.index("\nfi\n")]
    assert gate in block
    assert "SKIP  playwright chromium + webkit (CI) — --fast" in block


# ─── release.yml ─────────────────────────────────────────────────────


def test_PWCI_05_I13_the_build_stamp_is_the_commit_the_build_checked_out() -> None:
    steps = _load(RELEASE)["jobs"]["build"]["steps"]
    for name in ("Build frontend", "Build + merge register.html (CE bundle)"):
        _, step = _step(steps, lambda s, n=name: s.get("name") == n)
        assert step["env"]["SPWS_BUILD"] == HEAD_SHA, name
    _, check = _step(steps, lambda s: s.get("name") == "Verify the build stamp")
    assert check["env"]["SHA"] == HEAD_SHA
    assert "github.sha" not in str(steps), "the triggering commit is not the built one"


def test_PWCI_06_check_1_reads_the_live_pages_before_the_prod_deploy() -> None:
    jobs = _load(RELEASE)["jobs"]
    job = jobs["live-check"]
    assert sorted(job["needs"]) == ["build", "deploy-cert", "deploy-pages"]
    steps = _a_browser_job(job, config="playwright.live.config.ts")
    _, checkout = _step(steps, _uses("actions/checkout@"))
    assert checkout["with"]["ref"] == LIVE_SHA
    _, test = _step(steps, _runs("npx playwright test"))
    assert test["env"]["LIVE_SHA"] == LIVE_SHA
    assert test["env"]["LIVE_PHASE"] == "before-prod"
    # P7 A: a red check 1 stops the PROD deploy.
    assert "live-check" in jobs["deploy-prod"]["needs"]


def test_PWCI_07_check_2_reads_the_prod_pages_after_the_prod_deploy() -> None:
    jobs = _load(RELEASE)["jobs"]
    job = jobs["live-check-after-prod"]
    assert sorted(job["needs"]) == ["build", "deploy-prod"]
    steps = _a_browser_job(job, config="playwright.live.config.ts")
    _, test = _step(steps, _runs("npx playwright test"))
    assert test["env"]["LIVE_SHA"] == LIVE_SHA
    assert test["env"]["LIVE_PHASE"] == "after-prod"


def test_PWCI_08_the_live_check_holds_no_credential_and_writes_nothing() -> None:
    jobs = _load(RELEASE)["jobs"]
    for name in ("live-check", "live-check-after-prod"):
        text = str(jobs[name])
        secrets = set(re.findall(r"secrets\.([A-Z_]+)", text))
        assert secrets == {"TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"}, name
        assert "git push" not in text, name
        assert "environment" not in jobs[name], f"{name} needs no approval"


def test_PWCI_09_the_live_config_blocks_the_telemetry_request() -> None:
    text = LIVE_CONFIG.read_text(encoding="utf-8")
    assert "testDir: './live'" in text
    assert "webServer" not in text, "the live check opens the live sites only"
    for name in BROWSERS:
        assert f"name: '{name}'" in text
    guard = (ROOT / "frontend/live/telemetry-block.ts").read_text(encoding="utf-8")
    assert "**/rest/v1/rpc/fn_telemetry_record*" in guard
    assert "route.abort(" in guard
