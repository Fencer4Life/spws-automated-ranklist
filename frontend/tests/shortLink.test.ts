// SLINK.* and XLINK.* — the short links (plan
// doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html, rev 4).
//
// Two sides of one contract:
//   - src/lib/shortLink.ts builds the short links in the Event form;
//   - src/short-link.ts is the script of each WordPress Short page. It reads
//     the short link and gives the address that the browser must open.
// Each event ID, event code and token in this file is invented.
import { describe, it, expect, vi } from 'vitest'
import {
  SHORT_SITE,
  shortRegistrationLink,
  shortEntryListLink,
  shortXmlLink,
  shortRevenueLink,
  uuidToKey,
} from '../src/lib/shortLink'
import { keyToUuid, targetFor } from '../src/short-link'

const REGISTER = 'https://files.example/app/register.html'
const SITE = 'https://site.example'
const CODE = 'TEST1-2030-2031'
const UUID = '11111111-2222-4333-8444-555555555555'

function lookup(found: string | null) {
  return vi.fn(async (_id: number) => found)
}

describe('SLINK — the short links of the form and of the entry list', () => {
  it('SLINK.01: the form link holds the PROD event ID', () => {
    expect(SHORT_SITE).toBe('https://weteraniszermierki.pl')
    expect(shortRegistrationLink(87)).toBe('https://weteraniszermierki.pl/reg/?evt=87')
    expect(shortRegistrationLink(87)).toHaveLength(41)
  })

  it('SLINK.02: the entry list link holds the PROD event ID', () => {
    expect(shortEntryListLink(87)).toBe('https://weteraniszermierki.pl/lst/?evt=87')
  })

  it('SLINK.03: an event with no ID gives no link', () => {
    expect(shortRegistrationLink(null)).toBe('')
    expect(shortEntryListLink(undefined)).toBe('')
    expect(shortRegistrationLink(0)).toBe('')
  })

  it('SLINK.05: the Short page reads the code of the ID and opens register.html', async () => {
    const find = lookup(CODE)
    expect(await targetFor({ kind: 'reg', search: '?evt=87', registerPage: REGISTER, site: SITE, findCode: find }))
      .toBe(`${REGISTER}?event=${CODE}`)
    expect(find).toHaveBeenCalledWith(87)
    expect(await targetFor({ kind: 'lst', search: '?evt=87', registerPage: REGISTER, site: SITE, findCode: lookup(CODE) }))
      .toBe(`${REGISTER}?event=${CODE}&view=list`)
  })

  it('SLINK.05: the language of the link goes on, only pl or en', async () => {
    expect(await targetFor({ kind: 'reg', search: '?evt=87&lang=en', registerPage: REGISTER, site: SITE, findCode: lookup(CODE) }))
      .toBe(`${REGISTER}?event=${CODE}&lang=en`)
    expect(await targetFor({ kind: 'reg', search: '?evt=87&lang=xx', registerPage: REGISTER, site: SITE, findCode: lookup(CODE) }))
      .toBe(`${REGISTER}?event=${CODE}`)
  })

  it.each([
    'https://evil.example',
    '<script>alert(1)</script>',
    '87abc',
    '-87',
    '8.7',
    '',
    '0',
    '123456789012',
  ])('SLINK.06: a value that is not an ID (%s) reads nothing and opens nothing', async (value) => {
    const find = lookup(CODE)
    const search = `?evt=${encodeURIComponent(value)}`
    expect(await targetFor({ kind: 'reg', search, registerPage: REGISTER, site: SITE, findCode: find })).toBeNull()
    expect(find).not.toHaveBeenCalled()
  })

  it('SLINK.06: a link with no evt opens nothing', async () => {
    const find = lookup(CODE)
    expect(await targetFor({ kind: 'lst', search: '', registerPage: REGISTER, site: SITE, findCode: find })).toBeNull()
    expect(find).not.toHaveBeenCalled()
  })

  it('SLINK.08: an ID with no event opens nothing', async () => {
    expect(await targetFor({ kind: 'reg', search: '?evt=99999', registerPage: REGISTER, site: SITE, findCode: lookup(null) }))
      .toBeNull()
  })

  it('SLINK.06: a code from the database is written into the address with encodeURIComponent', async () => {
    expect(await targetFor({ kind: 'reg', search: '?evt=87', registerPage: REGISTER, site: SITE, findCode: lookup('A&B=C') }))
      .toBe(`${REGISTER}?event=A%26B%3DC`)
  })

  it('SLINK.06: an unknown kind of Short page opens nothing', async () => {
    expect(await targetFor({ kind: 'abc', search: '?evt=87', registerPage: REGISTER, site: SITE, findCode: lookup(CODE) }))
      .toBeNull()
  })
})

describe('XLINK — the links with a token', () => {
  it('XLINK.01: a UUID in 22 characters and back is the same UUID, for 1,000 random UUIDs', () => {
    for (let i = 0; i < 1000; i++) {
      const u = crypto.randomUUID()
      const k = uuidToKey(u)
      expect(k).toMatch(/^[A-Za-z0-9_-]{22}$/)
      expect(keyToUuid(k)).toBe(u)
    }
  })

  it('XLINK.01: an upper-case UUID gives the key of the lower-case UUID', () => {
    expect(uuidToKey(UUID.toUpperCase())).toBe(uuidToKey(UUID))
  })

  it('XLINK.01: a value that is not a UUID gives no key', () => {
    expect(uuidToKey('not-a-uuid')).toBe('')
    expect(uuidToKey('')).toBe('')
  })

  it('XLINK.01: the short XML download link and the short revenue forecast link', () => {
    const k = uuidToKey(UUID)
    expect(shortXmlLink(UUID)).toBe(`https://weteraniszermierki.pl/xml/?k=${k}`)
    expect(shortXmlLink(UUID)).toHaveLength(59)
    expect(shortRevenueLink(87, UUID)).toBe(`https://weteraniszermierki.pl/rev/?evt=87&k=${k}`)
    expect(shortRevenueLink(87, UUID)).toHaveLength(66)
    expect(shortRevenueLink(null, UUID)).toBe('')
    expect(shortRevenueLink(87, null)).toBe('')
  })

  it('XLINK.02: the Short page /xml/ opens the XML page with the UUID, and keeps the language', async () => {
    const k = uuidToKey(UUID)
    const find = lookup(CODE)
    expect(await targetFor({ kind: 'xml', search: `?k=${k}`, registerPage: REGISTER, site: SITE, findCode: find }))
      .toBe(`${SITE}/pliki-zasilajace-xml-ftl/?k=${UUID}`)
    expect(await targetFor({ kind: 'xml', search: `?k=${k}&lang=en`, registerPage: REGISTER, site: SITE, findCode: find }))
      .toBe(`${SITE}/pliki-zasilajace-xml-ftl/?k=${UUID}&lang=en`)
    // The Short page /xml/ never reads the database: the database checks the token.
    expect(find).not.toHaveBeenCalled()
  })

  it.each([
    'AAAAAAAAAAAAAAAAAAAAA',
    'AAAAAAAAAAAAAAAAAAAAAAA',
    'AAAAAAAAAAAAAAAAAAAA+A',
    'AAAAAAAAAAAAAAAAAAAA/A',
    UUID,
    'https://evil.example',
    '',
  ])('XLINK.03: the Short page /xml/ with a token of a wrong form (%s) opens nothing', async (value) => {
    const search = `?k=${encodeURIComponent(value)}`
    expect(await targetFor({ kind: 'xml', search, registerPage: REGISTER, site: SITE, findCode: lookup(CODE) })).toBeNull()
  })

  it('XLINK.06: the Short page /rev/ opens the revenue forecast of the event of the ID, with the UUID', async () => {
    const k = uuidToKey(UUID)
    const find = lookup(CODE)
    expect(await targetFor({ kind: 'rev', search: `?evt=87&k=${k}`, registerPage: REGISTER, site: SITE, findCode: find }))
      .toBe(`${REGISTER}?event=${CODE}&view=revenue&k=${UUID}`)
    expect(find).toHaveBeenCalledWith(87)
  })

  it('XLINK.06: the Short page /rev/ with no token or a wrong ID opens nothing', async () => {
    const k = uuidToKey(UUID)
    expect(await targetFor({ kind: 'rev', search: '?evt=87', registerPage: REGISTER, site: SITE, findCode: lookup(CODE) })).toBeNull()
    expect(await targetFor({ kind: 'rev', search: `?evt=x&k=${k}`, registerPage: REGISTER, site: SITE, findCode: lookup(CODE) })).toBeNull()
    expect(await targetFor({ kind: 'rev', search: `?evt=87&k=${k}`, registerPage: REGISTER, site: SITE, findCode: lookup(null) })).toBeNull()
  })
})

describe('SLINK — the script of the Short page on a page', () => {
  it('SLINK.05: findCodeIn reads one row of vw_calendar with the anon key only', async () => {
    const { findCodeIn } = await import('../src/short-link')
    const fetchFn = vi.fn(async (_u: string, _i?: RequestInit) => new Response(JSON.stringify([{ txt_code: CODE }]), { status: 200 }))
    const find = findCodeIn('https://db.example', 'anon-key-invented', fetchFn)
    expect(await find(87)).toBe(CODE)
    const [url, init] = fetchFn.mock.calls[0]
    expect(url).toBe('https://db.example/rest/v1/vw_calendar?select=txt_code&id_event=eq.87&limit=1')
    expect((init!.headers as Record<string, string>).apikey).toBe('anon-key-invented')
  })

  it('SLINK.08: findCodeIn gives null for no row, an error status or a network error', async () => {
    const { findCodeIn } = await import('../src/short-link')
    expect(await findCodeIn('https://db.example', 'k', async () => new Response('[]', { status: 200 }))(5)).toBeNull()
    expect(await findCodeIn('https://db.example', 'k', async () => new Response('x', { status: 500 }))(5)).toBeNull()
    expect(await findCodeIn('https://db.example', 'k', async () => { throw new Error('offline') })(5)).toBeNull()
  })

  function page(kind: string, search: string) {
    document.body.innerHTML = `<div id="spws-short" data-kind="${kind}" data-register-page="${REGISTER}"
      data-supabase-url="https://db.example" data-supabase-key="anon-key-invented">
      <p data-short="wait">Chwileczkę…</p><p data-short="none" hidden>Nie ma takiego linku.</p>
      <a data-short="calendar" href="/znajdz-zawody/">Kalendarz</a></div>`
    const replace = vi.fn()
    return { replace, loc: { search, origin: SITE, replace } }
  }

  it('SLINK.05: run() moves the browser with location.replace', async () => {
    const { run } = await import('../src/short-link')
    const { replace, loc } = page('reg', '?evt=87')
    const fetchFn = vi.fn(async () => new Response(JSON.stringify([{ txt_code: CODE }]), { status: 200 }))
    await run(document, loc, fetchFn)
    expect(replace).toHaveBeenCalledWith(`${REGISTER}?event=${CODE}`)
  })

  it('SLINK.06 / SLINK.08: run() shows the line and the calendar link, and moves nothing', async () => {
    const { run } = await import('../src/short-link')
    const { replace, loc } = page('reg', '?evt=https://evil.example')
    const fetchFn = vi.fn()
    await run(document, loc, fetchFn)
    expect(replace).not.toHaveBeenCalled()
    expect(fetchFn).not.toHaveBeenCalled()
    expect((document.querySelector('[data-short="none"]') as HTMLElement).hidden).toBe(false)
    expect((document.querySelector('[data-short="wait"]') as HTMLElement).hidden).toBe(true)
  })

  it('SLINK.06: run() does nothing on a page with no Short page settings', async () => {
    const { run } = await import('../src/short-link')
    document.body.innerHTML = '<p>other page</p>'
    const replace = vi.fn()
    await run(document, { search: '?evt=87', origin: SITE, replace }, vi.fn())
    expect(replace).not.toHaveBeenCalled()
  })
})

describe('SLINK.07 — the old long links', () => {
  it('SLINK.07: register.html still reads ?event= and &view=, so each old link opens as before', async () => {
    const { readFileSync } = await import('node:fs')
    const { join } = await import('node:path')
    const page = readFileSync(join(__dirname, '..', 'register.html'), 'utf8')
    expect(page).toContain("params.get('event')")
    expect(page).toContain("params.get('view')")
    expect(page).toContain("view === 'list' ? 'spws-entry-list'")
    expect(page).toContain("view === 'revenue' ? 'spws-revenue-report'")
  })
})

describe('SLINK.17 — a Short page and the switch of the event (rev 5, E4 A)', () => {
  it('SLINK.17: the script of a Short page does not read the switch, so both links always work', async () => {
    const { readFileSync } = await import('node:fs')
    const { join } = await import('node:path')
    const source = readFileSync(join(__dirname, '..', 'src', 'short-link.ts'), 'utf8')
    expect(source).not.toContain('bool_short_links')
    expect(source).toContain('select=txt_code&')
  })
})
