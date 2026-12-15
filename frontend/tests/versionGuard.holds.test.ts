// VERGUARD.09 — the holds of the version guard (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.5).
// A move reloads the page and deletes what a user typed and did not send. Each
// window (role="dialog") holds the move while it is open, through the attachment
// {@attach holdMove} on its dialog element. The registration form holds from the
// first typed character until it sends the entry (the payment step).
// The custom elements use a shadow root, so the guard cannot find a window in the
// document: each window must hold by itself, and this test fails for a new window
// that does not.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, fireEvent, waitFor } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({
  fetchEventForRegistration: vi.fn(),
  matchRegistrationFencer: vi.fn(),
  fetchIdentityCandidates: vi.fn(() => Promise.resolve([])),
  confirmRegistrationIdentity: vi.fn(() => Promise.resolve(1)),
  createRegistration: vi.fn(),
  updateRegistration: vi.fn(),
  fetchEntryList: vi.fn(() => Promise.resolve([])),
  fetchEntryRanks: vi.fn(() => Promise.resolve([])),
  checkRegistrationName: vi.fn(() => Promise.resolve({ surnameIsGivenName: false, givenNameKnown: true })),
  fetchNameSuggestions: vi.fn(() => Promise.resolve([])),
  setRegistrationNameSource: vi.fn(() => Promise.resolve(undefined)),
}))
vi.mock('../src/lib/editToken', () => ({ newEditToken: vi.fn(() => 'tok-generated-0123456789abcdef') }))

import { fetchEventForRegistration, matchRegistrationFencer, createRegistration } from '../src/lib/api'
import { versionGuard } from '../src/lib/versionGuard'
import RegistrationForm from '../src/components/RegistrationForm.svelte'
import AdminSignInModal from '../src/components/AdminSignInModal.svelte'
import DrilldownModal from '../src/components/DrilldownModal.svelte'
import type { RegistrationEventInfo } from '../src/lib/types'

const sources = import.meta.glob('../src/**/*.svelte', { query: '?raw', import: 'default', eager: true }) as Record<string, string>

const WINDOWS = [
  'AdminMfaChallengeModal', 'AdminMfaEnrollModal', 'AdminSignInModal', 'CreateFencerFromAliasModal',
  'DisambiguationModal', 'DrilldownModal', 'EntryEdit', 'EventImportModal',
  'FencerActionConfirm', 'FencerSearchModal', 'RegistrationModal', 'SeasonRulesModal', 'TournamentImportModal',
]

const EVENT: RegistrationEventInfo = {
  id_event: 3,
  txt_code: 'PPW4-2025-2026',
  txt_name: 'IV Puchar Polski Weteranów',
  txt_season_code: 'SPWS-2025-2026',
  dt_start: '2099-06-01',
  dt_end: '2099-06-02',
  dt_registration_deadline: '2099-05-25',
  arr_weapons: ['EPEE', 'FOIL', 'SABRE'],
  num_entry_fee: 120,
  txt_entry_fee_currency: 'PLN',
  num_entry_fee_2w: 200,
  num_entry_fee_3w: 260,
  bool_use_spws_registration: true,
  url_registration: null,
  txt_payee: 'STOWARZYSZENIE TESTOWE',
  txt_iban: 'PL 00 0000 0000 0000 0000 0000 0000',
  txt_payment_source: 'ORGANIZER',
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('VERGUARD.09 the holds', () => {
  it('each window of the application holds the move through its dialog element', () => {
    const windows = Object.entries(sources).filter(([, src]) => src.includes('role="dialog"'))
    const names = windows.map(([path]) => path.split('/').pop()!.replace('.svelte', '')).sort()
    expect(names).toEqual([...WINDOWS].sort())
    for (const [path, src] of windows) {
      // The attribute only: DrilldownModal also names [role="dialog"] in a selector.
      const dialogs = (src.match(/\srole="dialog"(?=[\s>])/g) ?? []).length
      const holds = src.split('{@attach holdMove}').length - 1
      expect({ path, holds }).toEqual({ path, holds: dialogs })
      expect(src).toMatch(/import \{[^}]*\bholdMove\b[^}]*\} from '\.\.\/lib\/versionGuard'/)
    }
  })

  it('an open window holds, and a closed window releases', async () => {
    expect(versionGuard.isHeld()).toBe(false)
    const view = render(AdminSignInModal, { props: { open: true, error: '', onsubmit: () => {}, oncancel: () => {} } })
    expect(versionGuard.isHeld()).toBe(true)
    await view.rerender({ open: false, error: '', onsubmit: () => {}, oncancel: () => {} })
    expect(versionGuard.isHeld()).toBe(false)
    view.unmount()
  })

  it('a public window holds too', () => {
    const view = render(DrilldownModal, { props: { open: true, fencerName: 'TEST Fencer', onclose: () => {} } })
    expect(versionGuard.isHeld()).toBe(true)
    view.unmount()
    expect(versionGuard.isHeld()).toBe(false)
  })

  it('the registration form holds from the first typed character until it sends the entry', async () => {
    vi.mocked(fetchEventForRegistration).mockResolvedValue(EVENT)
    vi.mocked(matchRegistrationFencer).mockResolvedValue(42)
    vi.mocked(createRegistration).mockResolvedValue(99)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    expect(versionGuard.isHeld()).toBe(false)

    await fireEvent.input(container.querySelector('input[name="surname"]') as HTMLInputElement, { target: { value: 'k' } })
    expect(versionGuard.isHeld()).toBe(true)

    await fireEvent.input(container.querySelector('input[name="surname"]') as HTMLInputElement, { target: { value: 'kowalski' } })
    await fireEvent.input(container.querySelector('input[name="firstName"]') as HTMLInputElement, { target: { value: 'Jan' } })
    await fireEvent.input(container.querySelector('input[name="birthYear"]') as HTMLInputElement, { target: { value: '1970' } })
    await fireEvent.change(container.querySelector('select[name="gender"]') as HTMLSelectElement, { target: { value: 'M' } })
    await fireEvent.click(container.querySelector('input[type="checkbox"][value="EPEE"]') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => {
      if (!container.querySelector('button.reg-id-confirm') && !container.querySelector('input.reg-rodo-checkbox')) throw new Error('pending')
    })
    const confirm = container.querySelector('button.reg-id-confirm') as HTMLButtonElement | null
    if (confirm) await fireEvent.click(confirm)
    await findByText(/RODO/)
    expect(versionGuard.isHeld()).toBe(true)

    await fireEvent.click(container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
    expect(versionGuard.isHeld()).toBe(false)
  })
})
