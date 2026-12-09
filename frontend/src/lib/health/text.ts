// The texts, the numbers and the dates of the Health dashboard in the language
// of the application (Polish or English). The texts are in the two files of
// lib/health/locales/. Only the dashboard file loads them, so a visitor of a
// public form does not download them (TMPERF.07, HDASH.34). A function here
// reads the language when it runs, so a chart or a table follows the language
// switch. ADR-126. Tests: HDASH.31–34.

import { getLocale, pluralKey, type Locale } from '../locale.svelte'
import en from './locales/en.json'
import pl from './locales/pl.json'

const TEXTS: Record<Locale, Record<string, string>> = { en, pl }

/** `{name}` in a text becomes the value of `name`. A text can name one value two times. */
function fill(text: string, vars?: Record<string, string | number>): string {
  if (vars) for (const [name, value] of Object.entries(vars)) text = text.replaceAll(`{${name}}`, String(value))
  return text
}

/**
 * One text of the dashboard. A key that the locale files do not have shows as
 * `health_<key>`, so the missing text is visible on the screen and in a test.
 */
export function ht(key: string, vars?: Record<string, string | number>): string {
  return fill(TEXTS[getLocale()][key] ?? `health_${key}`, vars)
}

/** The text of a key, or `fallback` when the locale files have no such key. */
export function htOr(key: string, fallback: string): string {
  return TEXTS[getLocale()][key] ?? fallback
}

/** A text with a count: the keys `<key>_one`, `<key>_few` and `<key>_many`. The text gets `{n}`. */
export function hp(key: string, n: number, vars?: Record<string, string | number>): string {
  return ht(`${key}_${pluralKey(Math.abs(n))}`, { n: fmt(n), ...vars })
}

const tag = () => (getLocale() === 'pl' ? 'pl-PL' : 'en-US')

/** A whole number: 9,800 in English, 9 800 in Polish. */
export function fmt(n: number): string {
  return Math.round(n).toLocaleString(tag())
}

/** A number with a fixed count of decimals: 1.3 in English, 1,3 in Polish. */
export function dec(n: number, digits = 1): string {
  return n.toLocaleString(tag(), { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** One decimal. */
export function f1(n: number): string {
  return dec(n, 1)
}

/** The first letter as a capital: a day name of Polish is in small letters. */
export function cap(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

// 4 Jan 2026 is a Sunday: day `w` of the week is 4 Jan + w.
const weekday = (w: number) => new Date(Date.UTC(2026, 0, 4 + w))

// A new Intl.DateTimeFormat is slow, and a chart asks for a name once for each
// hour of each day. Each name is made one time for each language, then kept.
const NAMES = new Map<string, string>()

function dateName(kind: 'month' | 'short' | 'long', i: number): string {
  const key = `${tag()}|${kind}|${i}`
  let name = NAMES.get(key)
  if (name === undefined) {
    name =
      kind === 'month'
        ? new Intl.DateTimeFormat(tag(), { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(2026, i, 1)))
        : new Intl.DateTimeFormat(tag(), { weekday: kind, timeZone: 'UTC' }).format(weekday(i))
    NAMES.set(key, name)
  }
  return name
}

/** Jan, Feb … in English; sty, lut … in Polish. `month` is 0 to 11. */
export function monthShort(month: number): string {
  return dateName('month', month)
}

/** Sun, Mon … in English; niedz., pon. … in Polish. `w` is 0 (Sunday) to 6. */
export function dowShort(w: number): string {
  return dateName('short', w)
}

/** Sunday, Monday … in English; Niedziela, Poniedziałek … in Polish. */
export function dowLong(w: number): string {
  return cap(dateName('long', w))
}
