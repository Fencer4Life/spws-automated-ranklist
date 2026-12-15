// Plan tests: 9.92, 9.93, 9.94
// See .claude/plans/spicy-humming-clover.md

import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'
import FencerSearchModal from '../src/components/FencerSearchModal.svelte'
import type { FencerListItem } from '../src/lib/types'

const MOCK_FENCERS: FencerListItem[] = [
  { id_fencer: 1, txt_surname: 'KOWALSKI', txt_first_name: 'Jan', int_birth_year: 1970, txt_club: 'WKS', enum_gender: 'M', bool_birth_year_estimated: false, txt_nationality: 'PL' },
  { id_fencer: 2, txt_surname: 'NOWAK', txt_first_name: 'Adam', int_birth_year: 1975, txt_club: null, enum_gender: 'M', bool_birth_year_estimated: false, txt_nationality: 'PL' },
  { id_fencer: 3, txt_surname: 'WIŚNIEWSKA', txt_first_name: 'Anna', int_birth_year: 1980, txt_club: 'AZS', enum_gender: 'F', bool_birth_year_estimated: false, txt_nationality: 'PL' },
]

describe('FencerSearchModal', () => {
  const defaultProps = {
    open: true,
    scrapedName: 'KOWALSKI Jan',
    fencers: MOCK_FENCERS,
    onconfirm: vi.fn(),
    onclose: vi.fn(),
  }

  // 9.92 — Renders search input and fencer list
  it('renders search input and fencer list', () => {
    const { container } = render(FencerSearchModal, { props: defaultProps })
    const searchInput = container.querySelector('[data-field="fencer-search-input"]')
    expect(searchInput).not.toBeNull()
    const fencerOptions = container.querySelectorAll('[data-field="fencer-option"]')
    expect(fencerOptions.length).toBe(3)
  })

  // 9.93 — Filters fencers by search query
  it('filters fencers by search query', async () => {
    const { container } = render(FencerSearchModal, { props: defaultProps })
    const searchInput = container.querySelector('[data-field="fencer-search-input"]') as HTMLInputElement
    await fireEvent.input(searchInput, { target: { value: 'NOWAK' } })

    const fencerOptions = container.querySelectorAll('[data-field="fencer-option"]')
    expect(fencerOptions.length).toBe(1)
    expect(fencerOptions[0].textContent).toContain('NOWAK')
  })

  // 9.94 — Confirm fires callback with selected fencer id
  it('confirm fires callback with selected fencer id', async () => {
    const onconfirm = vi.fn()
    const { container } = render(FencerSearchModal, { props: { ...defaultProps, onconfirm } })

    // Select the first fencer radio
    const radios = container.querySelectorAll('input[type="radio"]')
    await fireEvent.click(radios[0])

    const confirmBtn = container.querySelector('[data-field="confirm-btn"]') as HTMLButtonElement
    await fireEvent.click(confirmBtn)

    expect(onconfirm).toHaveBeenCalledTimes(1)
    expect(onconfirm).toHaveBeenCalledWith(1)
  })
})

// FADMUI.21–23 — one fencer search for each place that selects a fencer (S5, C4;
// the sheet of ADR-129 release 2, approved on 15 Dec 2026).
describe('FencerSearchModal as the one fencer search', () => {
  it('FADMUI.21 the caller gives the title, the context line and the confirm text', () => {
    const { container } = render(FencerSearchModal, {
      props: { open: true, fencers: MOCK_FENCERS, title: 'Przenieś alias do zawodnika', contextLabel: 'Alias:',
               scrapedName: 'KOWALSKY Jan', confirmLabel: 'Przenieś alias', onconfirm: vi.fn(), onclose: vi.fn() },
    })
    expect(container.querySelector('.modal-header h3')!.textContent).toBe('Przenieś alias do zawodnika')
    expect(container.querySelector('.scraped-info .label')!.textContent).toBe('Alias:')
    expect(container.querySelector('[data-field="confirm-btn"]')!.textContent!.trim()).toBe('Przenieś alias')
  })

  it('FADMUI.22 each line shows the fencer number; the search can start with a text and a fencer selected', () => {
    const { container } = render(FencerSearchModal, {
      props: { open: true, fencers: MOCK_FENCERS, initialQuery: 'nowak', initialPick: 2, onconfirm: vi.fn(), onclose: vi.fn() },
    })
    const options = container.querySelectorAll('[data-field="fencer-option"]')
    expect(options.length).toBe(1)
    expect(options[0].textContent).toContain('#2')
    expect((container.querySelector('[data-field="confirm-btn"]') as HTMLButtonElement).disabled).toBe(false)
  })

  it('FADMUI.23 the entry being merged is not offered as its own pair', () => {
    const { container } = render(FencerSearchModal, {
      props: { open: true, fencers: MOCK_FENCERS, excludeId: 1, onconfirm: vi.fn(), onclose: vi.fn() },
    })
    const names = [...container.querySelectorAll('[data-field="fencer-option"]')].map((o) => o.textContent)
    expect(names.some((n) => n?.includes('KOWALSKI'))).toBe(false)
    expect(names.length).toBe(2)
  })
})
