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

1. Add an entry to `FORMS` in `registry.ts`. It has the id, the tab label, the kind, the root, the components, the places and the example data.
2. Add the element and its form to `ELEMENT_FORMS`.
3. Put `{@attach telemetry('id', place)}` and `<svelte:boundary onerror={() => renderError('id')}>` on the root.
4. Name each control.
5. Put each new component in `PUBLIC_COMPONENTS` or `ADMIN_COMPONENTS`.
6. Give the element the attribute `demo` with example data.
7. Run the generator and the gate.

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
