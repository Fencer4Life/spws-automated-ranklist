// QRC.* — the QR codes of the short links (plan
// doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html, rev 4).
// jsQR reads each QR code back, as a phone camera does, and the test compares the
// text with the link. Each event ID in this file is invented.
import { describe, it, expect, vi, afterEach } from 'vitest'
import jsQR from 'jsqr'
import { qrMatrix, qrSvg, QUIET_ZONE, pngCaption, qrFileName } from '../src/lib/qrCode'
import { shortRegistrationLink, shortEntryListLink } from '../src/lib/shortLink'

// Draw a matrix of squares as RGBA pixels: a quiet zone of 4 squares, 6 pixels a square.
function pixels(m: boolean[][], scale = 6) {
  const n = m.length + 2 * QUIET_ZONE
  const size = n * scale
  const data = new Uint8ClampedArray(size * size * 4).fill(255)
  m.forEach((row, r) => row.forEach((dark, c) => {
    if (!dark) return
    for (let y = 0; y < scale; y++) for (let x = 0; x < scale; x++) {
      const i = (((r + QUIET_ZONE) * scale + y) * size + (c + QUIET_ZONE) * scale + x) * 4
      data[i] = data[i + 1] = data[i + 2] = 0
    }
  }))
  return { data, size }
}

function read(m: boolean[][]): string | null {
  const { data, size } = pixels(m)
  return jsQR(data, size, size)?.data ?? null
}

// Read the squares back out of the SVG path: each square is "M{x} {y}h1v1h-1z".
function matrixOfSvg(svg: string): boolean[][] {
  const view = /viewBox="0 0 (\d+) \1"/.exec(svg)
  expect(view).not.toBeNull()
  const n = Number(view![1]) - 2 * QUIET_ZONE
  const m = Array.from({ length: n }, () => Array<boolean>(n).fill(false))
  for (const [, x, y] of svg.matchAll(/M(\d+) (\d+)h1v1h-1z/g)) {
    m[Number(y) - QUIET_ZONE][Number(x) - QUIET_ZONE] = true
  }
  return m
}

describe('QRC — the QR code of a short link', () => {
  afterEach(() => vi.restoreAllMocks())

  it('QRC.01: jsQR reads the QR code of the form link as the form link', () => {
    const link = shortRegistrationLink(87)
    expect(read(qrMatrix(link))).toBe(link)
  })

  it('QRC.01: the link of 41 characters gives a QR code of version 3 (29 × 29 squares)', () => {
    expect(qrMatrix(shortRegistrationLink(87)).length).toBe(29)
  })

  it('QRC.02: jsQR reads the QR code of the entry list link as the entry list link', () => {
    const link = shortEntryListLink(87)
    expect(read(qrMatrix(link))).toBe(link)
  })

  it('QRC.03: the QR maker sends no network request', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const xhrSpy = vi.spyOn(XMLHttpRequest.prototype, 'open')
    qrMatrix(shortRegistrationLink(87))
    qrSvg(shortEntryListLink(87))
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(xhrSpy).not.toHaveBeenCalled()
  })

  it('QRC.05: jsQR reads the SVG file as the short link', () => {
    const link = shortEntryListLink(87)
    const svg = qrSvg(link)
    expect(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true)
    expect(read(matrixOfSvg(svg))).toBe(link)
  })

  it('QRC.04: the PNG file name and the three lines under the QR code', () => {
    expect(qrFileName('TEST1-2030-2031', 'reg', 'png')).toBe('TEST1-2030-2031-reg.png')
    expect(qrFileName('TEST1-2030-2031', 'lst', 'svg')).toBe('TEST1-2030-2031-lst.svg')
    expect(pngCaption('TEST1-2030-2031', 'Puchar Testowy', shortRegistrationLink(87))).toEqual([
      'TEST1-2030-2031',
      'Puchar Testowy',
      'weteraniszermierki.pl/reg/?evt=87',
    ])
  })
})
