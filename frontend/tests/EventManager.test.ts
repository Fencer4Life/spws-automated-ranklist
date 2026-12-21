// Plan tests: 9.43, 9.44, 9.45, 9.46, 9.47, 9.48, 9.49, 9.87, 9.88, 9.89
// See .claude/plans/rosy-bouncing-kitten.md §T9.3.

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, fireEvent } from '@testing-library/svelte'

// Mock the api module before importing EventManager so the dispatch path is stubbable
vi.mock('../src/lib/api', () => ({
  requestDispatch: vi.fn(),
  setEventSourceOverride: vi.fn(() => Promise.resolve()),
  reingestEvent: vi.fn(() => Promise.resolve({ ok: true })),
  fetchEventShowSeed: vi.fn(() => Promise.resolve(false)),
  // FR-200 rev 5: the switch of the event for short links, off by default.
  fetchEventShortLinks: vi.fn(() => Promise.resolve(false)),
  // FR-176: no report key by default.
  fetchEventReportToken: vi.fn(() => Promise.resolve(null)),
  issueEventReportToken: vi.fn(),
  fetchEventLetterToken: vi.fn(() => Promise.resolve(null)),
  issueEventLetterToken: vi.fn(),
}))
import { requestDispatch, setEventSourceOverride, fetchEventShowSeed, fetchEventShortLinks, fetchEventReportToken, issueEventReportToken, fetchEventLetterToken, issueEventLetterToken } from '../src/lib/api'
const mockFetchShortLinks = vi.mocked(fetchEventShortLinks)
const mockFetchReportToken = vi.mocked(fetchEventReportToken)
const mockIssueReportToken = vi.mocked(issueEventReportToken)
const mockFetchLetterToken = vi.mocked(fetchEventLetterToken)
const mockIssueLetterToken = vi.mocked(issueEventLetterToken)
const mockRequestDispatch = vi.mocked(requestDispatch)
const mockSetSourceOverride = vi.mocked(setEventSourceOverride)
const mockFetchShowSeed = vi.mocked(fetchEventShowSeed)

// Plan rev 4 of the short links: the PNG drawing needs a canvas, which jsdom does
// not have. The test replaces only that one function; the QR maker itself is real.
vi.mock('../src/lib/qrCode', async (importOriginal) => {
  const real = await importOriginal<typeof import('../src/lib/qrCode')>()
  return { ...real, qrPngBlob: vi.fn(async () => new Blob(['png'], { type: 'image/png' })) }
})
import { qrPngBlob } from '../src/lib/qrCode'
import EventManager from '../src/components/EventManager.svelte'
import { setAssetBase } from '../src/lib/assetBase'
import { setLocale } from '../src/lib/locale.svelte'

// Mock window.confirm for delete confirmation dialogs
vi.stubGlobal('confirm', vi.fn(() => true))
import type { CalendarEvent, Season, Organizer, Tournament } from '../src/lib/types'

const MOCK_SEASONS: Season[] = [
  { id_season: 1, txt_code: 'SPWS-2024-2025', dt_start: '2024-09-01', dt_end: '2025-06-30', bool_active: true, enum_ranking_publication: 'FULL' },
]

const MOCK_ORGANIZERS: Organizer[] = [
  { id_organizer: 1, txt_code: 'KS-SOBIESKI', txt_name: 'KS Sobieski Wrocław' },
  { id_organizer: 2, txt_code: 'WKS-KOLEJARZ', txt_name: 'WKS Kolejarz Wrocław' },
]

const MOCK_EVENTS: CalendarEvent[] = [
  {
    id_event: 10,
    txt_code: 'PPW-WRO-2025-01',
    txt_name: 'PPW Wrocław Szpada',
    id_season: 1,
    txt_season_code: 'SPWS-2024-2025',
    txt_location: 'Wrocław',
    txt_country: 'PL',
    id_organizer: null,
    txt_organizer_name: null,
    txt_venue_address: 'ul. Pułaskiego 15',
    url_invitation: 'https://example.com/invite',
    num_entry_fee: 80,
    txt_entry_fee_currency: 'PLN',
    dt_start: '2025-01-15',
    dt_end: '2025-01-15',
    arr_weapons: [],
    url_event: 'https://example.com/event',
    enum_status: 'SCHEDULED',
    num_tournaments: 3,
    bool_has_international: false,
    url_registration: 'https://example.com/register',
    dt_registration_deadline: '2025-01-10',
    url_event_2: null,
    url_event_3: null,
    url_event_4: null,
    url_event_5: null,
    bool_use_spws_registration: true,
    num_entry_fee_2w: 130,
    num_entry_fee_3w: 180,
  },
  {
    id_event: 11,
    txt_code: 'PPW-KRK-2025-02',
    txt_name: 'PPW Kraków Floret',
    id_season: 1,
    txt_season_code: 'SPWS-2024-2025',
    txt_location: 'Kraków',
    txt_country: 'PL',
    id_organizer: null,
    txt_organizer_name: null,
    txt_venue_address: null,
    url_invitation: null,
    num_entry_fee: null,
    txt_entry_fee_currency: null,
    dt_start: '2025-02-20',
    dt_end: '2025-02-20',
    arr_weapons: [],
    url_event: null,
    enum_status: 'PLANNED',
    num_tournaments: 2,
    bool_has_international: false,
    url_registration: null,
    dt_registration_deadline: null,
    url_event_2: null,
    url_event_3: null,
    url_event_4: null,
    url_event_5: null,
  },
]

describe('EventManager (T9.3)', () => {
  const defaultProps = {
    events: MOCK_EVENTS,
    seasons: MOCK_SEASONS,
    organizers: MOCK_ORGANIZERS,
    selectedSeasonId: 1,
    isAdmin: true,
    oncreate: vi.fn(),
    onupdate: vi.fn(),
    onupdatestatus: vi.fn(),
    ondelete: vi.fn(),
  }

  // 9.43 — Renders event list with name, location, dates for each event
  it('renders event list with name, location, dates', () => {
    const { container } = render(EventManager, { props: defaultProps })
    const rows = container.querySelectorAll('[data-field="event-row"]')
    expect(rows.length).toBe(2)

    const firstRow = rows[0]
    expect(firstRow.querySelector('[data-field="event-name"]')!.textContent).toContain('PPW Wrocław Szpada')
    expect(firstRow.querySelector('[data-field="event-location"]')!.textContent).toContain('Wrocław')
    expect(firstRow.querySelector('[data-field="event-dates"]')!.textContent).toContain('2025-01-15')
  })

  // 9.44 — "+ Dodaj wydarzenie" button opens create form
  it('opens create form when add button clicked', async () => {
    const { container } = render(EventManager, { props: defaultProps })
    expect(container.querySelector('[data-field="event-form"]')).toBeNull()

    const addBtn = container.querySelector('[data-field="add-event-btn"]')!
    await fireEvent.click(addBtn)

    const form = container.querySelector('[data-field="event-form"]')
    expect(form).not.toBeNull()

    // Form inputs should be empty for create
    const nameInput = form!.querySelector('[data-field="form-name"]') as HTMLInputElement
    expect(nameInput.value).toBe('')
  })

  // 9.45 — Create form includes country, venue, invitation, entry_fee, organizer select
  it('create form includes all M8 fields and organizer select', async () => {
    const { container } = render(EventManager, { props: defaultProps })
    await fireEvent.click(container.querySelector('[data-field="add-event-btn"]')!)

    const form = container.querySelector('[data-field="event-form"]')!
    expect(form.querySelector('[data-field="form-country"]')).not.toBeNull()
    expect(form.querySelector('[data-field="form-venue"]')).not.toBeNull()
    expect(form.querySelector('[data-field="form-invitation"]')).not.toBeNull()
    expect(form.querySelector('[data-field="form-entry-fee"]')).not.toBeNull()
    expect(form.querySelector('[data-field="form-url-event"]')).not.toBeNull()
    expect(form.querySelector('[data-field="form-currency"]')).not.toBeNull()

    const orgSelect = form.querySelector('[data-field="form-organizer"]') as HTMLSelectElement
    expect(orgSelect).not.toBeNull()
    // Should have organizer options
    const options = orgSelect.querySelectorAll('option')
    // +1 for placeholder option
    expect(options.length).toBe(MOCK_ORGANIZERS.length + 1)
  })

  // 9.46 — Edit form pre-fills existing event values
  it('edit form pre-fills existing event values', async () => {
    const { container } = render(EventManager, { props: defaultProps })
    const editBtns = container.querySelectorAll('[data-field="edit-btn"]')
    await fireEvent.click(editBtns[0])

    const form = container.querySelector('[data-field="event-form"]')!
    const nameInput = form.querySelector('[data-field="form-name"]') as HTMLInputElement
    const locationInput = form.querySelector('[data-field="form-location"]') as HTMLInputElement
    const countryInput = form.querySelector('[data-field="form-country"]') as HTMLInputElement

    expect(nameInput.value).toBe('PPW Wrocław Szpada')
    expect(locationInput.value).toBe('Wrocław')
    expect(countryInput.value).toBe('PL')

    const urlEventInput = form.querySelector('[data-field="form-url-event"]') as HTMLInputElement
    expect(urlEventInput.value).toBe('https://example.com/event')

    const currencySelect = form.querySelector('[data-field="form-currency"]') as HTMLSelectElement
    expect(currencySelect.value).toBe('PLN')
  })

  // 9.47 — Delete button calls ondelete with event id
  it('calls ondelete with event id on delete', async () => {
    const ondelete = vi.fn()
    const { container } = render(EventManager, { props: { ...defaultProps, ondelete } })
    const deleteBtns = container.querySelectorAll('[data-field="delete-btn"]')
    expect(deleteBtns.length).toBe(2)

    await fireEvent.click(deleteBtns[0])
    expect(ondelete).toHaveBeenCalledWith(10)
  })

  // 9.48 — Status badge rendered with correct text
  it('renders status badge with correct text', () => {
    const { container } = render(EventManager, { props: defaultProps })
    const badges = container.querySelectorAll('[data-field="event-status-badge"]')
    expect(badges.length).toBe(2)
    // Renders via getEventDisplayStatus → i18n label + css class.
    // Event[0] is SCHEDULED → status-scheduled.
    // Event[1] is PLANNED with past dt_start (2025-02-20) → flips to
    // status-awaiting (ADR-028: "Awaiting results" display status).
    expect(badges[0].classList.contains('status-scheduled')).toBe(true)
    expect(badges[1].classList.contains('status-awaiting')).toBe(true)
  })

  // 9.49 — Past event edit form shows no status dropdown (date-aware transitions)
  it('past event edit form shows no status dropdown', async () => {
    const { container } = render(EventManager, { props: defaultProps })
    const editBtn = container.querySelector('[data-field="edit-btn"]') as HTMLElement
    await fireEvent.click(editBtn)
    expect(container.querySelector('[data-field="event-status-select"]')).toBeNull()
  })

  // 9.87 — Future COMPLETED edit form offers ONLY validator-permitted transitions
  // (ADR-077 §6 validator-aware dropdown): COMPLETED → {CREATED, PLANNED, IN_PROGRESS, SCORED}.
  // SCHEDULED/CHANGED/CANCELLED are REJECTED by fn_validate_event_transition and must NOT appear.
  it('future COMPLETED event dropdown offers only validator-permitted transitions', async () => {
    const futureCompleted: CalendarEvent = {
      ...MOCK_EVENTS[0],
      id_event: 99,
      dt_start: '2027-10-15',
      dt_end: '2027-10-16',
      enum_status: 'COMPLETED',
    }
    const { container } = render(EventManager, { props: { ...defaultProps, events: [futureCompleted] } })
    const editBtn = container.querySelector('[data-field="edit-btn"]') as HTMLElement
    await fireEvent.click(editBtn)
    const select = container.querySelector('[data-field="event-status-select"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    const options = Array.from(select.options).map(o => o.value).filter(v => v !== '')
    expect(options).toContain('COMPLETED') // current status is the default option
    expect(options).toContain('CREATED')
    expect(options).toContain('PLANNED')
    expect(options).toContain('IN_PROGRESS')
    expect(options).toContain('SCORED')
    expect(options).not.toContain('SCHEDULED')
    expect(options).not.toContain('CHANGED')
    expect(options).not.toContain('CANCELLED')
    expect(options.length).toBe(5) // current + 4 validator-permitted
  })

  // 9.88 — null dt_start PLANNED edit form: PLANNED → {IN_PROGRESS, COMPLETED, CANCELLED, CREATED}.
  // The validator accepts PLANNED → COMPLETED since I139 (2026-11-29), and the
  // dropdown offers it (I140, Q6 B).
  it('event with null dt_start dropdown offers only PLANNED-permitted transitions', async () => {
    const nullDate: CalendarEvent = {
      ...MOCK_EVENTS[1],
      id_event: 98,
      dt_start: null,
      dt_end: null,
      enum_status: 'PLANNED',
    }
    const { container } = render(EventManager, { props: { ...defaultProps, events: [nullDate] } })
    const editBtn = container.querySelector('[data-field="edit-btn"]') as HTMLElement
    await fireEvent.click(editBtn)
    const select = container.querySelector('[data-field="event-status-select"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    const options = Array.from(select.options).map(o => o.value).filter(v => v !== '')
    expect(options).toContain('PLANNED') // current status as default option
    // CREATED is validator-permitted (universal rollback to skeleton) — re-hides the event.
    expect(options).toContain('CREATED')
    expect(options).toContain('IN_PROGRESS')
    expect(options).toContain('CANCELLED')
    expect(options).toContain('COMPLETED')
    expect(options).not.toContain('SCORED')
    // SCHEDULED and CHANGED are retired (migration 20260828000011): documented
    // by ADR-077 as set by the EVF sync, never implemented, zero rows ever. The
    // validator no longer accepts a transition into either, so offering them
    // would only produce "Invalid event status transition" on save.
    expect(options).not.toContain('SCHEDULED')
    expect(options).not.toContain('CHANGED')
    expect(options.length).toBe(5) // current + 4 validator-permitted
  })

  // 9.89 — Future CANCELLED edit form: CANCELLED → {CREATED} only (universal reset)
  it('future CANCELLED event dropdown offers only reset-to-CREATED', async () => {
    const futureCancelled: CalendarEvent = {
      ...MOCK_EVENTS[0],
      id_event: 97,
      dt_start: '2027-06-01',
      dt_end: '2027-06-01',
      enum_status: 'CANCELLED',
    }
    const { container } = render(EventManager, { props: { ...defaultProps, events: [futureCancelled] } })
    const editBtn = container.querySelector('[data-field="edit-btn"]') as HTMLElement
    await fireEvent.click(editBtn)
    const select = container.querySelector('[data-field="event-status-select"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    const options = Array.from(select.options).map(o => o.value).filter(v => v !== '')
    expect(options).toContain('CANCELLED') // current status as default option
    expect(options).toContain('CREATED')
    expect(options.length).toBe(2) // current + CREATED only
  })

  // Admin guard — renders nothing when isAdmin=false
  it('renders nothing when isAdmin is false', () => {
    const { container } = render(EventManager, { props: { ...defaultProps, isAdmin: false } })
    expect(container.querySelector('[data-field="event-list"]')).toBeNull()
    expect(container.querySelector('[data-field="add-event-btn"]')).toBeNull()
  })
})

// ─── Accordion & Tournament Tests (Phase 6) ─────────────────────────

const MOCK_TOURNAMENTS: Tournament[] = [
  {
    id_tournament: 100,
    id_event: 10,
    txt_code: 'PPW-WRO-V2-M-EPEE-2024-2025',
    txt_name: 'V2 M Epee',
    enum_type: 'PPW',
    enum_weapon: 'EPEE',
    enum_gender: 'M',
    enum_age_category: 'V2',
    dt_tournament: '2025-01-15',
    int_participant_count: 32,
    num_multiplier: 1.0,
    // 5.20.3 fixture: tournament 100 has a results URL (the live shape — every
    // committed tournament under the new pipeline has url_results set)
    url_results: 'https://www.fencingtimelive.com/events/results/ABC123',
    enum_import_status: 'SCORED',
    txt_import_status_reason: null,
  },
  {
    id_tournament: 101,
    id_event: 10,
    txt_code: 'PPW-WRO-V1-M-EPEE-2024-2025',
    txt_name: 'V1 M Epee',
    enum_type: 'PPW',
    enum_weapon: 'EPEE',
    enum_gender: 'M',
    enum_age_category: 'V1',
    dt_tournament: '2025-01-15',
    int_participant_count: 28,
    num_multiplier: 1.0,
    url_results: null,
    enum_import_status: 'PLANNED',
    txt_import_status_reason: null,
  },
]

describe('EventManager Accordion (Phase 6)', () => {
  const propsWithTournaments = {
    events: MOCK_EVENTS,
    seasons: MOCK_SEASONS,
    organizers: MOCK_ORGANIZERS,
    tournaments: MOCK_TOURNAMENTS,
    selectedSeasonId: 1,
    isAdmin: true,
    oncreate: vi.fn(),
    onupdate: vi.fn(),
    onupdatestatus: vi.fn(),
    ondelete: vi.fn(),
    ondeletetournament: vi.fn(),
  }

  // 9.204 — Event row shows tournament count badge
  it('shows tournament count badge on event row', () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    const rows = container.querySelectorAll('[data-field="event-row"]')
    const badge = rows[0].querySelector('[data-field="tournament-count"]')
    expect(badge).not.toBeNull()
    expect(badge!.textContent).toContain('2')
  })

  // 9.205 — Clicking event row toggles accordion (shows tournament list)
  it('clicking event row toggles accordion', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    // Initially no tournament rows visible
    expect(container.querySelector('[data-field="tournament-row"]')).toBeNull()

    // Click to expand
    const expandBtn = container.querySelector('[data-field="expand-btn"]')!
    await fireEvent.click(expandBtn)

    // Tournament rows should now be visible
    const tournRows = container.querySelectorAll('[data-field="tournament-row"]')
    expect(tournRows.length).toBe(2)
  })

  // 9.206 — Tournament row shows code, weapon, category, import status
  it('tournament row shows code, weapon, category, import status', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const tournRows = container.querySelectorAll('[data-field="tournament-row"]')
    const first = tournRows[0]
    expect(first.querySelector('[data-field="tourn-code"]')!.textContent).toContain('PPW-WRO-V2-M-EPEE')
    expect(first.querySelector('[data-field="tourn-import-status"]')!.textContent).toContain('SCORED')
  })

  // 5.20.3 — Tournament code with url_results renders as link to URL in new tab
  it('5.20.3: tournament code with url_results renders as <a target="_blank"> in EventManager accordion', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const tournRows = container.querySelectorAll('[data-field="tournament-row"]')
    // Tournament 100 has url_results set → code cell should contain a link
    const codeCell = tournRows[0].querySelector('[data-field="tourn-code"]')!
    const link = codeCell.querySelector('a')
    expect(link).not.toBeNull()
    expect(link!.getAttribute('href')).toBe('https://www.fencingtimelive.com/events/results/ABC123')
    expect(link!.getAttribute('target')).toBe('_blank')
    expect(link!.getAttribute('rel')).toContain('noopener')
    expect(link!.getAttribute('rel')).toContain('noreferrer')
    expect(link!.textContent).toContain('PPW-WRO-V2-M-EPEE')
  })

  // 5.20.4 — Tournament code WITHOUT url_results renders as plain text (no link)
  it('5.20.4: tournament code without url_results renders as plain text in EventManager', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const tournRows = container.querySelectorAll('[data-field="tournament-row"]')
    // Tournament 101 has url_results=null → no link
    const codeCell = tournRows[1].querySelector('[data-field="tourn-code"]')!
    expect(codeCell.querySelector('a')).toBeNull()
    expect(codeCell.textContent).toContain('PPW-WRO-V1-M-EPEE')
  })

  // 9.207 — Tournament row shows participant count
  it('tournament row shows participant count', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const tournRows = container.querySelectorAll('[data-field="tournament-row"]')
    expect(tournRows[0].querySelector('[data-field="tourn-participants"]')!.textContent).toContain('32')
  })

  // 9.208 — Tournament delete button calls ondeletetournament
  it('tournament delete button calls ondeletetournament', async () => {
    const ondeletetournament = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, ondeletetournament } })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const deleteBtn = container.querySelector('[data-field="tourn-delete-btn"]')!
    await fireEvent.click(deleteBtn)
    expect(ondeletetournament).toHaveBeenCalledWith(100)
  })

  // 9.209 — Import status badges have correct styling classes
  it('import status badges have correct classes', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const badges = container.querySelectorAll('[data-field="tourn-import-status"]')
    expect(badges[0].classList.contains('import-scored')).toBe(true)
    expect(badges[1].classList.contains('import-planned')).toBe(true)
  })

  // 9.210 — Collapse hides tournament rows
  it('collapsing hides tournament rows', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    // Expand
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    expect(container.querySelectorAll('[data-field="tournament-row"]').length).toBe(2)

    // Collapse
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    expect(container.querySelector('[data-field="tournament-row"]')).toBeNull()
  })

  // 9.211 — Event with no tournaments shows empty message
  it('expanded event with no tournaments shows empty state', async () => {
    const propsNoTourn = { ...propsWithTournaments, tournaments: [] }
    const { container } = render(EventManager, { props: propsNoTourn })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    expect(container.querySelector('[data-field="tournament-row"]')).toBeNull()
  })

  // 9.83 — Tournament edit button opens edit form with current values
  it('9.83: tournament edit button opens inline edit form', async () => {
    const onedittournament = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onedittournament } })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const editBtn = container.querySelector('[data-field="tourn-edit-btn"]')!
    await fireEvent.click(editBtn)

    // Edit form should appear with code and url fields
    const editForm = container.querySelector('[data-field="tourn-edit-form"]')
    expect(editForm).not.toBeNull()
    const codeInput = editForm!.querySelector('[data-field="tourn-edit-code"]') as HTMLInputElement
    expect(codeInput).not.toBeNull()
    expect(codeInput.value).toContain('PPW-WRO-V2-M-EPEE')
  })

  // 9.84 — Add Tournament button shows create form
  it('9.84: add tournament button shows create form', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)

    const addBtn = container.querySelector('[data-field="tourn-add-btn"]')
    expect(addBtn).not.toBeNull()
    await fireEvent.click(addBtn!)

    const createForm = container.querySelector('[data-field="tourn-create-form"]')
    expect(createForm).not.toBeNull()
  })

  // 9.43a — Edit form populates registration URL and deadline from event data
  it('9.43a: edit form populates registration URL and deadline', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    const editBtn = container.querySelector('[data-field="edit-btn"]')!
    await fireEvent.click(editBtn)

    const regInput = container.querySelector('[data-field="form-registration"]') as HTMLInputElement
    expect(regInput).not.toBeNull()
    expect(regInput.value).toBe('https://example.com/register')

    const deadlineInput = container.querySelector('[data-field="form-registration-deadline"]') as HTMLInputElement
    expect(deadlineInput).not.toBeNull()
    expect(deadlineInput.value).toBe('2025-01-10')
  })

  // 9.43b — Create form has empty registration fields
  it('9.43b: create form has empty registration fields', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    const addBtn = container.querySelector('[data-field="add-event-btn"]')!
    await fireEvent.click(addBtn)

    const regInput = container.querySelector('[data-field="form-registration"]') as HTMLInputElement
    expect(regInput).not.toBeNull()
    expect(regInput.value).toBe('')

    const deadlineInput = container.querySelector('[data-field="form-registration-deadline"]') as HTMLInputElement
    expect(deadlineInput).not.toBeNull()
    expect(deadlineInput.value).toBe('')
  })

  // 9.43c — Save includes registration + registrationDeadline in params
  it('9.43c: save includes registration and registrationDeadline in params', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onupdate } })
    const editBtn = container.querySelector('[data-field="edit-btn"]')!
    await fireEvent.click(editBtn)

    const regInput = container.querySelector('[data-field="form-registration"]') as HTMLInputElement
    await fireEvent.input(regInput, { target: { value: 'https://new-reg.com' } })

    const saveBtn = container.querySelector('[data-field="form-save-btn"]')!
    await fireEvent.click(saveBtn)

    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      registration: 'https://new-reg.com',
      registrationDeadline: '2025-01-10',
    }))
  })

  // P2.8 — edit form populates the "Rejestracja SPWS" toggle + 2/3-weapon fee tiers
  it('P2.8: edit form populates registration toggle and fee tiers from event data', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    const editBtn = container.querySelector('[data-field="edit-btn"]')!
    await fireEvent.click(editBtn)

    const toggle = container.querySelector('[data-field="form-use-spws-registration"]') as HTMLInputElement
    expect(toggle.checked).toBe(true)
    const fee2w = container.querySelector('[data-field="form-entry-fee-2w"]') as HTMLInputElement
    expect(fee2w.value).toBe('130')
    const fee3w = container.querySelector('[data-field="form-entry-fee-3w"]') as HTMLInputElement
    expect(fee3w.value).toBe('180')
  })

  // P2.8 — the section is Edit-form only (ADR-080 §5: "added to the existing
  // EventManager.svelte (the Event Edit Form)") — the create form has no
  // event yet to toggle registration for, so it's absent there.
  it('P2.8: registration section is absent from the create form (edit-only)', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    const addBtn = container.querySelector('[data-field="add-event-btn"]')!
    await fireEvent.click(addBtn)

    expect(container.querySelector('[data-field="form-use-spws-registration"]')).toBeNull()
  })

  // P2.8 — save includes useSpwsRegistration + entryFee2w/3w in params
  it('P2.8: save includes useSpwsRegistration and fee tiers in params', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onupdate } })
    const editBtn = container.querySelector('[data-field="edit-btn"]')!
    await fireEvent.click(editBtn)

    const fee3w = container.querySelector('[data-field="form-entry-fee-3w"]') as HTMLInputElement
    await fireEvent.input(fee3w, { target: { value: '200' } })

    const saveBtn = container.querySelector('[data-field="form-save-btn"]')!
    await fireEvent.click(saveBtn)

    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      useSpwsRegistration: true,
      entryFee2w: 130,
      entryFee3w: 200,
    }))
  })

  // ADR-079 amend — ticking the SPWS-registration toggle auto-derives absolute
  // register.html URLs (form + entry list) from window.location + the event
  // code; unticking clears both. The fields render read-only while on.
  it('ADR-079 amend: SPWS-registration toggle auto-fills url_registration + url_entry_list; untick clears', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const toggle = container.querySelector('[data-field="form-use-spws-registration"]') as HTMLInputElement
    const regUrl = container.querySelector('[data-field="form-registration"]') as HTMLInputElement
    const listUrl = container.querySelector('[data-field="form-entry-list-url"]') as HTMLInputElement
    const base = new URL('register.html', window.location.href).href

    // Fixture event 10 starts with the flag on → untick clears both URLs.
    expect(toggle.checked).toBe(true)
    await fireEvent.click(toggle)
    expect(regUrl.value).toBe('')
    expect(listUrl.value).toBe('')

    // Tick back on → both derived from origin + event code; fields read-only.
    await fireEvent.click(toggle)
    expect(regUrl.value).toBe(`${base}?event=PPW-WRO-2025-01`)
    expect(listUrl.value).toBe(`${base}?event=PPW-WRO-2025-01&view=list`)
    expect(regUrl.readOnly).toBe(true)

    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      useSpwsRegistration: true,
      registration: `${base}?event=PPW-WRO-2025-01`,
      urlEntryList: `${base}?event=PPW-WRO-2025-01&view=list`,
    }))
  })

  // WP.ADM.03 — on WordPress the admin page lives at weteraniszermierki.pl/ranking/,
  // but register.html stays on the file host (ADR-109, FR-149). The links are
  // built from the asset base, never from the page address.
  it('WP.ADM.03: registration links come from the asset base, not the page address', async () => {
    const ASSET_BASE = 'https://fencer4life.github.io/spws-automated-ranklist/'
    window.history.replaceState(null, '', '/ranking/?admin=1')
    setAssetBase(ASSET_BASE)
    try {
      const { container } = render(EventManager, { props: propsWithTournaments })
      await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
      const toggle = container.querySelector('[data-field="form-use-spws-registration"]') as HTMLInputElement
      const regUrl = container.querySelector('[data-field="form-registration"]') as HTMLInputElement
      const listUrl = container.querySelector('[data-field="form-entry-list-url"]') as HTMLInputElement

      await fireEvent.click(toggle) // off
      await fireEvent.click(toggle) // on again → derived
      expect(regUrl.value).toBe(`${ASSET_BASE}register.html?event=PPW-WRO-2025-01`)
      expect(listUrl.value).toBe(`${ASSET_BASE}register.html?event=PPW-WRO-2025-01&view=list`)
    } finally {
      setAssetBase('')
      window.history.replaceState(null, '', '/')
    }
  })

  // NOMAIL.05 — ADR-080 amendment 2026-10-24: the e-mail delivery is removed. The
  // registration section stays; its send button, "last sent" line and organizer
  // e-mail input are gone, and a save no longer carries an organizer e-mail.
  it('NOMAIL.05: the event form offers no e-mail delivery and saves no organizer e-mail', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    expect(container.querySelector('[data-field="spws-registration-section"]')).not.toBeNull()
    expect(container.querySelector('[data-field="form-send-ftl-seed"]')).toBeNull()
    expect(container.querySelector('[data-field="form-ftl-sent-at"]')).toBeNull()
    expect(container.querySelector('[data-field="form-organizer-email"]')).toBeNull()
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(onupdate).toHaveBeenCalledTimes(1)
    expect(onupdate.mock.calls[0][1]).not.toHaveProperty('organizerEmail')
  })

  // 9.85 — Tournament edit save calls onedittournament with params
  it('9.85: tournament edit save calls onedittournament with id and params', async () => {
    const onedittournament = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, onedittournament } })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    await fireEvent.click(container.querySelector('[data-field="tourn-edit-btn"]')!)

    // Change the code
    const codeInput = container.querySelector('[data-field="tourn-edit-code"]') as HTMLInputElement
    await fireEvent.input(codeInput, { target: { value: 'NEW-CODE' } })

    // Save
    const saveBtn = container.querySelector('[data-field="tourn-edit-save"]')!
    await fireEvent.click(saveBtn)

    expect(onedittournament).toHaveBeenCalledWith(100, expect.objectContaining({ code: 'NEW-CODE' }))
  })

  // 9.86 — Tournament create save calls oncreatetournament
  it('9.86: tournament create save calls oncreatetournament with event id and params', async () => {
    const oncreatetournament = vi.fn()
    const { container } = render(EventManager, { props: { ...propsWithTournaments, oncreatetournament } })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    await fireEvent.click(container.querySelector('[data-field="tourn-add-btn"]')!)

    // Fill weapon select
    const weaponSelect = container.querySelector('[data-field="tourn-create-weapon"]') as HTMLSelectElement
    await fireEvent.change(weaponSelect, { target: { value: 'FOIL' } })

    // Save
    const saveBtn = container.querySelector('[data-field="tourn-create-save"]')!
    await fireEvent.click(saveBtn)

    expect(oncreatetournament).toHaveBeenCalledWith(10, expect.objectContaining({ weapon: 'FOIL' }))
  })

  // ─── ADR-040 — Multi-slot event result URLs ──────────────────────────

  // 9.44a — Edit form populates 5 URL inputs from url_event + url_event_2..5
  it('9.44a: edit form populates 5 URL inputs from url_event + url_event_2..5', async () => {
    const eventsWithMultiUrl: CalendarEvent[] = [{
      ...MOCK_EVENTS[0],
      url_event: 'https://e1.example/',
      url_event_2: 'https://e2.example/',
      url_event_3: 'https://e3.example/',
      url_event_4: null,
      url_event_5: null,
    }]
    const { container } = render(EventManager, { props: { ...propsWithTournaments, events: eventsWithMultiUrl } })
    const editBtn = container.querySelector('[data-field="edit-btn"]')!
    await fireEvent.click(editBtn)

    const u1 = container.querySelector('[data-field="form-url-event"]') as HTMLInputElement
    const u2 = container.querySelector('[data-field="form-url-event-2"]') as HTMLInputElement
    const u3 = container.querySelector('[data-field="form-url-event-3"]') as HTMLInputElement
    const u4 = container.querySelector('[data-field="form-url-event-4"]') as HTMLInputElement
    const u5 = container.querySelector('[data-field="form-url-event-5"]') as HTMLInputElement

    expect(u1.value).toBe('https://e1.example/')
    expect(u2.value).toBe('https://e2.example/')
    expect(u3.value).toBe('https://e3.example/')
    expect(u4.value).toBe('')
    expect(u5.value).toBe('')
  })

  // 9.44b — Disclosure starts closed when slots #2..5 all NULL; auto-opens when any set
  it('9.44b: disclosure auto-opens when any of slots #2-5 is set on form-open', async () => {
    // Case A: all of #2-5 null → disclosure closed (slots #2-5 inputs not visible)
    const { container: cA } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(cA.querySelector('[data-field="edit-btn"]')!)
    expect(cA.querySelector('[data-field="form-url-event-2"]')).toBeNull()

    // Case B: slot #3 has a value → disclosure auto-opens
    const eventsB: CalendarEvent[] = [{
      ...MOCK_EVENTS[0],
      url_event_3: 'https://e3.example/',
    }]
    const { container: cB } = render(EventManager, { props: { ...propsWithTournaments, events: eventsB } })
    await fireEvent.click(cB.querySelector('[data-field="edit-btn"]')!)
    expect(cB.querySelector('[data-field="form-url-event-2"]')).not.toBeNull()
  })

  // 9.44c — Disclosure label shows filled-count
  it('9.44c: disclosure label shows filled-count for slots #2-5', async () => {
    const eventsWithMultiUrl: CalendarEvent[] = [{
      ...MOCK_EVENTS[0],
      url_event_2: 'https://e2.example/',
      url_event_4: 'https://e4.example/',
    }]
    const { container } = render(EventManager, { props: { ...propsWithTournaments, events: eventsWithMultiUrl } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const disclosure = container.querySelector('[data-field="url-extras-disclosure"]') as HTMLElement
    expect(disclosure).not.toBeNull()
    expect(disclosure.textContent).toMatch(/2/)  // shows 2 of 4 extras filled
  })

  // 9.44d — Save handler compacts gap input (left-shift, drop empties, pad NULL)
  it('9.44d: save compacts gap input [NULL,B,NULL,D,NULL] to urlEvent=B, urlEvent2=D', async () => {
    const onupdate = vi.fn()
    const eventsWithMultiUrl: CalendarEvent[] = [{
      ...MOCK_EVENTS[0],
      url_event: null,
      url_event_2: 'B',
      url_event_3: null,
      url_event_4: 'D',
      url_event_5: null,
    }]
    const { container } = render(EventManager, { props: { ...propsWithTournaments, events: eventsWithMultiUrl, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      urlEvent: 'B',
      urlEvent2: 'D',
      urlEvent3: null,
      urlEvent4: null,
      urlEvent5: null,
    }))
  })

  // 9.44e — Save handler dedupes preserving first occurrence + trims whitespace
  it('9.44e: save dedupes [A, A, B, "  ", ""] to urlEvent=A, urlEvent2=B', async () => {
    const onupdate = vi.fn()
    const eventsWithMultiUrl: CalendarEvent[] = [{
      ...MOCK_EVENTS[0],
      url_event: 'A',
      url_event_2: 'A',         // duplicate
      url_event_3: 'B',
      url_event_4: '  ',        // whitespace-only → drop
      url_event_5: '',          // empty → drop
    }]
    const { container } = render(EventManager, { props: { ...propsWithTournaments, events: eventsWithMultiUrl, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      urlEvent: 'A',
      urlEvent2: 'B',
      urlEvent3: null,
      urlEvent4: null,
      urlEvent5: null,
    }))
  })

  // 9.44f — Slot #1 input has primary styling marker (data-primary or class)
  it('9.44f: slot #1 input has primary marker (.url-num.primary or data-primary)', async () => {
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const primary = container.querySelector('[data-field="url-num-1"].primary')
                  ?? container.querySelector('[data-field="url-num-1"][data-primary="true"]')
    expect(primary).not.toBeNull()
  })

  // ─── ADR-041 — Edge Function dispatch (server-side, no PAT in browser) ──

  // 9.45a — Clicking ⬇ calls requestDispatch with workflow + event_code
  it('9.45a: clicking ⬇ invokes requestDispatch(populate-urls.yml, { event_code, target })', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/Fencer4Life/spws-automated-ranklist/actions/workflows/populate-urls.yml',
    })
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    expect(mockRequestDispatch).toHaveBeenCalledWith(
      'populate-urls.yml',
      expect.objectContaining({ event_code: 'PPW-WRO-2025-01' }),
    )
  })

  // 9.45b — Pending status renders inline below event-row while in flight
  it('9.45b: pending status renders inline while dispatch is in flight', async () => {
    mockRequestDispatch.mockReset()
    let resolveIt: (v: unknown) => void = () => {}
    mockRequestDispatch.mockReturnValue(
      new Promise<unknown>((r) => { resolveIt = r as never }) as never,
    )
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    const status = container.querySelector('[data-field="dispatch-status-10"]')
    expect(status).not.toBeNull()
    expect(status!.textContent ?? '').toMatch(/⏳|triggering|wyzwala/i)
    resolveIt({ ok: true, runs_url: 'x' })
  })

  // 9.45c — Success status renders runs_url as link
  it('9.45c: success status renders link to GH Actions run URL', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/Fencer4Life/spws-automated-ranklist/actions/workflows/populate-urls.yml',
    })
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    await new Promise((r) => setTimeout(r, 0))
    const status = container.querySelector('[data-field="dispatch-status-10"]')
    expect(status).not.toBeNull()
    const link = status!.querySelector('a') as HTMLAnchorElement | null
    expect(link).not.toBeNull()
    expect(link!.href).toContain('github.com')
    expect(link!.href).toContain('populate-urls')
  })

  // 9.45d — Error status renders inline (not via global toast)
  it('9.45d: error status renders inline below event-row', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: false,
      code: 'gh_dispatch_failed',
      message: 'GitHub returned 422: workflow not found',
    })
    const { container } = render(EventManager, { props: propsWithTournaments })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    await new Promise((r) => setTimeout(r, 0))
    const status = container.querySelector('[data-field="dispatch-status-10"]')
    expect(status).not.toBeNull()
    expect(status!.textContent ?? '').toMatch(/✗|failed|workflow not found/i)
  })

  // 9.45e — When url_event empty, ⬇ button is hidden (regression guard)
  it('9.45e: when url_event is null, ⬇ button is not rendered', () => {
    const eventNoUrl: CalendarEvent = { ...MOCK_EVENTS[0], url_event: null }
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, events: [eventNoUrl] },
    })
    expect(container.querySelector('[data-field="event-import-btn"]')).toBeNull()
  })

  // 9.45r — The ⬇ starts populate-urls.yml, which fills each tournament's result
  // link and imports no results; its tooltip said "Import results from event page".
  it('9.45r: the ⬇ tooltip names what it does, finding result links, in both locales', async () => {
    const en = (await import('../src/lib/locales/en.json')).default as Record<string, string>
    const pl = (await import('../src/lib/locales/pl.json')).default as Record<string, string>
    expect(en.tooltip_import_event).toBe('Find result links on the event page')
    expect(pl.tooltip_import_event).toBe('Znajdź linki do wyników na stronie wydarzenia')
    const { container } = render(EventManager, { props: propsWithTournaments })
    const title = container.querySelector('[data-field="event-import-btn"]')!.getAttribute('title')
    expect([en.tooltip_import_event, pl.tooltip_import_event]).toContain(title)
  })

  // 9.45f — Multiple events render independent statuses
  it('9.45f: dispatch on event A does not affect event B status', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/x/y/actions/workflows/populate-urls.yml',
    })
    const eventsBoth: CalendarEvent[] = [
      MOCK_EVENTS[0],
      { ...MOCK_EVENTS[0], id_event: 20, txt_code: 'PPW-DRUGI', txt_name: 'Drugi event', url_event: 'https://e.example/' },
    ]
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, events: eventsBoth },
    })
    const allBtns = container.querySelectorAll('[data-field="event-import-btn"]')
    expect(allBtns.length).toBe(2)
    await fireEvent.click(allBtns[0])
    await new Promise((r) => setTimeout(r, 0))
    expect(container.querySelector('[data-field="dispatch-status-10"]')).not.toBeNull()
    expect(container.querySelector('[data-field="dispatch-status-20"]')).toBeNull()
  })

  // ─── Refresh triggers (auto + expand) — adr041 follow-up ──────────────

  // 9.45g — Auto-refresh fires onrefresh ~40 seconds after a successful dispatch
  it('9.45g: auto-refresh fires onrefresh 40s after dispatch success', async () => {
    vi.useFakeTimers()
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/x/y/actions/workflows/populate-urls.yml',
    })
    const onrefresh = vi.fn().mockResolvedValue(undefined)
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    await vi.advanceTimersByTimeAsync(0)  // resolve dispatch promise
    expect(onrefresh).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(39_999)
    expect(onrefresh).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(2)
    expect(onrefresh).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  // 9.45h — Second dispatch on same event resets the auto-refresh timer
  it('9.45h: second dispatch resets the 40s auto-refresh timer', async () => {
    vi.useFakeTimers()
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/x/y/actions/workflows/populate-urls.yml',
    })
    const onrefresh = vi.fn().mockResolvedValue(undefined)
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    const btn = container.querySelector('[data-field="event-import-btn"]')!
    await fireEvent.click(btn)
    await vi.advanceTimersByTimeAsync(0)
    await vi.advanceTimersByTimeAsync(20_000)  // 20s in
    await fireEvent.click(btn)                  // second dispatch
    await vi.advanceTimersByTimeAsync(0)
    await vi.advanceTimersByTimeAsync(25_000)  // 25s after second click — first timer would have fired here if not reset
    expect(onrefresh).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(16_000)  // total 41s after second
    expect(onrefresh).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  // 9.45i — Expanding the accordion (▶ → ▼) calls onrefresh
  it('9.45i: clicking expand triangle (▶) calls onrefresh once', async () => {
    const onrefresh = vi.fn().mockResolvedValue(undefined)
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    expect(onrefresh).toHaveBeenCalledTimes(1)
  })

  // 9.45j — Collapsing (▼ → ▶) does NOT call onrefresh
  it('9.45j: clicking collapse triangle (▼) does NOT call onrefresh', async () => {
    const onrefresh = vi.fn().mockResolvedValue(undefined)
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    const expandBtn = container.querySelector('[data-field="expand-btn"]')!
    await fireEvent.click(expandBtn)  // ▶ → ▼ (refetches)
    onrefresh.mockClear()
    await fireEvent.click(expandBtn)  // ▼ → ▶ (no-op for refresh)
    expect(onrefresh).not.toHaveBeenCalled()
  })

  // ─── Spinner UX — delayed-show + banner morph + triangle morph ────────

  // 9.45k — Refresh resolving in <200 ms never sets the visible spinner state
  it('9.45k: fast refresh (<200ms) never renders the spinner state', async () => {
    vi.useFakeTimers()
    const onrefresh = vi.fn().mockImplementation(() => Promise.resolve())
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    await vi.advanceTimersByTimeAsync(50)  // promise already resolved
    expect(container.querySelector('[data-field="refresh-spinner-10"]')).toBeNull()
    vi.useRealTimers()
  })

  // 9.45l — Slow dispatch-triggered refresh morphs the dispatch banner through
  // Refreshing → Refreshed states
  it('9.45l: slow refresh morphs the dispatch banner to "Refreshing…" then "Refreshed"', async () => {
    vi.useFakeTimers()
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/x/y/actions/workflows/populate-urls.yml',
    })
    let resolveRefresh: () => void = () => {}
    const onrefresh = vi.fn().mockImplementation(() => new Promise<void>((r) => { resolveRefresh = r }))
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    await vi.advanceTimersByTimeAsync(0)
    // Trigger the auto-refresh
    await vi.advanceTimersByTimeAsync(40_000)
    expect(onrefresh).toHaveBeenCalledTimes(1)
    // After 200ms still pending → banner shows "Refreshing"
    await vi.advanceTimersByTimeAsync(201)
    const banner = container.querySelector('[data-field="dispatch-status-10"]')!
    expect(banner.textContent ?? '').toMatch(/refreshing|🔄/i)
    // Resolve the refresh
    resolveRefresh()
    await vi.advanceTimersByTimeAsync(0)
    expect(banner.textContent ?? '').toMatch(/refreshed|✓/i)
    vi.useRealTimers()
  })

  // 9.45m — Slow expand-triggered refresh on event with no dispatch banner
  // morphs the expand triangle into a spinner
  it('9.45m: slow expand-refresh morphs the ▶ triangle into a spinner', async () => {
    vi.useFakeTimers()
    let resolveRefresh: () => void = () => {}
    const onrefresh = vi.fn().mockImplementation(() => new Promise<void>((r) => { resolveRefresh = r }))
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    await vi.advanceTimersByTimeAsync(201)
    const expandBtn = container.querySelector('[data-field="expand-btn"]')!
    expect(expandBtn.classList.contains('refreshing')).toBe(true)
    resolveRefresh()
    await vi.advanceTimersByTimeAsync(0)
    expect(expandBtn.classList.contains('refreshing')).toBe(false)
    vi.useRealTimers()
  })

  // 9.45o — Dispatch banner clears 1.5s after a successful refresh so the
  // accordion isn't permanently encumbered.
  it('9.45o: dispatch banner clears 1.5s after refresh success', async () => {
    vi.useFakeTimers()
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({
      ok: true,
      workflow: 'populate-urls.yml',
      inputs: {},
      runs_url: 'https://github.com/x/y/actions/workflows/populate-urls.yml',
    })
    const onrefresh = vi.fn().mockResolvedValue(undefined)
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    await vi.advanceTimersByTimeAsync(0)
    expect(container.querySelector('[data-field="dispatch-status-10"]')).not.toBeNull()
    // Trigger auto-refresh (40s timer fires; fast onrefresh resolves immediately)
    await vi.advanceTimersByTimeAsync(40_000)
    await vi.advanceTimersByTimeAsync(0)
    // Banner is still up, now showing "Refreshed" during the 1.5s success-flash
    expect(container.querySelector('[data-field="dispatch-status-10"]')).not.toBeNull()
    // After 1.5s, banner cleared
    await vi.advanceTimersByTimeAsync(1_501)
    expect(container.querySelector('[data-field="dispatch-status-10"]')).toBeNull()
    vi.useRealTimers()
  })

  // 9.45p — Dispatch passes target='cert' when activeEnv='CERT'
  it('9.45p: dispatch passes target=cert when activeEnv=CERT', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({ ok: true, workflow: 'populate-urls.yml', inputs: {}, runs_url: 'x' })
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, activeEnv: 'CERT' as const },
    })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    expect(mockRequestDispatch).toHaveBeenCalledWith('populate-urls.yml', expect.objectContaining({
      event_code: 'PPW-WRO-2025-01',
      target: 'cert',
    }))
  })

  // 9.45q — Dispatch passes target='prod' when activeEnv='PROD'
  it('9.45q: dispatch passes target=prod when activeEnv=PROD', async () => {
    mockRequestDispatch.mockReset()
    mockRequestDispatch.mockResolvedValue({ ok: true, workflow: 'populate-urls.yml', inputs: {}, runs_url: 'x' })
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, activeEnv: 'PROD' as const },
    })
    await fireEvent.click(container.querySelector('[data-field="event-import-btn"]')!)
    expect(mockRequestDispatch).toHaveBeenCalledWith('populate-urls.yml', expect.objectContaining({
      event_code: 'PPW-WRO-2025-01',
      target: 'prod',
    }))
  })

  // 9.45n — onrefresh rejection sets refresh-failed state, auto-clears
  it('9.45n: refresh failure renders error state, auto-clears after 3s', async () => {
    vi.useFakeTimers()
    const onrefresh = vi.fn().mockRejectedValue(new Error('network blip'))
    const { container } = render(EventManager, {
      props: { ...propsWithTournaments, onrefresh },
    })
    await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
    await vi.advanceTimersByTimeAsync(0)
    const expandBtn = container.querySelector('[data-field="expand-btn"]')!
    expect(expandBtn.classList.contains('refresh-failed')).toBe(true)
    await vi.advanceTimersByTimeAsync(3_001)
    expect(expandBtn.classList.contains('refresh-failed')).toBe(false)
    vi.useRealTimers()
  })
})

// ============================================================================
// Phase 3c (ph3c.1–ph3c.12) — season selector + txt_code edit + id_prior_event
// picker + Skeletons panel. See ~/.claude/plans/eager-knitting-fog.md.
// ============================================================================

describe('EventManager Phase 3c', () => {
  // Multi-season fixture so the season selector + prior-event picker have
  // something to surface (prior season + a CREATED skeleton in the new season).
  const PHASE3_SEASONS: Season[] = [
    { id_season: 1, txt_code: 'SPWS-2024-2025', dt_start: '2024-09-01', dt_end: '2025-06-30', bool_active: false, enum_ranking_publication: 'PPW_ONLY' },
    { id_season: 2, txt_code: 'SPWS-2025-2026', dt_start: '2025-09-01', dt_end: '2026-06-30', bool_active: true, enum_ranking_publication: 'FULL' },
  ]

  const PRIOR_EVENT: CalendarEvent = {
    id_event: 100,
    txt_code: 'PEW1-2024-2025',
    txt_name: 'PEW1 Madrid',
    id_season: 1,
    txt_season_code: 'SPWS-2024-2025',
    txt_location: 'Madrid',
    txt_country: 'ES',
    id_organizer: null,
    txt_organizer_name: null,
    txt_venue_address: null,
    url_invitation: null,
    num_entry_fee: null,
    txt_entry_fee_currency: null,
    dt_start: '2024-11-15',
    dt_end: '2024-11-15',
    arr_weapons: [],
    url_event: null,
    enum_status: 'COMPLETED',
    num_tournaments: 6,
    bool_has_international: true,
    url_registration: null,
    dt_registration_deadline: null,
    url_event_2: null, url_event_3: null, url_event_4: null, url_event_5: null,
  }

  const SKELETON: CalendarEvent = {
    id_event: 200,
    txt_code: 'PEW1-2025-2026',
    txt_name: 'PEW1-2025-2026',
    id_season: 2,
    txt_season_code: 'SPWS-2025-2026',
    txt_location: 'Madrid',
    txt_country: 'ES',
    id_organizer: null,
    txt_organizer_name: null,
    txt_venue_address: null,
    url_invitation: null,
    num_entry_fee: null,
    txt_entry_fee_currency: null,
    dt_start: null,
    dt_end: null,
    arr_weapons: [],
    url_event: null,
    enum_status: 'CREATED',
    num_tournaments: 6,
    bool_has_international: true,
    url_registration: null,
    dt_registration_deadline: null,
    url_event_2: null, url_event_3: null, url_event_4: null, url_event_5: null,
  }

  // A non-skeleton event in the new season (PLANNED status), so the panel
  // filter has a non-CREATED row to ignore.
  const PLANNED_EVENT: CalendarEvent = {
    ...SKELETON,
    id_event: 201,
    txt_code: 'PEW2-2025-2026',
    txt_name: 'PEW2-2025-2026',
    enum_status: 'PLANNED',
    txt_location: 'Berlin',
  }

  function phase3Props(overrides: Record<string, unknown> = {}) {
    return {
      events: [PRIOR_EVENT, SKELETON, PLANNED_EVENT],
      priorEvents: [PRIOR_EVENT],
      seasons: PHASE3_SEASONS,
      organizers: MOCK_ORGANIZERS,
      selectedSeasonId: 2,
      isAdmin: true,
      oncreate: vi.fn(),
      onupdate: vi.fn(),
      onupdatestatus: vi.fn(),
      ondelete: vi.fn(),
      onseasonchange: vi.fn(),
      ...overrides,
    }
  }

  // ph3c.1 — season selector dropdown renders an option per season
  it('ph3c.1: season selector renders an option for every season', () => {
    const { container } = render(EventManager, { props: phase3Props() })
    const select = container.querySelector('[data-field="event-season-selector"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    expect(Array.from(select.options).map((o) => o.value)).toEqual(['1', '2'])
  })

  // ph3c.2 — changing the selector calls onseasonchange with the new id
  it('ph3c.2: changing season selector fires onseasonchange', async () => {
    const onseasonchange = vi.fn()
    const { container } = render(EventManager, { props: phase3Props({ onseasonchange }) })
    const select = container.querySelector('[data-field="event-season-selector"]') as HTMLSelectElement
    await fireEvent.change(select, { target: { value: '1' } })
    expect(onseasonchange).toHaveBeenCalledWith(1)
  })

  // ph3c.3 — edit form has form-event-code input pre-filled with txt_code
  it('ph3c.3: edit form pre-fills form-event-code with the existing txt_code', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    const editBtns = container.querySelectorAll('[data-field="edit-btn"]')
    await fireEvent.click(editBtns[0]!) // edit the SKELETON event (in season 2)
    const codeInput = container.querySelector('[data-field="form-event-code"]') as HTMLInputElement
    expect(codeInput).not.toBeNull()
    expect(codeInput.value).toBe('PEW1-2025-2026')
  })

  // ph3c.4 — changing form-event-code surfaces the cascade hint
  it('ph3c.4: changing form-event-code shows the cascade hint', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    // Hint not visible while code matches the existing event
    expect(container.querySelector('[data-field="form-event-code-cascade-hint"]')).toBeNull()
    const codeInput = container.querySelector('[data-field="form-event-code"]') as HTMLInputElement
    await fireEvent.input(codeInput, { target: { value: 'PEW1B-2025-2026' } })
    expect(container.querySelector('[data-field="form-event-code-cascade-hint"]')).not.toBeNull()
  })

  // ph3c.5 — id_prior_event picker only lists events from prior seasons
  it('ph3c.5: form-prior-event picker only lists events from chronologically prior seasons', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    const select = container.querySelector('[data-field="form-prior-event"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    // Options: "(none)" + every event from a prior season. The two same-season
    // events (skeleton + planned) must NOT appear.
    const values = Array.from(select.options).map((o) => o.value)
    expect(values).toContain('100') // PRIOR_EVENT
    expect(values).not.toContain('200') // SKELETON itself
    expect(values).not.toContain('201') // PLANNED_EVENT same-season
  })

  // ph3c.6 — handleSave threads `code` only when changed
  it('ph3c.6: handleSave passes `code` only when txt_code was edited', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: phase3Props({ onupdate }) })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    // Save without changing the code → params.code should be undefined
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdate).toHaveBeenCalled()
    const params = onupdate.mock.calls[0][1]
    expect(params.code).toBeUndefined()
  })

  it('ph3c.6: handleSave passes `code` when txt_code is edited', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: phase3Props({ onupdate }) })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    const codeInput = container.querySelector('[data-field="form-event-code"]') as HTMLInputElement
    await fireEvent.input(codeInput, { target: { value: 'PEW1B-2025-2026' } })
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    const params = onupdate.mock.calls[0][1]
    expect(params.code).toBe('PEW1B-2025-2026')
  })

  // ph3c.7 — the picker is authoritative for the carry-over FK. With no prior
  // link selected ("— none —"), handleSave sends the -1 unlink sentinel (migration
  // 20260627000001) so the backend clears the FK rather than leaving it unchanged.
  it('ph3c.7: handleSave sends -1 sentinel when the picker is "none"', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: phase3Props({ onupdate }) })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    const params = onupdate.mock.calls[0][1]
    expect(params).toHaveProperty('priorEventId')
    expect(params.priorEventId).toBe(-1)
  })

  it('ph3c.7: handleSave threads selected priorEventId from picker', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: phase3Props({ onupdate }) })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    const select = container.querySelector('[data-field="form-prior-event"]') as HTMLSelectElement
    await fireEvent.change(select, { target: { value: '100' } })
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    const params = onupdate.mock.calls[0][1]
    expect(params.priorEventId).toBe(100)
  })

  // ph3c.7 — round-trip: an event carrying a saved id_prior_event (now exposed by
  // vw_calendar, migration 20260627000001) pre-selects that option on reopen. This
  // is the user-reported symptom: the link no longer resets to "none" on reopen.
  it('ph3c.7: opening an event pre-fills the picker from its saved id_prior_event', async () => {
    const linked: CalendarEvent = { ...SKELETON, id_prior_event: 100 }
    const { container } = render(EventManager, {
      props: phase3Props({ events: [PRIOR_EVENT, linked, PLANNED_EVENT] }),
    })
    await fireEvent.click(container.querySelectorAll('[data-field="edit-btn"]')[0]!)
    const select = container.querySelector('[data-field="form-prior-event"]') as HTMLSelectElement
    expect(select.value).toBe('100')
  })

  // ph3c.8 — Skeletons panel renders collapsed by default; count = 1 (SKELETON)
  it('ph3c.8: Skeletons panel renders with the right count, collapsed by default', () => {
    const { container } = render(EventManager, { props: phase3Props() })
    const panel = container.querySelector('[data-field="event-skel-panel"]')
    expect(panel).not.toBeNull()
    expect(container.querySelector('[data-field="event-skel-panel-body"]')).toBeNull()
    const count = container.querySelector('[data-field="event-skel-panel-count"]')!
    expect(count.textContent).toMatch(/\b1\b/) // exactly 1 skeleton in season 2
  })

  // ph3c.9 — clicking the panel header expands the body
  it('ph3c.9: clicking the panel header expands the body', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    expect(container.querySelector('[data-field="event-skel-panel-body"]')).toBeNull()
    await fireEvent.click(container.querySelector('[data-field="event-skel-panel-header"]')!)
    expect(container.querySelector('[data-field="event-skel-panel-body"]')).not.toBeNull()
  })

  // ph3c.10 — expanded body lists CREATED rows only (PLANNED is filtered out)
  it('ph3c.10: expanded panel lists only CREATED events', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    await fireEvent.click(container.querySelector('[data-field="event-skel-panel-header"]')!)
    const rows = container.querySelectorAll('[data-field="event-skel-row"]')
    expect(rows.length).toBe(1)
    expect(rows[0].textContent).toContain('PEW1-2025-2026')
    expect(rows[0].textContent).not.toContain('PEW2-2025-2026') // PLANNED filtered
  })

  // ph3c.11 — each skeleton row carries the CREATED status badge
  it('ph3c.11: skeleton rows render the CREATED status badge', async () => {
    const { container } = render(EventManager, { props: phase3Props() })
    await fireEvent.click(container.querySelector('[data-field="event-skel-panel-header"]')!)
    const badge = container.querySelector('[data-field="event-skel-row-badge"]')!
    expect(badge.classList.contains('status-created')).toBe(true)
    expect(badge.textContent).toContain('CREATED')
  })

  // ph3c.12 — empty state when no CREATED events exist in the selected season
  it('ph3c.12: panel shows empty state when no skeletons exist', async () => {
    const { container } = render(EventManager, {
      props: phase3Props({ events: [PRIOR_EVENT, PLANNED_EVENT] }), // no SKELETON
    })
    await fireEvent.click(container.querySelector('[data-field="event-skel-panel-header"]')!)
    const body = container.querySelector('[data-field="event-skel-panel-body"]')!
    expect(body.querySelector('.skel-empty')).not.toBeNull()
  })

  // N13.6 — overlap-clobber: the EXISTING tournament accordion is untouched; each
  // committed tournament gains a single "skip ingestion" checkbox that maps to its
  // FTL source round and persists the skip via fn_set_event_source_override.
  describe('skip-ingestion checkbox (N13.6)', () => {
    // event id_event=10 matches MOCK_TOURNAMENTS (V2·M·EPEE under event 10).
    const eventWithSources: CalendarEvent = {
      ...MOCK_EVENTS[0],
      json_ingest_sources: [
        { name: 'Szpada Mężczyzn kat. 2', url: 'u_v2', weapon: 'EPEE', gender: 'M',
          status: 'committed', committed_categories: ['V2'], categories: ['V2'] },
      ],
      json_source_overrides: null,
    }
    const props = {
      events: [eventWithSources],
      seasons: MOCK_SEASONS,
      organizers: MOCK_ORGANIZERS,
      tournaments: MOCK_TOURNAMENTS,
      selectedSeasonId: 1,
      isAdmin: true,
      oncreate: vi.fn(),
      onupdate: vi.fn(),
      onupdatestatus: vi.fn(),
      ondelete: vi.fn(),
      ondeletetournament: vi.fn(),
    }

    beforeEach(() => { mockSetSourceOverride.mockClear() })

    it('tournament accordion still renders its rows (unchanged)', async () => {
      const { container } = render(EventManager, { props })
      await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
      expect(container.querySelectorAll('[data-field="tournament-row"]').length).toBeGreaterThan(0)
    })

    it('committed tournament shows a skip-ingestion checkbox', async () => {
      const { container } = render(EventManager, { props })
      await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
      expect(container.querySelector('[data-field="tourn-skip-ingest"]')).not.toBeNull()
    })

    it('ticking skip persists the source URL via the RPC', async () => {
      const { container } = render(EventManager, { props })
      await fireEvent.click(container.querySelector('[data-field="expand-btn"]')!)
      await fireEvent.click(container.querySelector('[data-field="tourn-skip-ingest"]')!)
      expect(mockSetSourceOverride).toHaveBeenCalledWith(10, { skip: ['u_v2'] })
    })
  })
})

// Per-event payment account (migration 20260902000001). The account shown on the
// registration payment step is resolved event → organizer; these two fields are
// the override. Registration exists to support collecting a fee, so enabling it
// with no account anywhere is a configuration mistake rather than a legitimate
// state — the database refuses it and the editor must not offer it.
describe('EventManager — payment account', () => {
  // propsWithTournaments is scoped to the describe above, so build the same
  // shape here from the shared module-level fixtures.
  const payProps = {
    events: MOCK_EVENTS,
    seasons: MOCK_SEASONS,
    organizers: MOCK_ORGANIZERS,
    tournaments: MOCK_TOURNAMENTS,
    selectedSeasonId: 1,
    isAdmin: true,
    oncreate: vi.fn(),
    onupdate: vi.fn(),
  }

  it('PAY-UI-01: payee and IBAN render and save with the event', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...payProps, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const payee = container.querySelector('[data-field="form-payee"]') as HTMLInputElement
    const iban = container.querySelector('[data-field="form-iban"]') as HTMLInputElement
    expect(payee).not.toBeNull()
    expect(iban).not.toBeNull()

    await fireEvent.input(payee, { target: { value: 'KLUB ORGANIZATORA' } })
    await fireEvent.input(iban, { target: { value: 'PL 27 1140 2004 0000 3002 0135 5387' } })
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(onupdate).toHaveBeenCalledWith(10, expect.objectContaining({
      payee: 'KLUB ORGANIZATORA',
      iban: 'PL 27 1140 2004 0000 3002 0135 5387',
    }))
  })

  it('PAY-UI-02: an IBAN failing the checksum is refused before it reaches the RPC', async () => {
    // Caught here so the administrator sees why, rather than as a constraint
    // violation surfacing from the database — which is still what binds.
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...payProps, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const iban = container.querySelector('[data-field="form-iban"]') as HTMLInputElement
    await fireEvent.input(iban, { target: { value: 'PL 06 1090 1665 0000 0001 5004 1548' } })
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(container.querySelector('[data-field="form-iban-error"]')).not.toBeNull()
    expect(onupdate).not.toHaveBeenCalled()
  })

  it('PAY-UI-03: a blank IBAN saves — inheriting the organizer account is normal', async () => {
    const onupdate = vi.fn()
    const { container } = render(EventManager, { props: { ...payProps, onupdate } })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)

    const iban = container.querySelector('[data-field="form-iban"]') as HTMLInputElement
    await fireEvent.input(iban, { target: { value: '   ' } })
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)

    expect(container.querySelector('[data-field="form-iban-error"]')).toBeNull()
    expect(onupdate).toHaveBeenCalled()
  })

  it('PAY-UI-05: an inherited account leaves the override fields empty', async () => {
    // vw_calendar returns the RESOLVED account in txt_payee/txt_iban and the
    // event's OWN value in txt_event_payee/txt_event_iban. Binding the editor to
    // the resolved pair would show the organizer's account in the override
    // fields, and saving would silently turn an inherited account into a
    // per-event one — pinning the event to a number that should have followed
    // its organizer.
    const inherited = {
      ...payProps,
      events: payProps.events.map((e, i) =>
        i === 0
          ? {
              ...e,
              txt_payee: 'ORGANIZER DEFAULT',
              txt_iban: 'PL 06 1090 1665 0000 0001 5004 1549',
              txt_event_payee: null,
              txt_event_iban: null,
              txt_payment_source: 'ORGANIZER' as const,
            }
          : e,
      ),
    }
    const { container } = render(EventManager, { props: inherited })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    expect((container.querySelector('[data-field="form-payee"]') as HTMLInputElement).value).toBe('')
    expect((container.querySelector('[data-field="form-iban"]') as HTMLInputElement).value).toBe('')
  })

  it('PAY-UI-04: states which account the event will show', async () => {
    // Leaving the override empty is the normal case and must read as inherited,
    // not as an error.
    const { container } = render(EventManager, { props: payProps })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    const source = container.querySelector('[data-field="form-payment-source"]') as HTMLElement
    expect(source).not.toBeNull()
    expect(source.textContent?.trim()).not.toBe('')
  })
})

describe('EventManager — show the ranking place (FR-175)', () => {
  // The first mock event (id 10) with our registration on or off.
  function seedProps(registrationOn: boolean, extra: Record<string, unknown> = {}) {
    return {
      events: MOCK_EVENTS.map((e, i) => (i === 0 ? { ...e, bool_use_spws_registration: registrationOn } : e)),
      seasons: MOCK_SEASONS,
      organizers: MOCK_ORGANIZERS,
      tournaments: MOCK_TOURNAMENTS,
      selectedSeasonId: 1,
      isAdmin: true,
      oncreate: vi.fn(),
      onupdate: vi.fn(),
      onupdatestatus: vi.fn(),
      ...extra,
    }
  }
  const box = (c: HTMLElement) => c.querySelector('[data-field="form-show-seed"]') as HTMLInputElement
  const settle = () => new Promise((r) => setTimeout(r, 0))

  beforeEach(() => {
    mockFetchShowSeed.mockReset()
    mockFetchShowSeed.mockResolvedValue(false)
  })

  // ELRANK.09
  it('ELRANK.09: the box sits in the "Rejestracja SPWS" section and shows the stored value', async () => {
    mockFetchShowSeed.mockResolvedValue(true)
    const { container } = render(EventManager, { props: seedProps(true) })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    const section = container.querySelector('[data-field="spws-registration-section"]')!
    expect(section.querySelector('[data-field="form-show-seed"]')).not.toBeNull()
    expect(mockFetchShowSeed).toHaveBeenCalledWith(10)
    expect(box(container).checked).toBe(true)
    expect(box(container).disabled).toBe(false)
  })

  it('ELRANK.09: the box is disabled while our registration is off', async () => {
    const { container } = render(EventManager, { props: seedProps(false) })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    expect(box(container).disabled).toBe(true)
  })

  // ELRANK.10
  it('ELRANK.10: saving without a change does not call onupdateshowseed', async () => {
    const onupdateshowseed = vi.fn()
    const { container } = render(EventManager, { props: seedProps(true, { onupdateshowseed }) })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdateshowseed).not.toHaveBeenCalled()
  })

  it('ELRANK.10: ticking the box and saving sends it on', async () => {
    const onupdateshowseed = vi.fn()
    const { container } = render(EventManager, { props: seedProps(true, { onupdateshowseed }) })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    await fireEvent.click(box(container))
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdateshowseed).toHaveBeenCalledWith(10, true)
  })

  it('ELRANK.10: switching our registration off sends the ranking place off too', async () => {
    mockFetchShowSeed.mockResolvedValue(true)
    const onupdateshowseed = vi.fn()
    const { container } = render(EventManager, { props: seedProps(true, { onupdateshowseed }) })
    await fireEvent.click(container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    await fireEvent.click(container.querySelector('[data-field="form-use-spws-registration"]')!)
    expect(box(container).checked).toBe(false)
    expect(box(container).disabled).toBe(true)
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdateshowseed).toHaveBeenCalledWith(10, false)
  })

  it('ELRANK.10: a new event has no box (registration is switched on later), reads and sends nothing', async () => {
    const onupdateshowseed = vi.fn()
    const oncreate = vi.fn()
    const { container } = render(EventManager, { props: seedProps(true, { onupdateshowseed, oncreate }) })
    await fireEvent.click(container.querySelector('[data-field="add-event-btn"]')!)
    await settle()
    expect(mockFetchShowSeed).not.toHaveBeenCalled()
    expect(box(container)).toBeNull()
    await fireEvent.click(container.querySelector('[data-field="form-save-btn"]')!)
    expect(onupdateshowseed).not.toHaveBeenCalled()
  })
})

describe('EventManager — the revenue forecast link (FR-176)', () => {
  // The first mock event (id 10, PPW-WRO-2025-01) with our registration stored on or off.
  // Both keys are invented.
  const KEY_A = '11111111-2222-4333-8444-555555555555'
  const KEY_B = '66666666-7777-4888-8999-000000000000'
  function revProps(registrationOn: boolean, extra: Record<string, unknown> = {}) {
    return {
      events: MOCK_EVENTS.map((e, i) => (i === 0 ? { ...e, bool_use_spws_registration: registrationOn } : e)),
      seasons: MOCK_SEASONS,
      organizers: MOCK_ORGANIZERS,
      tournaments: MOCK_TOURNAMENTS,
      selectedSeasonId: 1,
      isAdmin: true,
      oncreate: vi.fn(),
      onupdate: vi.fn(),
      onupdatestatus: vi.fn(),
      ...extra,
    }
  }
  const settle = () => new Promise((r) => setTimeout(r, 0))
  const q = (c: HTMLElement, f: string) => c.querySelector(`[data-field="${f}"]`) as HTMLElement | null
  const urlFor = (key: string) => `${new URL('register.html', window.location.href).href}?event=PPW-WRO-2025-01&view=revenue&k=${key}`

  async function open(registrationOn: boolean, extra: Record<string, unknown> = {}) {
    const r = render(EventManager, { props: revProps(registrationOn, extra) })
    await fireEvent.click(r.container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    return r.container
  }

  beforeEach(() => {
    mockFetchReportToken.mockReset()
    mockFetchReportToken.mockResolvedValue(null)
    mockIssueReportToken.mockReset()
  })

  // REVFC.26
  it('REVFC.26: the block sits right after the entry-list link, inactive while our registration is not stored on', async () => {
    const c = await open(false)
    const block = q(c, 'form-revenue-link')!
    expect(block).not.toBeNull()
    const listLabel = q(c, 'form-entry-list-url')!.closest('label')!
    expect(listLabel.nextElementSibling).toBe(block)
    expect(block.textContent).toContain('Link do prognozy przychodu (dla organizatora)')
    expect(block.textContent).toContain('Dostępne po włączeniu i zapisaniu rejestracji SPWS.')
    expect(q(c, 'form-revenue-create')).toBeNull()
    expect(mockFetchReportToken).not.toHaveBeenCalled()
    // ticking the box without saving does not make it active
    await fireEvent.click(q(c, 'form-use-spws-registration')!)
    expect(q(c, 'form-revenue-create')).toBeNull()
  })

  it('REVFC.26: „Utwórz link” issues a key and shows the link', async () => {
    mockIssueReportToken.mockResolvedValue(KEY_A)
    const c = await open(true)
    expect(mockFetchReportToken).toHaveBeenCalledWith(10)
    expect(q(c, 'form-revenue-url')).toBeNull()
    await fireEvent.click(q(c, 'form-revenue-create')!)
    await settle()
    expect(mockIssueReportToken).toHaveBeenCalledWith(10)
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toBe(urlFor(KEY_A))
    expect((q(c, 'form-revenue-url') as HTMLInputElement).readOnly).toBe(true)
  })

  it('REVFC.26: an existing key is shown when the form opens', async () => {
    mockFetchReportToken.mockResolvedValue(KEY_A)
    const c = await open(true)
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toBe(urlFor(KEY_A))
    expect(q(c, 'form-revenue-create')).toBeNull()
    expect(q(c, 'form-revenue-link')!.textContent).toContain('Każdy, kto ma ten link, widzi prognozę.')
  })

  it('REVFC.26: a failed call shows its message in the block', async () => {
    mockIssueReportToken.mockRejectedValue(new Error('REPORT_NEEDS_SPWS_REGISTRATION'))
    const c = await open(true)
    await fireEvent.click(q(c, 'form-revenue-create')!)
    await settle()
    expect(q(c, 'form-revenue-error')!.textContent).toContain('REPORT_NEEDS_SPWS_REGISTRATION')
  })

  // REVFC.27
  it('REVFC.27: „Kopiuj” copies the link and says so', async () => {
    mockFetchReportToken.mockResolvedValue(KEY_A)
    const writeText = vi.fn(() => Promise.resolve())
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const c = await open(true)
    await fireEvent.click(q(c, 'form-revenue-copy')!)
    await settle()
    expect(writeText).toHaveBeenCalledWith(urlFor(KEY_A))
    expect(q(c, 'form-revenue-copy')!.textContent?.trim()).toBe('Skopiowano')
  })

  it('REVFC.27: „Otwórz” points at the link in a new tab', async () => {
    mockFetchReportToken.mockResolvedValue(KEY_A)
    const c = await open(true)
    const a = q(c, 'form-revenue-open') as HTMLAnchorElement
    expect(a.getAttribute('href')).toBe(urlFor(KEY_A))
    expect(a.getAttribute('target')).toBe('_blank')
    expect(a.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('REVFC.27: „Nowy link” asks, and replaces the link only on yes', async () => {
    mockFetchReportToken.mockResolvedValue(KEY_A)
    mockIssueReportToken.mockResolvedValue(KEY_B)
    const c = await open(true)
    vi.mocked(confirm).mockReturnValueOnce(false)
    await fireEvent.click(q(c, 'form-revenue-new')!)
    await settle()
    expect(confirm).toHaveBeenLastCalledWith('Poprzedni link przestanie działać. Utworzyć nowy?')
    expect(mockIssueReportToken).not.toHaveBeenCalled()
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toBe(urlFor(KEY_A))
    vi.mocked(confirm).mockReturnValueOnce(true)
    await fireEvent.click(q(c, 'form-revenue-new')!)
    await settle()
    expect(mockIssueReportToken).toHaveBeenCalledWith(10)
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toBe(urlFor(KEY_B))
  })

  it('REVFC.27: saving the form sends nothing about the key', async () => {
    mockFetchReportToken.mockResolvedValue(KEY_A)
    const onupdate = vi.fn()
    const c = await open(true, { onupdate })
    await fireEvent.click(q(c, 'form-save-btn')!)
    expect(onupdate).toHaveBeenCalledTimes(1)
    expect(JSON.stringify(onupdate.mock.calls[0])).not.toContain(KEY_A)
    expect(JSON.stringify(onupdate.mock.calls[0])).not.toContain('view=revenue')
    expect(mockIssueReportToken).not.toHaveBeenCalled()
  })
})


describe('EventManager — the short links and the QR codes (plan rev 4, FR-200, FR-201)', () => {
  // The first mock event (id 10, PPW-WRO-2025-01) with our registration stored on or off.
  // The ID 10 stands for a PROD event ID here. The key is invented.
  const KEY = '11111111-2222-4333-8444-555555555555'
  function shortProps(registrationOn: boolean, activeEnv: 'CERT' | 'PROD', extra: Record<string, unknown> = {}) {
    return {
      events: MOCK_EVENTS.map((e, i) => (i === 0 ? { ...e, bool_use_spws_registration: registrationOn } : e)),
      seasons: MOCK_SEASONS,
      organizers: MOCK_ORGANIZERS,
      tournaments: MOCK_TOURNAMENTS,
      selectedSeasonId: 1,
      isAdmin: true,
      activeEnv,
      oncreate: vi.fn(),
      onupdate: vi.fn(),
      onupdatestatus: vi.fn(),
      ...extra,
    }
  }
  const settle = () => new Promise((r) => setTimeout(r, 0))
  const q = (c: HTMLElement, f: string) => c.querySelector(`[data-field="${f}"]`) as HTMLElement | null
  async function open(registrationOn: boolean, activeEnv: 'CERT' | 'PROD') {
    const r = render(EventManager, { props: shortProps(registrationOn, activeEnv) })
    await fireEvent.click(r.container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    return r.container
  }
  let downloads: { name: string; href: string }[] = []

  beforeEach(() => {
    mockFetchReportToken.mockReset()
    mockFetchReportToken.mockResolvedValue(null)
    // SLINK.13 (rev 5): the tests of rev 4 run with the switch of the event on.
    mockFetchShortLinks.mockReset()
    mockFetchShortLinks.mockResolvedValue(true)
    vi.mocked(qrPngBlob).mockClear()
    downloads = []
    URL.createObjectURL = vi.fn(() => 'blob:stub')
    URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push({ name: this.download, href: this.getAttribute('href') ?? '' })
    })
  })

  it('SLINK.04: the PROD form shows the two short links of the stored event ID', async () => {
    const c = await open(true, 'PROD')
    const block = q(c, 'form-short-links')!
    expect(block).not.toBeNull()
    expect((q(c, 'form-short-reg-url') as HTMLInputElement).value).toBe('https://weteraniszermierki.pl/reg/?evt=10')
    expect((q(c, 'form-short-lst-url') as HTMLInputElement).value).toBe('https://weteraniszermierki.pl/lst/?evt=10')
    expect((q(c, 'form-short-reg-url') as HTMLInputElement).readOnly).toBe(true)
    // the block comes after the revenue forecast block (REVFC.26 keeps its place)
    expect(q(c, 'form-revenue-link')!.nextElementSibling).toBe(block)
  })

  it('SLINK.04: with our registration not stored on, the block shows a line and no link', async () => {
    const c = await open(false, 'PROD')
    expect(q(c, 'form-short-links')!.textContent).toContain('Dostępne po włączeniu i zapisaniu rejestracji SPWS.')
    expect(q(c, 'form-short-reg-url')).toBeNull()
    expect(q(c, 'form-short-reg-qr')).toBeNull()
  })

  it('SLINK.04: the stored links of the event do not change', async () => {
    const onupdate = vi.fn()
    const r = render(EventManager, { props: shortProps(true, 'PROD', { onupdate }) })
    await fireEvent.click(r.container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    await fireEvent.click(q(r.container, 'form-save-btn')!)
    expect(JSON.stringify(onupdate.mock.calls[0])).not.toContain('/reg/?evt=')
    expect(JSON.stringify(onupdate.mock.calls[0])).not.toContain('/lst/?evt=')
  })

  it('SLINK.09: the CERT form shows no short link and no QR button, and shows the line', async () => {
    const c = await open(true, 'CERT')
    expect(q(c, 'form-short-reg-url')).toBeNull()
    expect(q(c, 'form-short-lst-url')).toBeNull()
    expect(q(c, 'form-short-reg-qr')).toBeNull()
    expect(q(c, 'form-short-links-cert')!.textContent).toContain('Krótki link i kod QR: panel PROD')
  })

  it('SLINK.04: „Kopiuj” copies the short link and says so', async () => {
    const writeText = vi.fn(() => Promise.resolve())
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const c = await open(true, 'PROD')
    await fireEvent.click(q(c, 'form-short-lst-copy')!)
    await settle()
    expect(writeText).toHaveBeenCalledWith('https://weteraniszermierki.pl/lst/?evt=10')
    expect(q(c, 'form-short-lst-copy')!.textContent?.trim()).toBe('Skopiowano')
  })

  it('QRC.04: „Kod QR” shows the QR code, and „Pobierz PNG” gives the file with the three lines', async () => {
    const c = await open(true, 'PROD')
    expect(q(c, 'form-short-reg-qr-image')).toBeNull()
    await fireEvent.click(q(c, 'form-short-reg-qr')!)
    await settle()
    const image = q(c, 'form-short-reg-qr-image')!
    expect(image.querySelector('svg')).not.toBeNull()
    await fireEvent.click(q(c, 'form-short-reg-png')!)
    await settle()
    expect(qrPngBlob).toHaveBeenCalledWith('https://weteraniszermierki.pl/reg/?evt=10',
      ['PPW-WRO-2025-01', 'PPW Wrocław Szpada', 'weteraniszermierki.pl/reg/?evt=10'])
    expect(downloads).toEqual([{ name: 'PPW-WRO-2025-01-reg.png', href: 'blob:stub' }])
  })

  it('QRC.05: „Pobierz SVG” gives the SVG file of the entry list link', async () => {
    const c = await open(true, 'PROD')
    await fireEvent.click(q(c, 'form-short-lst-qr')!)
    await settle()
    await fireEvent.click(q(c, 'form-short-lst-svg')!)
    await settle()
    expect(downloads).toEqual([{ name: 'PPW-WRO-2025-01-lst.svg', href: 'blob:stub' }])
  })

  it('QRC.06: the texts of the block in English', async () => {
    setLocale('en')
    try {
      const c = await open(true, 'PROD')
      const text = q(c, 'form-short-links')!.textContent!
      expect(text).toContain('Short links and QR codes')
      expect(text).toContain('Registration')
      expect(text).toContain('Entry list')
      expect(q(c, 'form-short-reg-qr')!.textContent?.trim()).toBe('QR code')
      const cert = await open(true, 'CERT')
      expect(q(cert, 'form-short-links-cert')!.textContent).toContain('Short link and QR code: PROD panel')
    } finally {
      setLocale('pl')
    }
  })

  it('QRC.06: the texts of the block in Polish', async () => {
    const c = await open(true, 'PROD')
    const text = q(c, 'form-short-links')!.textContent!
    expect(text).toContain('Krótkie linki i kody QR')
    expect(text).toContain('Zapisy')
    expect(text).toContain('Lista zgłoszonych')
    expect(q(c, 'form-short-reg-qr')!.textContent?.trim()).toBe('Kod QR')
    await fireEvent.click(q(c, 'form-short-reg-qr')!)
    await settle()
    expect(q(c, 'form-short-reg-png')!.textContent?.trim()).toBe('Pobierz PNG')
    expect(q(c, 'form-short-reg-svg')!.textContent?.trim()).toBe('Pobierz SVG')
  })

  it('XLINK.05: the PROD form shows the short revenue forecast link, with no QR button', async () => {
    mockFetchReportToken.mockResolvedValue(KEY)
    const c = await open(true, 'PROD')
    const url = (q(c, 'form-revenue-url') as HTMLInputElement).value
    expect(url).toMatch(/^https:\/\/weteraniszermierki\.pl\/rev\/\?evt=10&k=[A-Za-z0-9_-]{22}$/)
    expect(q(c, 'form-revenue-open')!.getAttribute('href')).toBe(url)
    expect(q(c, 'form-revenue-link')!.querySelector('[data-field$="-qr"]')).toBeNull()
  })

  // ── Rev 5: the switch of the event (E1–E5, signed 2026-12-20) ──────────────
  const box = (c: HTMLElement) => q(c, 'form-short-links-on') as HTMLInputElement | null

  it('SLINK.12: on PROD with the switch off, no block of short links and the long revenue link, as today', async () => {
    mockFetchShortLinks.mockResolvedValue(false)
    mockFetchReportToken.mockResolvedValue(KEY)
    const c = await open(true, 'PROD')
    expect(mockFetchShortLinks).toHaveBeenCalledWith(10)
    expect(box(c)!.checked).toBe(false)
    expect(q(c, 'form-short-links')).toBeNull()
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toContain('register.html?event=PPW-WRO-2025-01&view=revenue&k=' + KEY)
  })

  it('SLINK.13: on PROD with the switch on, the box has its tick, the block and the short revenue link show', async () => {
    mockFetchReportToken.mockResolvedValue(KEY)
    const c = await open(true, 'PROD')
    expect(box(c)!.checked).toBe(true)
    expect(q(c, 'form-short-links')).not.toBeNull()
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toContain('/rev/?evt=10&k=')
  })

  it('SLINK.14: the box sits under „Pokaż miejsce w rankingu” and has its texts', async () => {
    const c = await open(true, 'PROD')
    const label = box(c)!.closest('label')!
    expect(label.textContent).toContain('Krótkie linki i kody QR (weteraniszermierki.pl)')
    const seedHint = q(c, 'form-show-seed-hint')!
    expect(seedHint.nextElementSibling).toBe(label)
    expect(q(c, 'form-short-links-hint')!.textContent).toContain('Oba rodzaje linków działają zawsze')
  })

  it('SLINK.14: the box can change only with „Włącz rejestrację SPWS” ticked', async () => {
    mockFetchShortLinks.mockResolvedValue(false)
    const c = await open(true, 'PROD')
    expect(box(c)!.disabled).toBe(false)
    await fireEvent.click(q(c, 'form-use-spws-registration')!)
    expect(box(c)!.disabled).toBe(true)
  })

  it('SLINK.14: a tick shows the block at once; „Zapisz” writes the switch only when it changed', async () => {
    mockFetchShortLinks.mockResolvedValue(false)
    const onupdateshortlinks = vi.fn()
    const r = render(EventManager, { props: shortProps(true, 'PROD', { onupdateshortlinks }) })
    await fireEvent.click(q(r.container, 'edit-btn')!)
    await settle()
    expect(q(r.container, 'form-short-links')).toBeNull()
    await fireEvent.click(box(r.container)!)
    expect(q(r.container, 'form-short-links')).not.toBeNull()
    await fireEvent.click(q(r.container, 'form-save-btn')!)
    expect(onupdateshortlinks).toHaveBeenCalledWith(10, true)
  })

  it('SLINK.14: „Zapisz” with no change of the switch writes nothing about it', async () => {
    const onupdateshortlinks = vi.fn()
    const r = render(EventManager, { props: shortProps(true, 'PROD', { onupdateshortlinks }) })
    await fireEvent.click(q(r.container, 'edit-btn')!)
    await settle()
    await fireEvent.click(q(r.container, 'form-save-btn')!)
    expect(onupdateshortlinks).not.toHaveBeenCalled()
  })

  it('SLINK.14: switching our registration off also switches the short links off at „Zapisz”', async () => {
    const onupdateshortlinks = vi.fn()
    const r = render(EventManager, { props: shortProps(true, 'PROD', { onupdateshortlinks }) })
    await fireEvent.click(q(r.container, 'edit-btn')!)
    await settle()
    await fireEvent.click(q(r.container, 'form-use-spws-registration')!)
    await fireEvent.click(q(r.container, 'form-save-btn')!)
    expect(onupdateshortlinks).toHaveBeenCalledWith(10, false)
  })

  it('SLINK.15: the CERT form has no switch and does not read it', async () => {
    const c = await open(true, 'CERT')
    expect(box(c)).toBeNull()
    expect(mockFetchShortLinks).not.toHaveBeenCalled()
  })

  it('XLINK.05: the CERT form keeps the long revenue forecast link (a CERT ID is not a PROD ID)', async () => {
    mockFetchReportToken.mockResolvedValue(KEY)
    const c = await open(true, 'CERT')
    expect((q(c, 'form-revenue-url') as HTMLInputElement).value).toContain('register.html?event=PPW-WRO-2025-01&view=revenue&k=' + KEY)
  })

  // EMLET.01–08 — the block „Komunikat organizatora” of the Event form (FR-204,
  // FR-205; plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3:
  // the link of the Parts page holds the letter key, K2 A). The keys are invented.
  const LETTER_KEY = '11111111-2222-4333-8444-555555555555'
  const LETTER_KEY_B = '99999999-2222-4333-8444-555555555555'
  async function openSpws(registrationOn: boolean, activeEnv: 'CERT' | 'PROD', organizer = 'SPWS', key: string | null = LETTER_KEY) {
    mockFetchLetterToken.mockResolvedValue(key)
    mockIssueLetterToken.mockReset()
    const props = shortProps(registrationOn, activeEnv)
    props.events = props.events.map((e, i) => (i === 0 ? { ...e, txt_organizer_code: organizer } : e))
    const r = render(EventManager, { props })
    await fireEvent.click(r.container.querySelector('[data-field="edit-btn"]')!)
    await settle()
    return r.container
  }

  it('EMLET.01: the block shows the link of the Letter page and the link of the Parts page with the key', async () => {
    const c = await openSpws(true, 'PROD')
    const block = q(c, 'form-letter')!
    expect(block.textContent).toContain('Komunikat organizatora')
    expect((q(c, 'form-letter-page-url') as HTMLInputElement).value).toContain('register.html?event=PPW-WRO-2025-01&view=letter')
    expect((q(c, 'form-letter-page-url') as HTMLInputElement).value).not.toContain('k=')
    expect((q(c, 'form-letter-parts-url') as HTMLInputElement).value).toContain(`register.html?event=PPW-WRO-2025-01&view=parts&k=${LETTER_KEY}`)
    expect((q(c, 'form-letter-parts-url') as HTMLInputElement).readOnly).toBe(true)
    expect((q(c, 'form-letter-page-open') as HTMLAnchorElement).getAttribute('href')).toContain('view=letter')
    expect((q(c, 'form-letter-parts-open') as HTMLAnchorElement).getAttribute('href')).toContain(`k=${LETTER_KEY}`)
    expect(mockFetchLetterToken).toHaveBeenCalledWith(MOCK_EVENTS[0].id_event)
  })

  it('EMLET.02: the message for the organizer has the event name and the link of the Parts page with the key', async () => {
    const c = await openSpws(true, 'PROD')
    const message = q(c, 'form-letter-message')!.textContent!
    expect(message).toContain(MOCK_EVENTS[0].txt_name)
    expect(message).toContain(`register.html?event=PPW-WRO-2025-01&view=parts&k=${LETTER_KEY}`)
  })

  it('EMLET.03: „Kopiuj wiadomość dla organizatora” copies the message and says so', async () => {
    const writeText = vi.fn(() => Promise.resolve())
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const c = await openSpws(true, 'PROD')
    const button = q(c, 'form-letter-message-copy')!
    await fireEvent.click(button)
    await settle()
    expect(writeText).toHaveBeenCalledTimes(1)
    expect(String(writeText.mock.calls[0])).toContain(`view=parts&k=${LETTER_KEY}`)
    expect(button.textContent).toContain('Skopiowano')
  })

  it('EMLET.04: the block shows with our registration off too, says that an own letter has priority, and only for SPWS', async () => {
    const c = await openSpws(false, 'PROD')
    expect(q(c, 'form-letter')).not.toBeNull()
    expect(q(c, 'form-letter-parts-url')).not.toBeNull()
    expect(q(c, 'form-letter-hint')!.textContent).toContain('Własny komunikat organizatora ma pierwszeństwo')
    const evf = await openSpws(true, 'PROD', 'EVF')
    expect(q(evf, 'form-letter')).toBeNull()
  })

  it('EMLET.05: with no key the row of the Parts page shows „Utwórz link”, and the message button is off', async () => {
    const c = await openSpws(true, 'PROD', 'SPWS', null)
    expect(q(c, 'form-letter-page-url')).not.toBeNull()
    expect(q(c, 'form-letter-parts-url')).toBeNull()
    expect(q(c, 'form-letter-parts-create')!.textContent).toContain('Utwórz link')
    expect(q(c, 'form-letter-message')).toBeNull()
    expect((q(c, 'form-letter-message-copy') as HTMLButtonElement).disabled).toBe(true)
    expect(q(c, 'form-letter')!.textContent).not.toContain('view=parts')
  })

  it('EMLET.06: „Utwórz link” makes the key and shows the link with the key', async () => {
    const c = await openSpws(true, 'PROD', 'SPWS', null)
    mockIssueLetterToken.mockResolvedValue(LETTER_KEY)
    await fireEvent.click(q(c, 'form-letter-parts-create')!)
    await settle()
    expect(mockIssueLetterToken).toHaveBeenCalledWith(MOCK_EVENTS[0].id_event)
    expect((q(c, 'form-letter-parts-url') as HTMLInputElement).value).toContain(`view=parts&k=${LETTER_KEY}`)
    expect(q(c, 'form-letter-message')!.textContent).toContain(`k=${LETTER_KEY}`)
    expect((q(c, 'form-letter-message-copy') as HTMLButtonElement).disabled).toBe(false)
  })

  it('EMLET.07: „Nowy link” asks first, then shows a different link', async () => {
    const c = await openSpws(true, 'PROD')
    mockIssueLetterToken.mockResolvedValue(LETTER_KEY_B)
    vi.mocked(confirm).mockReturnValueOnce(false)
    await fireEvent.click(q(c, 'form-letter-parts-new')!)
    await settle()
    expect(mockIssueLetterToken).not.toHaveBeenCalled()
    vi.mocked(confirm).mockReturnValueOnce(true)
    await fireEvent.click(q(c, 'form-letter-parts-new')!)
    await settle()
    expect(mockIssueLetterToken).toHaveBeenCalledTimes(1)
    const link = (q(c, 'form-letter-parts-url') as HTMLInputElement).value
    expect(link).toContain(`k=${LETTER_KEY_B}`)
    expect(link).not.toContain(LETTER_KEY)
  })

  it('EMLET.08: a refusal of the database shows an error text and no link', async () => {
    const c = await openSpws(true, 'PROD', 'SPWS', null)
    mockIssueLetterToken.mockRejectedValue(new Error('REPORT_TOKEN_ADMIN_ONLY'))
    await fireEvent.click(q(c, 'form-letter-parts-create')!)
    await settle()
    expect(q(c, 'form-letter-error')!.textContent).toContain('REPORT_TOKEN_ADMIN_ONLY')
    expect(q(c, 'form-letter-parts-url')).toBeNull()
  })

  // Merge review of PR 37, finding C1: the deployed register.html reads PROD, so a
  // letter key of the CERT database opens nothing. The CERT Event form makes no key.
  it('EMLET.09: on CERT the block has no Parts link, no key control and no message, and says that they are in the PROD panel', async () => {
    mockFetchLetterToken.mockClear()
    const c = await openSpws(true, 'CERT')
    expect(q(c, 'form-letter')).not.toBeNull()
    // the Letter page needs no key: its row stays
    expect((q(c, 'form-letter-page-url') as HTMLInputElement).value).toContain('view=letter')
    expect(q(c, 'form-letter-parts-url')).toBeNull()
    expect(q(c, 'form-letter-parts-create')).toBeNull()
    expect(q(c, 'form-letter-parts-new')).toBeNull()
    expect(q(c, 'form-letter-message')).toBeNull()
    expect(q(c, 'form-letter-message-copy')).toBeNull()
    expect(q(c, 'form-letter-key-hint')).toBeNull()
    expect(q(c, 'form-letter-cert')!.textContent).toContain('panel PROD')
    expect(q(c, 'form-letter')!.textContent).not.toContain('view=parts')
    // the CERT form reads no key and makes no key
    expect(mockFetchLetterToken).not.toHaveBeenCalled()
    expect(mockIssueLetterToken).not.toHaveBeenCalled()
  })
})
