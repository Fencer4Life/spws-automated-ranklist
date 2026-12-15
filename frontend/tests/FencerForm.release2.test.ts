// FADMUI.27–31 — one form to make a fencer (S6, C5) and the tab "Dopasowania"
// (S7, C6, D8 A); the sheet of ADR-129 release 2, approved on 15 Dec 2026.
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import CreateFencerFromAliasModal from '../src/components/CreateFencerFromAliasModal.svelte'
import IdentityManager from '../src/components/IdentityManager.svelte'
import type { MatchCandidate } from '../src/lib/types'

describe('one form to make a fencer (S6)', () => {
  const base = { open: true, alias: 'LUKOMSKI Zenek', fromFencerId: 199, categoryHint: 'V2', seasonEndYear: 2027, onclose: vi.fn() }

  it('FADMUI.27 the alias window is the one form: Polish texts, the accuracy of the year, an estimate from the category', async () => {
    const onconfirm = vi.fn()
    const { container } = render(CreateFencerFromAliasModal, { props: { ...base, onconfirm } })
    expect(container.querySelector('.modal-header h3')!.textContent).toBe('Nowy zawodnik')
    const accuracy = container.querySelector('[data-field="birth-year-estimated"]') as HTMLSelectElement
    expect(accuracy).not.toBeNull()
    await fireEvent.click(container.querySelector('[data-field="confirm-btn"]')!)
    expect(onconfirm).toHaveBeenCalledWith({
      txt_surname: 'LUKOMSKI', txt_first_name: 'Zenek', int_birth_year: 1972, enum_gender: 'M', bool_birth_year_estimated: true,
    })
  })

  it('FADMUI.28 the year must be in the registration range of FR-182, the rule of the database', async () => {
    const { container } = render(CreateFencerFromAliasModal, { props: { ...base, onconfirm: vi.fn() } })
    const year = container.querySelector('[data-field="birth-year-input"]') as HTMLInputElement
    await fireEvent.input(year, { target: { value: '1998' } }) // max = 2027 - 30 = 1997
    expect((container.querySelector('[data-field="confirm-btn"]') as HTMLButtonElement).disabled).toBe(true)
    expect(container.querySelector('[data-field="birth-year-range"]')).not.toBeNull()
  })
})

const C = (id: number, status: MatchCandidate['enum_status'], code: string): MatchCandidate => ({
  id_match: id, id_result: 900 + id, txt_scraped_name: 'LUKOMSKI Zenon', id_fencer: null, txt_fencer_name: null,
  num_confidence: null, enum_status: status, txt_admin_note: null, txt_tournament_code: code, enum_type: 'PEW',
  enum_tournament_gender: 'M', enum_fencer_gender: null,
})

describe('the tab "Dopasowania" (S7)', () => {
  const candidates = [C(1, 'APPROVED', 'PEW3-V4-M-FOIL-2026-2027'), C(2, 'AUTO_MATCHED', 'PEW3-V4-M-FOIL-2026-2027')]

  it('FADMUI.29 it opens on the filter "Wszystkie" with the title "Dopasowania"', () => {
    const { container } = render(IdentityManager, { props: { candidates, fencers: [], isAdmin: true } })
    expect((container.querySelector('[data-field="status-filter"]') as HTMLSelectElement).value).toBe('ALL')
    expect(container.querySelector('.queue-header h3')!.textContent).toBe('Dopasowania')
    expect(container.querySelectorAll('[data-field="candidate-row"]').length).toBe(2)
  })

  it('FADMUI.30 the row form is the one form: a suggested year from the category of the tournament', async () => {
    const { container } = render(IdentityManager, { props: { candidates, fencers: [], isAdmin: true } })
    await fireEvent.click(container.querySelectorAll('[data-field="candidate-row"] .card-header')[1])
    const hint = container.querySelector('[data-field="by-hint"]')!
    expect(hint.textContent).toContain('V4')
    expect(hint.textContent).toContain('1900–1957') // V4 has no upper age: estimateBirthYear
  })

  it('FADMUI.31 a typed year out of the range of FR-182 stops the save', async () => {
    const { container } = render(IdentityManager, { props: { candidates, fencers: [], isAdmin: true } })
    await fireEvent.click(container.querySelectorAll('[data-field="candidate-row"] .card-header')[1])
    await fireEvent.input(container.querySelector('[data-field="surname-input"]')!, { target: { value: 'LUKOMSKI' } })
    await fireEvent.input(container.querySelector('[data-field="first-name-input"]')!, { target: { value: 'Zenon' } })
    await fireEvent.input(container.querySelector('[data-field="birth-year-input"]')!, { target: { value: '2010' } })
    expect((container.querySelector('[data-field="save-btn"]') as HTMLButtonElement).disabled).toBe(true)
  })
})
