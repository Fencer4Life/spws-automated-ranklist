/// <reference types="node" />
// LIVE.01-05: the public pages of CERT and PROD work after a release.
// Plan doc/plans/playwright-in-ci-brainstorm-2026-12-09.html, P4 B and P7 A.
// The test reads only. It never sends a form, and it stops each telemetry request.

import { test, expect, type Locator, type Page } from '@playwright/test'
import { blockTelemetry } from './telemetry-block.ts'

const LIVE_SHA = process.env.LIVE_SHA ?? ''
const PHASE = process.env.LIVE_PHASE ?? 'before-prod'
if (!/^[0-9a-f]{40}$/.test(LIVE_SHA)) throw new Error('LIVE_SHA must be the 40-character commit of the release')
if (PHASE !== 'before-prod' && PHASE !== 'after-prod') throw new Error(`LIVE_PHASE ${PHASE}: before-prod or after-prod`)

const GITHUB_IO = 'https://fencer4life.github.io/spws-automated-ranklist/'
const WORDPRESS = 'https://weteraniszermierki.pl/'

interface LivePage {
  name: string
  url: string
  /** The database that the page reads (ADR-109: github.io is CERT, register.html is PROD). */
  database: 'CERT' | 'PROD'
  /** The page loads the bundle of the release, so it holds the build stamp. */
  bundle: boolean
  /** The page sends telemetry counts when it closes (a form with data-tm names). */
  telemetry: boolean
  /** What the page shows when its data arrived. */
  content: (page: Page) => Locator
}

const frameRows = (page: Page) => page.frameLocator('spws-document iframe').locator('tbody tr')

const PAGES: LivePage[] = [
  { name: 'CERT app', url: GITHUB_IO, database: 'CERT', bundle: true, telemetry: true,
    content: (p) => p.locator('tbody tr') },
  { name: 'CERT calculator', url: `${GITHUB_IO}kalkulator-punktow.html`, database: 'CERT', bundle: false,
    telemetry: false, content: (p) => p.locator('tbody tr') },
  { name: 'CERT scoring table', url: `${GITHUB_IO}tabela-punktacji.html`, database: 'CERT', bundle: false,
    telemetry: false, content: (p) => p.locator('tbody tr') },
  { name: 'PROD registration page', url: `${GITHUB_IO}register.html`, database: 'PROD', bundle: true,
    telemetry: false, content: (p) => p.locator('spws-registration button') },
  { name: 'PROD ranklist', url: `${WORDPRESS}ranking/`, database: 'PROD', bundle: true, telemetry: true,
    content: (p) => p.locator('spws-ranklist tbody tr') },
  { name: 'PROD calendar', url: `${WORDPRESS}znajdz-zawody/`, database: 'PROD', bundle: true, telemetry: true,
    content: (p) => p.locator('spws-calendar [data-tm="event-card"]') },
  { name: 'PROD calculator', url: `${WORDPRESS}kalkulator-punktow/`, database: 'PROD', bundle: true,
    telemetry: false, content: frameRows },
  { name: 'PROD scoring table', url: `${WORDPRESS}tabela-punktacji/`, database: 'PROD', bundle: true,
    telemetry: false, content: frameRows },
]

// Check 2 runs after the PROD deploy: only the PROD pages changed.
const SELECTED = PHASE === 'after-prod' ? PAGES.filter((p) => p.database === 'PROD') : PAGES

// LIVE.01: github.io serves the release. The CDN can serve the old file for a
// short time after deploy-pages, so the test asks again for up to 5 minutes.
test.beforeAll(async ({ request }) => {
  test.setTimeout(330_000)
  const noCache = { headers: { 'Cache-Control': 'no-cache', Pragma: 'no-cache' } }
  await expect
    .poll(async () => (await (await request.get(`${GITHUB_IO}version.json`, noCache)).json()).build, {
      timeout: 300_000, intervals: [5_000, 10_000, 15_000],
    })
    .toBe(LIVE_SHA)
  await expect
    .poll(async () => (await (await request.get(`${GITHUB_IO}assets/main.ce.js`, noCache)).text()).includes(LIVE_SHA), {
      timeout: 300_000, intervals: [5_000, 10_000, 15_000],
    })
    .toBe(true)
})

for (const live of SELECTED) {
  test(`LIVE ${live.name} works (${live.url})`, async ({ browser }) => {
    const context = await browser.newContext()
    const guard = await blockTelemetry(context)
    const page = await context.newPage()

    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
    page.on('console', (m) => {
      // The stopped telemetry request is the guard, not a defect of the page.
      if (m.type() === 'error' && !m.text().includes('fn_telemetry_record') && !m.text().includes('fn_telemetry_ping')) errors.push(`console: ${m.text()}`)
    })
    const scripts: Promise<string>[] = []
    page.on('response', (r) => {
      if (r.url().startsWith(`${GITHUB_IO}assets/`) && r.url().endsWith('.js')) scripts.push(r.text().catch(() => ''))
    })
    let loads = 0
    page.on('framenavigated', (f) => { if (f === page.mainFrame()) loads += 1 })

    // LIVE.02: the page answers, and its data arrives.
    const response = await page.goto(live.url, { waitUntil: 'load' })
    expect(response?.status()).toBe(200)
    await expect.poll(() => live.content(page).count(), { timeout: 30_000 }).toBeGreaterThan(0)

    // LIVE.03: the page runs the release, and its version guard does not move it.
    if (live.bundle) {
      const bodies = await Promise.all(scripts)
      expect(bodies.some((b) => b.includes(LIVE_SHA)), 'a script of the page holds the build stamp').toBe(true)
    }
    expect(loads, 'the page loaded one time: no move to another release').toBe(1)

    // LIVE.04: leaving the page sends the counts (pagehide). The guard stops them.
    await page.goto('about:blank')
    if (live.telemetry) await expect.poll(() => guard.stopped(), { timeout: 10_000 }).toBeGreaterThan(0)
    expect(guard.through(), 'no telemetry request reached the database').toEqual([])

    // LIVE.05: the browser reported no error.
    expect(errors).toEqual([])
    await context.close()
  })
}
