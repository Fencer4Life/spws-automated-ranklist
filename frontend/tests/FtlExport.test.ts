// The FTL export surface — plan doc/plans/ftl-export-page-2026-09-12.html.
// Plan IDs X9.1-X9.14.
//
// WHAT THIS SCREEN IS FOR. The organizer of a Polish veterans' event runs
// Fencing Time on a laptop at the venue, usually on the morning of the
// competition, often in a hurry, sometimes without reading Polish. Everything
// here is shaped by that: the file list is generated from the same objects that
// produced the XML so the counts cannot drift, the instruction is eight numbered
// steps rather than a column of two-word labels, the two mistakes that damage an
// event (importing the pick-list as a competition, deleting the digit in a
// surname) are on the page and not only in a manual, and one button produces the
// whole bundle because a browser will not start twenty-eight downloads.

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { tick } from 'svelte'
import { render, fireEvent, waitFor } from '@testing-library/svelte'
import FtlExport from '../src/components/FtlExport.svelte'
import type { ExportEntryRow } from '../src/lib/ftlSeedExport'
import type { FtlExportEvent } from '../src/lib/types'
import { setLocale } from '../src/lib/locale.svelte'

const entry = (
  surname: string,
  first: string,
  gender: 'M' | 'F',
  cat: string,
  weapon: string,
  order: number,
): ExportEntryRow => ({
  txt_surname: surname,
  txt_first_name: first,
  enum_gender: gender,
  enum_age_category: cat,
  enum_weapon: weapon,
  int_order: order,
  int_rank: order,
})

const ROWS: ExportEntryRow[] = [
  entry('Peczek', 'Sandra', 'F', 'V0', 'EPEE', 1),
  entry('Kowalski', 'jan', 'M', 'V0', 'EPEE', 1),
  entry('NOWAK', 'PIOTR', 'M', 'V2', 'EPEE', 1),
  entry('Nowicki', 'Adam', 'M', 'V2', 'EPEE', 2),
  entry('Zielinski', 'Marek', 'M', 'V1', 'SABRE', 1),
]

const EVENTS: FtlExportEvent[] = [
  {
    id_event: 74,
    txt_code: 'PPW1-2026-2027',
    txt_name: 'I Puchar Polski Weteranów w Szermierce',
    txt_location: 'Opole',
    dt_start: '2026-09-26',
    int_registrations: 43,
  },
  {
    id_event: 85,
    txt_code: 'PEW5efs-2026-2027',
    txt_name: 'EVF Circuit – Łomianki (POL)',
    txt_location: 'Łomianki',
    dt_start: '2026-12-12',
    int_registrations: 14,
  },
]

const props = (over: Record<string, unknown> = {}) => ({
  events: EVENTS,
  selectedId: 74,
  entries: ROWS,
  rosters: {},
  loading: false,
  notFound: false,
  takenAt: '2026-09-12 20:15',
  onselect: vi.fn(),
  onrefresh: vi.fn(async () => ({ entries: ROWS, rosters: {} })),
  ...over,
})

function stubDownloads(): { clicked: string[]; restore: () => void } {
  const clicked: string[] = []
  const originalCreate = URL.createObjectURL
  const originalRevoke = URL.revokeObjectURL
  URL.createObjectURL = vi.fn(() => 'blob:stub')
  URL.revokeObjectURL = vi.fn()
  const spy = vi
    .spyOn(HTMLAnchorElement.prototype, 'click')
    .mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.download)
    })
  return {
    clicked,
    restore: () => {
      spy.mockRestore()
      URL.createObjectURL = originalCreate
      URL.revokeObjectURL = originalRevoke
    },
  }
}

describe('FtlExport', () => {
  beforeEach(() => setLocale('pl'))

  // -------------------------------------------------------------------------
  // Choosing an event
  // -------------------------------------------------------------------------

  // X9.1 — The association always has more than one event taking entries, and
  // the page must not depend on whoever sent the link having picked correctly.
  it('offers a card for every event with entries', () => {
    const { container } = render(FtlExport, { props: props() })
    const cards = [...container.querySelectorAll('[data-field="ftl-event-card"]')]
    expect(cards).toHaveLength(2)
    expect(cards[0].textContent).toContain('PPW1-2026-2027')
    expect(cards[0].textContent).toContain('43')
    expect(cards[1].textContent).toContain('Łomianki')
  })

  // X9.2 — A dropdown hid the second event behind a click; a card does not.
  it('marks the selected event and reports a change', async () => {
    const onselect = vi.fn()
    const { container } = render(FtlExport, { props: props({ onselect }) })
    const cards = [...container.querySelectorAll('[data-field="ftl-event-card"]')]
    expect(cards[0].className).toContain('on')
    await fireEvent.click(cards[1])
    expect(onselect).toHaveBeenCalledWith(85)
  })

  // X9.3 — One event is the common case for a small association; a picker with
  // a single option is furniture.
  it('hides the picker when only one event qualifies', () => {
    const { container } = render(FtlExport, { props: props({ events: [EVENTS[0]] }) })
    expect(container.querySelector('[data-field="ftl-event-card"]')).toBeNull()
  })

  // X9.4 — The city is what an organizer recognises; the code is what they quote
  // back to us when something is wrong.
  it('names the event, the city and the code in the header', () => {
    const { container } = render(FtlExport, { props: props() })
    const header = container.querySelector('[data-field="ftl-event-line"]')!
    expect(header.textContent).toContain('I Puchar Polski Weteranów w Szermierce')
    expect(header.textContent).toContain('OPOLE')
    expect(header.textContent).toContain('PPW1-2026-2027')
  })

  // -------------------------------------------------------------------------
  // The file list
  // -------------------------------------------------------------------------

  // X9.5 — Twenty-eight flat rows pushed the instruction off the screen.
  it('groups the files into one collapsed section per weapon', async () => {
    const { container } = render(FtlExport, { props: props() })
    const groups = [...container.querySelectorAll('[data-field="ftl-weapon-group"]')]
    expect(groups).toHaveLength(2) // épée and sabre; nobody entered foil
    expect(container.querySelectorAll('[data-field="ftl-filename"]')).toHaveLength(0)
    await fireEvent.click(groups[0].querySelector('[data-field="ftl-weapon-head"]')!)
    expect(container.querySelectorAll('[data-field="ftl-filename"]').length).toBeGreaterThan(0)
  })

  // X9.6 — The header has to carry enough that the set can be judged without
  // opening anything.
  it('summarises each weapon in its own header', () => {
    const { container } = render(FtlExport, { props: props() })
    const head = container.querySelector('[data-field="ftl-weapon-head"]')!
    expect(head.textContent).toContain('SZPADA')
    expect(head.textContent).toContain('4') // 1 mix-all + 3 DE
  })

  // X9.7 — The manifest IS the file list, generated from the SeedFile objects,
  // so a row cannot describe a file that was not produced.
  it('lists every generated file with its own fencer count', async () => {
    const { container } = render(FtlExport, { props: props() })
    await fireEvent.click(container.querySelector('[data-field="ftl-weapon-head"]')!)
    const names = [...container.querySelectorAll('[data-field="ftl-filename"]')].map(
      (el) => el.textContent,
    )
    expect(names).toEqual([
      'PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml',
      'PPW1-2026-2027_EPEE_DE_WOMEN_V0.xml',
      'PPW1-2026-2027_EPEE_DE_MEN_V0.xml',
      'PPW1-2026-2027_EPEE_DE_MEN_V2.xml',
    ])
    const counts = [...container.querySelectorAll('[data-field="ftl-count"]')].map((el) =>
      el.textContent?.trim(),
    )
    expect(counts).toEqual(['4', '1', '1', '2'])
  })

  // X9.8 — The one destructive mistake available here is importing the pick-list
  // as a competition, so the row says so in the row itself.
  it('marks the roster row as a pick-list, not a competition', async () => {
    const { container } = render(FtlExport, {
      props: props({
        rosters: {
          EPEE: [
            {
              txt_surname: 'Aaa',
              txt_first_name: 'Adam',
              enum_gender: 'M',
              enum_age_category: 'V2',
              int_order: 1,
              int_rank: 1,
            },
          ],
        },
      }),
    })
    await fireEvent.click(container.querySelector('[data-field="ftl-weapon-head"]')!)
    const purposes = [...container.querySelectorAll('[data-field="ftl-purpose"]')].map((el) =>
      el.textContent?.trim(),
    )
    expect(purposes[purposes.length - 1]).toContain('NIE wczytuj jako zawody')
    expect(purposes.slice(0, -1).every((p) => p?.startsWith('Wczytaj jako zawody'))).toBe(true)
  })

  // -------------------------------------------------------------------------
  // The instruction
  // -------------------------------------------------------------------------

  // X9.9 — This is the deliverable. It replaced a four-word table column.
  it('renders the eight numbered steps', () => {
    const { container } = render(FtlExport, { props: props() })
    const steps = [...container.querySelectorAll('[data-field="ftl-step"]')]
    expect(steps).toHaveLength(8)
    expect(steps[1].textContent).toContain('Import Events')
    expect(steps[4].textContent).toContain('Re-Import Competitors from XML File')
    expect(steps[5].textContent).toContain('Event Competitors')
  })

  // X9.10 — An organizer who tidies "(1)" out of a name breaks how results are
  // read back, and would be doing it to be helpful. The example is invented:
  // this page is public, and the real fencers make poor placeholders.
  it('warns not to remove the category digit, using a name that is nobody', () => {
    const { getByText, queryByText } = render(FtlExport, { props: props() })
    expect(getByText(/PRZYKŁADOWSKA \(1\) Anna/)).toBeTruthy()
    expect(queryByText(/KAMIŃSKA/)).toBeNull()
  })

  // -------------------------------------------------------------------------
  // Downloading
  // -------------------------------------------------------------------------

  // X9.11 — The defect this replaced: files were built on page load, so a page
  // opened at 08:00 handed over the 08:00 entry list at 10:00 with no sign.
  it('re-reads the entry list before building the bundle', async () => {
    const onrefresh = vi.fn(async () => ({ entries: ROWS, rosters: {} }))
    const dl = stubDownloads()
    const { getByText } = render(FtlExport, { props: props({ onrefresh }) })
    await fireEvent.click(getByText('Pobierz wszystko (.zip)'))
    await waitFor(() => expect(dl.clicked).toEqual(['PPW1-2026-2027_FTL.zip']))
    expect(onrefresh).toHaveBeenCalledTimes(1)
    dl.restore()
  })

  // X9.12 — And for "re-download just the épée pools" on the morning.
  it('re-reads before a single-file download too', async () => {
    const onrefresh = vi.fn(async () => ({ entries: ROWS, rosters: {} }))
    const dl = stubDownloads()
    const { container } = render(FtlExport, { props: props({ onrefresh }) })
    await fireEvent.click(container.querySelector('[data-field="ftl-weapon-head"]')!)
    await fireEvent.click(container.querySelector('[data-field="ftl-download-one"]') as HTMLElement)
    await waitFor(() =>
      expect(dl.clicked).toEqual(['PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml']),
    )
    expect(onrefresh).toHaveBeenCalledTimes(1)
    dl.restore()
  })

  // -------------------------------------------------------------------------
  // States and language
  // -------------------------------------------------------------------------

  // X9.13 — An organizer who does not read Polish is not an edge case on the
  // EVF circuit. Polish stays the default.
  it('switches language from the flags, Polish first', async () => {
    const { container, getByText } = render(FtlExport, { props: props() })
    expect(getByText(/Pliki XML do pobrania/)).toBeTruthy()
    await fireEvent.click(container.querySelector('[data-field="ftl-lang-en"]')!)
    expect(getByText(/XML files to download/)).toBeTruthy()
    await fireEvent.click(container.querySelector('[data-field="ftl-lang-pl"]')!)
    expect(getByText(/Pliki XML do pobrania/)).toBeTruthy()
  })

  // X9.14 — Empty, loading and missing are all normal and none is an error.
  it('has an honest state for empty, loading and unknown', () => {
    const empty = render(FtlExport, { props: props({ entries: [] }) })
    expect(empty.getByText(/nikt się jeszcze nie zapisał/)).toBeTruthy()
    expect(empty.container.querySelector('[data-field="ftl-download-all"]')).toBeNull()

    const loading = render(FtlExport, { props: props({ loading: true, entries: [] }) })
    expect(loading.getByText('Wczytywanie listy startowej…')).toBeTruthy()

    const gone = render(FtlExport, { props: props({ notFound: true, entries: [], events: [] }) })
    expect(gone.getByText('Nie znaleziono takich zawodów.')).toBeTruthy()
  })

  // X9.15 — A missing or revoked token looks exactly like "no events", because
  // the refusal happens in Postgres and returns no rows. The line therefore has
  // to be true in both cases: "nobody has entered yet" would be an active
  // falsehood for someone holding a stale link.
  it('says something true and uninformative when there are no events at all', () => {
    const { container, getByText } = render(
      FtlExport,
      { props: props({ events: [], entries: [], selectedId: null }) },
    )
    expect(container.querySelector('[data-field="ftl-no-events"]')).not.toBeNull()
    expect(getByText(/sprawdź, czy masz aktualny link/)).toBeTruthy()
  })

  // X9.21-X9.23 — The SPWS mark. The WordPress page hides the theme's header,
  // navigation and footer (ADR-090 §7), so this is the ONLY route back to
  // weteraniszermierki.pl from the download page — required, not decorative,
  // exactly as on the calendar embed. CalendarEmbed.test.ts guards the same
  // thing for <spws-calendar>; the two assertions are deliberately parallel.
  it('X9.21 links the SPWS mark to the association site', () => {
    const { container } = render(FtlExport, { props: props() })
    const home = container.querySelector('.ftl-top a.embed-home') as HTMLAnchorElement
    expect(home).not.toBeNull()
    expect(home.getAttribute('href')).toBe('https://weteraniszermierki.pl')
    expect(home.querySelector('img.embed-logo')).not.toBeNull()
  })

  it('X9.22 labels the mark in the active language', () => {
    const { container } = render(FtlExport, { props: props() })
    const home = container.querySelector('.ftl-top a.embed-home') as HTMLAnchorElement
    expect(home.getAttribute('aria-label')).toBe('Przejdź do strony SPWS')
  })

  it('X9.23 keeps the language toggle on the row beside the mark', () => {
    // The mark is inserted as the row's first child; the toggle must not be
    // displaced by it, or an organizer who does not read Polish loses the flags.
    const { container } = render(FtlExport, { props: props() })
    const top = container.querySelector('.ftl-top')!
    expect(top.querySelector('a.embed-home')).not.toBeNull()
    expect(top.querySelector('[data-field="ftl-lang-pl"]')).not.toBeNull()
    expect(top.querySelector('[data-field="ftl-lang-en"]')).not.toBeNull()
  })

  // X9.24 — The title is long ("Pliki XML do pobrania w formacie
  // FencingTimeLive", roughly three times the calendar's "Znajdź zawody"), so
  // it cannot share a 375px row with the mark and the controls. It gets its own
  // line beneath them instead of being shrunk or clipped.
  it('X9.24 puts the mark and the controls on one row and the title beneath', () => {
    const { container } = render(FtlExport, { props: props() })
    const row = container.querySelector('.ftl-top .ftl-top-row')!
    expect(row).not.toBeNull()
    expect(row.querySelector('a.embed-home')).not.toBeNull()
    expect(row.querySelector('[data-field="ftl-lang-pl"]')).not.toBeNull()
    expect(row.querySelector('[data-field="ftl-close"]')).not.toBeNull()
    // The heading is a sibling of that row, not inside it.
    expect(row.querySelector('h2')).toBeNull()
    expect(container.querySelector('.ftl-top > h2')).not.toBeNull()
  })

  // X9.25 — A way out of the page. The corner × is what people reach for, and
  // its absence reads as a missing control rather than a considered omission
  // (the same reasoning RegistrationForm records for its own ×). There is no
  // parent to dismiss to here, so it leaves for the association's site.
  it('X9.25 offers a close control that leaves for the association site', () => {
    const { container } = render(FtlExport, { props: props() })
    const close = container.querySelector('[data-field="ftl-close"]') as HTMLAnchorElement
    expect(close).not.toBeNull()
    expect(close.getAttribute('href')).toBe('https://weteraniszermierki.pl')
    expect(close.getAttribute('aria-label')).toBe('Zamknij')
  })

  it('X9.26 labels the close control in English once the language is switched', async () => {
    const { container } = render(FtlExport, { props: props() })
    setLocale('en')
    await tick()
    const close = container.querySelector('[data-field="ftl-close"]')!
    expect(close.getAttribute('aria-label')).toBe('Close')
  })
})

// FR-174 — an event EVF organises is seeded by the EVF ranking; the page names
// it and the day it was read. Any other event's page is unchanged.
describe('FtlExport — the ranking an EVF event is seeded by (EVFSEED.23–24)', () => {
  beforeEach(() => setLocale('pl'))

  const evfRows = (read: string | null): ExportEntryRow[] =>
    ROWS.map((r) => ({ ...r, txt_ranking: 'EVF', ts_ranking_read: read }))
  const line = (c: HTMLElement) => c.querySelector('[data-field="ftl-seed-source"]')

  it('EVFSEED.23 names the EVF ranking and the day it was read, in Polish and English', async () => {
    const { container } = render(FtlExport, {
      props: props({ selectedId: 85, entries: evfRows('2026-12-06T05:42:10Z') }),
    })
    expect(line(container)?.textContent?.trim()).toBe('Rozstawienie według rankingu EVF, stan na 6 grudnia 2026.')
    setLocale('en')
    await tick()
    expect(line(container)?.textContent?.trim()).toBe('Seeded by the EVF ranking as of 6 December 2026.')
  })

  it('EVFSEED.23 says when the EVF ranking has not been read yet', () => {
    const { container } = render(FtlExport, { props: props({ selectedId: 85, entries: evfRows(null) }) })
    expect(line(container)?.textContent?.trim()).toBe(
      'Rozstawienie według rankingu EVF: ranking nie został jeszcze wczytany.',
    )
  })

  it('EVFSEED.24 an event of ours shows no such line', () => {
    const ours = ROWS.map((r) => ({ ...r, txt_ranking: 'SPWS' as const, ts_ranking_read: null }))
    const { container } = render(FtlExport, { props: props({ entries: ours }) })
    expect(line(container)).toBeNull()
  })

  it('EVFSEED.24 rows from the earlier function (no ranking named) show no such line', () => {
    const { container } = render(FtlExport, { props: props() })
    expect(line(container)).toBeNull()
  })
})

// FR-177 — the root's Championnat of an EVF event's files is the event's name
// (plan doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html rev 2, W2).
// The page decides it from the rows of the fresh read, as it does the files.
describe('FtlExport — Championnat from the event name (EVFFILE.10)', () => {
  beforeEach(() => setLocale('pl'))

  const evfRows = ROWS.map((r) => ({ ...r, txt_ranking: 'EVF' as const, ts_ranking_read: null }))
  const ourRows = ROWS.map((r) => ({ ...r, txt_ranking: 'SPWS' as const, ts_ranking_read: null }))

  // Catches the Blob that downloadText hands to URL.createObjectURL.
  async function downloadedXml(over: Record<string, unknown>): Promise<string> {
    const blobs: Blob[] = []
    const originalCreate = URL.createObjectURL
    const originalRevoke = URL.revokeObjectURL
    URL.createObjectURL = vi.fn((b: Blob) => {
      blobs.push(b)
      return 'blob:stub'
    })
    URL.revokeObjectURL = vi.fn()
    const spy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    try {
      const { container } = render(FtlExport, { props: props(over) })
      await fireEvent.click(container.querySelector('[data-field="ftl-weapon-head"]')!)
      await fireEvent.click(container.querySelector('[data-field="ftl-download-one"]') as HTMLElement)
      await waitFor(() => expect(blobs).toHaveLength(1))
      return await new Promise<string>((resolve) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result))
        reader.readAsText(blobs[0])
      })
    } finally {
      spy.mockRestore()
      URL.createObjectURL = originalCreate
      URL.revokeObjectURL = originalRevoke
    }
  }

  it('EVFFILE.10 an EVF event: the file carries the event name as Championnat', async () => {
    const xml = await downloadedXml({
      selectedId: 85,
      entries: evfRows,
      onrefresh: vi.fn(async () => ({ entries: evfRows, rosters: {} })),
    })
    expect(xml).toContain('<BaseCompetitionIndividuelle Championnat="EVF Circuit – Łomianki (POL)" ID=')
  })

  it('EVFFILE.10 an event of ours: the file carries SPWS', async () => {
    const xml = await downloadedXml({
      entries: ourRows,
      onrefresh: vi.fn(async () => ({ entries: ourRows, rosters: {} })),
    })
    expect(xml).toContain('<BaseCompetitionIndividuelle Championnat="SPWS" ID=')
  })

  it('EVFFILE.10 an EVF event with no name: the file carries SPWS', async () => {
    const nameless = EVENTS.map((e) => (e.id_event === 85 ? { ...e, txt_name: '' } : e))
    const xml = await downloadedXml({
      events: nameless,
      selectedId: 85,
      entries: evfRows,
      onrefresh: vi.fn(async () => ({ entries: evfRows, rosters: {} })),
    })
    expect(xml).toContain('<BaseCompetitionIndividuelle Championnat="SPWS" ID=')
  })
})

// FR-177 — the block for an EVF event, below the line of the EVF ranking
// (plan doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html rev 2, W1).
// The ZIP of the page carries the same block (exportArchive.test.ts).
describe('FtlExport — the block for an EVF event (EVFFILE.05–06)', () => {
  beforeEach(() => setLocale('pl'))

  const READ = '2026-12-06T05:42:10Z'
  const evfRows = ROWS.map((r) => ({ ...r, txt_ranking: 'EVF' as const, ts_ranking_read: READ }))
  const ourRows = ROWS.map((r) => ({ ...r, txt_ranking: 'SPWS' as const, ts_ranking_read: null }))
  const block = (c: HTMLElement) => c.querySelector('[data-field="ftl-evf-block"]')
  const flat = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim()

  // Catches the ZIP that the page builds. The ZIP is stored, not deflated, so
  // its text files are in the bytes as they are.
  async function zipText(over: Record<string, unknown>): Promise<string> {
    const blobs: Blob[] = []
    const originalCreate = URL.createObjectURL
    const originalRevoke = URL.revokeObjectURL
    URL.createObjectURL = vi.fn((b: Blob) => {
      blobs.push(b)
      return 'blob:stub'
    })
    URL.revokeObjectURL = vi.fn()
    const spy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    try {
      const { container } = render(FtlExport, { props: props(over) })
      await fireEvent.click(container.querySelector('[data-field="ftl-download-all"]')!)
      await waitFor(() => expect(blobs).toHaveLength(1))
      return await new Promise<string>((resolve) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result))
        reader.readAsText(blobs[0])
      })
    } finally {
      spy.mockRestore()
      URL.createObjectURL = originalCreate
      URL.revokeObjectURL = originalRevoke
    }
  }

  it('EVFFILE.05 an EVF event: the block follows the line of the EVF ranking, in each language', async () => {
    const { container } = render(FtlExport, { props: props({ selectedId: 85, entries: evfRows }) })
    const source = container.querySelector('[data-field="ftl-seed-source"]')!
    expect(source.nextElementSibling).toBe(block(container))
    expect(flat(block(container)?.querySelector('h3')?.textContent)).toBe('To są zawody EVF')
    const pl = flat(block(container)?.textContent)
    // FR-181 (step C, signed 1 Dec 2026): an EVF event has no POOLS-MIXED file,
    // so the block has a new text. Changed on purpose.
    expect(pl).toContain('Jeśli dwie kategorie walczą razem, połącz ich pliki, tak jak w kroku 3.')
    expect(pl).not.toContain('POOLS-MIXED')
    expect(pl).toContain('Numery rozstawienia pochodzą z rankingu EVF, stan na 6 grudnia 2026.')
    expect(pl).toContain('Rozegraj ich start zgodnie z komunikatem zawodów.')
    expect(pl).not.toContain('Sprawdź ją, zanim zaznaczysz')

    setLocale('en')
    await tick()
    expect(flat(block(container)?.querySelector('h3')?.textContent)).toBe('This is an EVF event')
    const en = flat(block(container)?.textContent)
    expect(en).toContain('If two categories fence together, combine their files, as step 3 says.')
    expect(en).not.toContain('POOLS-MIXED')
    expect(en).toContain('The seed numbers come from the EVF ranking as of 6 December 2026.')
    expect(en).toContain('Fence them as the invitation of the event says.')
  })

  it('EVFFILE.05 an EVF event: the ZIP carries the block, with the date of the fresh read', async () => {
    const zip = flat(
      await zipText({
        selectedId: 85,
        entries: evfRows,
        onrefresh: vi.fn(async () => ({ entries: evfRows, rosters: {} })),
      }),
    )
    expect(zip).toContain('TO SĄ ZAWODY EVF')
    expect(zip).toContain('stan na 6 grudnia 2026.')
    expect(zip).toContain('THIS IS AN EVF EVENT')
    expect(zip).toContain('as of 6 December 2026.')
  })

  it('EVFFILE.06 an event of ours, or rows with no ranking named, show no block', async () => {
    expect(block(render(FtlExport, { props: props({ entries: ourRows }) }).container)).toBeNull()
    expect(block(render(FtlExport, { props: props() }).container)).toBeNull()
    const zip = await zipText({
      entries: ourRows,
      onrefresh: vi.fn(async () => ({ entries: ourRows, rosters: {} })),
    })
    expect(zip).not.toContain('ZAWODY EVF')
    expect(zip).not.toContain('EVF EVENT')
  })
})

// FR-181 — a POOLS-MIXED file exists only at a PPW or an MPW event (plan
// doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html rev 8, step C,
// signed 1 Dec 2026). The page follows the builder: no row, no summary part and
// no step that names a file the set does not hold. The event below is invented.
describe('FtlExport — POOLS-MIXED only for PPW and MPW events (MIXORG.06)', () => {
  beforeEach(() => setLocale('pl'))

  const PPS: FtlExportEvent = {
    id_event: 90,
    txt_code: 'PPS2e-2026-2027',
    txt_name: 'Puchar Polski (test)',
    txt_location: 'Warszawa',
    dt_start: '2026-12-20',
    int_registrations: 5,
  }
  const events = [...EVENTS, PPS]
  const evfRows = ROWS.map((r) => ({ ...r, txt_ranking: 'EVF' as const, ts_ranking_read: null }))
  const ourRows = ROWS.map((r) => ({ ...r, txt_ranking: 'SPWS' as const, ts_ranking_read: null }))
  const flat = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim()

  async function page(over: Record<string, unknown>): Promise<HTMLElement> {
    const { container } = render(FtlExport, { props: props({ events, ...over }) })
    for (const head of container.querySelectorAll('[data-field="ftl-weapon-head"]')) {
      await fireEvent.click(head)
    }
    return container
  }
  const names = (c: HTMLElement) =>
    [...c.querySelectorAll('[data-field="ftl-filename"]')].map((el) => el.textContent ?? '')
  const heads = (c: HTMLElement) =>
    [...c.querySelectorAll('[data-field="ftl-weapon-head"]')].map((el) => flat(el.textContent))
  const step2 = (c: HTMLElement) => flat(c.querySelectorAll('[data-field="ftl-step"]')[1]?.textContent)

  it('MIXORG.06 an EVF event and a PZSz event: no POOLS-MIXED row, and no text names one', async () => {
    for (const over of [
      { selectedId: 85, entries: evfRows },
      { selectedId: 90, entries: ourRows },
    ]) {
      setLocale('pl')
      const c = await page(over)
      expect(names(c).length).toBeGreaterThan(0)
      expect(names(c).some((n) => n.includes('POOLS-MIXED'))).toBe(false)
      expect(heads(c).some((h) => h.includes('eliminacje mix'))).toBe(false)
      expect(step2(c)).toContain('Każdy plik DE to osobne zawody z własnymi grupami i własną eliminacją.')
      expect(flat(c.textContent)).not.toContain('POOLS-MIXED')

      setLocale('en')
      await tick()
      expect(heads(c).some((h) => h.includes('mixed pools'))).toBe(false)
      expect(step2(c)).toContain('Each DE file is one competition with its own pools and its own elimination.')
      expect(flat(c.textContent)).not.toContain('POOLS-MIXED')
    }
  })

  // I187 (picture sheet S2 A, 1 Dec 2026): the summary line counts the DE tables
  // with the plural of each language. Épée has 3 tables (F V0, M V0, M V2), sabre
  // 1 (M V1) and foil 5 (M V0 to M V4). The foil fencers are invented.
  const foil = ['V0', 'V1', 'V2', 'V3', 'V4'].map((c, i) =>
    entry(['Alfa', 'Beta', 'Gamma', 'Delta', 'Epsilon'][i], 'Jan', 'M', c, 'FOIL', 1),
  )
  const head = (c: HTMLElement, weapon: string) => heads(c).find((h) => h.includes(weapon)) ?? ''

  it('FTLSUM.02 a PPW event: 1 tabela, 3 tabele, 5 tabel; 1 DE table, 3 and 5 DE tables', async () => {
    const c = await page({ selectedId: 74, entries: [...ourRows, ...foil] })
    expect(head(c, 'SZPADA')).toContain('eliminacje mix + 3 tabele DE + baza zawodników (0)')
    expect(head(c, 'SZABLA')).toContain('eliminacje mix + 1 tabela DE + baza zawodników (0)')
    expect(head(c, 'FLORET')).toContain('eliminacje mix + 5 tabel DE + baza zawodników (0)')

    setLocale('en')
    await tick()
    expect(head(c, 'EPEE')).toContain('mixed pools + 3 DE tables + fencer database (0)')
    expect(head(c, 'SABRE')).toContain('mixed pools + 1 DE table + fencer database (0)')
    expect(head(c, 'FOIL')).toContain('mixed pools + 5 DE tables + fencer database (0)')
  })

  it('FTLSUM.03 an EVF event and a PZSz event: the same plurals, with no mixed pools', async () => {
    for (const selectedId of [85, 90]) {
      setLocale('pl')
      const c = await page({ selectedId, entries: [...ourRows, ...foil] })
      expect(head(c, 'SZPADA')).toContain('3 tabele DE + baza zawodników (0)')
      expect(head(c, 'SZABLA')).toContain('1 tabela DE + baza zawodników (0)')
      expect(head(c, 'FLORET')).toContain('5 tabel DE + baza zawodników (0)')
      expect(head(c, 'SZABLA')).not.toContain('eliminacje mix')

      setLocale('en')
      await tick()
      expect(head(c, 'EPEE')).toContain('3 DE tables + fencer database (0)')
      expect(head(c, 'SABRE')).toContain('1 DE table + fencer database (0)')
      expect(head(c, 'FOIL')).toContain('5 DE tables + fencer database (0)')
      expect(head(c, 'SABRE')).not.toContain('mixed pools')
    }
  })

  it('MIXORG.06 a PPW event keeps the row, the summary line and step 2 of today', async () => {
    const c = await page({ selectedId: 74, entries: ourRows })
    expect(names(c)[0]).toBe('PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml')
    expect(heads(c)[0]).toContain('eliminacje mix')
    expect(step2(c)).toContain('Zacznij od plików POOLS-MIXED')

    setLocale('en')
    await tick()
    expect(heads(c)[0]).toContain('mixed pools')
    expect(step2(c)).toContain('Start with the POOLS-MIXED files')
  })
})
