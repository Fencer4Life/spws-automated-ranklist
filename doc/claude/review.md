# Review session: the procedure of a plan review and of a merge review

This file is an agent procedure. The facts of the system are in the handbook: [doc/handbook/operations/claude-codex-collaboration.html](../handbook/operations/claude-codex-collaboration.html), section "Integrate one completed branch". The decision is [ADR-132](../adr/132-review-session-reviews-plans-and-merges.md). The requirement is NFR-23. The signed pages are `doc/plans/review-session-process-brainstorm-2026-12-20.html` (D1-D12 = A) and `doc/plans/review-session-step-1-procedure-plan-2026-12-20.html` (S1-S4 = A).

The user opened the first review session on 20 Dec 2026:

> the goal is to review and validate plans made in other sessions. also to approve test results, before merging

## Terms

| Name | Definition |
| --- | --- |
| Worker session | A Claude session that works in its own worktree on one branch `claude/<task>`. |
| Review session | The Claude session that reviews the plans and the builds of the worker sessions. |
| Integration checkout | The checkout that `git config spws.integrationWorktree` names. Only it can push main (`.githooks/pre-push`). |
| Plan review | The review of a plan page before the signature of the user. |
| Merge review | The review of a build and its test results before the merge into main. |
| Review report | The .html page of a plan review. |
| Merge approval sheet | The .html page of a merge review. The user approves one commit SHA from it. |
| Receipt line | The line in the merge approval sheet with the SHA, the patch-id, the words of the user and the date. |
| Patch-id | The output of `git diff origin/main...<sha> \| git patch-id --stable`: a hash of the change only, with no line numbers and no parent SHA. |
| Reviews folder | `/Users/aleks/coding/SPWS-reviews/`, outside the repository. It holds the review pages, and the logs in `logs/`. |

## 1 · The role of the review session

- The review session works in its own worktree. It reads the files of a worker worktree as plain files. It reads a branch from its own worktree (`git log <branch>`, `git diff origin/main...<branch>`). A guard hook refuses its git commands in a different worktree.
- It writes no file of a worker session. Its writes: its own pages in the reviews folder, the receipt line, and the merge in the integration checkout after the approval of the user.
- It runs nothing on the LOCAL stack. Each worktree uses the one LOCAL stack, and no lock protects it.
- It puts no review comment on GitHub. The repository is public.
- It confirms each "signed" and each "you said" of a page in the transcript of the session (`search_session_transcripts`). The words of the user are the evidence.

## 2 · A plan review

1. The user names the plan page in chat.
2. Write the sha256 of the page.
3. Do the checks P1-P13 (section 5).
4. Write the review report into the reviews folder.
5. Give the user the path and the verdict.
6. If the user says "send", send the path and the findings to the worker session.

The report has five parts:

- the reviewed state: path, revision, sha256, branch, base commit
- the findings R1, R2 and so on, each with a level
- the checks that passed
- the verdict
- what the review did not do

| Level | Meaning |
| --- | --- |
| Blocker | The plan or the build must not go on before a fix or a decision of the user. |
| Correction | A wrong fact or a wrong sentence. The worker session corrects it. |
| Note | Information. No change is necessary. |

The verdict is "ready for your signature" or "not ready". The verdict applies only to the reviewed sha256. The user signs in the worker session. The worker session gives the sha256 of the page when it asks for the signature. A page with a different sha256 needs a new plan review.

## 3 · A merge review

1. The user names the branch in chat.
2. Read the commit SHA of the branch tip.
3. Read the RED log and the preflight log of that SHA in `/Users/aleks/coding/SPWS-reviews/logs/`. The last line of a green preflight log is "All gates passed."
4. Read the CI run of the SHA on the draft pull request (`gh pr checks`, `gh run view`).
5. Do the checks M1-M11 (section 6).
6. Run the skill `code-review` on the diff. Use medium. Use high when the diff changes a migration, the scoring engine (ADR-102) or the ingest.
7. Write the merge approval sheet into the reviews folder.
8. Write the patch-id of the SHA into the sheet.
9. Give the user the path, the SHA and the verdict.

The verdict is "ready for your approval of SHA <x>" or "not ready".

## 4 · The approval and the integration

1. The user approves one SHA in chat, in the review session.
2. Write the receipt line into the sheet: the SHA, the patch-id, the words of the user, the date.
3. Read the branch tip again. If it is not the approved SHA, stop and tell the user.
4. Fetch `origin/main`. If `origin/main` is not an ancestor of the branch tip, do section 4a.
5. If the integration checkout is behind `origin/main`, fast-forward it with `git merge --ff-only origin/main`.
6. Run `scripts/integrate-agent-branch.sh <branch>` in the integration checkout.
7. Compare the tree of the merge commit with the tree of the branch tip (`git rev-parse <sha>^{tree}`). If the trees are different, stop and tell the user.
8. Push main with `git push origin integration/main:main` only after the word of the user for the push.
9. Watch CI and Release in the foreground.
10. If the change has a migration or code that writes data, check CERT and PROD by a query (skill `cloud-db-ops`).
11. Write the result into the sheet.

Note: the Release gate measures from the last PROD deploy, not from the last push (ADR-094). A bot commit in that range can make a run with documents only deploy. Read the gate result before you tell the user that the deploys skip.

### 4a · Main moved after the approval (ADR-132 amendment of 2026-12-20)

1. Merge `origin/main` into the branch, in the worktree of the branch.
2. If the merge has a conflict, stop. The change needs a new merge review.
3. Calculate the patch-id again.
4. If the patch-id is different, stop. The change needs a new merge review.
5. Push the branch. Wait for the CI run of the new SHA in the foreground.
6. If the CI run is not green, stop. The change needs a new merge review.
7. If the patch-id is the same and CI is green, the approval stays. Add the new SHA, the equal patch-id and the CI run to the receipt line.
8. Continue with step 5 of section 4.

A review session that is isolated in its worktree cannot run git in the integration checkout. The approval words of the user that say "integrate" are the request to leave the worktree (`ExitWorktree` with `keep`). Run steps 5 to 8 in the integration checkout. Run section 4a in the worktree of the branch. Then enter the worktree of the review session again. If this route fails, give the user the commands with the skill `git-command-to-copy`.

## 5 · The checks of a plan review

Each check names the file of its rule. Read that file for the rule. Do not copy the rule here.

| No. | Check | Source of the rule |
| --- | --- | --- |
| P1 | Each file, function, table, column and workflow that the plan names exists. Read the code graph, the LSP and the files. | `doc/claude/planning.md` §2 |
| P2 | Each requirement has one or more plan-test IDs. | `doc/claude/planning.md` §1 |
| P3 | The plan covers the whole set that the code defines, not only the examples of the request. | `doc/claude/planning.md` §3a |
| P4 | A flow diagram and a sequence diagram, with the same names. A timeline only for a service in time. | `doc/claude/planning.md` §3b, skills `present-plan`, `sequence-diagram` |
| P5 | Scenario walk-throughs, and LOCAL, CERT and PROD side by side. | `doc/claude/planning.md` §3, §4, §9 |
| P6 | The definition of done names `scripts/preflight.sh`, not a list of gates. | `doc/claude/planning.md` §5a |
| P7 | An architecture decision has an ADR draft or amendment, with its decision diagram. | `doc/claude/planning.md` §6, skill `new-adr` |
| P8 | A public UI form has a telemetry section. | `doc/claude/planning.md` §3c |
| P9 | Each open question is in the page, with options and a recommendation. After a signature, the page says "Decided". | Skill `present-plan` |
| P10 | The language checker gives 0 errors. No invented name and no invented definition. | Skill `asd-ste100` |
| P11 | The domain rules of the memory of the user, for example the sources of a birth year, the EVF circuit, tests with invented data. | The memory index, section "Rules that bind every session" |
| P12 | Each "signed" or "you said" of the page is in the transcript, in the words of the user. | The transcripts of the sessions |
| P13 | The branch starts from the current `origin/main`. | `doc/claude/session-start.md` |

## 6 · The checks of a merge review

| No. | Check | Source of the rule |
| --- | --- | --- |
| M1 | The branch tip is the reviewed SHA. The branch starts from `origin/main`. The branch has its description. | `scripts/integrate-agent-branch.sh`, `scripts/branch_description.py` |
| M2 | The diff does only what the signed plan says: no other removal, no other change of a screen. A changed old test is a sign: read why it changed. | The memory index: a removal removes only what the user named, a UI change changes only what the user asked for |
| M3 | Each plan-test ID is a test in the diff, and the log shows that the test ran. | `doc/claude/planning.md` §1 |
| M4 | The RED log: the new tests failed before the code. | `doc/claude/planning.md` §5 |
| M5 | The full `scripts/preflight.sh` log of the SHA, exit 0. | `doc/claude/planning.md` §5a |
| M6 | The CI run of the SHA is green. | `.github/workflows/ci.yml` |
| M7 | A code review of the diff, with the skill `code-review`. | Section 3, step 6 |
| M8 | A deployed migration did not change. Each changed SQL file passed `postgrestools`. | ADR-011, skill `plpgsql-check` |
| M9 | The RTM, the specification, the handbook and the ADR status agree with the build. | `doc/claude/documenting.md` |
| M10 | No test holds the data of a real fencer. | The memory index |
| M11 | A change of data has a LOCAL rehearsal, with the numbers before and after. | `doc/claude/planning.md` §4 |

## 7 · A plan that the review session writes

The review session cannot review its own plan independently. For a plan with documents only, the user reviews it alone, and the page says so. For a plan with code, a second review session that the user starts reviews it.

## 8 · Until steps 2 and 3

In step 1 no code enforces this procedure. Step 2 makes `scripts/preflight.sh` write its log with the SHA, and a script writes the requests and the receipts. Step 3 makes `scripts/integrate-agent-branch.sh` refuse a branch tip with no receipt. Each step gets its own plan page.
