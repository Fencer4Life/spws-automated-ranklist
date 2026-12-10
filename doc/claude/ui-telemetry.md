# UI telemetry: the procedure for each change of a public form

This file is an agent procedure. The facts of the system are in the handbook: [doc/handbook/subsystems/frontend-and-automation.html](../handbook/subsystems/frontend-and-automation.html), section "Telemetry". The decision is [ADR-126](../adr/126-telemetry-anonymous-counts-form-registry-health-dashboard.md). The names that the user signed are in `doc/plans/telemetry-names-proposal-2026-12-08.html`.

The user gave two rules on 8 Dec 2026. There must be no confusion in the future on how to build or redesign a UI form. A new form needs a dedicated tab.

## The three cases

### A new control on a form that exists

1. Add `data-tm="name"` to the control.
2. Run `node scripts/telemetry/names.ts` in `frontend/`.
3. Run `npx vitest run tests/telemetry.gate.test.ts`.

The dashboard then shows a new row and a new box in the heat map, with no dashboard code.

### A redesign of a form

1. Keep the name of each control that keeps its function. Then the history continues.
2. If a name must change, write the old name and the new name in `renames` of the form in `frontend/src/lib/telemetry/registry.ts`.
3. If a control is gone, write its name in `retired` of the form.
4. Run `node scripts/telemetry/names.ts`. The generator refuses to drop a name that has no record.

### A new form

Use the guide below: "Guide: adding a new UI form with built-in telemetry".

## Guide: adding a new UI form with built-in telemetry

The user named this guide on 9 Dec 2026. It replaces the seven old steps of "A new form". The old steps had no test of what a form is, and the drilldown modal got no form of its own. The user found the miss: "this is 50% of the ranking data display. how did we missed it?" The plan of the correction is `doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html` (signed 9 Dec 2026). The drilldown modal is the worked example of each step.

### Part A · Is it a form?

Do this test first, for each new thing that a visitor sees.

| Question | If the answer is yes |
| --- | --- |
| Is it a custom element or a plain page? | It is a form. |
| Is it a window (`role="dialog"` or `role="alertdialog"`) that a visitor can open? | It is a form (rule R9). The gate TMGATE.09 fails if it is not. |
| Does it read its own data, or does it have its own steps? | It is a form. |
| Does a visitor read it or work in it as one unit? | Ask the user. Do not decide alone. |

If each answer is no, the thing is a part of a form. Its names start with the name of the part: `barrel-step`. A count of controls says nothing about the weight of a form. The drilldown modal has few controls, and visitors read it more than any other part of the ranklist.

### Part B · The steps

1. **List the names.** List each control, each part with no action that a visitor can click, and each read mark. Give each one a name by the rules of a name below.
2. **Get the signature.** Show the user the list: the control, the name, the file and the line. The user signs the names in chat.
3. **Write the tests first.** Each test must fail before the code exists. Examples: `TMGATE.01o` (the registry entry), `TM.48` to `TM.50` (the view, the clicks, the read marks), `HFORM.25` to `HFORM.27` (the tab).
4. **Add the entry to `FORMS`** in `frontend/src/lib/telemetry/registry.ts`. It has the id, the label, the kind, the root, the components and the places. The order of `FORMS` is the order of the tabs. Put a window directly after its opener form.
5. **For a window, add the opener**: `opener: { form: 'ranklist', name: 'row-open-drilldown' }`. The name must be a control of that form (TMGATE.01). The tab then shows the opens for each 100 views of the opener form. The heat map clicks the opener to open the window.
6. **For a window that only holds a form**, record the file and the form in `WINDOW_FORMS`. Example: `RegistrationModal.svelte` holds the form `registration`.
7. **Add the form to `ELEMENT_FORMS`.** Each custom element that shows the form lists it.
8. **Attach the root.** Put `{@attach telemetry('id', 'place')}` on the root. For a window, the root is the element with `role="dialog"`. Put `<svelte:boundary onerror={() => renderError('id')}>` around it. A `<svelte:window>` stays outside the boundary. A window also gets `{@attach holdMove}` on the same element (ADR-127): an open window holds the move to a new release. VERGUARD.09 fails without it.
9. **Name each control.** Add `data-tm`. A part with no action gets `data-tm-kind="area"`. A control for the admin gets `data-tm-skip="admin"`.
10. **Divide the names of a shared component.** A component that gets its name from its caller (`OdsButton` with `tm="..."`) gives each caller's name to each form that lists it. Use `exclude` so that each form keeps only its own names.
11. **Add the read marks.** If a visitor reads the form, attach `watchRead` to an element that shows only with the content. Add `read-half` and `read-end` to `extra`. For a window, give `watchRead` the window as the root.
12. **Record each moved name.** A name that leaves a form goes into `retired` or `renames` of that form (rule R6). Its counts stay on the old tab.
13. **Put each component in one list:** `PUBLIC_COMPONENTS` or `ADMIN_COMPONENTS`.
14. **Give the example data.** The attribute `demo` must draw each control of the form. For a window, the opener must open it with example data. Example: one demo score got a results address, so the heat map shows the results link.
15. **Add the dashboard texts** to `frontend/src/lib/health/locales/en.json` and `pl.json`: `tab_<id>_1`, `tab_<id>_2`, `form_<id>`, and `place_<name>` for a new place. The user gives the Polish label. Do not invent it.
16. **Give the form a colour** in `COLORS` of `frontend/src/lib/health/tabs.ts`, and run the palette check of the skill `dataviz`.
17. **Run the generator:** `node scripts/telemetry/names.ts` in `frontend/`.
18. **Run the gate:** `npx vitest run tests/telemetry.gate.test.ts`. Rules R1 to R9 must pass.
19. **Prove it on LOCAL.** Add a step for the new form to `scripts/telemetry/local-proof.mjs`, and run it. A view and a use of the new form must arrive in the LOCAL database. The page sends each count as a read (GET to `fn_telemetry_ping`). LOCAL has no edge log, so the script writes each batch of the browser through `fn_telemetry_add`, as the Telemetry collector does on CERT and PROD (the ADR-126 amendment of 2026-12-10).
20. **Compare the pixels** (section below). The result must be zero different pixels, or only the pixels that the user asked for.
21. **Take the pictures of the tab** with `scripts/health/pictures.mjs`: Polish and English, a phone and a desktop. The script reads the Form registry. Its example data (`scripts/health/example.mjs`) needs one line for the new form. The line gives the views of an average day and the phone share. Without the line, the script stops. Put the pictures in the before and after sheet for the user.
22. **Update the documents:** the handbook table of the forms and the RTM rows of the new tests. Change ADR-126 only if a rule changes.
23. **After the release, read the first counts** on the new tab, on CERT and on PROD.

### Part C · What you do not write

- No dashboard code for the tab. The dashboard draws it from the Form registry.
- No migration. The database makes the name of a form at the first count. The limit is 40 forms.
- No test with a fixed number of tabs or a fixed tab position. Take the numbers from `FORMS`.

## The rules of a name

1. A name says what the control does. It does not say how the control looks or where it is.
2. The identity of a control is the pair of its form and its name. The name does not repeat the form: `close`, not `rules-close`.
3. A part inside a form is the first word: `drilldown-close`, `barrel-step`, `menu-calendar`.
4. The same function has the same name in each form: `lang-toggle`, `home-link`, `close`.
5. All rows of a list have one name.
6. A field has the name of its data. A filter starts with `filter-`. A question of the identity check starts with `check-`.
7. If the code already has a fixed name for the control, the telemetry name is that name.
8. A name is fixed text, lower-case letters, digits and hyphens, a maximum of 40 characters. It never holds data.

Two more forms of a fixed name are accepted, and no other:

- `data-tm={x.kind}`, when each `kind:` of that file is fixed text.
- `data-tm={tm}` in a component, when each place that uses the component gives a fixed `tm="…"`.

## What gets no name

- A control that only a signed-in admin sees gets `data-tm-skip="admin"`.
- An admin component has no telemetry.
- A part that a visitor can click, but that has no action, gets `data-tm="name" data-tm-kind="area"`.

## The names go to the user

Before a commit that adds or changes a name, show the user the list of names: the control, the name, the file and the line. The user signs the names in chat.

## A UI change must not change a pixel that was not asked for

1. Run `npm run build:ce` before the change, and copy `dist-ce/`.
2. Run `node scripts/telemetry/pixels.mjs shoot <copy> <folder>`.
3. Make the change, build again, and take the pictures again.
4. Run `node scripts/telemetry/pixels.mjs compare <before> <after>`.
5. Show the user the before and after sheet before a push.

## The proof on LOCAL

`node scripts/telemetry/local-proof.mjs <dist with the module> <dist with no module> <out.json>` opens the ranklist against the LOCAL database. It proves that a choice adds 1 to a count, and it measures the time from a click to the next paint (guard G8). Run it after each change of `frontend/src/lib/telemetry/`. A unit test in jsdom does not show the order in which a real page starts.
