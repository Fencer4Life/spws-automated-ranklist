# ADR-025: Event-Centric Ingestion + Telegram Admin Interface

**Status:** Accepted (amended 2026-10-03 by ADR-108: domestic results reach PROD only through promote; exact codes. Amended 2026-10-03: one bot source, the e-mail intake retired, `help` is the command list. Amended 2026-10-06: `ingest` takes the event code only; the source is `scripts/gas_telegram_bot.js`. Amended 2026-12-27 by ADR-053: `accept` and `reopen` work as a reply)
**Date:** 2026-04-05  
**Supersession narrowed (ADR-077, 2026-06-28):** ADR-050 supersedes this ADR only on the *ingestion
mechanism*. The **event-status lifecycle** and the **Telegram admin surface** described here remain
authoritative and are carried forward (and extended to 8 states) by **ADR-077**.
**Relates to:** ADR-022 (Ingestion DB Transaction), ADR-023 (Email Ingestion via GAS), ADR-024 (Combined Category Splitting), ADR-077 (lifecycle + Telegram doctrine carried forward)

## Context

The initial ingestion pipeline (ADR-022/023) routes XML files to tournaments by matching weapon+gender+category+date globally. This has several problems:

1. **No event awareness** — the pipeline doesn't know which event an XML belongs to. Multiple events on the same date would cause ambiguous matches.
2. **Tournaments must pre-exist** — but we don't know which weapon/gender/category combinations will appear until XML files arrive. Tournament creation should be automatic.
3. **No lifecycle management** — events receive XML data over 2-3 days across multiple emails. There's no way to track which events are partially imported, fully imported, or ready for promotion to PROD.
4. **No admin control** — no way to rollback wrong imports, confirm completion, or promote to PROD without direct database access.
5. **Auto-delete of staging files** — files are deleted immediately after processing with no admin review opportunity.

## Decision

### 1. Event-Centric Ingestion

Ingestion anchors to **pre-existing events**, not tournaments:

- Events must exist in the DB before ingestion (they represent scheduled competitions in the calendar).
- The pipeline matches XML metadata `Date` to `tbl_event.dt_start` in the active season.
- If no event matches → reject the XML ("no event scheduled for this date").
- **Tournaments are created on-the-fly** under the matched event from XML metadata (weapon, gender, category). Auto-generated `txt_code` follows the pattern `{event_code}-{category}-{gender}-{weapon}-{season}`.
- Re-imports of the same tournament are idempotent (delete+insert per ADR-014).

### 2. Event Status Lifecycle

```
PLANNED → IN_PROGRESS → COMPLETED → (promoted to PROD)
    ↑          |
    └──────────┘  (rollback)
```

- `PLANNED` → event in calendar, no ingestion data.
- `IN_PROGRESS` → at least one tournament has been ingested. May receive more XMLs over multiple days/emails.
- `COMPLETED` → admin confirms via Telegram that all expected data has been received.
- Rollback → admin triggers via Telegram. All ingestion-created tournaments and results under the event are deleted. Event returns to `PLANNED`.

The pipeline automatically transitions `PLANNED → IN_PROGRESS` on first successful ingest. All other transitions require explicit admin action.

### 3. Telegram Admin Command Interface

The existing GAS script (ADR-023) is extended with a `checkTelegramCommands()` function that polls the Telegram Bot API `getUpdates` endpoint every 5 minutes (same trigger as email polling).

Commands use **prefix matching within the active season**: `rollback PPW4` matches any event whose `txt_code` starts with `PPW4` in the active season.

17 commands across 6 categories:

- **Lifecycle:** `status`, `complete`, `rollback`, `delete`, `promote`
- **Data review:** `results`, `pending`, `missing`
- **Storage:** `cleanup`, `staging`
- **Season:** `season`, `ranking`
- **Emergency:** `pause`, `resume`
- **Admin:** `help`

`delete` is stricter than `rollback`: it wipes the child tournaments + results AND removes the `tbl_event` row itself. Use when an event was created in error (wrong-ingest, erroneous scrape, dedup-bug phantom row). Backed by the `fn_delete_event(prefix)` RPC (amendment 2026-04-21). `rollback` remains the safer default when you only want to re-ingest.

### 4. CERT → PROD Promotion

Promotion is triggered via Telegram (`promote PPW4`) and executed by a GitHub Actions workflow (`promote.yml`). The workflow reads event data from CERT via the Supabase Management API and writes it to PROD. Tournaments are created on PROD if they don't exist.

### 5. No Auto-Delete of Staging Files

Staging files are NOT automatically deleted after processing. The admin reviews results (via Telegram or web UI) and explicitly triggers cleanup via the `cleanup` Telegram command or the Supabase Dashboard.

## Alternatives Considered

1. **Tournament-centric ingestion (current)** — requires tournaments to pre-exist. Rejected: we don't know tournament compositions until XML files arrive.
2. **Webhook-based Telegram interaction** — requires a persistent server to receive Telegram webhooks. Rejected: adds infrastructure complexity. GAS polling every 5 min is sufficient for admin commands.
3. **Auto-complete events after N hours** — rejected: impossible to know when all emails have arrived. Only the admin knows.
4. **Direct PROD ingestion** — rejected: no review step. CERT-first allows validation before affecting production rankings.

## Consequences

### Positive
- Events serve as natural grouping for multi-day, multi-email ingestion.
- Admin has full control over the ingestion lifecycle from their phone via Telegram.
- Rollback is safe and complete — deletes all ingestion artifacts under the event.
- CERT → PROD promotion provides a review gate before production changes.

### Negative
- Two-event date collision requires manual resolution (delete/reschedule one event temporarily).
- 5-minute polling latency for Telegram commands (acceptable for admin operations).
- GAS script complexity increases (email polling + Telegram command handling).

### Note (ADR-031)
"Active season" references in this ADR (lines 24, 48) are now auto-derived from season dates rather than manually set. Behavior is unchanged — `WHERE bool_active = TRUE` still resolves to the correct season, but activation is automatic per ADR-031.

### Amendment 2026-04-21 — `fn_delete_event` RPC + Telegram `delete` command (FR-95)

**Problem** — `fn_rollback_event` wipes child tournaments + results and resets the event to `PLANNED`, but leaves the `tbl_event` row in place. When an event was created in **error** (wrong-ingest, erroneous scrape, dedup-bug phantom row like the three EVF duplicates cleaned up earlier on 2026-04-21), rollback-only leaves an orphan row the admin must then hand-delete via direct SQL. That two-step dance is not captured anywhere durable — every operator reinvents it.

**Decision** — Add a single transactional RPC:

```sql
fn_delete_event(p_prefix TEXT) RETURNS JSONB
-- 1. Resolve prefix to id_event in active season (same helper as fn_rollback_event)
-- 2. For every child tournament: fn_delete_tournament_cascade(id)
-- 3. DELETE FROM tbl_event WHERE id_event = v_event_id
-- Returns: {status: "DELETED", event_id, event_code, tournaments_deleted,
--          results_deleted, event_deleted: TRUE}
```

Same permission model as `fn_rollback_event` (REVOKE anon, GRANT authenticated). Migration: `20260421000001_fn_delete_event.sql`. Tests: `10.29–10.32` in `supabase/tests/10_ingest_pipeline.sql`.

**When to use `delete` vs `rollback`:**

| Situation | Command | Effect |
|---|---|---|
| Re-ingest same event with corrected source | `rollback` | Wipes results, event row + children stay, can re-ingest |
| Event was created in error (wrong code, phantom row, scraper dedup bug) | `delete` | Wipes everything including the event row; must re-create via calendar scraper or CRUD |

**Telegram surface** — New `delete <prefix>` command alongside the existing `rollback`. Routes to `fn_delete_event` via the same GAS polling path. Counted in the Lifecycle category of UC27 (brings the total to 17 commands).

**Historical** — This tool should have been built on 2026-04-20 during the PEW7 + EVF duplicate cleanup, when the two-step `fn_rollback_event` + manual `DELETE FROM tbl_event` sequence was used three times in the same session. It wasn't, so it's captured here retroactively as a durable artifact rather than living in ad-hoc scripts.

### Amendment 2026-06-19 — `ingest <prefix> <url> [cert|prod]` command (N15)

**New Lifecycle command** (brings the total to **18**): `ingest <prefix> <url> [cert|prod]`. The admin supplies the FTL eventSchedule URL; GAS resolves the active-season event by prefix and dispatches the **`ingest-event.yml`** GitHub Actions workflow with `{event_code, season_end_year, target (default cert), url_event:<url>}` — the **same GAS `getUpdates`→`workflow_dispatch`+PAT path** the `promote` command already uses (no webhook, no new infra — reuses ADR-041/ADR-023). The workflow sets `tbl_event.url_event` (admin-managed write), re-ingests from the URL under the NEW pipeline (keep-rule + N14 `url_results`), and **sends the staging report(s) (full `.md` + `.diff.md`) back to Telegram** via ADR-059's `send_staging_report`/`send_document` (`ingest_cli --send-telegram --md-target storage`). Closes the loop: `ingest <prefix> <url>` → review the staging docs on the phone → `promote <prefix>` → PROD. The GAS snippet is delivered as [archive/legacy-2026-07/telegram-ingest-command-gas.md](../archive/legacy-2026-07/telegram-ingest-command-gas.md) (the GAS project is external, so it is a manual paste). Repo side: `ingest-event.yml` gains an optional `url_event` input; `ingest_event_from_url` gains `url_event_override` / `send_telegram` / `md_target`; `db_connector.set_event_url_event`. Tests N15.1–N15.4 (`test_ingest_telegram_staging.py`).

### Amendment 2026-10-03 — domestic results reach PROD only through promote; exact codes (ADR-108)

[ADR-108](108-promote-replays-verified-cert-ingestion.md) changes three commands:

- **`ingest`** keeps both targets for international events. For a domestic event, `ingest-event.yml` refuses `target: prod`: domestic results reach PROD only through promote, which replays a verified CERT run there.
- **`promote`** takes the exact event code. A prefix is answered with the matching exact codes and nothing runs.
- **`complete`** takes the exact event code too, instead of `_resolve_event_prefix` (`LIKE prefix%` … `LIMIT 1`, which lets `PEW1` match `PEW11`). It remains a manual close and does not check the end date. Automatic completion follows ADR-108 §7.

Implemented 2026-10-03: `complete` in build step 11; `promote`, `ingest-event.yml`'s refusal of `target: prod` and the GAS `ingest` command's refusal of `prod` in build step 12 (ADR-108 §6).

### Amendment 2026-10-03 (b) — one bot source; the e-mail intake retired; `help` is the command list

- The live Apps Script project runs `scripts/gas_email_ingestion.js` unchanged. The second copy, `doc/gas/Code.gs`, was the one actually deployed while the `.js` drifted; it is gone, and its content became the `.js`.
- The e-mail intake is retired ([ADR-023](023-email-ingestion-gas-storage.md) amendment): the e-mail check and the `ingest` (no arguments), `staging`, `cleanup`, `pause` and `resume` commands are removed, along with `ingest.yml`. `send <EVENT-CODE> participants` is removed too ([ADR-080](080-clean-roster-ftl-seeding.md) §5, withdrawn 2026-09-25).
- The `delete <prefix>` command of the 2026-04-21 amendment never reached the bot. `fn_delete_event` exists; the bot does not offer it.
- The bot's `help` is the command list: 21 commands, each naming CERT or PROD, also listed in the handbook's operator runbooks. `python/tests/test_gas_bot.py` (GAS.SRC.01–03, GAS.HELP.01–04) fails when help and the handled commands disagree, when a dispatched workflow does not declare an input the bot sends, or when help no longer fits one Telegram message.

### Amendment 2026-10-06 — `ingest` takes the event code only; the bot source is `scripts/gas_telegram_bot.js`

- `ingest <EVENT-CODE>` sends the event code alone. The URL is the event's own `url_event`, set in the admin UI; the bot never sends one, and a URL typed after the code is refused. `ingest-event.yml` reads the stored URL when its `url_event` input is blank. Before this, `ingest PPS1s-2026-2027` was refused with a usage text about the event code although the event carried its URL. GAS.SRC.04 pins it.
- The bot's source is renamed `scripts/gas_telegram_bot.js`. The old name described the e-mail intake retired on 2026-10-03; the content is what the live `Code.gs` runs. The dated text above keeps the name it had then.

## Amendment (2026-12-06, by ADR-124) — the commands ingest, promote and sync in the diagrams of ADR-124

**Source:** `doc/plans/ftl-results-delay-read-after-the-delay-plan-2026-12-06.html` rev 5 (section 08), signed by the user in chat on 6 December 2026 ("I accept it. all decisions as recommended. proceed"). The user signed the text of ADR-124 in chat on 6 December 2026 ("Yes, sign ADR-124").

The commands `ingest`, `promote` and `sync` of the Telegram bot start the two runs that the sequences show. A manual ingest with nothing final now sends an `info` text with the delay of FencingTimeLive. [ADR-124](124-results-delay-of-fencingtimelive.md) has the rule of the delay and its eight diagrams. These are the diagrams of this record:

<p><img src="../assets/diagrams/results-ingest-run-sequence.svg" alt="The command ingest: one recorded run that writes CERT" style="max-width:100%"></p>

<p><img src="../assets/diagrams/results-promote-sequence.svg" alt="The command promote: a second run that writes PROD" style="max-width:100%"></p>

## Amendment (2026-12-27, by ADR-053) — two commands work as a reply

`accept` and `reopen` work only as a reply to a message of the daily EVF parity check. The bot reads the last line of the message that the admin replied to, and it starts `evf-parity-sweep.yml` with the event code of that line. With no such line, the bot starts nothing. The rules of the two commands are in the amendment of [ADR-053](053-evf-parity-gate.md) of the same day. Tests: GAS.REPLY.01 to GAS.REPLY.06.
