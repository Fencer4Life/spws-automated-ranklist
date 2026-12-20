// Phase 2 (P2.3-P2.6, ADR-079) — RegistrationForm.svelte: the standalone
// registration flow's step state machine (identity -> verify/rodo -> payment).
// Mocks the api module per the EventManager.test.ts pattern.

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, fireEvent, waitFor } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({
  fetchEventForRegistration: vi.fn(),
  matchRegistrationFencer: vi.fn(),
  fetchIdentityCandidates: vi.fn(),
  confirmRegistrationIdentity: vi.fn(),
  createRegistration: vi.fn(),
  updateRegistration: vi.fn(),
  fetchEntryList: vi.fn(),
  // FR-175: no ranks, as for an event whose box is not ticked.
  fetchEntryRanks: vi.fn(() => Promise.resolve([])),
  checkRegistrationName: vi.fn(),
  fetchNameSuggestions: vi.fn(),
  // FR-199: no club for a typed text, unless a test gives one.
  fetchClubSuggestions: vi.fn(() => Promise.resolve([])),
  setRegistrationNameSource: vi.fn(),
}))
import {
  fetchEventForRegistration,
  matchRegistrationFencer,
  fetchIdentityCandidates,
  confirmRegistrationIdentity,
  createRegistration,
  updateRegistration,
  fetchEntryList,
  checkRegistrationName,
  fetchNameSuggestions,
  fetchClubSuggestions,
  setRegistrationNameSource,
} from '../src/lib/api'
vi.mock('../src/lib/editToken', () => ({ newEditToken: vi.fn() }))
import { newEditToken } from '../src/lib/editToken'
import { setLocale, t } from '../src/lib/locale.svelte'
import en from '../src/lib/locales/en.json'
import pl from '../src/lib/locales/pl.json'
import RegistrationForm from '../src/components/RegistrationForm.svelte'
import type { NameSuggestion, RegistrationEventInfo } from '../src/lib/types'

const mockFetchEvent = vi.mocked(fetchEventForRegistration)
const mockMatch = vi.mocked(matchRegistrationFencer)
const mockCandidates = vi.mocked(fetchIdentityCandidates)
const mockConfirm = vi.mocked(confirmRegistrationIdentity)
const mockCreate = vi.mocked(createRegistration)
const mockEntryList = vi.mocked(fetchEntryList)
const mockUpdate = vi.mocked(updateRegistration)
const mockNewToken = vi.mocked(newEditToken)
const mockNameCheck = vi.mocked(checkRegistrationName)
const mockSuggest = vi.mocked(fetchNameSuggestions)
const mockClubs = vi.mocked(fetchClubSuggestions)
const mockSetSource = vi.mocked(setRegistrationNameSource)

const BASE_EVENT: RegistrationEventInfo = {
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
  txt_payee: 'STOWARZYSZENIE POLSKICH WETERANÓW SZERMIERKI',
  txt_iban: 'PL 06 1090 1665 0000 0001 5004 1549',
  txt_payment_source: 'ORGANIZER',
}

// An unmatched entrant now stops on the rung-6 name check before RODO: that is
// the path where we are about to mint a brand-new identity, so the canonical
// form is echoed back and confirmed. Matched entrants never see this screen —
// helpers that mock a hit deliberately do not call this.
async function passNameCheck(container: HTMLElement) {
  // Wait for whichever screen the ladder landed on — the name check for a
  // newcomer, or RODO directly for anyone the exact lookup matched.
  await waitFor(() => {
    const onCheck = container.querySelector('button.reg-id-confirm')
    const onRodo = container.querySelector('input.reg-rodo-checkbox')
    if (!onCheck && !onRodo) throw new Error('identity resolution still pending')
  })
  const confirm = container.querySelector('button.reg-id-confirm') as HTMLButtonElement | null
  if (confirm) await fireEvent.click(confirm)
}

beforeEach(() => {
  vi.clearAllMocks()
  // Default: nobody already on the roster, so the soft duplicate guard stays
  // quiet unless a test opts into it.
  mockEntryList.mockResolvedValue([])
  // Default: the near-miss lookup finds nobody, so an unmatched entrant is a
  // genuine newcomer and stops on the rung-6 name check. Tests that exercise
  // a near miss override this.
  mockCandidates.mockResolvedValue([])
  mockConfirm.mockResolvedValue(1)
  // Default: the name check sees nothing unusual (FR-167), so a newcomer gets
  // today's name check. RFNAME.10-14 opt into the reversed-fields answer.
  mockNameCheck.mockResolvedValue({ surnameIsGivenName: false, givenNameKnown: true })
  mockNewToken.mockReturnValue('tok-generated-0123456789abcdef')
  // FR-173: the name list finds nobody unless a test opts in, so every test
  // written before it sees today's form.
  mockSuggest.mockResolvedValue([])
  mockSetSource.mockResolvedValue(undefined)
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } })
})

async function fillIdentity(container: HTMLElement, overrides: Partial<{ surname: string; firstName: string; birthYear: string }> = {}) {
  const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
  const firstNameInput = container.querySelector('input[name="firstName"]') as HTMLInputElement
  const byInput = container.querySelector('input[name="birthYear"]') as HTMLInputElement
  await fireEvent.input(surnameInput, { target: { value: overrides.surname ?? 'kowalski' } })
  await fireEvent.input(firstNameInput, { target: { value: overrides.firstName ?? 'Jan' } })
  await fireEvent.input(byInput, { target: { value: overrides.birthYear ?? '1970' } })
  // Gender has no default any more — a pre-set 'M' silently recorded every
  // woman who never touched the select, and that value reaches the ranking
  // category, the entry list and the FTL seed.
  const genderSelect = container.querySelector('select[name="gender"]') as HTMLSelectElement
  await fireEvent.change(genderSelect, { target: { value: 'M' } })
  const epeeCheckbox = container.querySelector('input[type="checkbox"][value="EPEE"]') as HTMLInputElement
  await fireEvent.click(epeeCheckbox)
}

describe('RegistrationForm — event resolution + expiry gating (P2.4, D10)', () => {
  it('shows the identity step when the event is open', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    expect(container.querySelector('input[name="surname"]')).not.toBeNull()
  })

  it('shows not-found state when the event code does not resolve', async () => {
    mockFetchEvent.mockResolvedValue(null)
    const { findByText } = render(RegistrationForm, { props: { eventCode: 'NOPE' } })
    await findByText(/Nie znaleziono wydarzenia/)
  })

  it('shows external-registration state when bool_use_spws_registration is false', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, bool_use_spws_registration: false, url_registration: 'https://example.com/reg' })
    const { findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText(/poza tym systemem/)
  })

  it('shows closed state when past the registration deadline but before dt_end', async () => {
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      dt_registration_deadline: '2020-01-01',
      dt_start: '2020-01-05',
      dt_end: '2099-01-10',
    })
    const { findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText(/Zapisy zamknięte/)
  })

  it('shows expired state when past dt_end', async () => {
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      dt_registration_deadline: '2020-01-01',
      dt_start: '2020-01-05',
      dt_end: '2020-01-10',
    })
    const { findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText(/link wygasł/)
  })
})

describe('RegistrationForm — identity step (P2.3)', () => {
  it('uppercases the surname as it is typed', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
    await fireEvent.input(surnameInput, { target: { value: 'kowalski' } })
    expect(surnameInput.value).toBe('KOWALSKI')
  })

  it('computes the V-cat live from birth year and season end year', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const byInput = container.querySelector('input[name="birthYear"]') as HTMLInputElement
    await fireEvent.input(byInput, { target: { value: '1971' } }) // 2026-1971=55 -> V2
    await findByText('V2')
  })

  it('computes the fee from the number of selected weapons using the event tiers', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const epee = container.querySelector('input[type="checkbox"][value="EPEE"]') as HTMLInputElement
    const foil = container.querySelector('input[type="checkbox"][value="FOIL"]') as HTMLInputElement
    await fireEvent.click(epee)
    await findByText('120 PLN')
    await fireEvent.click(foil)
    await findByText('200 PLN')
  })

  it('disables Continue until surname/firstName/birthYear/weapon are all filled', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const continueBtn = container.querySelector('button.reg-continue') as HTMLButtonElement
    expect(continueBtn.disabled).toBe(true)
    await fillIdentity(container)
    expect(continueBtn.disabled).toBe(false)
  })
})

describe('RegistrationForm — routing after identity (P2.4, ADR-079 §2)', () => {
  it('routes to RODO on an exact match (Path A)', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(42)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    expect(mockMatch).toHaveBeenCalledWith('KOWALSKI', 'Jan', 1970)
  })

  // Supersedes "routes to the email-verify coming-soon panel on no match".
  // That panel was a dead end: no registration was ever written, so every
  // newcomer — and everyone whose stored birth year was only an ingestion
  // estimate — was refused outright. A miss now continues to RODO and is
  // written with id_fencer NULL. tbl_registration carries the full declaration
  // on its own, vw_registration_entry_list does not join tbl_fencer, and the
  // FTL seed exporter already handles unranked registrants — so the fencer
  // reaches the roster and the organizer's seed file without tbl_fencer ever
  // being written (ADR-079 §1 read-only invariant intact; the real fencer row
  // is created at result ingestion, §3).
  it('routes an unmatched fencer to RODO and warns that they are new', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await findByText(/nie znaleźliśmy cię/i)
  })

  it('writes the unmatched registration with a null fencer id', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() =>
      expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ fencerId: null, birthYear: 1970 })),
    )
  })

  it('trims padded names before the match lookup and the write', async () => {
    // canContinue validated with .trim() but the RAW strings were submitted, so
    // a trailing space typed by the fencer was persisted verbatim — two of the
    // first fourteen live PROD entries were stored as "Gary " and "KUCIĘBA ".
    // The database trigger trg_trim_registration_names covers callers that never
    // touch this form; this pins the form boundary itself.
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(102)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: '  kowalski  ', firstName: '  Jan  ' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(mockMatch).toHaveBeenCalledWith('KOWALSKI', 'Jan', 1970))
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() =>
      expect(mockCreate).toHaveBeenCalledWith(
        expect.objectContaining({ surname: 'KOWALSKI', firstName: 'Jan' }),
      ),
    )
  })

  it('warns when someone with the same name is already on the entry list', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockEntryList.mockResolvedValue([
      {
        id_registration: 7,
        id_event: 3,
        txt_surname: 'KOWALSKI',
        txt_first_name: 'Jan',
        enum_gender: 'M',
        arr_weapons: ['EPEE'],
        enum_age_category: 'V1',
      },
    ] as never)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/jest już zawodnik/i)
  })

  it('keeps Continue disabled until a gender is chosen', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
    const firstNameInput = container.querySelector('input[name="firstName"]') as HTMLInputElement
    const byInput = container.querySelector('input[name="birthYear"]') as HTMLInputElement
    await fireEvent.input(surnameInput, { target: { value: 'nowak' } })
    await fireEvent.input(firstNameInput, { target: { value: 'Anna' } })
    await fireEvent.input(byInput, { target: { value: '1975' } })
    await fireEvent.click(container.querySelector('input[type="checkbox"][value="EPEE"]') as HTMLInputElement)
    expect((container.querySelector('button.reg-continue') as HTMLButtonElement).disabled).toBe(true)
    await fireEvent.change(container.querySelector('select[name="gender"]') as HTMLSelectElement, {
      target: { value: 'F' },
    })
    expect((container.querySelector('button.reg-continue') as HTMLButtonElement).disabled).toBe(false)
  })
})

describe('RegistrationForm — RODO gate + payment (P2.5/P2.6)', () => {
  async function toRodo(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(42)
    mockCreate.mockResolvedValue(99)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
  }

  it('accept without ticking the checkbox does not submit and flags the checkbox invalid', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    const acceptBtn = container.querySelector('button.reg-rodo-accept') as HTMLButtonElement
    const checkbox = container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement
    expect(checkbox.classList.contains('reg-invalid')).toBe(false)
    await fireEvent.click(acceptBtn)
    expect(mockCreate).not.toHaveBeenCalled()
    expect(checkbox.classList.contains('reg-invalid')).toBe(true)
  })

  // v1.2 since FR-169 (D3): the consent screen names the country as a public detail.
  // v1.3 since ADR-126 (D8): the consent screen has one sentence about the anonymous counts.
  // v1.5 since FR-199 (D6 = A): the club line names the public results.
  it('ticking the checkbox clears the invalid flag, then accept writes with consentVersion v1.5', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    const acceptBtn = container.querySelector('button.reg-rodo-accept') as HTMLButtonElement
    const checkbox = container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement
    await fireEvent.click(acceptBtn)
    expect(checkbox.classList.contains('reg-invalid')).toBe(true)
    await fireEvent.click(checkbox)
    expect(checkbox.classList.contains('reg-invalid')).toBe(false)
    await fireEvent.click(acceptBtn)
    await waitFor(() => expect(mockCreate).toHaveBeenCalled())
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        eventId: 3,
        surname: 'KOWALSKI',
        firstName: 'Jan',
        birthYear: 1970,
        fencerId: 42,
        consentVersion: 'v1.5',
        clubId: null,
      }),
    )
  })

  it('shows the payment screen with computed title + amount after RODO accept', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
    await findByText('120 PLN')
  })

  // The affordance no longer navigates anywhere. It used to be an <a> to
  // ?event=X&view=list, which made register.html mount spws-entry-list INSTEAD
  // of spws-registration — a full page load that destroyed the form and with
  // it the only copy of the transfer data. register.html still honours that
  // URL for cold visitors; the in-flow path just stopped using it.
  it('the entry-list affordance is a button, not a navigation link', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
    expect(container.querySelector('a.reg-entry-list-link')).toBeNull()
    expect(container.querySelector('button.reg-entry-list-link')).not.toBeNull()
  })

  // The regression this whole change exists for. Opening the roster used to
  // unmount the form — a page load on register.html, an {:else} branch in
  // RegistrationModal — and the payment details are $derived from form state,
  // so they were unrecoverable without registering again.
  it('opens the roster in place and comes back with the payment details intact', async () => {
    mockEntryList.mockResolvedValue([
      { id_registration: 7, id_event: 3, txt_surname: 'WHITLEY', txt_first_name: 'Gary', enum_gender: 'M', arr_weapons: ['EPEE'], enum_age_category: 'V3' },
    ] as never)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')

    await fireEvent.click(container.querySelector('button.reg-entry-list-link') as HTMLButtonElement)
    await findByText('WHITLEY Gary')

    const back = container.querySelector('button.el-back') as HTMLButtonElement
    expect(back).not.toBeNull()
    await fireEvent.click(back)

    // Not merely "the payment step is showing" — the derived transfer title and
    // amount must still be populated. A back button that returned to a blank
    // payment panel would satisfy a weaker assertion.
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
    await findByText('120 PLN')
  })

  it('the in-flow roster carries a close control even standalone, where no onclose is supplied', async () => {
    // The × is the affordance people reach for in a card's corner. On the
    // standalone page RegistrationForm receives no onclose (there is no parent
    // to dismiss to), so the roster had a back button and no ×. Here it closes
    // the list the same way back does — returning to the step it was opened
    // from — rather than being absent.
    mockEntryList.mockResolvedValue([
      { id_registration: 7, id_event: 3, txt_surname: 'WHITLEY', txt_first_name: 'Gary', enum_gender: 'M', arr_weapons: ['EPEE'], enum_age_category: 'V3' },
    ] as never)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('input[type="checkbox"].reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')

    await fireEvent.click(container.querySelector('button.reg-entry-list-link') as HTMLButtonElement)
    await findByText('WHITLEY Gary')

    const closeBtn = container.querySelector('button.el-close') as HTMLButtonElement
    expect(closeBtn).not.toBeNull()
    await fireEvent.click(closeBtn)

    // Back on the payment step with the transfer details intact — closing the
    // list must not discard what the fencer came back for.
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
    await findByText('120 PLN')
  })

  it('returns to the closed step, not payment, when the roster was opened from it', async () => {
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      dt_registration_deadline: '2020-01-01',
      dt_start: '2020-01-05',
      dt_end: '2099-01-10',
    })
    mockEntryList.mockResolvedValue([
      { id_registration: 7, id_event: 3, txt_surname: 'WHITLEY', txt_first_name: 'Gary', enum_gender: 'M', arr_weapons: ['EPEE'], enum_age_category: 'V3' },
    ] as never)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText(/Zapisy zamknięte/)

    // The closed step styles the affordance as .reg-btn, not .reg-entry-list-link.
    await fireEvent.click(container.querySelector('button.reg-btn') as HTMLButtonElement)
    await findByText('WHITLEY Gary')
    await fireEvent.click(container.querySelector('button.el-back') as HTMLButtonElement)

    // Whoever arrives after the deadline never reached a payment screen, so
    // back must not invent one.
    await findByText(/Zapisy zamknięte/)
  })
})

describe('RegistrationForm — payment deadline note', () => {
  async function toPayment(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockMatch.mockResolvedValue(42)
    mockCreate.mockResolvedValue(99)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
  }

  // Quotes dt_registration_deadline — the same date COALESCE(deadline, start)
  // that fn_create_registration's D10 guard enforces — rather than the old
  // hand-written "12 hours before the event starts", which matched no actual
  // rule in the system.
  it('quotes the event registration deadline', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, dt_registration_deadline: '2099-05-25' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText(/25 maja 2099/)
  })

  it('falls back to dt_start when the event has no explicit deadline', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, dt_registration_deadline: null, dt_start: '2099-06-01' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText(/1 czerwca 2099/)
  })

  it('uses the generic wording when the event carries no dates at all', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, dt_registration_deadline: null, dt_start: null, dt_end: null })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText(/przed terminem rejestracji/)
  })
})

describe('RegistrationForm — write failure and back navigation', () => {
  async function toRodo(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(42)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
  }

  // fn_create_registration RAISEs once the D10 window guard trips, and the
  // network can fail outright. Before this, the rejected promise left the
  // fencer pressing a button that did nothing at all.
  it('surfaces an error instead of failing silently when the write rejects', async () => {
    mockCreate.mockRejectedValue(new Error('Registration window closed for event 3'))
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText(/nie udało się zapisać/i)
    // and the fencer is still on the consent step, not stranded
    expect(container.querySelector('button.reg-rodo-accept')).not.toBeNull()
  })

  it('goes back to the identity step so a mistyped birth year can be corrected', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toRodo(container, findByText)
    await fireEvent.click(container.querySelector('button.reg-back') as HTMLButtonElement)
    const byInput = await waitFor(() => {
      const el = container.querySelector('input[name="birthYear"]') as HTMLInputElement
      expect(el).not.toBeNull()
      return el
    })
    // the earlier answers survive the round trip
    expect(byInput.value).toBe('1970')
    expect((container.querySelector('input[name="surname"]') as HTMLInputElement).value).toBe('KOWALSKI')
  })
})

describe('RegistrationForm — modal-embed close affordance', () => {
  it('renders no close button by default (standalone page has nowhere to close to)', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    expect(container.querySelector('button.reg-close')).toBeNull()
  })

  it('renders a close button and calls onclose when provided (modal-embed)', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const onclose = vi.fn()
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026', onclose } })
    await findByText('IV Puchar Polski Weteranów')
    const closeBtn = container.querySelector('button.reg-close') as HTMLButtonElement
    expect(closeBtn).not.toBeNull()
    await fireEvent.click(closeBtn)
    expect(onclose).toHaveBeenCalled()
  })
})

// Edit capability (2026-08-28). The create path dedupes an unmatched entrant BY
// the declared name and birth year, so re-submitting a corrected spelling
// inserts a SECOND row rather than fixing the first — proven on LOCAL. Editing
// therefore goes through a different RPC, authorised by a token the browser
// generates and keeps, because id_registration is published by the entry list
// and cannot authorise anything.
// The account shown on the payment step is resolved server-side — the event's
// own override, else the organizer's default — and arrives with the event. It
// used to be a module constant compiled into the bundle, identical for every
// event, which is why an organizer other than SPWS could not run registration.
// The entry fee is not always in złoty: tbl_event carries txt_entry_fee_currency
// and EUR events exist. The amount was hardcoded "PLN" in four places — the fee
// box on the first screen, the payment panel, its copy button and "copy all" —
// so a fencer entering a euro-priced event was quoted, and would have paid, the
// wrong currency.
describe('RegistrationForm — entry fee currency', () => {
  async function toPayment(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
  }

  it('quotes the fee in the event currency on the first screen', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: 'EUR' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    expect(container.querySelector('.reg-feeval')?.textContent).toContain('EUR')
    expect(container.querySelector('.reg-feeval')?.textContent).not.toContain('PLN')
  })

  it('carries that currency through to the payment panel', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: 'EUR' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText('120 EUR')
  })

  it('copies the amount in the event currency, not the one on screen', async () => {
    // Same contract as the account rows: the panel and the clipboard must never
    // disagree. A euro-priced event that copied "120 PLN" would put the wrong
    // amount in the fencer's transfer, which is worse than merely misreading it.
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: 'EUR' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    const rows = Array.from(container.querySelectorAll('.reg-prow'))
    const amountRow = rows[rows.length - 1]
    await fireEvent.click(amountRow.querySelector('button.reg-cp') as HTMLButtonElement)
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('120 EUR')
  })

  it('carries the currency into "copy everything" as well', async () => {
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: 'EUR' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await fireEvent.click(container.querySelector('.reg-phead button.reg-cp') as HTMLButtonElement)
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining('120 EUR'))
  })

  it('treats a blank currency as unstated', async () => {
    // Whitespace is not a currency. The column is free text with a 'PLN' default,
    // so a cleared-but-not-nulled value is reachable from the editor.
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: '   ' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText('120 PLN')
  })

  it('falls back to PLN when the event states no currency', async () => {
    // Most events carry null; the association's home currency is the sane
    // default and preserves what those events already showed.
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_entry_fee_currency: null })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText('120 PLN')
  })
})

describe('RegistrationForm — the payment account comes from the event', () => {
  async function toPayment(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
  }

  it('shows the account the event resolves, not a hardcoded one', async () => {
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      txt_payee: 'KLUB ORGANIZATORA',
      txt_iban: 'PL 27 1140 2004 0000 3002 0135 5387',
      txt_payment_source: 'EVENT',
    })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    await findByText('KLUB ORGANIZATORA')
    await findByText('PL 27 1140 2004 0000 3002 0135 5387')
  })

  it('invents no account when the event supplies none', async () => {
    // The transitional fallback is gone (ADR-079 open item 8, resolved once PROD
    // carried migration 20260902000001). Showing the association's account for an
    // event that resolves none would mask a misconfiguration behind a plausible
    // number — and defeat the point of the toggle guard, which exists to stop
    // that state being created at all.
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      txt_payee: null,
      txt_iban: null,
      txt_payment_source: 'NONE',
    } as never)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    const values = Array.from(container.querySelectorAll('.reg-pv')).map((e) => e.textContent?.trim())
    expect(values).not.toContain('PL 06 1090 1665 0000 0001 5004 1549')
    expect(values).not.toContain('STOWARZYSZENIE POLSKICH WETERANÓW SZERMIERKI')
  })

  it('copies the same account it displays', async () => {
    // The panel and the clipboard must never disagree: a fencer pastes what the
    // copy button gave them, not what they read.
    mockFetchEvent.mockResolvedValue({
      ...BASE_EVENT,
      txt_payee: 'KLUB ORGANIZATORA',
      txt_iban: 'PL 27 1140 2004 0000 3002 0135 5387',
      txt_payment_source: 'EVENT',
    })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    const rows = Array.from(container.querySelectorAll('.reg-pv')).map((e) => e.textContent?.trim())
    expect(rows).toContain('PL 27 1140 2004 0000 3002 0135 5387')
  })
})

describe('RegistrationForm — correcting a submitted declaration', () => {
  async function toPayment(container: HTMLElement, findByText: (m: string | RegExp) => Promise<HTMLElement>) {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
  }

  it('mints a handle and sends it with the registration', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({ editToken: 'tok-generated-0123456789abcdef' }),
    )
  })

  it('persists nothing — the handle lives only as long as the form does', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    // localStorage bound the capability to one origin and one device. A fencer
    // returning later re-enters their declared tuple instead, which upserts onto
    // their row and mints a fresh handle. Nothing may be written to the device.
    const store = globalThis.localStorage as Storage | undefined
    const wrote = store && typeof store.length === 'number' ? store.length : 0
    expect(wrote).toBe(0)
  })

  it('offers an edit route from the payment step, prefilled with what was submitted', async () => {
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)

    await fireEvent.click(container.querySelector('button.reg-edit') as HTMLButtonElement)
    const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
    expect(surnameInput).not.toBeNull()
    expect(surnameInput.value).toBe('KOWALSKI')
  })

  it('saving a corrected surname calls updateRegistration, never createRegistration again', async () => {
    mockUpdate.mockResolvedValue(101)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    expect(mockCreate).toHaveBeenCalledTimes(1)

    await fireEvent.click(container.querySelector('button.reg-edit') as HTMLButtonElement)
    const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
    await fireEvent.input(surnameInput, { target: { value: 'kowalsky' } })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)

    await waitFor(() =>
      expect(mockUpdate).toHaveBeenCalledWith(
        expect.objectContaining({ idRegistration: 101, surname: 'KOWALSKY' }),
      ),
    )
    // A second create would be the bug this whole change exists to prevent.
    expect(mockCreate).toHaveBeenCalledTimes(1)
  })

  it('a fencer returning after the handle is gone re-enters the tuple and edits from there', async () => {
    // No prefill and no restore: without persistence there is nothing on the
    // device to restore from. Re-submitting the declared tuple upserts onto the
    // same row and hands back a working handle, which is what makes the
    // correction possible at all.
    mockUpdate.mockResolvedValue(101)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await toPayment(container, findByText)
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({ editToken: 'tok-generated-0123456789abcdef' }),
    )

    await fireEvent.click(container.querySelector('button.reg-edit') as HTMLButtonElement)
    await fireEvent.input(container.querySelector('input[name="surname"]') as HTMLInputElement, {
      target: { value: 'poprawione' },
    })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() =>
      expect(mockUpdate).toHaveBeenCalledWith(
        expect.objectContaining({ editToken: 'tok-generated-0123456789abcdef', surname: 'POPRAWIONE' }),
      ),
    )
  })
})

// ---------------------------------------------------------------------------
// RODO is the Polish name for the regulation; GDPR is the English one. The
// consent step is the one screen a fencer is asked to read carefully, so the
// English version has to name the law the way an English reader knows it.
// ---------------------------------------------------------------------------
describe('RegistrationForm — the consent notice names the right law', () => {
  afterEach(() => setLocale('pl'))

  it('GDPR.1: the English notice says GDPR, never RODO', () => {
    setLocale('en')
    expect(t('reg_rodo_title')).toContain('GDPR')
    expect(t('reg_rodo_title')).not.toContain('RODO')
  })

  it('GDPR.2: the Polish notice still says RODO', () => {
    setLocale('pl')
    expect(t('reg_rodo_title')).toContain('RODO')
  })

  it('GDPR.3: no English string in the consent step says RODO', () => {
    setLocale('en')
    const consentKeys = Object.keys(en).filter((k) => k.startsWith('reg_rodo_'))
    expect(consentKeys.length).toBeGreaterThan(10)
    const offenders = consentKeys.filter((k) => /\bRODO\b/.test(t(k)))
    // The word boundary keeps a word that only contains "rodo" out of this.
    expect(offenders).toEqual([])
  })

  it('GDPR.4: the consent screen gives the contact address kontakt@weteraniszermierki.pl in both locales', () => {
    // The user, 2026-12-20: rodo@spws.pl does not exist.
    // The user, 2026-12-20, gave the words of the Polish line: "Administrator: SPWS · email: …".
    expect(pl.reg_rodo_controller).toBe('Administrator: SPWS · email: kontakt@weteraniszermierki.pl')
    expect(en.reg_rodo_controller).toBe('Controller: SPWS · email: kontakt@weteraniszermierki.pl')
    for (const locale of [pl, en] as Record<string, string>[]) {
      expect(locale.reg_rodo_controller).not.toContain('rodo@spws.pl')
    }
  })
})

// ---------------------------------------------------------------------------
// The identity block (plan 2026-09-12 §4, §5, §7).
//
// fn_match_registration_fencer matches the exact tuple and nothing else. That
// strictness can never merge two people, but it means a near miss — a birth
// year off by one, two names in each other's boxes — is indistinguishable from
// a newcomer, so the same fencer reaches the organizer's software twice. On
// PROD, all seven of PPW1-2026-2027's unmatched registrations were near misses.
//
// The first test below is the one that matters most: the 36 that already match
// must keep taking the existing fast path, with no extra lookup and no prompt.
// ---------------------------------------------------------------------------
describe('RegistrationForm — identity resolution ladder', () => {
  // 6.30 — RUNG 1, THE REGRESSION THAT PROTECTS THE OTHER 36. A clean exact
  // match must not consult the near-miss lookup at all, must show no prompt,
  // and must write nothing to the fencer table.
  it('a matching registration takes the fast path — no second lookup, no prompt', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(42)
    mockCreate.mockResolvedValue(99)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText(/RODO/)
    expect(mockCandidates).not.toHaveBeenCalled()
    expect(container.querySelector('.reg-idcheck')).toBeNull()
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalled())
    expect(mockConfirm).not.toHaveBeenCalled()
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ fencerId: 42 }))
  })

  // 6.31 — RUNG 3. The B prompt names the fencer we hold in canonical form,
  // and echoes what was typed beside it. This is KRZYSZTOF Łęcki vs #168.
  it('renders the swap alert in canonical form when the name fields are exchanged', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCandidates.mockResolvedValue([
      { idFencer: 168, surname: 'Łęcki', firstName: 'Krzysztof', birthYear: 1991, birthYearEstimated: false, kind: 'SWAPPED' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'Krzysztof', firstName: 'Łęcki', birthYear: '1991' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText('ŁĘCKI Krzysztof')
    await findByText(/KRZYSZTOF Łęcki/)
  })

  // 6.32 — accepting the swap needs NO master-data write: rewriting the two
  // fields is the entire fix, and the fencer matches cleanly ever after.
  it('accepting the swap rewrites the fields and links the fencer without writing tbl_fencer', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 168, surname: 'Łęcki', firstName: 'Krzysztof', birthYear: 1991, birthYearEstimated: false, kind: 'SWAPPED' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'Krzysztof', firstName: 'Łęcki', birthYear: '1991' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-accept')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-accept') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalled())
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({ surname: 'Łęcki', firstName: 'Krzysztof', fencerId: 168 }),
    )
    expect(mockConfirm).not.toHaveBeenCalled()
  })

  // 6.33 — "leave it as I typed it" is believed without argument.
  it('declining the swap writes the declaration exactly as typed', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 168, surname: 'Łęcki', firstName: 'Krzysztof', birthYear: 1991, birthYearEstimated: false, kind: 'SWAPPED' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'Krzysztof', firstName: 'Łęcki', birthYear: '1991' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-keep')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-keep') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalled())
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({ surname: 'KRZYSZTOF', firstName: 'Łęcki', fencerId: null }),
    )
    expect(mockConfirm).not.toHaveBeenCalled()
  })

  // 6.34 — RUNG 5, answer one: the declaration wins and the master row is
  // corrected. This is BUJKO Paulina 1982 against #30's confirmed 1979.
  it('"my year is right" corrects the master birth year via ADOPT_DECLARED', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 30, surname: 'BUJKO', firstName: 'Paulina', birthYear: 1979, birthYearEstimated: false, kind: 'BY_DIFFERS' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'BUJKO', firstName: 'Paulina', birthYear: '1982' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-adopt')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-adopt') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockConfirm).toHaveBeenCalled())
    // The declared year is what gets written, and the confirmation is replayed
    // against the row that was just created — the edit token is the capability.
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ birthYear: 1982, fencerId: 30 }))
    expect(mockConfirm).toHaveBeenCalledWith(
      expect.objectContaining({ idRegistration: 101, idFencer: 30, action: 'ADOPT_DECLARED' }),
    )
  })

  // 6.35 — RUNG 5, answer two: the declaration was the typo, so the
  // REGISTRATION moves to the table's year and the fencer row is untouched.
  it('"I mistyped" corrects the registration and leaves the fencer alone', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 280, surname: 'STAŃCZYK', firstName: 'Marcin', birthYear: 1980, birthYearEstimated: false, kind: 'BY_DIFFERS' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'STAŃCZYK', firstName: 'Marcin', birthYear: '1979' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-fix')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-fix') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockConfirm).toHaveBeenCalled())
    // The corrected year must reach the registration write too, or the form
    // would go on submitting the year the fencer just disowned.
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ birthYear: 1980, fencerId: 280 }))
    expect(mockConfirm).toHaveBeenCalledWith(
      expect.objectContaining({ idFencer: 280, action: 'FIX_REGISTRATION' }),
    )
  })

  // 6.36 — RUNG 5, answer three: nothing is linked and nothing is written.
  it('"someone else" links nothing and writes nothing', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 30, surname: 'BUJKO', firstName: 'Paulina', birthYear: 1979, birthYearEstimated: false, kind: 'BY_DIFFERS' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'BUJKO', firstName: 'Paulina', birthYear: '1982' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-other')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-other') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalled())
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({ birthYear: 1982, fencerId: null }),
    )
    expect(mockConfirm).not.toHaveBeenCalled()
  })

  // 6.37 — THE MŁYNEK CASE. Two people share a name, 33 years apart, and one
  // of them carries 19 results. Both must be offered: picking one in software
  // is the unrecoverable mistake this whole design exists to refuse.
  it('lists every candidate when two fencers share a name', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCandidates.mockResolvedValue([
      { idFencer: 197, surname: 'MŁYNEK', firstName: 'Janusz', birthYear: 1951, birthYearEstimated: false, kind: 'BY_DIFFERS' },
      { idFencer: 356, surname: 'MŁYNEK', firstName: 'Janusz', birthYear: 1984, birthYearEstimated: false, kind: 'BY_DIFFERS' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    // 1990, not 1999: a declared year differs from both namesakes; 1999 is
    // younger than V0 for 2025/26 and FR-168 keeps „Dalej” off for it.
    await fillIdentity(container, { surname: 'MŁYNEK', firstName: 'Janusz', birthYear: '1990' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelectorAll('.reg-idcheck').length).toBe(2))
    await findByText(/1951/)
    await findByText(/1984/)
  })

  // 6.38 — RUNG 4. We hold this person with no birth year at all, which the
  // exact matcher structurally cannot reach. Nothing contradicts the
  // declaration, so it is populated silently — no prompt, no question.
  it('populates a null birth year silently, with no prompt', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 501, surname: 'KOWALSKI', firstName: 'Jan', birthYear: null, birthYearEstimated: false, kind: 'BY_NULL' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText(/RODO/)
    expect(container.querySelector('.reg-idcheck')).toBeNull()
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockConfirm).toHaveBeenCalled())
    expect(mockConfirm).toHaveBeenCalledWith(
      expect.objectContaining({ idFencer: 501, action: 'ADOPT_DECLARED' }),
    )
  })

  // 6.38b — RUNG 4 MUST NOT PICK BETWEEN NAMESAKES. ADR-093's lookup returns
  // every candidate precisely so that "software never picks", and PROD carries
  // two live same-name pairs (KRAWCZYK Paweł #354/#355, MŁYNEK Janusz
  // #197/#356, the latter holding nineteen results). Counting BY_NULL rows
  // rather than candidates made rung 4 pick anyway whenever exactly one of the
  // namesakes had no stored year: it linked the entry and wrote a birth year
  // onto somebody who may not be the registrant, silently, with guard 3 unable
  // to help because NULL is tier 1 and not tier 3. Ambiguity falls through to
  // rung 5, which asks.
  it('does not populate a null birth year when two fencers share the name', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockCandidates.mockResolvedValue([
      { idFencer: 501, surname: 'KOWALSKI', firstName: 'Jan', birthYear: null, birthYearEstimated: false, kind: 'BY_NULL' },
      { idFencer: 502, surname: 'KOWALSKI', firstName: 'Jan', birthYear: 1966, birthYearEstimated: false, kind: 'BY_DIFFERS' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    // Rung 5 prompt, listing both namesakes — not a silent write.
    await waitFor(() => expect(container.querySelectorAll('.reg-idcheck').length).toBe(2))
    expect(mockConfirm).not.toHaveBeenCalled()
  })

  // 6.39 — RUNG 6. Nobody at all, so we are about to mint a new identity. The
  // canonical form is echoed back — this is the only path that can catch NAGY
  // Orsolya, whom the swap retry cannot help because she is not in the table.
  it('echoes the canonical form back to a genuinely new person', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCandidates.mockResolvedValue([])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'Orsolya', firstName: 'Nagy', birthYear: '1974' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText('ORSOLYA Nagy')
    expect(container.querySelector('button.reg-id-swap')).not.toBeNull()
  })

  // 6.40 — and the swap button on that screen re-runs the whole ladder rather
  // than assuming the exchanged pair is also a newcomer.
  it('swapping on the new-person check re-runs the lookup', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValueOnce(null).mockResolvedValueOnce(777)
    mockCandidates.mockResolvedValue([])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container, { surname: 'Orsolya', firstName: 'Nagy', birthYear: '1974' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('button.reg-id-swap')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-swap') as HTMLButtonElement)
    await findByText(/RODO/)
    // Both fields in the name form after the exchange (FR-167, 2026-11-21):
    // the new surname in capitals, the new given name in title case. Before
    // FR-167 the given name kept the surname box's capitals („ORSOLYA”).
    expect(mockMatch).toHaveBeenLastCalledWith('NAGY', 'Orsolya', 1974)
  })

  // 6.41 — a failing near-miss lookup must never block an entry. Same posture
  // as the exact lookup: the declaration is what matters.
  it('treats a failed candidate lookup as "no candidates" rather than an error', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCandidates.mockRejectedValue(new Error('network'))
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
  })

  // 6.42 — and a failing CONFIRMATION must not fail the registration. The
  // declaration is the thing that must not be lost; correcting the master row
  // is an improvement on top of it, never a precondition for it.
  it('keeps the registration when the identity confirmation fails', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(null)
    mockCreate.mockResolvedValue(101)
    mockConfirm.mockRejectedValue(new Error('token rejected'))
    mockCandidates.mockResolvedValue([
      { idFencer: 501, surname: 'KOWALSKI', firstName: 'Jan', birthYear: null, birthYearEstimated: false, kind: 'BY_NULL' },
    ])
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    // The fencer still reaches the payment screen: the entry stands.
    await findByText('PPW4-2025-2026 JAN KOWALSKI SZPADA V2')
  })
})

describe('RegistrationForm — FR-167 names (RFNAME.10–16)', () => {
  async function toNewcomerCheck(surname: string, firstName: string) {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const r = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await r.findByText('IV Puchar Polski Weteranów')
    await fillIdentity(r.container, { surname, firstName, birthYear: '1974' })
    await fireEvent.click(r.container.querySelector('button.reg-continue') as HTMLButtonElement)
    return r
  }

  // RFNAME.10 — a given name typed into the surname box.
  it('RFNAME.10 asks a newcomer whether the fields are reversed', async () => {
    mockMatch.mockResolvedValue(null)
    mockNameCheck.mockResolvedValue({ surnameIsGivenName: true, givenNameKnown: false })
    const { container, findByText } = await toNewcomerCheck('annalisa', 'bellandi')
    await findByText('Czy pola nie są zamienione?')
    expect(container.querySelector('.reg-idname')?.textContent).toBe('BELLANDI Annalisa')
    expect(mockNameCheck).toHaveBeenCalledWith('ANNALISA', 'Bellandi')
    expect(container.querySelector('button.reg-id-reversed-swap')?.textContent).toBe('Tak, zamień')
    expect(container.querySelector('button.reg-id-reversed-keep')?.textContent).toBe('Zostaw, jak wpisałem')
  })

  it("RFNAME.11 shows today's name check otherwise, and never asks a matched fencer", async () => {
    mockMatch.mockResolvedValue(null)
    mockNameCheck.mockResolvedValue({ surnameIsGivenName: true, givenNameKnown: true })
    const { container, findByText, unmount } = await toNewcomerCheck('roman', 'teodor')
    await findByText('ROMAN Teodor')
    expect(container.querySelector('button.reg-id-confirm')).not.toBeNull()
    expect(container.querySelector('button.reg-id-reversed-swap')).toBeNull()
    unmount()

    mockNameCheck.mockClear()
    mockMatch.mockResolvedValue(42)
    const second = await toNewcomerCheck('kowalski', 'jan')
    await second.findByText(/RODO/)
    expect(mockNameCheck).not.toHaveBeenCalled()
  })

  it('RFNAME.12 „Tak, zamień” swaps the fields and matches again on the swapped pair', async () => {
    mockMatch.mockResolvedValueOnce(null).mockResolvedValueOnce(311)
    mockNameCheck.mockResolvedValue({ surnameIsGivenName: true, givenNameKnown: false })
    const { container, findByText } = await toNewcomerCheck('annalisa', 'bellandi')
    await waitFor(() => expect(container.querySelector('button.reg-id-reversed-swap')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-reversed-swap') as HTMLButtonElement)
    await findByText(/RODO/)
    expect(mockMatch).toHaveBeenLastCalledWith('BELLANDI', 'Annalisa', 1974)
  })

  it('RFNAME.13 „Zostaw, jak wpisałem” keeps the fields and continues', async () => {
    mockMatch.mockResolvedValue(null)
    mockNameCheck.mockResolvedValue({ surnameIsGivenName: true, givenNameKnown: false })
    const { container, findByText } = await toNewcomerCheck('eliahu', 'tamarov')
    await waitFor(() => expect(container.querySelector('button.reg-id-reversed-keep')).not.toBeNull())
    await fireEvent.click(container.querySelector('button.reg-id-reversed-keep') as HTMLButtonElement)
    await findByText(/RODO/)
    expect(mockMatch).toHaveBeenCalledTimes(1)
    expect(mockMatch).toHaveBeenCalledWith('ELIAHU', 'Tamarov', 1974)
  })

  it('RFNAME.14 leaving a box writes the name form, and a title stays in front across a swap', async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    const surnameInput = container.querySelector('input[name="surname"]') as HTMLInputElement
    const firstNameInput = container.querySelector('input[name="firstName"]') as HTMLInputElement
    await fireEvent.input(surnameInput, { target: { value: 'orsolya' } })
    await fireEvent.blur(surnameInput)
    await fireEvent.input(firstNameInput, { target: { value: 'szabó dr.' } })
    await fireEvent.blur(firstNameInput)
    expect(surnameInput.value).toBe('Dr. ORSOLYA')
    expect(firstNameInput.value).toBe('Szabó')

    mockMatch.mockResolvedValue(null)
    mockNameCheck.mockResolvedValue({ surnameIsGivenName: true, givenNameKnown: false })
    await fillIdentity(container, { surname: 'orsolya', firstName: 'szabó dr.', birthYear: '1974' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('.reg-idname')?.textContent).toBe('Dr. SZABÓ Orsolya'))
    expect(mockNameCheck).toHaveBeenCalledWith('Dr. ORSOLYA', 'Szabó')
    await fireEvent.click(container.querySelector('button.reg-id-reversed-swap') as HTMLButtonElement)
    await waitFor(() => expect(mockMatch).toHaveBeenLastCalledWith('Dr. SZABÓ', 'Orsolya', 1974))
  })

  // Amended by FR-173 (D9): the surname box carries our own name list, so the
  // browser's list is switched off there; the given-name box keeps it.
  it("RFNAME.15 marks the given-name box for the browser's autofill, and the surname box off (FR-173 D9)", async () => {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await findByText('IV Puchar Polski Weteranów')
    expect(container.querySelector('input[name="surname"]')?.getAttribute('autocomplete')).toBe('off')
    expect(container.querySelector('input[name="firstName"]')?.getAttribute('autocomplete')).toBe('given-name')
  })

  it('RFNAME.16 „Popraw” on the name check returns to the boxes with the values kept', async () => {
    mockMatch.mockResolvedValue(null)
    const { container, findByText } = await toNewcomerCheck('greg', 'marlow')
    await findByText('GREG Marlow')
    const fix = container.querySelector('button.reg-id-fix-name') as HTMLButtonElement
    expect(fix.textContent).toBe('Popraw')
    await fireEvent.click(fix)
    expect((container.querySelector('input[name="surname"]') as HTMLInputElement).value).toBe('GREG')
    expect((container.querySelector('input[name="firstName"]') as HTMLInputElement).value).toBe('Marlow')
  })
})

describe('RegistrationForm — FR-168 birth year (RFYEAR.03–06)', () => {
  // 2026/27 on 21 Nov 2026: the range is 1906 to 1997.
  const EVENT_2027: RegistrationEventInfo = { ...BASE_EVENT, txt_season_code: 'SPWS-2026-2027' }

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-21T12:00:00Z'))
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  async function open() {
    mockFetchEvent.mockResolvedValue(EVENT_2027)
    const r = render(RegistrationForm, { props: { eventCode: 'PPW4-2026-2027' } })
    await r.findByText('IV Puchar Polski Weteranów')
    const year = r.container.querySelector('input[name="birthYear"]') as HTMLInputElement
    return { ...r, year }
  }
  const cont = (c: HTMLElement) => c.querySelector('button.reg-continue') as HTMLButtonElement
  const yearError = (c: HTMLElement) => c.querySelector('.reg-year-error')
  const grid = (c: HTMLElement) => c.querySelector('.reg-yeargrid')
  const decade = (c: HTMLElement) => c.querySelector('.reg-yeargrid-decade')?.textContent?.trim()
  const yearButton = (c: HTMLElement, y: number) =>
    [...c.querySelectorAll('.reg-yeargrid-year')].find((b) => b.textContent?.trim() === String(y)) as HTMLButtonElement

  it('RFYEAR.03 „47” shows the range under the box once the box is left, and „Dalej” stays off', async () => {
    const { container, year } = await open()
    await fillIdentity(container, { birthYear: '47' })
    await fireEvent.blur(year)
    expect(yearError(container)?.textContent).toContain('1906')
    expect(yearError(container)?.textContent).toContain('1997')
    expect(cont(container).disabled).toBe(true)
  })

  it.each(['1998', '1905'])('RFYEAR.03 %s is refused as soon as four digits are typed', async (y) => {
    const { container } = await open()
    await fillIdentity(container, { birthYear: y })
    expect(yearError(container)).not.toBeNull()
    expect(cont(container).disabled).toBe(true)
  })

  it.each(['1997', '1906'])('RFYEAR.03 the edge %s is accepted', async (y) => {
    const { container, year } = await open()
    await fillIdentity(container, { birthYear: y })
    await fireEvent.blur(year)
    expect(yearError(container)).toBeNull()
    expect(cont(container).disabled).toBe(false)
  })

  it('RFYEAR.03 a minus sign or a letter never reaches the box', async () => {
    const { year } = await open()
    await fireEvent.input(year, { target: { value: '-1972' } })
    expect(year.value).toBe('1972')
    await fireEvent.input(year, { target: { value: '19a7' } })
    expect(year.value).toBe('197')
    expect(year.getAttribute('inputmode')).toBe('numeric')
    expect(year.getAttribute('maxlength')).toBe('4')
  })

  it('RFYEAR.04 focusing the box opens the grid on the decade of a 50-year-old', async () => {
    const { container, year } = await open()
    expect(grid(container)).toBeNull()
    await fireEvent.focus(year)
    expect(grid(container)).not.toBeNull()
    expect(decade(container)).toBe('1970 – 1979')
  })

  it('RFYEAR.04 with a year in the box the grid opens on its decade; a tapped year fills the box and closes it', async () => {
    const { container, year } = await open()
    await fireEvent.input(year, { target: { value: '1995' } })
    await fireEvent.focus(year)
    expect(decade(container)).toBe('1990 – 1999')
    expect(yearButton(container, 1995).classList.contains('on')).toBe(true)
    await fireEvent.click(yearButton(container, 1992))
    expect(year.value).toBe('1992')
    expect(grid(container)).toBeNull()
  })

  it('RFYEAR.04 typing closes the grid, so it never covers the next field; a click on the box reopens it', async () => {
    const { container, year } = await open()
    await fireEvent.focus(year)
    expect(grid(container)).not.toBeNull()
    await fireEvent.input(year, { target: { value: '1' } })
    expect(grid(container)).toBeNull()
    await fireEvent.input(year, { target: { value: '1970' } })
    expect(grid(container)).toBeNull()
    await fireEvent.click(year)
    expect(decade(container)).toBe('1970 – 1979')
    await fireEvent.keyDown(year, { key: 'Escape' })
    expect(grid(container)).toBeNull()
  })

  it('RFYEAR.05 pressing the grid never takes focus from the box, so paging cannot close it', async () => {
    const { container, year } = await open()
    await fireEvent.focus(year)
    // fireEvent returns false when the press was default-prevented: the browser
    // then moves no focus (Chrome would blur a pager it disables at the last
    // decade; Safari never focuses a pressed button at all).
    expect(await fireEvent.mouseDown(container.querySelector('.reg-yeargrid-next') as HTMLButtonElement)).toBe(false)
    expect(await fireEvent.mouseDown(yearButton(container, 1975))).toBe(false)
  })

  it('RFYEAR.05 the grid pages by decade and stops where the range ends', async () => {
    const { container, year } = await open()
    await fireEvent.focus(year)
    const next = () => container.querySelector('.reg-yeargrid-next') as HTMLButtonElement
    const prev = () => container.querySelector('.reg-yeargrid-prev') as HTMLButtonElement
    await fireEvent.click(next())
    await fireEvent.click(next())
    expect(decade(container)).toBe('1990 – 1999')
    expect(next().disabled).toBe(true)
    expect(yearButton(container, 1997).disabled).toBe(false)
    expect([1998, 1999].map((y) => yearButton(container, y).disabled)).toEqual([true, true])
    await fireEvent.click(yearButton(container, 1999))
    expect(year.value).toBe('')
    for (let i = 0; i < 9; i++) await fireEvent.click(prev())
    expect(decade(container)).toBe('1900 – 1909')
    expect(prev().disabled).toBe(true)
    expect(yearButton(container, 1905).disabled).toBe(true)
    expect(yearButton(container, 1906).disabled).toBe(false)
  })

  it('RFYEAR.06 the chosen year shows its category in the grid and on the form', async () => {
    const { container, year } = await open()
    await fireEvent.focus(year)
    await fireEvent.click(container.querySelector('.reg-yeargrid-next') as HTMLButtonElement)
    await fireEvent.click(container.querySelector('.reg-yeargrid-next') as HTMLButtonElement)
    await fireEvent.click(yearButton(container, 1995))
    expect(container.querySelector('.reg-chip')?.textContent?.trim()).toBe('V0')
    await fireEvent.focus(year)
    expect(container.querySelector('.reg-yeargrid-cat')?.textContent?.trim()).toBe('V0')
    expect(container.querySelector('.reg-yeargrid-range')?.textContent?.trim()).toBe('1906 … 1997')
  })

  it('RFYEAR.01 five years on (2031/32, opened 21 Nov 2031) every number moves: 1911–2002, the grid on the 1980s', async () => {
    vi.setSystemTime(new Date('2031-11-21T12:00:00Z'))
    mockFetchEvent.mockResolvedValue({ ...BASE_EVENT, txt_season_code: 'SPWS-2031-2032' })
    const { container, findByText } = render(RegistrationForm, { props: { eventCode: 'PPW4-2031-2032' } })
    await findByText('IV Puchar Polski Weteranów')
    const year = container.querySelector('input[name="birthYear"]') as HTMLInputElement
    await fireEvent.focus(year)
    expect(decade(container)).toBe('1980 – 1989')
    expect(container.querySelector('.reg-yeargrid-range')?.textContent?.trim()).toBe('1911 … 2002')
    await fireEvent.click(container.querySelector('.reg-yeargrid-next') as HTMLButtonElement)
    await fireEvent.click(container.querySelector('.reg-yeargrid-next') as HTMLButtonElement)
    expect(decade(container)).toBe('2000 – 2009')
    expect(yearButton(container, 2002).disabled).toBe(false)
    expect(yearButton(container, 2003).disabled).toBe(true)
    await fireEvent.click(yearButton(container, 2002))
    expect(container.querySelector('.reg-chip')?.textContent?.trim()).toBe('V0')
    await fireEvent.input(year, { target: { value: '1910' } })
    expect(yearError(container)?.textContent).toContain('1911–2002')
    await fireEvent.input(year, { target: { value: '1997' } })
    expect(yearError(container)).toBeNull()
  })

  it('RFYEAR.06 a database refusal of the year shows the range line, not the generic error', async () => {
    mockMatch.mockResolvedValue(42)
    mockCreate.mockRejectedValue({ message: 'REG_BIRTH_YEAR_OUT_OF_RANGE: 1970 outside 1906–1997' })
    const { container, findByText } = await open()
    await fillIdentity(container)
    await fireEvent.click(cont(container))
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(container.querySelector('.reg-error')?.textContent).toContain('1906'))
    expect(container.querySelector('.reg-error')?.textContent).not.toMatch(/nie udało się zapisać/i)
  })
})

describe('RegistrationForm — FR-169 country (RFCTRY.04, RFCTRY.27)', () => {
  async function toRodo() {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    mockMatch.mockResolvedValue(42)
    const r = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await r.findByText('IV Puchar Polski Weteranów')
    return r
  }

  it('RFCTRY.04 the form opens with „Polska POL” chosen', async () => {
    const { container } = await toRodo()
    expect((container.querySelector('input[name="country"]') as HTMLInputElement).value).toBe('Polska')
    expect(container.querySelector('.cp-code')?.textContent).toBe('POL')
  })

  it('RFCTRY.04 an entrant who does not touch the box is submitted as POL', async () => {
    const { container, findByText } = await toRodo()
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ country: 'POL' })))
  })

  it('RFCTRY.04 a picked country is submitted', async () => {
    const { container, findByText } = await toRodo()
    await fillIdentity(container)
    const box = container.querySelector('input[name="country"]') as HTMLInputElement
    await fireEvent.focus(box)
    await fireEvent.input(box, { target: { value: 'gbr' } })
    await fireEvent.keyDown(box, { key: 'Enter' })
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ country: 'GBR' })))
  })

  it('RFCTRY.27 the consent screen names the country as a public detail, and records the consent version', async () => {
    const { container, findByText } = await toRodo()
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    const text = container.textContent ?? ''
    expect(text).toContain('Kraj — lista zgłoszonych i pliki startowe')
    expect(text).toContain('Kraj jest widoczny na publicznej liście zgłoszonych.')
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ consentVersion: 'v1.5' })))
  })

  // ADR-126, decision D8: one Polish sentence and one English sentence tell the
  // visitor that the site counts the use of its pages, and that a count has no
  // cookie, no visitor id and no typed text. The sentence is in the privacy text
  // (ADR-078), and the text change moves the consent version to v1.3.
  it('TM.46 D8: the privacy text has one sentence about the anonymous counts, in Polish and in English', async () => {
    const { container, findByText } = await toRodo()
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    const note = container.querySelector('.reg-counts-note') as HTMLElement
    expect(note.textContent).toBe(t('reg_rodo_counts_note'))
    expect(note.textContent).toMatch(/anonimowo/)
    expect(note.textContent).toMatch(/cookie/)
    expect(note.textContent?.split('. ').length).toBe(1) // one sentence
    setLocale('en')
    try {
      await waitFor(() => expect(container.querySelector('.reg-counts-note')?.textContent).toBe(en.reg_rodo_counts_note))
      expect(en.reg_rodo_counts_note).toMatch(/anonymous/)
      expect(en.reg_rodo_counts_note).toMatch(/cookie/)
    } finally {
      setLocale('pl')
    }
  })

  // PASTEL.15 — FR-195, decision R1 = A (the user, 19 Dec 2026): the entry
  // stays as the record of the event, so the privacy text says so, and the
  // text change moved the consent version to v1.4 (ADR-078 amendment). FR-199
  // changed the club line, so the version is v1.5 now.
  it('PASTEL.15 the privacy text says that the entry stays, and records the consent version of today', async () => {
    const { container, findByText } = await toRodo()
    await fillIdentity(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await passNameCheck(container)
    await findByText(/RODO/)
    const text = container.textContent ?? ''
    expect(text).toContain(
      'Zgłoszenie przechowujemy jako zapis zawodów: kto się zgłosił i kto wystartował. Wynik w rankingu pozostaje jako zapis sportowy. Na żądanie usunięcia dane osobowe anonimizujemy (miejsce zostaje, tożsamość znika).',
    )
    expect(text).not.toContain('usuwamy po przetworzeniu wyników')
    expect(en.reg_rodo_retention_note).toBe(
      'We keep the entry as the record of the event: who entered and who took part. Your ranking result stays as a sporting record. On an erasure request we anonymise the personal data (the place remains, the identity is removed).',
    )
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ consentVersion: 'v1.5' })))
  })

  it('RFCTRY.27 in English too', async () => {
    setLocale('en')
    try {
      const { container, findByText } = await toRodo()
      await fillIdentity(container)
      await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
      await passNameCheck(container)
      await findByText(/GDPR|RODO/)
      const text = container.textContent ?? ''
      expect(text).toContain('Country — the entry list and the start files')
      expect(text).toContain('Your country is shown on the public entry list.')
    } finally {
      setLocale('pl')
    }
  })
})

// ---------------------------------------------------------------------------
// FR-173 — the name list under SURNAME (RFAC.25–30, plan registration-name-
// list-under-surname rev 1). A pick fills the boxes; the year is always the
// fencer's own; „Dalej” runs today's check.
// ---------------------------------------------------------------------------
describe('RegistrationForm — the name list under SURNAME (FR-173, RFAC.25–30)', () => {
  const ANNA: NameSuggestion = {
    surname: 'NOWAK', firstName: 'Anna', gender: 'F', country: 'HUN', vcat: 'V1', club: 'AZS', clubId: 11, source: 'ROSTER', entered: false,
  }

  async function openForm() {
    mockFetchEvent.mockResolvedValue(BASE_EVENT)
    const r = render(RegistrationForm, { props: { eventCode: 'PPW4-2025-2026' } })
    await r.findByText('IV Puchar Polski Weteranów')
    const field = (name: string) => r.container.querySelector(`[name="${name}"]`) as HTMLInputElement
    return { ...r, field }
  }

  async function pick(container: HTMLElement, row: NameSuggestion) {
    mockSuggest.mockResolvedValue([row])
    const surname = container.querySelector('input[name="surname"]') as HTMLInputElement
    await fireEvent.input(surname, { target: { value: 'NOW' } })
    await waitFor(() => expect(container.querySelector('[role="option"]')).not.toBeNull())
    await fireEvent.click(container.querySelector('[role="option"]') as HTMLElement)
  }

  async function giveYearAndWeapon(container: HTMLElement, year = '1981') {
    await fireEvent.input(container.querySelector('input[name="birthYear"]') as HTMLInputElement, { target: { value: year } })
    await fireEvent.click(container.querySelector('input[type="checkbox"][value="EPEE"]') as HTMLInputElement)
  }

  async function submitThroughConsent(container: HTMLElement, findByText: (t: RegExp | string) => Promise<HTMLElement>) {
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText(/RODO/)
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await findByText(t('reg_payment_confirmed'))
  }

  it('RFAC.25 a pick fills surname, given name, gender and country; the year stays empty; no weapon is ticked', async () => {
    const { container, field } = await openForm()
    await pick(container, ANNA)
    expect(field('surname').value).toBe('NOWAK')
    expect(field('firstName').value).toBe('Anna')
    expect((container.querySelector('select[name="gender"]') as HTMLSelectElement).value).toBe('F')
    expect(container.querySelector('.cp-code')?.textContent).toBe('HUN')
    expect(field('birthYear').value).toBe('')
    for (const w of ['EPEE', 'FOIL', 'SABRE']) {
      expect((container.querySelector(`input[type="checkbox"][value="${w}"]`) as HTMLInputElement).checked).toBe(false)
    }
  })

  it('RFAC.26 a pick fills an empty club box and leaves a typed one; no country or a non-fencing code leaves the country box', async () => {
    const a = await openForm()
    await pick(a.container, { ...ANNA, country: null })
    expect((a.container.querySelector('input[name="club"]') as HTMLInputElement).value).toBe('AZS')
    expect(a.container.querySelector('.cp-code')?.textContent).toBe('POL')
    a.unmount()

    const b = await openForm()
    const club = b.container.querySelector('input[name="club"]') as HTMLInputElement
    await fireEvent.input(club, { target: { value: 'Mój klub' } })
    await pick(b.container, { ...ANNA, country: 'XXX' })
    expect(club.value).toBe('Mój klub')
    expect(b.container.querySelector('.cp-code')?.textContent).toBe('POL')
  })

  // FR-199 (plan club-in-registration-form-plan-2026-12-20 rev 3).
  it('CLUB.25 the form sends the club ID of a picked club, and no club text', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(301)
    mockClubs.mockResolvedValue([
      { id: 31, shortName: 'KS Zmyślony', longName: null, shortNameLatin: null, longNameLatin: null, town: 'Łódź', country: 'POL' },
    ])
    const { container, findByText, field } = await openForm()
    await pick(container, { ...ANNA, club: null, clubId: null })
    await giveYearAndWeapon(container)
    await fireEvent.input(field('club'), { target: { value: 'ks' } })
    await waitFor(() => expect(container.querySelector('[data-tm="club-suggestion"]')).not.toBeNull())
    expect(mockClubs).toHaveBeenCalledWith('ks', 'HUN')
    await fireEvent.click(container.querySelector('[data-tm="club-suggestion"]') as HTMLElement)
    expect(field('club').value).toBe('KS Zmyślony')
    await submitThroughConsent(container, findByText)
    const sent = mockCreate.mock.calls[0][0] as unknown as Record<string, unknown>
    expect(sent.clubId).toBe(31)
    expect('club' in sent).toBe(false)
  })

  it('CLUB.25 the club of the picked person is the start value of the club box, and the form sends its ID', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(301)
    const { container, findByText, field } = await openForm()
    await pick(container, ANNA)
    expect(field('club').value).toBe('AZS')
    await giveYearAndWeapon(container)
    await submitThroughConsent(container, findByText)
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ clubId: 11 }))
  })

  it('CLUB.26 a typed text with no pick becomes empty, the form says why, and the form sends no club', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(301)
    const { container, findByText, field } = await openForm()
    await pick(container, { ...ANNA, club: null, clubId: null })
    await giveYearAndWeapon(container)
    await fireEvent.input(field('club'), { target: { value: 'Mój klub' } })
    await fireEvent.blur(field('club'))
    expect(field('club').value).toBe('')
    expect(container.textContent).toContain(t('reg_club_pick_only'))
    await submitThroughConsent(container, findByText)
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ clubId: null }))
  })

  it('CLUB.30 the consent screen has the new club line, and the entry gets the consent version v1.5', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(301)
    const { container, findByText } = await openForm()
    await pick(container, ANNA)
    await giveYearAndWeapon(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await findByText(/RODO/)
    expect(container.textContent).toContain('Klub — do plików startowych, publicznych wyników zawodów i podpowiedzi w formularzu zgłoszeń')
    expect(container.textContent).not.toContain('Klub — tylko do plików startowych')
    expect(en.reg_rodo_basis_club).toBe('Club — for the seed files, the public results of the event and the suggestions in the entry form')
    await fireEvent.click(container.querySelector('input.reg-rodo-checkbox') as HTMLInputElement)
    await fireEvent.click(container.querySelector('button.reg-rodo-accept') as HTMLButtonElement)
    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({ consentVersion: 'v1.5' })))
  })

  it("RFAC.27 after a pick the year grid is open on the category's decade with the focus in the year box", async () => {
    const { container, field } = await openForm()
    await pick(container, ANNA)
    await waitFor(() => expect(document.activeElement).toBe(field('birthYear')))
    expect(container.querySelector('.reg-yeargrid-decade')?.textContent?.trim()).toBe('1980 – 1989')
  })

  it("RFAC.28 after a pick „Dalej” runs today's exact match with the picked name and the given year; an entered person opens no entry", async () => {
    mockMatch.mockResolvedValue(null)
    const { container, findByText } = await openForm()
    await pick(container, { ...ANNA, entered: true })
    await giveYearAndWeapon(container)
    await fireEvent.click(container.querySelector('button.reg-continue') as HTMLButtonElement)
    await waitFor(() => expect(mockMatch).toHaveBeenCalledWith('NOWAK', 'Anna', 1981))
    await passNameCheck(container)
    await findByText(/RODO/)
    expect(mockUpdate).not.toHaveBeenCalled()
  })

  it('RFAC.29 a saved entry whose names are still the picked ones records the source', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(201)
    const { container, findByText } = await openForm()
    await pick(container, { ...ANNA, source: 'EVF' })
    await giveYearAndWeapon(container)
    await submitThroughConsent(container, findByText)
    expect(mockSetSource).toHaveBeenCalledWith(201, 'tok-generated-0123456789abcdef', 'EVF')
  })

  it('RFAC.29 a name changed after the pick records nothing', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(202)
    const { container, findByText, field } = await openForm()
    await pick(container, ANNA)
    await fireEvent.input(field('firstName'), { target: { value: 'Anita' } })
    await giveYearAndWeapon(container)
    await submitThroughConsent(container, findByText)
    expect(mockSetSource).not.toHaveBeenCalled()
  })

  it('RFAC.29 a failed record of a picked name does not stop the entry', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(203)
    mockSetSource.mockRejectedValue(new Error('offline'))
    const { container, findByText } = await openForm()
    await pick(container, ANNA)
    await giveYearAndWeapon(container)
    await submitThroughConsent(container, findByText)
    expect(mockSetSource).toHaveBeenCalledWith(203, 'tok-generated-0123456789abcdef', 'ROSTER')
  })

  it('RFAC.30 with the list never used the form records nothing and behaves as before', async () => {
    mockMatch.mockResolvedValue(5)
    mockCreate.mockResolvedValue(204)
    const { container, findByText } = await openForm()
    await fillIdentity(container)
    await submitThroughConsent(container, findByText)
    expect(mockSetSource).not.toHaveBeenCalled()
  })
})
