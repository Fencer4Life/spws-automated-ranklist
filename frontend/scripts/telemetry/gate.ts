// The gate of the nine rules R1–R9 of ADR-126, as plain functions. Each function
// gives the list of the problems that it finds; an empty list means the rule holds.
// tests/telemetry.gate.test.ts runs them on the real code (TMGATE.01–09) and on
// changed copies (the mutation tests). The names generator uses checkGone.
// Rule R9 and the opener: plan doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html,
// signed 9 Dec 2026.
import { NAME_PATTERN, namesOfForm } from './scan.ts'
import type { FileScan } from './scan.ts'

export interface Registry {
  FORMS: {
    id: string
    label: [string, string]
    kind: string
    root: string
    components: string[]
    exclude?: string[]
    extra?: string[]
    places: string[]
    example: string
    renames?: Record<string, string>
    retired?: string[]
    opener?: { form: string; name: string }
  }[]
  PUBLIC_COMPONENTS: string[]
  ADMIN_COMPONENTS: string[]
  ELEMENT_FORMS: Record<string, string[]>
  WINDOW_FORMS: Record<string, string>
}

type Project = Map<string, FileScan>

/** R1: each custom element has a registry entry, and each form has an element. */
export function checkRegistry(project: Project, reg: Registry): string[] {
  const out: string[] = []
  const ids = new Set(reg.FORMS.map((f) => f.id))
  if (ids.size !== reg.FORMS.length) out.push('two forms have the same id')
  for (const scan of project.values()) {
    if (scan.element && !reg.ELEMENT_FORMS[scan.element]) out.push(`${scan.file}: the element <${scan.element}> has no form in ELEMENT_FORMS`)
  }
  const shown = new Set(Object.values(reg.ELEMENT_FORMS).flat())
  for (const id of shown) if (!ids.has(id)) out.push(`ELEMENT_FORMS names the form ${id}, which is not in FORMS`)
  for (const f of reg.FORMS) {
    if (!shown.has(f.id)) out.push(`the form ${f.id} is in no element of ELEMENT_FORMS`)
    if (!NAME_PATTERN.test(f.id)) out.push(`the form id ${f.id} is not a valid name`)
    if (f.label.length !== 2 || !f.label.every(Boolean)) out.push(`the form ${f.id} needs a tab label of two lines`)
    if (f.kind !== 'form' && f.kind !== 'informational') out.push(`the form ${f.id} has the kind ${f.kind}`)
    if (!f.places.length || !f.places.every((p) => NAME_PATTERN.test(p))) out.push(`the form ${f.id} needs valid places`)
    for (const c of f.components) if (!project.has(c)) out.push(`the form ${f.id} lists ${c}, which does not exist`)
    if (f.opener) {
      // The opener is a real control of a real form: the dashboard clicks it to open the window.
      const from = reg.FORMS.find((x) => x.id === f.opener!.form)
      if (!from) out.push(`the opener form ${f.opener.form} of the form ${f.id} is not in FORMS`)
      else if (!namesOfForm(from, project).has(f.opener.name)) {
        out.push(`the opener ${f.opener.name} of the form ${f.id} is not a control of the form ${f.opener.form}`)
      }
    }
  }
  return out
}

/**
 * R9: each window of a public component (role dialog or alertdialog) is the root
 * of a form, a frame around a form that WINDOW_FORMS records, or for the admin only.
 */
export function checkWindows(project: Project, reg: Registry): string[] {
  const out: string[] = []
  for (const file of reg.PUBLIC_COMPONENTS) {
    const scan = project.get(file)
    if (!scan) continue
    const framed = reg.WINDOW_FORMS[file]
    for (const w of scan.windows) {
      if (w.attaches || w.skip?.trim() || framed) continue
      out.push(`${file}:${w.line}: the window is not the root of a form (rule R9)`)
    }
  }
  for (const [file, id] of Object.entries(reg.WINDOW_FORMS)) {
    const form = reg.FORMS.find((f) => f.id === id)
    const scan = project.get(file)
    if (!form) {
      out.push(`${file}: the window frame names the form ${id}, which is not in FORMS`)
      continue
    }
    const root = (form.root.split('/').pop() ?? '').replace(/\.svelte$/, '')
    if (!scan?.windows.length) out.push(`${file}: the window frame has no window`)
    if (!scan?.uses.includes(root)) out.push(`${file}: the window frame names the form ${id}, but the file does not hold ${root}`)
  }
  return out
}

/** R2: the root of a Svelte form has the attachment and an error boundary; a plain page has the page script. */
export function checkRoots(project: Project, reg: Registry, readPage: (name: string) => string | null): string[] {
  const out: string[] = []
  for (const f of reg.FORMS) {
    if (f.root.endsWith('.svelte')) {
      const scan = project.get(f.root)
      if (!scan?.attaches) out.push(`${f.root}: the root of the form ${f.id} has no {@attach telemetry(...)}`)
      if (!scan?.boundary) out.push(`${f.root}: the root of the form ${f.id} has no <svelte:boundary>`)
    } else {
      const page = readPage(f.root)
      if (page === null) out.push(`${f.root}: the page of the form ${f.id} does not exist`)
      else if (!page.includes(`data-tm-form="${f.id}"`)) out.push(`${f.root}: the page has no telemetry page script for the form ${f.id}`)
    }
  }
  return out
}

/** R3: each control of a public component has a name, or data-tm-skip with a reason. */
export function checkControls(project: Project, reg: Registry): string[] {
  const out: string[] = []
  for (const file of reg.PUBLIC_COMPONENTS) {
    for (const c of project.get(file)?.controls ?? []) {
      if (c.skip !== undefined) {
        if (!c.skip.trim()) out.push(`${file}:${c.line}: data-tm-skip needs a reason`)
        continue
      }
      if (c.source === 'none') out.push(`${file}:${c.line}: the <${c.tag}> has no data-tm and no data-tm-skip`)
    }
  }
  return out
}

/** R4: a name has lower-case letters, digits and hyphens, and a maximum of 40 characters. */
export function checkNames(project: Project, reg: Registry): string[] {
  const out: string[] = []
  for (const f of reg.FORMS) {
    for (const [name, where] of namesOfForm(f, project)) {
      if (!NAME_PATTERN.test(name)) out.push(`${where[0]}: "${name}" is not a valid telemetry name (form ${f.id})`)
    }
  }
  return out
}

/** R5: a name is fixed text. The two other forms are a fixed kind and a fixed tm of each caller. */
export function checkFixed(project: Project): string[] {
  const out: string[] = []
  for (const scan of project.values()) {
    const base = scan.file.split('/').pop() as string
    for (const c of scan.controls) {
      const at = `${scan.file}:${c.line}`
      if (c.source === 'other') out.push(`${at}: data-tm is an expression; a name is fixed text`)
      if (c.source === 'kind' && !scan.kinds.length) out.push(`${at}: data-tm={x.kind}, but the file has no fixed kind`)
      if (c.source === 'prop' && ![...project.values()].some((u) => u.gives.some((g) => g.component === base))) {
        out.push(`${at}: data-tm={tm}, but no place gives a fixed tm="..." to ${base}`)
      }
    }
    for (const g of scan.givesDynamic) out.push(`${scan.file}:${g.line}: the tm of <${g.component.replace('.svelte', '')}> is not fixed text`)
  }
  return out
}

/** R6: a name that is gone from the code has a record: a rename, or a retired name. */
export function checkGone(previous: Record<string, string[]>, current: Record<string, string[]>, reg: Registry): string[] {
  const out: string[] = []
  for (const f of reg.FORMS) {
    const now = new Set(current[f.id] ?? [])
    for (const name of previous[f.id] ?? []) {
      if (now.has(name)) continue
      const renamed = f.renames?.[name]
      if (renamed && now.has(renamed)) continue
      if (f.retired?.includes(name)) continue
      out.push(`the form ${f.id}: the name "${name}" is gone from the code and has no record in renames or retired`)
    }
  }
  return out
}

/** R7: each component is in one of the two lists, and an admin component has no telemetry. */
export function checkLists(project: Project, reg: Registry): string[] {
  const out: string[] = []
  const pub = new Set(reg.PUBLIC_COMPONENTS)
  const adm = new Set(reg.ADMIN_COMPONENTS)
  for (const file of project.keys()) {
    if (pub.has(file) === adm.has(file)) out.push(`${file}: the component must be in one list, public or admin`)
  }
  for (const file of [...pub, ...adm]) if (!project.has(file)) out.push(`${file}: the list names a component that does not exist`)
  for (const file of adm) {
    const scan = project.get(file)
    if (scan?.attaches) out.push(`${file}: an admin component has no attachment`)
    if (scan?.controls.some((c) => c.source !== 'none')) out.push(`${file}: an admin component has no data-tm`)
  }
  return out
}

/** R8: each form has example data for the heat map. */
export function checkExamples(project: Project, reg: Registry, readPage: (name: string) => string | null, readElement: (file: string) => string): string[] {
  const out: string[] = []
  for (const f of reg.FORMS) {
    if (f.example === 'page') {
      if (readPage(f.root) === null) out.push(`the form ${f.id}: the example page ${f.root} does not exist`)
    } else if (f.example === 'demo') {
      const tags = Object.entries(reg.ELEMENT_FORMS).filter(([, forms]) => forms.includes(f.id)).map(([tag]) => tag)
      const files = [...project.values()].filter((s) => s.element && tags.includes(s.element))
      if (!files.some((s) => /\bdemo\b/.test(readElement(s.file)))) out.push(`the form ${f.id}: no element of it has the attribute demo`)
    } else out.push(`the form ${f.id} has no example data`)
  }
  return out
}

/** The names of each form, as the generated list holds them. */
export function currentNames(project: Project, reg: Registry): Record<string, string[]> {
  return Object.fromEntries(reg.FORMS.map((f) => [f.id, [...namesOfForm(f, project).keys()]]))
}
