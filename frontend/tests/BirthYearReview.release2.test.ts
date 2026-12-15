// FADMUI.10–20 — the row of "Rok urodzenia", release 2 of ADR-129. The sheet
// doc/plans/fencers-view-release-2-sheet-2026-12-15.html, approved by the user in
// chat on 15 December 2026 (S2, S3, S4, S10, Q1 A, Q2 A). All names are invented.
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import BirthYearReview from '../src/components/BirthYearReview.svelte'
import type { FencerListItem, FencerTournamentRow } from '../src/lib/types'

const FENCERS: FencerListItem[] = [
  { id_fencer: 381, txt_surname: 'GRABOWIECKI', txt_first_name: 'Slawomir', int_birth_year: 1972, txt_club: null, enum_gender: 'M', bool_birth_year_estimated: true, txt_nationality: 'POL' },
  { id_fencer: 88, txt_surname: 'CZERNIAK', txt_first_name: 'Paweł', int_birth_year: 1975, txt_club: null, enum_gender: 'M', bool_birth_year_estimated: true, txt_nationality: 'POL' },
]
const h = (code: string, type: string, cat: string, season: string): FencerTournamentRow => ({
  id_result: code.length, txt_tournament_code: code, txt_tournament_name: null, dt_tournament: null,
  enum_type: type as FencerTournamentRow['enum_type'], enum_weapon: 'SABRE', enum_gender: 'M',
  enum_age_category: cat as FencerTournamentRow['enum_age_category'], int_place: 4, num_final_score: 30,
  int_participant_count: 12, txt_season_code: season, txt_location: null,
})
const HISTORY = [
  h('PPW2-V2-M-SABRE-2026-2027', 'PPW', 'V2', 'SPWS-2026-2027'),
  h('PPW1-V2-M-SABRE-2025-2026', 'PPW', 'V2', 'SPWS-2025-2026'),
  h('PEW6-V2-M-SABRE-2025-2026', 'PEW', 'V2', 'SPWS-2025-2026'),
]
const REG = { id_registration: 1, txt_event_code: 'PEW5efs-2026-2027', txt_surname: 'GRABOWIECKI', txt_first_name: 'Sławomir', enum_gender: 'M', int_birth_year: 1973, arr_weapons: ['FOIL'], txt_country: 'POL', dt_created: '2026-12-10', bool_linked: false }

function setup(over: Record<string, unknown> = {}) {
  const props = {
    fencers: FENCERS,
    isAdmin: true,
    seasonEndYear: 2027,
    onupdatebirthyear: vi.fn(),
    onupdategender: vi.fn(),
    onupdatename: vi.fn(),
    onfetchhistory: vi.fn().mockResolvedValue(HISTORY),
    onfetchregistrations: vi.fn().mockResolvedValue([REG]),
    onmerge: vi.fn(),
    ondelete: vi.fn(),
    onsendagain: vi.fn(),
    onallowdeleted: vi.fn(),
    origins: { 381: { event: 'PEW3efs-2026-2027', date: '2026-11-28' } },
    sendStates: {},
    deleted: [],
    showProd: true,
    ...over,
  }
  return { props, ...render(BirthYearReview, { props }) }
}

async function open(container: HTMLElement, name: string) {
  // By the name in the header: an open row lists registrations with other names.
  const row = [...container.querySelectorAll('[data-field="fencer-row"]')].find((r) =>
    r.querySelector('.card-header .fencer-name')?.textContent?.startsWith(name),
  )!
  await fireEvent.click(row.querySelector('.card-header')!)
  await new Promise((r) => setTimeout(r, 10))
  return row as HTMLElement
}

describe('the row of a fencer, release 2', () => {
  it('FADMUI.10 the name is two fields; a changed name is saved with the button "Zapisz" (Q2 A)', async () => {
    const { container, props } = setup()
    await open(container, 'GRABOWIECKI')
    const first = container.querySelector('[data-field="first-name-input"]') as HTMLInputElement
    expect((container.querySelector('[data-field="surname-input"]') as HTMLInputElement).value).toBe('GRABOWIECKI')
    await fireEvent.input(first, { target: { value: 'Sławomir' } })
    const save = container.querySelector('[data-field="save-btn"]') as HTMLButtonElement
    expect(save.textContent?.trim()).toBe('Zapisz')
    await fireEvent.click(save)
    expect(props.onupdatename).toHaveBeenCalledWith(381, 'GRABOWIECKI', 'Sławomir')
    expect(props.onupdatebirthyear).toHaveBeenCalledWith(381, 1972, true)
  })

  it('FADMUI.11 an unchanged name is not saved', async () => {
    const { container, props } = setup()
    await open(container, 'GRABOWIECKI')
    await fireEvent.click(container.querySelector('[data-field="save-btn"]')!)
    expect(props.onupdatename).not.toHaveBeenCalled()
  })

  it('FADMUI.12 the origin line shows only for a fencer that an ingest made (S2)', async () => {
    const { container } = setup()
    await open(container, 'GRABOWIECKI')
    expect(container.querySelector('[data-field="origin-line"]')?.textContent).toContain('PEW3efs-2026-2027')
    expect(container.querySelector('[data-field="origin-line"]')?.textContent).toContain('kategorii V2')
    await open(container, 'CZERNIAK')
    expect(container.querySelector('[data-field="origin-line"]')).toBeNull()
  })

  it('FADMUI.13 the registrations show with the declared year and whether it fits the category (S2)', async () => {
    const { container, props } = setup()
    await open(container, 'GRABOWIECKI')
    expect(props.onfetchregistrations).toHaveBeenCalledWith(381)
    const reg = container.querySelector('[data-field="registration-row"]')!
    expect(reg.textContent).toContain('PEW5efs-2026-2027')
    expect(reg.textContent).toContain('1973')
    expect(container.querySelector('[data-field="registration-note"]')?.getAttribute('data-fits')).toBe('true')
  })

  it('FADMUI.14 with no registration, the row says so', async () => {
    const { container } = setup({ onfetchregistrations: vi.fn().mockResolvedValue([]) })
    await open(container, 'GRABOWIECKI')
    expect(container.querySelector('[data-field="no-registration"]')).not.toBeNull()
  })

  it('FADMUI.15 a typed year shows the results it moves; the box takes the place of the warning line (S10)', async () => {
    const { container } = setup()
    await open(container, 'CZERNIAK')
    const year = container.querySelector('[data-field="birth-year-input"]') as HTMLInputElement
    await fireEvent.input(year, { target: { value: '1977' } })
    const box = container.querySelector('[data-field="moves-box"]')!
    expect(box.getAttribute('data-total')).toBe('1')
    expect(box.textContent).toContain('PPW1-V2-M-SABRE-2025-2026')
    expect(container.querySelector('[data-field="moves-stay"]')).not.toBeNull()
    expect(container.querySelector('[data-field="inconsistency-flag"]')).toBeNull()
  })

  it('FADMUI.16 the two new actions: merge for each row, delete only for a fencer that an ingest made (S3)', async () => {
    const { container, props } = setup()
    await open(container, 'CZERNIAK')
    expect(container.querySelector('[data-field="delete-btn"]')).toBeNull()
    await fireEvent.click(container.querySelector('[data-field="merge-btn"]')!)
    expect(props.onmerge).toHaveBeenCalledWith(FENCERS[1])
    await open(container, 'GRABOWIECKI')
    await fireEvent.click(container.querySelector('[data-field="delete-btn"]')!)
    expect(props.ondelete).toHaveBeenCalledWith(FENCERS[0])
  })

  it('FADMUI.17 the PROD line shows the state of the send, with "Send to PROD again" (S4)', async () => {
    const sendStates = { 381: { txt_state: 'WRITTEN', txt_reason: 'updated', ts_updated: '2026-12-15T13:02:00Z' } }
    const { container, props } = setup({ sendStates })
    await open(container, 'GRABOWIECKI')
    const line = container.querySelector('[data-field="prod-line"]')!
    expect(line.getAttribute('data-state')).toBe('WRITTEN')
    await fireEvent.click(container.querySelector('[data-field="prod-again"]')!)
    expect(props.onsendagain).toHaveBeenCalledWith(381)
  })

  it('FADMUI.18 only a refused send has a mark in the list; the PROD page shows no PROD line (S4)', async () => {
    const sendStates = { 88: { txt_state: 'REFUSED', txt_reason: 'ID_OTHER_PERSON: PROD has INNY Karol', ts_updated: '2026-12-15T13:02:00Z' }, 381: { txt_state: 'WRITTEN', txt_reason: 'updated', ts_updated: '2026-12-15T13:02:00Z' } }
    const { container } = setup({ sendStates })
    expect(container.querySelectorAll('[data-field="prod-refused-badge"]').length).toBe(1)
    const { container: prodPage } = setup({ sendStates, showProd: false })
    await open(prodPage, 'GRABOWIECKI')
    expect(prodPage.querySelector('[data-field="prod-line"]')).toBeNull()
    expect(prodPage.querySelector('[data-field="prod-refused-badge"]')).toBeNull()
  })

  it('FADMUI.19 the list of deleted fencers, and the button that takes a delete back (Q1 A)', async () => {
    const deleted = [{ id_fencer_deleted: 7, id_fencer: 390, txt_surname: 'NOWACZYŃSKI', txt_first_name: 'Piotr', txt_event_code: 'PEW2efs-2026-2027', dt_deleted: '2026-12-03' }]
    const { container, props } = setup({ deleted })
    expect(container.querySelector('[data-field="deleted-list"]')?.textContent).toContain('NOWACZYŃSKI Piotr')
    await fireEvent.click(container.querySelector('[data-field="allow-deleted"]')!)
    expect(props.onallowdeleted).toHaveBeenCalledWith(7)
    const { container: none } = setup()
    expect(none.querySelector('[data-field="deleted-list"]')).toBeNull()
  })

  it('FADMUI.20 the filter starts where the view says (S1)', () => {
    const { container } = setup({ initialFilter: 'ESTIMATED' })
    expect((container.querySelector('[data-field="status-filter"]') as HTMLSelectElement).value).toBe('ESTIMATED')
  })
})
