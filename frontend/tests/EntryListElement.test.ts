// Standalone entry list (register.html?view=list). The custom element renders
// the roster on its own, with no registration form around it — so unlike the
// modal it had no close affordance and, unlike the in-flow roster, no back
// button either. That left a visitor who followed the shared roster link with
// no route to the registration form at all.
//
// Closing the list here means returning to the registration form for the same
// event, which is the only thing there is to go back to on this page.

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({
  initClient: vi.fn(),
  fetchEventForRegistration: vi.fn(),
  fetchEntryList: vi.fn(),
  // FR-175: no ranks, as for an event whose box is not ticked.
  fetchEntryRanks: vi.fn(() => Promise.resolve([])),
}))
import { fetchEventForRegistration, fetchEntryList } from '../src/lib/api'
import EntryListElement from '../src/ce/EntryListElement.svelte'

const mockEvent = vi.mocked(fetchEventForRegistration)
const mockRows = vi.mocked(fetchEntryList)

beforeEach(() => {
  vi.clearAllMocks()
  // FR-195: an event before its start day; the list is open to a visitor.
  mockEvent.mockResolvedValue({ id_event: 3, txt_code: 'PPW1-2026-2027', dt_start: '2099-09-26' } as never)
  mockRows.mockResolvedValue([
    {
      id_registration: 1, id_event: 3, txt_surname: 'KOWALSKI', txt_first_name: 'Jan',
      enum_gender: 'M', arr_weapons: ['EPEE'], enum_age_category: 'V2',
    },
  ] as never)
})

describe('EntryListElement — standalone roster', () => {
  it('offers a close affordance that returns to the registration form for the same event', async () => {
    const assign = vi.fn()
    // jsdom forbids assigning location.href outright, so the component routes
    // through a seam we can observe rather than calling it directly.
    vi.stubGlobal('location', { ...window.location, assign, search: '?event=PPW1-2026-2027&view=list' })

    const { container, findByText } = render(EntryListElement, {
      props: { event: 'PPW1-2026-2027', demo: false },
    })
    await findByText('KOWALSKI Jan')

    const closeBtn = container.querySelector('button.el-close') as HTMLButtonElement
    expect(closeBtn).not.toBeNull()
    await fireEvent.click(closeBtn)

    expect(assign).toHaveBeenCalledWith('?event=PPW1-2026-2027')
    vi.unstubAllGlobals()
  })

  // FR-166, ELREM.13 — guard: the public page has no sign-in, so it never
  // passes the administrator setting. Proven by a mutation run.
  it('never offers „Usuń” on the public page', async () => {
    const { container, findByText } = render(EntryListElement, {
      props: { event: 'PPW1-2026-2027', demo: false },
    })
    await findByText('KOWALSKI Jan')
    expect(container.querySelector('button.el-remove')).toBeNull()
  })
})

// PASTEL.14 — FR-195: the public page of a started event says that the list
// is closed and reads no row.
describe('EntryListElement — a started event (FR-195)', () => {
  it('PASTEL.14: shows the line „closed” and no table', async () => {
    mockEvent.mockResolvedValue({ id_event: 3, txt_code: 'PPW1-2026-2027', dt_start: '2026-09-26' } as never)
    const { container, findByText } = render(EntryListElement, {
      props: { event: 'PPW1-2026-2027', demo: false },
    })
    await findByText('Lista zgłoszeń jest zamknięta od dnia zawodów.')
    expect(container.querySelector('table')).toBeNull()
    expect(mockRows).not.toHaveBeenCalled()
  })
})
