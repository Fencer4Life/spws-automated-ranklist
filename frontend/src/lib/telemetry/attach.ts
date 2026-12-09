// The Telemetry module, its page part: the attachment telemetry(form, place),
// step(name) and the fetch wrapper. ADR-126 (signed 2026-12-08), plan
// doc/plans/telemetry-implementation-plan-2026-12-08.html rev 4, release 3.
// Tests: tests/telemetry.attach.test.ts (TM.25–36), tests/telemetry.perf.test.ts.
//
// Guards of the plan:
//  G1 passive listeners only, never preventDefault;
//  G2 every entry point catches its own errors: the telemetry never breaks a form;
//  G3 the fetch wrapper reads the content-length header, never the body;
//  G4 the send of the timer waits for an idle moment;
//  an admin session sends nothing (R6).
import { ClickRules, Counts, deviceOf, namedTarget, requestName, sendBatches } from './core'
import type { Metric } from './core'

export interface TelemetryConfig {
  url: string
  key: string
  isAdmin?: () => boolean
  fetch?: (url: string, init: RequestInit) => Promise<Response>
  idle?: (fn: () => void) => void
}

const SEND_EVERY_MS = 30_000
const PASSIVE: AddEventListenerOptions = { passive: true }
const CAPTURE: AddEventListenerOptions = { passive: true, capture: true }

let config: TelemetryConfig | null = null
const open: Counts[] = []
const roots = new WeakSet<EventTarget>()
const speeds: Partial<Record<Metric, number>> = {}
let speedWatched = false

function admin(): boolean {
  try {
    return !!config?.isAdmin?.()
  } catch {
    return true // in doubt, send nothing
  }
}

// Decision D7 A: a browser that sends Do Not Track or Global Privacy Control gets
// no counts. No form opens, so step() and the fetch wrapper count nothing too.
function optedOut(): boolean {
  const nav = navigator as Navigator & { globalPrivacyControl?: boolean }
  return nav.doNotTrack === '1' || nav.globalPrivacyControl === true
}

function idle(fn: () => void): void {
  if (config?.idle) return config.idle(fn)
  const ric = (globalThis as { requestIdleCallback?: (f: () => void, o?: { timeout: number }) => void })
    .requestIdleCallback
  if (ric) ric(fn, { timeout: 5000 })
  else setTimeout(fn, 0)
}

function send(counts: Counts): void {
  const batches = counts.take()
  if (!config || !batches.length || admin()) return
  sendBatches(batches, config)
}

function top(): Counts | undefined {
  return open[open.length - 1]
}

/** A form inside a form: an event that passed the root of an inner form is not ours. */
function named(e: Event, root: HTMLElement): HTMLElement | null {
  for (const node of e.composedPath()) {
    if (node === root) break
    if (roots.has(node)) return null
  }
  return namedTarget(e, root)
}

function isValueControl(el: HTMLElement): boolean {
  if (el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement) return true
  return el instanceof HTMLInputElement && !['button', 'submit', 'reset', 'image'].includes(el.type)
}

// The speed of the page: the last LCP, the slowest interaction (INP), the sum of
// the layout shifts (CLS). Only the class good/mid/poor leaves the browser (P1).
function watchSpeed(): void {
  if (speedWatched || typeof PerformanceObserver === 'undefined') return
  speedWatched = true
  const watch = (type: string, take: (e: PerformanceEntry) => void, extra: object = {}) => {
    try {
      new PerformanceObserver((list) => list.getEntries().forEach(take)).observe({ type, buffered: true, ...extra })
    } catch {
      // an old browser without this entry type
    }
  }
  watch('largest-contentful-paint', (e) => (speeds.lcp = e.startTime))
  watch('event', (e) => (speeds.inp = Math.max(speeds.inp ?? 0, e.duration)), { durationThreshold: 40 })
  watch('layout-shift', (e) => {
    const s = e as PerformanceEntry & { value?: number; hadRecentInput?: boolean }
    if (!s.hadRecentInput) speeds.cls = (speeds.cls ?? 0) + (s.value ?? 0)
  })
}

function addSpeed(counts: Counts): void {
  for (const m of Object.keys(speeds) as Metric[]) counts.speed(m, speeds[m] as number)
}

export function configureTelemetry(c: TelemetryConfig): void {
  config = c
}

/** For tests and for a page without a client: forget the client and every open form. */
export function resetTelemetry(): void {
  config = null
  open.length = 0
}

/**
 * The Svelte attachment: {@attach telemetry('ranklist', 'wordpress')}.
 * It counts one view of the form, and listens on the root of the form only.
 * It marks the root with data-tm-form: the heat map of a window reads only the
 * places inside the root of that window (TM.47). The mark is not a count, so it
 * is there also in a browser that gets no counts.
 */
export function telemetry(form: string, place = 'page') {
  return (root: HTMLElement): (() => void) | void => {
    const unmark = () => {
      try {
        root.removeAttribute('data-tm-form')
      } catch {
        /* G2 */
      }
    }
    try {
      root.setAttribute('data-tm-form', form)
      // The client can come after the form: App mounts, then calls initClient. So the
      // attachment always starts, and each send checks the client and the admin session.
      if (optedOut()) return unmark
      watchSpeed()
      const counts = new Counts(form, place, deviceOf(window.innerWidth))
      const rules = new ClickRules()
      counts.view()
      open.push(counts)
      roots.add(root)

      const onClick = (e: Event) => {
        try {
          const el = named(e, root)
          if (!el || isValueControl(el)) return
          for (const { n, a } of rules.classify(el)) counts.use(n, a)
        } catch {
          /* G2 */
        }
      }
      const onChange = (e: Event) => {
        try {
          const el = named(e, root)
          if (el && isValueControl(el) && el.dataset.tmSkip === undefined && el.dataset.tm) counts.use(el.dataset.tm)
        } catch {
          /* G2 */
        }
      }
      const onInvalid = (e: Event) => {
        try {
          const el = named(e, root)
          if (el?.dataset.tm) counts.use(el.dataset.tm, 'invalid')
        } catch {
          /* G2 */
        }
      }
      const onHide = () => {
        try {
          counts.closeView()
          addSpeed(counts)
          send(counts)
        } catch {
          /* G2 */
        }
      }
      const onVisibility = () => {
        if (document.visibilityState === 'hidden') onHide()
        else counts.view()
      }
      const timer = setInterval(() => idle(() => send(counts)), SEND_EVERY_MS)

      root.addEventListener('click', onClick, PASSIVE)
      root.addEventListener('change', onChange, PASSIVE)
      root.addEventListener('invalid', onInvalid, CAPTURE)
      document.addEventListener('visibilitychange', onVisibility, PASSIVE)
      window.addEventListener('pagehide', onHide, PASSIVE)

      return () => {
        try {
          clearInterval(timer)
          roots.delete(root)
          root.removeEventListener('click', onClick, PASSIVE)
          root.removeEventListener('change', onChange, PASSIVE)
          root.removeEventListener('invalid', onInvalid, CAPTURE)
          document.removeEventListener('visibilitychange', onVisibility, PASSIVE)
          window.removeEventListener('pagehide', onHide, PASSIVE)
          const i = open.lastIndexOf(counts)
          if (i >= 0) open.splice(i, 1)
          counts.closeView()
          send(counts)
        } catch {
          /* G2 */
        }
        unmark()
      }
    } catch {
      /* G2 */
      return unmark
    }
  }
}

/** The open counts of a form; with no form, the form that opened last. */
function of(form?: string): Counts | undefined {
  if (!form) return top()
  for (let i = open.length - 1; i >= 0; i--) if (open[i].form === form) return open[i]
  return undefined
}

/** A step of a form that has no control of its own, for example a registration step. */
export function step(name: string, form?: string): void {
  try {
    of(form)?.use(name, 'step')
  } catch {
    /* G2 */
  }
}

/** One use that has no control of its own, for example the middle of a text (read.ts). */
export function mark(name: string, form: string): void {
  try {
    of(form)?.use(name)
  } catch {
    /* G2 */
  }
}

/** The onerror of the <svelte:boundary> of a form (rule R2): one count, no text. */
export function renderError(form: string): void {
  try {
    of(form)?.use('render-error', 'error')
  } catch {
    /* G2 */
  }
}

type Fetch = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>

/** Wraps the fetch of the database client: counts each request of the open form. */
export function telemetryFetch(inner: Fetch): Fetch {
  return async (input, init) => {
    let name: string | null = null
    let t0 = 0
    try {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      name = top() ? requestName(url) : null
      t0 = performance.now()
    } catch {
      /* G2 */
    }
    let response: Response
    try {
      response = await inner(input, init)
    } catch (err) {
      if (name) top()?.use(name, 'error')
      throw err
    }
    try {
      if (name) {
        const counts = top()
        const b = Number(response.headers.get('content-length'))
        counts?.use(name, 'request', { ms: performance.now() - t0, b: Number.isFinite(b) && b > 0 ? b : 0 })
        if (!response.ok) counts?.use(name, 'error')
      }
    } catch {
      /* G2 */
    }
    return response
  }
}
