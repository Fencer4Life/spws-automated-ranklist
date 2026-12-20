# Planning rules (Claude session guidance for SPWS Ranklist work)

This file canonicalises the planning discipline. Any session asked to plan a
feature, architectural change, or operational extension MUST follow these
rules. They supersede defaults.

Every human-facing plan is a standalone `.html` file using the repository's approved Editorial template and includes the exact documentation coherence gate from [the documentation standard](../handbook/reference/documentation-standard.html).

In plan mode, every draft and every revision follows three steps in this order:

1. Write the plan to `doc/plans/<descriptive-kebab-name>.html`.
2. Give the user a clickable link to it.
3. Only then request approval.

The harness's `.md` plan file is only a stub that points to the `.html`. A plan shown only in chat or as an inline widget is not a plan the user can approve.

## 1. Planning gate — always before any plan

1. Open [governance](../governance/index.html), then read the relevant rows in the requirements traceability matrix to identify in-scope FRs/NFRs.
2. Read the relevant use-case acceptance criteria in the specification.
3. Cross-check approved mockups in [doc/mockups/](../mockups/).
4. Use the [documentation map](../handbook/documentation-map.html) to name current pages affected by the proposed change.
5. Write acceptance tests in the plan FIRST — every FR needs ≥1 plan-test-ID
   before implementation starts.

## 2. Verify before claim — never confabulate

When the plan describes how an existing system works:
- Read the actual files. Quote line numbers.
- Fetch external API docs (WebFetch) before claiming behaviour.
- Trace execution paths through real code.
- If you cannot verify, say so — do not pretend.
- Specifically banned: hallucinating file paths, function names, fields, env
  vars, workflow names, table columns. The user has caught these. Never again.

## 3. Walk-through user scenarios for any architectural change

- Pick a concrete user scenario (e.g. "Event A arrives by email in June on CERT").
- Walk through it step-by-step, surface-by-surface.
- Cover happy path AND adjacent paths (cross-event cascade, partial failure,
  concurrent operator action).
- This catches gaps the abstract design hides.

## 3a. Plan as the code owner — cover the whole set

The user, 6 Dec 2026: plan and brainstorm proactively and creatively, as the
owner of the code. A list in a request is an example of the whole set. The
user named 4 readers of 13, and the plan must cover all 13.

- Find the whole set in the code graph and the RAG. Name each member.
- Bring your own improvements as decisions, each with a recommendation.
- Close each open point with research before you present the plan.
- Never write "you did not ask for it" about a member of the set.

## 3b. Three diagrams of one architecture

Each plan shows its solution in three diagrams: a flow diagram, a sequence
diagram and a timeline diagram (6 Dec 2026). They show one architecture from
three angles (structure, behaviour, time), with the same names in each. Add
more diagrams when they help.

- Draw each diagram from the code graph. Each output has its arrow.
- A sequence diagram follows the UML rules of the skill `sequence-diagram`, and
  its generator makes the SVG. An environment (CERT, PROD, a platform) is a
  group behind lifelines, never a lifeline. A step that writes data says
  "write" and names the data.
- Render each diagram and look at it before you present the plan.
- When a release does the work of a plan, its diagrams go into
  `doc/assets/diagrams/`, the new ADR and the handbook pages of the subject.
  ADR-124 is the first example.

## 3c. A plan that changes a public UI form has a telemetry section

The user's rule of 8 Dec 2026 (ADR-126, decision 7): there must be no confusion in the future on how to build or redesign a UI form.

Each plan that adds, changes or removes a control of a public form has one table:

| Control | Form | Telemetry name | Change |
| --- | --- | --- | --- |
| What the visitor sees | The id of the Form registry | The `data-tm` name | new, kept, renamed (old name), or retired |

- A control that keeps its function keeps its name.
- A renamed name goes into `renames` and a removed name into `retired` of the Form registry.
- A new form also names its registry entry, its places and its example data.
- The user signs the names before the commit.
- The plan gives the pixel comparison and the before and after sheet as steps.

The procedure is [doc/claude/ui-telemetry.md](ui-telemetry.md). The skill is `ui-telemetry`.

## 4. LOCAL parity is sacred

When proposing new infrastructure (Storage, workflows, edge functions):
- Identify what LOCAL operators do TODAY in the same flow.
- The new infra MUST NOT change today's LOCAL behaviour.
- Gate new behaviour to CERT/PROD via env switches and CLI defaults.
- Operator's in-progress work on LOCAL must not be disrupted.
- "It only works on CERT" is unacceptable when LOCAL is in active use.

## 5. TDD strict order — RED before GREEN, no exceptions

1. Write acceptance test assertions in the plan FIRST.
2. Write test code with plan-test-ID comments (`// 5.4`, `-- 5.10`,
   docstring `5.7`).
3. Run tests → confirm RED. If a test passes pre-implementation, REWRITE it.
4. Write implementation code (minimum to flip GREEN).
5. Run tests → confirm GREEN.
6. Refactor with tests staying green.

Quality gates:
- Every test ID lands in RTM before code lands.
- **`scripts/preflight.sh` exits 0** before any smoke test, and again before any
  push. It is the ONLY correct spelling of "the gates pass" — see rule 5a.
- No skipped tests introduced.
- No test passes before its implementation lands.
- Implementation diff = minimum to flip the test surface.

## 5a. Definition of done — one command, never a copied list

A plan's *Verification* section must name **`scripts/preflight.sh`**. It must
NOT enumerate its own list of suites to run.

The rule exists because the alternative was tried and failed. On 2026-09-13 a
plan's Verification section listed pytest, vitest, pgTAP, svelte-check,
postgrestools and `check_docs.py` — a plausible-looking list that silently
omitted `basedpyright`, `ruff`, `check-coherence.sh` and `check-spec-sync.sh`.
All of the omitted gates then failed, but they were discovered ONE AT A TIME
from a red CI run on `main`, after the push. Pushing `main` auto-deploys PROD,
so a hand-copied gate list is not a documentation problem; it is a release
hazard. "All three suites green" used to live on the line above this section
and is precisely the habit that produced that list.

`scripts/preflight.sh` runs every CI job's checks plus the AGENTS.md gates CI
does not run (`check-spec-sync.sh`, `svelte-check`) plus the two checks
`integrate-agent-branch.sh` enforces: `git diff --check`, and the branch's name
and description (`scripts/branch_description.py check`). Name the branch after
what it changes and write its description (`git branch --edit-description`: a
title of up to 72 characters, then a few sentences on what was wrong and what
it does now) before running preflight; the check prints the merge, CI and
Release titles the push will carry. It runs all of them to completion
even after one fails, then prints a pass/fail line per gate, so a plan learns
everything wrong with it in a single pass instead of serially from CI.

Two things stay outside it because they are per-change rather than global, and
a plan touching either must say so explicitly:

- `postgrestools check <file>` for every `.sql` touched ([plpgsql-check](../../.claude/skills/plpgsql-check/SKILL.md)).
- `scripts/refresh-graph.sh` before the commit ([pre-push-graph](../../.claude/skills/pre-push-graph/SKILL.md)).

When a gate is added to CI, add it to `scripts/preflight.sh` in the same
change. The list is maintained in exactly one file on purpose.

## 6. ADRs — propose, sign off, then disk

Trigger check: Tradeoff, alternative, deferral, or new pattern? → ADR required.

Process:
1. Conflict scan: check ADR registry in spec Appendix C; supersede conflicts.
2. Draft the ADR in the plan file: Context, Decision, Alternatives,
   Consequences, Status: Proposed.
3. Wait for explicit user sign-off as a draft.
4. THEN write [doc/adr/](../adr/)`NNN-slug.md`.
5. Update spec Appendix C registry. NEVER put the ADR registry in RTM —
   registry lives ONLY in spec Appendix C.
6. Link the decision from affected current handbook pages; preserve implementation evidence in the plan rather than appending to development history.

## 7. Documentation completeness — every shipped feature

Required artefacts:
- ADR(s) in [doc/adr/](../adr/)
- ADR registry rows in spec Appendix C
- FR rows in spec §3 RTM with `Covered` status
- Test count updates in spec Appendix D + [doc/claude/testing.md](testing.md) — **see rule 7a below; this is a CI-enforced hard gate**
- Documentation coherence gate completed using [the canonical standard](../handbook/reference/documentation-standard.html)
- Affected pages in [doc/handbook/](../handbook/) updated in present tense, with ownership-map review
- ADR links and governance records updated when applicable
- [workflow catalog](../handbook/reference/workflow-catalog.html), [environment/release guide](../handbook/operations/environments-and-release.html) and [operator runbooks](../handbook/operations/operator-runbooks.html) updated for workflow, environment or operator changes
- Superseded narratives archived; no implementation diary appended to current pages

## 7a. CI coherence gates — NEVER forget to update these (hard CI fail otherwise)

The CI runs [scripts/check-coherence.sh](../../scripts/check-coherence.sh) which has FOUR
gates, all four hard fails:

| Gate | Check | Hard fail? | What to update when adding code |
|------|-------|-----------|---------------------------------|
| 1 | `pyproject.toml` version == `frontend/package.json` version | YES | Bump both together when releasing. |
| 2 | ADR file count in `doc/adr/` == ADR rows matching `\| [ADR-0` in spec Appendix C | YES | **Every new `doc/adr/NNN-*.md` file MUST have a matching row in spec Appendix C. Every superseded ADR keeps its row.** |
| 3 | Sum of `SELECT plan(N)` across `supabase/tests/*.sql` == `pgTAP total: N assertions` line in spec Appendix D | YES | **Every new pgTAP `plan(N)` MUST be added into the documented total. Update the `pgTAP total: N assertions` line in spec Appendix D, re-measure the suite table below it (counts and files, with the date), and add the change's per-change note to [the test baseline history](../archive/legacy-2026-07/test-baseline-history.md), newest first. The specification keeps no per-change history: it is capped at 1620 lines (`scripts/check-spec-sync.sh`, Gate D).** |
| 4 | A change under `supabase/migrations/` comes with a change to the specification, `doc/adr/`, `doc/governance/` or `doc/handbook/`, over the range the push or pull request brings (CI passes `COHERENCE_BASE`; preflight uses the branch's fork point from `origin/main`) | YES | Land the documentation in the same push as the migration. |

**Workflow before pushing**:

1. After adding/changing pgTAP tests: re-run `bash scripts/check-coherence.sh`.
   If Gate 3 fails, update the `pgTAP total: N assertions` line in spec
   Appendix D until it matches.
2. After adding/superseding an ADR: confirm the file in `doc/adr/` and the
   row in spec Appendix C are both present. Re-run coherence.
3. After bumping a version: bump both `pyproject.toml` and
   `frontend/package.json`. Re-run coherence.
4. **The user has been burned by Gate 3 failures more than once. Run
   coherence locally before every push that touches tests, ADRs, or version.**

`scripts/check-coherence.sh` exits 0 on PASS, 1 on any hard-fail. CI invokes
it as a required check on `main`, so a failed gate blocks the merge / push.

This is rule SEVEN-A on purpose — it's the most-forgotten gate in the
documentation suite, and the user explicitly asked it be canonicalised
"so you don't forget EVER".

## 8. Operational hooks — CI/CD and Telegram

When the plan touches:
- A new GH workflow → add to the [workflow catalog](../handbook/reference/workflow-catalog.html) and [operator runbooks](../handbook/operations/operator-runbooks.html) AND to the
  `dispatch-workflow` edge-fn allowlist if UI-triggerable.
- A new env var or secret → add to the environment/release reference without recording the secret value.
- A new Telegram-fired event → update GAS `/help` command in
  [scripts/gas_telegram_bot.js](../../scripts/gas_telegram_bot.js).
- A new operator command → add Telegram command case in GAS + document in
  `/help`. `python/tests/test_gas_bot.py` fails until the case and its help entry agree; then the file is pasted into the Apps Script project ([operator runbooks](../handbook/operations/operator-runbooks.html#telegram-bot), Change the Telegram bot).

## 9. Plan file readability for future sessions

Every plan file should be:
- HTML — standalone, responsive and based on the approved Editorial template.
- Standalone — readable cold by a fresh session with no prior context.
- TOC / read-order at top.
- Scenario walk-throughs explicit.
- File paths absolute or repo-relative; quoted exactly.
- Function/migration names quoted exactly.
- Plan-test-IDs assigned, never renumbered.
- Locked decisions explicit (vs open questions).
- LOCAL vs CERT parity matrix included.
- Definition of done explicit and binary.

## 10. Per-event sign-off (operational)

During multi-event ingestion (Phase 5 historical re-ingest, season ingest):
- NEVER advance to event N+1 without explicit user "OK" on event N.
- Show the verdict, wait for sign-off, then commit.
- The user has stated this rule explicitly: "don't you dare to move to the
  second event before I say SO".

## 11. User calls the shots

- Diagnose, propose, STOP. Do not chain steps without per-step authorisation.
- The user makes all domain-rule decisions; ask them, do not assume.
- Architectural / technical decisions are delegated to the assistant — but
  every such decision must be JUSTIFIED + COMMUNICATED + ELABORATED, not
  just announced.
- Enumerate domain assumptions for validation BEFORE any architecting.

## 12. Never use shorthand layer/phase names

Always use the full title + full plan name. "Layer 6 / Phase 4" alone is
meaningless to the user — they manage many parallel workstreams.

## 13. UI debug, never console

Surface diagnostics in the UI (error banner / inline form), never push
DevTools / console.log on the user. They do not want to open browser
DevTools to read what went wrong.

## 14. Reset DB only via the script

Never run bare `supabase db reset`. Always [./scripts/reset-dev.sh](../../scripts/reset-dev.sh)
(it recreates the admin user too).

## 15. Validate URL→data match on every write

When writing URL-bearing rows: scrape the URL, compare date/name/weapon/
category to the row, REJECT on mismatch. Plus pgTAP/pytest coverage.

## 16. Forbidden file reads

XLSX/XLSM/XLS files are off-limits unless the user names the specific file
and authorises that specific read.

## 17. Ask for a review (ADR-132, NFR-23)

A review session reviews each plan before the user's signature, and each
build before the merge into main. The procedure is
[review.md](review.md), and the skill is `review-session`. A worker session
does these steps:

1. When the plan page is ready, tell the user: "ready for the plan review".
   The user signs in the worker session after the verdict "ready". When you
   ask for the signature, give the sha256 of the page (`shasum -a 256 <page>`).
   If it is not the sha256 of the review report, ask for a new plan review.
2. Write the new tests. Run them before the code. Write that log to
   `/Users/aleks/coding/SPWS-reviews/logs/<name>-red.log`. The name is the
   branch with each `/` as `-`, for example `claude-foo-red.log`.
3. After the code, commit on the branch, and set the branch description.
   The user's word now gates the merge, not the commit on the branch.
4. Write the preflight log of the commit:
   `mkdir -p /Users/aleks/coding/SPWS-reviews/logs && set -o pipefail && scripts/preflight.sh 2>&1 | tee /Users/aleks/coding/SPWS-reviews/logs/<name>-<sha>.log`.
   Without `pipefail` the exit code is the code of `tee`. The last line of a
   green log is "All gates passed."
5. Push the branch. Open a draft pull request with `gh pr create --draft`, so
   CI runs on the SHA. The Release workflow runs only for `main`.
6. Tell the user: "SHA <x> is ready for the merge review".
7. Never push main. Only the review session integrates and pushes main.
