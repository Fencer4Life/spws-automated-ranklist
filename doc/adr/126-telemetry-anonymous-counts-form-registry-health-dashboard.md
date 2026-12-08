# ADR-126: Telemetry — Anonymous Counts, a Form Registry and the Health Dashboard

**Status:** Accepted (signed 2026-12-08). Release 1 (the database objects, main 2ee392ec, Release run 48117412637) and release 2 (the daily Health snapshot, main 0b52f292, Release run 48125458453) are on CERT and PROD since 2026-12-08. Release 3 (the Telemetry module, the names and the gate, main 1e3791b1, Release run 48154845292) is on CERT and PROD since 2026-12-08 (the amendment of release 3). The first counts of real visitors arrived on PROD on the same day. Releases 4 and 5 are not built. The user signed the plan rev 2 in chat on 2026-12-08: "Sign as recommended". The user approved rev 4, mock rev 5, F1 A and R0 A on the same day: "Approve, F1 A, R0 A". The user signed this text on the same day: "Sign ADR-126".

**Date:** 2026-12-08

**Amends:** [ADR-083](083-server-enforced-authorization.md) §4 (one more function in the visitor allowlist), [ADR-078](078-gdpr-data-handling.md) §1 (a count is not personal data), [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md) §8 (the Health snapshot reads `fn_size_report` and keeps the history, and the configuration row holds the telemetry limit), [ADR-102](102-published-pages-share-one-scoring-module.md) §1 (the generator writes a second block into the two published pages).

**Relates to:** ADR-016 (the admin sign-in), ADR-072 (the scheduler is GitHub Actions), ADR-084 (the error boundary of the calendar), ADR-085 and ADR-092 (the two plain pages), ADR-090 (the WordPress embed and its copies), ADR-109 (a migration ships one release before the code that needs it).

**Source:** `doc/plans/telemetry-implementation-plan-2026-12-08.html` (rev 4), `doc/plans/telemetry-dashboard-mock-2026-12-08.html` (rev 5), `doc/plans/telemetry-health-dashboard-brainstorm-2026-12-08.html` (rev 2)

## Context

### 1 · What was not there

On 8 Dec 2026 the system had no telemetry. No part counted the use of a public form, and no screen showed the health of the system. The documentation index had one hit for the word, a side remark in ADR-038.

The user gave two requirements:

- See the traffic of each public form and the use of each UI element, to improve the forms that confuse the visitors.
- See the Supabase Free plan limits before they stop the system. The audit log used 86 % of the CERT database, and no alert came (ADR-125).

### 2 · What the user added during the planning

- Each public form and each informational position gets its own tab. The tab has a heat map of the form, and a table that says how to read each column.
- The traffic charts slice by year, month, week, day, hour, day of the week, weekend, device and form.
- The telemetry must not make the database grow: "I do not want the db size to be impacted".
- The rule for future UI forms must be clear in each place that a developer or an agent reads.
- The telemetry must follow the practice of the industry, and it must not make the UI slower.

### 3 · What the code and release 0 showed

- The frontend is Svelte 5.57.2 with Vite, not SvelteKit. Seven custom elements are public (`frontend/src/main.ce.ts`).
- All database requests of the frontend go through `initClient()` in `frontend/src/lib/api.ts`.
- The registration form opens in a window of the calendar and on `register.html`. The entry list opens in a window of the calendar, from the registration form, and on its own page.
- The Points calculator and the Points table are plain HTML files that `frontend/scripts/build-scoring-pages.mjs` writes (ADR-102). `<spws-document>` shows them in a frame.
- The admin functions in the database check the role `authenticated`. Only the Edge Function `dispatch-workflow` checks the second factor (ADR-083 §5).
- A count row measures 158 to 180 bytes on LOCAL with its index and its free space. 96 % of the updates stay in their page.
- With counts for each UI element in each hour, the data needs about 25 MB. That is above the limit of decision 5.
- The listener costs 0.0004 ms for one click in headless Chrome on an Apple M4, with 9,395 elements in a shadow root.

## Decision

### 1 · Counts, not events

The browser adds 1 to a count in memory. It sends the counts in one request each 30 seconds, and when the page is hidden. The database stores counts. It stores no row for one click.

A count has no visitor number, no cookie, no browser storage, no IP address, no typed value and no fencer name. The device is `phone` (a form less than 768 pixels wide) or `desktop`. The module counts nothing in these cases:

- an admin session,
- a form with the attribute `demo`,
- an automated test browser,
- a browser that sends "Do Not Track" or "Global Privacy Control".

### 2 · Two kinds of rows, 62 days in the database, older days in files

| Table | One row | Feeds |
| --- | --- | --- |
| `tbl_telemetry_view` | Day, hour, form, place, device: views, views with no action, three speed classes | The charts over time, the hour chart, the tiles, the filter "Hours" |
| `tbl_telemetry_count` | Day, name number, place, action, device: count, sum of milliseconds, sum of bytes | The heat map and the table of UI elements |
| `tbl_telemetry_name` | A number, a form, a telemetry name | The two tables above |

The database keeps 62 days. On day 1 of each month, a step writes the older days to a compressed file in a private bucket. The step reads the file back before it deletes the rows, as ADR-125 §4 does. The dashboard reads the files with the admin sign-in when a period starts more than 62 days ago.

The table of UI elements and the heat map ignore the filter "Hours", because the element rows have no hour.

### 3 · The place of a form

A form that opens in more than one place has one tab. The place is a column of each count: `{@attach telemetry('registration', 'calendar')}`. The tab has the filter "Opened from". A control keeps one name in each place.

### 4 · How the browser collects

- A name: the HTML attribute `data-tm` on each control. It changes no pixel.
- One passive listener on the root of each form, with `on()` from `svelte/events`. It reads the nearest `data-tm` name and the type of the event. It reads no value.
- A `fetch` wrapper in `initClient()` counts each request: the name, the result, the time, the size from a header. It never reads the body.
- `<svelte:boundary onerror>` on each form counts a render error.
- The send uses `fetch` with `keepalive`, at an idle moment of the browser, each 30 seconds and at `visibilitychange` and `pagehide`.
- The two plain pages get the same count code. The generator of ADR-102 writes it between a second pair of markers, and `--check` covers it.
- The module adds a maximum of 3 kB compressed to the public bundle. The build fails above it.
- The dashboard code loads only when an admin opens it.

### 5 · A hard limit of 10 MB

The three telemetry tables use a maximum of 10 MB in one database. `fn_telemetry_record` reads the real size. At the limit it adds to rows that exist and makes no new row. The limit is a column of `tbl_audit_archive_config` (ADR-125). The Health snapshot sends a Telegram message at 70 % and at 100 %.

Other limits of the write function: 60 names for one form, 40 forms, 100 items in one request. The telemetry tables have no audit trigger.

### 6 · The Health snapshot and the Health dashboard

- The Health snapshot is one new step of the daily job `audit` of `event-close.yml`. It reads `fn_size_report` (ADR-125) and the new `fn_health_measure`, and writes one row of `tbl_health_snapshot` for each environment.
- It sends a Telegram message only when a state changes. The Size check of ADR-125 stays the one alert for its three values.
- The Health dashboard is the admin view `admin_health`. It has the tabs System, Database, and one tab for each form of the Form registry.

### 7 · The rule for each UI form

A test enforces each rule (the gate `TMGATE`, in `npm test`, `scripts/preflight.sh` and CI).

| No. | Rule |
| --- | --- |
| R1 | Each form has one entry in the Form registry (`frontend/src/lib/telemetry/registry.ts`): id, tab label, kind, component, places. |
| R2 | The root of a Svelte form has the attachment and an error boundary. A plain page gets the page script from the generator. |
| R3 | Each control of a public component has a `data-tm` name, or `data-tm-skip` with a reason. |
| R4 | A name says what the control does. It is unique in its form, with lower-case letters, digits and hyphens, and a maximum of 40 characters. |
| R5 | A name never holds data: no id, no fencer, no event, no typed text. |
| R6 | A redesign keeps the name of each control that keeps its function. A changed name is recorded in the Form registry. |
| R7 | An admin component has no telemetry. Each component is in the list of public components or of admin components. |
| R8 | A form has example data, so that the heat map can draw it. |

A new form needs four things: a registry entry, the attachment, the names, and the example data. The dashboard then draws its tab with no dashboard code. A plan that changes a public form has a table of the names that it adds, changes and removes.

## The design in pictures

The diagrams and the mock are the ones that the user approved during the brainstorm and the planning. The diagram files are shared with the handbook.

### Flow: which part gives its output to which part

A box with a dashed border is a system of a different party. A box with a blue fill is a table. The box with a green border exists today (ADR-125). Each arrow is one output.

![Flow diagram: the form root, the page script, the API client and the error boundary give events to the Telemetry module, which writes through fn_telemetry_record to the two count tables. The Health snapshot reads fn_size_report, fn_health_measure, the Management API and the Actions API, writes tbl_health_snapshot, moves old days to the private bucket and sends a Telegram message. The Health dashboard reads the tables, the files and the Form registry.](../assets/diagrams/telemetry-flow.svg)

### Sequence: a visitor uses a form

![Sequence diagram: a visitor opens a form, the Telemetry module counts the view, the requests and each action in memory, and writes the counts with fn_telemetry_record each 30 seconds or when the page is hidden.](../assets/diagrams/telemetry-visit-sequence.svg)

### Sequence: the Health snapshot, and the admin reads the dashboard

![Sequence diagram: the daily job reads the sizes and the limits of CERT and PROD, the disk and the request counts, and the last run of each workflow. It writes one snapshot for each environment and sends a Telegram message when a state changes. The admin opens the dashboard, which reads the snapshots and the counts.](../assets/diagrams/telemetry-health-snapshot-sequence.svg)

### Flow: what a new form needs (decision 7)

![Flow diagram: a Form registry entry, the attachment on the root, a data-tm name on each control and example data make the gate TMGATE green. The dashboard then draws the tab, the heat map and the table with no dashboard code.](../assets/diagrams/telemetry-new-form.svg)

### The approved mock of the Health dashboard

The pictures show mock rev 5. A formula made all usage numbers of the mock. The interactive mock is [`doc/plans/telemetry-dashboard-mock-2026-12-08.html`](../plans/telemetry-dashboard-mock-2026-12-08.html).

The tab System shows the traffic of the forms over time, by day of the week, by device and by hour.

<p><a href="assets/adr-126-mock-system.png"><img src="assets/adr-126-mock-system.png" alt="The tab System of the mock: tiles, the views of each form over time with one dot for each week, the views on an average day of the week, phone and desktop over time, and the views in an average hour of the day." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

The tab Database shows the Free plan limits of CERT and PROD together, the size over time, and the largest tables.

<p><a href="assets/adr-126-mock-database.png"><img src="assets/adr-126-mock-database.png" alt="The tab Database of the mock: tiles, the database size of CERT and PROD over time against the Free plan limit of 500 MB and the alert at 250 MB, the table of all limits, and the largest tables." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

A form tab shows the views over time, the heat map, and the table of UI elements with the description of each column.

<p><a href="assets/adr-126-mock-form-ranklist.png"><img src="assets/adr-126-mock-form-ranklist.png" alt="The tab Ranklist of the mock: tiles, the views over time, the average hour, the heat map of the form, and the table of UI elements with the column Look at and its description." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

The tab Registration shows the places where the form opens, and the steps of the registration from the code.

<p><a href="assets/adr-126-mock-form-registration.png"><img src="assets/adr-126-mock-form-registration.png" alt="The tab Registration of the mock: the filter Opened from, the table of places, the steps of the registration, the table of side steps and ends, the heat map and the table of UI elements." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

The tab Entry list on a phone: the tab strip moves sideways, the selected tab stays in view, and the heat map has one column.

<p><a href="assets/adr-126-mock-phone-entry-list.png"><img src="assets/adr-126-mock-phone-entry-list.png" alt="The tab Entry list of the mock on a phone width of 390 pixels: the tab strip, the filters, the tiles in two columns, the charts at the width of the screen, and the heat map in one column." style="display:block;max-width:100%;height:auto;border:1px solid #d7dce4;border-radius:8px"></a></p>

## Alternatives considered

1. **A product of a third party (PostHog, Plausible, Umami).** Rejected. A third party receives each event and the IP address. It is a second dashboard, which does not show the database or the workflows. Automatic capture reads a shadow root badly. It gives the replay of a visit, which the user did not ask for.
2. **One row for each event.** Rejected. It grows with each click: the error of the audit log again (ADR-125).
3. **Counts for each UI element in each hour, 90 days, with day rows for 13 months.** The signed plan rev 2. Rejected after release 0: about 25 MB, above the limit of decision 5.
4. **The same as decision 2, with element hours for the last 14 days.** Rejected: about 8 MB, close to the limit. The user did not ask for hours at the element level.
5. **A limit of 30 MB.** Rejected after the user's words about the size.
6. **A new workflow for the Health snapshot, each 6 hours.** Rejected: one record in a day is sufficient for a budget of 3.2 MB in a month. The daily job of ADR-125 already has the keys.
7. **A tab for each place of a form.** Rejected: five tabs for two forms, and the history of one control in two tabs.
8. **`fetchLater()`.** Not now. Chrome recommends it, but the build supports Safari 14 and Firefox 78. It is a later option.
9. **A click with no action as PostHog defines it** (a click that changes nothing on the page). Rejected: the module must watch the page after each click. The developer marks an area that looks like a control instead.

## Consequences

- The visitor allowlist of ADR-083 gets one function: `fn_telemetry_record`. pgTAP 52.7 and `scripts/check-security-posture.sh` change together.
- ADR-078 gets one paragraph: a count is not personal data, and the visitors get one sentence about the counts.
- The private bucket of the telemetry files is new. The storage of the files grows by approximately 4 MB in a year, of 1 GB.
- The database part is a maximum of 7.1 MB that does not grow.
- New tests:
  - pgTAP 155 (`HEALTH`) and 156 (`TELEM`).
  - pytest `HSNAP`.
  - Vitest `TM`, `TMGATE`, `TMPERF`, `HDASH`, `HFORM`.
  - One Playwright report of the time from a click to the next paint.
- New files are listed in the plan, section 5.
- The rule of decision 7 is written in the handbook, `doc/claude/ui-telemetry.md`, `doc/claude/planning.md`, `CLAUDE.md`, the project skill `ui-telemetry`, and the memory.
- Requirements: FR-189 (Health snapshot), FR-190 (Health dashboard), FR-191 (usage counts), FR-192 (the rule for UI forms).

## Amendment 2026-12-08 — release 3: the names, the gate and three corrections

The user signed this amendment in chat on 2026-12-08: "Sign and commit". Release 3 is on CERT and PROD since 2026-12-08 (main 1e3791b1, Release run 48154845292). The user signed the names of each form in chat on 2026-12-08: "Sign the names" (`doc/plans/telemetry-names-proposal-2026-12-08.html`, rev 3). The user approved the before and after sheet on the same day: "Approve the sheet" (`doc/plans/telemetry-names-before-after-2026-12-08.html`).

### What release 3 decides inside the rules R1 to R8

1. **The identity of a control is the pair of its form and its name.** The form comes from the attachment on the root of the form. The name comes from the control. `tbl_telemetry_name` stores the pair. A shared component, for example `LangToggle`, has one fixed name and counts on the form that contains it. A name does not repeat the form. Each place outside the tab of a form shows the pair, for example `rules / close`.
2. **Rule R5 accepts two more forms of a fixed name.** `data-tm={x.kind}` is accepted when each `kind:` of that file is fixed text. `data-tm={tm}` is accepted when each place that uses the component gives a fixed `tm="…"`. The gate reads those texts. Each other expression fails TMGATE.05.
3. **One function has one name.** Two copies of a control for two layouts have the same name. The generated list `names.generated.ts` shows each place of a name.
4. **The ranklist and the calendar have one attachment.** `App.svelte` shows the two forms, and the attachment follows `currentView`. The root is a wrapper with `display: contents`, which adds no box.
5. **A form inside a form counts on the inner form only.** The Season rules window, the registration form and the entry list open inside another form.
6. **A page of text counts `read-half` and `read-end`** with the action `use`. The database needs no new action.
7. **The registration form counts nine steps.** The value `loading` of the type `Step` gets no count.
8. **An admin session is a stored sign-in session of the project.** The module then sends nothing (rule R7).

### Three corrections of the text above

1. **Guard G7.** The plan said that the write function stops after 2 seconds. A statement timeout that a function sets does not stop the call that runs. On LOCAL, a function with 200 ms slept 1,003 ms. `fn_telemetry_record` now has `lock_timeout = 2s` (migration `20261212000001_telemetry_write_lock_timeout.sql`). The role `anon` stops each call after 3 seconds. pgTAP TELEM.27a and TELEM.27b test the two limits.
2. **Decision 4, the listener.** The module uses `addEventListener` with `passive: true`, not `on()` from `svelte/events`. The two plain pages run the same module, and they have no Svelte.
3. **The file of the attachment** is `frontend/src/lib/telemetry/attach.ts`. It uses no runes, so it is not a `.svelte.ts` file.

### What release 3 measured

- The pictures of each form before and after the change have zero different pixels, in 20 pictures (`frontend/scripts/telemetry/pixels.mjs`).
- Guard G8 on LOCAL measures the time from a click to the next paint. The median is 9.3 ms with the module and 9.2 ms with no module (`doc/plans/telemetry-g8-report-2026-12-08.html`).
- A choice in the ranklist adds 1 to its count in the LOCAL database (`frontend/scripts/telemetry/local-proof.mjs`).
- The module is 2,688 bytes compressed. The limit is 3,072 bytes.

### What stays open after release 3

- Decision D9 wants the text of a render error. The database has no column for it. The error boundary counts `render-error` now, and the text needs a migration in a later release.
- The custom-element bundle is 1,373 kB. It was 1,362 kB before release 3, above the budget of 1,300 kB of `vite.config.ce.ts`.

## Open items

1. **The second factor for the two dashboard functions.** They check the role `authenticated`, as each admin function in the database does today. They give counts and sizes, and no personal data. Recommendation: keep the pattern of today.
2. **A tab close in an automated browser lost the last send** in release 0. The send each 30 seconds limits the loss to the last 30 seconds of a visit. Release 3 measures it again with `pagehide`.
3. **The names of each form.** Closed on 2026-12-08: the user signed the names (the amendment of release 3).
