// The signals of the tab System, sections 2 and 3 of the accepted mock: the
// scheduled work, the data flow and the errors, the secrets that expire.
// The data is the Health snapshot (python/tools/health_snapshot.py) and the
// request counts of the Telemetry module. ADR-126, decision D10.
// Plain code with no DOM. Tests: HDASH.12–14.

import type { CountRow, DeviceFilter } from './slice'
import { ht, hp, monthShort } from './text'

export type State = 'ok' | 'bad' | 'wait'

/** One line of `api.workflows` of a Health snapshot, or the error of a read that failed. */
export interface WorkflowRun {
  workflow?: string
  name?: string
  conclusion?: string | null
  at?: string
  url?: string
  /** Each `cron` line of the workflow file. Absent in a snapshot of release 2. */
  timer?: string[]
  error?: string
}

export interface WorkflowRow {
  workflow: string
  name: string
  timer: string
  last: string
  state: State
  text: string
  url: string | null
}

const two = (n: number) => (n < 10 ? '0' : '') + n

/** 11 Dec 2026, 05:00 UTC */
export function timeText(at: string): string {
  const d = new Date(at)
  if (Number.isNaN(d.getTime())) return '–'
  return `${d.getUTCDate()} ${monthShort(d.getUTCMonth())} ${d.getUTCFullYear()}, ${two(d.getUTCHours())}:${two(d.getUTCMinutes())} UTC`
}

const FAILED = new Set(['failure', 'timed_out', 'startup_failure'])

/** One row for each workflow. A failed run is first; the other rows keep their sequence. */
export function workflowRows(runs: WorkflowRun[]): WorkflowRow[] {
  const rows = runs.map((r): WorkflowRow => {
    if (r.error) {
      return { workflow: 'GitHub Actions API', name: '', timer: '–', last: '–', state: 'bad', text: ht('run_not_read', { error: r.error }), url: null }
    }
    const conclusion = r.conclusion ?? 'unknown'
    const state: State = conclusion === 'success' ? 'ok' : FAILED.has(conclusion) ? 'bad' : 'wait'
    return {
      workflow: r.workflow ?? '',
      name: r.name ?? '',
      timer: r.timer?.length ? r.timer.join(', ') : '–',
      last: r.at ? timeText(r.at) : '–',
      state,
      // success and failure have a text in each language; each other state is the word of GitHub
      text: conclusion === 'success' ? ht('run_success') : conclusion === 'failure' ? ht('run_failed') : conclusion,
      url: r.url ?? null,
    }
  })
  return [...rows.filter((r) => r.state === 'bad'), ...rows.filter((r) => r.state !== 'bad')]
}

export const RENDER_ERROR = 'render-error'

export interface RequestSignals {
  /** The requests of the public forms. */
  requests: number
  /** The requests that got an error answer. */
  errors: number
  /** The forms that failed to draw. */
  renderErrors: number
  /** The request with the longest average time. */
  slowest: { form: string; name: string; ms: number; device: string; count: number } | null
}

/** The request counts of the days, with the filter Device. */
export function requestSignals(counts: CountRow[], days: string[], device: DeviceFilter): RequestSignals {
  const inPeriod = new Set(days)
  const out: RequestSignals = { requests: 0, errors: 0, renderErrors: 0, slowest: null }
  const time = new Map<string, { form: string; name: string; device: string; ms: number; count: number }>()
  for (const c of counts) {
    if (!inPeriod.has(c.day) || (device !== 'all' && c.device !== device)) continue
    if (c.action === 'error') {
      if (c.name === RENDER_ERROR) out.renderErrors += c.count
      else out.errors += c.count
    } else if (c.action === 'request') {
      out.requests += c.count
      const key = `${c.form}|${c.name}|${c.device}`
      const t = time.get(key) ?? { form: c.form, name: c.name, device: c.device, ms: 0, count: 0 }
      t.ms += c.ms
      t.count += c.count
      time.set(key, t)
    }
  }
  for (const t of time.values()) {
    if (!t.count) continue
    const ms = Math.round(t.ms / t.count)
    if (!out.slowest || ms > out.slowest.ms) out.slowest = { form: t.form, name: t.name, ms, device: t.device, count: t.count }
  }
  return out
}

export interface Secret {
  name: string
  expires: string
}

export interface SecretRow extends Secret {
  /** The days to the date. A negative number: the date has passed. */
  days: number
  state: State
  text: string
}

/** The window of decision D10, as SECRET_WINDOW_DAYS of the Health snapshot. */
export const SECRET_WINDOW_DAYS = 14
/** The pattern of tbl_health_secret.txt_name. */
export const SECRET_NAME = /^[A-Z][A-Z0-9_]{1,63}$/

/** One row for each secret, the nearest date first. */
export function secretRows(secrets: Secret[], today: string): SecretRow[] {
  const start = Date.parse(`${today}T00:00:00Z`)
  return secrets
    .map((s): SecretRow => {
      const days = Math.round((Date.parse(`${String(s.expires).slice(0, 10)}T00:00:00Z`) - start) / 864e5)
      if (days < 0) return { ...s, days, state: 'bad', text: hp('secret_expired', -days) }
      if (days <= SECRET_WINDOW_DAYS) return { ...s, days, state: 'wait', text: days === 0 ? ht('secret_today') : hp('secret_in', days) }
      return { ...s, days, state: 'ok', text: hp('secret_left', days) }
    })
    .sort((a, b) => a.days - b.days || a.name.localeCompare(b.name))
}
