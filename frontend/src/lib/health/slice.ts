// The period, the filters and the groups of the Health dashboard. They are the
// functions `setPeriod`, `dayOk`, `hourOk`, `bucketKey`, `buckets`, `sum`,
// `busiest`, `byHour` and `delta` of the accepted mock
// (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5), with the rows of
// fn_telemetry_report in place of the formula of the mock. ADR-126.
// Plain code with no DOM. A day is an ISO text (2026-12-08) in the time of
// Warsaw, as the database writes it. Tests: HDASH.03–10.

import type { Action } from '../telemetry/core'
import { ht, monthShort, dowLong } from './text'

export type Group = 'hour' | 'day' | 'week' | 'month' | 'year'
export type Device = 'phone' | 'desktop'
export type DeviceFilter = 'all' | Device

/** The state of the filter row. One row slices each chart and each table. */
export interface Filters {
  /** 7, 30, 90, season, 365, all, or custom (two typed dates). */
  period: string
  from: string
  to: string
  group: Group
  /** all, wd (Monday to Friday), we (the weekend), or one day: 0 Sunday to 6 Saturday. */
  days: string
  /** all, night, morning, afternoon, evening, or one hour: h0 to h23. */
  hours: string
  device: DeviceFilter
  /** all, or one place of a form (decision F1 A). */
  place: string
}

/** The values of the filter row. The label of a value is a text of the locale files. */
export const PERIODS = ['7', '30', '90', 'season', '365', 'all']
export const GROUPS: Group[] = ['hour', 'day', 'week', 'month', 'year']
export const DAY_VALUES = ['all', 'wd', 'we', '1', '2', '3', '4', '5', '6', '0']
export const HOUR_VALUES = ['all', 'night', 'morning', 'afternoon', 'evening', ...Array.from({ length: 24 }, (_, h) => `h${h}`)]
export const DEVS: DeviceFilter[] = ['all', 'phone', 'desktop']

const two = (n: number) => (n < 10 ? '0' : '') + n

export const periodLabel = (value: string) => ht(`period_${value}`)
export const groupLabel = (value: Group) => ht(`group_${value}`)
/** The group as a word in a sentence: week, tydzień. */
export const unitLabel = (value: Group) => ht(`unit_${value}`)
export const deviceLabel = (value: DeviceFilter) => ht(`device_${value}`)

/** All days, Monday to Friday, Weekend, or the name of one day. */
export function daysLabel(value: string): string {
  return /^[0-6]$/.test(value) ? dowLong(Number(value)) : ht(`days_${value}`)
}

/** All hours, a part of the day, or one hour: 07:00 to 07:59. */
export function hoursLabel(value: string): string {
  return /^h\d+$/.test(value) ? ht('hours_one', { h: two(Number(value.slice(1))) }) : ht(`hours_${value}`)
}

const DAY_MS = 864e5
const utc = (iso: string) => new Date(`${iso}T00:00:00Z`)
const toIso = (d: Date) => d.toISOString().slice(0, 10)

export function addDays(iso: string, n: number): string {
  return toIso(new Date(utc(iso).getTime() + n * DAY_MS))
}

/** Each day from `from` to `to`, the two ends included. */
export function dayList(from: string, to: string): string[] {
  const out: string[] = []
  for (let t = utc(from).getTime(), end = utc(to).getTime(); t <= end; t += DAY_MS) out.push(toIso(new Date(t)))
  return out
}

/** The day of today in Warsaw, where the database sets the day of a count. */
export function todayWarsaw(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Warsaw', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
}

/**
 * The two dates of a period button. Each period ends today. `season` starts at
 * the start of the active season, and `all` at the first day that has data.
 */
export function periodRange(period: string, today: string, seasonStart: string | null, first: string | null): { from: string; to: string } {
  const notAfter = (d: string | null) => (d && d <= today ? d : today)
  if (period === 'season') return { from: notAfter(seasonStart), to: today }
  if (period === 'all') return { from: notAfter(first), to: today }
  return { from: addDays(today, 1 - Math.max(1, Number(period) || 1)), to: today }
}

export function dayOk(iso: string, days: string): boolean {
  const w = utc(iso).getUTCDay()
  if (days === 'all') return true
  if (days === 'wd') return w >= 1 && w <= 5
  if (days === 'we') return w === 0 || w === 6
  return w === Number(days)
}

export function hourOk(hour: number, hours: string): boolean {
  if (hours === 'all') return true
  if (hours === 'night') return hour < 6
  if (hours === 'morning') return hour >= 6 && hour < 12
  if (hours === 'afternoon') return hour >= 12 && hour < 18
  if (hours === 'evening') return hour >= 18
  return hour === Number(hours.slice(1))
}

/** 9 Dec 26 */
export function dayText(iso: string): string {
  const d = utc(iso)
  return `${d.getUTCDate()} ${monthShort(d.getUTCMonth())} ${String(d.getUTCFullYear()).slice(2)}`
}

/** 9 Dec 2026 */
export function dayTextLong(iso: string): string {
  const d = utc(iso.slice(0, 10))
  return `${d.getUTCDate()} ${monthShort(d.getUTCMonth())} ${d.getUTCFullYear()}`
}

export function periodText(from: string, to: string): string {
  return ht('range', { from: dayTextLong(from), to: dayTextLong(to) })
}

/** The label of the group that holds one hour of one day. A week starts on its Monday. */
export function bucketKey(iso: string, hour: number, group: Group): string {
  const d = utc(iso)
  if (group === 'hour') return `${d.getUTCDate()} ${monthShort(d.getUTCMonth())} ${two(hour)}:00`
  if (group === 'day') return dayText(iso)
  if (group === 'week') return ht('week_of', { day: dayText(toIso(new Date(d.getTime() - ((d.getUTCDay() + 6) % 7) * DAY_MS))) })
  if (group === 'month') return `${monthShort(d.getUTCMonth())} ${d.getUTCFullYear()}`
  return String(d.getUTCFullYear())
}

export interface Point {
  label: string
  y: number
}

/** One point for each group: the sum of `value` over the days and hours that the filters keep. */
export function buckets(days: string[], f: Pick<Filters, 'group' | 'days' | 'hours'>, value: (day: string, hour: number) => number): Point[] {
  const out: Point[] = []
  let cur: Point | null = null
  for (const day of days) {
    if (!dayOk(day, f.days)) continue
    // Only the group Hour has a label for each hour: the other groups make it once a day.
    const dayLabel = f.group === 'hour' ? '' : bucketKey(day, 0, f.group)
    for (let hour = 0; hour < 24; hour++) {
      if (!hourOk(hour, f.hours)) continue
      const label = f.group === 'hour' ? bucketKey(day, hour, f.group) : dayLabel
      if (!cur || cur.label !== label) {
        cur = { label, y: 0 }
        out.push(cur)
      }
      cur.y += value(day, hour)
    }
  }
  return out
}

// --- the report of fn_telemetry_report --------------------------------------

/** id, kind (form, place, element), form, name */
export type RawName = [number, string, string, string]
/** day, hour, form, place, device, views, views with no action, then 9 speed classes */
export type RawView = [string, number, number, number, number, number, number, ...number[]]
/** day, name, place, action, device, count, sum of milliseconds, sum of bytes */
export type RawCount = [string, number, number, number, number, number, number, number]

export interface TelemetrySize {
  bytes: number
  limit_kb: number
  keep_days: number
  names: number
  view_rows: number
  count_rows: number
}

export interface RawReport {
  names: RawName[]
  views: RawView[]
  counts: RawCount[]
  size: TelemetrySize
}

export interface ViewRow {
  day: string
  hour: number
  form: string
  place: string
  device: Device
  views: number
  noaction: number
  /** LCP, INP and CLS, each one good, middle, poor (decision P1). */
  speed: number[]
}

export interface CountRow {
  day: string
  form: string
  name: string
  place: string
  action: Action
  device: Device
  count: number
  ms: number
  bytes: number
}

export interface Report {
  views: ViewRow[]
  counts: CountRow[]
  size: TelemetrySize
  /** The forms that have a row, in the sequence of the alphabet. */
  forms: string[]
  /** The first day that has a row, or null. */
  firstDay: string | null
}

// The sequence of the CHECK of tbl_telemetry_count.int_action (1 to 7).
const ACTIONS: Action[] = ['use', 'rage', 'dead', 'invalid', 'step', 'request', 'error']
const device = (n: number): Device => (n === 1 ? 'phone' : 'desktop')

/** The rows of the report with each name as text. A row with an unknown name is left out. */
export function parseReport(raw: RawReport): Report {
  const names = new Map<number, RawName>()
  for (const n of raw.names ?? []) names.set(n[0], n)
  const text = (id: number, kind: string) => {
    const n = names.get(id)
    return n && n[1] === kind ? n[3] : null
  }
  const views: ViewRow[] = []
  for (const v of raw.views ?? []) {
    const form = text(v[2], 'form')
    const place = text(v[3], 'place')
    if (form === null || place === null) continue
    views.push({ day: v[0], hour: v[1], form, place, device: device(v[4]), views: v[5], noaction: v[6], speed: v.slice(7) as number[] })
  }
  const counts: CountRow[] = []
  for (const c of raw.counts ?? []) {
    const n = names.get(c[1])
    const place = text(c[2], 'place')
    const action = ACTIONS[c[3] - 1]
    if (!n || n[1] !== 'element' || place === null || !action) continue
    counts.push({ day: c[0], form: n[2], name: n[3], place, action, device: device(c[4]), count: c[5], ms: c[6], bytes: c[7] })
  }
  const forms = [...new Set(views.map((v) => v.form))].sort()
  let firstDay: string | null = null
  for (const d of [...views.map((v) => v.day), ...counts.map((c) => c.day)]) if (firstDay === null || d < firstDay) firstDay = d
  return { views, counts, size: raw.size, forms, firstDay }
}

/** The views of the report, ready for the sums of one hour of one day. */
export interface Cells {
  get(form: string, day: string, hour: number, device: DeviceFilter, place?: string): number
}

export function viewCells(views: ViewRow[]): Cells {
  // form | day | hour -> place -> [phone, desktop]
  const map = new Map<string, Map<string, [number, number]>>()
  for (const v of views) {
    const key = `${v.form}|${v.day}|${v.hour}`
    let places = map.get(key)
    if (!places) map.set(key, (places = new Map()))
    let pair = places.get(v.place)
    if (!pair) places.set(v.place, (pair = [0, 0]))
    pair[v.device === 'phone' ? 0 : 1] += v.views
  }
  return {
    get(form, day, hour, dev, place = 'all') {
      const places = map.get(`${form}|${day}|${hour}`)
      if (!places) return 0
      let sum = 0
      for (const [p, pair] of places) {
        if (place !== 'all' && p !== place) continue
        sum += dev === 'phone' ? pair[0] : dev === 'desktop' ? pair[1] : pair[0] + pair[1]
      }
      return sum
    },
  }
}

type Slice = Pick<Filters, 'days' | 'hours' | 'device' | 'place'>

/** The views of one form in the days, with the filters. `dev` replaces the filter Device. */
export function sumViews(cells: Cells, form: string, days: string[], f: Slice, dev: DeviceFilter = f.device): number {
  let sum = 0
  for (const day of days) {
    if (!dayOk(day, f.days)) continue
    for (let hour = 0; hour < 24; hour++) if (hourOk(hour, f.hours)) sum += cells.get(form, day, hour, dev, f.place)
  }
  return sum
}

/** The views on an average day of the week, Sunday to Saturday. The filter Days does not apply. */
export function busiest(cells: Cells, forms: string[], days: string[], f: Slice): number[] {
  const total = [0, 0, 0, 0, 0, 0, 0]
  const count = [0, 0, 0, 0, 0, 0, 0]
  for (const day of days) {
    const w = utc(day).getUTCDay()
    count[w]++
    for (const form of forms) {
      for (let hour = 0; hour < 24; hour++) if (hourOk(hour, f.hours)) total[w] += cells.get(form, day, hour, f.device, f.place)
    }
  }
  return total.map((t, w) => (count[w] ? t / count[w] : 0))
}

/** The views in an average hour of the day, 00 to 23. The filter Hours does not apply. */
export function byHour(cells: Cells, forms: string[], days: string[], f: Slice): number[] {
  const total = Array.from({ length: 24 }, () => 0)
  let n = 0
  for (const day of days) {
    if (!dayOk(day, f.days)) continue
    n++
    for (const form of forms) for (let hour = 0; hour < 24; hour++) total[hour] += cells.get(form, day, hour, f.device, f.place)
  }
  return total.map((t) => (n ? t / n : 0))
}

/** The change against the period before, in percent. Null when the period before has no value. */
export function delta(cur: number, prev: number): { pct: number; up: boolean } | null {
  if (!prev) return null
  const p = ((cur - prev) / prev) * 100
  return { pct: Math.abs(Math.round(p)), up: p >= 0 }
}
