// Pictures of the Health dashboard and of the admin menu, at a desktop width and
// a phone width. The script builds the picture page (harness.html) with the real
// components, gives it the data of one JSON file, and takes the pictures. It
// calls no database: the JSON file holds the answers of fn_health_dashboard and
// fn_telemetry_report (from LOCAL), or the example data of example.mjs.
// The heat map of a form tab draws the real form from dist-ce: run
// `npm run build:ce` first, or the heat map shows its sketch.
//
// Use:  node scripts/health/pictures.mjs <data.json | example> <out folder> [name prefix] [pl | en]
//       SIDEBAR=<a Sidebar.svelte file> node scripts/health/pictures.mjs ...   the menu of an earlier commit
//       SHOTS=system,form-ranklist node scripts/health/pictures.mjs ...        only these pictures
//
// The data file: { env, today, seasonStart, health, report }.
// ADR-126, plan telemetry-implementation-plan rev 4, release 4 ("a before and
// after sheet of the admin menu") and release 5 ("compare each tab with the mock").
import { chromium } from '@playwright/test'
import { mkdirSync, readFileSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { exampleData } from './example.mjs'
import { buildHarness, serveHarness, giveData, ORIGIN } from './serve.mjs'
import { FORMS } from '../../src/lib/telemetry/registry.ts'

const [source, out, prefix = '', language = 'pl'] = process.argv.slice(2)
if (!source || !out) {
  console.error('Use: node scripts/health/pictures.mjs <data.json | example> <out folder> [name prefix] [pl | en]')
  process.exit(2)
}
const SIZES = { desktop: { width: 1280, height: 900 }, phone: { width: 375, height: 812 } }
const data = source === 'example' ? exampleData() : JSON.parse(readFileSync(source, 'utf8'))
const dist = await buildHarness(process.env.SIDEBAR ? resolve(process.env.SIDEBAR) : undefined)

// The form tabs follow System and Database in the strip, in the order of the Form
// registry (lib/health/tabs.ts). The list comes from the registry, so a new form gets
// its picture with no change here (the guide of doc/claude/ui-telemetry.md).
const FORM_TABS = FORMS.map((f) => f.id)

/** Each picture: a name, the data of the page, the tab, and the clicks before the picture. */
const ALL = [
  { name: 'system', give: {} },
  { name: 'system-table', give: {}, click: ['.linkbtn'] },
  { name: 'database', give: {}, tab: 1 },
  { name: 'menu', give: { view: 'menu', current: 'ranklist' }, clip: '.sidebar' },
  ...FORM_TABS.map((form, i) => ({ name: `form-${form}`, give: {}, tab: i + 2, heat: true })),
]
const only = process.env.SHOTS ? new Set(process.env.SHOTS.split(',')) : null
const SHOTS = only ? ALL.filter((s) => only.has(s.name)) : ALL

mkdirSync(out, { recursive: true })
const browser = await chromium.launch()
try {
  for (const [size, viewport] of Object.entries(SIZES)) {
    for (const shot of SHOTS) {
      const context = await browser.newContext({ viewport, deviceScaleFactor: 2, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'Europe/Warsaw' })
      const page = await context.newPage()
      const errors = []
      page.on('pageerror', (e) => errors.push(String(e)))
      await giveData(page, { ...data, ...shot.give, locale: language })
      await serveHarness(page, dist)
      await page.goto(ORIGIN + '/harness.html')
      await page.locator(shot.give.view === 'menu' ? '.sidebar' : '.tiles').first().waitFor({ timeout: 20000 })
      if (shot.tab) await page.locator('[role="tab"]').nth(shot.tab).click()
      for (const selector of shot.click ?? []) await page.locator(selector).first().click()
      // The heat map: the boxes show when the frame has its places, or at once for a sketch.
      if (shot.heat) await page.locator('.overlay rect.box').first().waitFor({ timeout: 20000 })
      await page.waitForTimeout(shot.heat ? 400 : 150)
      const file = join(out, `${prefix}${shot.name}-${size}.png`)
      if (shot.clip) await page.locator(shot.clip).first().screenshot({ path: file })
      else await page.screenshot({ path: file, fullPage: true })
      if (errors.length) throw new Error(`${shot.name} (${size}): ${errors.join('; ')}`)
      console.log(file)
      await context.close()
    }
  }
} finally {
  await browser.close()
  rmSync(dist, { recursive: true, force: true })
}
