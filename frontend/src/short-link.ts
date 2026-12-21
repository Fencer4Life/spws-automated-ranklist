// FR-200 — the script of each WordPress Short page (/reg/, /lst/, /xml/, /rev/).
// Plan doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html,
// rev 4, signed 20 Dec 2026.
//
// The element build (vite.config.ce.ts) gives this file its own stable name,
// assets/short-link.js. It imports nothing: a Short page must stay small, and a
// shared chunk would tie it to main.ce.js.
//
// A Short page sends the browser on. It never takes an address from the link:
//   - an event ID must be digits; the event code comes from the database;
//   - a token must be 22 characters of base64url; it becomes the UUID again.
// The target is always register.html on the file host, or the XML page of the
// site. Only the database checks a token (fn_ftl_export_token_valid, the
// revenue key functions); this script checks the form of the value only.

export type ShortKind = 'reg' | 'lst' | 'xml' | 'rev'

const ID_FORM = /^[1-9][0-9]{0,9}$/
const KEY_FORM = /^[A-Za-z0-9_-]{22}$/
const LANGS = new Set(['pl', 'en'])

/** 22 characters of base64url back to the UUID. Null for a value of a wrong form. */
export function keyToUuid(key: string): string | null {
  if (!KEY_FORM.test(key)) return null
  let binary: string
  try {
    binary = atob(key.replace(/-/g, '+').replace(/_/g, '/') + '==')
  } catch {
    return null
  }
  if (binary.length !== 16) return null
  let hex = ''
  for (let i = 0; i < 16; i++) hex += binary.charCodeAt(i).toString(16).padStart(2, '0')
  // One UUID has one key: refuse a key whose unused last bits are not zero.
  const again = btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  if (again !== key) return null
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export interface TargetInput {
  kind: string
  search: string
  registerPage: string
  site: string
  findCode: (id: number) => Promise<string | null>
}

/** The address that the browser must open, or null when the link is not correct. */
export async function targetFor({ kind, search, registerPage, site, findCode }: TargetInput): Promise<string | null> {
  const params = new URLSearchParams(search)
  const lang = params.get('lang') ?? ''
  const langPart = LANGS.has(lang) ? `&lang=${lang}` : ''

  if (kind === 'xml') {
    const uuid = keyToUuid(params.get('k') ?? '')
    return uuid ? `${site}/pliki-zasilajace-xml-ftl/?k=${uuid}${langPart}` : null
  }
  if (kind !== 'reg' && kind !== 'lst' && kind !== 'rev') return null

  const evt = params.get('evt') ?? ''
  if (!ID_FORM.test(evt)) return null
  let uuid: string | null = null
  if (kind === 'rev') {
    uuid = keyToUuid(params.get('k') ?? '')
    if (!uuid) return null
  }
  const code = await findCode(Number(evt))
  if (!code) return null
  const base = `${registerPage}?event=${encodeURIComponent(code)}`
  if (kind === 'reg') return `${base}${langPart}`
  if (kind === 'lst') return `${base}&view=list${langPart}`
  return `${base}&view=revenue&k=${uuid}${langPart}`
}

type FetchFn = (url: string, init?: RequestInit) => Promise<Response>

/** Reads the event code of one PROD event ID from vw_calendar, with the anon key only. */
export function findCodeIn(supabaseUrl: string, anonKey: string, fetchFn: FetchFn) {
  return async (id: number): Promise<string | null> => {
    try {
      const res = await fetchFn(`${supabaseUrl}/rest/v1/vw_calendar?select=txt_code&id_event=eq.${id}&limit=1`, {
        headers: { apikey: anonKey, Accept: 'application/json' },
      })
      if (!res.ok) return null
      const rows: unknown = await res.json()
      const code = Array.isArray(rows) ? (rows[0] as { txt_code?: unknown } | undefined)?.txt_code : undefined
      return typeof code === 'string' && code !== '' ? code : null
    } catch {
      return null
    }
  }
}

export interface ShortLocation {
  search: string
  origin: string
  replace: (url: string) => void
}

/** Reads the settings of the page, then moves the browser or shows the line. */
export async function run(doc: Document, loc: ShortLocation, fetchFn: FetchFn): Promise<void> {
  const el = doc.getElementById('spws-short')
  if (!el) return
  const { kind = '', registerPage = '', supabaseUrl = '', supabaseKey = '' } = el.dataset
  const findCode = supabaseUrl && supabaseKey ? findCodeIn(supabaseUrl, supabaseKey, fetchFn) : async () => null
  const target = await targetFor({ kind, search: loc.search, registerPage, site: loc.origin, findCode })
  if (target) {
    loc.replace(target)
    return
  }
  const wait = el.querySelector<HTMLElement>('[data-short="wait"]')
  const none = el.querySelector<HTMLElement>('[data-short="none"]')
  if (wait) wait.hidden = true
  if (none) none.hidden = false
}

if (typeof document !== 'undefined' && document.getElementById('spws-short')) {
  void run(document, window.location, (url, init) => fetch(url, init))
}
