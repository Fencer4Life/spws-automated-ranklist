---
name: review-session
description: "MANDATORY in this repo (SPWS Automated Ranklist System) when a session reviews the work of a different session, or when a worker session finishes a plan or a build: a plan review before the user's signature, a merge review of a build and its test results before the merge into main, the user's approval of one commit SHA, and the integration (ADR-132, NFR-23). The review session reads, writes its pages into /Users/aleks/coding/SPWS-reviews/, and alone integrates; a worker session never pushes main. Triggers on: review session, review this plan, plan review, merge review, approve the test results, validate the plan of another session, is this branch ready to merge, approve SHA, integrate, push main, ready for review, review report, merge approval sheet, receipt."
---

# Review session — a plan review, a merge review, one approved SHA

The user opened the first review session on 20 Dec 2026:

> the goal is to review and validate plans made in other sessions. also to approve test results, before merging

The decision is ADR-132.

The full procedure is `doc/claude/review.md`. Read it. This skill is the short form, and it copies no check.

## If you are the review session

- Work in your own worktree. Read a worker worktree as plain files, and its branch from your own worktree.
- Write no file of a worker session. Run nothing on the LOCAL stack. Put no comment on GitHub: the repository is public.
- Confirm each "signed" of a page in the transcript of the session.
- A plan review: the checks P1-P13, a review report, a verdict. The user signs in the worker session.
- A merge review: the checks M1-M11, the skill `code-review`, a merge approval sheet. The user approves one SHA in the review session.
- Write each page into `/Users/aleks/coding/SPWS-reviews/`. Give the link with the skill `present-plan`.
- Send the findings to the worker session only when the user says so.
- Integrate only the approved SHA. The approval binds the SHA and its patch-id. If main moves, a merge of main with no conflict, the same patch-id and a green CI run keeps the approval (`doc/claude/review.md` section 4a). Push main only after the word of the user for the push.

## If you are a worker session

Follow `doc/claude/planning.md` §17:

1. When the plan page is ready, tell the user: "ready for the plan review". When you ask for the signature, give the sha256 of the page. If it is not the reviewed sha256, ask for a new plan review.
2. Write the RED log of the new tests to `/Users/aleks/coding/SPWS-reviews/logs/<name>-red.log`. The name is the branch with each `/` as `-`.
3. Commit on the branch, and set the branch description.
4. Write the preflight log: `mkdir -p /Users/aleks/coding/SPWS-reviews/logs && set -o pipefail && scripts/preflight.sh 2>&1 | tee /Users/aleks/coding/SPWS-reviews/logs/<name>-<sha>.log`. The last line of a green log is "All gates passed."
5. Push the branch, and open a draft pull request with `gh pr create --draft`.
6. Tell the user: "SHA <x> is ready for the merge review".
7. Never push main.
