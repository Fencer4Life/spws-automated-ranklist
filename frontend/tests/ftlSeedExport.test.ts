// FTL seed export — the browser-side twin of python/pipeline/ftl_seed_export.py
// (plan doc/plans/ftl-xml-export-2026-09-12.html, build step 8).
//
// WHY A TWIN AND NOT A SHARED IMPLEMENTATION. The organizer downloads these
// files from a public WordPress page, which is a static host with no server of
// ours behind it — nothing can run the Python. The two implementations are
// therefore deliberate duplicates, and this file exists to keep them honest:
// every assertion here is the same assertion, on the same input, as one in
// python/tests/test_ftl_seed_export.py or test_ftl_seed_orchestration.py. If
// they ever disagree, a seed file generated in the browser stops round-tripping
// through the scraper that reads the results back.
//
// Plan IDs X8.1-X8.16.

import { describe, it, expect } from 'vitest'
import {
  buildEventSeedFiles,
  buildFieXml,
  deTitle,
  eventHasPoolsMixed,
  exportFilename,
  exportManifest,
  formatNomWithMarker,
  interleaveMixall,
  mixallTireurs,
  mixallTitle,
  polishSortKey,
  rosterTitle,
  toCanonicalName,
  type ExportEntryRow,
  type RosterRow,
  type SeedEntry,
} from '../src/lib/ftlSeedExport'

const row = (
  surname: string,
  first: string,
  gender: 'M' | 'F',
  cat: string,
  weapon: string,
  order: number,
  // The true rank defaults to the entry order, which is what these fixtures
  // meant before the two were separated (2026-09-24).
  rank: number | null = order,
): ExportEntryRow => ({
  txt_surname: surname,
  txt_first_name: first,
  enum_gender: gender,
  enum_age_category: cat,
  enum_weapon: weapon,
  int_order: order,
  int_rank: rank,
})

// ---------------------------------------------------------------------------
// Canonical name casing (ADR-080 §1)
// ---------------------------------------------------------------------------
describe('toCanonicalName', () => {
  it('X8.1 uppercases the surname and title-cases the given name', () => {
    expect(toCanonicalName('Kowalski', 'jan')).toEqual(['KOWALSKI', 'Jan'])
  })

  it('X8.2 fixes a legacy all-caps given name', () => {
    // The entry list holds "STAŃCZYK MARCIN" and "LEAHEY john" today; both are
    // fixed here rather than in the database.
    expect(toCanonicalName('SPŁAWA-NEYMAN', 'MACIEJ')).toEqual(['SPŁAWA-NEYMAN', 'Maciej'])
  })

  it('X8.3 title-cases each segment of a hyphenated given name', () => {
    // Python's str.title() treats any non-letter as a word boundary, and the
    // twin has to agree on that or the two exporters disagree on a real name.
    expect(toCanonicalName('nowak', 'anna-maria')).toEqual(['NOWAK', 'Anna-Maria'])
  })

  it('X8.4 treats an apostrophe as a boundary too, as str.title() does', () => {
    expect(toCanonicalName("o'neill", "d'arcy")).toEqual(["O'NEILL", "D'Arcy"])
  })

  // RFNAME.27 (FR-167, D4 A): the organizer's files carry the surname without
  // its title, so the organizer's software sorts and matches by the surname.
  // The Python twin pins the same cases (test_ftl_seed_export.py).
  it('RFNAME.27 leaves a title out of the surname', () => {
    expect(toCanonicalName('Dr. VERESS', 'Ilona Katalin')).toEqual(['VERESS', 'Ilona Katalin'])
    expect(toCanonicalName('Prof. Dr. KOVÁCS', 'Péter')).toEqual(['KOVÁCS', 'Péter'])
    expect(toCanonicalName('DRAGAN', 'Ingrid')).toEqual(['DRAGAN', 'Ingrid'])
  })

  it('X8.5 trims whitespace', () => {
    expect(toCanonicalName('  Kowalski  ', '  Jan  ')).toEqual(['KOWALSKI', 'Jan'])
  })
})

// ---------------------------------------------------------------------------
// The (N) marker (ADR-080 §1 as amended 2026-09-12)
// ---------------------------------------------------------------------------
describe('formatNomWithMarker', () => {
  it('X8.6 puts the digit after the surname, not after the given name', () => {
    // Fencing Time renders "Nom Prenom", so this reads back as
    // "KOWALSKI (2) Jan" — the form the scraper's split_name_marker matches.
    expect(formatNomWithMarker('KOWALSKI', '2')).toBe('KOWALSKI (2)')
  })

  it('X8.7 treats V0 as a real category rather than an absent marker', () => {
    expect(formatNomWithMarker('PĘCZEK', '0')).toBe('PĘCZEK (0)')
  })
})

// ---------------------------------------------------------------------------
// The interleave (ADR-080 §2) — the same worked example as the Python test
// ---------------------------------------------------------------------------
describe('interleaveMixall', () => {
  it('X8.8 lays down every true rank 1, then every true rank 2, skipping empties', () => {
    const sub = {
      FV0: [
        { idx: 1, surname: 'PECZEK', firstName: 'Sandra', rank: 1 },
        { idx: 10, surname: 'SZMAJDZINSKA', firstName: 'Katarzyna', rank: 2 },
      ],
      FV1: [{ idx: 2, surname: 'KAMINSKA', firstName: 'Gabriela', rank: 1 }],
      FV2: [{ idx: 3, surname: 'WASILCZUK', firstName: 'Beata', rank: 1 }],
      FV3: [],
      FV4: [{ idx: 4, surname: 'BORKOWSKA', firstName: 'Halina', rank: 1 }],
      MV0: [{ idx: 5, surname: 'SPLAWA-NEYMAN', firstName: 'Maciej', rank: 1 }],
      MV1: [{ idx: 6, surname: 'SEKOWSKI', firstName: 'Maciej', rank: 1 }],
      MV2: [{ idx: 7, surname: 'JENDRYS', firstName: 'Marek', rank: 1 }],
      MV3: [{ idx: 8, surname: 'KRZEMINSKI', firstName: 'Mariusz', rank: 1 }],
      MV4: [{ idx: 9, surname: 'SZCZESNY', firstName: 'Jacek', rank: 1 }],
    }
    const order = interleaveMixall(sub)
    expect(order.map(([e]: [SeedEntry, string]) => e.idx)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    expect(order[3][1]).toBe('FV4') // FV3 skipped, so FV4 is fourth and not fifth
    expect(order[order.length - 1][1]).toBe('FV0') // the rank-2 entry keeps its key
  })

  it('X8.8b tiers on the true rank, so a 4th place is not seeded as a winner', () => {
    // PPW1 2026, EPEE. SZKLAR is 4th on the FV0 ranklist and ranks 1-3 did not
    // enter; compacting the entrants made her FV0's "first" and seeded her
    // ahead of every genuine category winner.
    const order = interleaveMixall({
      FV0: [{ idx: 1, surname: 'SZKLAR', firstName: 'Bozena', rank: 4 }],
      FV1: [{ idx: 1, surname: 'KAMINSKA', firstName: 'Gabriela', rank: 1 }],
      MV2: [{ idx: 1, surname: 'JENDRYS', firstName: 'Marek', rank: 2 }],
    })
    expect(order.map(([e]: [SeedEntry, string]) => e.surname)).toEqual([
      'KAMINSKA',
      'JENDRYS',
      'SZKLAR',
    ])
  })

  it('X8.8d orders a tier by points, not by the fixed category order', () => {
    // Before 2026-09-26 the order inside a tier was FV0..MV4, so a woman took
    // the first seed of every tier because 'F' sorts before 'M'. On PPW1 EPEE
    // that put KAMINSKA first on 363.20 while SEKOWSKI sat fifth on 435.96.
    const order = interleaveMixall({
      FV1: [{ idx: 1, surname: 'KAMINSKA', firstName: 'Gabriela', rank: 1, points: 363.2 }],
      FV2: [{ idx: 2, surname: 'WASILCZUK', firstName: 'Beata', rank: 1, points: 320.7 }],
      FV4: [{ idx: 3, surname: 'BORKOWSKA', firstName: 'Halina', rank: 1, points: 156.95 }],
      MV0: [{ idx: 4, surname: 'SPLAWA-NEYMAN', firstName: 'Maciej', rank: 1, points: 319.07 }],
      MV1: [{ idx: 5, surname: 'SEKOWSKI', firstName: 'Maciej', rank: 1, points: 435.96 }],
      MV2: [{ idx: 6, surname: 'JENDRYS', firstName: 'Marek', rank: 1, points: 389.99 }],
      MV3: [{ idx: 7, surname: 'KRZEMINSKI', firstName: 'Mariusz', rank: 1, points: 422.84 }],
    })
    expect(order.map(([e]: [SeedEntry, string]) => e.idx)).toEqual([5, 7, 6, 1, 2, 4, 3])
  })

  it('X8.8e breaks equal points on the fixed category order', () => {
    // The sort must be TOTAL: fn_ranking_ppw gives two fencers on the same
    // score the same rank, so ties are real, and two downloads of one entry
    // list that disagree cannot be reconciled against the organizer's software.
    const order = interleaveMixall({
      MV2: [{ idx: 3, surname: 'CCC', firstName: 'Three', rank: 1, points: 100 }],
      FV0: [{ idx: 1, surname: 'AAA', firstName: 'One', rank: 1, points: 100 }],
      MV0: [{ idx: 2, surname: 'BBB', firstName: 'Two', rank: 1, points: 100 }],
    })
    expect(order.map(([e]: [SeedEntry, string]) => e.idx)).toEqual([1, 2, 3])
  })

  it('X8.8f never lets points decide WHICH tier somebody is in', () => {
    // A rank-2 fencer holding more points than another sub-ranking's rank-1
    // still seeds behind them. Points order within a tier; the tier is rank.
    const order = interleaveMixall({
      FV4: [{ idx: 1, surname: 'SMALLFIELD', firstName: 'Winner', rank: 1, points: 10 }],
      MV1: [{ idx: 2, surname: 'BIGFIELD', firstName: 'Runnerup', rank: 2, points: 999 }],
    })
    expect(order.map(([e]: [SeedEntry, string]) => e.idx)).toEqual([1, 2])
  })

  it('X8.8c puts every unranked fencer after every ranked one', () => {
    const order = interleaveMixall({
      FV0: [
        { idx: 1, surname: 'RANKED', firstName: 'Anna', rank: 9 },
        { idx: 2, surname: 'NEW', firstName: 'Ewa', rank: null },
      ],
      MV0: [{ idx: 1, surname: 'TOPMAN', firstName: 'Adam', rank: 1 }],
    })
    expect(order.map(([e]: [SeedEntry, string]) => e.surname)).toEqual([
      'TOPMAN',
      'RANKED',
      'NEW',
    ])
  })

  it('X8.9 returns nothing for an empty entry list', () => {
    expect(interleaveMixall({})).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// Polish collation — the same assertions as the Python test's collation block.
//
// This cannot be Intl.Collator: the Python twin has no equivalent, and the two
// exporters are asserted byte for byte. The alphabet below is therefore the
// shared contract, written out in both files and agreeing by construction.
// Plan IDs X8.30-X8.34.
// ---------------------------------------------------------------------------
describe('polishSortKey', () => {
  const sorted = (names: string[]): string[] =>
    [...names].sort((a, b) => {
      const ka = polishSortKey(a)
      const kb = polishSortKey(b)
      for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
        if (ka[i] !== kb[i]) return ka[i] - kb[i]
      }
      return ka.length - kb.length
    })

  it('X8.30 puts Ł between L and M, not after Z', () => {
    // A code-point sort returns Lis, Maj, Łuczak — the defect EntryList.svelte
    // documents at :127-130 and works around with a collator.
    expect(sorted(['Maj', 'Łuczak', 'Lis'])).toEqual(['Lis', 'Łuczak', 'Maj'])
  })

  it('X8.31 puts Ó between O and P, and Ż last of all', () => {
    expect(sorted(['Paw', 'Ósemka', 'Olek'])).toEqual(['Olek', 'Ósemka', 'Paw'])
    expect(sorted(['Żak', 'Zych', 'Źródło'])).toEqual(['Zych', 'Źródło', 'Żak'])
  })

  it('X8.32 sorts the full Polish alphabet into its own order', () => {
    const letters = [...'aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż']
    expect(sorted([...letters].reverse())).toEqual(letters)
  })

  it('X8.33 is case-insensitive, so a lower-case self-registration files with its peers', () => {
    expect(sorted(['kowalski', 'KOWALCZYK'])).toEqual(['KOWALCZYK', 'kowalski'])
  })

  it('X8.34 sorts a hyphen and an apostrophe before any letter', () => {
    // "Spława-Neyman" lands before "Spławacz": at the seventh character a
    // hyphen outranks a letter, which is what a reader scanning a column of
    // surnames expects.
    expect(sorted(['Spławacz', 'Spława-Neyman'])).toEqual(['Spława-Neyman', 'Spławacz'])
    expect(sorted(["O'Neill", 'Onacki'])).toEqual(["O'Neill", 'Onacki'])
  })
})

describe('mixallTireurs', () => {
  const entry = (surname: string, firstName: string): SeedEntry => ({
    idx: 1,
    rank: 1,
    surname,
    firstName,
  })

  it('X8.35 numbers by seed first, then writes the records out alphabetically', () => {
    const tireurs = mixallTireurs([
      [entry('ŻAK', 'Adam'), 'MV0'],
      [entry('LIS', 'Ewa'), 'FV1'],
      [entry('ŁUCZAK', 'Jan'), 'MV2'],
    ])
    expect(tireurs.map((t) => t.nom)).toEqual(['LIS (1)', 'ŁUCZAK (2)', 'ŻAK (0)'])
    // Seed 1 went to ŻAK and stays with ŻAK.
    expect(tireurs.map((t) => t.classement)).toEqual([2, 3, 1])
    expect(tireurs.map((t) => t.id)).toEqual([2, 3, 1])
  })

  it('X8.36 breaks a tie on the given name, then on seed order', () => {
    const tireurs = mixallTireurs([
      [entry('NOWAK', 'Piotr'), 'MV0'],
      [entry('NOWAK', 'Anna'), 'FV0'],
      // Same person twice by name: stable sort keeps the earlier seed first, so
      // two identical registrations still produce one deterministic file.
      [entry('NOWAK', 'Anna'), 'FV2'],
    ])
    expect(tireurs.map((t) => [t.nom, t.classement])).toEqual([
      ['NOWAK (0)', 2],
      ['NOWAK (2)', 3],
      ['NOWAK (0)', 1],
    ])
  })

  it('X8.37 ignores the (N) marker when ordering, so it sorts on the surname alone', () => {
    // The marker is appended to Nom after the key is taken. Sorting on the
    // formatted Nom would interleave categories instead of names.
    const tireurs = mixallTireurs([
      [entry('NOWAKOWSKI', 'Jan'), 'MV0'],
      [entry('NOWAK', 'Jan'), 'MV4'],
    ])
    expect(tireurs.map((t) => t.nom)).toEqual(['NOWAK (4)', 'NOWAKOWSKI (0)'])
  })
})

// ---------------------------------------------------------------------------
// Naming (plan §8)
// ---------------------------------------------------------------------------
describe('naming', () => {
  it('X8.10 builds the mix-all filename and title from plan §8 verbatim', () => {
    expect(exportFilename('PPW1-2026-2027', 'EPEE', 'POOLS-MIXED', 'all-categories_W+M')).toBe(
      'PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml',
    )
    expect(mixallTitle('PPW1-2026-2027', 'EPEE', ['F', 'M'], ['V0', 'V1', 'V2', 'V3', 'V4'])).toBe(
      'SPWS PPW1 2026/27 · SZPADA · ELIMINACJE MIX — kobiety+mężczyźni, V0–V4',
    )
  })

  it('X8.11 states the range actually present, not the whole domain', () => {
    expect(mixallTitle('PPW1-2026-2027', 'SABRE', ['M'], ['V2', 'V3'])).toBe(
      'SPWS PPW1 2026/27 · SZABLA · ELIMINACJE MIX — mężczyźni, V2–V3',
    )
    expect(mixallTitle('PPW1-2026-2027', 'FOIL', ['F'], ['V2'])).toBe(
      'SPWS PPW1 2026/27 · FLORET · ELIMINACJE MIX — kobiety, V2',
    )
  })

  it('X8.12 names a DE file for exactly the one bracket it holds', () => {
    expect(exportFilename('PPW1-2026-2027', 'EPEE', 'DE', 'MEN_V2')).toBe(
      'PPW1-2026-2027_EPEE_DE_MEN_V2.xml',
    )
    expect(deTitle('PPW1-2026-2027', 'EPEE', 'M', 'V2')).toBe(
      'SPWS PPW1 2026/27 · SZPADA · DE mężczyźni V2',
    )
  })

  it('X8.13 warns in the roster title that it is not a competition', () => {
    expect(rosterTitle('EPEE')).toBe(
      'SPWS · BAZA ZAWODNIKÓW — szpada (nie importować jako zawody)',
    )
  })
})

// ---------------------------------------------------------------------------
// The XML — byte-for-byte against Python's ElementTree output
// ---------------------------------------------------------------------------
describe('buildFieXml', () => {
  it('X8.14 matches the Python exporter byte for byte, escaping included', () => {
    // Captured from build_fie_xml() in the venv on 2026-09-24. The Tireur has
    // no club, so the exporter emits Club="" (FR-199: CLUB.21 has a club). Attribute
    // order, the space before "/>", the XML declaration and the DOCTYPE are
    // all part of what Fencing Time has been proven to accept, so this is an
    // equality assertion and not a structural one.
    const xml = buildFieXml({
      rootId: 'ID1',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'Tytuł "x" & <y>',
      tireurs: [
        { id: 1, nom: 'ŁĘCKI (2)', prenom: 'Krzysztof', sexe: 'M', classement: 1 },
      ],
      dateFichierXml: '2026-09-12',
    })
    expect(xml).toBe(
      '<?xml version="1.0" encoding="UTF-8"?>\n' +
        '<!DOCTYPE BaseCompetitionIndividuelle>\n' +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="ID1" Arme="E" Sexe="M" ' +
        'Domaine="N" Federation="POL" Categorie="V" ' +
        'TitreLong="Tytuł &quot;x&quot; &amp; &lt;y&gt;" Date="" DateFichierXML="2026-09-12">' +
        '<Tireurs><Tireur ID="1" Nom="ŁĘCKI (2)" Prenom="Krzysztof" Sexe="M" Club="" ' +
        'Nation="POL" Licence="" Statut="N" Classement="1" /></Tireurs>' +
        '</BaseCompetitionIndividuelle>',
    )
  })

  it('X8.14b renders Club="" when no club was declared, same as before this field existed', () => {
    const xml = buildFieXml({
      rootId: 'ID1',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'T',
      tireurs: [{ id: 1, nom: 'KOWALSKI (2)', prenom: 'Jan', sexe: 'M', classement: 1 }],
    })
    expect(xml).toContain('Club=""')
  })

  it('X8.15 self-closes an empty Tireurs element, as ElementTree does', () => {
    const xml = buildFieXml({
      rootId: 'x',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'T',
      tireurs: [],
    })
    expect(xml).toContain('<Tireurs />')
    expect(xml).not.toContain('DateNaissance')
    expect(xml).not.toContain('Lateralite')
  })
})

// ---------------------------------------------------------------------------
// The whole file set, from the projection the page actually reads
// ---------------------------------------------------------------------------
describe('buildEventSeedFiles', () => {
  const rows: ExportEntryRow[] = [
    row('Peczek', 'Sandra', 'F', 'V0', 'EPEE', 1),
    row('Kowalski', 'jan', 'M', 'V0', 'EPEE', 1),
    row('NOWAK', 'PIOTR', 'M', 'V2', 'EPEE', 1),
    row('Aaa', 'Adam', 'M', 'V2', 'EPEE', 2),
  ]

  it('X8.16 emits one mix-all per weapon and one DE per gender × category present', () => {
    const files = buildEventSeedFiles(rows, 'PPW1-2026-2027')
    expect(new Set(files.map((f) => f.filename))).toEqual(
      new Set([
        'PPW1-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml',
        'PPW1-2026-2027_EPEE_DE_WOMEN_V0.xml',
        'PPW1-2026-2027_EPEE_DE_MEN_V0.xml',
        'PPW1-2026-2027_EPEE_DE_MEN_V2.xml',
      ]),
    )
  })

  it('X8.17 lists the mix-all alphabetically while Classement keeps the interleave seed', () => {
    const files = buildEventSeedFiles(rows, 'PPW1-2026-2027')
    const mixall = files.find((f) => f.kind === 'MIXALL')!
    const noms = [...mixall.xml.matchAll(/Nom="([^"]*)"/g)].map((m) => m[1])
    // Written A→Ż so the organizer can find a name, which is the only check
    // anyone performs on the raw file.
    expect(noms).toEqual(['AAA (2)', 'KOWALSKI (0)', 'NOWAK (2)', 'PECZEK (0)'])
    // The seeding is untouched and simply no longer coincides with the order:
    // the interleave laid down FV0, MV0, MV2 for the rank-1 pass then MV2's
    // rank 2, i.e. PECZEK=1, KOWALSKI=2, NOWAK=3, AAA=4.
    const classements = [...mixall.xml.matchAll(/Classement="([^"]*)"/g)].map((m) => m[1])
    expect(classements).toEqual(['4', '2', '3', '1'])
    // ID tracks the seed, not the row number — as it does in Fencing Time's own
    // exports (doc/external_files/FTL_SRC/F-DzieciExport.xml).
    const ids = [...mixall.xml.matchAll(/<Tireur ID="([^"]*)"/g)].map((m) => m[1])
    expect(ids).toEqual(classements)
  })

  it('X8.18 restarts a DE file at seed 1 and stamps the real gender on its root', () => {
    const files = buildEventSeedFiles(rows, 'PPW1-2026-2027')
    const de = files.find((f) => f.filename.endsWith('_DE_MEN_V2.xml'))!
    expect(de.xml).toContain('Sexe="M" Domaine="N"')
    const noms = [...de.xml.matchAll(/Nom="([^"]*)"/g)].map((m) => m[1])
    expect(noms).toEqual(['AAA (2)', 'NOWAK (2)'])
    // Seeds still restart at 1 for the bracket; AAA is seeded second and says so.
    const classements = [...de.xml.matchAll(/Classement="([^"]*)"/g)].map((m) => m[1])
    expect(classements).toEqual(['2', '1'])
  })

  it('X8.19 builds the manifest from the files themselves', () => {
    const manifest = exportManifest(buildEventSeedFiles(rows, 'PPW1-2026-2027'))
    const mixall = manifest.find((m) => m.kind === 'MIXALL')!
    expect(mixall.count).toBe(4)
    expect(mixall.importAs).toBe('COMPETITION')
    expect(manifest.filter((m) => m.kind === 'DE').map((m) => m.count).sort()).toEqual([1, 1, 2])
  })

  it('X8.20b, CLUB.21: the club of the projection reaches the MIXALL file and the DE file', () => {
    // FR-199 (ADR-080 amendment of 2026-12-20). The free text of amendment (f)
    // was withdrawn on 2026-09-24: one Poznan club arrived under three
    // spellings. The projection now gives the short name of a club of the club
    // table, and the files carry it. An entry with no club keeps Club="".
    const files = buildEventSeedFiles(
      [
        {
          txt_surname: 'Kowalski',
          txt_first_name: 'Jan',
          enum_gender: 'M',
          enum_age_category: 'V0',
          enum_weapon: 'EPEE',
          int_order: 1,
          int_rank: 1,
          txt_club: 'KS Zmyślony',
        },
        {
          txt_surname: 'Nowak',
          txt_first_name: 'Piotr',
          enum_gender: 'M',
          enum_age_category: 'V0',
          enum_weapon: 'EPEE',
          int_order: 2,
          int_rank: null,
          txt_club: null,
        },
      ],
      'PPW1-2026-2027',
      '',
    )
    const mixall = files.find((f) => f.kind === 'MIXALL')!
    expect(mixall.xml).toContain('Nom="KOWALSKI (0)" Prenom="Jan" Sexe="M" Club="KS Zmyślony"')
    expect(mixall.xml).toContain('Nom="NOWAK (0)" Prenom="Piotr" Sexe="M" Club=""')
    const de = files.find((f) => f.kind === 'DE')!
    expect(de.xml).toContain('Prenom="Jan" Sexe="M" Club="KS Zmyślony"')
  })

  it('CLUB.21, CLUB.23: a club list matches the Python exporter byte for byte', () => {
    // The same literal is asserted in python/tests/test_ftl_seed_export.py
    // (CLUB_MIXED). A club name with an ampersand, a quotation mark, an angle
    // bracket and a Polish letter is correct XML.
    const xml = buildFieXml({
      rootId: 'ID1',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'T',
      tireurs: [
        { id: 1, nom: 'KOWALSKI (2)', prenom: 'Jan', sexe: 'M', classement: 1, club: 'KS Łódź & "Syn" <1>' },
        { id: 2, nom: 'NOWAK (2)', prenom: 'Piotr', sexe: 'M', classement: 2 },
      ],
      dateFichierXml: '2026-12-20',
    })
    expect(xml).toBe(
      '<?xml version="1.0" encoding="UTF-8"?>\n' +
        '<!DOCTYPE BaseCompetitionIndividuelle>\n' +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="ID1" Arme="E" Sexe="M" ' +
        'Domaine="N" Federation="POL" Categorie="V" TitreLong="T" Date="" DateFichierXML="2026-12-20">' +
        '<Tireurs><Tireur ID="1" Nom="KOWALSKI (2)" Prenom="Jan" Sexe="M" Club="KS Łódź &amp; &quot;Syn&quot; &lt;1&gt;" ' +
        'Nation="POL" Licence="" Statut="N" Classement="1" />' +
        '<Tireur ID="2" Nom="NOWAK (2)" Prenom="Piotr" Sexe="M" Club="" ' +
        'Nation="POL" Licence="" Statut="N" Classement="2" /></Tireurs>' +
        '</BaseCompetitionIndividuelle>',
    )
  })

  it('X8.20 ignores a weapon nobody entered', () => {
    const files = buildEventSeedFiles(
      [row('Kowalski', 'Jan', 'M', 'V0', 'EPEE', 1)],
      'PPW1-2026-2027',
    )
    expect(files.every((f) => f.weapon === 'EPEE')).toBe(true)
  })

  // RANK.TIE.07 (ADR-115) — the same case, same answer, as
  // test_exporter_seeds_a_shared_place_in_one_tier_in_ranking_order. Equal
  // totals share a place, so ALFA and ZULU both arrive as rank 2 of MV0, in the
  // ranking's own row order (int_order), whatever order they registered in.
  it('RANK.TIE.07 seeds a shared place in one tier, in the ranking’s row order', () => {
    const ranked = (r: ExportEntryRow, points: number): ExportEntryRow => ({ ...r, num_rank_points: points })
    const files = buildEventSeedFiles(
      [
        ranked(row('Zulu', 'Zenon', 'M', 'V0', 'EPEE', 3, 2), 300),
        ranked(row('Alfa', 'Adam', 'M', 'V0', 'EPEE', 2, 2), 300),
        ranked(row('Kowalski', 'Jan', 'M', 'V0', 'EPEE', 1, 1), 400),
        ranked(row('Nowak', 'Anna', 'F', 'V0', 'EPEE', 1, 1), 350),
        ranked(row('Wisniewska', 'Ewa', 'F', 'V0', 'EPEE', 2, 2), 310),
        ranked(row('Lewandowska', 'Ola', 'F', 'V0', 'EPEE', 3, 3), 305),
      ],
      'PPW5-2025-2026',
    )
    const mixall = files.find((f) => f.kind === 'MIXALL')!
    const seeded = [...mixall.xml.matchAll(/<Tireur [^>]*>/g)]
      .map((m) => ({
        nom: /Nom="([^" ]*)/.exec(m[0])![1],
        seed: Number(/Classement="([^"]*)"/.exec(m[0])![1]),
      }))
      .sort((a, b) => a.seed - b.seed)
      .map((t) => t.nom)
    expect(seeded).toEqual(['KOWALSKI', 'NOWAK', 'WISNIEWSKA', 'ALFA', 'ZULU', 'LEWANDOWSKA'])
  })
})

// ---------------------------------------------------------------------------
// The roster file — the twin of the Python exporter's _roster_seed_file.
// Plan IDs X8.26-X8.29.
// ---------------------------------------------------------------------------
const rosterRow = (
  surname: string,
  first: string,
  gender: 'M' | 'F',
  cat: string,
  order: number,
): RosterRow => ({
  txt_surname: surname,
  txt_first_name: first,
  enum_gender: gender,
  enum_age_category: cat,
  int_order: order,
})

describe('roster files', () => {
  const entries: ExportEntryRow[] = [
    row('Kowalski', 'Jan', 'M', 'V0', 'EPEE', 1),
    row('Nowak', 'Anna', 'F', 'V2', 'SABRE', 1),
  ]

  it('X8.26 adds one pick-list per weapon that has both entrants and roster rows', () => {
    const files = buildEventSeedFiles(entries, 'PPW1-2026-2027', '', {
      EPEE: [rosterRow('Aaa', 'Adam', 'M', 'V2', 1)],
      SABRE: [rosterRow('Bbb', 'Beata', 'F', 'V1', 1)],
      // Nobody entered foil, so there is no competition to tick anybody into.
      FOIL: [rosterRow('Ccc', 'Cezary', 'M', 'V0', 1)],
    })
    expect(new Set(files.filter((f) => f.kind === 'ROSTER').map((f) => f.filename))).toEqual(
      new Set([
        'PPW1-2026-2027_EPEE_ROSTER_all-known-epee-fencers.xml',
        'PPW1-2026-2027_SABRE_ROSTER_all-known-sabre-fencers.xml',
      ]),
    )
  })

  it('X8.27 marks it a pick-list and warns in the title itself', () => {
    const files = buildEventSeedFiles(entries, 'PPW1-2026-2027', '', {
      EPEE: [rosterRow('Aaa', 'Adam', 'M', 'V2', 1)],
    })
    const roster = files.find((f) => f.kind === 'ROSTER')!
    expect(roster.title).toBe('SPWS · BAZA ZAWODNIKÓW — szpada (nie importować jako zawody)')
    expect(roster.importAs).toBe('PICKLIST')
  })

  it('X8.28 keeps the marker and lists the pick-list alphabetically', () => {
    const files = buildEventSeedFiles(entries, 'PPW1-2026-2027', '', {
      EPEE: [
        rosterRow('ZIELIŃSKI', 'PIOTR', 'M', 'V0', 1),
        rosterRow('nowak', 'anna', 'F', 'V3', 2),
        rosterRow('ŁUCZAK', 'Jan', 'M', 'V1', 3),
      ],
    })
    const roster = files.find((f) => f.kind === 'ROSTER')!
    const noms = [...roster.xml.matchAll(/Nom="([^"]*)"/g)].map((m) => m[1])
    // fn_ftl_roster already orders by surname, but under the database's
    // collation; re-keying here is what puts Ł between L and Z rather than
    // after it, and makes all three file kinds agree on one alphabet.
    expect(noms).toEqual(['ŁUCZAK (1)', 'NOWAK (3)', 'ZIELIŃSKI (0)'])
    expect(roster.count).toBe(3)
  })

  it('X8.29 omits rosters entirely when none are supplied', () => {
    const files = buildEventSeedFiles(entries, 'PPW1-2026-2027')
    expect(files.some((f) => f.kind === 'ROSTER')).toBe(false)
  })
})

// ---------------------------------------------------------------------------
// FR-169 — Nation comes from the entry (RFCTRY.24–26)
// ---------------------------------------------------------------------------
describe('FR-169 Nation from the entry (RFCTRY.24–26)', () => {
  // The same literal is asserted in python/tests/test_ftl_seed_export.py.
  const MIXED = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE BaseCompetitionIndividuelle>\n<BaseCompetitionIndividuelle Championnat="SPWS" ID="ID1" Arme="E" Sexe="M" Domaine="N" Federation="POL" Categorie="V" TitreLong="T" Date="" DateFichierXML="2026-11-21"><Tireurs><Tireur ID="1" Nom="MÜLLER (2)" Prenom="Hans" Sexe="M" Club="" Nation="GER" Licence="" Statut="N" Classement="1" /><Tireur ID="2" Nom="NOWAK (2)" Prenom="Piotr" Sexe="M" Club="" Nation="POL" Licence="" Statut="N" Classement="2" /></Tireurs></BaseCompetitionIndividuelle>'

  it('RFCTRY.24 a foreign entrant\'s Nation is the entry\'s code, end to end', () => {
    const rows: ExportEntryRow[] = [
      { txt_surname: 'MÜLLER', txt_first_name: 'Hans', enum_gender: 'M', enum_age_category: 'V2', enum_weapon: 'EPEE', int_order: 1, int_rank: null, txt_country: 'GER' },
    ]
    const files = buildEventSeedFiles(rows, 'PPW1-2026-2027', '2026-11-21')
    expect(files.length).toBeGreaterThan(0)
    for (const f of files) expect(f.xml).toContain('Nom="MÜLLER (2)" Prenom="Hans" Sexe="M" Club="" Nation="GER"')
  })

  it('RFCTRY.25 an entry without a country writes POL: the files match a fixture with no country field at all', () => {
    const base: ExportEntryRow = { txt_surname: 'NOWAK', txt_first_name: 'Piotr', enum_gender: 'M', enum_age_category: 'V2', enum_weapon: 'EPEE', int_order: 1, int_rank: null }
    const before = buildEventSeedFiles([base], 'PPW1-2026-2027', '2026-11-21')
    const after = buildEventSeedFiles([{ ...base, txt_country: null }], 'PPW1-2026-2027', '2026-11-21')
    const polish = buildEventSeedFiles([{ ...base, txt_country: 'POL' }], 'PPW1-2026-2027', '2026-11-21')
    expect(after.map((f) => f.xml)).toEqual(before.map((f) => f.xml))
    expect(polish.map((f) => f.xml)).toEqual(before.map((f) => f.xml))
    for (const f of before) expect(f.xml).toContain('Federation="POL"')
  })

  it('RFCTRY.26 the XML for a mixed list matches the Python exporter byte for byte', () => {
    const xml = buildFieXml({
      rootId: 'ID1', weaponCode: 'E', genderCode: 'M', title: 'T', dateFichierXml: '2026-11-21',
      tireurs: [
        { id: 1, nom: 'MÜLLER (2)', prenom: 'Hans', sexe: 'M', classement: 1, nation: 'GER' },
        { id: 2, nom: 'NOWAK (2)', prenom: 'Piotr', sexe: 'M', classement: 2 },
      ],
    })
    expect(xml).toBe(MIXED)
  })

  it('RFCTRY.26 the nation travels from the seed entry to the Tireur', () => {
    const tireurs = mixallTireurs([
      [{ idx: 1, surname: 'MÜLLER', firstName: 'Hans', rank: null, nation: 'GER' }, 'MV2'],
      [{ idx: 2, surname: 'NOWAK', firstName: 'Piotr', rank: null }, 'MV2'],
    ])
    expect(tireurs.map((x) => x.nation ?? null)).toEqual(['GER', null])
  })
})

// ---------------------------------------------------------------------------
// FR-177: the root's Championnat of an EVF event's files is the event's name
// (plan doc/plans/evf-seed-files-lomianki-plan-2026-11-30.html, rev 2, Q3 D with
// P1 B, W2). Every other file stays byte for byte as it was. Fencers invented.
// ---------------------------------------------------------------------------
describe('FR-177 Championnat from the event name (EVFFILE.07–09, 11)', () => {
  const NAME = 'EVF Circuit – II Puchar Polski Weteranów'

  // The same literal is asserted in python/tests/test_ftl_seed_export.py.
  const EVF_ROOT =
    '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE BaseCompetitionIndividuelle>\n' +
    '<BaseCompetitionIndividuelle Championnat="EVF Circuit – II Puchar Polski Weteranów" ID="ID1" ' +
    'Arme="E" Sexe="M" Domaine="N" Federation="POL" Categorie="V" TitreLong="T" Date="" ' +
    'DateFichierXML="2026-11-30"><Tireurs><Tireur ID="1" Nom="MÜLLER (2)" Prenom="Hans" Sexe="M" ' +
    'Club="" Nation="GER" Licence="" Statut="N" Classement="1" /></Tireurs></BaseCompetitionIndividuelle>'

  // Captured from main's builder on 2026-11-30, before this change.
  const ROWS: ExportEntryRow[] = [
    { txt_surname: 'MÜLLER', txt_first_name: 'Hans', enum_gender: 'M', enum_age_category: 'V2', enum_weapon: 'EPEE', int_order: 1, int_rank: 3, num_rank_points: 41.5, txt_country: 'GER', txt_ranking: 'EVF', ts_ranking_read: '2026-11-22T13:39:53.692872+00:00' },
    { txt_surname: 'NOWAK', txt_first_name: 'Anna', enum_gender: 'F', enum_age_category: 'V1', enum_weapon: 'EPEE', int_order: 1, int_rank: null, txt_country: null, txt_ranking: 'EVF', ts_ranking_read: '2026-11-22T13:39:53.692872+00:00' },
  ]
  const ROSTERS: Record<string, RosterRow[]> = {
    EPEE: [{ txt_surname: 'WZOR', txt_first_name: 'Jan', enum_gender: 'M', enum_age_category: 'V3', int_order: 1 }],
  }
  const HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE BaseCompetitionIndividuelle>\n'
  const BEFORE: Array<[string, string]> = [
    [
      'PEW5efs-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M.xml',
      HEAD +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="PEW5efs-2026-2027_EPEE_POOLS-MIXED_all-categories_W+M" Arme="E" Sexe="M" Domaine="N" Federation="POL" Categorie="V" TitreLong="SPWS PEW5efs 2026/27 · SZPADA · ELIMINACJE MIX — kobiety+mężczyźni, V1–V2" Date="" DateFichierXML=""><Tireurs><Tireur ID="1" Nom="MÜLLER (2)" Prenom="Hans" Sexe="M" Club="" Nation="GER" Licence="" Statut="N" Classement="1" /><Tireur ID="2" Nom="NOWAK (1)" Prenom="Anna" Sexe="F" Club="" Nation="POL" Licence="" Statut="N" Classement="2" /></Tireurs></BaseCompetitionIndividuelle>',
    ],
    [
      'PEW5efs-2026-2027_EPEE_DE_WOMEN_V1.xml',
      HEAD +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="PEW5efs-2026-2027_EPEE_DE_WOMEN_V1" Arme="E" Sexe="F" Domaine="N" Federation="POL" Categorie="V" TitreLong="SPWS PEW5efs 2026/27 · SZPADA · DE kobiety V1" Date="" DateFichierXML=""><Tireurs><Tireur ID="1" Nom="NOWAK (1)" Prenom="Anna" Sexe="F" Club="" Nation="POL" Licence="" Statut="N" Classement="1" /></Tireurs></BaseCompetitionIndividuelle>',
    ],
    [
      'PEW5efs-2026-2027_EPEE_DE_MEN_V2.xml',
      HEAD +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="PEW5efs-2026-2027_EPEE_DE_MEN_V2" Arme="E" Sexe="M" Domaine="N" Federation="POL" Categorie="V" TitreLong="SPWS PEW5efs 2026/27 · SZPADA · DE mężczyźni V2" Date="" DateFichierXML=""><Tireurs><Tireur ID="1" Nom="MÜLLER (2)" Prenom="Hans" Sexe="M" Club="" Nation="GER" Licence="" Statut="N" Classement="1" /></Tireurs></BaseCompetitionIndividuelle>',
    ],
    [
      'PEW5efs-2026-2027_EPEE_ROSTER_all-known-epee-fencers.xml',
      HEAD +
        '<BaseCompetitionIndividuelle Championnat="SPWS" ID="PEW5efs-2026-2027_EPEE_ROSTER_all-known-epee-fencers" Arme="E" Sexe="M" Domaine="N" Federation="POL" Categorie="V" TitreLong="SPWS · BAZA ZAWODNIKÓW — szpada (nie importować jako zawody)" Date="" DateFichierXML=""><Tireurs><Tireur ID="1" Nom="WZOR (3)" Prenom="Jan" Sexe="M" Club="" Nation="POL" Licence="" Statut="N" Classement="1" /></Tireurs></BaseCompetitionIndividuelle>',
    ],
  ]

  it('EVFFILE.07 buildFieXml writes a given Championnat, escaped as ElementTree does; with none, SPWS', () => {
    const input = {
      rootId: 'x',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'T',
      tireurs: [],
    }
    expect(buildFieXml({ ...input, championnat: 'A & "B" <C>' })).toContain(
      '<BaseCompetitionIndividuelle Championnat="A &amp; &quot;B&quot; &lt;C&gt;" ID="x"',
    )
    expect(buildFieXml(input)).toContain('<BaseCompetitionIndividuelle Championnat="SPWS" ID="x"')
  })

  // FR-181 (plan ft-age-category-in-seed-files-plan-2026-12-01.html, step C,
  // signed 1 Dec 2026): a PEW event has no POOLS-MIXED file. EVFFILE.08 and
  // EVFFILE.09 thus expect main's files without it, on purpose; every other
  // file stays byte for byte as main wrote it.
  //
  // FR-180, part B1 (the same plan, rev 18, Q11 A, 2 Dec 2026): each DE file
  // carries the code of its age category, so these two files change in their
  // root Categorie only, on purpose. The pick-list keeps "V".
  const B1_CODE: Record<string, string> = {
    'PEW5efs-2026-2027_EPEE_DE_WOMEN_V1.xml': 'V40',
    'PEW5efs-2026-2027_EPEE_DE_MEN_V2.xml': 'V50',
  }
  const BEFORE_PEW = BEFORE.filter(([name]) => !name.includes('_POOLS-MIXED_')).map(
    ([name, xml]): [string, string] => [
      name,
      B1_CODE[name] ? xml.replace(' Categorie="V" ', ` Categorie="${B1_CODE[name]}" `) : xml,
    ],
  )

  it('EVFFILE.08 the name goes into the root of every file and changes no other byte', () => {
    const files = buildEventSeedFiles(ROWS, 'PEW5efs-2026-2027', '', ROSTERS, NAME)
    expect(files.map((f) => f.filename)).toEqual(BEFORE_PEW.map(([name]) => name))
    for (const [i, f] of files.entries()) {
      expect(f.xml).toContain(`<BaseCompetitionIndividuelle Championnat="${NAME}" ID=`)
      expect(f.xml.replace(`Championnat="${NAME}"`, 'Championnat="SPWS"')).toBe(BEFORE_PEW[i][1])
    }
  })

  it('EVFFILE.09 with no Championnat the files are the files of main, byte for byte', () => {
    const files = buildEventSeedFiles(ROWS, 'PEW5efs-2026-2027', '', ROSTERS)
    expect(files.map((f) => [f.filename, f.xml])).toEqual(BEFORE_PEW)
    const blank = buildEventSeedFiles(ROWS, 'PEW5efs-2026-2027', '', ROSTERS, '')
    expect(blank.map((f) => [f.filename, f.xml])).toEqual(BEFORE_PEW)
  })

  it('EVFFILE.11 the root with Polish letters and a dash matches the Python exporter byte for byte', () => {
    const xml = buildFieXml({
      rootId: 'ID1',
      weaponCode: 'E',
      genderCode: 'M',
      title: 'T',
      championnat: NAME,
      dateFichierXml: '2026-11-30',
      tireurs: [{ id: 1, nom: 'MÜLLER (2)', prenom: 'Hans', sexe: 'M', classement: 1, nation: 'GER' }],
    })
    expect(xml).toBe(EVF_ROOT)
  })
})

// ---------------------------------------------------------------------------
// FR-181: a POOLS-MIXED competition exists only at a PPW or an MPW event (plan
// doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html rev 8, step C,
// signed 1 Dec 2026). SPWS is the only organizer that fences a pools-only round
// of all categories. An event of EVF, PZSz or FIE gives each competition its
// own pools and its own direct elimination, so its set has no POOLS-MIXED file.
// The code names the organizer: PPW and MPW mean SPWS. Fencers invented.
// ---------------------------------------------------------------------------
describe('FR-181 POOLS-MIXED only for PPW and MPW events (MIXORG.01–03)', () => {
  const YES = ['PPW1-2026-2027', 'PPW5-2026-2027', 'MPW-2026-2027', 'ppw1-2026-2027']
  // Each prefix that LOCAL holds for another organizer, and the SPWS codes of
  // 2023-2024 that the rule does not name (GP, VFC).
  const NO = [
    'PEW5efs-2026-2027',
    'IMEW-2026-2027',
    'DMEW-2025-2026',
    'PPS2e-2026-2027',
    'MSW-2026-2027',
    'IMSW-2025-2026',
    'GP1-2023-2024',
    'VFC-2023-2024',
  ]

  const rows: ExportEntryRow[] = [
    row('Peczek', 'Sandra', 'F', 'V0', 'EPEE', 1),
    row('Kowalski', 'Jan', 'M', 'V0', 'EPEE', 1),
    row('Nowak', 'Piotr', 'M', 'V2', 'EPEE', 1),
    row('Zielinski', 'Marek', 'M', 'V1', 'SABRE', 1),
  ]
  const rosters: Record<string, RosterRow[]> = {
    EPEE: [{ txt_surname: 'Wzor', txt_first_name: 'Jan', enum_gender: 'M', enum_age_category: 'V3', int_order: 1 }],
    SABRE: [{ txt_surname: 'Wzor', txt_first_name: 'Ewa', enum_gender: 'F', enum_age_category: 'V2', int_order: 1 }],
  }

  // A file seen apart from its event code: its kind, its weapon, the rest of its
  // name, its count and its fencers. The code is only in the name, the ID and
  // the title.
  const view = (code: string) =>
    buildEventSeedFiles(rows, code, '', rosters).map((f) => [
      f.kind,
      f.weapon,
      f.filename.slice(code.length),
      f.count,
      f.xml.slice(f.xml.indexOf('<Tireurs')),
    ])

  it('MIXORG.01 the rule says yes for PPW and MPW, and no for each other code', () => {
    for (const code of YES) expect(eventHasPoolsMixed(code), code).toBe(true)
    for (const code of [...NO, '']) expect(eventHasPoolsMixed(code), code).toBe(false)
  })

  it('MIXORG.02 an event of another organizer gets no POOLS-MIXED file, and its other files stay', () => {
    const spws = view('PPW1-2026-2027').filter(([kind]) => kind !== 'MIXALL')
    expect(spws.length).toBeGreaterThan(0)
    for (const code of NO) {
      const files = buildEventSeedFiles(rows, code, '', rosters)
      expect(files.some((f) => f.kind === 'MIXALL'), code).toBe(false)
      expect(files.some((f) => f.filename.includes('_POOLS-MIXED_')), code).toBe(false)
      expect(view(code), code).toEqual(spws)
    }
  })

  it('MIXORG.03 a PPW or MPW event keeps one POOLS-MIXED file per weapon, first in its weapon', () => {
    for (const code of ['PPW1-2026-2027', 'MPW-2026-2027']) {
      const files = buildEventSeedFiles(rows, code, '', rosters)
      for (const weapon of ['EPEE', 'SABRE']) {
        const own = files.filter((f) => f.weapon === weapon)
        expect(own[0].kind, `${code} ${weapon}`).toBe('MIXALL')
        expect(own[0].filename).toContain('_POOLS-MIXED_')
        expect(own.filter((f) => f.kind === 'MIXALL')).toHaveLength(1)
      }
      expect(view(code).filter(([kind]) => kind !== 'MIXALL')).toEqual(view('PEW5efs-2026-2027'))
    }
  })
})

// ---------------------------------------------------------------------------
// FR-180, part B1 — the age category of each DE file (plan
// doc/plans/ft-age-category-in-seed-files-plan-2026-12-01.html rev 18, Q11 A,
// the user's words of 2 Dec 2026). The root Categorie tells Fencing Time the age
// category; the probe of 1 Dec showed V0 → Senior, V40 → Vet-40, V50 → Vet-50,
// V60 → Vet-60, V70 → Vet-70. The POOLS-MIXED file and the pick-list keep "V"
// and "M" until part B2. The twin is FTAGE.06 in python/tests/test_ftl_seed_export.py.
// Fencers invented.
// ---------------------------------------------------------------------------
describe('FR-180 the age category of each DE file (FTAGE.01, FTAGE.06)', () => {
  const CODE: Record<string, string> = { V0: 'V0', V1: 'V40', V2: 'V50', V3: 'V60', V4: 'V70' }
  const CATS = ['V0', 'V1', 'V2', 'V3', 'V4']
  const rows: ExportEntryRow[] = CATS.flatMap((cat, i) => [
    { txt_surname: `ZZTEST${'ABCDE'[i]}`, txt_first_name: 'Alfa', enum_gender: 'F', enum_age_category: cat, enum_weapon: 'EPEE', int_order: i + 1, int_rank: null },
    { txt_surname: `ZZTEST${'FGHIJ'[i]}`, txt_first_name: 'Beta', enum_gender: 'M', enum_age_category: cat, enum_weapon: 'EPEE', int_order: i + 1, int_rank: null },
  ])
  const rosters: Record<string, RosterRow[]> = {
    EPEE: [{ txt_surname: 'ZZTESTK', txt_first_name: 'Gamma', enum_gender: 'M', enum_age_category: 'V3', int_order: 1 }],
  }
  const root = (xml: string, name: string): string | undefined =>
    new RegExp(`<BaseCompetitionIndividuelle [^>]*\\b${name}="([^"]*)"`).exec(xml)?.[1]

  it('FTAGE.01 the root of each DE file has the code of its age category, at each event', () => {
    for (const code of ['PPW1-2026-2027', 'PEW5efs-2026-2027', 'PPS2e-2026-2027']) {
      const de = buildEventSeedFiles(rows, code, '', rosters).filter((f) => f.kind === 'DE')
      expect(de, code).toHaveLength(10)
      for (const f of de) {
        const [, gender, cat] = /_DE_(WOMEN|MEN)_(V[0-4])\.xml$/.exec(f.filename) ?? []
        expect(root(f.xml, 'Categorie'), f.filename).toBe(CODE[cat])
        expect(root(f.xml, 'Sexe'), f.filename).toBe(gender === 'WOMEN' ? 'F' : 'M')
      }
    }
  })

  it('FTAGE.01 the POOLS-MIXED file and the pick-list keep Categorie="V" and Sexe="M" until part B2', () => {
    const files = buildEventSeedFiles(rows, 'PPW1-2026-2027', '', rosters)
    const kept = files.filter((f) => f.kind !== 'DE')
    expect(kept.map((f) => f.kind)).toEqual(['MIXALL', 'ROSTER'])
    for (const f of kept) {
      expect(root(f.xml, 'Categorie'), f.filename).toBe('V')
      expect(root(f.xml, 'Sexe'), f.filename).toBe('M')
    }
  })

  it('FTAGE.06 the root of a DE file matches the Python exporter byte for byte', () => {
    // The same literal is asserted in python/tests/test_ftl_seed_export.py.
    const ROOT =
      '<BaseCompetitionIndividuelle Championnat="SPWS" ID="PPW1-2026-2027_EPEE_DE_WOMEN_V1" Arme="E" Sexe="F" ' +
      'Domaine="N" Federation="POL" Categorie="V40" TitreLong="SPWS PPW1 2026/27 · SZPADA · DE kobiety V1" ' +
      'Date="" DateFichierXML="">'
    const f = buildEventSeedFiles(rows, 'PPW1-2026-2027', '', rosters).find(
      (x) => x.filename === 'PPW1-2026-2027_EPEE_DE_WOMEN_V1.xml',
    )
    expect(f?.xml).toContain(`\n${ROOT}<Tireurs>`)
  })
})
