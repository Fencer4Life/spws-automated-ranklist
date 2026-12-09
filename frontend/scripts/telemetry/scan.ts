// The scanner of the telemetry names: it reads each Svelte component with the
// parser of the Svelte compiler and lists each control, each area, each name and
// each window. The names generator (names.ts) and the gate (TMGATE.01–09) use it.
// It is outside src/, so it never goes into the public bundle (guard G5).
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 3;
// the design: doc/plans/telemetry-names-proposal-2026-12-08.html rev 3 (signed).
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { parse } from 'svelte/compiler'

export const NAME_PATTERN = /^[a-z][a-z0-9-]{0,39}$/

/** Where the name of a control comes from (rule R5 and decision 2 of the design). */
export type NameSource =
  | 'text' // data-tm="fixed text"
  | 'kind' // data-tm={x.kind}: each `kind: '...'` of the file is a fixed name
  | 'prop' // data-tm={tm}: each place that uses the component gives tm="..."
  | 'other' // any other expression: TMGATE.05 fails
  | 'none'

/** One control: an element that a visitor can click, choose or type into. Or one area. */
export interface Control {
  file: string
  line: number
  tag: string
  /** click and value are controls; an area is a part with no action (decision C1 A). */
  kind: 'click' | 'value' | 'area'
  source: NameSource
  /** The data-tm text when the source is text. */
  name?: string
  /** The reason of data-tm-skip. */
  skip?: string
  inEach: boolean
  hint: string
}

export interface FileScan {
  file: string
  controls: Control[]
  /** Each `kind: '...'` literal of the script, for the source kind. */
  kinds: string[]
  /** Each component that this file uses with a fixed tm="...": component file name and name. */
  gives: { component: string; name: string; line: number }[]
  /** A component that this file uses with a tm that is not fixed text. */
  givesDynamic: { component: string; line: number }[]
  /** The file has {@attach telemetry(...)}. */
  attaches: boolean
  /** The file has <svelte:boundary>. */
  boundary: boolean
  /** The tag of the custom element, if the file is one. */
  element?: string
  /** Each window: an element with role dialog or alertdialog (rule R9). */
  windows: { line: number; attaches: boolean; skip?: string }[]
  /** Each component that the file uses, by its name: `RegistrationForm`. */
  uses: string[]
}

type Node = {
  type: string
  name?: string
  start: number
  end: number
  attributes?: Attr[]
  [key: string]: unknown
}
type Attr = { type: string; name: string; value: true | Node | Node[]; start: number; end: number }

const CLICK_TAGS = new Set(['button', 'summary'])
const VALUE_TAGS = new Set(['select', 'textarea'])
const ROLES = new Set(['button', 'tab', 'option', 'checkbox', 'switch', 'link', 'menuitem', 'slider', 'radio', 'combobox'])
const EVENTS = ['onclick', 'onkeydown', 'onchange', 'oninput', 'onpointerdown']
const CLICK_INPUT_TYPES = new Set(['button', 'submit', 'reset', 'image'])
const CHILDREN = ['fragment', 'body', 'fallback', 'pending', 'then', 'catch', 'consequent', 'alternate', 'failed'] as const

function attr(node: Node, name: string): Attr | undefined {
  return node.attributes?.find((a) => a.type === 'Attribute' && a.name === name)
}

/** The fixed text of an attribute; null when the value has an expression; undefined when absent. */
function fixed(a: Attr | undefined): string | null | undefined {
  if (!a) return undefined
  if (a.value === true) return ''
  const parts = Array.isArray(a.value) ? a.value : [a.value]
  if (parts.every((p) => p.type === 'Text')) return parts.map((p) => String(p.data ?? '')).join('')
  return null
}

function lineOf(source: string, pos: number): number {
  let n = 1
  for (let i = 0; i < pos; i++) if (source.charCodeAt(i) === 10) n++
  return n
}

function controlKind(node: Node): false | 'click' | 'value' {
  const tag = node.name ?? ''
  const role = fixed(attr(node, 'role'))
  if (role === 'presentation' || role === 'dialog' || role === 'none') return false
  if (VALUE_TAGS.has(tag)) return 'value'
  if (tag === 'input') {
    const type = fixed(attr(node, 'type')) ?? 'text'
    if (type === 'hidden') return false
    return CLICK_INPUT_TYPES.has(type) ? 'click' : 'value'
  }
  if (CLICK_TAGS.has(tag)) return 'click'
  if (tag === 'a' && (attr(node, 'href') || attr(node, 'onclick'))) return 'click'
  if (role && ROLES.has(role)) return 'click'
  if (EVENTS.some((e) => attr(node, e))) return 'click'
  return false
}

function nameSource(tm: Attr | undefined, source: string): { source: NameSource; name?: string } {
  const text = fixed(tm)
  if (text === undefined) return { source: 'none' }
  if (text !== null) return { source: 'text', name: text }
  const expr = source.slice(tm!.start, tm!.end).replace(/^data-tm=\{\s*|\s*\}$/g, '')
  if (/^[A-Za-z_$][\w$]*\.kind$/.test(expr)) return { source: 'kind' }
  if (expr === 'tm') return { source: 'prop' }
  return { source: 'other' }
}

/** The controls, the areas and the telemetry facts of one component. */
export function scanSource(source: string, file: string): FileScan {
  const ast = parse(source, { modern: true }) as unknown as { fragment: { nodes: Node[] }; options?: { customElement?: { tag?: string } } }
  const scan: FileScan = {
    file,
    controls: [],
    kinds: [...source.matchAll(/\bkind:\s*'([^']*)'/g)].map((m) => m[1]),
    gives: [],
    givesDynamic: [],
    attaches: /\{@attach\s+telemetry\(/.test(source),
    boundary: /<svelte:boundary\b/.test(source),
    element: /customElement=\{\{\s*tag:\s*'([a-z-]+)'/.exec(source)?.[1],
    windows: [],
    uses: [],
  }

  const walk = (nodes: Node[] | undefined, inEach: boolean) => {
    for (const node of nodes ?? []) {
      if (node.type === 'RegularElement') {
        const role = fixed(attr(node, 'role'))
        if (role === 'dialog' || role === 'alertdialog') {
          scan.windows.push({
            line: lineOf(source, node.start),
            attaches: (node.attributes ?? []).some((a) => a.type === 'AttachTag' && /\btelemetry\(/.test(source.slice(a.start, a.end))),
            skip: fixed(attr(node, 'data-tm-skip')) ?? undefined,
          })
        }
        const tm = attr(node, 'data-tm')
        const area = fixed(attr(node, 'data-tm-kind')) === 'area'
        const kind = area ? 'area' : controlKind(node)
        if (kind) {
          const text = source.slice(node.start, node.end).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60)
          scan.controls.push({
            file,
            line: lineOf(source, node.start),
            tag: node.name ?? '',
            kind,
            ...nameSource(tm, source),
            skip: fixed(attr(node, 'data-tm-skip')) ?? undefined,
            inEach,
            hint: text,
          })
        }
      } else if (node.type === 'Component') {
        if (node.name && !scan.uses.includes(node.name)) scan.uses.push(node.name)
        const tm = attr(node, 'tm')
        if (tm) {
          const text = fixed(tm)
          if (text) scan.gives.push({ component: `${node.name}.svelte`, name: text, line: lineOf(source, node.start) })
          else scan.givesDynamic.push({ component: `${node.name}.svelte`, line: lineOf(source, node.start) })
        }
      }
      const each = inEach || node.type === 'EachBlock'
      for (const key of CHILDREN) {
        const child = node[key] as { nodes?: Node[] } | undefined
        if (child && Array.isArray(child.nodes)) walk(child.nodes, each)
      }
    }
  }
  walk(ast.fragment.nodes, false)
  return scan
}

/** Each Svelte component under src, by its path from src. */
export function scanProject(src: string): Map<string, FileScan> {
  const out = new Map<string, FileScan>()
  const walk = (dir: string) => {
    for (const f of readdirSync(dir).sort()) {
      const p = join(dir, f)
      if (statSync(p).isDirectory()) walk(p)
      else if (f.endsWith('.svelte')) out.set(relative(src, p), scanSource(readFileSync(p, 'utf8'), relative(src, p)))
    }
  }
  walk(src)
  return out
}

/** Each telemetry name of one component, and each place that has it. */
export function namesOfFile(file: string, project: Map<string, FileScan>): Map<string, string[]> {
  const names = new Map<string, string[]>()
  const add = (name: string, where: string) => names.set(name, [...(names.get(name) ?? []), where])
  const scan = project.get(file)
  if (!scan) return names
  const base = file.split('/').pop() as string
  for (const c of scan.controls) {
    if (c.skip !== undefined) continue
    const where = `${file}:${c.line}`
    if (c.source === 'text' && c.name) add(c.name, where)
    if (c.source === 'kind') for (const k of scan.kinds) add(k, where)
    if (c.source === 'prop') {
      for (const user of project.values()) for (const g of user.gives) if (g.component === base) add(g.name, `${user.file}:${g.line}`)
    }
  }
  return names
}

/** Each telemetry name of a form: the names of its components and its extra names. */
export function namesOfForm(
  form: { components: string[]; exclude?: string[]; extra?: string[]; root: string },
  project: Map<string, FileScan>,
): Map<string, string[]> {
  const names = new Map<string, string[]>()
  for (const file of form.components) {
    for (const [name, where] of namesOfFile(file, project)) {
      if (form.exclude?.includes(name)) continue
      names.set(name, [...(names.get(name) ?? []), ...where])
    }
  }
  for (const name of form.extra ?? []) names.set(name, [...(names.get(name) ?? []), form.root])
  return new Map([...names].sort(([a], [b]) => a.localeCompare(b)))
}
