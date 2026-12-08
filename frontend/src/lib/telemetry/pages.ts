// The telemetry names of the two plain pages: a CSS selector and its name.
// The page script puts data-tm on each element (page.ts), the generator writes
// the script into the pages (scripts/build-scoring-pages.mjs), and the Form
// registry lists the same names. This file imports nothing.
// ADR-126 (signed 2026-12-08); the names: names page rev 3, signed 8 Dec 2026.

export interface PageNames {
  /** A selector and its name; a list gives one name to each match, in the sequence of the page. */
  names: Record<string, string | string[]>
  /** A part with no action (decision C1 A). */
  areas: Record<string, string>
  /** The page counts read-half and read-end. */
  read: boolean
}

const SHARED: Record<string, string> = {
  // The ribbon of the test environment: the one link of the page to the site home.
  // The embed copy has no ribbon, and its text must not name one (assets.test.ts).
  'a[href="https://weteraniszermierki.pl"]': 'test-ribbon',
  '#langPl, #langEn': 'lang-toggle',
  '#participants': 'participants',
  '#place': 'place',
  '#joinedToggle': 'joined-toggle',
  '#ownCat': 'own-category',
  '#youngCat': 'young-category',
  '#rank': 'rank-slider',
  '#premiumN': 'premium-n',
  'button[data-cat]': 'sim-category',
  '#simUndo': 'sim-undo',
  '#simClear': 'sim-clear',
  'a[href="#calcTitle"]': 'jump-calculator',
  'a[href="#simTitle"]': 'jump-simulator',
}

export const PAGES: Record<'calculator' | 'table', PageNames> = {
  calculator: {
    names: {
      ...SHARED,
      'details.fold.card > summary': 'fold-joined-premium',
      'details.fold.section > summary': ['fold-joined-steps', 'fold-in-short'],
      'a.annex-link': 'rules-annex',
    },
    areas: { 'div.result': 'result-box' },
    read: false,
  },
  table: {
    names: { ...SHARED, '#locate': 'locate', '#download': 'download' },
    areas: { '#pointsTable': 'table-cell', '#premiumTable': 'premium-cell' },
    read: true,
  },
}

/** Each name of a page, for the Form registry. */
export function pageNames(page: PageNames): string[] {
  return [...Object.values(page.names).flat(), ...Object.values(page.areas), ...(page.read ? ['read-half', 'read-end'] : [])]
}
