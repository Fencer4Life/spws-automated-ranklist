// FR-176 — the event revenue forecast page (REVFC.17–20, 32). The organiser opens
// register.html?event=…&view=revenue&k=<key>; the page reads the event and the
// report, and offers the designed .ods. Every person and the key are invented.

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, fireEvent, waitFor, screen } from '@testing-library/svelte'

vi.mock('../src/lib/api', () => ({
  fetchEventForRegistration: vi.fn(),
  fetchRevenueReport: vi.fn(),
  fetchActualRevenueReport: vi.fn(),
}))
vi.mock('../src/lib/revenueReportOds', async (importOriginal) => {
  const real = await importOriginal<typeof import('../src/lib/revenueReportOds')>()
  return { ...real, buildRevenueOds: vi.fn(real.buildRevenueOds) }
})

import { fetchActualRevenueReport, fetchEventForRegistration, fetchRevenueReport } from '../src/lib/api'
import { buildRevenueOds } from '../src/lib/revenueReportOds'
import { setLocale } from '../src/lib/locale.svelte'
import RevenueReport from '../src/components/RevenueReport.svelte'
import type { ActualRevenueReportRaw, RevenueReportRaw } from '../src/lib/types'

const KEY = '11111111-2222-4333-8444-555555555555'
const mockEvent = vi.mocked(fetchEventForRegistration)
const mockReport = vi.mocked(fetchRevenueReport)
const mockActual = vi.mocked(fetchActualRevenueReport)
const mockOds = vi.mocked(buildRevenueOds)

function raw(over: Partial<RevenueReportRaw> = {}): RevenueReportRaw {
  return {
    ts_generated: '2026-11-22T13:05:00Z',
    currency: 'EUR',
    fees: { '1': 70, '2': 110, '3': 150, fallback_2: false, fallback_3: false },
    entries: [
      { id_registration: 1, txt_surname: 'NOWAK', txt_first_name: 'Anna', enum_gender: 'F', enum_age_category: 'V1', arr_weapons: ['EPEE'], num_fee: 70 },
      { id_registration: 2, txt_surname: 'KOWALSKI', txt_first_name: 'Jan', enum_gender: 'M', enum_age_category: 'V2', arr_weapons: ['EPEE', 'FOIL'], num_fee: 110 },
      { id_registration: 3, txt_surname: 'WIERZBA', txt_first_name: 'Ola', enum_gender: 'F', enum_age_category: 'V0', arr_weapons: ['EPEE', 'FOIL', 'SABRE'], num_fee: 150 },
      { id_registration: 4, txt_surname: 'ZIELIŃSKI', txt_first_name: 'Piotr', enum_gender: 'M', enum_age_category: 'V1', arr_weapons: ['SABRE'], num_fee: 70 },
    ],
    ...over,
  }
}

const EVENT = {
  id_event: 3,
  txt_code: 'PEW5',
  txt_name: 'PEW5 Łomianki',
  dt_start: '2026-12-12',
  dt_end: '2026-12-13',
  txt_location: 'Łomianki',
}

const testid = (id: string) => screen.getByTestId(id)
const cellsOf = (row: Element) => Array.from(row.querySelectorAll('th, td')).map((c) => c.textContent?.trim())

beforeEach(() => {
  vi.clearAllMocks()
  setLocale('pl')
  mockEvent.mockResolvedValue(EVENT as never)
  mockReport.mockResolvedValue(raw())
  mockActual.mockResolvedValue(null)
})

describe('REVFC.17 — the report', () => {
  it('shows the head, the three figures, both tables and the entries', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Prognoza przychodu')).toBeTruthy()
    expect(mockReport).toHaveBeenCalledWith(3, KEY)
    expect(screen.getByText('PEW5 Łomianki')).toBeTruthy()
    expect(screen.getByText('12–13 grudnia 2026 · Łomianki')).toBeTruthy()
    expect(testid('rev-as-of').textContent).toBe('Stan na 22 listopada 2026, 14:05 · na podstawie zgłoszeń, nie wpłat')
    expect(testid('rev-fig-entries').textContent).toBe('4')
    expect(testid('rev-fig-starts').textContent).toBe('7')
    expect(testid('rev-fig-revenue').textContent).toBe('400 EUR')
    const tiers = testid('rev-tiers').querySelectorAll('tbody tr')
    expect(cellsOf(tiers[0])).toEqual(['1 broń', '2', '70 EUR', '140 EUR'])
    expect(cellsOf(tiers[2])).toEqual(['3 bronie', '1', '150 EUR', '150 EUR'])
    expect(cellsOf(testid('rev-tiers').querySelector('tfoot tr')!)).toEqual(['Razem', '4', '', '400 EUR'])
    const weapons = testid('rev-weapons').querySelectorAll('tbody tr')
    expect(cellsOf(weapons[0])).toEqual(['Szpada', '2', '120 EUR', '1', '55 EUR', '175 EUR'])
    expect(cellsOf(testid('rev-weapons').querySelector('tfoot tr')!)).toEqual(['Razem', '4', '220 EUR', '3', '180 EUR', '400 EUR'])
    const entries = testid('rev-entries').querySelectorAll('tbody.rr-rows tr')
    expect(entries).toHaveLength(4)
    expect(cellsOf(entries[0])).toEqual(['1', 'KOWALSKI Jan', 'M', 'V2', '✓', '✓', '', '2', '110 EUR'])
    expect(cellsOf(entries[1])[2]).toBe('K')
  })

  it('in English', async () => {
    setLocale('en')
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Revenue forecast')).toBeTruthy()
    // ICU writes an English range with thin spaces around the dash
    expect(screen.getByText(/^12\s–\s13 December 2026 · Łomianki$/)).toBeTruthy()
    expect(testid('rev-fig-revenue').textContent).toBe('400 EUR')
    expect(cellsOf(testid('rev-tiers').querySelectorAll('tbody tr')[1])).toEqual(['2 weapons', '1', '110 EUR', '110 EUR'])
    expect(cellsOf(testid('rev-entries').querySelectorAll('tbody.rr-rows tr')[1])[2]).toBe('F')
  })
})

describe('REVFC.17 — a share that is not a whole amount keeps its fraction', () => {
  it('75 over two weapons is 37,5 in each; the totals stay whole', async () => {
    mockReport.mockResolvedValue(raw({
      fees: { '1': 50, '2': 75, '3': 100, fallback_2: false, fallback_3: false },
      entries: [{ id_registration: 1, txt_surname: 'KOWALSKI', txt_first_name: 'Jan', enum_gender: 'M', enum_age_category: 'V2', arr_weapons: ['EPEE', 'FOIL'], num_fee: 75 }],
    }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Prognoza przychodu')
    expect(testid('rev-fig-revenue').textContent).toBe('75 EUR')
    const weapons = testid('rev-weapons').querySelectorAll('tbody tr')
    expect(cellsOf(weapons[0])).toEqual(['Szpada', '0', '0 EUR', '1', '37,5 EUR', '37,5 EUR'])
    expect(cellsOf(testid('rev-weapons').querySelector('tfoot tr')!)).toEqual(['Razem', '0', '0 EUR', '2', '75 EUR', '75 EUR'])
  })
})

describe('REVFC.18 — link not active, not found, no entries', () => {
  it('no key: „link not active”, no number, no report read', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: '' })
    expect(await screen.findByText('Ten link nie jest aktywny. Poproś administratora o nowy.')).toBeTruthy()
    expect(mockReport).not.toHaveBeenCalled()
    expect(screen.queryByTestId('rev-fig-entries')).toBeNull()
  })
  it('a NULL answer: „link not active”', async () => {
    mockReport.mockResolvedValue(null)
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Ten link nie jest aktywny. Poproś administratora o nowy.')).toBeTruthy()
    expect(screen.queryByTestId('rev-fig-entries')).toBeNull()
  })
  it('an unknown event: „not found”', async () => {
    mockEvent.mockResolvedValue(null)
    render(RevenueReport, { eventCode: 'NOPE', token: KEY })
    expect(await screen.findByText('Nie znaleziono wydarzenia.')).toBeTruthy()
    expect(mockReport).not.toHaveBeenCalled()
  })
  it('a live key and no entries: zeros and „Brak zgłoszeń.”', async () => {
    mockReport.mockResolvedValue(raw({ entries: [] }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Brak zgłoszeń.')).toBeTruthy()
    expect(testid('rev-fig-entries').textContent).toBe('0')
    expect(testid('rev-fig-revenue').textContent).toBe('0 EUR')
  })
})

describe('REVFC.19 — the notes', () => {
  it('the equal-share line always, and no missing-tier line when every tier is set', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Opłata zgłoszenia w kilku broniach jest dzielona po równo między te bronie.')).toBeTruthy()
    expect(screen.queryByText(/Brak ceny/)).toBeNull()
  })
  it('the missing-tier line with its count only when used', async () => {
    mockReport.mockResolvedValue(raw({ fees: { '1': 70, '2': 140, '3': 150, fallback_2: true, fallback_3: false } }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Brak ceny za 2 bronie w ustawieniach wydarzenia: przyjęto 2 × opłata za 1 broń (zgłoszeń: 1).')).toBeTruthy()
    expect(screen.queryByText(/Brak ceny za 3/)).toBeNull()
  })
  it('no fee: the no-fee line instead of money', async () => {
    mockReport.mockResolvedValue(raw({
      fees: { '1': null, '2': null, '3': null, fallback_2: true, fallback_3: true },
      entries: raw().entries.map((e) => ({ ...e, num_fee: null })),
    }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Wydarzenie nie ma ustawionej opłaty: prognoza pokazuje tylko liczby.')).toBeTruthy()
    expect(testid('rev-fig-entries').textContent).toBe('4')
    expect(testid('rev-fig-revenue').textContent).toBe('—')
    expect(document.body.textContent).not.toMatch(/\d EUR/)
  })
})

describe('REVFC.20 — the download', () => {
  it('re-reads the report and builds the file from that model, named by event, date and language', async () => {
    const created: Blob[] = []
    const names: string[] = []
    Object.assign(URL, {
      createObjectURL: vi.fn((b: Blob) => { created.push(b); return 'blob:x' }),
      revokeObjectURL: vi.fn(),
    })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download)
    })
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    const button = await screen.findByRole('button', { name: 'Pobierz .ods' })
    const fresh = raw()
    fresh.entries.push({ id_registration: 5, txt_surname: 'BARAN', txt_first_name: 'Ewa', enum_gender: 'F', enum_age_category: 'V1', arr_weapons: ['FOIL'], num_fee: 70 })
    fresh.ts_generated = '2026-11-23T08:00:00Z'
    mockReport.mockResolvedValue(fresh)
    await fireEvent.click(button)
    await waitFor(() => expect(names).toHaveLength(1))
    expect(mockReport).toHaveBeenCalledTimes(2)
    expect(mockOds).toHaveBeenCalledTimes(1)
    const [model, head, lang] = mockOds.mock.calls[0]
    expect(model.totals.entries).toBe(5)
    expect(head).toMatchObject({ eventName: 'PEW5 Łomianki', eventCode: 'PEW5', dates: '12–13 grudnia 2026', place: 'Łomianki', asOf: '23 listopada 2026, 09:00' })
    expect(lang).toBe('pl')
    expect(names[0]).toBe('prognoza-przychodu-PEW5-2026-11-23.ods')
    expect(created[0].type).toBe('application/vnd.oasis.opendocument.spreadsheet')
    // the screen shows the minute of the file
    expect(testid('rev-fig-entries').textContent).toBe('5')
    click.mockRestore()
  })
})

// The page prints basically as the .ods does (change plan rev 2, signed
// 2026-11-22, Q1 = A): A4 with 15 mm margins, the summary alone on page 1, the
// entries from a new page with the file's column widths, total row and footer.
// What a browser really prints is proven by tools/print_check (Chrome to PDF).
describe('REVFC.32 — the page prints like the file', () => {
  const printStyle = () => document.head.querySelector('style[data-spws-revenue-print]')
  const widths = (id: string) => Array.from(testid(id).querySelectorAll('col')).map((c) => (c as HTMLElement).style.getPropertyValue('--mm'))

  it('the entries table ends with the file\'s total row', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Prognoza przychodu')
    const total = testid('rev-entries').querySelectorAll('tbody.rr-total tr')
    expect(total).toHaveLength(1)
    expect(cellsOf(total[0])).toEqual(['', 'Razem', '', '', '', '', '', '7', '400 EUR'])
    // not a tfoot: a browser repeats a tfoot on every printed page
    expect(testid('rev-entries').querySelector('tfoot')).toBeNull()
  })

  it('the entries start a new printed page; the tables carry the file\'s column widths', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Prognoza przychodu')
    expect(testid('rev-entries').closest('section')!.classList.contains('rr-new-page')).toBe(true)
    expect(testid('rev-tiers').closest('section')!.classList.contains('rr-new-page')).toBe(false)
    expect(widths('rev-tiers')).toEqual(['44', '24', '32', '24'])
    expect(widths('rev-weapons')).toEqual(['44', '24', '32', '24', '32', '24'])
    expect(widths('rev-entries')).toEqual(['10', '62', '12', '12', '16', '16', '16', '14', '22'])
  })

  it('installs the paper and the file\'s footer for the document while the report shows', async () => {
    const view = render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Prognoza przychodu')
    const css = printStyle()?.textContent ?? ''
    expect(css).toContain('size: A4 portrait')
    expect(css).toContain('margin: 15mm')
    expect(css).toContain('@bottom-left { content: "PEW5 Łomianki"')
    expect(css).toContain('@bottom-center { content: "Prognoza przychodu · stan na 22 listopada 2026, 14:05"')
    expect(css).toContain('@bottom-right { content: "Strona " counter(page) " z " counter(pages)')
    view.unmount()
    expect(printStyle()).toBeNull()
  })

  it('the footer follows the language, and an event name cannot break out of its text', async () => {
    setLocale('en')
    mockEvent.mockResolvedValue({ ...EVENT, txt_name: 'A "B" \\C' } as never)
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Revenue forecast')
    const css = printStyle()?.textContent ?? ''
    expect(css).toContain('@bottom-left { content: "A \\"B\\" \\\\C"')
    expect(css).toContain('@bottom-right { content: "Page " counter(page) " of " counter(pages)')
    expect(css).toMatch(/@bottom-center \{ content: "Revenue forecast · as of 22 November 2026, 14:05"/)
  })

  it('every money cell knows its column\'s width and its text\'s length, so print can shrink it to fit (I42)', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Prognoza przychodu')
    const fit = (el: Element) => [(el as HTMLElement).style.getPropertyValue('--mm'), (el as HTMLElement).style.getPropertyValue('--chars')]
    const total = testid('rev-entries').querySelector('tbody.rr-total tr')!.querySelectorAll('td')
    expect(fit(total[8])).toEqual(['22', '7']) // „400 EUR”
    const tierTotal = testid('rev-tiers').querySelector('tfoot tr')!.querySelectorAll('td')
    expect(fit(tierTotal[3])).toEqual(['24', '7'])
    const tierFee = testid('rev-tiers').querySelector('tbody tr')!.querySelectorAll('td')
    expect(fit(tierFee[2])).toEqual(['32', '6']) // „70 EUR”
    const weaponRow = testid('rev-weapons').querySelector('tbody tr')!.querySelectorAll('td')
    expect([fit(weaponRow[2]), fit(weaponRow[4]), fit(weaponRow[5])]).toEqual([['32', '7'], ['32', '6'], ['24', '7']])
    const entry = testid('rev-entries').querySelector('tbody.rr-rows tr')!.querySelectorAll('td')
    expect(fit(entry[8])).toEqual(['22', '7'])
    expect(testid('rev-entries').querySelectorAll('td.fit')).toHaveLength(5)
  })

  it('a link that is not active installs nothing', async () => {
    mockReport.mockResolvedValue(null)
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByText('Ten link nie jest aktywny. Poproś administratora o nowy.')
    expect(printStyle()).toBeNull()
  })
})

// FR-197 — the actual revenue report on the same page (ACTREV.19–21, 28).
function actual(over: Partial<ActualRevenueReportRaw> = {}): ActualRevenueReportRaw {
  return {
    ts_generated: '2026-12-19T18:00:00Z',
    currency: 'EUR',
    fees: { '1': 70, '2': 110, '3': 150, fallback_2: false, fallback_3: false },
    has_list: true,
    ts_list: '2026-12-19T17:42:00Z',
    event_status: 'COMPLETED',
    fencers: [
      { name: 'Nowak Anna', country: 'POL', gender: 'F', category: 'V1', weapons: ['EPEE'], marks: { EPEE: null }, num_fee: 70 },
      { name: 'Obcy Hans', country: 'GER', gender: null, category: null, weapons: ['FOIL', 'SABRE'], marks: { FOIL: null, SABRE: 'DNF' }, num_fee: 110 },
    ],
    refunds: [{ name: 'KOWALSKI Jan', weapons: ['FOIL'], num_declared: 110, num_counted: 70, num_refund: 40 }],
    no_entry: [{ name: 'Obcy Hans', country: 'GER', weapons: ['FOIL', 'SABRE'] }],
    excluded: [],
    scratched: [
      { name: 'Kowalski Jan', country: 'POL', weapon: 'FOIL', took_part: false },
      { name: 'Nowak Anna', country: 'POL', weapon: 'SABRE', took_part: true },
    ],
    ...over,
  }
}

describe('ACTREV.19 — the switch', () => {
  it('a page with a list opens on the actual report and has the switch', async () => {
    mockActual.mockResolvedValue(actual())
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByRole('heading', { level: 1, name: 'Przychód rzeczywisty' })).toBeTruthy()
    expect(mockActual).toHaveBeenCalledWith(3, KEY)
    const sw = testid('rev-switch')
    const forecast = sw.querySelector('[data-tm="view-forecast"]') as HTMLButtonElement
    const act = sw.querySelector('[data-tm="view-actual"]') as HTMLButtonElement
    expect(forecast.textContent).toBe('Prognoza przychodu')
    expect(act.getAttribute('aria-pressed')).toBe('true')
    expect(testid('rev-fig-entries').textContent).toBe('2')
    expect(testid('rev-fig-starts').textContent).toBe('3')
    expect(testid('rev-fig-revenue').textContent).toBe('180 EUR')
    await fireEvent.click(forecast)
    expect(screen.getByRole('heading', { level: 1, name: 'Prognoza przychodu' })).toBeTruthy()
    expect(testid('rev-entries').querySelectorAll('tbody.rr-rows tr')).toHaveLength(4)
  })

  it('a page with no list has no switch and shows the forecast', async () => {
    mockActual.mockResolvedValue(actual({ has_list: false, fencers: [] }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByRole('heading', { level: 1, name: 'Prognoza przychodu' })).toBeTruthy()
    expect(screen.queryByTestId('rev-switch')).toBeNull()
  })

  it('a database with no actual report: the forecast as before, no switch', async () => {
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByText('Prognoza przychodu')).toBeTruthy()
    expect(screen.queryByTestId('rev-switch')).toBeNull()
  })

  it('the column "no gender in the source" shows only when such a fencer exists', async () => {
    mockActual.mockResolvedValue(actual())
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByTestId('rev-switch')
    const head = cellsOf(testid('rev-weapons').querySelector('thead tr')!)
    expect(head).toContain('Bez płci w źródle · starty')
    expect(cellsOf(testid('rev-weapons').querySelector('tfoot tr')!).at(-1)).toBe('180 EUR')
  })
})

describe('ACTREV.20 — the four lists', () => {
  it('shows the fencers and the four lists; an empty list shows one line and no table', async () => {
    mockActual.mockResolvedValue(actual())
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByTestId('rev-switch')
    expect(cellsOf(testid('rev-fencers').querySelector('tbody.rr-rows tr')!)).toEqual(
      ['1', 'Nowak Anna', 'POL', 'K', 'V1', '✓', '', '', '1', '70 EUR'])
    expect(cellsOf(testid('rev-refunds').querySelector('tbody tr')!)).toEqual(
      ['KOWALSKI Jan', 'Floret', '110 EUR', '70 EUR', '40 EUR'])
    expect(cellsOf(testid('rev-no-entry').querySelector('tbody tr')!)).toEqual(['Obcy Hans', 'GER', 'Floret, Szabla'])
    expect(testid('rev-excluded').querySelector('table')).toBeNull()
    expect(testid('rev-excluded').textContent).toContain('Brak.')
    expect(screen.getByText('Do zwrotu wpisowego')).toBeTruthy()
    expect(screen.getByText('Startowali bez zgłoszenia')).toBeTruthy()
    expect(screen.getByText('Wykluczeni w źródle wyników')).toBeTruthy()
    expect(screen.getByText('Kwoty wynikają z cennika zawodów. System nie zapisuje wpłat.')).toBeTruthy()
  })
})

describe('ACTREV.21 — results not final', () => {
  it('an event that is not completed shows „Wyniki nieostateczne”', async () => {
    mockActual.mockResolvedValue(actual({ event_status: 'IN_PROGRESS' }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    expect(await screen.findByTestId('rev-not-final')).toBeTruthy()
    expect(testid('rev-not-final').textContent).toBe('Wyniki nieostateczne')
  })
  it('a completed event does not', async () => {
    mockActual.mockResolvedValue(actual())
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByTestId('rev-switch')
    expect(screen.queryByTestId('rev-not-final')).toBeNull()
  })
})

describe('ACTREV.28 — the list of the pairs scratched in Fencing Time', () => {
  it('shows each pair with „took part in the weapon”', async () => {
    mockActual.mockResolvedValue(actual())
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByTestId('rev-switch')
    expect(screen.getByText('Wycofani w Fencing Time (Scratched)')).toBeTruthy()
    const rows = testid('rev-scratched').querySelectorAll('tbody tr')
    expect(cellsOf(rows[0])).toEqual(['Kowalski Jan', 'POL', 'Floret', 'nie'])
    expect(cellsOf(rows[1])).toEqual(['Nowak Anna', 'POL', 'Szabla', 'tak'])
  })
  it('an empty list shows one line', async () => {
    mockActual.mockResolvedValue(actual({ scratched: [] }))
    render(RevenueReport, { eventCode: 'PEW5', token: KEY })
    await screen.findByTestId('rev-switch')
    expect(testid('rev-scratched').querySelector('table')).toBeNull()
    expect(testid('rev-scratched').textContent).toContain('Brak.')
  })
})
