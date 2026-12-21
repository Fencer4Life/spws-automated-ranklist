// FR-202, FR-203 — the content of the invitation letter („komunikat organizatora”)
// as ready parts (plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html,
// rev 2, signed 21 Dec 2026; ADR-133).
//
// The letter is a proposal. The organizer takes the Word file, single parts or
// nothing, and the own letter of the organizer has priority. Thus this module
// makes each part from the event data alone, and stores nothing.
//
// One module gives the same parts to the Letter page, the Parts page and the Word
// file, so the three never disagree. It imports no component and no QR library.

import { tIn, type Locale } from './locale.svelte'
import { shortRegistrationLink, shortEntryListLink } from './shortLink'
import type { WeaponType } from './types'

/** The event fields that the letter reads. Each one is a column of vw_calendar. */
export interface LetterEvent {
  id_event: number
  txt_code: string
  txt_name: string | null
  txt_location: string | null
  txt_venue_address: string | null
  dt_start: string | null
  dt_end: string | null
  arr_weapons: WeaponType[]
  num_entry_fee: number | null
  num_entry_fee_2w?: number | null
  num_entry_fee_3w?: number | null
  txt_entry_fee_currency: string | null
  dt_registration_deadline: string | null
  url_registration: string | null
  url_entry_list?: string | null
  url_invitation: string | null
  bool_use_spws_registration?: boolean
  txt_payee?: string | null
  txt_iban?: string | null
  txt_organizer_email?: string | null
  txt_organizer_code?: string | null
}

export type LetterEnv = 'PROD' | 'CERT'

export interface LetterLinks {
  /** The link of the registration form, or '' when the event has none. */
  registration: string
  /** The link of the entry list, or '' when the event has none. */
  entryList: string
  /** The Google Maps link of the place, or '' when the event has no place. */
  map: string
}

export type PartId =
  | 'qr-reg' | 'qr-lst' | 'qr-map'
  | 'when-where' | 'fee' | 'entries' | 'payment' | 'schedule' | 'rules'

export interface LetterPart {
  id: PartId
  kind: 'qr' | 'text'
  title: string
  /** One or two short lines for the card of the Parts page. */
  summary: string
  /** Plain text, for a chat message. A QR part has its link here. */
  text: string
  /** Formatted text, for a paste into Word. */
  html: string
  /** The link that a QR part holds. */
  link?: string
}

export interface ScheduleLine {
  date: string
  weapons: WeaponType[]
  /** A proposed start time, for example '9:00'. A line with no time shows „[godz.]”. */
  time?: string
}

const WEAPON_ORDER: WeaponType[] = ['EPEE', 'FOIL', 'SABRE']
const PPW = /^PPW(\d+)-/
const MPW = /^MPW-/
const SEASON = /-(\d{4})-(\d{4})$/
const DAY_MS = 86_400_000

const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

const intlLocale = (locale: Locale) => (locale === 'pl' ? 'pl-PL' : 'en-GB')

function utcDate(iso: string): Date {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`)
}

function fmt(iso: string, locale: Locale, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat(intlLocale(locale), { timeZone: 'UTC', ...options }).format(utcDate(iso))
}

/** „25 stycznia 2032”. */
export function longDate(iso: string, locale: Locale): string {
  return fmt(iso, locale, { day: 'numeric', month: 'long', year: 'numeric' })
}

/** „25 stycznia”: the day and the month, for a button. */
export function dayMonth(iso: string, locale: Locale): string {
  return fmt(iso, locale, { day: 'numeric', month: 'long' })
}

/** „24–25 stycznia 2032”, „31 stycznia – 1 lutego 2032”, or one date. */
export function dateRange(start: string | null, end: string | null, locale: Locale): string {
  if (!start) return ''
  if (!end || end.slice(0, 10) === start.slice(0, 10)) return longDate(start, locale)
  const [a, b] = [utcDate(start), utcDate(end)]
  if (a.getUTCFullYear() !== b.getUTCFullYear()) return `${longDate(start, locale)} – ${longDate(end, locale)}`
  if (a.getUTCMonth() !== b.getUTCMonth()) return `${dayMonth(start, locale)} – ${longDate(end, locale)}`
  return `${a.getUTCDate()}–${longDate(end, locale)}`
}

function weekday(iso: string, locale: Locale): string {
  return fmt(iso, locale, { weekday: 'long' })
}

/** „sobota–niedziela”, or one weekday. */
export function weekdayRange(start: string | null, end: string | null, locale: Locale): string {
  if (!start) return ''
  if (!end || end.slice(0, 10) === start.slice(0, 10)) return weekday(start, locale)
  return `${weekday(start, locale)}–${weekday(end, locale)}`
}

/** The weapons of an event in the sequence epee, foil, sabre. An event with no weapons has all weapons. */
export function letterWeapons(event: Pick<LetterEvent, 'arr_weapons'>): WeaponType[] {
  const own = WEAPON_ORDER.filter((w) => (event.arr_weapons ?? []).includes(w))
  return own.length > 0 ? own : [...WEAPON_ORDER]
}

export function weaponName(weapon: WeaponType, locale: Locale): string {
  return tIn(locale, `letter_weapon_${weapon.toLowerCase()}`)
}

/**
 * The full name of an event (the user, 21 Dec 2026: "always give full names no code
 * repeat"). A stored name that differs from the code stays. A name that is empty or
 * equal to the code gives „3 Puchar Polski Weteranów” or „Mistrzostwa Polski
 * Weteranów” from the code. A code that this function does not know gives the code.
 */
export function eventFullName(code: string, name: string | null | undefined, locale: Locale): string {
  const stored = (name ?? '').trim()
  if (stored !== '' && stored.toLowerCase() !== code.trim().toLowerCase()) return stored
  const ppw = PPW.exec(code)
  if (ppw) return tIn(locale, 'letter_name_ppw', { n: Number(ppw[1]) })
  if (MPW.test(code)) return tIn(locale, 'letter_name_mpw')
  return code
}

/** „Miastowo, ul. Testowa 15”. An address that names the city already stays as it is. */
export function placeLine(city: string | null | undefined, address: string | null | undefined): string {
  const c = (city ?? '').trim()
  const a = (address ?? '').trim()
  if (c && a) return a.toLowerCase().includes(c.toLowerCase()) ? a : `${c}, ${a}`
  return c || a
}

/** The Google Maps search link of the place. It needs no key and no account. */
export function mapLink(city: string | null | undefined, address: string | null | undefined): string {
  const c = (city ?? '').trim()
  const a = (address ?? '').trim()
  const query = c && a ? (a.toLowerCase().includes(c.toLowerCase()) ? a : `${a}, ${c}`) : c || a
  return query ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}` : ''
}

/**
 * The links of the letter: the stored links of the event, in each environment. The
 * Word file, the Parts page and the Letter page use them (the user, 21 Dec 2026:
 * "use LONG urls in the Word file and Parts page. In case weteraniszermieki.pl is
 * down, we would count on github high availability reputation").
 */
export function letterLinks(event: LetterEvent): LetterLinks {
  return {
    registration: event.url_registration ?? '',
    entryList: event.url_entry_list ?? '',
    map: mapLink(event.txt_location, event.txt_venue_address),
  }
}

/**
 * The links of the post for Facebook. On PROD they are the short links of an event
 * with our registration, with no look at the switch of the event (the user, 21 Dec
 * 2026: "always use short urls on PROD, assume the switch is on"). A short link
 * holds the PROD event ID, so each other environment keeps the stored links. An
 * event with the registration of the organizer keeps the link of the organizer.
 */
export function postLinks(event: LetterEvent, env: LetterEnv): LetterLinks {
  const links = letterLinks(event)
  if (env !== 'PROD' || event.bool_use_spws_registration !== true) return links
  return {
    ...links,
    registration: shortRegistrationLink(event.id_event),
    entryList: links.entryList ? shortEntryListLink(event.id_event) : '',
  }
}

export function letterPageLink(registerPage: string, code: string): string {
  return `${registerPage}?event=${encodeURIComponent(code)}&view=letter`
}

/** The link of the Parts page. It holds the letter key of the event (FR-205). */
export function partsPageLink(registerPage: string, code: string, key: string): string {
  return `${registerPage}?event=${encodeURIComponent(code)}&view=parts&k=${encodeURIComponent(key)}`
}

/** True when the link is the Letter page of this event, in its long form. */
export function isLetterPageLink(link: string | null | undefined, code: string): boolean {
  if (!link) return false
  return link.includes('view=letter') && link.includes(`event=${encodeURIComponent(code)}`)
}

/**
 * The proposed schedule (the user, 21 Dec 2026: "epee on Saturday, foil and sabre on
 * Sunday"). Two days and three weapons: epee on day 1, sabre at 9:00 and foil at
 * 12:00 on day 2, each in its own line (the user, 21 Dec 2026: "lets separate foil
 * and sabre. make sabre start at 9 AM foil start at 12"; plan rev 4, T1 to T3 = A).
 * Two days and two weapons: one weapon each day. Each other case: one line. Only
 * the two lines of day 2 have a time.
 */
export function scheduleProposal(event: Pick<LetterEvent, 'dt_start' | 'dt_end' | 'arr_weapons'>): ScheduleLine[] {
  if (!event.dt_start) return []
  const start = event.dt_start.slice(0, 10)
  const end = (event.dt_end ?? event.dt_start).slice(0, 10)
  const days = Math.round((utcDate(end).getTime() - utcDate(start).getTime()) / DAY_MS) + 1
  const weapons = letterWeapons(event)
  if (days === 2 && weapons.length === 3) {
    return [
      { date: start, weapons: ['EPEE'] },
      { date: end, weapons: ['SABRE'], time: '9:00' },
      { date: end, weapons: ['FOIL'], time: '12:00' },
    ]
  }
  if (days === 2 && weapons.length === 2) {
    return [{ date: start, weapons: [weapons[0]] }, { date: end, weapons: [weapons[1]] }]
  }
  return [{ date: start, weapons }]
}

/** One row of the schedule table. `fixed` is false when the time is the place „[godz.]”. */
export interface ScheduleRow {
  day: string
  time: string
  weapons: string
  fixed: boolean
}

/** The rows of the proposed schedule as text, for the Parts page and the Word file. */
export function scheduleRows(
  event: Pick<LetterEvent, 'dt_start' | 'dt_end' | 'arr_weapons'>,
  locale: Locale,
): ScheduleRow[] {
  return scheduleProposal(event).map((line) => {
    const d = utcDate(line.date)
    return {
      day: `${weekday(line.date, locale)} ${d.getUTCDate()}.${String(d.getUTCMonth() + 1).padStart(2, '0')}`,
      time: line.time ?? tIn(locale, 'letter_schedule_time'),
      weapons: line.weapons.map((w) => weaponName(w, locale)).join(', '),
      fixed: line.time != null,
    }
  })
}

function money(value: number, currency: string | null, locale: Locale): string {
  const code = (currency ?? 'PLN').trim() || 'PLN'
  const amount = Number.isInteger(value) ? String(value) : value.toFixed(2)
  return `${amount} ${code === 'PLN' && locale === 'pl' ? 'zł' : code}`
}

/** The fee lines that the event has: one weapon, then two and three when the event has those weapons. */
export function feeLines(event: LetterEvent, locale: Locale): { label: string; amount: string }[] {
  if (event.num_entry_fee == null) return []
  const count = letterWeapons(event).length
  const tiers: [number | null | undefined, number][] = [
    [event.num_entry_fee, 1], [event.num_entry_fee_2w, 2], [event.num_entry_fee_3w, 3],
  ]
  return tiers
    .filter(([value, n]) => value != null && n <= count)
    .map(([value, n]) => ({
      label: tIn(locale, `letter_fee_${n}`),
      amount: money(value as number, event.txt_entry_fee_currency, locale),
    }))
}

const anchor = (link: string, label = link) => `<a href="${esc(link)}">${esc(label)}</a>`
const heading = (title: string) => `<p><strong>${esc(title)}</strong></p>`

function season(code: string): string {
  const m = SEASON.exec(code)
  return m ? `${m[1]}/${m[2]}` : ''
}

/** The parts of the letter, in the sequence of the Parts page. A part with no data is not in the list. */
export function letterParts(event: LetterEvent, links: LetterLinks, locale: Locale): LetterPart[] {
  const tr = (key: string, vars?: Record<string, string | number>) => tIn(locale, key, vars)
  const parts: LetterPart[] = []
  const linkText = (link: string) => link.replace(/^https?:\/\//, '')

  const qr = (id: PartId, title: string, link: string, summary = linkText(link)) => {
    if (link) parts.push({ id, kind: 'qr', title, summary, text: link, html: anchor(link), link })
  }
  qr('qr-reg', tr('letter_part_qr_reg'), links.registration)
  qr('qr-lst', tr('letter_part_qr_lst'), links.entryList)
  const place = placeLine(event.txt_location, event.txt_venue_address)
  qr('qr-map', tr('letter_part_qr_map'), links.map, `${tr('letter_map_name')} · ${place}`)

  if (event.dt_start || place) {
    const title = tr('letter_part_when_where')
    const dates = dateRange(event.dt_start, event.dt_end, locale)
    const days = weekdayRange(event.dt_start, event.dt_end, locale)
    const when = dates ? `${dates} (${days})` : ''
    const lines = [when, place].filter((l) => l !== '')
    parts.push({
      id: 'when-where',
      kind: 'text',
      title,
      summary: lines.join('\n'),
      text: [title, ...lines, links.map].filter((l) => l !== '').join('\n'),
      html: heading(title) +
        `<p>${[
          when ? `<strong>${esc(dates)}</strong> (${esc(days)})` : '',
          esc(place),
          links.map ? anchor(links.map, tr('letter_map_show')) : '',
        ].filter((l) => l !== '').join('<br>')}</p>`,
    })
  }

  const fees = feeLines(event, locale)
  if (fees.length > 0) {
    const title = tr('letter_part_fee')
    parts.push({
      id: 'fee',
      kind: 'text',
      title,
      summary: fees.map((f) => `${f.label} ${f.amount}`).join(' · '),
      text: [title, ...fees.map((f) => `${f.label}: ${f.amount}`)].join('\n'),
      html: heading(title) +
        `<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse">${fees
          .map((f) => `<tr><td>${esc(f.label)}</td><td><strong>${esc(f.amount)}</strong></td></tr>`)
          .join('')}</table>`,
    })
  }

  const deadline = event.dt_registration_deadline
  if (deadline || links.registration || links.entryList) {
    const title = tr('letter_part_entries')
    const until = deadline ? tr('letter_entries_until', { date: longDate(deadline, locale) }) : ''
    const text = [
      title,
      until,
      links.registration ? tr('letter_entries_form', { link: links.registration }) : '',
      links.entryList ? tr('letter_entries_list', { link: links.entryList }) : '',
      links.registration ? tr('letter_entries_current') : '',
    ].filter((l) => l !== '')
    const html = [
      until ? `<strong>${esc(until)}</strong>` : '',
      links.registration ? tr('letter_entries_form', { link: anchor(links.registration, linkText(links.registration)) }) : '',
      links.entryList ? tr('letter_entries_list', { link: anchor(links.entryList, linkText(links.entryList)) }) : '',
      links.registration ? esc(tr('letter_entries_current')) : '',
    ].filter((l) => l !== '')
    parts.push({
      id: 'entries',
      kind: 'text',
      title,
      summary: [until, links.registration ? tr('letter_entries_summary_form') : '', links.entryList ? tr('letter_entries_summary_list') : '']
        .filter((l) => l !== '').join(' · '),
      text: text.join('\n'),
      html: heading(title) + `<p>${html.join('<br>')}</p>`,
    })
  }

  const payee = (event.txt_payee ?? '').trim()
  const iban = (event.txt_iban ?? '').trim()
  if (payee || iban) {
    const title = tr('letter_part_payment')
    const lines = [
      payee ? tr('letter_pay_payee', { v: payee }) : '',
      iban ? tr('letter_pay_iban', { v: iban }) : '',
      tr('letter_pay_title'),
    ].filter((l) => l !== '')
    parts.push({
      id: 'payment',
      kind: 'text',
      title,
      summary: tr('letter_pay_summary'),
      text: [title, ...lines].join('\n'),
      html: heading(title) + `<p>${lines.map(esc).join('<br>')}</p>`,
    })
  }

  const rows = scheduleRows(event, locale)
  if (rows.length > 0) {
    const title = tr('letter_part_schedule')
    parts.push({
      id: 'schedule',
      kind: 'text',
      title,
      summary: rows.map((r) => `${r.day}: ${r.weapons}${r.fixed ? ` ${r.time}` : ''}`).join(' · '),
      text: [title, ...rows.map((r) => `${r.day}: ${r.weapons}, ${r.time}`)].join('\n'),
      html: heading(title) +
        `<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse">${rows
          .map((r) => `<tr><td>${esc(r.day)}</td><td>${esc(r.time)}</td><td><strong>${esc(r.weapons)}</strong></td></tr>`)
          .join('')}</table>`,
    })
  }

  {
    const title = tr('letter_part_rules')
    const own = PPW.test(event.txt_code) || MPW.test(event.txt_code)
    const lines = [
      own ? tr('letter_rules_spws') : '',
      own && season(event.txt_code) ? tr('letter_rules_age', { season: season(event.txt_code) }) : '',
      tr('letter_rules_confirm'),
    ].filter((l) => l !== '')
    parts.push({
      id: 'rules',
      kind: 'text',
      title,
      summary: tr('letter_rules_summary'),
      text: [title, ...lines].join('\n'),
      html: heading(title) + `<p>${lines.map(esc).join('<br>')}</p>`,
    })
  }

  return parts
}

/** The text of all text parts, with the name and the code first: „Kopiuj cały tekst”. */
export function letterFullText(event: LetterEvent, parts: LetterPart[], locale: Locale): { text: string; html: string } {
  const name = eventFullName(event.txt_code, event.txt_name, locale)
  const texts = parts.filter((p) => p.kind === 'text')
  return {
    text: [`${name}\n${event.txt_code}`, ...texts.map((p) => p.text)].join('\n\n'),
    html: `<h2>${esc(name)}</h2><p>${esc(event.txt_code)}</p>` + texts.map((p) => p.html).join(''),
  }
}

/**
 * The ready post for Facebook (FR-206; plan rev 4, F1 to F3 = A). A post takes only
 * plain text: no bold text and no table, but it keeps line breaks. So each fact is
 * one line with one mark. The post leaves out the payment account, the rules and
 * the proposed schedule: they are behind the link. A fact with no data has no line.
 */
export function letterPost(event: LetterEvent, links: LetterLinks, locale: Locale): string {
  const tr = (key: string, vars?: Record<string, string>) => tIn(locale, key, vars)
  const dates = dateRange(event.dt_start, event.dt_end, locale)
  const place = placeLine(event.txt_location, event.txt_venue_address)
  const fees = feeLines(event, locale)
  const deadline = event.dt_registration_deadline ? dayMonth(event.dt_registration_deadline, locale) : ''
  const blocks: string[][] = [
    [
      `⚔️ ${eventFullName(event.txt_code, event.txt_name, locale)}`,
      letterWeapons(event).map((w) => weaponName(w, locale)).join(' · '),
    ],
    [
      dates ? `📅 ${dates} (${weekdayRange(event.dt_start, event.dt_end, locale)})` : '',
      place ? `📍 ${place}` : '',
      fees.length > 0 ? `💶 ${fees.map((f) => `${f.label}: ${f.amount}`).join(' · ')}` : '',
    ],
    [
      // Each link stands on its own line, so that no line of the post breaks a link.
      links.registration
        ? `✍️ ${deadline ? tr('letter_post_entries_until', { date: deadline }) : tr('letter_post_entries')}:\n${links.registration}`
        : '',
      links.entryList ? `📋 ${tr('letter_post_list')}:\n${links.entryList}` : '',
    ],
    [links.registration ? tr('letter_post_current') : ''],
  ]
  return blocks
    .map((block) => block.filter((line) => line !== '').join('\n'))
    .filter((block) => block !== '')
    .join('\n\n')
}

/** The ready message that an admin sends to the organizer, with the link of the Parts page. */
export function organizerMessage(event: LetterEvent, partsLink: string, locale: Locale): string {
  return tIn(locale, 'letter_message', {
    name: eventFullName(event.txt_code, event.txt_name, locale),
    link: partsLink,
  })
}

/** The event as a calendar file (.ics) with whole days, for „Dodaj do kalendarza”. */
export function eventIcs(event: LetterEvent, locale: Locale, url = ''): string {
  if (!event.dt_start) return ''
  const day = (iso: string) => iso.slice(0, 10).replace(/-/g, '')
  const end = new Date(utcDate(event.dt_end ?? event.dt_start).getTime() + DAY_MS).toISOString()
  const clean = (s: string) => s.replace(/\\/g, '\\\\').replace(/([,;])/g, '\\$1').replace(/\r?\n/g, '\\n')
  return [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//SPWS//Komunikat organizatora//PL',
    'BEGIN:VEVENT',
    `UID:${event.txt_code}@weteraniszermierki.pl`,
    `DTSTAMP:${day(event.dt_start)}T000000Z`,
    `DTSTART;VALUE=DATE:${day(event.dt_start)}`,
    `DTEND;VALUE=DATE:${day(end)}`,
    `SUMMARY:${clean(eventFullName(event.txt_code, event.txt_name, locale))}`,
    `LOCATION:${clean(placeLine(event.txt_location, event.txt_venue_address))}`,
    ...(url ? [`URL:${url}`] : []),
    'END:VEVENT',
    'END:VCALENDAR',
    '',
  ].join('\r\n')
}

/**
 * The invented event of the attribute `demo`: the example data of the heat map of
 * the Health dashboard (ADR-126, rule R8). No field is the data of a real event.
 */
export const DEMO_LETTER_EVENT: LetterEvent = {
  id_event: 0,
  txt_code: 'PPW9-2099-2100',
  txt_name: 'PPW9-2099-2100',
  txt_location: 'Miastowo',
  txt_venue_address: 'Hala Przykładowa, ul. Testowa 15',
  dt_start: '2100-01-30',
  dt_end: '2100-01-31',
  arr_weapons: ['EPEE', 'FOIL', 'SABRE'],
  num_entry_fee: 250,
  num_entry_fee_2w: 350,
  num_entry_fee_3w: 400,
  txt_entry_fee_currency: 'PLN',
  dt_registration_deadline: '2100-01-25',
  url_registration: 'https://example.org/register.html?event=PPW9-2099-2100',
  url_entry_list: 'https://example.org/register.html?event=PPW9-2099-2100&view=list',
  url_invitation: null,
  bool_use_spws_registration: true,
  txt_payee: 'Klub Przykładowy',
  txt_iban: 'PL00 0000 0000 0000 0000 0000 0000',
  txt_organizer_email: 'organizator@example.org',
  txt_organizer_code: 'SPWS',
}
