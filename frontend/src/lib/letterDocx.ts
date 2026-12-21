// FR-203 — the Word file of the invitation letter (plan
// doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2, signed
// 21 Dec 2026; decision P2 A: the library `docx`, MIT).
//
// The file is a proposal that the organizer changes freely. It is a plain Word
// document: headings, paragraphs, two tables and the QR pictures, in one column,
// so Word, LibreOffice and Pages open it the same. A grey text in square
// brackets is a place for the organizer.
//
// The Parts page loads this module at the first tap on the Word button. No file
// imports it statically, so a visitor never downloads the library (LDOCX.05).

import {
  AlignmentType, BorderStyle, Document, ExternalHyperlink, Footer, ImageRun, Packer, Paragraph,
  Table, TableCell, TableRow, TextRun, WidthType,
} from 'docx'
import { tIn, type Locale } from './locale.svelte'
import {
  eventFullName, feeLines, letterParts, letterWeapons, scheduleRows, weaponName,
  type LetterEvent, type LetterLinks, type LetterPart,
} from './letterContent'
import { qrPngBytes } from './qrCode'

const ACCENT = '12467E'
const GREY = '8A93A0'
/** The side of a QR code in the Word file, in pixels: 220 pixels are 58 mm on paper. */
const QR_SIDE = 220
/** The height of a label line of 18 pt with its space, in twentieths of a point. */
const QR_LABEL_HEIGHT = 620
/** The height of an A4 page that the QR codes can use, in twentieths of a point. */
const QR_PAGE_HEIGHT = 13000

const grey = (text: string) => new TextRun({ text, color: GREY })

function heading(text: string): Paragraph {
  return new Paragraph({
    spacing: { before: 240, after: 60 },
    children: [new TextRun({ text, allCaps: true, bold: true, color: ACCENT, size: 18 })],
  })
}

function lines(texts: string[]): Paragraph[] {
  return texts.filter((l) => l !== '').map((l) => new Paragraph({ children: [new TextRun(l)] }))
}

function link(label: string, url: string, bullet = false): Paragraph {
  return new Paragraph({
    ...(bullet ? { bullet: { level: 0 } } : {}),
    children: [new ExternalHyperlink({ link: url, children: [new TextRun({ text: label, style: 'Hyperlink' })] })],
  })
}

const BORDER = { style: BorderStyle.SINGLE, size: 4, color: 'D5DAE2' }
const BORDERS = { top: BORDER, bottom: BORDER, left: BORDER, right: BORDER }

function table(rows: (string | TextRun)[][], widths: number[]): Table {
  return new Table({
    width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
    columnWidths: widths,
    rows: rows.map((cells) => new TableRow({
      children: cells.map((cell, i) => new TableCell({
        width: { size: widths[i], type: WidthType.DXA },
        borders: BORDERS,
        margins: { top: 60, bottom: 60, left: 100, right: 100 },
        children: [new Paragraph({ children: [typeof cell === 'string' ? new TextRun(cell) : cell] })],
      })),
    })),
  })
}

/** The lines of a text part without its title: the title is the heading of the section. */
const body = (part: LetterPart | undefined) => (part ? part.text.split('\n').slice(1) : [])

/**
 * The Word file as bytes. `logo` is the SPWS logo as a PNG file (public/SPWS-logo.png,
 * 1729 × 390 pixels; the footer draws it at that ratio). With no logo the
 * footer has the name of the association as text.
 */
export async function buildLetterDocx(
  event: LetterEvent,
  links: LetterLinks,
  locale: Locale,
  opts: { logo?: Uint8Array } = {},
): Promise<Uint8Array> {
  const tr = (key: string, vars?: Record<string, string | number>) => tIn(locale, key, vars)
  const name = eventFullName(event.txt_code, event.txt_name, locale)
  const parts = letterParts(event, links, locale)
  const part = (id: string) => parts.find((p) => p.id === id)
  const weapons = letterWeapons(event).map((w) => weaponName(w, locale)).join(' · ')
  const children: (Paragraph | Table)[] = []

  children.push(
    new Paragraph({ children: [grey(tr('letter_docx_logo'))] }),
    new Paragraph({
      spacing: { before: 120 },
      children: [new TextRun({ text: tr('letter_title'), allCaps: true, bold: true, color: ACCENT, size: 18 })],
    }),
    new Paragraph({ children: [new TextRun({ text: name, bold: true, size: 40 })] }),
    new Paragraph({
      spacing: { after: 200 },
      border: { bottom: { style: BorderStyle.SINGLE, size: 12, color: ACCENT, space: 6 } },
      children: [new TextRun({ text: `${event.txt_code}  ·  ${weapons}`, color: '55606F', size: 18 })],
    }),
    new Paragraph({ children: [new TextRun(tr('letter_docx_greeting', { name }))] }),
    heading(tr('letter_docx_organizers')),
    new Paragraph({ children: [new TextRun(tr('letter_docx_spws'))] }),
    new Paragraph({ children: [grey(tr('letter_docx_club'))] }),
  )

  const whenWhere = part('when-where')
  if (whenWhere) {
    children.push(heading(whenWhere.title))
    children.push(...lines(body(whenWhere).filter((l) => l !== links.map)))
    if (links.map) children.push(link(tr('letter_map_show'), links.map))
  }

  // One row for each line of the proposal. A proposed start time is black text; the
  // place „[godz.]” is grey, as each other place that the organizer fills.
  const schedule = scheduleRows(event, locale)
  const schedulePart = part('schedule')
  if (schedulePart && schedule.length > 0) {
    children.push(heading(schedulePart.title))
    children.push(new Paragraph({ children: [grey(tr('letter_docx_schedule_note'))] }))
    const rows = schedule.map((row) => [
      row.day,
      row.fixed ? new TextRun(row.time) : grey(row.time),
      new TextRun({ text: row.weapons, bold: true }),
    ])
    children.push(table(rows, [2600, 1400, 5000]))
  }

  const rules = part('rules')
  if (rules) children.push(heading(rules.title), ...lines(body(rules)))

  const entries = part('entries')
  if (entries) {
    children.push(heading(entries.title))
    const deadline = body(entries)[0]
    if (event.dt_registration_deadline) {
      children.push(new Paragraph({ children: [new TextRun({ text: deadline, bold: true })] }))
    }
    // Two bullets with a link text each. The address is not text of the letter: it
    // is too long (the user, 21 Dec 2026). The QR codes carry it on paper.
    if (links.registration) children.push(link(tr('letter_docx_link_reg'), links.registration, true))
    if (links.entryList) children.push(link(tr('letter_docx_link_lst'), links.entryList, true))
    if (links.registration) children.push(new Paragraph({ children: [new TextRun(tr('letter_entries_current'))] }))
  }

  const fees = feeLines(event, locale)
  const fee = part('fee')
  if (fee && fees.length > 0) {
    children.push(heading(fee.title))
    children.push(table(fees.map((f) => [f.label, new TextRun({ text: f.amount, bold: true })]), [2600, 2400]))
  }

  const payment = part('payment')
  if (payment) children.push(heading(payment.title), ...lines(body(payment)))

  children.push(
    heading(tr('letter_docx_contact')),
    new Paragraph({ children: [grey(tr('letter_docx_contact_ph'))] }),
    heading(tr('letter_docx_ideas')),
    new Paragraph({ children: [grey(tr('letter_docx_ideas_list'))] }),
  )

  const codes = ([
    ['letter_docx_qr_reg', links.registration],
    ['letter_docx_qr_lst', links.entryList],
    ['letter_docx_qr_map', links.map],
  ] as const).filter(([, url]) => url !== '')
  // The QR codes have their own page: one code in each row, large, with a large
  // label, and the same space above each one (the user, 21 Dec 2026: "SINGLE ROW
  // EACH, spread them vertically on the page"). The organizer can cut the page.
  if (codes.length > 0) {
    const block = QR_SIDE * 15 + QR_LABEL_HEIGHT
    const space = Math.max(240, Math.floor((QR_PAGE_HEIGHT - codes.length * block) / (codes.length + 1)))
    codes.forEach(([key, url], i) => {
      children.push(
        new Paragraph({
          alignment: AlignmentType.CENTER,
          pageBreakBefore: i === 0,
          keepNext: true,
          spacing: { before: space, after: 80 },
          children: [new ImageRun({ type: 'png', data: qrPngBytes(url, 12), transformation: { width: QR_SIDE, height: QR_SIDE } })],
        }),
        new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: tr(key), bold: true, size: 36 })] }),
      )
    })
  }

  const footer = new Footer({
    children: [new Paragraph({
      children: [
        opts.logo
          ? new ImageRun({ type: 'png', data: opts.logo, transformation: { width: 111, height: 25 } })
          : new TextRun({ text: 'SPWS', bold: true, color: 'B3261E' }),
        new TextRun({ text: `     ${tr('letter_docx_sponsors')}`, color: GREY, size: 16 }),
      ],
    })],
  })

  const doc = new Document({
    title: name,
    styles: { default: { document: { run: { font: 'Calibri', size: 22 } } } },
    sections: [{
      properties: { page: { margin: { top: 1000, bottom: 1000, left: 1100, right: 1100 } } },
      footers: { default: footer },
      children,
    }],
  })
  return new Uint8Array(await Packer.toArrayBuffer(doc))
}

/** The file name of the Word file: <event code>-komunikat.docx. */
export function letterDocxName(code: string): string {
  return `${code}-komunikat.docx`
}
