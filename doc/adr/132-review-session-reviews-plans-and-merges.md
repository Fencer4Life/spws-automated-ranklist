# ADR-132: A Review Session Reviews Each Plan and Each Merge, and It Alone Integrates

**Status:** Accepted and released on 2026-12-20. Step 1 (the procedure, by hand) is on main `e6a84748` (CI run 50633478010, Release run 50633775832).
**Date:** 2026-12-20
**Relates to:** [ADR-094](094-release-docs-only-skip.md) (the Release gate skips the deploys of a run with documents only, for example a merge of step 1), [ADR-082](082-markdown-source-generated-html-docs.md) (the procedure is a Markdown file of `doc/claude/`).
**Source:** `doc/claude/review.md`, `.claude/skills/review-session/SKILL.md`, `doc/claude/planning.md` §17, `scripts/integrate-agent-branch.sh`, `.githooks/pre-push`

The user signed three texts in chat on 2026-12-20:

- The brainstorm `doc/plans/review-session-process-brainstorm-2026-12-20.html` rev 2 ("Sign the brainstorm, D1-D12 = A").
- The plan `doc/plans/review-session-step-1-procedure-plan-2026-12-20.html` rev 1 with the draft of this record ("Sign, S1-S4 = A").
- The amendment of §2 ("Q1 = A, approve, integrate").

## Context

Before this record, each worker session wrote its plan, built it, tested it and pushed main from the integration checkout. Nobody checked the work before the signature of the user or before the push.

- `scripts/integrate-agent-branch.sh` checks the name and the description of the branch. It checks no review and no test result.
- `scripts/preflight.sh` writes its summary only to the screen. No file ties the result to a commit.
- `.githooks/pre-push` lets only the registered integration checkout push main. It does not check who asked for the push.
- The repository is public, so a review comment on GitHub is public too.

On 2026-12-20 a pilot review of the plan `doc/plans/spws-pool-round-rule-fix-plan-2026-12-20.html` rev 9 and its build found two blockers. A change of behaviour had no signature. On an event day, a lone pool round that names an age category became results. A changed test expected it. No full preflight log was on record.

## Decision

### 1 · Two reviews

- **Plan review.** A review session reviews each plan page before the signature of the user. It checks the page against the checks P1-P13 of `doc/claude/review.md`. It writes a review report with numbered findings and a verdict: "ready for your signature" or "not ready". The user signs in the worker session.
- **Merge review.** A review session reviews each build before the merge into main. It reads the RED log and the preflight log of the commit SHA, and the CI run of that SHA on a draft pull request. It checks the build against the checks M1-M11 and runs the skill `code-review`. It writes a merge approval sheet.

The review session also reviews ADR drafts and amendments, before and after sheets of a screen, and the check after a release.

### 2 · The approval and the integration

- The user approves one commit SHA in the review session. The review session writes a receipt line: the SHA, the patch-id of the change, the words of the user, the date.
- The review session integrates that SHA with `scripts/integrate-agent-branch.sh`. If the branch tip is not that SHA, it stops. The amendment of 2026-12-20 gives the one exception: a merge of main that keeps the patch-id.
- The review session pushes main only after the word of the user for the push.
- A worker session never pushes main.

### 3 · What the review session does not do

- It writes no file of a worker session.
- It runs nothing on the LOCAL stack, because each worktree uses the one LOCAL stack.
- It puts no review comment on GitHub.

### 4 · Where the records stay

The review pages and the logs stay in `/Users/aleks/coding/SPWS-reviews/`, outside the repository. The release record keeps the facts: who approved which SHA.

### 5 · Three steps

1. Step 1, by hand: the procedure `doc/claude/review.md` and the skill `review-session`. No code enforces the rule.
2. Step 2: `scripts/preflight.sh` writes its log with the SHA, and a script writes the requests and the receipts.
3. Step 3: `scripts/integrate-agent-branch.sh` refuses a branch tip with no receipt.

### 6 · Decision diagram

```text
Worker session                Review session                  User
--------------                --------------                  ----
plan page ----------------->  plan review (P1-P13)
                              review report, verdict -------> reads
                                                              signs in the worker session
build, RED log, preflight log,
draft PR (CI) ------------->  merge review (M1-M11, code review)
                              merge approval sheet ---------> reads
                                                              approves one SHA
                              receipt line (SHA, patch-id)
                              main moved?
                                no  -> integrate the SHA
                                yes -> merge main into the branch
                                       no conflict, same patch-id, CI green?
                                         yes -> receipt line (new SHA), integrate
                                         no  -> stop, new merge review
                              push main  <------------------- word for the push
```

## Amendment (2026-12-20) — the approval binds the SHA and the patch-id

**Context.** Bots write commits with `[skip ci]` to main after a promote, a deploy or a reconcile run. On 2026-12-20, four bot commits came within about one hour. Each one made the approved SHA old, because the integration script refuses a branch that is not based on the current main. Each merge of main into the branch made a new SHA, and the rule of §2 asked for a new approval each time.

**Decision.** The approval of the user binds two values: the SHA and the patch-id of `git diff origin/main...<sha> | git patch-id --stable`. The patch-id is a hash of the change only: it has no line numbers and no parent SHA. If main moves after the approval, the review session does these steps:

1. It merges `origin/main` into the branch.
2. If the merge has a conflict, it stops. The change needs a new merge review.
3. It calculates the patch-id again.
4. If the patch-id is different, it stops. The change needs a new merge review.
5. It pushes the branch, so that CI runs on the new SHA. If the CI run is not green, it stops.
6. If the patch-id is the same and CI is green, the approval stays. The receipt line records the new SHA, the equal patch-id and the CI run.

The CI run of step 5 tests the change together with the new commits of main. A commit of main can change a file that the branch does not touch, and the change can still break the branch. The review session also compares the tree of the merge commit with the tree of the approved branch tip after the merge. The two trees must be equal.

**Evidence.** The first merge of this process used the rule. The user approved `599fd5cb`. Two bot commits moved main. The merge of main gave `939abb33` with the same patch-id `55891acf`. The merge commit `e6a84748` has the same tree as `939abb33`.

**Alternatives.** B: each new SHA needs a new approval. Rejected: the user must approve again after each bot commit, and the content of the change is the same.

## Alternatives considered

1. **GitHub pull requests with review comments.** Rejected: the repository is public, and a finding can quote the data of a fencer.
2. **The review session runs preflight again on the LOCAL stack.** Rejected: no lock stops two runs at the same time. Also, the gate "pipeline tests on LOCAL" can change a LOCAL trial.
3. **The worker session integrates after a receipt.** Rejected: the session that built the change also pushes it, so the four-eyes check is weaker.
4. **Build the script and the gate first.** Rejected for now: three pilot reviews by hand first show which checks are useful.

## Consequences

- New files: `doc/claude/review.md`, `.claude/skills/review-session/SKILL.md`. Changed: `doc/claude/planning.md` (§17), `.claude/skills/release/SKILL.md`, `CLAUDE.md`, `doc/claude/key-references.md`, the handbook page `doc/handbook/operations/claude-codex-collaboration.html`.
- NFR-23 records the rule. Acceptance: REV.01-06 (no pytest or pgTAP test: step 1 has no code). REV.06 records the rule of the amendment.
- Each merge has one more page and one more approval.
- Until step 3, no code enforces the rule. Any session can still run a command in the integration checkout.
- A review session that is isolated in its worktree cannot run git in the integration checkout. The user's approval words that say "integrate" are the request to leave the worktree for the integration. If that route fails, the review session gives the user the commands.
- The first merge of this process is the branch of this record. Its merge approval sheet comes from the same review session, so it is not independent (S4 A of the plan).

- The release of 2026-12-20 deployed CERT, Pages and PROD, but the change had documents only. The Release gate measures from the last PROD deploy, and the bot seed export `bffd7c5f` changed two files under `supabase/` in that range (issue I8 of the merge approval sheet). The deploy put the same code on CERT and PROD again.

## Open items

- Steps 2 and 3 get their own plan pages, and a second review session reviews them (S4 A).
- Issue I8: the seed exports of the bot after a promote make the next run with documents only deploy. A decision about the gate pattern needs its own plan.
