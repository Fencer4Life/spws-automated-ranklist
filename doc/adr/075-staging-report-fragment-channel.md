# ADR-075: Staging report — a fifth Context channel + per-plugin fragments + terminal formatter

**Status:** Accepted (implemented 2026-06-16, NEW pipeline build). Design in
[archive/legacy-2026-07/ingestion_pipeline_NEW_design.md](../archive/legacy-2026-07/ingestion_pipeline_NEW_design.md) §4.1 / §4.1a / §5.2a.
**Implemented** — see [development_history](../archive/legacy-2026-07/development_history.md).
**Date:** 2026-06-16
**Relates to:** ADR-073 (plugin/rule-engine contract — adds the `report` channel + per-kind emit),
ADR-074 (no-halt / no-draft — this restores the lost staging artifact *without* reintroducing drafts),
ADR-058/061 (verdict `.md` target router — reuses `md_writer.write_for_event`), ADR-050 (the OLD
draft-then-review pipeline whose `.md`/`.diff.md` this replaces).

## Context

ADR-074 removed the draft tables and the human review gate (auto-commit, faults resolved inline). A
side-effect was the loss of the OLD pipeline's two **human-review files** per event —
`doc/staging/<EVENT>.md` (the full ingestion summary) and `<EVENT>.diff.md` (the 3-way Source/CERT/New
diff). The PPW3 from-URL debug run showed the cost: the NEW pipeline silently dropped markerless
fencers and let a minority-gender épée pool through with **no surfaced report**. Operators still need
to *audit* a committed run — they just must not be a *gate* in front of it.

The staging file aggregates information produced *throughout* ingestion (stage-0 reconciliation, fuzzy
matching, pool-round detection, count validation, commit results). The design question was where that
information should come from.

## Decision

Add a **fifth forward channel** to `Context`: `report` — an append log of `ReportFragment(plugin, kind,
section, payload)`, peer to `data` / `trace` / `warnings` / `faults`. `ctx.add_report(section,
**payload)` (and the `BasePlugin.report` convenience) tag each fragment with the active plugin's name
and kind; like `fault()`/`warn()` it is a forward signal, **not** a DAG key, so it bypasses
write-discipline and is callable by **every plugin kind**.

**Every plugin serializes its own contribution as it runs** (Source → parsed bracket; Gates → their
checks; Transforms → structure; Mutators → identity/commit). **One terminal `StagingFormatter`**
(Mutator, `effects={"docs"}`) shapes the accumulated fragments into the files from `STAGING_TEMPLATE`
(an ordered `(heading, renderer)` spec — the "template"; no Jinja dependency in the repo). It is the
only plugin that touches the filesystem. The `.md` is rendered from the template; the `.diff.md` reuses
`three_way_diff` verbatim, fed from the `IDENTITY` matches + `db.fetch_cert_rows_for_event`.

`StagingFormatter` lives at the tail of the `POST_COMMIT` flow but renders only at **event scope**: the
CLI fires ONE event-level `POST_COMMIT` after the bracket loop (`ingest_cli._fire_staging_report`),
seeding `_bracket_reports` (every bracket's `report`) and schedule-level skips. `applies()` is True only
when `_bracket_reports` is present, so the per-bracket POST_COMMIT the `PostCommit` reactor fires SKIPs
it. One UTC stamp per run names both files — `doc/staging/<EVENT>.<YYYYMMDD-HHMMSSZ>.md` / `.diff.md` —
so reruns of the same event are comparable.

This layer is **informational / post-commit** (consistent with ADR-074): no drafts, no blocking gate.
The operator reviews the `.md`, fixes via the alias UI / a master-data edit, and re-runs — self-healing
(ADR-072) re-derives the affected events.

## Alternatives considered

- **(A) A single terminal plugin that reconstructs the report from the legacy `_legacy` pctx.**
  Rejected: brittle and couples the report to plugin *side-effects* — any contribution not happening to
  land on the pctx is invisible, and the report is reverse-engineered rather than declared. The user
  explicitly chose distributed emission.
- **(B, chosen) Distributed fragment emission + a terminal shaper.** Each plugin owns its slice (it
  knows best what it did); the report is a first-class, self-describing output; new plugins extend it by
  emitting a fragment. Mirrors how the OLD pipeline already accumulated state across stages and shaped
  it at the end, but as a declared channel.
- **A blocking curation gate (re-introduce drafts).** Rejected: reverses ADR-074. The files are
  informational; the pipeline already committed its best automatic state.
- **A Jinja template file.** Rejected: no Jinja dependency in the repo; an ordered Python
  `(heading, renderer)` spec is the lighter "template" and keeps rendering testable per-section.

## Consequences

- The NEW pipeline regains per-event audit visibility lost with the draft gate, with no human in the
  critical path.
- Every plugin gains a one-line emit; the contract (`Context`/`BasePlugin`) carries the capability, so
  the report stays self-contained and extensible.
- `POST_COMMIT` now ends `ParticipantCount → Notify → StagingFormatter`; the per-bracket reactor fire
  SKIPs the formatter (event-scope gate), so only the CLI's event-level fire renders.
- `md_writer.write_for_event` and `three_way_diff.write_diff` gain an optional, backward-compatible
  `timestamp` param; existing callers are unaffected.
- Timestamped filenames accumulate in `doc/staging/`; pruning old runs is left to the operator.
- During the bridge, `ResolveFencers` writes identity data to both the legacy pctx (parity bridge) and
  the report channel; the report channel is the file's source of truth.

## Tests (implemented — design §10, RED first)

N11.1 `Context.report` + `add_report` tagging + write-discipline bypass · N11.2 `BasePlugin.report`
forwards name+kind · N11.3 every plugin emits its fragment during a real flow · N11.4
`StagingFormatter.applies` gates on `_bracket_reports` · N11.5 renders the `.md` template in order +
schedule skips surface · N11.6 writes the `.diff.md` via `three_way_diff` · N11.7 the CLI fires exactly
one event-scoped POST_COMMIT seeded with all bracket reports; timestamped filenames share a stem.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3, G19) — the diff file follows `md_target`

The `.diff.md` names fencers, and `StagingFormatter` wrote it to the repository's `doc/staging` whatever `md_target` said, while the full `.md` went through `md_writer.write_for_event`. A LOCAL rehearsal run with `md_target="none"` left ten such files, with scraped names, untracked in the public repository's tree. They were deleted and none was committed. The diff file is now written only where a local file is wanted, `md_target` `local` or `both`. `none` and `storage` write no diff file, and the rendered diff still reaches Telegram from the context (`_rendered_diff`), as before. Signed B by the user in chat (plan `doc/plans/partial-ingest-promote-results-sync-2026-10-31.html` §03d). Test: N11.8 (`test_staging_report.py`), one case per target.


## Amendment (2026-11-29, [ADR-121](121-ftl-final-results-api-reader.md), I115 and I117) — the message of an event, and Git ignores the reports of an event

The LOCAL proof of ADR-121 found two defects of the event scope of this record (plan `doc/plans/ftl-results-api-reader-2026-11-27.html` rev 14). The user signed the fix on 2026-11-29: "Q24 A".

- **I115.** The post-commit flow of an event gets the bracket reports and no `committed`, so `Notify` sent `event committed: []` after each manual ingest. At the event scope, the message now gives the event and the number of its committed tournaments: `PPW1-2026-2027: 25 tournaments committed`. The number comes from the COMMIT fragment of each bracket report. The post-commit run of a bracket keeps its message. Tests: NOTIFY.EVENT.01–03.
- **I117.** A LOCAL ingest writes the report of an event and its diff to the top of `doc/staging/`, and the diff names fencers (G19). `.gitignore` now holds `doc/staging/*.md`, so Git ignores both. The files that Git held stay tracked. The reports of the event mirror in `doc/staging/reconcile/` stay in Git. Tests: REPO.02, REPO.03.

## Amendment (2026-12-05, plan fixes-after-munich-trial, F9 and F13) — the report of an international event, the engine name on each link, and a diff by tournament and place

**Source:** `doc/plans/fixes-after-munich-trial-staging-report-ophardt-reader-tools-2026-12-05.html` rev 3, signed by the user in chat on 5 December 2026 ("D3 B D4 B rest as recommeded go"). The LOCAL trial of `PEW4fs-2026-2027` (Munich, read from Ophardt) found the defects F9 a to F9 e. The build found F13.

- **The count of results (F9 a).** `int_participant_count` of an international tournament is N of its source bracket ([ADR-105](105-international-results-keep-source-bracket.md)). The report named the sum of these numbers "results": 111 for an event with 11 stored results. For an event of the international route, the head line now gives the two numbers: `5 tournaments, 11 results stored (111 fencers in the source brackets)`. The table has the columns `N (source)` and `Stored`. `Stored` counts the stored matches of the source bracket, as the international section does. An SPWS event and a PZSz event keep their head line and the column `Results`. Tests: STG.INTL.01–02.
- **The category split (F9 c).** A match of the international route has no governed birth year. The section showed `—` and `🚨 no birth year` for each stored fencer. For an international source bracket, the section now shows the category of the source bracket. It shows ✅ for a committed tournament, and it shows the birth year of the fencer table. For an SPWS event, the section shows the split by birth year, as before. Test: STG.INTL.04.
- **The label of a source link (F9 d).** Each link had the label `FTL`. The label is now the name of the results engine of the link (`international_sources.engine_label`): `↗ Ophardt`, `↗ Engarde`, `↗ FencingTimeLive`. A link of no known engine gets its host. The column head is `Source (click to validate)`. Test: STG.INTL.05.
- **The link of a skipped entry (F13).** The report and the display record of the event (`tbl_event.json_ingest_sources`) made a FencingTimeLive link from the key of each skipped entry. For a second engine the key is a results link or a name, so that link was wrong. An entry now keeps its own link (`international_sources.skip_url`). Only an entry of FencingTimeLive with no link gets the results link of its id. Test: STG.INTL.05.
- **The diff (F9 e, D2 A).** `build_diff` joined the rows of all tournaments of an event by place. A second row with the same place replaced the first. The key of a source row was its name, and the key of a stored row was its fencer id. Thus each row was a `three-way-disagreement`. Each row now names its tournament (weapon, gender, category), and the join is by tournament and place. Two rows of one tournament with a tied place stay two rows. A source row and the stored row that came from it are equal. Three rows agree only when each pair is equal, because two fencers can have one name. The four bucket names stay. Tests: STG.DIFF.01–03.
- **The gaps (F9 b, F10).** The amendments of the same date to [ADR-113](113-ingest-and-promote-carry-every-organizer.md) and [ADR-073](073-plugin-rule-engine-architecture.md) take three lines out of "Detected automation gaps".
- **Unchanged.** The sections, their order, the two files and `md_target`.
- **Three findings of the build (F11, F12, F14).** The build report `doc/plans/fixes-after-munich-trial-release-1-build-report-2026-12-05.html` gave them to the user as the decisions D11 to D13. The user signed option A of each in chat on 5 December 2026 ("so proceed as recomended").
- **The note about the CERT reference (F11, D11 A).** The column CERT of the diff reads the schema `cert_ref`. On 5 December 2026 the schema holds no row on LOCAL, CERT and PROD. Thus each row of a correct run is in the bucket `new-corrects-cert`, and that name says that the run corrected an error of CERT. When the reference holds no row of the event, the diff now says so in one note line. The buckets and the column stay. Test: STG.DIFF.04.
- **The line of the pools-only rounds (F12, D12 A).** A source decision has the status `dropped` for more than one reason. The reasons are a pool round, a team event, a weapon of a second event, and a source bracket with no fencer of ours. The line `pools-only round(s) dropped` counted each skipped entry of the schedule. The line now counts only a decision whose reason names a pool. That reason comes from the keep rule, from the name of a schedule entry, or from the international reader. Each other skipped entry stays in the line of the schedule-level skips and in the section of the omitted rounds. Tests: STG.GAP.01–02.
- **The parse status (F14, D13 A).** The section "Bracket parse status" named a source bracket with no fencer of ours `skipped / faulted`, with the reason line `dropped ['0<1 participants']`. Such a source bracket needs nothing from a person. The section now has one own line, `no fencer of ours: N`, and no reason line for these source brackets. The line shows only when N is more than 0. A source bracket with a PENDING row is not one of these: it stays an exception with its reason line. Test: STG.INTL.07.
- **Open (F15).** A row of the CERT reference has no weapon and no gender (`fn_cert_ref_rows_for_event`). Thus it has no tournament, and it does not join a source row of a tournament. The schema holds no row, so no report shows this. The correction needs a migration, and the build report gives it to the user as decision D14.
