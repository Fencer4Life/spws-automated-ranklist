// FR-197 — the numbers behind the actual revenue report (ACTREV.16–18). The
// forecast and the actual report share one module (lib/revenueReport.ts): the
// tables by number of weapons and by weapon and gender take their rows from
// one type. Every person is invented.

import { describe, it, expect } from 'vitest'
import { buildActualRevenueModel, WEAPONS } from '../src/lib/revenueReport'
import type { ActualRevenueReportRaw } from '../src/lib/types'

function raw(over: Partial<ActualRevenueReportRaw> = {}): ActualRevenueReportRaw {
  return {
    ts_generated: '2026-12-19T18:00:00Z',
    currency: 'PLN',
    fees: { '1': 100, '2': 180, '3': 300, fallback_2: false, fallback_3: true },
    has_list: true,
    ts_list: '2026-12-19T17:42:00Z',
    event_status: 'COMPLETED',
    fencers: [
      { name: 'Kowalski Jan', country: 'POL', gender: 'M', category: 'V2', weapons: ['EPEE'], marks: { EPEE: null }, num_fee: 100 },
      { name: 'Nowak Anna', country: 'POL', gender: 'F', category: 'V1', weapons: ['EPEE', 'FOIL'], marks: { EPEE: null, FOIL: 'DNF' }, num_fee: 180 },
      { name: 'Zolty Lukasz', country: 'POL', gender: 'M', category: 'V3', weapons: ['EPEE', 'FOIL', 'SABRE'], marks: { EPEE: 'DNQ', FOIL: null, SABRE: null }, num_fee: 300 },
      { name: 'Obcy Hans', country: 'GER', gender: null, category: null, weapons: ['FOIL'], marks: { FOIL: null }, num_fee: 100 },
    ],
    refunds: [{ name: 'NOWAK Anna', weapons: ['SABRE'], num_declared: 300, num_counted: 180, num_refund: 120 }],
    no_entry: [{ name: 'Obcy Hans', country: 'GER', weapons: ['FOIL'] }],
    excluded: [{ name: 'Wykluczony Ewa', country: 'POL', weapon: 'EPEE' }],
    scratched: [{ name: 'Nieobecny Adam', country: 'POL', weapon: 'SABRE', took_part: false }],
    ...over,
  }
}

describe('ACTREV.16 — the actual tables add up to the total', () => {
  it('the tier table counts the fencers by their counted weapons', () => {
    const m = buildActualRevenueModel(raw())
    expect(m.tiers.map((t) => t.entries)).toEqual([2, 1, 1])
    expect(m.tiers.map((t) => t.total)).toEqual([200, 180, 300])
    expect(m.tiers.reduce((s, t) => s + t.total, 0)).toBe(m.totals.revenue)
    expect(m.totals).toMatchObject({ entries: 4, starts: 7, revenue: 680 })
  })
  it('the table by weapon and gender adds up to the total', () => {
    const m = buildActualRevenueModel(raw())
    expect(m.byWeapon.map((w) => w.weapon)).toEqual(WEAPONS)
    const sum = m.byWeapon.reduce((s, w) => s + w.total, 0)
    expect(sum).toBeCloseTo(680, 12)
    expect(m.totals.F.revenue + m.totals.M.revenue + m.totals.X.revenue).toBeCloseTo(680, 12)
  })
  it('carries the four lists and the state of the list', () => {
    const m = buildActualRevenueModel(raw())
    expect(m.refunds).toHaveLength(1)
    expect(m.refundTotal).toBe(120)
    expect(m.noEntry.map((x) => x.name)).toEqual(['Obcy Hans'])
    expect(m.excluded.map((x) => x.weapon)).toEqual(['EPEE'])
    expect(m.scratched.map((x) => x.tookPart)).toEqual([false])
    expect(m.resultsFinal).toBe(true)
    expect(m.listWrittenAt).toBe('2026-12-19T17:42:00Z')
    expect(buildActualRevenueModel(raw({ event_status: 'IN_PROGRESS' })).resultsFinal).toBe(false)
  })
  it('sorts the fencers by name, Polish letters as the entry list does', () => {
    const m = buildActualRevenueModel(raw())
    expect(m.entries.map((e) => e.name)).toEqual(['Kowalski Jan', 'Nowak Anna', 'Obcy Hans', 'Zolty Lukasz'])
  })
})

describe('ACTREV.18 — a fencer with no gender in the source', () => {
  it('is in the cell "no gender in the source", and the total still adds up', () => {
    const m = buildActualRevenueModel(raw())
    const foil = m.byWeapon[1]
    expect(foil.X).toEqual({ starts: 1, revenue: 100 })
    expect(m.totals.X).toEqual({ starts: 1, revenue: 100 })
    expect(m.totals.F.starts + m.totals.M.starts + m.totals.X.starts).toBe(m.totals.starts)
    expect(m.hasUnknownGender).toBe(true)
  })
  it('a list where each fencer has a gender has no such cell to show', () => {
    const m = buildActualRevenueModel(raw({ fencers: raw().fencers.slice(0, 3) }))
    expect(m.hasUnknownGender).toBe(false)
    expect(m.totals.X).toEqual({ starts: 0, revenue: 0 })
  })
})
