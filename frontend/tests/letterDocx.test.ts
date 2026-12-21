// @vitest-environment node
// LDOCX.01–05 — the Word file of the invitation letter (FR-203; plan
// doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2, signed
// 21 Dec 2026). The test opens the file as the zip archive that a .docx is.
// Each event in this file is invented.
import { describe, it, expect } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { unzipSync, strFromU8 } from 'fflate'
import { buildLetterDocx } from '../src/lib/letterDocx'
import { letterLinks, type LetterEvent } from '../src/lib/letterContent'
import { qrPngBytes } from '../src/lib/qrCode'

const SRC = join(__dirname, '..', 'src')
const PAGE = 'https://example.org/register.html'
const EVENT: LetterEvent = {
  id_event: 87,
  txt_code: 'PPW3-2031-2032',
  txt_name: 'PPW3-2031-2032',
  txt_location: 'Miastowo',
  txt_venue_address: 'ul. Testowa 15',
  dt_start: '2032-01-31',
  dt_end: '2032-02-01',
  arr_weapons: ['EPEE', 'FOIL', 'SABRE'],
  num_entry_fee: 250,
  num_entry_fee_2w: 350,
  num_entry_fee_3w: 400,
  txt_entry_fee_currency: 'PLN',
  dt_registration_deadline: '2032-01-25',
  url_registration: `${PAGE}?event=PPW3-2031-2032`,
  url_entry_list: `${PAGE}?event=PPW3-2031-2032&view=list`,
  url_invitation: null,
  bool_use_spws_registration: true,
  txt_payee: 'Klub Testowy',
  txt_iban: 'PL00 0000 0000 0000 0000 0000 0000',
  txt_organizer_email: null,
}
const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

async function archive(event: LetterEvent = EVENT) {
  const links = letterLinks(event, { env: 'CERT', shortLinks: false, registerPage: PAGE })
  const bytes = await buildLetterDocx(event, links, 'pl')
  return unzipSync(bytes)
}

describe('LDOCX — the Word file', () => {
  it('LDOCX.01: the file is a zip archive with the parts of a Word document', async () => {
    const files = await archive()
    expect(Object.keys(files)).toEqual(expect.arrayContaining(['[Content_Types].xml', 'word/document.xml']))
    expect(strFromU8(files['word/document.xml'])).toMatch(/^<\?xml/)
  })

  it('LDOCX.02: the document holds the full name, the code and each part', async () => {
    const xml = strFromU8((await archive())['word/document.xml'])
    for (const text of [
      'Komunikat organizatora', '3 Puchar Polski Weteranów', 'PPW3-2031-2032',
      'Termin i miejsce', 'Miastowo, ul. Testowa 15', 'Opłata startowa', '350 zł',
      'Zgłoszenia', '25 stycznia 2032', 'Płatność', 'Klub Testowy', 'Program', '[godz.]',
      'Zasady', '45 minut', 'Kontakt', 'Warto dopisać', '[logo organizatora]',
    ]) expect(xml, text).toContain(text)
  })

  it('LDOCX.03: the document holds three QR pictures, and a PNG file has the PNG signature', async () => {
    const files = await archive()
    const media = Object.keys(files).filter((f) => /^word\/media\/.*\.png$/.test(f))
    expect(media).toHaveLength(3)
    for (const f of media) expect(Array.from(files[f].slice(0, 8))).toEqual(PNG)
    const png = qrPngBytes('https://weteraniszermierki.pl/reg/?evt=87', 8)
    expect(Array.from(png.slice(0, 8))).toEqual(PNG)
    // IHDR: width = height = (29 squares + 2 × 4 of the quiet zone) × 8 pixels.
    const view = new DataView(png.buffer, png.byteOffset)
    expect(view.getUint32(16)).toBe(37 * 8)
    expect(view.getUint32(20)).toBe(37 * 8)
  })

  it('LDOCX.04: the document has one column, and an event with no entry list has two QR pictures', async () => {
    const xml = strFromU8((await archive())['word/document.xml'])
    expect(xml).not.toMatch(/<w:cols[^>]*w:num="[2-9]"/)
    const files = await archive({ ...EVENT, url_entry_list: null })
    expect(Object.keys(files).filter((f) => /^word\/media\/.*\.png$/.test(f))).toHaveLength(2)
  })

  it('LDOCX.05: no file imports the Word module or its library statically', () => {
    const files: string[] = []
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const p = join(dir, f)
        if (statSync(p).isDirectory()) walk(p)
        else if (/\.(ts|svelte|js)$/.test(f)) files.push(p)
      }
    }
    walk(SRC)
    const staticImport = /^\s*import\s(?!type\s)[^;]*?from\s+['"][^'"]*(lib\/letterDocx|\.\/letterDocx|docx)['"]/m
    const offenders = files
      .filter((f) => !/[\\/]lib[\\/]letterDocx\.ts$/.test(f))
      .filter((f) => staticImport.test(readFileSync(f, 'utf8')))
      .map((f) => relative(SRC, f))
    expect(offenders).toEqual([])
  })

  // Plan rev 4, T1 to T3 = A.
  it('LDOCX.06: the schedule table has three rows: sabre at 9:00, foil at 12:00, and no row with two weapons', async () => {
    const xml = strFromU8((await archive())['word/document.xml'])
    const text = xml.replace(/<\/w:tc>/g, '|').replace(/<\/w:tr>/g, '\n').replace(/<[^>]+>/g, '')
    expect(text).toContain('sobota 31.01|[godz.]|szpada|')
    expect(text).toContain('niedziela 1.02|9:00|szabla|')
    expect(text).toContain('niedziela 1.02|12:00|floret|')
    expect(text).not.toContain('floret, szabla')
    expect(xml).toContain('Propozycja, do potwierdzenia')
  })

  // The user, 21 Dec 2026, on the sheet (W1): "lets make the QR codes on SINGLE ROW
  // EACH, spread them vertically on the page and make the font of the description
  // bigger, as well as the QR images can be bigger".
  it('LDOCX.07: the QR codes are on their own page, one in each row, large, with a large label', async () => {
    const xml = strFromU8((await archive())['word/document.xml'])
    const paragraphs = xml.match(/<w:p>[\s\S]*?<\/w:p>|<w:p [\s\S]*?<\/w:p>/g) ?? []
    const withCode = paragraphs.filter((p) => p.includes('<w:drawing>'))
    expect(withCode).toHaveLength(3)
    // one QR code in each paragraph, and no QR code in a table
    for (const p of withCode) expect(p.match(/<w:drawing>/g)).toHaveLength(1)
    for (const t of xml.match(/<w:tbl>[\s\S]*?<\/w:tbl>/g) ?? []) expect(t).not.toContain('<w:drawing>')
    // the first QR code starts a new page; the two others do not
    expect(withCode.map((p) => p.includes('<w:pageBreakBefore/>'))).toEqual([true, false, false])
    // 220 pixels a side (58 mm), twice the first size
    for (const p of withCode) expect(p).toContain('cx="2095500" cy="2095500"')
    // the labels: 18 pt, bold, centred, each after its QR code
    for (const label of ['Zgłoszenia', 'Lista zgłoszonych', 'Dojazd']) {
      const para = paragraphs.find((p) => p.includes(`>${label}</w:t>`) && p.includes('<w:sz w:val="36"/>'))
      expect(para, label).toBeDefined()
      expect(para).toContain('<w:jc w:val="center"/>')
    }
    // the codes spread over the page: space above each one
    for (const p of withCode) expect(Number(/<w:spacing[^>]*w:before="(\d+)"/.exec(p)?.[1] ?? 0)).toBeGreaterThan(200)
    // two codes get more space than three
    const two = strFromU8((await archive({ ...EVENT, url_entry_list: null }))['word/document.xml'])
    const before = (x: string) => Number(/<w:pageBreakBefore\/>[\s\S]*?w:before="(\d+)"|w:before="(\d+)"[^>]*\/>\s*<w:pageBreakBefore\/>/.exec(x)?.slice(1).find(Boolean) ?? 0)
    expect(before(two)).toBeGreaterThan(before(xml))
  })

  // The user, 21 Dec 2026, about the part „Zgłoszenia” of the Word file: "do not give
  // the URLs as tekst. IT IS TOO FUCKING LONG instead add the urls as links to the
  // following bullet point text: link do rejestracji, link do listy zgłoszonych".
  it('LDOCX.08: the entries part has two bullets with link texts, and no address as text', async () => {
    const files = await archive()
    const xml = strFromU8(files['word/document.xml'])
    const rels = strFromU8(files['word/_rels/document.xml.rels'])
    const shown = (xml.match(/<w:t[^>]*>[^<]*<\/w:t>/g) ?? []).map((t) => t.replace(/<[^>]+>/g, ''))
    // no address stands in the text of the document
    expect(shown.filter((t) => /register\.html|https?:\/\/|example\.org/.test(t))).toEqual([])
    const paragraphs = xml.match(/<w:p>[\s\S]*?<\/w:p>|<w:p [\s\S]*?<\/w:p>/g) ?? []
    const target = (id: string) => new RegExp(`Id="${id}"[^>]*Target="([^"]+)"|Target="([^"]+)"[^>]*Id="${id}"`).exec(rels)?.slice(1).find(Boolean)
    const cases: [string, string][] = [
      ['link do rejestracji', `${PAGE}?event=PPW3-2031-2032`],
      ['link do listy zgłoszonych', `${PAGE}?event=PPW3-2031-2032&amp;view=list`],
    ]
    for (const [text, address] of cases) {
      const para = paragraphs.find((p) => p.includes(`>${text}</w:t>`))
      expect(para, text).toBeDefined()
      // a bullet point, and the text is a link to the address
      expect(para).toContain('<w:numPr>')
      const id = /<w:hyperlink [^>]*r:id="([^"]+)"/.exec(para!)?.[1]
      expect(target(id!), text).toBe(address)
    }
    // the last day and the line about the current date stay
    expect(xml).toContain('25 stycznia 2032')
    expect(xml).toContain('Aktualny termin: zawsze pod kodem QR lub linkiem.')
    // an event with no entry list has one bullet
    const one = strFromU8((await archive({ ...EVENT, url_entry_list: null }))['word/document.xml'])
    expect(one).toContain('>link do rejestracji</w:t>')
    expect(one).not.toContain('link do listy zgłoszonych')
  })
})

