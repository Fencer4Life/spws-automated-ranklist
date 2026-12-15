// FADMUI.01–08 — the logic of the Admin view "Fencers", release 2 of ADR-129.
// The sheet doc/plans/fencers-view-release-2-sheet-2026-12-15.html, approved by
// the user in chat on 15 December 2026 (S1, S10, Q3 A). All names are invented.
import { describe, it, expect } from 'vitest'
import {
  birthYearWaitCount,
  aliasWaitCount,
  startTab,
  startBirthYearFilter,
  resultsMovedBy,
  declaredYearNote,
} from '../src/lib/fencerAdmin'
import type { FencerListItem, FencerTournamentRow, FencerWithAliases } from '../src/lib/types'

const f = (id: number, by: number | null, estimated = false): FencerListItem => ({
  id_fencer: id, txt_surname: 'TESTOWY', txt_first_name: `Imię${id}`, int_birth_year: by,
  txt_club: null, enum_gender: 'M', bool_birth_year_estimated: estimated, txt_nationality: 'POL',
})

const row = (code: string, type: string, cat: string, season: string): FencerTournamentRow => ({
  id_result: Math.floor(Math.random() * 1e6), txt_tournament_code: code, txt_tournament_name: null, dt_tournament: null,
  enum_type: type as FencerTournamentRow['enum_type'], enum_weapon: 'SABRE', enum_gender: 'M',
  enum_age_category: cat as FencerTournamentRow['enum_age_category'], int_place: 3, num_final_score: 10,
  int_participant_count: 12, txt_season_code: season, txt_location: null,
})

describe('the counts and the start of the view (S1, Q3 A)', () => {
  it('FADMUI.01 "Rok urodzenia" counts each estimated year, each missing year and each proposal', () => {
    expect(birthYearWaitCount([f(1, 1970), f(2, 1971, true), f(3, null), f(4, 1975, true)], 2)).toBe(5)
  })
  it('FADMUI.02 "Aliasy" counts the aliases that nobody reviewed', () => {
    const a = (n: number) => ({ int_unreviewed_alias_count: n }) as FencerWithAliases
    expect(aliasWaitCount([a(1), a(0), a(2)])).toBe(3)
  })
  it('FADMUI.03 the view opens on the first tab with a count above zero, else on "Rok urodzenia"', () => {
    expect(startTab(4, 1)).toBe('birth_year_review')
    expect(startTab(0, 2)).toBe('aliases')
    expect(startTab(0, 0)).toBe('birth_year_review')
  })
  it('FADMUI.04 the filter starts on Estimated when an estimated year exists', () => {
    expect(startBirthYearFilter([f(1, 1970), f(2, 1971, true)])).toBe('ESTIMATED')
    expect(startBirthYearFilter([f(1, 1970), f(3, null)])).toBe('ALL')
  })
})

describe('the results that a new birth year moves (S10, C12)', () => {
  const history = [
    row('PPW2-V2-M-SABRE-2026-2027', 'PPW', 'V2', 'SPWS-2026-2027'),
    row('PPW1-V2-M-SABRE-2025-2026', 'PPW', 'V2', 'SPWS-2025-2026'),
    row('MPW-V2-M-SABRE-2025-2026', 'MPW', 'V2', 'SPWS-2025-2026'),
    row('PEW6-V2-M-SABRE-2025-2026', 'PEW', 'V2', 'SPWS-2025-2026'),
    row('PPW3-V2-M-SABRE-2024-2025', 'PPW', 'V2', 'SPWS-2024-2025'),
    row('PPS1e-SENIOR-M-EPEE-2025-2026', 'PPS', 'SENIOR', 'SPWS-2025-2026'),
  ]
  it('FADMUI.05 counts the domestic results by season and names each with its new category', () => {
    // Born 1977: 49 in 2026 (V1), 50 in 2027 (V2), 48 in 2025 (V1).
    const m = resultsMovedBy(history, 1977, 1975)!
    expect(m.total).toBe(3)
    expect(m.seasons).toEqual([
      { season: 'SPWS-2025-2026', rows: [{ code: 'PPW1-V2-M-SABRE-2025-2026', to: 'V1' }, { code: 'MPW-V2-M-SABRE-2025-2026', to: 'V1' }] },
      { season: 'SPWS-2024-2025', rows: [{ code: 'PPW3-V2-M-SABRE-2024-2025', to: 'V1' }] },
    ])
  })
  it('FADMUI.06 an international result stays and is counted apart; a SENIOR result is never counted', () => {
    expect(resultsMovedBy(history, 1977, 1975)!.stay).toBe(1)
  })
  it('FADMUI.07 no new year, an incomplete year or the stored year gives no box; a year that moves nothing gives 0', () => {
    expect(resultsMovedBy(history, undefined, 1975)).toBeNull()
    expect(resultsMovedBy(history, 197, 1975)).toBeNull()
    expect(resultsMovedBy(history, 1975, 1975)).toBeNull()
    expect(resultsMovedBy(history, 1974, 1975)).toEqual({ total: 0, stay: 0, seasons: [] })
  })
})

describe('the declared year of a registration (S2)', () => {
  it('FADMUI.08 says whether the declared year is in the category of the newest result', () => {
    const h = [row('PEW3-V2-M-FOIL-2026-2027', 'PEW', 'V2', 'SPWS-2026-2027')]
    expect(declaredYearNote(1973, h)).toEqual({ fits: true, category: 'V2' })
    expect(declaredYearNote(1990, h)).toEqual({ fits: false, category: 'V2' })
    expect(declaredYearNote(1973, [])).toBeNull()
  })
})
