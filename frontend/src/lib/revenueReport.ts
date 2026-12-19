// FR-176 — the numbers behind the event revenue forecast, and FR-197 — the
// numbers behind the actual revenue report.
//
// One pure module, no Svelte and no network: the report page and the .ods file
// both read its result, so they cannot disagree. The input is what
// fn_event_revenue_report answered (declared fees, never payments); money is
// kept unrounded and rounded only when it is shown (R3: the fee of an entry in
// several weapons is split equally between them, so the cells add up exactly).

import type { ActualRevenueReportRaw, AgeCategory, GenderType, RevenueReportRaw, WeaponType } from './types'
import { surnameWithoutTitle } from './registrationName'

export const WEAPONS: WeaponType[] = ['EPEE', 'FOIL', 'SABRE']

type Cell = { starts: number; revenue: number }

export interface RevenueModel {
  generatedAt: string
  currency: string
  /** An event with no one-weapon fee shows counts and no money. */
  hasFees: boolean
  /** Always three rows: one, two, three weapons. */
  tiers: { weapons: 1 | 2 | 3; entries: number; fee: number | null; total: number; fallback: boolean }[]
  /** Always three rows, in WEAPONS order. */
  /** X: a fencer with no gender in the source (FR-197, ACTREV.18); 0 in the forecast. */
  byWeapon: { weapon: WeaponType; F: Cell; M: Cell; X: Cell; total: number }[]
  totals: { entries: number; starts: number; revenue: number; F: Cell; M: Cell; X: Cell }
  entries: ReportRow[]
  /** Entries priced by the missing-tier rule (R2). */
  fallbackEntries: { two: number; three: number }
}

/** One row of either report: an entry of the forecast, a fencer of the actual report. */
export interface ReportRow {
  id: number
  name: string
  gender: GenderType | null
  category: AgeCategory | null
  weapons: WeaponType[]
  fee: number | null
}

const TIERS = [1, 2, 3] as const

// The entry list's own order: Polish letters, a title ignored (EntryList.svelte).
const byName = new Intl.Collator('pl', { sensitivity: 'base' })

export function buildRevenueModel(raw: RevenueReportRaw): RevenueModel {
  const sorted = [...raw.entries].sort((a, b) =>
    byName.compare(surnameWithoutTitle(a.txt_surname), surnameWithoutTitle(b.txt_surname))
    || byName.compare(a.txt_first_name, b.txt_first_name))
  return buildModel(
    sorted.map((e) => ({
      id: e.id_registration,
      name: `${e.txt_surname} ${e.txt_first_name}`,
      gender: e.enum_gender,
      category: e.enum_age_category,
      weapons: e.arr_weapons,
      fee: e.num_fee,
    })),
    raw.fees,
    raw.currency,
    raw.ts_generated,
  )
}

export interface ActualRevenueModel extends RevenueModel {
  hasList: boolean
  listWrittenAt: string | null
  /** The results are final when the event is COMPLETED. */
  resultsFinal: boolean
  hasUnknownGender: boolean
  /** The country of each fencer, in the order of `entries`. */
  countries: (string | null)[]
  refunds: { name: string; weapons: WeaponType[]; declared: number | null; counted: number; refund: number | null }[]
  refundTotal: number
  noEntry: { name: string; country: string | null; weapons: WeaponType[] }[]
  excluded: { name: string; country: string | null; weapon: WeaponType }[]
  scratched: { name: string; country: string | null; weapon: WeaponType; tookPart: boolean }[]
}

/** FR-197: the twin of the forecast, from the counted pairs of the participation list. */
export function buildActualRevenueModel(raw: ActualRevenueReportRaw): ActualRevenueModel {
  const sorted = [...raw.fencers].sort((a, b) => byName.compare(a.name, b.name) || byName.compare(a.country ?? '', b.country ?? ''))
  const base = buildModel(
    sorted.map((f, i) => ({ id: i + 1, name: f.name, gender: f.gender, category: f.category, weapons: f.weapons, fee: f.num_fee })),
    raw.fees,
    raw.currency,
    raw.ts_generated,
  )
  const refunds = raw.refunds.map((r) => ({
    name: r.name, weapons: r.weapons, declared: r.num_declared, counted: r.num_counted, refund: r.num_refund,
  }))
  return {
    ...base,
    hasList: raw.has_list,
    listWrittenAt: raw.ts_list,
    resultsFinal: raw.event_status === 'COMPLETED',
    hasUnknownGender: base.totals.X.starts > 0,
    countries: sorted.map((f) => f.country),
    refunds,
    refundTotal: refunds.reduce((s, r) => s + (r.refund ?? 0), 0),
    noEntry: raw.no_entry,
    excluded: raw.excluded,
    scratched: raw.scratched.map((s) => ({ name: s.name, country: s.country, weapon: s.weapon, tookPart: s.took_part })),
  }
}

/** The tables of both reports, from one row type (plan release 3, "Module"). */
function buildModel(
  rows: ReportRow[],
  fees: RevenueReportRaw['fees'],
  currency: string,
  generatedAt: string,
): RevenueModel {
  const hasFees = fees['1'] != null
  const fallbackFlag: Record<number, boolean> = { 1: false, 2: fees.fallback_2, 3: fees.fallback_3 }

  const tiers = TIERS.map((weapons) => {
    const entries = rows.filter((e) => e.weapons.length === weapons).length
    const fee = fees[String(weapons) as '1' | '2' | '3']
    return {
      weapons,
      entries,
      fee,
      total: fee == null ? 0 : entries * fee,
      fallback: fallbackFlag[weapons] && fee != null,
    }
  })

  const byWeapon = WEAPONS.map((weapon) => ({
    weapon,
    F: { starts: 0, revenue: 0 } as Cell,
    M: { starts: 0, revenue: 0 } as Cell,
    X: { starts: 0, revenue: 0 } as Cell,
    total: 0,
  }))
  for (const e of rows) {
    const share = (e.fee ?? 0) / e.weapons.length
    for (const w of e.weapons) {
      const row = byWeapon[WEAPONS.indexOf(w)]
      const cell = row[e.gender ?? 'X']
      cell.starts += 1
      cell.revenue += share
      row.total += share
    }
  }

  const sumGender = (g: GenderType | 'X'): Cell => ({
    starts: byWeapon.reduce((s, w) => s + w[g].starts, 0),
    revenue: byWeapon.reduce((s, w) => s + w[g].revenue, 0),
  })
  const totals = {
    entries: rows.length,
    starts: rows.reduce((s, e) => s + e.weapons.length, 0),
    revenue: rows.reduce((s, e) => s + (e.fee ?? 0), 0),
    F: sumGender('F'),
    M: sumGender('M'),
    X: sumGender('X'),
  }

  return {
    generatedAt,
    currency,
    hasFees,
    tiers,
    byWeapon,
    totals,
    entries: rows,
    fallbackEntries: {
      two: hasFees && fees.fallback_2 ? tiers[1].entries : 0,
      three: hasFees && fees.fallback_3 ? tiers[2].entries : 0,
    },
  }
}

/**
 * Fees are whole amounts, so money shows no decimals. The one value that can
 * be fractional is an equal share (75 over two weapons): it shows its fraction,
 * up to two places, so what is shown still adds up to the total shown.
 */
export function formatMoney(value: number, lang: 'pl' | 'en'): string {
  return new Intl.NumberFormat(lang === 'en' ? 'en-GB' : 'pl-PL', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(value)
}

/** The address an organiser opens: the registration page's revenue view. */
export function reportUrl(registerPage: string, eventCode: string, token: string): string {
  return `${registerPage}?event=${encodeURIComponent(eventCode)}&view=revenue&k=${token}`
}
