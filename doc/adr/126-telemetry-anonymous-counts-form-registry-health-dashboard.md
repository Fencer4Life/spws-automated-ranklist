# ADR-126: Telemetry — Anonymous Counts, a Form Registry and the Health Dashboard

**Status:** Accepted (signed 2026-12-08). Releases 1 to 5 are on CERT and PROD. The user signed the amendment of 2026-12-09 (the drilldown modal as the form `drilldown`, and rule R9) on the same day. It is on CERT and PROD since 2026-12-09. The user signed the amendment of 2026-12-10 (telemetry with no visitor write) on 2026-12-10. It is not released yet.

**Date:** 2026-12-08

**Amends:** [ADR-083](083-server-enforced-authorization.md) §4 (one more function in the visitor allowlist), [ADR-078](078-gdpr-data-handling.md) §1 (a count is not personal data), [ADR-125](125-audit-log-records-changes-and-moves-old-rows-to-files.md) §8 (the Health snapshot reads `fn_size_report` and keeps the history, and the configuration row holds the telemetry limit), [ADR-102](102-published-pages-share-one-scoring-module.md) §1 (the generator writes a second block into the two published pages).

**Relates to:** ADR-016 (the admin sign-in), ADR-072 (the scheduler is GitHub Actions), ADR-084 (the error boundary of the calendar), ADR-085 and ADR-092 (the two plain pages), ADR-090 (the WordPress embed and its copies), ADR-109 (a migration ships one release before the code that needs it).

**Source:** `doc/plans/telemetry-implementation-plan-2026-12-08.html` (rev 4), `doc/plans/telemetry-dashboard-mock-2026-12-08.html` (rev 5), `doc/plans/telemetry-health-dashboard-brainstorm-2026-12-08.html` (rev 2)

**The record of the signatures and the releases:**

- The user signed the plan rev 2 in chat on 2026-12-08: "Sign as recommended".
- The user approved rev 4, mock rev 5, F1 A and R0 A on the same day: "Approve, F1 A, R0 A".
- The user signed this text on the same day: "Sign ADR-126".
- Release 1 (the database objects, main 2ee392ec, Release run 48117412637) is on CERT and PROD since 2026-12-08.
- Release 2 (the daily Health snapshot, main 0b52f292, Release run 48125458453) is on CERT and PROD since 2026-12-08.
- Release 3 (the Telemetry module, the names and the gate, main 1e3791b1, Release run 48154845292) is on CERT and PROD since 2026-12-08 (the amendment of release 3). The first counts of real visitors arrived on PROD on the same day.
- Release 4 (the Health dashboard with the tabs System and Database, main 215e3508, Release run 48259641140) is on CERT and PROD since 2026-12-09. The user signed the amendment of release 4 in chat on 2026-12-08: "Sign it".
- Release 5 (one tab for each public form, with a heat map and a table of UI elements) is on CERT and PROD since 2026-12-09, in the same merge. The user signed the amendment of release 5 in chat on 2026-12-09: "Sign it".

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

## Amendment 2026-12-08 — release 4: the Health dashboard, the tabs System and Database

**Status of this amendment:** Accepted. The user signed it in chat on 2026-12-08: "Sign it". Release 4 is on CERT and PROD since 2026-12-09 (main 215e3508, Release run 48259641140), in one merge with release 5. The sheet `doc/plans/telemetry-release-4-sheet-2026-12-08.html` shows each screen. It had four items for the approval of the user: the menu entry, the sentence for the visitors, the two tabs and the Polish texts. The user approved the four items on 2026-12-08: "Approve all four".

### What release 4 builds

1. **The admin view `admin_health`.** The admin menu has a fourth entry. `App.svelte` loads `frontend/src/components/health/HealthDashboard.svelte` with a dynamic import. A visitor never downloads the dashboard file (guard G6, TMPERF.07).
2. **Two tabs.** The tab System shows the traffic of the public forms, the scheduled work and the errors. It also shows the secrets that expire. The tab Database shows the Free plan limits, the size over time, each limit and the largest tables. The tab strip reads the Form registry, so release 5 adds the form tabs with no change of the strip.
3. **Two reads.** The dashboard calls `fn_health_dashboard` and `fn_telemetry_report`, at the same time. The answer of `fn_telemetry_report` also holds the period before, for the change of the tile Views.
4. **Plain functions.** `frontend/src/lib/health/` holds the functions of the mock with no DOM. They are the ticks, the period, the filters, the groups, the signals and the limits. The four rules of the column Look at are there too.
5. **The sentence for the visitors (decision D8).** The consent step of the registration form has one sentence about the counts, in Polish and in English (the locale key `reg_rodo_counts_note`). The consent version moves from `v1.2` to `v1.3`, as [ADR-078](078-gdpr-data-handling.md) wants for a change of the consent text.

### What release 4 decides inside the signed design

1. **The Health snapshot holds two new numbers.** The first is the timer of each workflow. The step reads each `cron` line of the workflow file when it runs. The second is the database size and the file size of the other environment (`api.peer`). The limit of the Free plan is for CERT and PROD together, and the admin screen reads one environment. The tab Database adds the two numbers. A snapshot from before release 4 has one environment.
2. **The last run of a workflow shows its date and its time.** The mock showed "6 minutes ago". The step reads the runs one time each day, so a relative time is false.
3. **The mock rows with no source are absent.** They are "Schema of CERT and PROD", "Monthly active users" and "Edge Function calls". The database holds no such number. Three rows are new. They show the last move of the audit rows, the telemetry limit, and the audit rows of the last day.
4. **The admin writes the date of a secret on the tab System (decision D10).** The record holds a name and a date, never a value.
5. **The growth is the growth of the selected period.** The tile compares it with the budget of 3.2 MB for a month.
6. **The dashboard has the two languages of the application.** The mock was English. Each text is in the two files of `frontend/src/lib/health/locales/`, with one key for one text. The dashboard file loads the two files, so a visitor of a public form does not download them. The numbers and the dates follow the language: `10 799` and `8 gru 2026` in Polish, `10,799` and `8 Dec 2026` in English. A text with a count has the three plural forms of Polish. The dashboard follows the language switch of the application, and it does not read the database again. HDASH.31 to HDASH.34 test this.
7. **The file of the dashboard in the custom-element bundle has a content hash in its name.** It imports names of `main.ce.js`, and those names change with each build. The name `main.ce.js` stays, because the WordPress pages hold its address ([ADR-090](090-prod-surface-as-wordpress-menu-item.md)). TMPERF.08 tests the two names.

### The design in pictures

![Flow diagram: four sources give their numbers to the Health snapshot step, which writes one row each day. fn_health_dashboard gives the rows and the numbers of this moment to the dashboard. The public forms write the counts, and fn_telemetry_report gives them to the tab System.](../assets/diagrams/health-dashboard-flow.svg)

![Sequence diagram: the admin opens the Health dashboard. The app reads the dashboard file from the site, and the dashboard reads two functions of the database at the same time.](../assets/diagrams/health-dashboard-open-sequence.svg)

### What release 4 measured

- The dashboard file is 89 kB, and 29.4 kB compressed, with its texts in the two languages. Only a signed-in admin downloads it.
- `main.ce.js` is 1,379 kB. It was 1,373 kB before release 4.
- The telemetry names are the same 161 names. Only line numbers moved in the generated list.
- The two functions answer on LOCAL as a signed-in admin, and the real components draw the two answers (`frontend/scripts/health/pictures.mjs`).

### What stays open after release 4

- No test signs in as an admin in a real browser: the repository has no LOCAL admin with a second factor. The first check with a real sign-in is on CERT.
- The dashboard reads the days that are in the database (62 days). The read of the older days from the files of the private bucket is not built. The first day in a file is 8 Feb 2027.
- `main.ce.js` is above the budget of 1,300 kB of `vite.config.ce.ts`.
- Decision D9 (the text of a render error) stays open, as after release 3.

## Amendment 2026-12-08 — release 5: the form tabs, the heat map and the table of UI elements

**Status of this amendment:** Accepted. The user signed it in chat on 2026-12-09: "Sign it". Release 5 is on CERT and PROD since 2026-12-09 (main 215e3508, Release run 48259641140), in one merge with release 4. The sheet `doc/plans/telemetry-release-5-sheet-2026-12-08.html` shows each tab next to the mock. The user approved its five items on 2026-12-08, each as recommended: "Approve as recommended".

### What release 5 builds

- One tab for each form of the Form registry: nine tabs. The strip of the dashboard has 11 tabs.
- `frontend/src/lib/health/forms.ts`: the tiles, the table of UI elements, the places, the steps of the registration and the sentences of the heat map.
- `frontend/src/lib/health/heatmap.ts`: the frame of the heat map, the places of the controls, the sketch and the colours.
- `FormTab.svelte`, `HeatMap.svelte` and `ElementTable.svelte` in `frontend/src/components/health/`.
- Tests HFORM.01 to HFORM.24 (Vitest), HFORM.E2E (Playwright, a phone width) and TM.44d.

### What release 5 decides inside the signed design

1. **The frame has the origin of the dashboard.** The heat map writes the real form into a frame with `srcdoc`. Thus the dashboard reads the place of each control itself, in the open shadow roots too. The frame is `inert`: the admin cannot click the form.
2. **A Svelte form in the frame sends no count.** The frame holds the custom element with the attribute `demo` and the published `main.ce.js`. With `demo`, an element starts no database client, so the Telemetry module has no address.
3. **A plain page in the frame sends no count.** The dashboard reads the page from the site. It writes the page into the frame with the attribute `data-tm-off`. The page script then gives each control its name and sends nothing (TM.44d). The page keeps its database address for the data of the season. The change is one line of the page script. The generator writes it into the two plain pages and their `embed/` copies. The plan wanted a message between the page and the dashboard. A frame of the same origin needs no message.
4. **The sketch for a form whose example data does not show its controls.** A probe of the demo forms found the controls of the ranklist (10 names) and of the calendar (5 names). Four demos show one control or none: the registration form, the entry list, the FTL export and the revenue report. The window of the season rules does not open in a demo. These five forms get the sketch: one box for each UI element. The plan names the sketch as the fallback of issue I3.
5. **The frame has one height from the start, 2,000 pixels.** A frame that gets a new height lays out its page again, and the places move. The picture shows the frame down to the lowest visible element. A floating element (`position: fixed`) and an invisible element do not count.
6. **The table and the heat map ignore the filter Hours, and so does each rate of a UI element.** A count of a UI element has a day and no hour (decision R0 A). The views that a rate divides by are the views of the same days, at each hour.
7. **The entry list compares its places with the uses of a filter or of the search for each 100 views.** The mock showed a share of the views that use a filter. The counts have no visitor, so that share is not possible.

### The design in pictures

![Sequence diagram: the admin opens a form tab. The form tab counts its numbers from the report in memory. The heat map puts the real form into a frame of the same origin, reads the place of each control, and colours a box on each one. A form with no frame gets the sketch.](../assets/diagrams/health-heatmap-sequence.svg)

### What release 5 measured

- The dashboard file is 151 kB, and 48 kB compressed. It holds the names of the code and the texts of the form tabs. `main.ce.js` stays at 1,379 kB.
- On a phone width, in a real browser, each box stands on its control within 3 pixels (HFORM.E2E).

### What stays open after release 5

- Five forms need example data in their demo, so that the heat map shows the real form (rule R8).
- The read of the older days from the files of the private bucket is not built. The first day in a file is 8 Feb 2027.
- The Playwright tests are not in CI or in the preflight. HFORM.E2E runs with `npx playwright test`.

## Amendment 2026-12-09 — the drilldown modal: a form of its own, and rule R9

**Status of this amendment:** Accepted. The user signed this amendment in chat on 2026-12-09: <q>Approve, sign, commit</q>. The plan is `doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html` (rev 2). The user signed the plan in chat on 2026-12-09: <q>D4 Karta wyników and yes its tab position follows right after the ranklist tab / I sign all the rest of D1-D6 as recommended</q>. The user approved the sheet `doc/plans/telemetry-drilldown-modal-sheet-2026-12-09.html` (rev 2, items S1 to S4) with the same words. The code is on CERT and PROD since 2026-12-09 (main 84286ed3, Release run 48293998981).

### Why this amendment

The drilldown modal (`DrilldownModal.svelte`) shows the results of one fencer. A visitor opens it from the row of a fencer in the ranklist. Releases 3 to 5 recorded the modal as a part of the form `ranklist`, with three names: `drilldown-close`, `drilldown-export-ods` and `drilldown-tournament-link`. Thus the telemetry had no view of the modal, no read of the modal, and no tab for the modal. A click on the switch Ranking / PPW in the modal added to the count of the switch of the page.

The error has one cause. Rule R1 says that each form has an entry in the Form registry. No rule says what a form is. The list of forms came from the seven custom elements and the two plain pages. The gate `TMGATE.01` checks each custom element, and it did not check a window.

A check of each public component found one more window, the registration window of the calendar (`RegistrationModal.svelte`). It holds the form `registration`, and that is correct. The season rules window is the form `rules`. The drilldown modal is the only public window with no form.

### What this amendment decides

1. **Rule R9: each public window is a form.** An element with `role="dialog"` or `role="alertdialog"` in a public component is one of these three:
   - the root of a form: the same element has `{@attach telemetry(form, place)}`.
   - the frame of a form, recorded in `WINDOW_FORMS` of the Form registry: the window file uses the root component of that form (today `RegistrationModal.svelte` → `registration`).
   - a window for the admin only, with `data-tm-skip`.

   The gate `TMGATE.09` fails on each other window. The table of rule 7 gets this line:

   | No. | Rule |
   | --- | --- |
   | R9 | Each public window (`role="dialog"` or `role="alertdialog"`) is the root of a form, the frame of a form in `WINDOW_FORMS`, or for the admin only. |

2. **The form `drilldown`** (decision D1 to D4 of the plan). The Form registry gets one entry, directly after `ranklist`:

   | Field | Value |
   | --- | --- |
   | id | `drilldown` |
   | Tab label | Drilldown modal. In Polish: Karta wyników (the words of the user, decision D4) |
   | Kind | informational |
   | Root | `components/DrilldownModal.svelte` |
   | Places | `ranklist` (decision D2) |
   | Opener | the control `row-open-drilldown` of the form `ranklist` |
   | Extra names | `read-half`, `read-end` |

   The names of the form are `chart-row`, `close`, `export-ods`, `lang-toggle`, `read-end`, `read-half`, `result-row`, `tournament-link` and `view-switch`. The rows of the chart and the rows of the results have no action, but a visitor clicks them. They count as areas (decision D3). The form `ranklist` records `drilldown-close`, `drilldown-export-ods` and `drilldown-tournament-link` as retired names (rule R6).

3. **The field `opener`.** A control of a different form can open a form. Then the Form registry gives that form the field `opener`. It holds the opener form and the name of the control. The dashboard uses it three times:
   - The tab of the window stands with the tabs of the kind of its opener form, directly after the tab of the opener form.
   - The tab gives the opens for each 100 views of the opener form.
   - The heat map shows the opener form in its frame, clicks the opener, and measures the controls of the window only.

4. **The attachment marks its root.** The attachment `telemetry(form, place)` writes the attribute `data-tm-form` on its root, before the check of the browser signal Do Not Track. It removes the attribute at the end. The heat map uses the attribute to find the window in the frame. The attribute holds the id of the form only, and no data of a visitor.

5. **A shared component gives each of its names to each form that lists it.** `OdsButton.svelte` gets its name from its caller: `export-ods` in the modal, `export-ods-list` in the ranklist. A form lists the names of a different caller in the new field `exclude`. Thus `ranklist` excludes `export-ods`, and `drilldown` excludes `export-ods-list`.

6. **The counts in the database stay where they are** (decision D6). The counts of the three old names before the release stay on the tab Ranklist. The days before the release have no view of the modal. The opens of those days are the uses of `row-open-drilldown`.

7. **The guide.** `doc/claude/ui-telemetry.md` has the procedure <q>Guide: adding a new UI form with built-in telemetry</q>. Part A is the test "Is it a form?". Part B gives the steps from the registry entry to the LOCAL proof. Part C lists what the dashboard draws with no code of its own. The skill `ui-telemetry` points to the guide.

### The design in pictures

![Flow diagram: the ranklist form opens the drilldown modal. Each of the two forms gives its counts to the Telemetry module, which writes them through fn_telemetry_record. The Form registry gives the tab of the dashboard and the field opener.](../assets/diagrams/telemetry-drilldown-flow.svg)

![Sequence diagram: a visitor opens the drilldown modal from the row of a fencer. The ranklist form counts the use of row-open-drilldown. The modal counts its view, its controls, its read marks and its read of the scores on the form drilldown.](../assets/diagrams/telemetry-drilldown-visit-sequence.svg)

![Sequence diagram: the admin opens the tab Drilldown modal. The heat map shows the ranklist in the frame, clicks the opener, and measures the controls inside the modal only.](../assets/diagrams/telemetry-drilldown-tab-sequence.svg)

### What this amendment measured

- The Telemetry module is 2,747 bytes compressed. The limit is 3,072 bytes (TMPERF.06).
- The Form registry has 10 forms and 167 names. The limit of the database is 40 forms.
- The LOCAL proof opened the modal one time in a real browser. These counts came:
  - one use of `row-open-drilldown` on `ranklist`
  - one view of `drilldown`
  - one use of `close` on `drilldown`
  - one request on `drilldown`

  The old name `drilldown-close` counted nothing.
- The pixel comparison of the public forms, before and after, found 0 different pixels in each form but the ranklist with the modal open. There, the name of the example tournament is a link now, because the example data got a results address.

### What stays open after this amendment

- The Playwright tests do not run in CI. The test HFORM.E2E2 runs on LOCAL only.
- On a tall screen, the short results of a fencer show completely at the open. Then `read-half` and `read-end` count at the open. The window of the season rules has the same property.
- The nine colours of the traffic chart do not pass the check for colour blindness for each pair. The tenth colour, `#b5179e`, makes no pair worse. A new palette is a separate decision.

## Amendment 2026-12-10 — telemetry with no visitor write

**Status of this amendment:** Accepted. The plan is `doc/plans/telemetry-no-visitor-write-plan-2026-12-09.html` (rev 1). The user signed it in chat on 2026-12-10, with each of the decisions D1 to D7 as recommended: <q>Sign as recommended</q>. The user then asked for this record in chat on 2026-12-10: <q>make sure you update the telemetry documents and ADRs / I sign off</q>. Not released yet. The analysis is in `doc/plans/prod-disk-io-assessment-2026-12-09.html` and `doc/plans/prod-disk-io-explained-2026-12-09.html`.

### Why this amendment

On 9 Dec 2026 at 21:30 UTC, Supabase sent a mail about PROD: <q>Your project is depleting its Disk IO Budget</q>. Read-only SQL and the PROD logs gave these facts:

- On Supabase, `archive_timeout` is 120 seconds. After a write, Postgres closes the open WAL file within 2 minutes, and a closed WAL file always has 16 MB. Supabase does not let us change this value.
- Each telemetry post of decision 4 was one write. One post wrote 1,180 bytes of WAL records (the average of 963 posts), but it closed a WAL file of 16 MB.
- In the 24 hours to 22:29 UTC on 9 Dec, PROD closed 351 WAL files. The average since 22 Mar 2026 is 22 a day. 264 periods of 2 minutes had a write, and in 236 of them the telemetry post was the only write.
- A read writes no WAL. On LOCAL, an upsert on an UNLOGGED table still wrote 48 bytes (its COMMIT record). Thus no table type removes the problem.

The WAL files use less than 7 % of the Disk IO Budget of the Nano compute. Thus this amendment removes the waste, but it does not prove the cause of the mail. The Health snapshot now measures the WAL files of each day (decision 6 below).

### What this amendment decides

1. **A visitor never causes a database write for telemetry.** The Telemetry module sends each batch with GET to `fn_telemetry_ping(p_d)`, with the batch as JSON in `p_d`. The function is IMMUTABLE, reads no table and writes nothing. PostgREST runs each GET in a read-only transaction.
2. **The Supabase edge log is the buffer.** The edge log keeps the address of each request for one day. Proof P1 showed a full address of 12,100 characters in the CERT edge log. The module divides a batch whose address is longer than 8,000 characters (`MAX_URL_CHARS`).
3. **The Telemetry collector writes the sums.** The workflow `telemetry-collect.yml` runs `python/tools/telemetry_collect.py` for CERT and PROD. It runs four times a day (decision D2). Each run reads the ping lines of the closed hours of the last 23 hours. It reads them through the Management API logs endpoint, in one read (see the fix below). Then it writes all new hours in one call of `fn_telemetry_write_hours`.
4. **Each hour goes in one time.** `tbl_telemetry_hour` keeps one row for each closed hour (UTC) that the collector wrote. A second run skips that hour. Thus three runs of a day can fail with no loss.
5. **One copy of the rules.** `fn_telemetry_add(p_body, p_at)` holds the checks and the additions of the old `fn_telemetry_record`, for the hour of `p_at` in Warsaw. `fn_telemetry_record` and `fn_telemetry_write_hours` call it. The function refuses a batch that breaks a rule, and only that batch.
6. **The Health snapshot counts the WAL files.** `fn_wal_counter()` gives `pg_stat_archiver.archived_count` and `pg_stat_wal.wal_bytes`. The snapshot keeps the counter each day, and the difference of two snapshots is the WAL files of a day. At 200 WAL files a day (`WAL_FILES_DAY_ALERT`), the step sends one Telegram message. The table All limits of the tab Database has the row "WAL files of a day".
7. **The collector reads the time and the address only.** The edge log also holds the IP address and the headers of each request. The query of the collector selects `timestamp` and `request.url` only (test TCOL.08).
8. **The counts arrive later.** The dashboard shows the counts up to the last run of the collector. They are at most about 6 hours and 15 minutes old.
9. **The design accepts a small loss** (decision D3). The edge log is "best effort", and it keeps one day.
10. **Release 4 removes `fn_telemetry_record`.** It leaves the visitor allowlist of ADR-083 §4 after release 3 is on PROD. Then the version guard of ADR-127 moved each open page to the new release.

### The fix of 10 Dec 2026: one log read, and a wait on HTTP 429

Plan `doc/plans/telemetry-collector-rate-limit-fix-plan-2026-12-10.html`, signed by the user on 10 Dec 2026 with the words "Sign as recommended".

The first PROD run of the collector (dry run 48602807835) read the edge log one time for each hour, with no pause. About 10 reads passed. Then the logs endpoint answered HTTP 429 (too many requests), and the run stopped with no write. The unit tests used a fake reader, so they did not find this.

1. **One read for the window (F1).** The collector reads the lines of all new hours in one read. It puts each line into the hour of its own time.
   - A read that gives 1,000 rows can miss lines. 1,000 (`ROW_LIMIT`) is the row limit of a Supabase log query.
   - Then the collector reads that time again in two halves, cut on the hour.
   - A full page for one hour stops the run with no write.
2. **A wait on HTTP 429 (F2).** The reader waits the seconds of `Retry-After`, or 10, 30 and 60 seconds, and reads again, at most 3 times. A wait is never longer than 120 seconds. After the third wait, a fourth HTTP 429 stops the run with no write.
3. **The proof (F3).** Four runs, in this order: CERT dry, CERT real, PROD dry, PROD real. The user gets the numbers of each run before the next run.

### Corrections of the text above

- Decision 4 and the flow diagram say that `fetch` with `keepalive` posts the counts to `fn_telemetry_record`. From release 3 of this amendment, the module sends a GET to `fn_telemetry_ping`, also with `keepalive`. The times of a send stay the same: each 30 seconds, `pagehide` and a hidden tab.
- Section 1 of the Decision says that `fn_telemetry_record` writes the two count tables. From release 3, the Telemetry collector writes them through `fn_telemetry_write_hours`.

### The design in pictures

![Flow diagram: before, a public page posts each batch to fn_telemetry_record, each post is a database write, and each write closes a WAL file. After, the page sends a GET to fn_telemetry_ping, which writes nothing, the edge log keeps the address, and the Telemetry collector writes the database four times a day.](../assets/diagrams/telemetry-collector-flow.svg)

![Sequence diagram: a public page sends a GET with the counts in the URL. The Supabase API writes one log line with the URL and calls a read-only function. Four times a day the Telemetry collector reads the log lines of 24 hours, checks the names, sums by hour and writes the counts of each hour to the database.](../assets/diagrams/telemetry-collector-sequence.svg)

### Alternatives considered

1. **A buffer service outside Supabase** (a Cloudflare Worker). Rejected for now: a new vendor, a new account, a new secret and a new part to monitor. It is the fallback if the edge log changes.
2. **A buffer in the WordPress site.** Rejected: it needs a plugin on the host, and the github.io pages would send data to a different site.
3. **The browser keeps the counts longer.** Rejected: visitors come at all times, so the writes stay in most periods of 2 minutes.
4. **UNLOGGED telemetry tables.** Rejected with a measurement: the COMMIT record (48 bytes) still closes the WAL file, and a crash empties the tables.
5. **The PROD telemetry goes to the CERT database.** Rejected: it moves the WAL files to CERT and does not remove them.
6. **The Micro compute.** Rejected: about $10 a month to pay for the waste, against the Free plan target of ADR-125.

### What this amendment measured

- P1: the CERT edge log kept addresses of 2,099, 6,099 and 12,100 characters, each to its last character.
- P2: a read wrote 0 bytes of WAL on LOCAL. On PROD, 42,874 read-only visitor calls wrote 0 bytes.
- P3: the Supabase log tool reads the time, the address and the status of each line. The read with the CI token was not tested on CERT before the PROD approval. The first PROD run got HTTP 429 (see the fix of 10 Dec 2026).
- P4: on LOCAL, an UNLOGGED upsert wrote 48 bytes and a normal upsert wrote 184 to 320 bytes.
- Tests: pgTAP WALC.01–05 and TWH.01–12, pytest HSNAP.19–22 and TCOL.01–15, vitest TM.24, TM.24b and HDASH.36.

### What stays open after this amendment

- Release 4: the removal of `fn_telemetry_record`, after release 3 is on PROD.
- One full day on CERT, with the counts of the collector against the counts of the old function. This was planned before the PROD approval, but it was not done. The runs of F3 are the first real reads.
- Decision D7: the user can ask Supabase support for a longer `archive_timeout`. The text is in the plan.
- The Disk IO chart in the Supabase dashboard (decision D1 of the assessment). Only the user can read it.

## Open items

1. **The second factor for the two dashboard functions.** They check the role `authenticated`, as each admin function in the database does today. They give counts and sizes, and no personal data. Recommendation: keep the pattern of today.
2. **A tab close in an automated browser lost the last send** in release 0. The send each 30 seconds limits the loss to the last 30 seconds of a visit. Release 3 measures it again with `pagehide`.
3. **The names of each form.** Closed on 2026-12-08: the user signed the names (the amendment of release 3).
