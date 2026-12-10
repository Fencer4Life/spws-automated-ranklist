// The Telemetry module, its plain part: no Svelte, no DOM state of its own.
// ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
// rev 4, release 3. Tests: tests/telemetry.core.test.ts (TM.01–24).
//
// Counts, never events: a name and a number. No cookie, no storage, no visitor
// id, no typed value (decision D4, rule R5). The request body is the one that
// fn_telemetry_record takes (migration 20261210000002), which checks it again.

export const NAME_PATTERN = /^[a-z][a-z0-9-]{0,39}$/
export const MAX_ITEMS = 100 // fn_telemetry_add refuses item 101
/** The longest address of one send. The edge log keeps 12,100 characters (proof P1, 9 Dec 2026). */
export const MAX_URL_CHARS = 8000
export const MAX_COUNT = 1000 // and a count above 1,000 for one item
export const PHONE_BELOW = 768

export type Device = 'phone' | 'desktop'
export type Action = 'use' | 'rage' | 'dead' | 'invalid' | 'step' | 'request' | 'error'
export type Metric = 'lcp' | 'inp' | 'cls'
export type SpeedClass = 'good' | 'mid' | 'poor'

export interface Item {
  n: string
  a: Action
  c: number
  ms?: number
  b?: number
}

export interface Batch {
  form: string
  place: string
  device: Device
  views?: number
  noaction?: number
  speed?: Partial<Record<Metric, SpeedClass>>
  items?: Item[]
}

export function deviceOf(width: number): Device {
  return width < PHONE_BELOW ? 'phone' : 'desktop'
}

// web.dev thresholds: LCP 2.5 s / 4 s, INP 200 ms / 500 ms, CLS 0.1 / 0.25.
const LIMITS: Record<Metric, [number, number]> = { lcp: [2500, 4000], inp: [200, 500], cls: [0.1, 0.25] }

export function speedClass(metric: Metric, value: number): SpeedClass {
  const [good, poor] = LIMITS[metric]
  return value <= good ? 'good' : value <= poor ? 'mid' : 'poor'
}

/** A fixed name for a request to the database, never its data; null for other requests. */
export function requestName(url: string): string | null {
  const m = /\/rest\/v1\/(rpc\/)?([a-z][a-z0-9_]*)/.exec(url)
  if (!m || m[2] === 'fn_telemetry_record' || m[2] === 'fn_telemetry_ping') return null
  const name = (m[1] ? 'rpc-' : 'read-') + m[2].replace(/_/g, '-')
  return NAME_PATTERN.test(name) ? name : null
}

/** The counts of one form, in one place, on one device, between two sends. */
export class Counts {
  private views = 0
  private noaction = 0
  private open = false
  private acted = false
  private items = new Map<string, Item>()
  private speeds: Partial<Record<Metric, SpeedClass>> = {}

  constructor(
    readonly form: string,
    readonly place: string,
    readonly device: Device,
  ) {}

  view(): void {
    this.views++
    this.open = true
    this.acted = false
  }

  /** The view ends: a view in which the visitor did nothing is counted as such. */
  closeView(): void {
    if (this.open && !this.acted) this.noaction++
    this.open = false
  }

  use(name: string, action: Action = 'use', extra?: { ms?: number; b?: number }): void {
    if (!NAME_PATTERN.test(name)) return
    if (action === 'use' || action === 'step' || action === 'invalid') this.acted = true
    const key = `${name} ${action}`
    const item = this.items.get(key) ?? { n: name, a: action, c: 0 }
    item.c++
    if (extra?.ms !== undefined) item.ms = (item.ms ?? 0) + Math.round(extra.ms)
    if (extra?.b !== undefined) item.b = (item.b ?? 0) + Math.max(0, Math.round(extra.b))
    this.items.set(key, item)
  }

  speed(metric: Metric, value: number): void {
    this.speeds[metric] = speedClass(metric, value)
  }

  /** The batches to send, in groups of at most 100 items; the counts start again. */
  take(): Batch[] {
    const items: Item[] = []
    for (const item of this.items.values()) {
      let left = item.c
      // A count above 1,000 is split: the database refuses more for one item.
      while (left > 0) {
        const c = Math.min(left, MAX_COUNT)
        const share = c / item.c
        const part: Item = { n: item.n, a: item.a, c }
        if (item.ms !== undefined) part.ms = Math.round(item.ms * share)
        if (item.b !== undefined) part.b = Math.round(item.b * share)
        items.push(part)
        left -= c
      }
    }
    const head: Batch = { form: this.form, place: this.place, device: this.device }
    if (this.views) head.views = Math.min(this.views, MAX_COUNT)
    if (this.noaction) head.noaction = Math.min(this.noaction, MAX_COUNT)
    if (Object.keys(this.speeds).length) head.speed = { ...this.speeds }
    this.views = 0
    this.noaction = 0
    this.items.clear()
    this.speeds = {}
    const batches: Batch[] = []
    for (let i = 0; i < items.length || (i === 0 && (head.views || head.noaction || head.speed)); i += MAX_ITEMS) {
      const part = items.slice(i, i + MAX_ITEMS)
      const batch: Batch = i === 0 ? { ...head } : { form: this.form, place: this.place, device: this.device }
      if (part.length) batch.items = part
      batches.push(batch)
      if (!items.length) break
    }
    return batches
  }
}

/** The nearest element with data-tm above the target of an event, inside the root only. */
export function namedTarget(event: Event, root: Node): HTMLElement | null {
  for (const node of event.composedPath()) {
    if (node === root) return null
    if (node instanceof HTMLElement && node.dataset.tm !== undefined) return node
  }
  return null
}

const RAGE_CLICKS = 3
const RAGE_WINDOW_MS = 1000

/** A click becomes a use, a click with no action (an area, C1), or nothing (skip). */
export class ClickRules {
  private recent = new Map<string, number[]>()

  constructor(private readonly now: () => number = () => performance.now()) {}

  classify(el: HTMLElement): { n: string; a: Action }[] {
    const name = el.dataset.tm
    if (!name || el.dataset.tmSkip !== undefined) return []
    if (el.dataset.tmKind === 'area') return [{ n: name, a: 'dead' }]
    const t = this.now()
    const times = (this.recent.get(name) ?? []).filter((x) => t - x < RAGE_WINDOW_MS)
    times.push(t)
    this.recent.set(name, times)
    const out: { n: string; a: Action }[] = [{ n: name, a: 'use' }]
    if (times.length === RAGE_CLICKS) out.push({ n: name, a: 'rage' })
    return out
  }
}

export interface Transport {
  url: string
  key: string
  fetch?: (url: string, init: RequestInit) => Promise<Response>
}

const pingUrl = (base: string, batch: Batch) =>
  `${base}/rest/v1/rpc/fn_telemetry_ping?p_d=${encodeURIComponent(JSON.stringify(batch))}`

/**
 * The batch in addresses of at most MAX_URL_CHARS: a long batch is divided in two,
 * again and again. The views and the speed go with the first part only.
 */
export function pingUrls(base: string, batch: Batch): string[] {
  const url = pingUrl(base, batch)
  const items = batch.items ?? []
  if (url.length <= MAX_URL_CHARS || items.length < 2) return [url]
  const half = Math.ceil(items.length / 2)
  const first: Batch = { ...batch, items: items.slice(0, half) }
  const second: Batch = { form: batch.form, place: batch.place, device: batch.device, items: items.slice(half) }
  return [...pingUrls(base, first), ...pingUrls(base, second)]
}

/**
 * Send each batch as a read of fn_telemetry_ping (plan telemetry-no-visitor-write,
 * release 3). A read writes no WAL: the Supabase edge log keeps the address, and the
 * Telemetry collector writes the sums of each hour. The form never waits, and an
 * error stays here (G2).
 */
export function sendBatches(batches: Batch[], transport: Transport): void {
  const send = transport.fetch ?? ((u: string, i: RequestInit) => fetch(u, i))
  for (const batch of batches) {
    try {
      for (const url of pingUrls(transport.url, batch)) {
        void send(url, {
          method: 'GET',
          keepalive: true,
          headers: { apikey: transport.key, Authorization: `Bearer ${transport.key}` } as Record<string, string>,
        }).catch(() => undefined)
      }
    } catch {
      // G2: the telemetry never breaks the page.
    }
  }
}
