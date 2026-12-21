// LPARTS.10–13, LPARTS.16 — <spws-letter-parts> shows the parts only with the live
// letter key of the event (FR-205; plan
// doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3, E4 B, K3 A).
// The event and the key in this file are invented.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, waitFor } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({
  initClient: vi.fn(),
  fetchEventForRegistration: vi.fn(),
  fetchEventShortLinks: vi.fn(() => Promise.resolve(false)),
  checkEventLetterKey: vi.fn(),
}))
import { checkEventLetterKey, fetchEventForRegistration, initClient } from '../src/lib/api'
import LetterPartsElement from '../src/ce/LetterPartsElement.svelte'

const KEY = '11111111-2222-4333-8444-555555555555'
const INVALID = 'Ten link jest nieaktualny. Poproś SPWS o nowy link.'
const EVENT = {
  id_event: 87,
  txt_code: 'PPW3-2031-2032',
  txt_name: 'Turniej Zmyślony',
  txt_location: 'Miastowo',
  txt_venue_address: 'ul. Testowa 15',
  dt_start: '2032-01-31',
  dt_end: '2032-02-01',
  arr_weapons: ['EPEE'],
  num_entry_fee: 250,
  txt_entry_fee_currency: 'PLN',
  dt_registration_deadline: '2032-01-25',
  url_registration: 'https://example.org/register.html?event=PPW3-2031-2032',
  url_entry_list: null,
  url_invitation: null,
  bool_use_spws_registration: true,
}
const DB = { 'supabase-cert-url': 'https://cert.test', 'supabase-cert-key': 'anon' }

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/register.html')
  vi.mocked(fetchEventForRegistration).mockResolvedValue(EVENT as never)
  vi.mocked(checkEventLetterKey).mockResolvedValue(true)
})

describe('LPARTS.10–13, LPARTS.16 — the Parts page needs the live letter key', () => {
  it('LPARTS.10: a live key shows the parts; the key comes from the attribute k or from ?k=', async () => {
    const a = render(LetterPartsElement, { event: 'PPW3-2031-2032', k: KEY, ...DB })
    await waitFor(() => expect(a.container.querySelector('[data-tm="parts-word"]')).not.toBeNull())
    expect(initClient).toHaveBeenCalledWith('https://cert.test', 'anon')
    expect(checkEventLetterKey).toHaveBeenCalledWith(87, KEY)
    expect(a.container.textContent).not.toContain(INVALID)
    a.unmount()
    vi.mocked(checkEventLetterKey).mockClear()
    window.history.replaceState({}, '', `/register.html?event=PPW3-2031-2032&view=parts&k=${KEY}`)
    const b = render(LetterPartsElement, { event: 'PPW3-2031-2032', ...DB })
    await waitFor(() => expect(b.container.querySelector('[data-tm="parts-word"]')).not.toBeNull())
    expect(checkEventLetterKey).toHaveBeenCalledWith(87, KEY)
  })

  it('LPARTS.11: no key shows one line, no event name, no part and no button', async () => {
    const { container } = render(LetterPartsElement, { event: 'PPW3-2031-2032', ...DB })
    await waitFor(() => expect(container.textContent).toContain(INVALID))
    expect(container.textContent).not.toContain('Turniej Zmyślony')
    expect(container.querySelector('[data-tm]')).toBeNull()
    expect(container.querySelector('button')).toBeNull()
    expect(checkEventLetterKey).not.toHaveBeenCalled()
  })

  it('LPARTS.12: a replaced key shows the line and no part', async () => {
    vi.mocked(checkEventLetterKey).mockResolvedValue(false)
    const { container } = render(LetterPartsElement, { event: 'PPW3-2031-2032', k: KEY, ...DB })
    await waitFor(() => expect(container.textContent).toContain(INVALID))
    expect(container.textContent).not.toContain('Turniej Zmyślony')
    expect(container.querySelector('[data-tm="parts-word"]')).toBeNull()
  })

  it('LPARTS.13: a database error shows the line; an unknown event shows the line too', async () => {
    vi.mocked(checkEventLetterKey).mockRejectedValue(new Error('network'))
    const a = render(LetterPartsElement, { event: 'PPW3-2031-2032', k: KEY, ...DB })
    await waitFor(() => expect(a.container.textContent).toContain(INVALID))
    expect(a.container.querySelector('[data-tm="parts-word"]')).toBeNull()
    a.unmount()
    vi.mocked(fetchEventForRegistration).mockResolvedValue(null as never)
    const b = render(LetterPartsElement, { event: 'NO-SUCH-EVENT', k: KEY, ...DB })
    await waitFor(() => expect(b.container.textContent).toContain(INVALID))
  })

  it('LPARTS.16: demo shows the demo parts with no request and no key', async () => {
    const { container } = render(LetterPartsElement, { demo: true })
    await waitFor(() => expect(container.querySelector('[data-tm="parts-word"]')).not.toBeNull())
    expect(initClient).not.toHaveBeenCalled()
    expect(fetchEventForRegistration).not.toHaveBeenCalled()
    expect(checkEventLetterKey).not.toHaveBeenCalled()
    expect(container.textContent).not.toContain(INVALID)
  })
})
