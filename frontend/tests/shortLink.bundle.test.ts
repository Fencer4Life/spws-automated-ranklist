// @vitest-environment node
// SLINK.11 — the size guards of the short links (FR-200, FR-201; plan
// doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html, rev 4).
// They read the code and the bundle, not the DOM. esbuild runs only in the node environment.
//
//   - The script of a Short page is small, and imports nothing, so it shares no
//     chunk with main.ce.js and a phone loads it fast.
//   - No file imports the QR module statically: only a click on „Kod QR” loads
//     it, so a visitor of the public pages never downloads the QR library.
import { describe, it, expect } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { gzipSync } from 'node:zlib'
import { build } from 'esbuild'

const SRC = join(__dirname, '..', 'src')
const SHORT_PAGE_LIMIT_BYTES = 2048 // compressed

describe('SLINK.11 — the size guards of the short links', () => {
  it('SLINK.11: the script of a Short page imports nothing and is at most 2 kB compressed', async () => {
    const source = readFileSync(join(SRC, 'short-link.ts'), 'utf8')
    expect(source).not.toMatch(/^\s*import\s/m)
    const out = await build({
      entryPoints: [join(SRC, 'short-link.ts')],
      bundle: true,
      minify: true,
      format: 'esm',
      write: false,
      target: 'es2020',
      logLevel: 'silent',
    })
    const gz = gzipSync(out.outputFiles[0].contents, { level: 9 }).length
    expect(gz).toBeLessThanOrEqual(SHORT_PAGE_LIMIT_BYTES)
  })

  it('SLINK.11: no file imports the QR module statically; only a dynamic import loads it', () => {
    const files: string[] = []
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const p = join(dir, f)
        if (statSync(p).isDirectory()) walk(p)
        else if (/\.(ts|svelte|js)$/.test(f)) files.push(p)
      }
    }
    walk(SRC)
    const staticQr = /^\s*import\s[^;]*?from\s+['"][^'"]*(lib\/qrCode|qrcode-generator)['"]/m
    const offenders = files
      .filter((f) => !/[\\/]lib[\\/]qrCode\.ts$/.test(f))
      .filter((f) => staticQr.test(readFileSync(f, 'utf8')))
      .map((f) => relative(SRC, f))
    expect(offenders).toEqual([])
  })
})
