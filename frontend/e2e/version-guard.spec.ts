// VERGUARD.E2E — the version guard in a real browser (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 8, decision D6).
//
// A small server sends each file with max-age=600, as github.io does. Each
// "release" replaces all the files of the site, as the Pages deploy does: a new
// main.js (the real src/lib/versionGuard.ts, bundled with esbuild, with its own
// build stamp), its own dashboard file Dash-<build>.js and version.json.
// The test proves what unit tests cannot: that the cache refresh beats max-age,
// that the reload then runs the new release, and that the move record survives
// the reload. The check of the Supabase session after the move is VERGUARD.11.
import { test, expect, type Page } from '@playwright/test'
import http from 'node:http'
import { mkdtempSync, mkdirSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const HERE = dirname(fileURLToPath(import.meta.url))
const GUARD = join(HERE, '..', 'src', 'lib', 'versionGuard.ts')
const A = 'aaaaaaa'
const B = 'bbbbbbb'
const C = 'ccccccc'

let site = ''
let server: http.Server
let base = ''

declare global {
  interface Window {
    release: { build: string; record: unknown }
    openDashboard: () => Promise<string>
    holdNow: () => void
    endHold: () => void
    lastResult?: string
  }
}

async function bundleFor(stamp: string, dash: string): Promise<string> {
  const entry = `
    import { versionGuard, startVersionGuard, takeMoveRecord } from ${JSON.stringify(GUARD)}
    window.release = { build: ${JSON.stringify(dash)}, record: takeMoveRecord() }
    versionGuard.setMoveContext(() => ({ view: 'admin_health', adminStart: 12345 }))
    let release = null
    window.holdNow = () => { release = versionGuard.hold() }
    window.endHold = () => { release && release() }
    window.openDashboard = async () => {
      if ((await versionGuard.check()) === 'moved') return 'moving'
      try {
        const file = './Dash-' + ${JSON.stringify(dash)} + '.js'
        const m = await import(file)
        return m.show()
      } catch {
        const r = await versionGuard.moveAfterFailure()
        return r === 'moved' ? 'moving' : 'failed:' + r
      }
    }
    startVersionGuard()
  `
  const out = await build({
    stdin: { contents: entry, resolveDir: HERE, loader: 'ts' },
    bundle: true, write: false, format: 'esm', target: 'es2020', logLevel: 'silent',
    define: { __SPWS_BUILD__: JSON.stringify(stamp) },
  })
  return out.outputFiles[0].text
}

/** A release replaces all the files of the site, as the Pages deploy does. */
async function release(dash: string, options: { stamp?: string; version?: string } = {}) {
  rmSync(site, { recursive: true, force: true })
  mkdirSync(join(site, 'assets'), { recursive: true })
  writeFileSync(join(site, 'index.html'), '<!doctype html><title>t</title><script type="module" src="./assets/main.js"></script>')
  writeFileSync(join(site, 'assets', 'main.js'), await bundleFor(options.stamp ?? dash, dash))
  writeFileSync(join(site, 'assets', `Dash-${dash}.js`), `export function show() { return 'dashboard ${dash}' }\n`)
  writeFileSync(join(site, 'version.json'), JSON.stringify({ build: options.version ?? dash }))
}

async function openAt(page: Page, dash: string) {
  await page.goto(`${base}/index.html`)
  await page.waitForFunction((d) => window.release?.build === d, dash)
}

/** Starts an action that can reload the page, and waits for the page of the given release. */
async function expectMoveTo(page: Page, action: () => Promise<unknown>, dash: string) {
  const loaded = page.waitForEvent('load')
  await action()
  await loaded
  await page.waitForFunction((d) => window.release?.build === d, dash)
}

test.beforeAll(async () => {
  site = mkdtempSync(join(tmpdir(), 'verguard-e2e-'))
  server = http.createServer((req, res) => {
    const file = join(site, decodeURIComponent((req.url ?? '/').split('?')[0]))
    if (!file.startsWith(site) || !existsSync(file) || file.endsWith('/')) { res.writeHead(404); res.end(); return }
    const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.json') ? 'application/json' : 'text/html'
    res.writeHead(200, { 'content-type': type, 'cache-control': 'max-age=600' })
    res.end(readFileSync(file))
  })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', () => done()))
  const address = server.address()
  base = `http://127.0.0.1:${typeof address === 'object' && address ? address.port : 0}`
})

test.afterAll(async () => {
  await new Promise<void>((done) => server.close(() => done()))
  rmSync(site, { recursive: true, force: true })
})

test('P1: with no guard (stamp dev), an open page meets the deleted dashboard file of its release', async ({ page }) => {
  await release(A, { stamp: 'dev' })
  await openAt(page, A)
  await release(B, { stamp: 'dev' })
  expect(await page.evaluate(() => window.openDashboard())).toBe('failed:off')
})

test('the check before the dashboard moves an old page to the new release past max-age, and the move record survives the reload', async ({ page }) => {
  await release(A)
  await openAt(page, A)
  await release(B)
  await expectMoveTo(page, () => page.evaluate(() => { void window.openDashboard() }), B)
  expect(await page.evaluate(() => window.release.record)).toEqual(
    expect.objectContaining({ build: B, view: 'admin_health', adminStart: 12345 }),
  )
  expect(await page.evaluate(() => window.openDashboard())).toBe(`dashboard ${B}`)
})

test('a tab that is visible again moves to the new release', async ({ page }) => {
  await release(A)
  await openAt(page, A)
  await release(C)
  await expectMoveTo(page, () => page.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')) }), C)
})

test('a hold delays the move to the next check after the hold ends', async ({ page }) => {
  await release(A)
  await openAt(page, A)
  await page.evaluate(() => window.holdNow())
  await release(B)
  await page.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')) })
  await page.waitForTimeout(500)
  expect(await page.evaluate(() => window.release.build)).toBe(A)
  await page.evaluate(() => window.endHold())
  await expectMoveTo(page, () => page.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')) }), B)
})

test('a failed import moves the page, and a second move to the same build within 2 minutes stops', async ({ page }) => {
  // version.json still names A, but the dashboard file of A is gone (a cache of the server lags).
  await release(A)
  await openAt(page, A)
  await release(B, { stamp: A, version: A })
  rmSync(join(site, 'assets', `Dash-${B}.js`))
  await expectMoveTo(page, () => page.evaluate(() => { void window.openDashboard() }), B)
  expect(await page.evaluate(() => window.openDashboard())).toBe('failed:stopped')
})
