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
import { zlibSync } from 'fflate'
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

/** The file name of a QR code: <event code>-<reg|lst|map>.<png|svg>. `map` is the place (FR-203). */
export function qrFileName(code: string, kind: 'reg' | 'lst' | 'map', ext: 'png' | 'svg'): string {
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

/** The file name of the picture for a post: <event code>-post.png. */
export function postPictureFileName(code: string): string {
  return `${code}-post.png`
}

/**
 * One picture for a post in social media (FR-206; plan rev 4, F6 = A): the event
 * name, then the QR codes next to each other, each with its label below. White
 * ground, so it prints too. Needs a canvas (a browser, not jsdom).
 */
export async function postQrPngBlob(title: string, codes: { label: string; link: string }[]): Promise<Blob> {
  const scale = 10
  const gap = 60
  const pad = 50
  const matrices = codes.map((c) => qrMatrix(c.link))
  const sides = matrices.map((m) => (m.length + 2 * QUIET_ZONE) * scale)
  const side = Math.max(...sides, 0)
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(2 * pad + codes.length * side + (codes.length - 1) * gap, 900)
  const top = pad + 80
  canvas.height = top + side + 70 + pad
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('This browser cannot draw a PNG file.')
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#000'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'top'
  const fit = (text: string, width: number) => {
    let shown = text
    while (shown.length > 1 && ctx.measureText(shown).width > width) shown = shown.slice(0, -2) + '…'
    return shown
  }
  const sans = 'system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif'
  ctx.font = `bold 44px ${sans}`
  ctx.fillText(fit(title, canvas.width - 2 * pad), canvas.width / 2, pad)
  const row = codes.length * side + (codes.length - 1) * gap
  const drawn: [number, string][] = []
  matrices.forEach((m, i) => {
    const left = (canvas.width - row) / 2 + i * (side + gap) + (side - sides[i]) / 2
    m.forEach((line, r) => line.forEach((dark, c) => {
      if (dark) ctx.fillRect(left + (c + QUIET_ZONE) * scale, top + (r + QUIET_ZONE) * scale, scale, scale)
    }))
    drawn.push([left + sides[i] / 2, codes[i].label])
  })
  ctx.font = `bold 32px ${sans}`
  for (const [x, label] of drawn) ctx.fillText(fit(label, side + gap - 10), x, top + side + 14)
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('This browser cannot draw a PNG file.'))), 'image/png')
  })
}

const CRC_TABLE = (() => {
  const table = new Uint32Array(256)
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    table[n] = c >>> 0
  }
  return table
})()

function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff
  for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}

function pngChunk(type: string, data: Uint8Array): Uint8Array {
  const out = new Uint8Array(12 + data.length)
  const view = new DataView(out.buffer)
  view.setUint32(0, data.length)
  for (let i = 0; i < 4; i++) out[4 + i] = type.charCodeAt(i)
  out.set(data, 8)
  view.setUint32(8 + data.length, crc32(out.subarray(4, 8 + data.length)))
  return out
}

/**
 * The QR code as the bytes of a PNG file, with the quiet zone and no caption
 * (FR-203). It needs no canvas, so the Word file and the copy of a picture work in
 * each browser and in a test. One grey byte for each pixel; `scale` pixels a square.
 */
export function qrPngBytes(text: string, scale = 8): Uint8Array {
  const m = qrMatrix(text)
  const squares = m.length + 2 * QUIET_ZONE
  const side = squares * scale
  const raw = new Uint8Array((side + 1) * side).fill(255)
  for (let y = 0; y < side; y++) {
    raw[y * (side + 1)] = 0 // the filter byte of the row: none
    const r = Math.floor(y / scale) - QUIET_ZONE
    if (r < 0 || r >= m.length) continue
    for (let x = 0; x < side; x++) {
      const c = Math.floor(x / scale) - QUIET_ZONE
      if (c >= 0 && c < m.length && m[r][c]) raw[y * (side + 1) + 1 + x] = 0
    }
  }
  const header = new Uint8Array(13)
  const view = new DataView(header.buffer)
  view.setUint32(0, side)
  view.setUint32(4, side)
  header[8] = 8 // bit depth
  header[9] = 0 // colour type: grey
  const chunks = [
    new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', header),
    pngChunk('IDAT', zlibSync(raw, { level: 9 })),
    pngChunk('IEND', new Uint8Array(0)),
  ]
  const png = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0))
  let at = 0
  for (const c of chunks) { png.set(c, at); at += c.length }
  return png
}
