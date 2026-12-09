// The heat map of a form tab (decision M1 A): the real form with its example
// data, with a coloured box on each UI element. ADR-126, plan rev 4, release 5.
// Tests: HFORM.11–15.
//
// The frame has the origin of the dashboard (`srcdoc`), so the dashboard reads
// the place of each element itself. The frame of a Svelte form holds the custom
// element with the attribute `demo` and the published bundle main.ce.js: with
// `demo`, an element starts no database client, so it sends no count. The frame
// of a plain page holds the page, read from the site, with the attribute
// data-tm-off: the page script gives its names and sends no count (TM.44d).
//
// A form whose example data does not show its controls gets a sketch: one box
// for each UI element (issue I3 of the plan). Release 0 proved the frame on the
// ranklist; the probe of release 5 found the calendar and the two plain pages.

import type { ElementRow } from './forms'
import { FORMS } from '../telemetry/registry'

export type PlaceKind = 'button' | 'select' | 'input' | 'link' | 'area' | 'other'

/** One UI element on the picture, in the pixels of the frame. */
export interface Place {
  name: string
  x: number
  y: number
  w: number
  h: number
  kind: PlaceKind
}

/** A phone is a form that is less than 768 pixels wide (decision M2 A). */
export const PHONE_WIDTH = 375
export const DESKTOP_WIDTH = 1024
/**
 * The height of the frame. It stays the same from the start: a frame that gets a
 * new height lays out its page again, and the places move. The picture shows the
 * part of the frame down to the end of the form.
 */
export const FRAME_HEIGHT = 2000

/**
 * An element that the visitor sees: not hidden, not transparent, here or in a
 * parent. A browser with no checkVisibility (jsdom) sees each element.
 */
function visible(el: Element): boolean {
  const check = (el as Element & { checkVisibility?: (o: object) => boolean }).checkVisibility
  return typeof check !== 'function' || check.call(el, { opacityProperty: true, visibilityProperty: true })
}

function kindOf(el: Element): PlaceKind {
  if ((el as HTMLElement).dataset?.tmKind === 'area') return 'area'
  const tag = el.tagName.toLowerCase()
  if (tag === 'button' || tag === 'summary') return 'button'
  if (tag === 'select') return 'select'
  if (tag === 'input' || tag === 'textarea') return 'input'
  if (tag === 'a') return 'link'
  return 'other'
}

/** Each element of the document and of each open shadow root, in the sequence of the page. */
function* everyElement(root: Document | ShadowRoot | Element): Generator<Element> {
  for (const el of root.querySelectorAll('*')) {
    yield el
    if (el.shadowRoot) yield* everyElement(el.shadowRoot)
  }
}

/** The roots of one form: each element that the Telemetry module marked with data-tm-form. */
function scopeRoots(doc: Document, scope: string): Element[] {
  return [...everyElement(doc)].filter((el) => el.getAttribute('data-tm-form') === scope)
}

/**
 * Each element with a data-tm name, in the document and in each open shadow
 * root, in the sequence of the page. An element with no size, out of the width
 * of the frame (a closed menu), or not visible, is not on the picture. With a
 * scope, only the elements inside the root of that form: the window of a tab
 * (rule R9), and not the page behind it.
 */
export function measure(doc: Document, width: number, scope?: string): Place[] {
  const out: Place[] = []
  const sx = doc.defaultView?.scrollX ?? 0
  const sy = doc.defaultView?.scrollY ?? 0
  const roots = scope ? scopeRoots(doc, scope) : [doc]
  for (const root of roots) {
    for (const el of everyElement(root)) {
      const name = (el as HTMLElement).dataset?.tm
      if (!name) continue
      const r = el.getBoundingClientRect()
      if (r.width >= 2 && r.height >= 2 && r.right > 0 && r.left < width && visible(el)) {
        out.push({ name, x: r.left + sx, y: r.top + sy, w: r.width, h: r.height, kind: kindOf(el) })
      }
    }
  }
  return out
}

/** The first element with this data-tm name, in the document and in each open shadow root. */
export function findNamed(doc: Document, name: string): HTMLElement | null {
  for (const el of everyElement(doc)) if ((el as HTMLElement).dataset?.tm === name) return el as HTMLElement
  return null
}

/**
 * The lowest edge of the roots of one form, in the pixels of the frame. A window
 * stands in a layer with position fixed, so contentBottom does not see it.
 */
export function scopeBottom(doc: Document, scope: string): number {
  const sy = doc.defaultView?.scrollY ?? 0
  let bottom = 0
  for (const el of scopeRoots(doc, scope)) bottom = Math.max(bottom, el.getBoundingClientRect().bottom + sy)
  return Math.ceil(bottom)
}

/**
 * The height of the form in the frame: the lowest edge of an element with a
 * size. The height of the document is no help: it is at least the height of
 * the frame. An element with position fixed (a floating button) stands at the
 * bottom of the frame, not of the form, so it and its children do not count.
 */
export function contentBottom(doc: Document): number {
  const view = doc.defaultView
  const sy = view?.scrollY ?? 0
  let bottom = 0
  const walk = (parent: Element | ShadowRoot) => {
    for (const el of parent.children) {
      if (view?.getComputedStyle(el).position === 'fixed') continue
      const r = el.getBoundingClientRect()
      if (r.width > 0 && r.height > 0 && r.bottom + sy > bottom && visible(el)) bottom = r.bottom + sy
      if (el.shadowRoot) walk(el.shadowRoot)
      walk(el)
    }
  }
  if (doc.body) walk(doc.body)
  return Math.ceil(bottom)
}

export type Frame =
  | { kind: 'element'; tag: string; open?: string; scope?: string }
  | { kind: 'page'; file: string; open?: string; scope?: string }

/** The forms whose example data shows the controls (the probe of release 5). Each other form gets the sketch. */
export const FRAMES: Record<string, Frame> = {
  ranklist: { kind: 'element', tag: 'spws-ranklist' },
  calendar: { kind: 'element', tag: 'spws-calendar' },
  calculator: { kind: 'page', file: 'kalkulator-punktow.html' },
  table: { kind: 'page', file: 'tabela-punktacji.html' },
}

/**
 * The frame of a tab. A window of the Form registry (a form with an opener, rule
 * R9) takes the frame of its opener form; the heat map clicks the opener and then
 * reads only the places inside the root of the window. Null: the tab shows the sketch.
 */
export function frameOf(form: string): Frame | null {
  if (FRAMES[form]) return FRAMES[form]
  const opener = FORMS.find((f) => f.id === form)?.opener
  const base = opener ? FRAMES[opener.form] : undefined
  return opener && base ? { ...base, open: opener.name, scope: form } : null
}

/** The folder of the published files: the asset base of the WordPress pages, or the folder of this page. */
export function frameBase(assetBase: string, baseURI: string): string {
  if (assetBase) return assetBase.replace(/\/*$/, '/')
  return new URL('.', baseURI).href
}

const escapeAttr = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')

/** The frame of a Svelte form: its custom element with the attribute demo, and the published bundle. */
export function elementDoc(tag: string, base: string): string {
  const b = escapeAttr(base)
  return (
    '<!doctype html><html lang="pl"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    `<base href="${b}"><style>html,body{margin:0;background:#fff}</style></head><body>` +
    `<${tag} demo asset-base="${b}"></${tag}>` +
    `<script type="module" src="${b}assets/main.ce.js"></script>` +
    '</body></html>'
  )
}

/**
 * The frame of a plain page: the page from the site, with a base for its files
 * and with data-tm-off. The page keeps its database address, for the data of
 * the season. The page script gives each element its name and sends no count
 * (lib/telemetry/page.ts, TM.44d).
 */
export function pageDoc(html: string, base: string): string {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  doc.documentElement.setAttribute('data-tm-off', '')
  const tag = doc.createElement('base')
  tag.setAttribute('href', base)
  doc.head.prepend(tag)
  return `<!doctype html>${doc.documentElement.outerHTML}`
}

/** The sketch: one box for each UI element, one column on a phone, three columns on a desktop. */
export function sketchPlaces(names: string[], width: number): Place[] {
  const cols = width < 768 ? 1 : 3
  const gap = 8
  const w = (width - gap * (cols + 1)) / cols
  return names.map((name, i) => ({
    name,
    x: gap + (i % cols) * (w + gap),
    y: gap + Math.floor(i / cols) * 46,
    w,
    h: 38,
    kind: 'other',
  }))
}

// The two ramps of the mock: blue for the uses, orange for the signals of confusion.
export const RAMP_USE = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']
export const RAMP_CONF = ['#fde3d3', '#f9c4a5', '#f6a273', '#f47230', '#c9520f', '#8f3806', '#5f2504']

export type Metric = 'use' | 'conf'

export interface Box extends Place {
  /** The uses or the signals of confusion for each 100 views. */
  value: number
  /** 0 to 6 on the ramp; -1 for zero. */
  step: number
  fill: string
  /** The colour of the text on the box. */
  ink: string
}

/** The colour of each box: the value against the largest value of the form, in seven steps. */
export function heatBoxes(places: Place[], rows: ElementRow[], metric: Metric): Box[] {
  const value = (r: ElementRow) => (metric === 'use' ? r.per100 : r.conf100)
  const byName = new Map(rows.map((r) => [r.name, value(r)]))
  const max = Math.max(1, ...rows.map(value))
  const ramp = metric === 'use' ? RAMP_USE : RAMP_CONF
  return places.map((p) => {
    const v = byName.get(p.name) ?? 0
    const step = v <= 0 ? -1 : Math.min(6, Math.floor((v / max) * 6.999))
    return { ...p, value: v, step, fill: step < 0 ? '#fff' : ramp[step], ink: step >= 3 ? '#fff' : '#191919' }
  })
}
