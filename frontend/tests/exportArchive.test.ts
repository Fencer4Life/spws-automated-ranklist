// The archive the organizer actually carries to the venue.
// Plan IDs X8.30-X8.35.
//
// WHY THE INSTRUCTIONS GO INSIDE THE ZIP. The page is read once, at a desk, days
// before the event. The archive is opened at the venue, on a laptop, often with
// no usable wifi — which is exactly when "what was step 5 again?" gets asked.
// Both languages always travel, whatever the page was set to, because the person
// who downloads the files is frequently not the person who runs the software.

import { describe, it, expect } from 'vitest'
import { createHash } from 'node:crypto'
import { buildArchiveEntries } from '../src/lib/exportArchive'
import { buildEventSeedFiles, type ExportEntryRow } from '../src/lib/ftlSeedExport'

const rows: ExportEntryRow[] = [
  {
    txt_surname: 'Kowalski',
    txt_first_name: 'Jan',
    enum_gender: 'M',
    enum_age_category: 'V2',
    enum_weapon: 'EPEE',
    int_order: 1,
    int_rank: 1,
  },
]
const files = buildEventSeedFiles(rows, 'PPW1-2026-2027')
const meta = {
  eventCode: 'PPW1-2026-2027',
  eventName: 'I Puchar Polski Weteranów w Szermierce',
  eventLocation: 'Opole',
  takenAt: '2026-09-12 20:15',
}

describe('buildArchiveEntries', () => {
  it('X8.30 carries every generated XML file', () => {
    const names = buildArchiveEntries(files, meta).map((e) => e.name)
    for (const f of files) expect(names).toContain(f.filename)
  })

  it('X8.31 adds one instruction file per language, whatever the page is set to', () => {
    const names = buildArchiveEntries(files, meta).map((e) => e.name)
    expect(names).toContain('INSTRUKCJA.txt')
    expect(names).toContain('INSTRUCTIONS.txt')
  })

  it('X8.32 writes each instruction file in its own language', () => {
    const entries = buildArchiveEntries(files, meta)
    const pl = entries.find((e) => e.name === 'INSTRUKCJA.txt')!.text
    const en = entries.find((e) => e.name === 'INSTRUCTIONS.txt')!.text
    // Section headings are upper-cased: a plain-text file opened in Notepad has
    // no other way to show a heading.
    expect(pl).toContain('INSTRUKCJA KROK PO KROKU')
    expect(pl).toContain('Nie usuwaj cyfry z nazwiska')
    expect(en).toContain('STEP BY STEP')
    expect(en).toContain('Do not remove the digit from the surname')
    // and neither leaks into the other
    expect(pl).not.toContain('Step by step')
    expect(en).not.toContain('Nie usuwaj')
  })

  it('X8.33 names the event and the moment the list was taken', () => {
    const pl = buildArchiveEntries(files, meta).find((e) => e.name === 'INSTRUKCJA.txt')!.text
    expect(pl).toContain('I Puchar Polski Weteranów w Szermierce')
    expect(pl).toContain('OPOLE')
    expect(pl).toContain('PPW1-2026-2027')
    // The entry list moves until the deadline; a file with no timestamp cannot
    // be told apart from the one downloaded a week earlier.
    expect(pl).toContain('2026-09-12 20:15')
  })

  it('X8.34 lists every file with its count and what to do with it', () => {
    const pl = buildArchiveEntries(files, meta).find((e) => e.name === 'INSTRUKCJA.txt')!.text
    for (const f of files) {
      expect(pl).toContain(f.filename)
      expect(pl).toContain(f.title)
    }
    expect(pl).toContain('Wczytaj jako zawody')
  })

  it('X8.35 uses the invented example name, never a real fencer', () => {
    // This text is published. KAMIŃSKA Gabriela is a real person entered for a
    // live event, and Kowalski / Kowalska / Nowak are all real members too.
    const entries = buildArchiveEntries(files, meta)
    for (const e of entries.filter((x) => x.name.endsWith('.txt'))) {
      expect(e.text).toContain('PRZYKŁADOWSKA (1) Anna')
      expect(e.text).not.toContain('KAMIŃSKA')
    }
  })
})

// ---------------------------------------------------------------------------
// FR-177 — the block for an EVF event (plan
// doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html rev 2, W1, texts of
// section 05). Release 1 leaves out the two pick-list sentences of the V0 part.
// ---------------------------------------------------------------------------
describe('FR-177 the block for an EVF event (EVFFILE.01–04)', () => {
  // The texts of today, captured from main 5eb26084 on 2026-11-30 before this
  // change (SHA-256 of the UTF-8 bytes, and the length in UTF-16 units).
  const GOLDEN = {
    'INSTRUKCJA.txt': ['9c564fae4c53ab08e4c63e1840c7f6e37b4ab691be7b049ab480a50a059da895', 3576],
    'INSTRUCTIONS.txt': ['0d494e746886cd0cab27cacd762678ce9de99d857ffed69a6ebf4025f4bccd87', 3611],
  } as const

  const evf = (read: string | null) => ({ ...meta, seedRanking: 'EVF' as const, rankingRead: read })
  const text = (name: string, m: Parameters<typeof buildArchiveEntries>[1]) =>
    buildArchiveEntries(files, m).find((e) => e.name === name)!.text
  // The file wraps at 78 columns, so a paragraph is compared with its spaces folded.
  const flat = (s: string) => s.replace(/\s+/g, ' ')

  const PL_FORMATS =
    'Jeśli najpierw rozgrywasz wspólne grupy, a potem osobną tabelę eliminacji dla każdej płci i kategorii, zaimportuj pliki POOLS-MIXED, a potem pliki DE, tak jak w kroku 2. Jeśli rozgrywasz osobne pełne zawody (grupy i eliminacje) dla każdej płci i kategorii, zaimportuj tylko pliki DE. Plików POOLS-MIXED wtedy nie importuj.'
  const PL_V0 =
    'V0 to zawodnicy poniżej 40 lat. EVF nie prowadzi rankingu V0, więc ci zawodnicy nie mają miejsca. Rozegraj ich start zgodnie z komunikatem zawodów.'
  const EN_FORMATS =
    'If you fence mixed pools first and then one elimination table for each gender and category, import the POOLS-MIXED files and then the DE files, as step 2 says. If you fence one full competition (pools and elimination) for each gender and category, import only the DE files. Do not import the POOLS-MIXED files then.'
  const EN_V0 =
    'V0 means under 40. EVF has no ranking for V0, so these fencers have no place. Fence them as the invitation of the event says.'

  it('EVFFILE.01 an EVF event: INSTRUKCJA.txt holds the Polish block with the date of the read', () => {
    const pl = text('INSTRUKCJA.txt', evf('2026-12-06T05:42:10Z'))
    const head = pl.indexOf('TO SĄ ZAWODY EVF')
    // After the intro, before the file list.
    expect(head).toBeGreaterThan(pl.indexOf('Pliki tworzą się'))
    expect(head).toBeLessThan(pl.indexOf('PLIKÓW:'))
    expect(flat(pl)).toContain(PL_FORMATS)
    expect(flat(pl)).toContain(
      'Numery rozstawienia pochodzą z rankingu EVF, stan na 6 grudnia 2026. Zawodnik, którego nie ma na liście EVF w danej broni, płci i kategorii, nie ma miejsca i otrzymuje numer po zawodnikach sklasyfikowanych.',
    )
    expect(flat(pl)).toContain(PL_V0)
    // Release 2 adds the pick-list sentences; release 1 does not have them.
    expect(pl).not.toContain('Sprawdź ją, zanim zaznaczysz')
    // The day of the read is the day in Warsaw.
    expect(flat(text('INSTRUKCJA.txt', evf('2026-11-22T23:30:00Z')))).toContain(
      'stan na 23 listopada 2026.',
    )
  })

  it('EVFFILE.02 an EVF event: INSTRUCTIONS.txt holds the English block with the date of the read', () => {
    const en = text('INSTRUCTIONS.txt', evf('2026-12-06T05:42:10Z'))
    const head = en.indexOf('THIS IS AN EVF EVENT')
    expect(head).toBeGreaterThan(en.indexOf('The files are built'))
    expect(head).toBeLessThan(en.indexOf('FILES:'))
    expect(flat(en)).toContain(EN_FORMATS)
    expect(flat(en)).toContain(
      'The seed numbers come from the EVF ranking as of 6 December 2026. A fencer who is not on the EVF list of the weapon, gender and category has no place and gets a seed number after the ranked fencers.',
    )
    expect(flat(en)).toContain(EN_V0)
    expect(en).not.toContain('Check it before you tick')
    expect(en).not.toContain('ZAWODY EVF')
  })

  it('EVFFILE.03 an event of ours: both files are the files of main, byte for byte', () => {
    const ours = { ...meta, seedRanking: 'SPWS' as const, rankingRead: '2026-12-06T05:42:10Z' }
    for (const m of [meta, ours, { ...meta, seedRanking: null, rankingRead: null }]) {
      for (const [name, [sha, length]] of Object.entries(GOLDEN)) {
        const t = text(name, m)
        expect(t.length).toBe(length)
        expect(createHash('sha256').update(t, 'utf8').digest('hex')).toBe(sha)
      }
    }
  })

  it('EVFFILE.04 an EVF event with no read: the block says so and gives no date', () => {
    const pl = flat(text('INSTRUKCJA.txt', evf(null)))
    const en = flat(text('INSTRUCTIONS.txt', evf(null)))
    expect(pl).toContain('TO SĄ ZAWODY EVF')
    expect(pl).toContain('Rozstawienie według rankingu EVF: ranking nie został jeszcze wczytany.')
    expect(pl).not.toContain('stan na')
    expect(pl).toContain(PL_FORMATS)
    expect(pl).toContain(PL_V0)
    expect(en).toContain('THIS IS AN EVF EVENT')
    expect(en).toContain('Seeded by the EVF ranking: the ranking has not been read yet.')
    expect(en).not.toContain('as of')
  })
})
