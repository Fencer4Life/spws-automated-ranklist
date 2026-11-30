// I140, Q6 B — captures of the event editor's status dropdown. Invented data
// only; no database is read.
// usage: node capture.cjs <frontend dir (for playwright)> <output dir> <built harness dir>
// For each width (desktop, phone), each language (pl, en) and each case of the
// harness (one event in each status), the script opens the event editor and
// records the dropdown's choices. It photographs:
//   rows__<w>__<lang>.png               the event list, before any editor opens
//   form__<w>__<lang>__<n>.png          the open editor, the dropdown closed
//   choices__<w>__<lang>__<n>.png       the dropdown's choices, for the two PLANNED cases
// A closed native dropdown does not show its choices, and a screenshot does not
// show an open one. Thus for "choices" the script gives the select element the
// size attribute (one visible row per choice), in both builds alike.
const path = require('path')
const fs = require('fs')
const { chromium } = require(path.join(process.argv[2], 'node_modules/playwright'))

const OUT = process.argv[3]
const DIST = process.argv[4]
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://site.local'
const TODAY = '2026-11-29T10:00:00'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json', '.woff2': 'font/woff2' }
const WIDTHS = { desktop: 1280, phone: 375 }
const CASES = 7
const PLANNED_CASES = [0, 1]

function serve(p, dir) {
  return p.route(`${BASE}/**`, (route) => {
    const file = path.join(dir, decodeURIComponent(new URL(route.request().url()).pathname))
    if (!file.startsWith(dir) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      return route.fulfill({ status: 404, body: 'not in build: ' + file })
    }
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(file)] || 'application/octet-stream', body: fs.readFileSync(file) })
  })
}

// Every data request of the editor gets an empty answer: no report key, no seed flag.
function stub(route) {
  const url = route.request().url()
  let body = []
  if (url.includes('/rest/v1/tbl_event_report_token')) body = null
  else if (url.includes('/rest/v1/tbl_event')) body = { bool_show_seed: false }
  else if (url.includes('/rpc/')) body = null
  return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
}

async function settledShot(p, locator, width, height) {
  const r = await locator.boundingBox()
  const x0 = Math.max(0, Math.floor(r.x) - 8)
  const y0 = Math.max(0, Math.floor(r.y) - 8)
  const clip = { x: x0, y: y0, width: Math.min(width, Math.ceil(r.x + r.width) + 8) - x0, height: Math.min(height, Math.ceil(r.y + r.height) + 8) - y0 }
  const shot = () => p.screenshot({ clip, animations: 'disabled' })
  let prev = await shot()
  for (let k = 0; k < 15; k++) {
    await p.waitForTimeout(150)
    const next = await shot()
    if (next.equals(prev)) return prev
    prev = next
  }
  return prev
}

;(async () => {
  const b = await chromium.launch({
    args: ['--disable-gpu', '--disable-partial-raster', '--disable-skia-runtime-opts', '--force-color-profile=srgb',
      '--disable-lcd-text', '--font-render-hinting=none', '--force-device-scale-factor=1'],
  })
  const measures = []
  const choices = {}
  async function page(width, height, lang) {
    const p = await b.newPage({ viewport: { width, height } })
    const errs = []
    p.on('pageerror', (e) => errs.push(e.message))
    await p.clock.setFixedTime(new Date(TODAY))
    await serve(p, DIST)
    await p.route('http://stub.local/**', stub)
    await p.goto(`${BASE}/index.html${lang === 'en' ? '?lang=en' : ''}`)
    await p.locator('[data-field="event-row"]').first().waitFor({ timeout: 20000 })
    await p.evaluate(() => document.fonts.ready)
    await p.mouse.move(0, 0)
    return { p, errs }
  }
  async function keep(p, errs, name, locator, width, height) {
    const png = await settledShot(p, locator, width, height)
    fs.writeFileSync(path.join(OUT, `${name}.png`), png)
    const m = await p.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth }))
    measures.push({ name, width, ...m, errors: [...errs] })
    if (errs.length) console.log('page errors', name, errs)
  }

  for (const [wName, width] of Object.entries(WIDTHS)) {
    for (const lang of ['pl', 'en']) {
      {
        const { p, errs } = await page(width, 4000, lang)
        await keep(p, errs, `rows__${wName}__${lang}`, p.locator('[data-field="event-row"]').first().locator('xpath=..'), width, 4000)
        await p.close()
      }
      for (let n = 0; n < CASES; n++) {
        const { p, errs } = await page(width, 4000, lang)
        await p.locator('[data-field="edit-btn"]').nth(n).click()
        const form = p.locator('[data-field="event-form"]').first()
        await form.waitFor({ timeout: 20000 })
        await p.waitForTimeout(500)
        const select = p.locator('[data-field="event-status-select"]')
        const values = (await select.count()) ? await select.evaluate((s) => Array.from(s.options).map((o) => o.value)) : null
        choices[`${wName}__${lang}__${n}`] = values
        await keep(p, errs, `form__${wName}__${lang}__${n}`, form, width, 4000)
        if (PLANNED_CASES.includes(n) && values) {
          await select.evaluate((s) => { s.size = s.options.length })
          await p.waitForTimeout(200)
          await keep(p, errs, `choices__${wName}__${lang}__${n}`, select, width, 4000)
        }
        await p.close()
      }
    }
  }
  fs.writeFileSync(path.join(OUT, 'measures.json'), JSON.stringify(measures, null, 1))
  fs.writeFileSync(path.join(OUT, 'choices.json'), JSON.stringify(choices, null, 1))
  console.log('captured', measures.length, 'images into', OUT)
  await b.close()
})()
