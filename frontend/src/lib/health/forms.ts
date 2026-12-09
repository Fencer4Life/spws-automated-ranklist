// The numbers of a form tab of the Health dashboard: the tiles, the table of UI
// elements, the places, the steps of the registration and the sentences of the
// heat map. They are the functions `drawForm`, `elStats` and `flag` of the
// accepted mock (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5),
// with the rows of fn_telemetry_report in place of the formula of the mock.
// ADR-126, plan rev 4, release 5. Plain code with no DOM. Tests: HFORM.01–10.
//
// A count of a UI element has a day and no hour (decision R0 A). Thus the table
// and the heat map ignore the filter Hours, and the views that a rate divides by
// ignore it too: each rate compares numbers of the same days.

import { FORMS } from '../telemetry/registry'
import { TELEMETRY_NAMES } from '../telemetry/names.generated'
import { flag, type ElementStats, type Flag } from './flags'
import { dayOk, delta, hourOk, type DeviceFilter, type Filters, type Report } from './slice'
import { RENDER_ERROR } from './signals'

type Slice = Pick<Filters, 'days' | 'hours' | 'device' | 'place'>

/** The steps of a form: the names that a form counts with no control (registration only). */
export function stepNames(form: string): string[] {
  const entry = FORMS.find((f) => f.id === form)
  return entry && entry.kind === 'form' ? (entry.extra ?? []) : []
}

/** The UI elements of a form in the code: the generated names, without the steps. */
export function elementNames(form: string): string[] {
  const steps = new Set(stepNames(form))
  return Object.keys(TELEMETRY_NAMES[form] ?? {}).filter((n) => !steps.has(n)).sort()
}

/**
 * The views of one form in the days. `hours: false` ignores the filter Hours,
 * for a rate of the counts of UI elements, which have no hour.
 */
export function formViews(
  report: Report,
  form: string,
  days: string[],
  f: Slice,
  opts: { hours?: boolean; device?: DeviceFilter; place?: string; field?: 'views' | 'noaction' } = {},
): number {
  const inDays = new Set(days)
  const device = opts.device ?? f.device
  const place = opts.place ?? f.place
  const field = opts.field ?? 'views'
  let sum = 0
  for (const v of report.views) {
    if (v.form !== form || !inDays.has(v.day) || !dayOk(v.day, f.days)) continue
    if (opts.hours !== false && !hourOk(v.hour, f.hours)) continue
    if (device !== 'all' && v.device !== device) continue
    if (place !== 'all' && v.place !== place) continue
    sum += v[field]
  }
  return sum
}

/** The sum of the counts of one form that `keep` accepts, in the days, with the filters Days, Device and Opened from. */
function countSum(
  report: Report,
  form: string,
  days: string[],
  f: Slice,
  keep: (name: string, action: string) => boolean,
  opts: { device?: DeviceFilter; place?: string } = {},
): number {
  const inDays = new Set(days)
  const device = opts.device ?? f.device
  const place = opts.place ?? f.place
  let sum = 0
  for (const c of report.counts) {
    if (c.form !== form || !inDays.has(c.day) || !dayOk(c.day, f.days)) continue
    if (device !== 'all' && c.device !== device) continue
    if (place !== 'all' && c.place !== place) continue
    if (keep(c.name, c.action)) sum += c.count
  }
  return sum
}

/** An action on a UI element: not a step, not a request, not an error. */
const ELEMENT_ACTIONS = new Set(['use', 'rage', 'dead', 'invalid'])

export interface ElementRow extends ElementStats {
  name: string
  rage: number
  invalid: number
  /** The uses of the period before, with the same filters. */
  prev: number
  /** The change of the uses against the period before, in percent; null with less than one use before. */
  change: number | null
  flag: Flag | null
}

// Multiply first: (28 / 100) * 100 is 28.000000000000004, (28 * 100) / 100 is 28.
const per100 = (n: number, views: number) => (views ? (n * 100) / views : 0)

/**
 * One row for each UI element: each name of the code, and each name that has a
 * count in the period (a removed control keeps its history, rule R6). The rows
 * go from the most used down.
 */
export function elementRows(report: Report, form: string, names: string[], days: string[], before: string[], f: Slice): ElementRow[] {
  const steps = new Set(stepNames(form))
  const counted = new Set<string>()
  const inDays = new Set(days)
  for (const c of report.counts) if (c.form === form && inDays.has(c.day) && ELEMENT_ACTIONS.has(c.action) && !steps.has(c.name)) counted.add(c.name)
  const all = [...new Set([...names, ...counted])].filter((n) => !steps.has(n))

  const views = formViews(report, form, days, f, { hours: false })
  const phoneViews = formViews(report, form, days, f, { hours: false, device: 'phone' })
  const deskViews = formViews(report, form, days, f, { hours: false, device: 'desktop' })
  const sum = (name: string, action: string, list = days, device?: DeviceFilter) =>
    countSum(report, form, list, f, (n, a) => n === name && a === action, { device })

  const rows = all.map((name): ElementRow => {
    const uses = sum(name, 'use')
    const rage = sum(name, 'rage')
    const dead = sum(name, 'dead')
    const invalid = sum(name, 'invalid')
    const prev = sum(name, 'use', before)
    const stats: ElementStats = {
      uses,
      dead,
      per100: per100(uses, views),
      ph100: per100(sum(name, 'use', days, 'phone'), phoneViews),
      de100: per100(sum(name, 'use', days, 'desktop'), deskViews),
      conf100: per100(rage + dead + invalid, views),
    }
    return { name, ...stats, rage, invalid, prev, change: prev >= 1 ? Math.round(((uses - prev) / prev) * 100) : null, flag: flag(stats) }
  })
  return rows.sort((a, b) => b.per100 - a.per100 || b.conf100 - a.conf100 || a.name.localeCompare(b.name))
}

export interface FormTiles {
  views: number
  before: number
  change: { pct: number; up: boolean } | null
  /** The uses of all UI elements for each view; null with no view. */
  actions: number | null
  /** The views with no action, in percent; null with no view. */
  noaction: number | null
  /** The phone share of the views of all devices, in percent; null with no view. */
  phone: number | null
  /** The request errors of this form, in percent of its requests; null with no request. */
  requestErrors: number | null
  renderErrors: number
}

export function formTiles(report: Report, form: string, days: string[], before: string[], f: Slice): FormTiles {
  const steps = new Set(stepNames(form))
  const views = formViews(report, form, days, f)
  const prev = formViews(report, form, before, f)
  const allDevices = formViews(report, form, days, f, { device: 'all' })
  const daysViews = formViews(report, form, days, f, { hours: false })
  const uses = countSum(report, form, days, f, (n, a) => a === 'use' && !steps.has(n))
  const requests = countSum(report, form, days, f, (_, a) => a === 'request')
  const errors = countSum(report, form, days, f, (n, a) => a === 'error' && n !== RENDER_ERROR)
  return {
    views,
    before: prev,
    change: delta(views, prev),
    actions: daysViews ? uses / daysViews : null,
    noaction: views ? (formViews(report, form, days, f, { field: 'noaction' }) / views) * 100 : null,
    phone: allDevices ? (formViews(report, form, days, f, { device: 'phone' }) / allDevices) * 100 : null,
    requestErrors: requests ? (errors / requests) * 100 : null,
    renderErrors: countSum(report, form, days, f, (n, a) => a === 'error' && n === RENDER_ERROR),
  }
}

/**
 * The sentence of the opener of a window (rule R9): the uses of the opener for
 * each 100 views of the opener form, in the days, with the filters Days and
 * Device. A count of a UI element has no hour, so the views ignore the filter
 * Hours. The filter Opened from belongs to the window, so the opener form takes
 * each place. Null for a form with no opener; the rate is null with no view.
 */
export function openerRate(report: Report, form: string, days: string[], f: Slice): { form: string; rate: number | null } | null {
  const opener = FORMS.find((x) => x.id === form)?.opener
  if (!opener) return null
  const views = formViews(report, opener.form, days, f, { hours: false, place: 'all' })
  if (!views) return { form: opener.form, rate: null }
  const uses = countSum(report, opener.form, days, f, (n, a) => n === opener.name && a === 'use', { place: 'all' })
  return { form: opener.form, rate: per100(uses, views) }
}

export interface PlaceRow {
  place: string
  views: number
  /** The share of the views of all places, in percent. */
  share: number
  /** The phone share of the views of this place, in percent; null with no view. */
  phone: number | null
  /**
   * The registration: the views that reach the payment step, in percent. The
   * entry list: the uses of a filter or of the search for each 100 views.
   * Null with no view, and for each other form.
   */
  extra: number | null
}

const isFilterOrSearch = (name: string) => name === 'search' || name.startsWith('filter-')

/** One row for each place of a form. The table compares the places, so the filter Opened from does not apply. */
export function placeRows(report: Report, form: string, places: string[], days: string[], f: Slice): PlaceRow[] {
  const all = formViews(report, form, days, f, { place: 'all' })
  return places.map((place): PlaceRow => {
    const views = formViews(report, form, days, f, { place })
    const both = formViews(report, form, days, f, { place, device: 'all' })
    const daysViews = formViews(report, form, days, f, { place, hours: false })
    let extra: number | null = null
    if (daysViews && form === 'registration') extra = per100(countSum(report, form, days, f, (n, a) => n === 'payment' && a === 'step', { place }), daysViews)
    if (daysViews && form === 'entrylist') extra = per100(countSum(report, form, days, f, (n, a) => a === 'use' && isFilterOrSearch(n), { place }), daysViews)
    return {
      place,
      views,
      share: all ? (views / all) * 100 : 0,
      phone: both ? (formViews(report, form, days, f, { place, device: 'phone' }) / both) * 100 : null,
      extra,
    }
  })
}

export interface Funnel {
  /** views, identity, consent, send, payment: of 100 views, how many reach each step. */
  steps: { key: string; per100: number; loss: number }[]
  /** The side steps and the ends before the form, of 100 views. */
  side: { key: string; per100: number }[]
  /** The step before which the most views stop; null when no step has a loss. */
  biggest: { key: string; loss: number } | null
}

/** The side steps of the registration: the key of a text, and the name and the action that count it. */
const SIDE: [string, string, string][] = [
  ['identity_check', 'identity-check', 'step'],
  ['closed', 'closed', 'step'],
  ['expired', 'expired', 'step'],
  ['external', 'external', 'step'],
  ['not_found', 'not-found', 'step'],
  ['edit_entry', 'edit-entry', 'use'],
  ['entry_list', 'entry-list', 'step'],
]

/** The steps of the registration (RegistrationForm.svelte, type Step), with the send of the consent step. */
export function registrationFunnel(report: Report, days: string[], f: Slice): Funnel {
  const views = formViews(report, 'registration', days, f, { hours: false })
  const n = (name: string, action: string) => countSum(report, 'registration', days, f, (x, a) => x === name && a === action)
  const raw: [string, number][] = [
    ['views', views],
    ['identity', n('identity', 'step')],
    ['consent', n('consent', 'step')],
    ['send', n('consent-send', 'use')],
    ['payment', n('payment', 'step')],
  ]
  const steps = raw.map(([key, value], i) => {
    const p = per100(value, views)
    const before = i ? per100(raw[i - 1][1], views) : p
    return { key, per100: p, loss: Math.max(0, before - p) }
  })
  let biggest: Funnel['biggest'] = null
  for (const s of steps) if (s.loss > 0 && (!biggest || s.loss > biggest.loss)) biggest = { key: s.key, loss: s.loss }
  return { steps, side: SIDE.map(([key, name, action]) => ({ key, per100: per100(n(name, action), views) })), biggest }
}

export interface HeatNotes {
  most: ElementRow | null
  /** Less than 1 use and less than 1 signal of confusion for each 100 views. */
  cold: string[]
  /** The most signals of confusion, with 3 or more for each 100 views. */
  confused: ElementRow | null
  /** Phone use less than half of desktop use. */
  gaps: string[]
}

/** The sentences of the card "What the heat map says", from the numbers. */
export function heatNotes(rows: ElementRow[]): HeatNotes {
  const byUse = [...rows].sort((a, b) => b.per100 - a.per100)
  const byConf = [...rows].sort((a, b) => b.conf100 - a.conf100)
  return {
    most: byUse[0] && byUse[0].per100 > 0 ? byUse[0] : null,
    cold: rows.filter((r) => r.per100 < 1 && r.conf100 < 1).map((r) => r.name),
    confused: byConf[0] && byConf[0].conf100 >= 3 ? byConf[0] : null,
    gaps: rows.filter((r) => r.de100 >= 2 && r.ph100 < r.de100 / 2).map((r) => r.name),
  }
}

/** The kind of a UI element in the table: a step, a read, the kind that the picture measured, else a control. */
export function elementKind(name: string, form: string, measured?: string): string {
  if (name === 'read-half' || name === 'read-end') return 'read'
  if (stepNames(form).includes(name)) return 'step'
  return measured ?? 'control'
}
