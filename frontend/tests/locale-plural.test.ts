// The count forms of Polish: 1 tabela, 2–4 tabele (but 12–14 tabel), 5+ tabel.
// One rule for the whole app, in lib/locale.svelte.ts (I187 of plan
// doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html, picture sheet
// S2 A, 1 Dec 2026). The season rules modal and the FTL download page use it.

import { describe, it, expect } from 'vitest'
import { pluralKey } from '../src/lib/locale.svelte'

describe('pluralKey — the three Polish count forms (FTLSUM.01)', () => {
  it('FTLSUM.01 1 is one; 2–4, 22–24 and 102–104 are few; 0, 5–21, 25 and 111–114 are many', () => {
    expect(pluralKey(1)).toBe('one')
    for (const n of [2, 3, 4, 22, 23, 24, 32, 102, 103, 104]) expect(pluralKey(n), String(n)).toBe('few')
    for (const n of [0, 5, 6, 10, 11, 12, 13, 14, 15, 20, 21, 25, 111, 112, 113, 114]) {
      expect(pluralKey(n), String(n)).toBe('many')
    }
  })
})
