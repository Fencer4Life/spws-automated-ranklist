import en from './locales/en.json'
import pl from './locales/pl.json'

export type Locale = 'en' | 'pl'

const locales: Record<Locale, Record<string, string>> = { en, pl }

let current = $state<Locale>('pl')

export function getLocale(): Locale {
  return current
}

export function setLocale(l: Locale): void {
  current = l
}

export function t(key: string, vars?: Record<string, string | number>): string {
  return tIn(current, key, vars)
}

/**
 * Polish counts take three forms: 1 najlepszy, 2–4 najlepsze (but 12–14
 * najlepszych), 5+ najlepszych. English needs the same three keys. One rule for
 * the app: the season rules modal and the FTL download page use it (I187, moved
 * here from SeasonRulesModal.svelte on 1 Dec 2026). TR.02 reads the three forms
 * from this declaration.
 */
export function pluralKey(n: number): 'one' | 'few' | 'many' {
  if (n === 1) return 'one'
  const tens = n % 100
  return n % 10 >= 2 && n % 10 <= 4 && (tens < 12 || tens > 14) ? 'few' : 'many'
}

/**
 * The same lookup, in a language the viewer is not currently reading.
 *
 * The FTL export archive carries its instructions in BOTH languages whatever
 * the page is set to, because the person who downloads it is often not the
 * person who reads it at the venue. Without this, rendering the Polish copy
 * would mean switching the whole UI and switching it back.
 */
export function tIn(
  locale: Locale,
  key: string,
  vars?: Record<string, string | number>,
): string {
  let str = locales[locale][key] ?? key
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      // every occurrence: a text may name the same value twice (I38)
      str = str.replaceAll(`{${k}}`, String(v))
    }
  }
  return str
}
