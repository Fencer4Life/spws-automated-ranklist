---
name: ui-telemetry
description: "MANDATORY before any change of a public UI form in this repo (SPWS Automated Ranklist System): a new control, a moved or removed control, a redesign, a new form, a new window or modal, a new custom element, a change of the two plain pages (points calculator, points table). Each control of a public form has a data-tm telemetry name (ADR-126), each public window is a form of its own (rule R9), and the gate TMGATE fails without it. Gives the rules of a name, the three cases (new control, redesign, new form), the 'Guide: adding a new UI form with built-in telemetry' with its test 'Is it a form?', the generator, the pixel comparison and the LOCAL proof. Triggers on: add a button, add a field, new filter, redesign the form, new form, new modal, new window, role=dialog, new tab, data-tm, telemetry name, TMGATE fails, TMGATE.09, names.generated.ts is not current, 'the name is gone from the code', Form registry, opener, heat map, Health dashboard tab, before and after sheet, zero different pixels."
---

# UI telemetry — a name for each control of a public form

The user gave two rules on 8 Dec 2026. There must be no confusion in the future on how to build or redesign a UI form. A new form needs a dedicated tab.

The full procedure is `doc/claude/ui-telemetry.md`. Read it. This skill is the short form.

## What you must know before you touch a form

- The Telemetry module is `frontend/src/lib/telemetry/`. The Form registry is `registry.ts`.
- The identity of a control is the pair of its form and its name. The form comes from the attachment on the root of the form. The name comes from `data-tm` on the control.
- A name is fixed text. It never holds data.
- The dashboard draws the tab of a form from the registry and the names. You write no dashboard code for a new control or a new form.

## The three cases

| Case | Steps |
| --- | --- |
| A new control | Add `data-tm="name"`. Run `node scripts/telemetry/names.ts` in `frontend/`. |
| A redesign | Keep each name. Record a changed name in `renames` and a removed name in `retired` of the form. Run the generator. |
| A new form | Follow "Guide: adding a new UI form with built-in telemetry" in `doc/claude/ui-telemetry.md`. Start with its test "Is it a form?". |

## Is it a form? Do this test first

- A custom element or a plain page: a form.
- A window (`role="dialog"` or `role="alertdialog"`) that a visitor can open: a form (rule R9, gate TMGATE.09). It gets an `opener` in the Form registry, and its tab stands after the tab of its opener form.
- Its own data read, or its own steps: a form.
- A thing that a visitor reads or works in as one unit: ask the user. Never decide "a part of a form" alone.

The error that caused this test: on 8 Dec 2026 the drilldown modal became three names of the ranklist. It had no form, no views and no tab. The user, 9 Dec 2026: "this is 50% of the ranking data display. how did we missed it?"

## The rules of a name

1. It says what the control does: `filter-weapon`, not `second-select`.
2. It does not repeat its form: `close`, not `rules-close`.
3. A part inside a form is the first word: `drilldown-close`.
4. The same function has the same name in each form: `lang-toggle`.
5. All rows of a list have one name.
6. A control that only an admin sees gets `data-tm-skip="admin"`.
7. A part with no action gets `data-tm-kind="area"`.

## Before the commit

1. Show the user the list of the new and changed names. The user signs them in chat.
2. Run `npx vitest run tests/telemetry.gate.test.ts`. Each rule R1 to R9 must pass.
3. Compare the pixels: `node scripts/telemetry/pixels.mjs shoot` before and after, then `compare`. The result must be zero different pixels, or only the pixels that the user asked for.
4. Show the user the before and after sheet before a push.
5. After a change of the module itself, run `node scripts/telemetry/local-proof.mjs` against LOCAL. A unit test in jsdom does not show the order in which a real page starts.

## What goes wrong

- **The generator says a name is gone.** That is rule R6. Do not delete the generated file. Record the name in `renames` or `retired`.
- **TMGATE.05 fails.** A name comes from an expression. Use fixed text, a fixed `kind` in the file, or a fixed `tm` at each caller.
- **TMGATE.09 fails.** A public window is not a form. Make it the root of a form with an `opener` (the guide). If it only holds a form, record it in `WINDOW_FORMS`. If only an admin sees it, give it `data-tm-skip="admin"`. Ask the user before you call it a part of another form.
- **Two forms list one shared component, and each gets the names of the other.** A component with `tm` from its caller (`OdsButton`) gives each caller's name to each form that lists it. Use `exclude` in each form.
- **A test of the published pages fails.** The page script is a generated block between the markers `SPWS-TELEMETRY` in the source in `doc/tools/`. Run `node scripts/build-scoring-pages.mjs`. Do not edit the block.
