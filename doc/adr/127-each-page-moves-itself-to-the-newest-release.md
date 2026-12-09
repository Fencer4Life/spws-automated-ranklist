# ADR-127: Each Page Moves Itself to the Newest Release

**Status:** Accepted (proposed and accepted 2026-12-09). The user signed the plan in chat on 2026-12-09: <q>Sign as recommended</q>. The user approved the sheet `doc/plans/version-guard-sheet-2026-12-09.html` (S1 to S5) and signed this text on the same day: <q>Approve, sign, commit</q>. It is on CERT and PROD since 2026-12-09 (main 337c8125, Release run 48398958391). On github.io, `version.json` and both bundles hold the stamp 337c8125.

**Date:** 2026-12-09

**Amends:** [ADR-016](016-supabase-auth-totp-mfa.md) "Session Management": after a move of the version guard the page keeps the admin sign-in. The 59-minute limit does not change, and it counts from the first sign-in.

**Relates to:** [ADR-090](090-prod-surface-as-wordpress-menu-item.md) §6 (`main.ce.js` keeps its stable name), [ADR-126](126-telemetry-anonymous-counts-form-registry-health-dashboard.md) guard G6 (the dashboard file is a dynamic import with a content hash, TMPERF.07 and TMPERF.08), [ADR-109](109-environments-split-by-host.md) (github.io is CERT and WordPress is PROD, and one Pages deploy serves both), [ADR-083](083-server-enforced-authorization.md) (the database checks `aal2`, not the page), [ADR-094](094-release-docs-only-skip.md) (a release that changes only documents builds nothing and moves no page), [ADR-007](007-shadow-dom-deferred.md) (the custom elements use a shadow root).

**Source:** `doc/plans/page-moves-to-newest-release-plan-2026-12-09.html` (rev 3, signed 2026-12-09)

## Context

On 9 Dec 2026 the Health dashboard did not load on PROD: <q>Failed to fetch dynamically imported module: …/assets/HealthDashboard-3zbNpBRs.js</q>.

1. The admin page ran an old `main.ce.js` from an open page or from the browser cache (`max-age=600` on github.io).
2. The old `main.ce.js` holds the name of the dashboard file of its own release. The release `fcb1dd64` changed the dashboard (`lib/health/slice.ts`, `lib/health/text.ts`), so the build gave the dashboard file a new name.
3. Each Pages deploy replaces all the published files. The old dashboard file was gone, and github.io answered 404.

A plain reload did not repair it. In a real browser with `max-age=600`, a reload ran the old `main.ce.js` again from the cache, and the import failed again (proof P1 of the plan). A hard reload repaired it.

A build test of 2026-12-09 showed when a release renames the dashboard file:

| Change | Dashboard file of `main.ce.js` (PROD) | Dashboard file of the github.io app (CERT) |
| --- | --- | --- |
| A text of a public component only | the same name | — |
| A shared module that the dashboard also uses | the same name | a new name |
| The dashboard itself | a new name | a new name |

The dashboard file imports about 50 parts of `main.ce.js` by short names (`$`, `A`, `B` …). The build chooses these names again for each build. An old dashboard file with a new `main.ce.js` can thus get the wrong parts.

The user rejected two answers:

- Rev 1 kept the files of old releases on github.io for 14 days. The user: <q>I do not want to keep old versions. i want to enforce upgrade to the newest version</q>.
- A dashboard file that keeps its name over releases. The user: <q>if integrity on stake .. lets keep the whole binary coherent and tested as a whole</q>.

## Decision

Each page runs one whole release. A version guard in each page finds a new release and moves the whole page to it. The files of two releases never mix.

### 1 · The build stamp

- The two build steps of `release.yml` get `SPWS_BUILD` with the commit SHA.
- The Vite plugin `frontend/build/versionStamp.ts` puts it into each bundle as `__SPWS_BUILD__`. The app build writes `version.json` (`{"build": "<SHA>"}`) at the top of the site.
- A build with no `SPWS_BUILD` (LOCAL, the tests) gets `dev` and writes no `version.json`. A value that is not a SHA stops the build.
- The step "Verify the build stamp" runs before `configure-pages`. It stops the release if `version.json`, `main.ce.js` or the github.io app does not hold the SHA.

### 2 · The version guard

`frontend/src/lib/versionGuard.ts`. `main.ce.ts` and `main.ts` start it one time for each page.

- **The checks:** the start, a tab that is visible again, every 5 minutes in a visible tab, the dashboard, a failed import.
- **A check:** the guard reads `version.json` with `cache: 'no-store'` and a time value in the address. If the read fails, or the build is the build of the page, nothing occurs.
- **A move:** the guard writes the move record, refreshes its bundle file and the page in the browser cache (`fetch` with `cache: 'reload'`), and reloads the page.
- **A hold:** each window (`role="dialog"`) holds the move while it is open, through `{@attach holdMove}` on its dialog element. The registration form holds from the first typed character until it sends the entry. The move comes at the next check after the hold ends. The shadow root of the custom elements hides a window from the document, so each window holds by itself.
- **The limit:** no second move to the same build within 2 minutes. A stale cache thus cannot reload the page again and again.
- The stamp `dev` switches the guard off.

### 3 · The admin page and the dashboard

`DashboardLoader.svelte` (an admin component, not in `components/health/`) gets the dynamic import from `App.svelte`. It asks the guard for a check before the import, and for a move after a failed import. If the guard stops the move, it shows the text of today, the texts `version_move_failed` and `version_move_button`, and the error. The button moves with no limit. `version_moving` shows while the page moves.

### 4 · The admin stays signed in

Before a reload, the move record (`sessionStorage`, key `spws-version-move`) gets the time, the build, the view and the start of the admin session. After the reload, `App.svelte` reads it one time and deletes it, and `restoreAfterMove()` (`admin-auth.svelte.ts`) checks:

1. The record is not older than 60 seconds, and the page had a signed-in admin.
2. The Supabase session exists and has the level `aal2`.
3. The admin session started less than 59 minutes ago. If not, the page signs out.

Then the page sets the admin state and opens the view of the record. The 59-minute timer continues from the start in the record, so a move never makes the session longer. Any other load, a manual reload included, opens the sign-in as before. The rule gives no new right: the Supabase session gives the same access to the database before the reload.

### 5 · The diagrams

![Flow diagram: the Vite build gives the new files and version.json, with the build stamp, to dist. The stamp check reads dist. The Pages deploy replaces all the published files. In the browser, the version guard reads version.json, gets holds from the windows and the registration form and a failed import from the admin page, refreshes the browser cache, writes the move record and reloads the page.](../assets/diagrams/version-guard-flow.svg)

![Sequence diagram: an open page with an old version moves itself to the newest version.](../assets/diagrams/version-guard-move-sequence.svg)

![Sequence diagram: the admin opens the Health dashboard after a release.](../assets/diagrams/version-guard-dashboard-sequence.svg)

![Sequence diagram: after a move, the admin page keeps the sign-in.](../assets/diagrams/version-guard-signin-sequence.svg)

## Alternatives considered

1. **Keep the files of old releases on github.io for 14 days** (plan rev 1). Rejected by the user: an old page would run an old release for days. It also needed a script that reads the live site during each release.
2. **Keep the name of the dashboard file over releases.** Rejected by the user: an old dashboard file would run with a new `main.ce.js`. The short names of the shared parts change with each build. One tested release is more important.
3. **The admin signs in again after a move** (plan rev 2). Rejected by the user: <q>I do not want to relogin for sure</q>.
4. **Keep the sign-in after each reload, also a manual reload** (option B of decision D3). Not chosen: it changes the rule of today for each load. The code can do it later with no new part.
5. **Headers that stop the cache.** Not possible: GitHub Pages sets its own headers.
6. **A service worker that holds the files of a release.** Rejected: one more part that keeps old files, the opposite of the aim.

## Consequences

- New files: `frontend/build/versionStamp.ts`, `frontend/src/lib/versionGuard.ts`, `frontend/src/components/DashboardLoader.svelte`, `frontend/tests/versionStamp.test.ts`, `frontend/tests/versionGuard.test.ts`, `frontend/tests/versionGuard.holds.test.ts`, `frontend/tests/admin-auth.restore.test.ts`, `frontend/tests/helpers/FakeDashboard.svelte`, `frontend/e2e/version-guard.spec.ts`, `python/tests/test_release_build_stamp.py`, four diagrams.
- Changed: `release.yml` (two `SPWS_BUILD` lines and the stamp check), the two Vite configurations, `main.ce.ts`, `main.ts` and `App.svelte`.
- Also changed: `admin-auth.svelte.ts` (`ADMIN_TIMEOUT_MS` moves here from `App.svelte`), the 13 windows, `RegistrationForm.svelte` and the two shared locale files (three keys).
- Also changed: the Form registry (`DashboardLoader` is an admin component) and `tsconfig.json` (`build/`).
- After a release, a visitor with an open page gets a reload: when the tab is visible again, or in at most 5 minutes. A selection that the page does not keep in its address goes back to its start value.
- The pages that are open at the release of this decision have no guard. They move at their next load.

| Test | What it proves | Layer |
| --- | --- | --- |
| VERSTAMP.01 | The plugin puts the stamp into the bundle and writes `version.json`. No stamp gives `dev`. A value that is not a SHA stops the build | Vitest |
| VERSTAMP.02 | `release.yml` gives `SPWS_BUILD` to the two build steps. The stamp check runs before `configure-pages` and stops a wrong stamp | pytest |
| VERGUARD.01–08 | The same build, the move, the hold, the read past the cache, a failed read, the stamp `dev`, the 2-minute limit, the checks | Vitest |
| VERGUARD.09 | Each window and the registration form hold | Vitest |
| VERGUARD.10 | The dashboard loader: the check first, the move after a failed import, the stopped move, the texts | Vitest |
| VERGUARD.11–12 | The kept sign-in, and the sign-in as before in each other case | Vitest |
| VERGUARD.E2E | In Chromium with `max-age=600`: the move past the cache and the move record over the reload. Also the visible tab, the hold, the failed import and the limit | Playwright |

Not fixed, recorded:

- `main.ce.js` was 1,379,629 bytes before this decision, above the budget of 1,300 kB (`chunkSizeWarningLimit`), and the build warns. The guard adds 4.9 kB. A change of the budget needs its own decision.
- VERGUARD.E2E runs on LOCAL only, until the plan for Playwright in CI.

## Amendment (2026-12-09) — the stamp is the built commit, and the browser tests run in CI

**Status of this amendment:** Accepted (signed 2026-12-09: <q>Approve, sign, commit</q>), with [ADR-128](128-browser-tests-in-ci-and-live-check-after-release.md).

- §1: the two build steps get `SPWS_BUILD: ${{ steps.head.outputs.sha }}`, the commit that the job `build` checked out, and the stamp check compares with the same value. The value was `github.sha`, the commit that started the run. When `main` moved between the CI run and the Release, the stamp named an older commit than the files (issue I13). VERSTAMP.02 and PWCI.05 prove it.
- Consequences: VERGUARD.E2E runs in CI, in Chromium and WebKit (ADR-128 §1). N1 of ADR-128 adds the move of the real `main.ce.js` and the hold of the real drilldown window.
