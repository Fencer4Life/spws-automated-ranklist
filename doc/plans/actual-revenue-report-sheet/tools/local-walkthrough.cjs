// LOCAL walk-through of FR-197 (plan participation-list-and-actual-revenue-report, release 3).
// LOCAL only: the Docker Supabase stack at 127.0.0.1:54321, the app built into a folder and
// answered at http://localhost:5199 by route(). Nothing outside LOCAL is contacted.
// The event is the invented DEMO1-2026-2027 of demo-event.sql; every name is invented.
// usage: node local-walkthrough.cjs <frontend dir> <app build> <ce build> <out dir> <reset-dev.sh> <label>
// 1. The revenue page register.html?event=DEMO1-2026-2027&view=revenue&k=<demo key>.
// 2. After only: the same page with the switch on „Prognoza przychodu”.
// 3. The administrator's entry list of the event (a started event).
const path = require('path')
const fs = require('fs')
const { chromium } = require(path.join(process.argv[2], 'node_modules/playwright'))
const APP = process.argv[3]
const CE = process.argv[4]
const OUT = process.argv[5]
const RESET = fs.readFileSync(process.argv[6], 'utf8')
const LABEL = process.argv[7]
const ADMIN_EMAIL = RESET.match(/^ADMIN_EMAIL="([^"]+)"/m)[1]
const ADMIN_PASSWORD = RESET.match(/^ADMIN_PASSWORD="([^"]+)"/m)[1]
const KEY = '11111111-2222-4333-8444-555555555555'
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://localhost:5199'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json', '.woff2': 'font/woff2' }

async function page(b, root, width = 1100) {
  const p = await b.newPage({ viewport: { width, height: 1000 } })
  p.on('pageerror', (e) => console.log('PAGE ERROR', e.message))
  await p.route(`${BASE}/**`, (route) => {
    let file = path.join(root, decodeURIComponent(new URL(route.request().url()).pathname))
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, 'index.html')
    if (!file.startsWith(root) || !fs.existsSync(file)) return route.fulfill({ status: 404, body: 'not in build' })
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(file)] || 'application/octet-stream', body: fs.readFileSync(file) })
  })
  await p.route(/^https?:\/\/(?!localhost:5199|127\.0\.0\.1:54321)/, (route) => route.abort())
  return p
}

async function toCard(p, place) {
  await p.locator('.hamburger-btn').click()
  await p.locator('.nav-item', { hasText: /Znajdź zawody|Competition Finder/ }).first().click()
  await p.locator('.ln.mid').first().waitFor({ timeout: 30000 })
  for (let i = 0; i < 12 && !(await p.locator('.ln.mid').first().innerText()).includes(place); i++) {
    await p.locator('.stp.prev, .stp.next').first().click().catch(() => {})
    await p.waitForTimeout(500)
  }
  await p.locator('.ln.mid button.p', { hasText: place }).first().evaluate((el) => el.click())
  await p.waitForTimeout(500)
}

;(async () => {
  const b = await chromium.launch({
    args: ['--disable-features=LocalNetworkAccessChecks,PrivateNetworkAccessSendPreflights,BlockInsecurePrivateNetworkRequests'],
  })
  // 1 — the revenue page.
  const r = await page(b, CE)
  await r.goto(`${BASE}/register.html?event=DEMO1-2026-2027&view=revenue&k=${KEY}`)
  await r.waitForTimeout(3000)
  console.log(LABEL, '1 revenue page: h1', JSON.stringify(await r.locator('h1').allInnerTexts()),
    'switch', await r.locator('[data-tm="view-actual"]').count())
  await r.screenshot({ path: path.join(OUT, `${LABEL}-1-revenue-page.png`), fullPage: true })
  // 2 — the switch back to the forecast.
  if (await r.locator('[data-tm="view-forecast"]').count()) {
    await r.locator('[data-tm="view-forecast"]').click()
    await r.waitForTimeout(500)
    await r.screenshot({ path: path.join(OUT, `${LABEL}-2-forecast-view.png`), fullPage: true })
  }
  await r.close()

  // 3 — the administrator's entry list.
  const a = await page(b, APP, 1280)
  await a.goto(`${BASE}/?admin=1`)
  await a.locator('.admin-input').first().fill(ADMIN_EMAIL)
  await a.locator('.admin-input').nth(1).fill(ADMIN_PASSWORD)
  await a.locator('.admin-submit-btn').click()
  await a.locator('.admin-input').first().waitFor({ state: 'detached', timeout: 15000 })
  await toCard(a, 'Demowo')
  const pills = await a.locator('.card .entry-list-link').count()
  console.log(LABEL, '3 admin card, entry list pills:', pills)
  if (pills > 0) {
    await a.locator('.card .entry-list-link').first().evaluate((el) => el.click())
    await a.locator('td.el-name').first().waitFor({ timeout: 15000 })
    await a.waitForTimeout(1500)
    console.log(LABEL, '3 admin window: rows', await a.locator('tbody tr').count(), 'marks', await a.locator('.el-mark').count())
    await a.screenshot({ path: path.join(OUT, `${LABEL}-3-admin-entry-list.png`) })
  }
  await a.close()
  await b.close()
})()
