// N1 of doc/plans/playwright-in-ci-brainstorm-2026-12-09.html: the version guard of
// the REAL bundle (ADR-127). VERGUARD.E2E (version-guard.spec.ts) bundles the guard
// alone; this test builds main.ce.js two times, with two build stamps, as the
// Release does, and serves each build with max-age=600, as github.io does.
// A release replaces all the files of the site and writes version.json.
//
// N1.1 an open public page moves to the second build, past the browser cache.
// N1.2 an open drilldown window holds the move (holdMove), and the page moves
//      at the next check after the window closes.
//
// The admin path (the Health dashboard after a move) needs a signed-in admin
// session with a second factor. It stays with VERGUARD.10 and VERGUARD.E2E.

import { test, expect, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import http from 'node:http'
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const FRONTEND = join(dirname(fileURLToPath(import.meta.url)), '..')
// Invented commits.
const A = 'a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1'
const B = 'b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2'

let work = ''
let site = ''
let server: http.Server
let base = ''

function buildWithStamp(stamp: string): string {
  const out = join(work, `build-${stamp.slice(0, 7)}`)
  execFileSync('npx', ['vite', 'build', '--config', 'vite.config.ce.ts', '--outDir', out, '--emptyOutDir', '--logLevel', 'error'], {
    cwd: FRONTEND,
    env: { ...process.env, SPWS_BUILD: stamp },
    stdio: 'pipe',
  })
  return out
}

/** A release replaces all the files of the site and writes version.json, as the Release does. */
function release(stamp: string) {
  rmSync(site, { recursive: true, force: true })
  cpSync(join(work, `build-${stamp.slice(0, 7)}`), site, { recursive: true })
  writeFileSync(join(site, 'version.json'), JSON.stringify({ build: stamp }) + '\n')
}

/** The build stamp of the main.ce.js that the page loaded last. */
function trackBundle(page: Page): () => string {
  let last = ''
  page.on('response', async (r) => {
    if (!r.url().endsWith('/assets/main.ce.js')) return
    const body = await r.text().catch(() => '')
    last = body.includes(A) ? A : body.includes(B) ? B : 'unknown'
  })
  return () => last
}

const rows = (page: Page) => page.locator('spws-ranklist tr[data-tm="row-open-drilldown"]')
const dialog = (page: Page) => page.locator('spws-ranklist [role="dialog"]')
const becomeVisible = (page: Page) =>
  page.evaluate(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })

test.beforeAll(async () => {
  work = mkdtempSync(join(tmpdir(), 'n1-real-bundle-'))
  site = join(work, 'site')
  buildWithStamp(A)
  buildWithStamp(B)
  server = http.createServer((req, res) => {
    const file = join(site, decodeURIComponent((req.url ?? '/').split('?')[0]))
    if (!file.startsWith(site) || !existsSync(file) || file.endsWith('/')) {
      res.writeHead(404)
      res.end()
      return
    }
    const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.json') ? 'application/json'
      : file.endsWith('.png') ? 'image/png' : file.endsWith('.svg') ? 'image/svg+xml' : 'text/html'
    res.writeHead(200, { 'content-type': type, 'cache-control': 'max-age=600' })
    res.end(readFileSync(file))
  })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', () => done()))
  const address = server.address()
  base = `http://127.0.0.1:${typeof address === 'object' && address ? address.port : 0}`
})

test.afterAll(async () => {
  await new Promise<void>((done) => server.close(() => done()))
  rmSync(work, { recursive: true, force: true })
})

test('N1.1 an open public page moves to the second build, past max-age', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const bundle = trackBundle(page)
  release(A)
  await page.goto(`${base}/index.ce.html`)
  await expect(rows(page).first()).toBeVisible()
  expect(bundle()).toBe(A)

  release(B)
  const moved = page.waitForEvent('load')
  await becomeVisible(page)
  await moved
  await expect(rows(page).first()).toBeVisible()
  expect(bundle(), 'the page runs the second build after the move').toBe(B)
  expect(errors).toEqual([])
})

test('N1.2 an open drilldown window holds the move until it closes', async ({ page }) => {
  const bundle = trackBundle(page)
  release(A)
  await page.goto(`${base}/index.ce.html`)
  await rows(page).first().click()
  await expect(dialog(page)).toBeVisible()

  release(B)
  let reloads = 0
  page.on('load', () => { reloads += 1 })
  await becomeVisible(page)
  await page.waitForTimeout(1500)
  expect(reloads, 'the page stays while the window is open').toBe(0)
  await expect(dialog(page)).toBeVisible()
  expect(bundle()).toBe(A)

  await dialog(page).locator('button[data-tm="close"]').click()
  await expect(dialog(page)).toHaveCount(0)
  const moved = page.waitForEvent('load')
  await becomeVisible(page)
  await moved
  await expect(rows(page).first()).toBeVisible()
  expect(bundle()).toBe(B)
})
