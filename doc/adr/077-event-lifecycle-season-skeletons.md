# ADR-077: Event lifecycle, season-skeleton provisioning & CERT→PROD calendar promotion

**Status:** Accepted (amended 2026-07-11, 2026-08-28 and 2026-10-03; the last by ADR-108: results are replayed, IN_PROGRESS lasts, COMPLETED is set by rule) · **Date:** 2026-06-28

**Relates to:** **narrows** ADR-050's supersession of **ADR-025** to its *ingestion mechanism* only
(the event-status lifecycle + Telegram admin surface live on **here**); **ADR-044** (wizard introduced
`CREATED`), **ADR-054** (`CREATED`/`SCORED` enum values + validator extension), **ADR-028** (date-aware
display "Awaiting results"), **ADR-039** (EVF-sync status flips), **ADR-053** (score-provenance is a
*separate* axis), **ADR-073/050** (consuming ingest flows), **ADR-076** (re-ingest / keep-rule),
**ADR-036** (env data-flow — *refined* here for empty-calendar promotion).

## Context

Three drifts forced this ADR:

1. **The lifecycle silently grew 3 → 8 states** with no ADR of record. ADR-025 documented
   `PLANNED → IN_PROGRESS → COMPLETED`; the real `enum_event_status` is 8 states governed by a **live
   trigger** `fn_validate_event_transition`. The display layer and the admin dropdown both lag it.
2. **Ingestion is now URL-primary** (`ingest <prefix> <url>` → one authoritative, re-runnable fetch,
   ADR-076 keep-rule). ADR-025's whole model — `IN_PROGRESS` as multi-day, multi-email XML
   accumulation — is now the minority path.
3. **Seasons are provisioned as childless skeletons** and must be **promoted CERT→PROD** as an empty
   calendar, reversibly, with **identical ids** — a flow ADR-036 didn't contemplate.

Bugs surfaced while writing this: the status **display map omits `CREATED` + `SCORED`** (both render
as "Planned"); the **admin dropdown offers transitions the validator rejects**; and `EVF_PUBLISHED`
was being conflated with the lifecycle when it is a *different axis*.

## Decision

### 1 · The canonical event lifecycle (8 states, validator-backed)

`fn_validate_event_transition` (trigger on `tbl_event`, [20250301000003] + extended [20260425000005])
is the **single source of truth** for legal transitions. Every status exists because it is a node in
this machine:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> CREATED : fn_init_season (skeleton)

    CREATED   --> PLANNED     : admin sets dt_start
    CREATED   --> CANCELLED

    PLANNED   --> SCHEDULED   : EVF schedule confirmed
    PLANNED   --> IN_PROGRESS : ingest (legacy XML)
    PLANNED   --> CANCELLED

    SCHEDULED --> CHANGED     : EVF date/venue changed
    SCHEDULED --> IN_PROGRESS
    SCHEDULED --> CANCELLED
    CHANGED   --> SCHEDULED
    CHANGED   --> IN_PROGRESS
    CHANGED   --> CANCELLED

    IN_PROGRESS --> SCORED    : engine scored
    IN_PROGRESS --> COMPLETED
    IN_PROGRESS --> CANCELLED
    SCORED      --> COMPLETED : admin confirms
    COMPLETED   --> [*]       : promote CERT→PROD

    note right of CREATED
      Universal rollback:
      ANY state --> CREATED
      (admin reset / season-init reuse)
    end note

    note right of PLANNED
      Display only (ADR-028):
      PLANNED + past end + no data
      => "Awaiting results"
    end note
```

*Rollback edges (omitted from the diagram for clarity, all validator-permitted):*
`IN_PROGRESS→PLANNED`, `SCORED→IN_PROGRESS`, `COMPLETED→{SCORED,IN_PROGRESS,PLANNED}`, and the
universal `* → CREATED`.

| Status | Regime | Why it exists | Set by | Public calendar? | Display badge |
|---|---|---|---|---|---|
| **CREATED** | skeleton | Childless, date-less calendar placeholder; the pre-existing event ingestion matches against (ADR-025 §1). Revertible reset target. | `fn_init_season` (ADR-044/054) | **Hidden** until dated | ⚠ *missing → "Planned"* — **fix** |
| **PLANNED** | calendar | Dated event, no results yet. The default working state. | admin `CREATED→PLANNED`; original (ADR-025) | Shown | Planned / **Awaiting results** if past+empty |
| **SCHEDULED** | ~~calendar~~ | **RETIRED 2026-08-28** — intended to mean EVF-confirmed date/venue, firmer than PLANNED. Never implemented: zero rows, ever, in any environment; no code path set it. | *nothing* | unreachable | — |
| **CHANGED** | ~~calendar~~ | **RETIRED 2026-08-28** — intended to flag a re-scraped date/venue change. Never implemented. Replaced by the moved-date pill, anchored to `dt_start_first_published`. | *nothing* | unreachable | — |
| **IN_PROGRESS** | ingest | ≥1 tournament ingested; legacy multi-XML accumulation. **Transient** under URL ingestion. | `fn_ingest_tournament_results` (ADR-025) | Shown | In progress |
| **SCORED** | ingest | Results ingested **and** engine-scored, pre-sign-off. Separates "scored" from "admin-final". | pipeline `Commit` (ADR-054/073) | Shown | ⚠ *missing → "Planned"* — **fix** |
| **COMPLETED** | final | Admin-confirmed final; promotable. | admin `complete` (Telegram) | Shown | Completed |
| **CANCELLED** | exit | Event cancelled (EVF/admin). | EVF sync / admin | Shown | Cancelled |

**State-transition matrix** — every non-blank cell is a `WHEN OLD=… AND NEW=…` branch in
`fn_validate_event_transition`; a **blank cell is rejected** at the trigger
(`RAISE 'Invalid event status transition: X → Y'`). Legend: **✓** forward · **↩** rollback · **—** self.

| FROM ↓ \ TO → | CREATED | PLANNED | SCHEDULED | CHANGED | IN_PROGRESS | SCORED | COMPLETED | CANCELLED |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| **CREATED**     | — | ✓ |   |   |   |   |   | ✓ |
| **PLANNED**     | ↩ | — | ✓ |   | ✓ |   |   | ✓ |
| **SCHEDULED**   | ↩ |   | — | ✓ | ✓ |   |   | ✓ |
| **CHANGED**     | ↩ |   | ✓ | — | ✓ |   |   | ✓ |
| **IN_PROGRESS** | ↩ | ↩ |   |   | — | ✓ | ✓ | ✓ |
| **SCORED**      | ↩ |   |   |   | ↩ | — | ✓ |   |
| **COMPLETED**   | ↩ | ↩ |   |   | ↩ | ↩ | — |   |
| **CANCELLED**   | ↩ |   |   |   |   |   |   | — |

- The entire **`CREATED` column** (the `↩` cells) is the *universal reset-to-skeleton* rule —
  `NEW='CREATED' AND OLD IN (every other state)` — used by admin reset and season-init reuse.
- **Forward spine:** `CREATED → PLANNED → SCHEDULED ⇄ CHANGED → IN_PROGRESS → SCORED → COMPLETED`.
- **CANCELLED** is reachable from every *pre-scoring* state and only exits via reset to CREATED.
- **Dropdown bug (see §6):** the admin `<select>` currently offers all 7 other states from any row,
  but only the ticked cells save — every blank cell throws at the trigger.

### 2 · Two axes, not one — `EVF_PUBLISHED` is provenance, not lifecycle

| Axis | Column · enum | Values | Meaning |
|---|---|---|---|
| **Lifecycle** | `enum_status` · `enum_event_status` | the 8 above | *where the event is in its life* |
| **Provenance** | `txt_source_status` · `enum_source_status` (ADR-053) | `ENGINE_COMPUTED`, `EVF_PUBLISHED` | *whose numbers the scores are* (engine vs EVF-API verbatim, EVF events only) |

`fn_promote_evf_published` flips the **provenance** axis on EVF parity-pass — it never touches
`enum_status`. Keep the two axes strictly separate.

### 3 · Season-skeleton provisioning (multi-event)

A season is provisioned by `fn_init_season` as a **set of childless `CREATED` events** — PPW1-n, the
PEW circuit, MPW, MSW, optional IMEW/DMEW — each `id_prior_event`-linked to its prior-season
counterpart. This **is** the ADR-025/050 "events must pre-exist before ingestion" calendar; the event
**codes are the addressable handles** for `ingest <prefix> <url>`. **Childless is doctrine**, not a new
idea: ADR-025 §1 always said *tournaments are created on-the-fly at ingestion*; the old
`_fn_create_skeleton_children` pre-creating 6 tournaments/event was the deviation, corrected by
migration `20260627000003`. Season provisioning is a one-shot DB/admin action — **not** a pipeline flow.

### 4 · URL-primary ingestion doctrine

One authoritative, fully re-runnable fetch (keep-rule ADR-076). Consequences:
- **"Awaiting results"** (PLANNED + past end + no data) is the *canonical pre-ingest state*.
- **`IN_PROGRESS` demoted** to transient / legacy-XML.
- **Re-ingest-from-URL is the default correction path.** `rollback` / `delete` and the full Telegram
  lifecycle surface (`status` `complete` `rollback` `delete` `promote` `ingest`) are **retained as the
  escape hatch** for genuine errors — demoted from "the way" to "the exception," never removed.

### 5 · Environment data-flow & CERT→PROD calendar promotion

**CERT is the sole allocator of new season/event ids — ingestion is always CERT-first, then promoted
(this is the reason CERT and PROD exist).** PROD and LOCAL only ever *receive* copies, so ids stay
**identical across all three**, which makes `id_prior_event` (a numeric FK) valid everywhere and lets
promotion be a verbatim **row copy with explicit ids**, not a re-run.

```mermaid
flowchart LR
    subgraph BASE["① one-time baseline (ids aligned)"]
      direction LR
      P0[(PROD)] -->|seed-remote.sh| C0[(CERT)]
      P0 -->|mirror-prod.sh| L0[(LOCAL)]
    end
    subgraph FLOW["② steady-state flow  CERT → PROD → LOCAL"]
      direction LR
      C[(CERT<br/>sole id-allocator<br/>ingestion CERT-first)]
      P[(PROD<br/>source of truth<br/>receive-only)]
      L[(LOCAL<br/>receive-only)]
      C -->|promote: copy season+events<br/>explicit ids + setval<br/>CHILDLESS only| P
      P -->|mirror-prod.sh| L
    end
    BASE -.->|then| FLOW
    classDef no fill:#fee,stroke:#c33;
    X1["LOCAL → CERT / PROD"]:::no
    X1 -. forbidden .-> C
```

**Promotion contract (`fn_promote_season_skeleton`, CERT→PROD):**

| Guard | Rule |
|---|---|
| **Childless** | Refuse if **any** event in the season has ≥1 `tbl_tournament` child. (Empty calendar carries no results — the only thing ADR-036 protects — so promoting it up is safe.) |
| **Schema parity** | Target PROD must already have migration `20260627000003` (childless init) — else children get created. Verify fingerprint first. |
| **Id identity** | INSERT season + events + scoring_config **with explicit ids** (OVERRIDING SYSTEM VALUE) + `setval` PROD sequences past them. |
| **Idempotency** | Refuse if the season already exists on PROD (revert-then-repromote to retry). |

**Reversibility (`fn_delete_season_skeleton`, symmetric on CERT *and* PROD):**

| Guard | Rule |
|---|---|
| **Childless** | Delete the whole season (events → scoring_config → season) only while **no event has children**. Once results land, refuse — that protects the live ranklist. |
| **Not active** | Refuse if it is the active season (deleting it would blank the live ranklist). |

This **refines ADR-036**: ADR-036's "data flows PROD→down only / LOCAL→PROD never" stands for
**results**; **empty-calendar provisioning flows CERT→PROD** as the single sanctioned upward hop, and
the **childless guard is the regime boundary** between the two.

> **Amendment (2026-06-28) — legacy id divergence vs forward id-identity.** The one-time CERT→PROD→LOCAL
> baseline was executed with the **natural-key** monolithic dump (`export_seed.py` / `seed-remote.sh`),
> which reassigns serial ids in dump order. Result: **`tbl_season` ids match across all three envs, but
> legacy `tbl_event` ids (1–84) DIVERGE** between CERT and PROD (same code → different id). The
> "identical ids across all three" invariant therefore holds for **seasons** and for **newly-promoted**
> rows (explicit-id copy keeps them aligned going forward, both sequences at the same max), but **not**
> for the legacy event backlog. This is harmless because **code-identity** is preserved and every
> self-referential FK is re-resolved by `txt_code`, not raw id: `export_seed.py` emits `id_prior_event`
> as a `txt_code` subquery (fixed 2026-06-28), and `promote_season.py` re-resolves both `id_prior_event`
> and `id_organizer` to the **target** id by code before sending the payload. Consequence for promotion:
> **never copy a self/cross FK as a raw source id** — always resolve by natural key. A future full
> re-alignment of legacy ids would require an explicit-id re-dump; not needed for correctness.

### 6 · Coherence fixes this ADR mandates

- **Display map:** add `CREATED` (`status-created`) + `SCORED` (`status-scored`) to
  `eventStatus.ts` `BASE` so all 8 states render correctly (no silent "Planned" fallback).
- **Validator-aware dropdown:** the EventManager status `<select>` must offer **only**
  `fn_validate_event_transition`-permitted targets for the current status — not all 7 others.
- **Revert guard:** widen `fn_revert_season_init` from `status<>'CREATED'` to **"no child tournaments"**
  so a childless-but-PLANNED season is still revertible/deletable.

### 7 · Admin-UI surface — CERT→PROD season-skeleton promotion

Promotion is an **explicit, state-derived button** on the SeasonManager season row (rendered only
when `dualEnv`). The button is **computed from PROD presence + childless state**, never a click-latch
(a latch would lie after reload or after a Remove-from-PROD):

| Season condition | Control shown | Action |
|---|---|---|
| not on PROD **and** all events childless | **`⬆ Promote to PROD`** (active) | dispatch `promote-season.yml` |
| already present on PROD | **`✓ On PROD`** (inactive) + **`Remove from PROD`** | dispatch reverse (childless+not-active guard) |
| any event has ≥1 tournament child | button **disabled** + hint *"past skeleton — promote results per-event"* | (use `promote.yml` per event) |
| not `dualEnv` (single env) | hidden | — |

```mermaid
sequenceDiagram
    actor Admin
    participant UI as SeasonManager (browser)
    participant EF as dispatch-workflow (Edge Fn, ADR-041)
    participant GH as promote-season.yml
    participant CERT as CERT DB
    participant PROD as PROD DB
    Admin->>UI: click ⬆ Promote to PROD
    UI->>EF: requestDispatch('promote-season.yml', {code})
    EF->>GH: workflow_dispatch (server-side, no browser PAT)
    GH->>CERT: read season + events + scoring_config (childless check)
    GH->>PROD: INSERT with EXPLICIT ids + setval (guards: childless, not-active, schema-parity)
    GH-->>UI: runs_url (poll/derive status)
    UI->>PROD: re-read presence → button flips to ✓ On PROD
```

- **No PROD write credentials in the browser** — reuse the existing `requestDispatch` → `dispatch-workflow`
  Edge Function path (same as the regen-report dispatch). *(Note 2026-10-25: this
  also named a Re-ingest button; no admin screen dispatches `ingest-event.yml`, which
  the Telegram `ingest` command starts.)*
- **Create-flow convenience (optional):** after the wizard commits on CERT, surface the same
  `⬆ Promote to PROD` affordance inline — one-shot if the admin wants — but the **default lands on CERT
  for review**; never "create on both by default" (that would break id-identity + skip the review gate).

## Alternatives considered
- **Reopen/amend ADR-025 in place** — rejected: it's a superseded record; resurrecting it muddies the
  registry. ADR-077 carries the doctrine forward and *narrows* the supersession instead.
- **Promote by re-running `fn_init_season` on PROD** (no id copy) — rejected: the user requires
  **identical ids** across envs; a re-run allocates fresh PROD ids. Copy-with-explicit-ids wins,
  enabled by the CERT-first / receive-only invariant.
- **Keep the email/XML lifecycle as primary** — rejected: URL ingestion is now the main path.

## Consequences
- The lifecycle, display, and dropdown finally agree with the validator (single source of truth).
- A reviewed empty season ships CERT→PROD→LOCAL with byte-identical ids; `id_prior_event` survives.
- Re-ingest replaces destructive rollback as the default correction; Telegram escape hatch retained.
- Hard dependency: **CERT-first ingestion discipline** — no event may be created directly on
  PROD/LOCAL, or id-identity breaks. (Confirmed: this is the operating model.)

## Amendment (2026-07-11, ADR-081)

`fn_promote_season_skeleton` is **slimmed to promote the season row + scoring_config only** —
its event-copy block (and the event `id_prior_event` resolution in `promote_season.py`) is
removed. Event Create/Update/Delete for a season is now owned entirely by the CERT→PROD
**reconciler** (`fn_mirror_events_to_prod`, ADR-081). Rationale: "one-time bulk event copy"
(this skeleton path) and "incremental delta" (calendar promote) were the same operation at two
points in time; unifying them removes the duplicate event-copy logic. Season-shell creation
stays a deliberate manual go-live act; events populate on the next reconcile. pgTAP 48.2 is
reworked to assert the events array is ignored; 48.4 (event prior-link resolution) retired,
its coverage migrated to `51_prod_event_reconcile.sql` 51.1c. See ADR-081.

## Amendment (2026-08-28) — the planning lifecycle crosses to PROD; two states retired

`enum_status` carries two lifecycles in one column, and this ADR did not separate them:

* **Planning** — `CREATED → PLANNED → CANCELLED`. Records an administrator's decision, made on CERT.
* **Results** — `PLANNED → IN_PROGRESS → SCORED → COMPLETED`. Records data, and must never reach PROD ahead of the results it claims.

`fn_mirror_events_to_prod` carried neither. It holds `enum_status` in its CREATE branch and never its UPDATE, so an event promoted as a skeleton stayed `CREATED` on PROD for ever — and `visibleEvents()` hides `CREATED` rows as date-less skeletons. On 2026-08-28 that left `PPW1-2026-2027` invisible on the public calendar **while its registration was open with fourteen fencers entered**, `MSW-2026-2027` invisible, and `PEW12ef-2026-2027` still advertised as happening after EVF cancelled it.

**The calendar promotion now carries the planning half, and only that half.** Once an event is `PLANNED` on PROD the sole automated status change is a cancellation:

| From | To | Automated |
|---|---|---|
| `CREATED` | `PLANNED` | yes |
| `CREATED` | `CANCELLED` | yes |
| `PLANNED` | `CANCELLED` | yes |
| `PLANNED` | `CREATED` | no — automation must never hide a live event |
| → `IN_PROGRESS` / `SCORED` / `COMPLETED` | | no — `promote_event` owns the results axis |

Every permitted source is a planning state, so a results-bearing row is never touched. Measured before the change: across all 97 events present on both environments, **PROD was ahead of CERT zero times** — results land on CERT first, so CERT always leads or equals. The regression hazard that had justified excluding the column had no instances.

**`SCHEDULED` and `CHANGED` are retired.** Both were recorded above as set by the EVF sync; neither ever was. Every transition reaching them is removed from `fn_validate_event_transition` (migration `20260828000011`); the enum labels remain, because dropping one means recreating the type and cascading through `vw_eligible_event` and several migrations naming `SCHEDULED` in `NOT IN` lists.

What `CHANGED` was meant to flag — EVF moving a date — becomes a **pill on the event card**, anchored to a new `dt_start_first_published` and shown only while the event is `PLANNED` and still ahead. A status was the wrong home twice over: it competed with the results lifecycle for the same column, and a *second* move produced no transition and so no signal at all.

Tests: `65_prod_mirror_planning_status.sql` (both directions of the boundary), `66_event_status_deprecations.sql` (the retired states are unreachable; an unweaponed EVF event can still be cancelled), `67_event_first_published_date.sql` (the anchor holds the first date across repeated moves). Tests 1.20, 1.23 and 9.86–9.89 in `01_database_foundation.sql` pinned the retired transitions and are rewritten to the surviving spine.

**Operational reference:** [Event status lifecycle](../handbook/reference/event-status-lifecycle.html) — what each status means, what the calendar shows, both automations side by side, the pill, and the troubleshooting path for an event missing from PROD.

## Amendment (2026-10-03) — results are replayed, IN_PROGRESS lasts, COMPLETED is set by rule (ADR-108)

[ADR-108](108-promote-replays-verified-cert-ingestion.md) changes two sections of this ADR.

**§1, the status table:**

- **IN_PROGRESS is no longer transient.** It holds while any scheduled individual listing is not yet final, or while the end date has not passed.
- **COMPLETED** is no longer "admin-confirmed final; promotable". It is set by one rule on CERT and on PROD: every scheduled individual listing is final (its schedule row says Finished) and committed, **and** today in Warsaw is later than the end date. Organisers sometimes add tournaments the next day, which is why the end date matters.
- **Who sets it.** Promote sets the status inside its apply transaction, and the daily close (`event-close.yml`) completes an event once its end date has passed.
- The Telegram `complete` command stays as a manual close and takes an exact code. SCORED is not set by automation.
- The validator is unchanged. IN_PROGRESS → COMPLETED and COMPLETED → IN_PROGRESS, which a correction needs, are both allowed.

**§5, environment data-flow:**

- **CERT stays the sole allocator of new ids, now for fencers too.** After a one-time alignment, fencer ids are identical on all three environments. A fencer the CERT ingestion creates keeps that id on PROD.
- **Results are replayed on PROD, not copied.** The "verbatim row copy with explicit ids" applies to season and event skeletons only.
- **The 2026-06-28 note.** It judged a full re-alignment of legacy ids "not needed for correctness". That stays true for event ids, which are still matched by code. Fencer ids are re-aligned, because they are what a replay compares.

The 2026-08-28 boundary stands: the calendar mirror never writes the results half of the status, and only promote and the daily close do.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §1) — final per engine

The 2026-10-03 amendment's "every scheduled individual listing is final (its schedule row says Finished)" now reads: every listing is final by its results engine's answer. FTL's schedule row still decides for FTL; Engarde's competition state decides for Engarde; for an engine that says nothing, the rule of ADR-119 §1 decides. A listing that is not final keeps the event IN_PROGRESS, as before.

## Amendment (2026-10-31, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §3) — the CERT status is set by the ingest's one apply

§1's "promote sets the status inside its apply transaction" now holds on CERT too: the CERT ingest writes the event, its results and its status in one `fn_promote_event_apply`, so a refused ingest leaves the status as it was. A run in which no listing is final writes nothing, the status included. It closes FINISHED while the event holds no result, and FAILED while it does, with nothing deleted (R2.1 C). Until then the workflow's `--replace` emptied such an event, left its status and finished green. The validator and the daily close are unchanged.

## Amendment (2026-11-01, [ADR-119](119-partial-ingest-promote-and-organizer-registry.md) §4) — the sync sets no status of its own

A cycle of the results sync sets an event's status exactly as a manual run does: the CERT ingest's one apply on CERT, promote's replay on PROD, by §1's rule. The sync takes an event from its first day to the day after its end date and never a COMPLETED or CANCELLED one; the daily close still completes events after their end date.

## Amendment (2026-11-29, I139) — PLANNED → COMPLETED is valid, in one write

**Source:** `doc/plans/event-status-planned-to-completed-2026-11-29.html` rev 3, signed by the user in chat on 29 November 2026 (Q1 A to Q5 A). The user's words: "fix this trigger".

On 29 November 2026 the CERT ingest of `PPS2s-2026-2027` kept nobody of ours. Its apply (`fn_promote_event_apply`) wrote no result, and then it set COMPLETED on the PLANNED event. `fn_validate_event_transition` refused the pair. Thus the apply wrote nothing (CERT run record 19, ApplyRefused). An event with results passed the trigger, because `fn_ingest_tournament_results` sets IN_PROGRESS inside the same transaction.

- **§1, the transition matrix.** The cell PLANNED → COMPLETED is now ✓ (migration `20261129000003_event_status_planned_to_completed.sql`). Each other cell is unchanged. CREATED → COMPLETED and CANCELLED → COMPLETED stay refused.
- **The steps helper.** `lifecycle.steps()` writes COMPLETED in one write from PLANNED. The daily close and promote's plan thus write no IN_PROGRESS on the way.
- **The other IN_PROGRESS writes stay (Q3 A).** `fn_ingest_tournament_results` still sets IN_PROGRESS when it writes results. The apply still sets IN_PROGRESS on a COMPLETED event before it writes a correction.
- **The admin dropdown (I140, Q6 B).** `STATUS_TRANSITIONS` in `frontend/src/components/EventManager.svelte` is a copy of the validator's pairs. It offers PLANNED → COMPLETED too. The dropdown offers choices only for an event with no start date, or with a start date of today or later.
- **The weapons guard is unchanged.** `fn_guard_evf_event_weapons_known` keeps a PEW event with no weapons in its code in PLANNED, unless the new status is CANCELLED. Thus it refuses COMPLETED for that event.

Tests: pgTAP 1.21 (now the valid pair) and 1.24b (CANCELLED → COMPLETED refused) in `01_database_foundation.sql`, STATUS.PC.01–04 in `147_planned_to_completed.sql`. Pytest: PROMO.LIFE.10, PROMO.LIFE.12, CLOSE.PAST.01, PZSZ.ROUTE.01 and CLOSE.WIN.02. Vitest: 9.88.
