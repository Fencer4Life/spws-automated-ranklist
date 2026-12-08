// TMPERF.01–TMPERF.07 — the guards G1–G7 of the Telemetry module: the module
// never makes a form slower and never breaks it. ADR-126 (signed 2026-12-08),
// plan telemetry-implementation-plan rev 4, section "Eight guards", release 3.
// G7 (the write stops after 2 seconds) is a database guard: pgTAP TELEM.27.
// G8 (the time from a click to the next paint) is the Playwright report.
// TMPERF.06–07 need no DOM: tests/telemetry.bundle.test.ts, in the node environment.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { telemetry, configureTelemetry, resetTelemetry, telemetryFetch } from '../src/lib/telemetry/attach'

let sent = 0

function setup(over: Partial<Parameters<typeof configureTelemetry>[0]> = {}) {
  sent = 0
  configureTelemetry({
    url: 'https://x.supabase.co',
    key: 'anon-key',
    isAdmin: () => false,
    fetch: () => {
      sent++
      return Promise.resolve(new Response('', { status: 200 }))
    },
    idle: (fn) => fn(),
    ...over,
  })
}

function form(): HTMLElement {
  const root = document.createElement('section')
  root.innerHTML = '<button data-tm="filter-weapon">E</button>'
  document.body.appendChild(root)
  return root
}

function hide() {
  Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
}

beforeEach(() => {
  vi.useFakeTimers()
  setup()
})
afterEach(() => {
  resetTelemetry()
  vi.restoreAllMocks()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('the guards of the Telemetry module', () => {
  it('TMPERF.01 G1: each listener of the module is passive', () => {
    const calls: [string, unknown][] = []
    for (const target of [EventTarget.prototype]) {
      const add = target.addEventListener
      vi.spyOn(target, 'addEventListener').mockImplementation(function (this: EventTarget, type, fn, opts) {
        calls.push([type, opts])
        return add.call(this, type, fn, opts)
      })
    }
    const stop = telemetry('ranklist')(form())
    stop?.()
    expect(calls.length).toBeGreaterThan(0)
    for (const [type, opts] of calls) expect({ type, passive: (opts as AddEventListenerOptions)?.passive }).toEqual({ type, passive: true })
  })

  it('TMPERF.02 G1: a click keeps its default action, and the listeners of the form still run', () => {
    const root = form()
    const stop = telemetry('ranklist')(root)
    const own = vi.fn()
    root.addEventListener('click', own)
    const ev = new MouseEvent('click', { bubbles: true, cancelable: true })
    root.querySelector('button')!.dispatchEvent(ev)
    expect(ev.defaultPrevented).toBe(false)
    expect(own).toHaveBeenCalledTimes(1)
    stop?.()
  })

  it('TMPERF.03 G2: a send that throws, an admin check that throws, and a failed write never reach the form', () => {
    setup({
      fetch: () => {
        throw new Error('network down')
      },
    })
    const root = form()
    expect(() => {
      const stop = telemetry('ranklist')(root)
      root.querySelector('button')!.click()
      hide()
      vi.advanceTimersByTime(30_000)
      stop?.()
    }).not.toThrow()

    setup({ fetch: () => Promise.reject(new Error('500')) })
    expect(() => {
      const stop = telemetry('ranklist')(root)
      root.querySelector('button')!.click()
      stop?.()
    }).not.toThrow()

    setup({
      isAdmin: () => {
        throw new Error('no session')
      },
    })
    expect(() => {
      const stop = telemetry('ranklist')(root)
      root.querySelector('button')!.click()
      stop?.()
    }).not.toThrow()
    expect(sent).toBe(0) // in doubt about the session, nothing goes out
  })

  it('TMPERF.04 G3: the fetch wrapper never reads or copies the body', async () => {
    const stop = telemetry('ranklist')(form())
    const response = new Response('{"rows":[1,2,3]}', { status: 200, headers: { 'content-length': '16' } })
    const clone = vi.spyOn(Response.prototype, 'clone')
    const got = await telemetryFetch(() => Promise.resolve(response))('https://x.supabase.co/rest/v1/rpc/fn_ranking_full')
    expect(got.bodyUsed).toBe(false)
    expect(clone).not.toHaveBeenCalled()
    expect(await got.json()).toEqual({ rows: [1, 2, 3] })
    stop?.()
  })

  it('TMPERF.05 G4: the send of the timer waits for an idle moment', () => {
    const queue: (() => void)[] = []
    setup({ idle: (fn) => void queue.push(fn) })
    const root = form()
    const stop = telemetry('ranklist')(root)
    root.querySelector('button')!.click()
    vi.advanceTimersByTime(30_000)
    expect(sent).toBe(0)
    expect(queue).toHaveLength(1)
    queue.shift()!()
    expect(sent).toBe(1)
    stop?.()
  })
})
