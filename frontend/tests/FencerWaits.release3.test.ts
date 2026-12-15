// FADMUI.50–59 — the new fencers of an ingest that wait for PROD (ADR-129
// release 3, R10). The plan doc/plans/fencer-of-blocked-promote-to-prod-plan-2026-12-15.html
// (rev 3), signed by the user in chat on 15 December 2026. "Nowo zaczytani" is
// the user's text. All names are invented.
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import { tick } from 'svelte'
import BirthYearReview from '../src/components/BirthYearReview.svelte'
import FencerView from '../src/components/FencerView.svelte'
import { birthYearWaitCount, newFencerWaitCount, startBirthYearFilter, type FencerOrigin } from '../src/lib/fencerAdmin'
import type { FencerListItem } from '../src/lib/types'

const F = (id: number, sur: string, first: string, by: number | null, estimated: boolean): FencerListItem => ({
  id_fencer: id, txt_surname: sur, txt_first_name: first, int_birth_year: by, txt_club: null,
  enum_gender: 'M', bool_birth_year_estimated: estimated, txt_nationality: 'POL',
})
// 501 waits with a declared year, 502 waits with an estimated year, 503 was
// made by an ingest and is on PROD, 504 is from the SPWS list.
const FENCERS = [
  F(501, 'CZEKALSKI', 'Wit', 1962, false),
  F(502, 'SZACOWANY', 'Iwo', 1972, true),
  F(503, 'PRZENIESIONY', 'Olgierd', 1970, true),
  F(504, 'LISTOWY', 'Piotr', 1975, false),
]
const ORIGINS: Record<number, FencerOrigin> = {
  501: { event: 'PEW5efs-2026-2027', date: '2026-12-15', waits: true, results: [{ category: 'V3', weapon: 'FOIL', place: 3 }] },
  502: { event: 'PEW5efs-2026-2027', date: '2026-12-15', waits: true, results: [{ category: 'V2', weapon: 'EPEE', place: 9 }, { category: 'V2', weapon: 'SABRE', place: 4 }] },
  503: { event: 'PEW3efs-2026-2027', date: '2026-11-28', waits: false, results: [{ category: 'V2', weapon: 'FOIL', place: 21 }] },
}

const rows = (c: HTMLElement) => [...c.querySelectorAll('[data-field="fencer-row"]')] as HTMLElement[]
const rowOf = (c: HTMLElement, surname: string) => rows(c).find((r) => r.querySelector('.fencer-name')?.textContent?.startsWith(surname))!
const settle = async () => { for (let i = 0; i < 6; i++) { await new Promise((r) => setTimeout(r, 0)); await tick() } }

function review(over: Record<string, unknown> = {}) {
  const props = {
    fencers: FENCERS, isAdmin: true, seasonEndYear: 2027, origins: ORIGINS, sendStates: {}, deleted: [], showProd: true,
    onupdatebirthyear: vi.fn(), onupdategender: vi.fn(), onupdatename: vi.fn(),
    onfetchhistory: vi.fn().mockResolvedValue([]), onfetchregistrations: vi.fn().mockResolvedValue([]),
    ...over,
  }
  return { props, ...render(BirthYearReview, { props }) }
}

describe('the counts of the fencers that wait', () => {
  it('FADMUI.50 only a fencer whose origin says that he waits is counted', () => {
    expect(newFencerWaitCount(FENCERS, ORIGINS)).toBe(2)
    expect(newFencerWaitCount(FENCERS, {})).toBe(0)
  })

  it('FADMUI.51 the count of the tab adds a waiting fencer once, also when his year is estimated', () => {
    // estimated: 502 and 503; waiting and confirmed: 501; one proposal.
    expect(birthYearWaitCount(FENCERS, 1, ORIGINS)).toBe(4)
    expect(birthYearWaitCount(FENCERS, 1)).toBe(3)
  })

  it('FADMUI.52 the tab starts on "Nowo zaczytani" when a fencer waits', () => {
    expect(startBirthYearFilter(FENCERS, ORIGINS)).toBe('NEW')
    expect(startBirthYearFilter(FENCERS, { 503: ORIGINS[503] })).toBe('ESTIMATED')
    expect(startBirthYearFilter([FENCERS[3]])).toBe('ALL')
  })
})

describe('the list "Nowo zaczytani" in the tab "Rok urodzenia"', () => {
  it('FADMUI.53 a count "Nowo zaczytani: N" and a filter with the same name; the filter lists only the fencers that wait', async () => {
    const { container } = review({ initialFilter: 'NEW' })
    expect(container.querySelector('[data-field="count-new"]')?.textContent?.trim()).toBe('Nowo zaczytani: 2')
    const option = container.querySelector('[data-field="status-filter"] option[value="NEW"]')
    expect(option?.textContent?.trim()).toBe('Nowo zaczytani')
    expect(rows(container).map((r) => r.querySelector('.fencer-name')?.textContent?.trim())).toEqual(['CZEKALSKI Wit', 'SZACOWANY Iwo'])
  })

  it('FADMUI.54 no count "Nowo zaczytani" when no fencer waits', () => {
    const { container } = review({ origins: { 503: ORIGINS[503] } })
    expect(container.querySelector('[data-field="count-new"]')).toBeNull()
  })

  it('FADMUI.55 a declared year: the row shows "ur. 1962", the event with category, weapon and place, and the mark', () => {
    const { container } = review({ initialFilter: 'NEW' })
    const row = rowOf(container, 'CZEKALSKI')
    expect(row.querySelector('[data-field="new-year"]')?.textContent?.trim()).toBe('ur. 1962')
    expect(row.querySelector('[data-field="new-results"]')?.textContent?.trim()).toBe('PEW5efs-2026-2027 · V3 floret · miejsce 3')
    expect(row.querySelector('[data-field="waits-badge"]')?.textContent?.trim()).toBe('czeka na PROD')
    expect(row.querySelector('[data-field="by-status-badge"]')).toBeNull()
  })

  it('FADMUI.56 an estimated year: the row shows the category, and each result of the event', () => {
    const { container } = review({ initialFilter: 'NEW' })
    const row = rowOf(container, 'SZACOWANY')
    expect(row.querySelector('[data-field="new-year"]')?.textContent?.trim()).toBe('kat. V2 · rok szacowany')
    expect(row.querySelector('[data-field="new-results"]')?.textContent?.trim())
      .toBe('PEW5efs-2026-2027 · V2 szpada · miejsce 9; V2 szabla · miejsce 4')
  })

  it('FADMUI.57 a fencer that does not wait keeps his row: the year and the status', () => {
    const { container } = review()
    const row = rowOf(container, 'PRZENIESIONY')
    expect(row.querySelector('[data-field="new-year"]')).toBeNull()
    expect(row.querySelector('[data-field="waits-badge"]')).toBeNull()
    expect(row.querySelector('[data-field="by-status-badge"]')?.textContent?.trim()).toBe('Szacowany')
  })

  it('FADMUI.58 the save button of a fencer that waits says "Zapisz i wyślij na PROD"; an unchanged save sends his year', async () => {
    const { container, props } = review({ initialFilter: 'NEW' })
    const row = rowOf(container, 'CZEKALSKI')
    await fireEvent.click(row.querySelector('.card-header')!)
    await settle()
    const save = row.querySelector('[data-field="save-btn"]') as HTMLButtonElement
    expect(save.textContent?.trim()).toBe('Zapisz i wyślij na PROD')
    await fireEvent.click(save)
    expect(props.onupdatebirthyear).toHaveBeenCalledWith(501, 1962, false)

    const other = review()
    const listed = rowOf(other.container, 'LISTOWY')
    await fireEvent.click(listed.querySelector('.card-header')!)
    await settle()
    expect(listed.querySelector('[data-field="save-btn"]')?.textContent?.trim()).toBe('Zapisz')
  })
})

describe('the line of the origin in the card', () => {
  it('FADMUI.60 a declared year: the line does not say that the year is an estimate', async () => {
    const { container } = review({ initialFilter: 'NEW' })
    const declared = rowOf(container, 'CZEKALSKI')
    await fireEvent.click(declared.querySelector('.card-header')!)
    await settle()
    expect(declared.querySelector('[data-field="origin-line"]')?.textContent?.trim())
      .toBe('Wpis utworzył import wyników PEW5efs-2026-2027 (2026-12-15). Rok urodzenia podano w zgłoszeniu albo w wynikach.')
    await fireEvent.click(declared.querySelector('.card-header')!)
    const estimated = rowOf(container, 'SZACOWANY')
    await fireEvent.click(estimated.querySelector('.card-header')!)
    await settle()
    expect(estimated.querySelector('[data-field="origin-line"]')?.textContent).toContain('Rocznik szacowany z kategorii')
  })
})

describe('the view "Fencers" with a fencer that waits', () => {
  it('FADMUI.59 the tab count includes him, the tab opens on "Nowo zaczytani", and his save sends him to PROD', async () => {
    const api = {
      fetchFencersMadeByIngest: vi.fn().mockResolvedValue([
        { id_fencer: 501, txt_event_code: 'PEW5efs-2026-2027', dt_made: '2026-12-15', bool_waits: true, jsonb_results: [{ category: 'V3', weapon: 'FOIL', place: 3 }] },
      ]),
      fetchFencerRegistrations: vi.fn().mockResolvedValue([]),
      updateFencerName: vi.fn().mockResolvedValue(undefined),
      adminMergeFencers: vi.fn().mockResolvedValue(undefined),
      deleteIngestFencer: vi.fn().mockResolvedValue(1),
      fetchDeletedFencers: vi.fn().mockResolvedValue([]),
      allowDeletedFencer: vi.fn().mockResolvedValue(undefined),
      fetchFencerSendStates: vi.fn().mockResolvedValue([]),
      recordFencerSave: vi.fn().mockResolvedValue(undefined),
      restartFencerSend: vi.fn().mockResolvedValue(undefined),
      sendFencerToProd: vi.fn().mockResolvedValue({ ok: true }),
      transferFencerAlias: vi.fn().mockResolvedValue(undefined),
    }
    const { container } = render(FencerView, { props: {
      candidates: [], fencers: [FENCERS[0], FENCERS[3]], proposals: [], aliasFencers: [], isAdmin: true, isCert: true,
      seasonEndYear: 2027, sendDelayMs: 0, api,
      onupdatebirthyear: vi.fn().mockResolvedValue(undefined), onupdategender: vi.fn().mockResolvedValue(undefined),
      onfetchhistory: vi.fn().mockResolvedValue([]), reloadFencers: vi.fn().mockResolvedValue(undefined),
      reloadAliases: vi.fn().mockResolvedValue(undefined),
    } })
    await settle()
    const tab = container.querySelector('.tab-btn[data-tab="birth_year_review"]')!
    expect(tab.querySelector('[data-field="tab-count"]')?.textContent?.trim()).toBe('1')
    expect((container.querySelector('[data-field="status-filter"]') as HTMLSelectElement).value).toBe('NEW')
    expect(rows(container).map((r) => r.querySelector('.fencer-name')?.textContent?.trim())).toEqual(['CZEKALSKI Wit'])

    const row = rowOf(container, 'CZEKALSKI')
    await fireEvent.click(row.querySelector('.card-header')!)
    await settle()
    await fireEvent.click(row.querySelector('[data-field="save-btn"]')!)
    await settle()
    expect(api.recordFencerSave).toHaveBeenCalledWith(501)
    expect(api.sendFencerToProd).toHaveBeenCalledWith(501)
  })
})
