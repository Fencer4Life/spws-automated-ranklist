// @vitest-environment node
// TMPERF.06–TMPERF.07 — the guards G5 and G6 of the Telemetry module, which read
// the code and the bundle, not the DOM. esbuild runs only in the node environment.
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 3.
import { describe, it, expect } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { gzipSync } from 'node:zlib'
import { build } from 'esbuild'

const SRC = join(__dirname, '..', 'src')
const BUNDLE_LIMIT_BYTES = 3072 // G5: 3 kB compressed

describe('the size guards of the Telemetry module', () => {
  it('TMPERF.06 G5: the module adds at most 3 kB compressed to the public bundle', async () => {
    const out = await build({
      // What a public form loads: the attachment, and the read counts of a page of text.
      entryPoints: [join(SRC, 'lib', 'telemetry', 'page.ts')],
      bundle: true,
      minify: true,
      format: 'esm',
      write: false,
      target: 'es2022',
      logLevel: 'silent',
    })
    const gz = gzipSync(out.outputFiles[0].contents, { level: 9 }).length
    expect(gz).toBeLessThanOrEqual(BUNDLE_LIMIT_BYTES)
  })

  it('TMPERF.07 G6: no public file imports the dashboard code statically; only a dynamic import loads it', () => {
    const files: string[] = []
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const p = join(dir, f)
        if (statSync(p).isDirectory()) walk(p)
        else if (/\.(ts|svelte|js)$/.test(f)) files.push(p)
      }
    }
    walk(SRC)
    const staticHealth = /^\s*import\s[^;]*?from\s+['"][^'"]*(components\/health|lib\/health)\b[^'"]*['"]/m
    const offenders = files
      .filter((f) => !/[\\/](components|lib)[\\/]health[\\/]/.test(f))
      .filter((f) => staticHealth.test(readFileSync(f, 'utf8')))
      .map((f) => relative(SRC, f))
    expect(offenders).toEqual([])
  })
})
