// TM.01–TM.24 — the plain part of the Telemetry module (no Svelte).
// ADR-126 (signed 2026-12-08), plan doc/plans/telemetry-implementation-plan-2026-12-08.html
// rev 4, release 3. The request body is the one that fn_telemetry_record takes
// (migration 20261210000002). Counts, never events: no cookie, no visitor id, no
// typed text (decision D4, rule R5).
import { describe, it, expect, vi } from 'vitest'
import {
  NAME_PATTERN,
  MAX_ITEMS,
  Counts,
  ClickRules,
  deviceOf,
  speedClass,
  requestName,
  namedTarget,
  sendBatches,
  MAX_URL_CHARS,
} from '../src/lib/telemetry/core'

describe('names and devices', () => {
  it('TM.01 a name is lower case, digits and hyphens, at most 40 characters', () => {
    expect(NAME_PATTERN.test('filter-weapon')).toBe(true)
    expect(NAME_PATTERN.test('Filter')).toBe(false)
    expect(NAME_PATTERN.test('jan kowalski')).toBe(false)
    expect(NAME_PATTERN.test('a'.repeat(41))).toBe(false)
  })

  it('TM.02 the device is phone below 768 pixels, else desktop', () => {
    expect(deviceOf(767)).toBe('phone')
    expect(deviceOf(768)).toBe('desktop')
  })

  it('TM.03 the speed classes follow the Core Web Vitals thresholds', () => {
    expect(speedClass('lcp', 2500)).toBe('good')
    expect(speedClass('lcp', 3000)).toBe('mid')
    expect(speedClass('lcp', 4001)).toBe('poor')
    expect(speedClass('inp', 200)).toBe('good')
    expect(speedClass('inp', 501)).toBe('poor')
    expect(speedClass('cls', 0.1)).toBe('good')
    expect(speedClass('cls', 0.2)).toBe('mid')
    expect(speedClass('cls', 0.26)).toBe('poor')
  })
})

describe('the counts in memory', () => {
  it('TM.04 nothing counted gives no batch', () => {
    expect(new Counts('ranklist', 'page', 'desktop').take()).toEqual([])
  })

  it('TM.05 a view gives views 1 with the form, the place and the device', () => {
    const c = new Counts('ranklist', 'wordpress', 'phone')
    c.view()
    expect(c.take()).toEqual([{ form: 'ranklist', place: 'wordpress', device: 'phone', views: 1 }])
  })

  it('TM.06 two uses of one name are one item with the count 2', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.use('filter-weapon')
    c.use('filter-weapon')
    expect(c.take()[0].items).toEqual([{ n: 'filter-weapon', a: 'use', c: 2 }])
  })

  it('TM.07 one name with two actions is two items', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.use('column-title', 'dead')
    c.use('filter-weapon')
    expect(c.take()[0].items).toEqual([
      { n: 'column-title', a: 'dead', c: 1 },
      { n: 'filter-weapon', a: 'use', c: 1 },
    ])
  })

  it('TM.08 a request adds its milliseconds and bytes', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.use('rpc-fn-ranking-full', 'request', { ms: 120.4, b: 2048 })
    c.use('rpc-fn-ranking-full', 'request', { ms: 80, b: 1000 })
    expect(c.take()[0].items).toEqual([{ n: 'rpc-fn-ranking-full', a: 'request', c: 2, ms: 200, b: 3048 }])
  })

  it('TM.09 a name that breaks the pattern is dropped, never sent', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.use('Jan Kowalski')
    c.use('row-1982')
    expect(c.take()).toEqual([{ form: 'ranklist', place: 'page', device: 'desktop', items: [{ n: 'row-1982', a: 'use', c: 1 }] }])
  })

  it('TM.10 a view that ends with no action counts as a view with no action', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.view()
    c.closeView()
    expect(c.take()[0]).toMatchObject({ views: 1, noaction: 1 })
  })

  it('TM.11 a view with a use is not a view with no action', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.view()
    c.use('filter-weapon')
    c.closeView()
    expect(c.take()[0].noaction).toBeUndefined()
  })

  it('TM.12 a click on an area alone does not make the view active', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.view()
    c.use('column-title', 'dead')
    c.closeView()
    expect(c.take()[0]).toMatchObject({ views: 1, noaction: 1 })
  })

  it('TM.13 the speed of a view goes into the batch as one class for each metric', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.view()
    c.speed('lcp', 1800)
    c.speed('cls', 0.3)
    expect(c.take()[0].speed).toEqual({ lcp: 'good', cls: 'poor' })
  })

  it('TM.14 take empties the counts', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    c.use('filter-weapon')
    c.take()
    expect(c.take()).toEqual([])
  })

  it('TM.15 more than 100 items go in more than one batch', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    for (let i = 0; i < 130; i++) c.use(`el-${i}`)
    const batches = c.take()
    expect(batches).toHaveLength(2)
    expect(batches[0].items).toHaveLength(MAX_ITEMS)
    expect(batches[1].items).toHaveLength(30)
  })

  it('TM.16 one item never passes 1,000: the rest goes in a second item of the same name', () => {
    const c = new Counts('ranklist', 'page', 'desktop')
    for (let i = 0; i < 1200; i++) c.use('next-page')
    const batches = c.take()
    expect(batches).toHaveLength(1)
    expect(batches[0].items?.map((i) => i.c)).toEqual([1000, 200])
  })
})

describe('the click rules', () => {
  function el(html: string): HTMLElement {
    const root = document.createElement('div')
    root.innerHTML = html
    document.body.appendChild(root)
    return root
  }

  it('TM.17 the named element is the nearest data-tm above the target, inside the root', () => {
    const root = el('<div data-tm="outside-root"><section id="r"><button data-tm="filter-weapon"><span id="t">E</span></button></section></div>')
    const formRoot = root.querySelector('#r') as HTMLElement
    const target = root.querySelector('#t') as HTMLElement
    const ev = new MouseEvent('click', { bubbles: true, composed: true })
    let found: HTMLElement | null = null
    formRoot.addEventListener('click', (e) => (found = namedTarget(e, formRoot)))
    target.dispatchEvent(ev)
    expect(found!.dataset.tm).toBe('filter-weapon')
  })

  it('TM.18 nothing named inside the root gives null (no name from outside the form)', () => {
    const outside = document.createElement('div')
    outside.dataset.tm = 'outside'
    const formRoot = document.createElement('section')
    const text = document.createElement('p')
    text.textContent = 'text'
    formRoot.appendChild(text)
    outside.appendChild(formRoot)
    document.body.appendChild(outside)
    let found: HTMLElement | null | undefined
    formRoot.addEventListener('click', (e) => (found = namedTarget(e, formRoot)))
    text.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    expect(found).toBeNull()
  })

  it('TM.19 a click on a control is a use', () => {
    const r = new ClickRules(() => 0)
    const b = el('<button data-tm="filter-weapon">x</button>').firstElementChild as HTMLElement
    expect(r.classify(b)).toEqual([{ n: 'filter-weapon', a: 'use' }])
  })

  it('TM.20 a click on an area is a click with no action (dead, decision C1)', () => {
    const r = new ClickRules(() => 0)
    const th = el('<span data-tm="column-title" data-tm-kind="area">Pts</span>').firstElementChild as HTMLElement
    expect(r.classify(th)).toEqual([{ n: 'column-title', a: 'dead' }])
  })

  it('TM.21 an element marked data-tm-skip counts nothing', () => {
    const r = new ClickRules(() => 0)
    const s = el('<button data-tm="x" data-tm-skip="admin only">x</button>').firstElementChild as HTMLElement
    expect(r.classify(s)).toEqual([])
  })

  it('TM.22 the third click on one name within 1 second is also a rage click', () => {
    let now = 0
    const r = new ClickRules(() => now)
    const b = el('<button data-tm="next-page">x</button>').firstElementChild as HTMLElement
    r.classify(b)
    now = 300
    r.classify(b)
    now = 600
    expect(r.classify(b)).toEqual([
      { n: 'next-page', a: 'use' },
      { n: 'next-page', a: 'rage' },
    ])
    now = 2000
    expect(r.classify(b)).toEqual([{ n: 'next-page', a: 'use' }])
  })
})

describe('the requests and the send', () => {
  it('TM.24b a batch whose address is longer than MAX_URL_CHARS goes in two or more addresses, and no count is lost', () => {
    const fetchSpy = vi.fn().mockResolvedValue(new Response('', { status: 200 }))
    const items = Array.from({ length: 100 }, (_, i) => ({ n: `element-name-number-${i}`, a: 'use' as const, c: 7, ms: 1234, b: 56789 }))
    sendBatches([{ form: 'ranklist', place: 'page', device: 'desktop', views: 2, items }], { url: 'https://x.supabase.co', key: 'k', fetch: fetchSpy })
    const urls = fetchSpy.mock.calls.map((c) => c[0] as string)
    expect(urls.length).toBeGreaterThan(1)
    for (const url of urls) expect(url.length).toBeLessThanOrEqual(MAX_URL_CHARS)
    const parts = urls.map((url) => JSON.parse(new URL(url).searchParams.get('p_d') ?? ''))
    expect(parts.flatMap((p) => p.items ?? [])).toEqual(items)
    expect(parts.reduce((n, p) => n + (p.views ?? 0), 0)).toBe(2)
    for (const p of parts) expect(p).toMatchObject({ form: 'ranklist', place: 'page', device: 'desktop' })
  })

  it('TM.23 a request to the database gets a fixed name, never data; the telemetry write is not counted', () => {
    expect(requestName('https://x.supabase.co/rest/v1/rpc/fn_ranking_full')).toBe('rpc-fn-ranking-full')
    expect(requestName('https://x.supabase.co/rest/v1/vw_calendar?select=*&id_event=eq.58')).toBe('read-vw-calendar')
    expect(requestName('https://x.supabase.co/rest/v1/rpc/fn_telemetry_record')).toBeNull()
    expect(requestName('https://x.supabase.co/rest/v1/rpc/fn_telemetry_ping?p_d=%7B%7D')).toBeNull()
    expect(requestName('https://example.org/other')).toBeNull()
  })

  it('TM.24 the send reads fn_telemetry_ping with GET and the batch in the address, with keepalive, and never throws: a read writes nothing', async () => {
    const fetchSpy = vi.fn().mockResolvedValue(new Response('', { status: 200 }))
    sendBatches([{ form: 'ranklist', place: 'page', device: 'desktop', views: 1 }], {
      url: 'https://x.supabase.co',
      key: 'anon-key',
      fetch: fetchSpy,
    })
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    const u = new URL(url)
    expect(u.origin + u.pathname).toBe('https://x.supabase.co/rest/v1/rpc/fn_telemetry_ping')
    expect(JSON.parse(u.searchParams.get('p_d') ?? '')).toEqual({ form: 'ranklist', place: 'page', device: 'desktop', views: 1 })
    expect(init.method).toBe('GET')
    expect(init.body).toBeUndefined()
    expect(init.keepalive).toBe(true)
    expect(init.headers.apikey).toBe('anon-key')
    const broken = vi.fn().mockImplementation(() => {
      throw new Error('offline')
    })
    expect(() => sendBatches([{ form: 'f', place: 'p', device: 'phone', views: 1 }], { url: 'u', key: 'k', fetch: broken })).not.toThrow()
  })
})
