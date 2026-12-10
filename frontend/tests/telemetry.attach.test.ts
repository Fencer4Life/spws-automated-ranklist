// TM.25–TM.36 — the attachment telemetry(form, place), the send and the fetch wrapper.
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 3.
// One passive listener on the root of a form; a send each 30 seconds and when the
// page is hidden; nothing in an admin session; nothing when no client is set up.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { telemetry, configureTelemetry, resetTelemetry, step, renderError, telemetryFetch } from '../src/lib/telemetry/attach'

type Sent = { form: string; place: string; device: string; views?: number; noaction?: number; items?: { n: string; a: string; c: number; ms?: number; b?: number }[] }

let sent: Sent[] = []
let admin = false

function setup(url = 'https://x.supabase.co') {
  sent = []
  configureTelemetry({
    url,
    key: 'anon-key',
    isAdmin: () => admin,
    fetch: (u: string) => {
      sent.push(JSON.parse(new URL(u).searchParams.get('p_d') ?? 'null'))
      return Promise.resolve(new Response('', { status: 204 }))
    },
    idle: (fn: () => void) => fn(),
  })
}

function form(html: string): HTMLElement {
  const root = document.createElement('section')
  root.innerHTML = html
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
  admin = false
  setup()
})
afterEach(() => {
  resetTelemetry()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('the attachment', () => {
  it('TM.25 attaching a form counts one view of that form and place', () => {
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist', 'wordpress')(root)
    hide()
    expect(sent[0]).toMatchObject({ form: 'ranklist', place: 'wordpress', device: 'desktop', views: 1 })
    stop?.()
  })

  it('TM.26 a click on a named control is sent with the timer of 30 seconds', () => {
    const root = form('<button data-tm="filter-weapon"><b>E</b></button>')
    const stop = telemetry('ranklist')(root)
    ;(root.querySelector('b') as HTMLElement).click()
    vi.advanceTimersByTime(30_000)
    expect(sent[0].items).toEqual([{ n: 'filter-weapon', a: 'use', c: 1 }])
    stop?.()
  })

  it('TM.27 an interval with nothing counted sends nothing', () => {
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    vi.advanceTimersByTime(30_000)
    sent = []
    vi.advanceTimersByTime(30_000)
    expect(sent).toEqual([])
    stop?.()
  })

  it('TM.28 a select counts its change once, not its click; the value is never read', () => {
    const root = form('<select data-tm="filter-category"><option>V0</option><option>V1</option></select>')
    const stop = telemetry('ranklist')(root)
    const sel = root.querySelector('select') as HTMLSelectElement
    sel.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    sel.value = 'V1'
    sel.dispatchEvent(new Event('change', { bubbles: true }))
    vi.advanceTimersByTime(30_000)
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'filter-category', a: 'use', c: 1 }])
    expect(JSON.stringify(sent)).not.toContain('V1')
    stop?.()
  })

  it('TM.29 a field that the browser marks invalid counts as invalid', () => {
    const root = form('<input data-tm="birth-year" required>')
    const stop = telemetry('registration')(root)
    ;(root.querySelector('input') as HTMLInputElement).dispatchEvent(new Event('invalid'))
    vi.advanceTimersByTime(30_000)
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'birth-year', a: 'invalid', c: 1 }])
    stop?.()
  })

  it('TM.30 the page is hidden after a view with no action: views 1, no action 1', () => {
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    hide()
    expect(sent[0]).toMatchObject({ views: 1, noaction: 1 })
    stop?.()
  })

  it('TM.31 pagehide sends what is counted', () => {
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    ;(root.querySelector('button') as HTMLElement).click()
    window.dispatchEvent(new Event('pagehide'))
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'filter-weapon', a: 'use', c: 1 }])
    stop?.()
  })

  it('TM.32 the end of the attachment sends the rest and stops listening', () => {
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    ;(root.querySelector('button') as HTMLElement).click()
    stop?.()
    const count = sent.length
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'filter-weapon', a: 'use', c: 1 }])
    ;(root.querySelector('button') as HTMLElement).click()
    vi.advanceTimersByTime(60_000)
    expect(sent).toHaveLength(count)
  })

  it('TM.33 an admin session sends nothing', () => {
    admin = true
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    ;(root.querySelector('button') as HTMLElement).click()
    hide()
    vi.advanceTimersByTime(30_000)
    stop?.()
    expect(sent).toEqual([])
  })

  it('TM.34 with no client set up, the attachment counts and sends nothing, and throws nothing', () => {
    resetTelemetry()
    const root = form('<button data-tm="filter-weapon">E</button>')
    expect(() => {
      const stop = telemetry('ranklist')(root)
      ;(root.querySelector('button') as HTMLElement).click()
      hide()
      stop?.()
    }).not.toThrow()
    expect(sent).toEqual([])
  })

  it('TM.35 the fetch wrapper counts a request of the open form: time and size from the header, the same response', async () => {
    let now = 1000
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    const response = new Response('{}', { status: 200, headers: { 'content-length': '2048' } })
    const inner = vi.fn().mockImplementation(() => {
      now = 1120
      return Promise.resolve(response)
    })
    const got = await telemetryFetch(inner)('https://x.supabase.co/rest/v1/rpc/fn_ranking_full', {})
    expect(got).toBe(response)
    vi.advanceTimersByTime(30_000)
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'rpc-fn-ranking-full', a: 'request', c: 1, ms: 120, b: 2048 }])
    stop?.()
  })

  it.each([
    ['doNotTrack', '1'],
    ['globalPrivacyControl', true],
  ])('TM.37 a browser that sends %s gets no counts (decision D7 A)', (prop, value) => {
    Object.defineProperty(navigator, prop, { value, configurable: true })
    try {
      const root = form('<button data-tm="filter-weapon">E</button>')
      const stop = telemetry('ranklist')(root)
      ;(root.querySelector('button') as HTMLElement).click()
      step('identity-check')
      hide()
      vi.advanceTimersByTime(30_000)
      stop?.()
      expect(sent).toEqual([])
    } finally {
      delete (navigator as unknown as Record<string, unknown>)[prop]
    }
  })

  it('TM.38 a form inside a form: a click in the inner form counts on the inner form only', () => {
    const outer = form('<button data-tm="view-switch">R</button><div id="inner"><button data-tm="close">x</button></div>')
    const inner = outer.querySelector('#inner') as HTMLElement
    const stopOuter = telemetry('ranklist')(outer)
    const stopInner = telemetry('rules')(inner)
    ;(inner.querySelector('button') as HTMLElement).click()
    ;(outer.querySelector('button') as HTMLElement).click()
    stopInner?.()
    stopOuter?.()
    const items = (f: string) => sent.filter((b) => b.form === f).flatMap((b) => b.items ?? [])
    expect(items('rules')).toEqual([{ n: 'close', a: 'use', c: 1 }])
    expect(items('ranklist')).toEqual([{ n: 'view-switch', a: 'use', c: 1 }])
  })

  it('TM.39 a step names its form: the entry list inside the registration form does not take it', () => {
    const outer = form('<div id="inner"></div>')
    const stopOuter = telemetry('registration', 'page')(outer)
    const stopInner = telemetry('entrylist', 'form')(outer.querySelector('#inner') as HTMLElement)
    step('entry-list', 'registration')
    stopInner?.()
    stopOuter?.()
    const items = (f: string) => sent.filter((b) => b.form === f).flatMap((b) => b.items ?? [])
    expect(items('registration')).toEqual([{ n: 'entry-list', a: 'step', c: 1 }])
    expect(items('entrylist')).toEqual([])
  })

  it('TM.40 an error that the boundary of a form catches counts as render-error, and throws nothing', () => {
    const root = form('<div></div>')
    const stop = telemetry('ftl')(root)
    expect(() => renderError('ftl')).not.toThrow()
    expect(() => renderError('no-such-form')).not.toThrow()
    stop?.()
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'render-error', a: 'error', c: 1 }])
  })

  it('TM.45 a form that attaches before the client is set up still counts (App mounts first, then calls initClient)', () => {
    resetTelemetry()
    const root = form('<button data-tm="filter-weapon">E</button>')
    const stop = telemetry('ranklist')(root)
    setup()
    ;(root.querySelector('button') as HTMLElement).click()
    hide()
    expect(sent[0]).toMatchObject({ form: 'ranklist', views: 1 })
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'filter-weapon', a: 'use', c: 1 }])
    stop?.()
  })

  it('TM.47 the attachment marks its root with data-tm-form, also in a browser with Do Not Track, and removes the mark at the end', () => {
    const root = form('<button data-tm="close">x</button>')
    const stop = telemetry('drilldown', 'ranklist')(root)
    expect(root.getAttribute('data-tm-form')).toBe('drilldown')
    stop?.()
    expect(root.hasAttribute('data-tm-form')).toBe(false)
    // The heat map finds the root of a window by this mark, so the mark does not depend on the counts.
    sent = []
    Object.defineProperty(navigator, 'doNotTrack', { value: '1', configurable: true })
    try {
      const other = form('<button data-tm="close">x</button>')
      const stopOther = telemetry('drilldown', 'ranklist')(other)
      expect(other.getAttribute('data-tm-form')).toBe('drilldown')
      stopOther?.()
      expect(other.hasAttribute('data-tm-form')).toBe(false)
      expect(sent).toEqual([])
    } finally {
      delete (navigator as unknown as Record<string, unknown>).doNotTrack
    }
  })

  it('TM.51 a window inside a form: the read that it waits for and its render error count on the window', async () => {
    const outer = form('<div id="modal"></div>')
    const stopOuter = telemetry('ranklist')(outer)
    // The ranklist starts the read of the scores; the window attaches before the answer arrives.
    let answer: (r: Response) => void = () => {}
    const pending = telemetryFetch(() => new Promise<Response>((resolve) => (answer = resolve)))('https://x.supabase.co/rest/v1/rpc/fn_fencer_scores_rolling', {})
    const stopInner = telemetry('drilldown', 'ranklist')(outer.querySelector('#modal') as HTMLElement)
    answer(new Response('[]', { status: 200 }))
    await pending
    renderError('drilldown')
    stopInner?.()
    stopOuter?.()
    const items = (f: string) => sent.filter((b) => b.form === f).flatMap((b) => b.items ?? [])
    expect(sent.find((b) => b.form === 'drilldown')).toMatchObject({ place: 'ranklist', views: 1 })
    expect(items('drilldown')).toEqual([
      { n: 'rpc-fn-fencer-scores-rolling', a: 'request', c: 1, ms: expect.any(Number), b: 0 },
      { n: 'render-error', a: 'error', c: 1 },
    ])
    expect(items('ranklist')).toEqual([])
  })

  it('TM.36 a form step counts on the open form (the registration steps)', () => {
    const root = form('<div></div>')
    const stop = telemetry('registration', 'register-page')(root)
    step('identity-check')
    vi.advanceTimersByTime(30_000)
    expect(sent.flatMap((b) => b.items ?? [])).toEqual([{ n: 'identity-check', a: 'step', c: 1 }])
    stop?.()
  })
})
