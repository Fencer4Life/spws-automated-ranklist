// TM.43–TM.44 — the read counts of a page of text, and the page script of the
// two plain pages (rule R2: "A plain HTML page gets the page script from the
// generator"). ADR-126 (signed 2026-12-08), plan rev 4, release 3; names page rev 3.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { telemetry, configureTelemetry, resetTelemetry } from '../src/lib/telemetry/attach'
import { watchRead } from '../src/lib/telemetry/read'
import { start } from '../src/lib/telemetry/page'
import { PAGES, pageNames } from '../src/lib/telemetry/pages'
import { FORMS } from '../src/lib/telemetry/registry'

type Sent = { form: string; items?: { n: string; a: string; c: number }[] }
let sent: Sent[] = []

function add(tag: string, attrs: Record<string, string> = {}, parent: HTMLElement = document.body): HTMLElement {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v)
  parent.appendChild(el)
  return el
}
const items = () => sent.flatMap((b) => b.items ?? [])

// A stand-in for the browser's IntersectionObserver: the test says when an element shows.
let observed: { el: Element; cb: IntersectionObserverCallback; io: unknown }[] = []
class FakeObserver {
  constructor(private cb: IntersectionObserverCallback) {}
  observe(el: Element) {
    observed.push({ el, cb: this.cb, io: this })
  }
  unobserve(el: Element) {
    observed = observed.filter((o) => o.el !== el)
  }
  disconnect() {
    observed = observed.filter((o) => o.io !== this)
  }
}
function show(el: Element) {
  for (const o of observed.filter((x) => x.el === el)) {
    o.cb([{ isIntersecting: true, target: el } as IntersectionObserverEntry], o.io as IntersectionObserver)
  }
}

beforeEach(() => {
  sent = []
  observed = []
  vi.stubGlobal('IntersectionObserver', FakeObserver)
  vi.stubGlobal('fetch', vi.fn((u: string) => {
    sent.push(JSON.parse(new URL(u).searchParams.get('p_d') ?? 'null'))
    return Promise.resolve(new Response('', { status: 200 }))
  }))
})
afterEach(() => {
  resetTelemetry()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('a page of text and the plain pages', () => {
  it('TM.43 the middle and the end of a text count one time each, as a use of read-half and read-end', () => {
    configureTelemetry({ url: 'https://x.supabase.co', key: 'k' })
    const root = add('article')
    const stop = telemetry('rules')(root)
    const stopRead = watchRead(root, 'rules', [add('p', {}, root), add('p', {}, root)])
    const [half, end] = observed.map((o) => o.el)
    show(half)
    show(half)
    show(end)
    stopRead()
    stop?.()
    expect(items()).toEqual([
      { n: 'read-half', a: 'use', c: 1 },
      { n: 'read-end', a: 'use', c: 1 },
    ])
  })

  it('TM.44 the page script names the controls of a plain page and counts them on the form of the page', () => {
    add('div', { id: 'spws-env', 'data-supabase-cert-url': 'https://x.supabase.co/', 'data-supabase-cert-key': 'k', 'data-supabase-prod-url': '', 'data-supabase-prod-key': '' })
    const input = add('input', { id: 'participants' })
    const first = add('summary', {}, add('details', { class: 'fold section' }))
    const second = add('summary', {}, add('details', { class: 'fold section' }))
    const result = add('div', { class: 'result' })
    start({ form: 'calculator', ...PAGES.calculator })
    expect(input.dataset.tm).toBe('participants')
    expect([first.dataset.tm, second.dataset.tm]).toEqual(['fold-joined-steps', 'fold-in-short'])
    expect([result.dataset.tm, result.dataset.tmKind]).toEqual(['result-box', 'area'])
    input.dispatchEvent(new Event('change', { bubbles: true }))
    result.click()
    window.dispatchEvent(new Event('pagehide'))
    expect(sent[0].form).toBe('calculator')
    expect(items()).toEqual([
      { n: 'participants', a: 'use', c: 1 },
      { n: 'result-box', a: 'dead', c: 1 },
    ])
  })

  it('TM.44b with no database address in the page, the page script names the controls and sends nothing', () => {
    const input = add('input', { id: 'place' })
    expect(() => start({ form: 'table', ...PAGES.table })).not.toThrow()
    expect(input.dataset.tm).toBe('place')
    input.dispatchEvent(new Event('change', { bubbles: true }))
    window.dispatchEvent(new Event('pagehide'))
    expect(sent).toEqual([])
  })

  it('TM.44d in the heat map of the dashboard (data-tm-off on the page), the page script names the controls and sends nothing', () => {
    // ADR-126 release 5: the dashboard shows the page in a frame with its database address, for its season data
    add('div', { id: 'spws-env', 'data-supabase-cert-url': 'https://x.supabase.co/', 'data-supabase-cert-key': 'k' })
    document.documentElement.setAttribute('data-tm-off', '')
    try {
      const input = add('input', { id: 'participants' })
      start({ form: 'calculator', ...PAGES.calculator })
      expect(input.dataset.tm).toBe('participants')
      input.dispatchEvent(new Event('change', { bubbles: true }))
      window.dispatchEvent(new Event('pagehide'))
      expect(sent).toEqual([])
    } finally {
      document.documentElement.removeAttribute('data-tm-off')
    }
  })

  it('TM.44c the Form registry lists exactly the names of each plain page', () => {
    for (const id of ['calculator', 'table'] as const) {
      expect(FORMS.find((f) => f.id === id)?.extra).toEqual(pageNames(PAGES[id]))
    }
    expect(pageNames(PAGES.table)).toContain('read-end')
    expect(pageNames(PAGES.calculator)).not.toContain('read-end')
  })
})
