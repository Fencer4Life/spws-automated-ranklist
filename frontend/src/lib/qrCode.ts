// FR-201 — the QR codes of the short links (plan
// doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html, rev 4).
//
// The admin's browser makes each QR code with qrcode-generator (MIT, no
// dependencies, version pinned in package-lock.json). No step sends a request:
// there is no outside QR service, no account and no tracking (QRC.03).
// The QR code holds the short link itself (a static code), so it never expires.
//
// Error correction level M. A link of 41 characters gives version 3 (29 × 29).
import qrcode from 'qrcode-generator'
import { linkText } from './shortLink'

/** The white border around a QR code, in squares. The QR standard asks for 4. */
export const QUIET_ZONE = 4

/** The squares of the QR code of a text: true is a dark square. */
export function qrMatrix(text: string): boolean[][] {
  const qr = qrcode(0, 'M')
  qr.addData(text, 'Byte')
  qr.make()
  const n = qr.getModuleCount()
  return Array.from({ length: n }, (_, r) => Array.from({ length: n }, (_, c) => qr.isDark(r, c)))
}

/** The QR code as an SVG file: one 1 × 1 square for each dark square, with the quiet zone. */
export function qrSvg(text: string): string {
  const m = qrMatrix(text)
  const size = m.length + 2 * QUIET_ZONE
  let path = ''
  m.forEach((row, r) => row.forEach((dark, c) => {
    if (dark) path += `M${c + QUIET_ZONE} ${r + QUIET_ZONE}h1v1h-1z`
  }))
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" shape-rendering="crispEdges">` +
    `<rect width="${size}" height="${size}" fill="#fff"/><path fill="#000" d="${path}"/></svg>`
}

/** The three lines under the QR code in the PNG file: event code, event name, link text. */
export function pngCaption(code: string, name: string, link: string): string[] {
  return [code, name, linkText(link)].filter((line) => line !== '')
}

/** The file name of a QR code: <event code>-<reg|lst>.<png|svg>. */
export function qrFileName(code: string, kind: 'reg' | 'lst', ext: 'png' | 'svg'): string {
  return `${code}-${kind}.${ext}`
}

/**
 * The QR code as a PNG file, with the caption lines under it. 12 pixels a square,
 * so a print of 10 cm is sharp. Needs a canvas (a browser, not jsdom).
 */
export async function qrPngBlob(text: string, caption: string[]): Promise<Blob> {
  const m = qrMatrix(text)
  const scale = 12
  const side = (m.length + 2 * QUIET_ZONE) * scale
  const lineHeight = 34
  const canvas = document.createElement('canvas')
  canvas.width = side
  canvas.height = side + caption.length * lineHeight + 16
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('This browser cannot draw a PNG file.')
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#000'
  m.forEach((row, r) => row.forEach((dark, c) => {
    if (dark) ctx.fillRect((c + QUIET_ZONE) * scale, (r + QUIET_ZONE) * scale, scale, scale)
  }))
  ctx.textAlign = 'center'
  ctx.textBaseline = 'top'
  caption.forEach((line, i) => {
    ctx.font = `${i === 0 ? 'bold ' : ''}22px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif`
    let shown = line
    while (shown.length > 1 && ctx.measureText(shown).width > side - 24) shown = shown.slice(0, -2) + '…'
    ctx.fillText(shown, side / 2, side + i * lineHeight)
  })
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('This browser cannot draw a PNG file.'))), 'image/png')
  })
}
