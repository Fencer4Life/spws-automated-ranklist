// The logic of the Admin view "Fencers", release 2 of ADR-129. The sheet
// doc/plans/fencers-view-release-2-sheet-2026-12-15.html, approved by the user
// in chat on 15 December 2026. Tests: tests/fencerAdmin.test.ts (FADMUI.01–08).
import type { BirthYearFilter, FencerListItem, FencerTournamentRow, FencerWithAliases } from './types'

export type FencerTab = 'birth_year_review' | 'aliases' | 'identities'

type Category = 'V0' | 'V1' | 'V2' | 'V3' | 'V4'

/**
 * A fencer that a finished ingest run made (fn_fencers_made_by_ingest). He
 * `waits` while PROD does not have him: no promote of his event applied, and
 * no send of him was written (ADR-129 release 3, R10).
 */
export interface FencerOrigin {
  event: string
  date: string
  waits?: boolean
  results?: { category: string; weapon: string; place: number | null }[]
}

/** R10: the fencers of the list "Nowo zaczytani". */
export function newFencerWaitCount(fencers: FencerListItem[], origins: Record<number, FencerOrigin> = {}): number {
  return fencers.filter((f) => origins[f.id_fencer]?.waits === true).length
}

/**
 * Q3 A: each estimated year, each missing year and each open birth year
 * proposal. R10: also each new fencer that waits, counted once.
 */
export function birthYearWaitCount(
  fencers: FencerListItem[],
  proposals: number,
  origins: Record<number, FencerOrigin> = {},
): number {
  return (
    fencers.filter(
      (f) => f.int_birth_year == null || f.bool_birth_year_estimated || origins[f.id_fencer]?.waits === true,
    ).length + proposals
  )
}

/** The aliases that nobody reviewed. A fuzzy link of the ingest writes such an alias. */
export function aliasWaitCount(aliasFencers: FencerWithAliases[]): number {
  return aliasFencers.reduce((n, f) => n + (f.int_unreviewed_alias_count ?? 0), 0)
}

/** S1: the first tab with a count above zero; with none, "Rok urodzenia". */
export function startTab(birthYearWait: number, aliasWait: number): FencerTab {
  if (birthYearWait === 0 && aliasWait > 0) return 'aliases'
  return 'birth_year_review'
}

/**
 * S1: the filter of "Rok urodzenia" starts on Estimated when an estimated year
 * exists. R10: a new fencer that waits comes first.
 */
export function startBirthYearFilter(
  fencers: FencerListItem[],
  origins: Record<number, FencerOrigin> = {},
): BirthYearFilter {
  if (newFencerWaitCount(fencers, origins) > 0) return 'NEW'
  return fencers.some((f) => f.int_birth_year != null && f.bool_birth_year_estimated) ? 'ESTIMATED' : 'ALL'
}

/** The category of an age, as the database's fn_age_category gives it. */
export function categoryOfAge(age: number): Category | null {
  if (age >= 70) return 'V4'
  if (age >= 60) return 'V3'
  if (age >= 50) return 'V2'
  if (age >= 40) return 'V1'
  if (age >= 30) return 'V0'
  return null
}

function seasonEndYear(seasonCode: string): number | null {
  const m = /(\d{4})$/.exec(seasonCode)
  return m ? Number(m[1]) : null
}

// The recompute moves a domestic result to the category of the birth year
// (ADR-072). An international result stays in its bracket (ADR-105).
const DOMESTIC = new Set(['PPW', 'MPW'])

export interface ResultsMoved {
  total: number
  /** International results with another category: they stay where they are. */
  stay: number
  seasons: { season: string; rows: { code: string; to: Category }[] }[]
}

/**
 * S10 (C12): the results that a new birth year files under another category, for
 * each season, the earlier seasons too. Null when there is nothing to compare:
 * no year, a year not yet four digits, or the stored year.
 */
export function resultsMovedBy(
  history: FencerTournamentRow[],
  newYear: number | undefined,
  storedYear: number | null,
): ResultsMoved | null {
  if (newYear == null || newYear < 1000 || newYear > 9999 || newYear === storedYear) return null
  const out: ResultsMoved = { total: 0, stay: 0, seasons: [] }
  for (const r of history) {
    const end = seasonEndYear(r.txt_season_code)
    if (end == null || !/^V[0-4]$/.test(r.enum_age_category)) continue
    const to = categoryOfAge(end - newYear)
    if (to == null || to === r.enum_age_category) continue
    if (!DOMESTIC.has(r.enum_type)) {
      out.stay += 1
      continue
    }
    let g = out.seasons.find((s) => s.season === r.txt_season_code)
    if (!g) {
      g = { season: r.txt_season_code, rows: [] }
      out.seasons.push(g)
    }
    g.rows.push({ code: r.txt_tournament_code, to })
    out.total += 1
  }
  return out
}

/** S2: the category of the fencer's newest veteran result, or null. */
export function newestCategory(history: FencerTournamentRow[]): string | null {
  return declaredYearNote(0, history)?.category ?? null
}

/** S2: is a declared year in the category of the fencer's newest result? */
export function declaredYearNote(
  declared: number,
  history: FencerTournamentRow[],
): { fits: boolean; category: string } | null {
  const veteran = history.filter((r) => /^V[0-4]$/.test(r.enum_age_category))
  if (veteran.length === 0) return null
  const newest = veteran.reduce((a, b) => ((seasonEndYear(b.txt_season_code) ?? 0) > (seasonEndYear(a.txt_season_code) ?? 0) ? b : a))
  const end = seasonEndYear(newest.txt_season_code)
  if (end == null) return null
  return { fits: categoryOfAge(end - declared) === newest.enum_age_category, category: newest.enum_age_category }
}
