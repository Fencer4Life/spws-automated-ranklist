# ADR-128: Browser Tests in CI and a Live Check of the Public Pages After a Release

**Status:** Accepted (proposed and accepted 2026-12-09). The user signed the plan `doc/plans/playwright-in-ci-brainstorm-2026-12-09.html` rev 5 in chat on 2026-12-09: <q>I sign off the plan. proceed</q>. The user approved the sheet `doc/plans/playwright-in-ci-sheet-2026-12-09.html` (A1 to A4) and signed this text on the same day: <q>Approve, sign, commit</q>. Not released yet.

**Date:** 2026-12-09

**Amends:** [ADR-011](011-artifact-release-pipeline.md) (the Release workflow: `deploy-prod` also needs the job `live-check`, and the new job `live-check-after-prod` runs after it), [ADR-127](127-each-page-moves-itself-to-the-newest-release.md) §1 (the build stamp is the commit that the job `build` checked out, issue I13) and its Consequences (VERGUARD.E2E runs in CI now).

**Relates to:** [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) rule G2 (the page ignores a lost telemetry request) and HFORM.E2E (in CI now), [ADR-109](109-environments-split-by-host.md) (github.io is CERT, WordPress is PROD), [ADR-079](079-event-self-registration-identity.md) (`register.html` on github.io reads PROD), [ADR-094](094-release-docs-only-skip.md) (the Release range starts at the last PROD deploy), [ADR-090](090-prod-surface-as-wordpress-menu-item.md) §6 (`main.ce.js` keeps its stable name).

**Source:** `doc/plans/playwright-in-ci-brainstorm-2026-12-09.html` (rev 5, signed 2026-12-09)

## Amendment (2026-12-10 — the Release runs no live check, for now)

The user decided this in chat on 2026-12-10, after the live checks failed again: <q>Yes, take them out</q>. The user also wrote: <q>prove to me they are stable before you tell me it is fixed</q>.

The facts: Release 48492474621 deployed step 1 of the telemetry fix of ADR-126. Its live checks failed 3 times on the same code. WebKit failed before PROD in attempt 1. Chromium failed after PROD in attempts 2 and 3.

In the one failure with a trace, the PROD server sent a page <q>One moment, please...</q>, not the WordPress page. That page made a check request, and `openresty/1.31.1.1` sent HTTP 404. A diagnostic run (48495659852) ran the same spec on the same build 20 times on GitHub runners. All 20 passed, in Chromium and WebKit. The cause is not known.

- `release.yml` has no job `live-check` and no job `live-check-after-prod`. `deploy-prod` needs `build`, `deploy-cert` and `deploy-pages`, as before this ADR.
- The spec `frontend/live/` and `frontend/playwright.live.config.ts` stay in the repository.
- CI (`test-browser`) and the full preflight still run the browser tests in Chromium and WebKit.
- PWCI.06 checks that the Release has no live check. PWCI.07 and PWCI.08 are retired.

**Open item:** find the cause of the failures, and fix it. Put the two jobs back only after 20 runs in a row pass on GitHub runners. Show the count to the user first.

## Amendment (2026-12-10, by [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) — the guard stops the new telemetry read too)

From release 3 of the amendment of 2026-12-10 of ADR-126, a public page sends its counts with GET to `fn_telemetry_ping`. The Telemetry collector counts each line of the edge log. Thus the telemetry guard of the live check (`frontend/live/telemetry-block.ts`) stops `**/rest/v1/rpc/fn_telemetry_ping*` in addition to `**/rest/v1/rpc/fn_telemetry_record*`. A page of an older release still posts to the old function. PWCI.09 checks the two patterns. The live check thus still adds no count to CERT or PROD.

## Context

The project had 70 browser tests (Playwright) in 6 files in `frontend/e2e/`. No gate ran them: not CI, not the preflight. Four defects of this project showed only in a browser. The last one was on PROD on 9 Dec 2026. An old `main.ce.js` from the browser cache asked for a dashboard file of an earlier release, and that file was gone (ADR-127). Vitest runs in jsdom, which has no layout, no real cache and no real network.

Three things differ between the built files and the live sites. They are the WordPress page body, the database keys, and the load of `main.ce.js` across origins. No test read the live pages after a release.

Two defects came out of the research for this decision:

- **I13.** The job `build` of `release.yml` checks out the newest `main` and records that commit in `steps.head.outputs.sha`. `deploy-cert` and `deploy-prod` deploy that commit. But the build stamp of ADR-127 was `github.sha`, the commit that started the run. When `main` moved between the CI run and the Release, the stamp named an older commit than the files.
- **I14.** A red CI job sends no Telegram message. Only the job "Override files" sends one.

Measured on 9 Dec 2026 (CI run 48398512772, Release run 48398958391): pytest 117–136 s, pgTAP 92–105 s, Vitest 66–89 s. The Release: build 94 s, deploy-pages 9 s, deploy-cert 53 s, deploy-prod 61 s. The repository is public, so the runner minutes are free.

## Decision

### 1 · The browser tests are a CI job for each browser

`ci.yml` has the job `test-browser`, a matrix of `chromium` and `webkit` with `fail-fast: false`. WebKit is the engine of Safari on each iPhone. Each job:

1. It installs the dependencies (`npm ci`).
2. It restores the browser files from the runner cache (`~/.cache/ms-playwright`). The key holds the browser and the lock file.
3. It installs the browser and its system libraries (`npx playwright install --with-deps`).
4. It runs `npx playwright test --project=<browser>`. The config builds the bundle and starts the preview server.
5. It keeps the report of a red run for 7 days.
6. If it failed, it sends a Telegram message (I14).
7. It writes its section of the run summary, with each failed test by name (`scripts/ci_summary.py`).

A red job fails CI, and the Release starts only after a green CI. The jobs run at the same time as the other CI jobs. They run at each push, also for a push of documents only. The Release deploys the range since the last PROD deploy (ADR-094). Thus a skip in CI can put an untested commit into a later release.

`frontend/playwright.config.ts` has the projects `chromium` and `webkit`. In CI it has one retry with a trace, 4 workers, a JUnit file and an HTML report. CI never uses a server that was there before the job.

### 2 · The full preflight runs the same tests

`scripts/preflight.sh` has the gate "playwright chromium + webkit (CI)". `--fast` skips it, as it skips pgTAP.

### 3 · Three new tests close known gaps

| Test | What it proves | File |
| --- | --- | --- |
| N1 | Two real builds of `main.ce.js` with two build stamps, served with `max-age=600`. An open page moves to the second build (N1.1). An open drilldown window holds the move until it closes (N1.2). | `frontend/e2e/version-move-real-bundle.spec.ts` |
| N2 | The registration form in the real bundle, with a stub in place of the database. The test types an entry, sends it and sees the payment step with its styles. The test fails on a request that has no stub. | `frontend/e2e/registration-form.spec.ts` |
| N3 | A click on a fencer of the ranklist opens the drilldown window. The close button, the Escape key and a click outside close it. | `frontend/e2e/ranklist-drilldown.spec.ts` |

### 4 · A live check reads the public pages after a release

`frontend/playwright.live.config.ts` and `frontend/live/public-pages.live.spec.ts` open the live sites. The check only reads. It never sends a form.

| Page | Database | Shows |
| --- | --- | --- |
| github.io app | CERT | the rows of the ranklist |
| github.io calculator and scoring table | CERT | the rows of the table |
| github.io `register.html` | PROD | the registration element |
| `/ranking/`, `/znajdz-zawody/` | PROD | the rows of the ranklist, the event cards |
| `/kalkulator-punktow/`, `/tabela-punktacji/` | PROD | the rows of the framed table |

For each page the check proves (LIVE.01–05):

1. github.io serves the release: `version.json` and `main.ce.js` hold `LIVE_SHA`. The CDN can serve the old file for a short time. Thus the check asks again for up to 5 minutes.
2. The page answers 200, and its data arrives.
3. A script of the page holds the build stamp. The page loads one time, thus the version guard does not move it.
4. Each telemetry request stops in the browser (section 5).
5. The browser reports no error.

**Check 1** (`live-check`, a matrix of both browsers) runs after `deploy-pages` and `deploy-cert` on the CERT and PROD pages. At that moment the PROD pages already load the new `main.ce.js`. `deploy-prod` needs check 1, so a red check 1 stops the PROD deploy and sends a Telegram message.

**Check 2** (`live-check-after-prod`) runs after `deploy-prod` on the PROD pages, now with the new PROD database. It can stop nothing more, so a red check 2 sends a Telegram message at once.

Both jobs check out the commit of the release (`needs.build.outputs.sha`). They hold no credential but the Telegram secrets, and they need no approval.

### 5 · The live check sends no telemetry count

The user's rule of 9 Dec 2026: <q>lets not disturb PROD telemetry</q>. The page posts its counts to `/rest/v1/rpc/fn_telemetry_record` on `pagehide`, on a hidden tab and every 30 s. `frontend/live/telemetry-block.ts` puts a route on the browser context. Thus the route also stops the keepalive request of a page that closes. The page ignores the lost request (ADR-126, G2).

The check leaves each page to force the send. On a page with telemetry, the check fails if the guard stopped no request. On each page, the check fails if a telemetry request got a response.

The proof on CERT, 9 Dec 2026: the CERT app sends its counts to the CERT host, and CERT lets the anon role call `fn_telemetry_record`. The sums of `tbl_telemetry_view.int_views` and `tbl_telemetry_count.int_count` were 0 before and 0 after 18 runs of the CERT pages.

### 6 · The build stamp is the built commit (I13)

The two build steps get `SPWS_BUILD: ${{ steps.head.outputs.sha }}`, and the step "Verify the build stamp" compares with the same value. `release.yml` has no `github.sha` in the job `build`. The live check compares with `needs.build.outputs.sha`, the same commit.

### 7 · A finding of WebKit: the tab strip of the Health dashboard

HFORM.E2E failed in WebKit in 3 of 45 runs. The test taps the arrow › and then the last tab. The tab strip set its position at once. But WebKit went on with the smooth move of the arrow, and the selected tab ended out of view. With a wait after the arrow, 45 of 45 runs passed. Thus the defect is in the tab strip, and an admin with an iPhone can meet it.

`scrollTo` with `behavior: 'instant'` did not stop the smooth move in WebKit (14 of 180 runs failed). The fix: after a selection, the strip keeps the selected tab in its centre for 700 ms. Each scroll event in that time puts the tab back, and a tap on an arrow ends that time at once. After the fix, 180 of 180 runs passed in WebKit. HDASH.20b (Vitest) proves the rule.

### 8 · The diagrams

![Flow diagram: on LOCAL the preflight gives its result to the push. A push to main starts the CI jobs and the two jobs Browser tests. Each job gives its result to the Release gate. The Release writes the published pages, and the live check reads them.](../assets/diagrams/browser-tests-ci-flow.svg)

![Sequence diagram: a push to main starts the job Browser tests for each browser. The job builds main.ce.js, starts the preview server and runs the 77 tests. The job writes its section of the run summary. If a test fails, the job sends a Telegram message and the Release does not start.](../assets/diagrams/browser-tests-ci-sequence.svg)

![Sequence diagram: after deploy-pages and deploy-cert, the Release starts live check 1. The browser opens each public page, checks the rows, the stamp and the errors, and stops the telemetry request. If each page passed, deploy-prod can start. If a page failed, a Telegram message goes out and PROD is not deployed. After deploy-prod, check 2 does the same on the PROD pages.](../assets/diagrams/browser-tests-live-check-sequence.svg)

## Alternatives considered

1. **A workflow of its own, and the Release waits for it before `deploy-pages`.** Rejected. It saves about one minute of the Release, but it puts new gate code into the release path. A defect of that code can deploy a commit with red browser tests and give no sign. A CI job cannot: the Release starts only after a green CI.
2. **A workflow that only reports.** Rejected. `deploy-pages` has no PROD gate, so a broken screen reaches the WordPress pages at once.
3. **Chromium only.** Rejected by the user: both browsers now. All 70 tests that existed passed in WebKit on LOCAL, so WebKit adds no known failure.
4. **No CI run for a push of documents only.** Rejected. The Release deploys a range of commits (ADR-094), and a skipped commit can be part of a later release.
5. **A live check that only sends a message.** Rejected by the user's rule <q>QUALITY FIRST</q>: a red check 1 on CERT or on PROD stops the PROD deploy.
6. **A live check on CERT only.** Rejected by the user: the PROD pages are in the check, and the telemetry guard keeps the PROD counts clean.

## Consequences

- New files: `frontend/e2e/version-move-real-bundle.spec.ts`, `frontend/e2e/registration-form.spec.ts`, `frontend/e2e/ranklist-drilldown.spec.ts`, `frontend/playwright.live.config.ts`, `frontend/live/public-pages.live.spec.ts`, `frontend/live/telemetry-block.ts`, `frontend/scripts/health/serve.d.mts`, `frontend/scripts/health/example.d.mts`, `python/tests/test_browser_tests_in_ci.py`, three diagrams.
- Changed: `ci.yml` (the job `test-browser`), `release.yml` (the two live-check jobs, `deploy-prod` needs `live-check`, the stamp of I13), `frontend/playwright.config.ts`, `frontend/tsconfig.json` (svelte-check reads `e2e/`, `live/` and the two Playwright configs), `frontend/vite.config.ts` (Vitest skips `live/`), `scripts/preflight.sh`, `scripts/ci_summary.py` (`--junit-label`, the wall time of a Playwright run), `.gitignore`, `frontend/src/components/health/TabStrip.svelte` (section 7), `python/tests/test_release_docs_only_gate.py` (the new `needs:` lines).
- The browser tests: 77 tests in 9 files, in each browser: 154 runs, 59 s on LOCAL.
- The workflow actions `actions/cache` v6 and `actions/upload-artifact` v7 run on Node 24 (WFNODE.01).

| Test IDs | What they prove | Layer |
| --- | --- | --- |
| PWCI.01–02 | The CI job for each browser, its alert and its summary | pytest |
| PWCI.03 | The projects, the retry, the trace and the JUnit file of the config | pytest |
| PWCI.04 | The full preflight runs both browsers, and `--fast` skips them | pytest |
| PWCI.05 | The build stamp is the built commit (I13) | pytest |
| PWCI.06–08 | Check 1 before `deploy-prod`, check 2 after it, no credential, no write | pytest |
| PWCI.09 | The live config opens only the live sites, and the guard stops the telemetry | pytest |
| CISUM.09 | The summary names Playwright and gives the wall time of the run | pytest |
| HDASH.20b | The tab strip keeps the selected tab in view after a smooth move (section 7) | Vitest |
| N1.1–N1.2, N2.1, N3.1–N3.4 | Section 3 | Playwright |
| LIVE.01–05 | Section 4 | Playwright, live |

Not fixed, recorded:

- `main.ce.js` is above the size budget of 1,300 kB, and the build warns (I9, ADR-127).
- N1 does not open the Health dashboard after a move: that needs an admin session with a second factor. VERGUARD.10 (Vitest) and VERGUARD.E2E (a small test bundle) keep that path.
- No `actionlint` check of the workflow files: LOCAL does not have the tool. The workflow tests read the YAML.
- The time that the new jobs add to CI and to the Release is measured on the first run after the push.
