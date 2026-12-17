# ADR-120: FencingTimeLive Is Read Under a Daily Cap, With One Reused Session and a Name

**Status:** Accepted (signed by the user in chat on 2026-11-04, "F4 - B, the rest as recommended", on `doc/plans/ftl-daily-read-budget-2026-11-04.html`); implemented test-first on branch `claude/ftl-read-cap-and-reused-login`; released to CERT and PROD 2026-11-04 (main `7f35731a`, CI run 41796842076, Release run 41797115355) **Amended 2026-12-04 (FR-186):** §3's four cycles are gone. An FTL event follows the cycles of every other event. Built test-first and released to CERT and PROD on 2026-12-04 (main `20bc90f2`, CI run 47290142620, Release run 47290495885). **Amended 2026-12-06 by [ADR-124](124-results-delay-of-fencingtimelive.md) (released to CERT and PROD on 2026-12-06, main `0a2e6ab3`):** the delay of FencingTimeLive (see the amendment of that date).
**Date:** 2026-11-04
**Amends:** [ADR-068](068-ftl-www-host-and-session-cache.md) (its deferred alternative, the session kept across processes, is now the rule; every request carries a name), [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) (§4: an event read only from FTL is taken at four hours a day and compared by its schedule alone, and a new verdict `budget`; G42 A (2): an FTL event is dry-read only the day before it starts; G45 A: a completed FTL event is no longer re-read automatically, and one event is re-read by hand)
**Relates to:** [ADR-083](083-server-enforced-authorization.md) (the two new tables are deny-by-default, service role only), [ADR-108](108-promote-replays-verified-cert-ingestion.md) §7 (the close's schedule check, which the sync's FTL compare reuses), [ADR-036](036-prod-export-local-mirror.md) (the PROD seed export names its tables one by one and never these)
**Source:** `doc/plans/ftl-daily-read-budget-2026-11-04.html`, `python/scrapers/ftl_auth.py`, `python/scrapers/ftl_ledger.py`, `python/pipeline/promotion/results_sync.py`, `python/pipeline/source_regression.py`, `supabase/migrations/20261104000001_ftl_read_ledger.sql`, `supabase/migrations/20261104000002_ftl_session.sql`, `supabase/migrations/20261104000003_results_sync_budget_verdict.sql`

## Context

FencingTimeLive (FTL) refused the pipeline account's sign-in from the night of 1 to 2 November 2026 ("please contact customer support", [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) G63). The Actions logs and this machine's session records put the block between 22:08 UTC on 1 Nov, the last accepted sign-in, and 06:54 UTC on 2 Nov, the first refused one, with nothing of ours signing in between: FTL acted after the day, on the day's volume.

That day the pipeline sent FTL about 700 requests and 13 sign-ins, from GitHub's runners and one developer machine, all under the HTTP client's default name `python-httpx`:

- two full source re-reads (ADR-119 G45), each reading every international event of the last 30 months whole, about 150 requests apiece, most of them events completed months before;
- 8 to 10 read-only re-reads on LOCAL during an investigation, about 400 requests;
- the daily close and the results sync, a handful.

Nothing counted these requests. Every process signed in afresh, because ADR-068 keeps the 10-day session inside one process only and deferred keeping it across runs. The hourly sync compared an FTL event in progress by reading every final listing every hour, 13 × (1 + L) requests a day for L listings, to learn that nothing had changed. After 2 Nov FTL's edge also answers 403 to any request named `python-httpx/…`; a request named for the association is answered.

FTL's Terms of Use (10 March 2026) allow automated reading only under a written agreement; the user writes to FTL. Meanwhile the ranking needs FTL's results, and the user installed a new login on 4 Nov (one check, under the name below, signed in and read a schedule).

## Decision

### 1 · Every request and sign-in is drawn from the day's cap before it is sent

`python/scrapers/ftl_auth.py` is the one FTL client; every reader already opens it with `get_authed_ftl_client`. The client takes a ledger: before its first request it draws ten requests, and draws again when they are used; a sign-in is drawn on its own, after the requests, so a day with no request left spends no sign-in. A draw is granted up to the day's cap, **120 requests and 2 sign-ins a Warsaw day** (F1 A); a sign-in is granted whole or not at all. When the cap is spent the client raises `FtlBudgetSpent` (an `FtlAuthError`) before anything is sent. On close it gives back the requests it drew and did not use.

The ledger is one CERT row per day, `tbl_ftl_read_ledger`, written through `fn_ftl_ledger_take` and `fn_ftl_ledger_give_back` with the Management API and the access token every FTL step already holds (`python/scrapers/ftl_ledger.py`). CI and LOCAL draw from the same row (F2 A), so the count is the account's. **No ledger, no read:** a process that cannot build one, without the access token, reads no FTL at all. Every workflow step that holds the FTL login holds the token (FTL.WF.01); `phase5-event-runner`, `populate-urls` and `scrape-tournament` gained it. The audit tool's FTL branch, which fetched FTL's data with a bare `httpx.get`, goes through the client.

A run that read FTL ends with "FTL today: n/120 requests, m/2 sign-ins".

### 2 · One session, captured at the sign-in and reused for its life

FTL's session cookie is valid a fixed 10 days from its sign-in and not extended by use (ADR-068). The client takes a session store: the session this process holds, else the stored one, else a sign-in, whose cookie and expiry are stored right after it, before any other request. A session within 12 hours of its end is renewed. A resource that bounces to the login page drops the stored session, only if it is still the cookie this client used, so a newer one another run stored is kept; the next read signs in. A refused sign-in stores nothing and is still remembered per process (ADR-119 G71).

The store is one CERT row, `tbl_ftl_session` (`fn_ftl_session_get`, `fn_ftl_session_put`, `fn_ftl_session_drop`), shared by CI and LOCAL: one sign-in serves every run for 10 days, so at most three sign-ins a month, none in a month without an FTL read. The cookie is a credential: service role only, never the password, never in an error (a failed store raises with the error's kind only), never in the PROD seed export, never in GitHub's Actions cache, which a pull request's workflow could restore in this public repository.

### 3 · FTL is read when it can have changed, and not otherwise

- **Four cycles a day** (F3 A). The results sync takes an event whose every source is an FTL schedule (`ftl_only`) only in the cycles of the UTC hours 08, 12, 16 and 20, by the hour the cycle was due; the other cycles leave it for the next of these and name it in the select's log. A manual `sync <code>` always takes its event. Other engines stay hourly.
- **The schedule alone.** Such an event, except a PZSz event whose compare also hashes its start lists (ADR-119 G35), is compared by its schedule (`schedule_unchanged`): its links are the latest finished CERT run's, and the schedule read now hashes as that run recorded it, exactly as the daily close checks it (ADR-108 §7). One request. Unchanged: nothing to do, or promote only when PROD is behind. Changed, or no run: the cycle ingests, and the ingest reads every final listing as before. The outcome takes the new listings from the two runs.
- **The cap is a verdict.** A cycle stopped by the cap records `budget`, sends one ⏸ line and pauses nothing; the next day's allowance reads the event. From 80% of the cap a cycle's line carries the day's count.
- **Verification reads** (F4 B). The weekly source re-read leaves out a completed event read only from FTL, counted in its line; an open FTL event is still re-read weekly, to catch a listing corrected after its ingest. An FTL event is dry-read only the day before it starts. One event, completed or not, is re-read by hand: `source-regression.yml` with `event_code`.
- **Pacing.** Two FTL requests are at least `FTL_PACE_SECONDS` apart (1 second).

### 4 · The client says who it is

Every request carries `User-Agent: SPWS-ranklist/1.0 (Polish Veterans Fencing Association ranking; reads final results)` (F7 A). FTL can see, allow or refuse the reader by name. One account at a time: no pool of accounts, no switch when one is refused, no browser's name.

### 5 · What a day costs

With no FTL event in progress (most days): nothing, or one schedule read for an event waiting to close or starting tomorrow. With one in progress (an EVF weekend, about 25 listings): four schedule reads, the close's one, and two or three ingests of 1 + L, about 40 to 80 requests, and a sign-in at most once in 10 days. The cap, 120, is a sixth of the day that got the account blocked.

## Alternatives considered

1. **Rotate between several logins** (proposed 4 Nov: four aliases of one mailbox, one password). Rejected: taking the next account because the last was cut off is working round FTL's block; FTL can link the accounts by mailbox and by the machines that sign in, and could block the association outright.
2. **Ask FTL first, read nothing until it answers.** Not chosen by the user: the ranking needs results now. The letter to FTL stays the user's, and this ADR gives it a rate and a name to offer.
3. **Present the client as a browser.** Rejected: a disguise is exactly what FTL's monitoring is right to block.
4. **Keep the session in GitHub's Actions cache.** Rejected: in a public repository a pull request's workflow can restore it.
5. **A cap in a file per machine, LOCAL apart from CI** (F2 B). Rejected: the account's total would be no one's; a LOCAL day would cost a sign-in of its own.
6. **Hourly FTL cycles, each one request** (F3 C). Rejected for four: results show within four hours, and the rate is the one to offer FTL.
7. **No weekly re-read of open FTL events** (F4 A). Rejected by the user (F4 B): it is what catches a place corrected inside a listing already stored before the close.

## Consequences

- New: `python/scrapers/ftl_ledger.py`; migrations `20261104000001_ftl_read_ledger.sql`, `20261104000002_ftl_session.sql`, `20261104000003_results_sync_budget_verdict.sql`; pgTAP 125, 126, 127.
- Changed: `ftl_auth.get_authed_ftl_client` (ledger, session store, pace, name; `use_stores`, `ftl_today_line`, `Grant`, `StoredSession`, `FtlBudgetSpent`); `results_sync` (`ftl_only`, `schedule_only`, `schedule_unchanged`, `FTL_HOURS`, the `budget` verdict, the day's count, the run query's link); `source_regression` (`completed_ftl`, `dry_read`, `--code`); `audit_results.scrape_url`; four workflows (`source-regression.yml` takes `event_code`; three steps gained the access token).
- Tests: FTL.BUDGET.01–09, FTL.SESSION.01–05, FTL.NAME.01, FTL.PACE.01 (`test_ftl_auth.py`); FTL.STORE.01–05, FTL.WF.01, FTL.SEED.01 (`test_ftl_ledger.py`); SYNC.FTL.01, SYNC.SEL.06–09, SYNC.CYCLE.10–16 (`test_results_sync.py`); SRC.REGR.10–13 (`test_source_regression.py`); SYNC.PAUSE.01 now reads the latest migration's verdict CHECK. The test suite's conftest gives every test no ledger, no pace and no access token, so no test reaches CERT or FTL.
- A LOCAL run that reads FTL needs the access token in `.env` and draws from CERT's cap.
- The `ftl-scrape` skill, the handbook's ingestion, workflow-catalog, security-posture, codebase-map, operator-runbook and local-development pages describe these rules.
- Not changed: the daily close's read (one schedule per open event), the ingest's read (the event written whole), every other engine's rhythm, the eight workflows' FTL secrets.

## Open items

- **FTL's answer.** The user writes to FTL's support. If FTL sets another rate or offers an API, the cap and the hours change with it; this ADR is then amended.
- **Live proof** after release: the first FTL read of CI signs in once and stores the session; the next reads use it; a cycle's log ends with the day's count.

## Amendment (2026-11-04, closing plan rev 5, K1–K3, B12) — the second block: no FTL request until FTL answers, a switch, a recorded refusal, one gate for every reader

**Status:** Signed by the user in chat on 2026-11-04 ("All A" on `doc/plans/closing-plan-end-all-work-rev4-2026-11-04.html`, rev 5); built test-first on branch `claude/ftl-read-cap-and-reused-login`.

**What happened.** The new login was refused by FTL on the evening of 4 November 2026, the day this ADR was released. The day's whole traffic, from the ledger and every run's log: 31 requests and 2 sign-ins (a 3-request login check at about 07:00 UTC; the by-hand re-read of `IMSW-2025-2026` at 18:57 UTC, 27 requests one second apart from a GitHub runner, the first automated session under this ADR; one request at 20:08 UTC, answered 403, the account already blocked). The live proof of §2 came with the first read (run 41892095981: one sign-in, the session stored, 27 counted, the unused draw given back). No limit of volume was hit. FTL refuses an automated reader as such, which its Terms of Use forbid without a written agreement, and the name of §4 made the reader identifiable; whether a person or a rule acted, nothing in our records can tell.

- **No FTL request of any kind**, from CI or from a developer machine, until FTL answers the user's letter: no diagnostic, no "light check", no new account, no disguise. The stored session was deleted on CERT (K1) and the user removes the two FTL secrets from the repository; without them the client reads nothing.
- **§1, a switch (K2).** The client honours the repository variable `FTL_READS`: when it is `off`, every FTL read fails before anything is drawn or sent, with one line, "FTL reads are off (FTL_READS=off): nothing was sent"; any other value reads as before (FTL.OFF.01–02). Every workflow step that holds the FTL login passes it from `vars.FTL_READS` (FTL.WF.02). It is set to `off` while FTL deliberates and cleared by one change when FTL says yes, without touching a secret.
- **§4, a recorded refusal.** On a 403 the client prints the status, the URL and the body's first 300 characters to the run's log, never the cookie; the caller's error is unchanged (FTL.403.01). The 403 of 4 November kept no body.
- **One gate for every reader (B12).** A sweep of every FTL read found one path outside the gate: `review_cli.Fetcher`, built without a client, fetched an FTL results page with a plain `httpx.Client` (the fallback for a URL that is no schedule and no other engine, reached by the international reader's other-engine path, the Phase 5 runner and the interactive review). No event held such a link. `Fetcher._get` now sends every `fencingtimelive.com` URL through `get_authed_ftl_client` when it holds the default client (FTL.BUDGET.10). Every scheduled reader (the domestic and international ingest, the sync's compare, the daily close, the EVF sync's repair, the link checks and the tools) was already gated, and all eight workflows holding the login carry the access token the ledger needs.
- **Open items, updated.** The live proof is done (above). What waits for FTL's answer: Liège's re-ingest (ADR-119 G67), the Plovdiv proof read of ADR-105's amendment, and the reuse proof across two runs.

## Amendment (2026-11-29, by ADR-121) — the FTL_API reader has its own cap, and the Tournament Events List is kept

[ADR-121](121-ftl-final-results-api-reader.md) gives FencingTimeLive a second reader, the FTL_API reader, and makes it the reader in use. Two parts of this record change:

- §1: the FTL_API reader draws each request from the same ledger, in its own column `int_api_requests` (`fn_ftl_api_ledger_take`, `fn_ftl_api_ledger_give_back`). Its cap is 1200 requests a day. The old reader keeps its column and its cap of 120.
- §3: the Tournament Events List of one event goes out at most one time in 15 minutes, as the document of the API asks. The reader keeps the last response on CERT (`tbl_ftl_events_list`) and gives it again in those 15 minutes. It never waits.

The switch `FTL_READS` stays `off`, so no run reads an FTL page. §2 and §4 apply to the old reader only.

## Amendment (2026-12-04, FR-186) — an FTL event follows the cycles of every other event

**Source:** `doc/plans/results-sync-hourly-only-on-event-days-2026-12-02.html` rev 3, Q6 A and Q7 A, signed by the user in chat on 4 December 2026 ("All as recommended").

§3 took an event read only from FencingTimeLive only in the cycles of the UTC hours 08, 12, 16 and 20. The reason was the cap of the page reader: 120 requests a day. Since 29 November 2026 the FTL_API reader reads FTL, with its own cap of 1200 requests a day ([ADR-121](121-ftl-final-results-api-reader.md)). The user's rules for that reader say that the request count is not a problem and that the current timers read the API.

- **§3, four cycles a day: removed.** The select takes such an event in each cycle of its window, as every other event. `FTL_HOURS`, the wait and the log line of the events that wait are gone from `python/pipeline/promotion/results_sync.py`. With [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) as amended on the same date, the cycles run hourly only on a day with an event.
- **§3, the schedule alone: unchanged.** The compare of such an event is still one request, the Tournament Events List (`schedule_unchanged`).
- **§1, the cap: unchanged** (Q7 A). The FTL_API reader keeps 1200 requests a day. A typical event day needs about 223 requests for each FTL event. A cycle stopped by the cap still records `budget` and pauses nothing.
- **§3, verification reads: unchanged.** The weekly source re-read, the dry read on the day before an event and the daily close keep their rules.
- **Tests.** Pytest SYNC.SEL.06–09, rewritten (`python/tests/test_results_sync.py`).
- **Release.** Built test-first and released to CERT and PROD on 2026-12-04 (main `20bc90f2`, CI run 47290142620, Release run 47290495885).

## Amendment (2026-12-06, by ADR-124) — an FTL event is read from the day after its first day

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` rev 5 (section 08), signed by the user in chat on 6 December 2026 ("I accept it. all decisions as recommended. proceed"). The user signed the text of ADR-124 in chat on 6 December 2026 ("Yes, sign ADR-124").

- **§3.** An FTL-only event follows the cycles of every other event (FR-186), from the day after its first day. Its engine gives no final bracket on the day of the final. Thus no cycle reads an empty list on that day, and the day's count of §1 does not pay for it.
- **Unchanged.** §1, §2, §4 and §5, the cap of 1200 requests of the FTL_API reader, and `FTL_READS`.

The rule is in [ADR-124](124-results-delay-of-fencingtimelive.md). Tests: DELAY.01 to DELAY.22 and READERS.01 (pytest), and pgTAP `supabase/tests/151_results_sync_delay.sql`.

<p><img src="../assets/diagrams/results-times.svg" alt="When a final bracket reaches the results sync, before and with ADR-124" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-1.svg" alt="The results sync on the day of a FencingTimeLive event" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-delay-sequence-day-2.svg" alt="The results sync on the day after a FencingTimeLive event" style="max-width:100%"></p>

## Amendment (2026-12-17, by ADR-130) — the sign-in to FencingTimeLive ended

**Source:** [ADR-130](130-ingest-content-validation.md). The user signed plan `doc/plans/ingest-content-validation-plan-2026-12-16.html` rev 2 in chat on 2026-12-16 ("Sign as recommended") and the text of ADR-130 in chat on 2026-12-17 ("Sign ADR-130").

On 2026-12-16 the user ordered the removal of each stored e-mail and password pair of FencingTimeLive. The pairs are deleted from the secrets of the repository and from the local environment file.

- **§1 and §2.** The sign-in function refuses each call, and no variable turns it on. No session is made, kept or reused. The workflows have no line for the two secrets.
- **Each read** of FencingTimeLive goes through the FTL_API reader, with its own cap of 1,200 requests ([ADR-121](121-ftl-final-results-api-reader.md) §4).
- **Unchanged.** §3 to §5 for the FTL_API reader, and `FTL_READS`, which stays off. The parsers of a results page stay for the local files and the tests ([ADR-122](122-listings-from-local-files.md)).

The rule is in [ADR-130](130-ingest-content-validation.md) §10. Tests: FTLAUTH.END.01 to FTLAUTH.END.04 (`python/tests/test_ftl_sign_in_ended.py`). The older tests of the sign-in call the function `_sign_in_session`, which nothing in the pipeline calls.
