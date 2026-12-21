// FR-200 — the short links (plan
// doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html, rev 4,
// signed 20 Dec 2026).
//
// A short link opens a Short page on the association's own site. The Short page
// (src/short-link.ts) reads the event code of the ID and sends the browser on
// to register.html, so register.html and each old long link stay as they are.
//
// The ID in a short link is the PROD event ID: 45 of 109 events have a different
// id_event on CERT, so only the PROD Event form builds these links (D9).
//
// A token (the `k` of the XML download link and of the revenue forecast link) is
// a UUID. The short link holds the same 16 bytes in 22 characters of base64url,
// so the token keeps its strength (X2). src/short-link.ts turns it back.

export const SHORT_SITE = 'https://weteraniszermierki.pl'

const UUID_FORM = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

function validId(id: number | null | undefined): id is number {
  return typeof id === 'number' && Number.isInteger(id) && id > 0
}

/** The short link of the registration form: /reg/?evt=<PROD event ID>. */
export function shortRegistrationLink(id: number | null | undefined): string {
  return validId(id) ? `${SHORT_SITE}/reg/?evt=${id}` : ''
}

/** The short link of the entry list: /lst/?evt=<PROD event ID>. */
export function shortEntryListLink(id: number | null | undefined): string {
  return validId(id) ? `${SHORT_SITE}/lst/?evt=${id}` : ''
}

/** A UUID as 22 characters of base64url (the same 16 bytes). Empty for a value that is not a UUID. */
export function uuidToKey(uuid: string): string {
  if (!UUID_FORM.test(uuid)) return ''
  const hex = uuid.replace(/-/g, '')
  let binary = ''
  for (let i = 0; i < 32; i += 2) binary += String.fromCharCode(parseInt(hex.slice(i, i + 2), 16))
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/** The short XML download link: /xml/?k=<token in 22 characters>. */
export function shortXmlLink(token: string | null | undefined): string {
  const k = token ? uuidToKey(token) : ''
  return k ? `${SHORT_SITE}/xml/?k=${k}` : ''
}

/** The short revenue forecast link: /rev/?evt=<PROD event ID>&k=<token in 22 characters>. */
export function shortRevenueLink(id: number | null | undefined, token: string | null | undefined): string {
  const k = token ? uuidToKey(token) : ''
  return validId(id) && k ? `${SHORT_SITE}/rev/?evt=${id}&k=${k}` : ''
}

/** The link text without https://, for a poster, a message and the lines under a QR code. */
export function linkText(link: string): string {
  return link.replace(/^https:\/\//, '')
}
