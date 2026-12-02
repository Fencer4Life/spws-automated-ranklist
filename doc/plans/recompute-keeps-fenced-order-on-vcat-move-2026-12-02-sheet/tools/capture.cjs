// Before/after captures of the birth year review screen (FR-182, plan step 12).
// usage: node capture.cjs <frontend dir (for playwright)> <output dir> <built harness dir>
// The harness is answered from a production build (vite build --config
// vite.sheet.config.ts) at http://site.local, so no server runs and no database
// is read or written. Every state is reached the way an administrator reaches it:
// open a fencer card, then type into the birth year box.
const path = require('path')
const fs = require('fs')
const { chromium } = require(path.join(process.argv[2], 'node_modules/playwright'))

const OUT = process.argv[3]
const DIST = process.argv[4]
if (!DIST || !fs.existsSync(path.join(DIST, 'index.html'))) throw new Error('give a built harness dir')
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://site.local'
const TODAY = '2026-12-02T12:00:00Z' // the range then is 1906 to 1997 (season 2026/27)
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json' }

async function serveBuild(p) {
  await p.route(`${BASE}/**`, (route) => {
    const file = path.join(DIST, decodeURIComponent(new URL(route.request().url()).pathname))
    if (!file.startsWith(DIST) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      return route.fulfill({ status: 404, body: 'not in build: ' + file })
    }
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(file)] || 'application/octet-stream', body: fs.readFileSync(file) })
  })
}

const REFUSAL = 'FENCER_BIRTH_YEAR_OUT_OF_RANGE: -1972 outside 1906–2062'
// `open` is the fencer card to open, `year` what the administrator types.
const STATES = {
  '1-list': {},
  '2-open-confirmed': { open: 'KOWALSKI' },
  '3-open-missing': { open: 'WIŚNIEWSKA' },
  '4-typed-in-range': { open: 'KOWALSKI', year: '1972' },
  '5-typed-minus': { open: 'KOWALSKI', year: '-1972' },
  '6-typed-1998': { open: 'KOWALSKI', year: '1998' },
  '7-database-refusal': { open: 'KOWALSKI', err: REFUSAL },
  '8-other-error': { open: 'KOWALSKI', err: 'permission denied' },
}
const WIDTHS = { desktop: 1280, phone: 375 }

async function setState(p, s) {
  if (s.open) {
    await p.locator('[data-field="fencer-row"]').filter({ hasText: s.open }).locator('.card-header').click()
    await p.locator('[data-field="season-group"]').first().waitFor({ timeout: 20000 })
  }
  if (s.year) {
    const box = p.locator('[data-field="birth-year-input"]')
    await box.click()
    await box.fill('')
    await box.pressSequentially(s.year)
  }
  // No caret and no hover state in the picture.
  await p.evaluate(() => document.activeElement && document.activeElement.blur())
  await p.mouse.move(0, 0)
  await p.waitForTimeout(350)
}

;(async () => {
  // Software drawing with fixed settings: GPU raster gives run-to-run
  // differences on anti-aliased curves (rounded borders, shadows).
  const b = await chromium.launch({
    args: [
      '--disable-gpu', '--disable-partial-raster', '--disable-skia-runtime-opts',
      '--force-color-profile=srgb', '--disable-lcd-text', '--font-render-hinting=none',
      '--force-device-scale-factor=1',
    ],
  })
  const measures = []
  for (const [wName, width] of Object.entries(WIDTHS)) {
    for (const lang of ['pl', 'en']) {
      for (const [state, s] of Object.entries(STATES)) {
        const p = await b.newPage({ viewport: { width, height: 2400 } })
        const errs = []
        p.on('pageerror', (e) => errs.push(e.message))
        const missing = []
        p.on('response', (r) => { if (r.status() === 404) missing.push(r.url()) })
        await p.clock.setFixedTime(new Date(TODAY))
        await serveBuild(p)
        const q = new URLSearchParams({ lang })
        if (s.err) q.set('err', s.err)
        await p.goto(`${BASE}/index.html?${q}`)
        await p.locator('[data-field="fencer-row"]').first().waitFor({ timeout: 20000 })
        await setState(p, s)
        const name = `${wName}__${lang}__${state}.png`
        await p.evaluate(() => document.fonts.ready)
        // Crop on whole pixels, 8px outside the screen, so its own anti-aliased
        // edge never sits on the crop line.
        const r = await p.locator('#app').boundingBox()
        const x0 = Math.max(0, Math.floor(r.x) - 8)
        const y0 = Math.max(0, Math.floor(r.y) - 8)
        const clip = {
          x: x0, y: y0,
          width: Math.min(width, Math.ceil(r.x + r.width) + 8) - x0,
          height: Math.min(2400, Math.ceil(r.y + r.height) + 8) - y0,
        }
        // Stable shot: repeat until two consecutive screenshots are equal.
        const shot = () => p.screenshot({ clip, animations: 'disabled' })
        let prev = await shot()
        for (let k = 0; k < 15; k++) {
          await p.waitForTimeout(150)
          const next = await shot()
          if (next.equals(prev)) break
          prev = next
        }
        fs.writeFileSync(path.join(OUT, name), prev)
        const m = await p.evaluate(() => {
          const box = document.querySelector('[data-field="birth-year-input"]')
          const save = document.querySelector('[data-field="save-btn"]')
          return {
            scrollWidth: document.documentElement.scrollWidth,
            boxValue: box ? box.value : null,
            saveDisabled: save ? save.disabled : null,
            rangeLine: (document.querySelector('[data-field="birth-year-range"]') || {}).textContent?.trim() || null,
            banner: (document.querySelector('.error-banner') || {}).textContent?.trim() || null,
          }
        })
        measures.push({ name, width, ...m })
        if (errs.length) console.log('page errors', name, errs)
        if (missing.length) console.log('404s', name, missing)
        await p.close()
      }
    }
  }
  fs.writeFileSync(path.join(OUT, 'measures.json'), JSON.stringify(measures, null, 1))
  console.log('captured', measures.length, 'images into', OUT)
  const wide = measures.filter((m) => m.scrollWidth > m.width)
  console.log('horizontal scroll in', wide.length, 'states', wide.map((m) => m.name))
  await b.close()
})()
