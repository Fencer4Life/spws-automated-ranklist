// LOCAL walk-through of FR-195 (plan participation-list-and-actual-revenue-report, release 1).
// LOCAL only: the Docker Supabase stack at 127.0.0.1:54321, the app built into a folder and
// answered at http://localhost:5199 by route(). Nothing outside LOCAL is contacted.
// usage: node local-walkthrough.cjs <frontend dir> <app build> <ce build> <out dir> <reset-dev.sh> <label>
// 1. A visitor's card of Łomianki (completed): is the entry list pill there?
// 2. The administrator's card of Łomianki: the pill, then the window: note, „Edytuj”, „Usuń”.
// 3. The public page register.html?event=PEW5efs-2026-2027&view=list.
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
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://localhost:5199'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json', '.woff2': 'font/woff2' }

async function page(b, root) {
  const p = await b.newPage({ viewport: { width: 1280, height: 1000 } })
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
  // 1 — the visitor's card.
  const v = await page(b, APP)
  await v.goto(`${BASE}/`)
  await toCard(v, 'Łomianki')
  console.log(LABEL, '1 visitor card, entry list pills:', await v.locator('.card .entry-list-link').count())
  await v.locator('.card').first().screenshot({ path: path.join(OUT, `${LABEL}-1-visitor-card.png`) })
  await v.close()

  // 2 — the administrator.
  const a = await page(b, APP)
  await a.goto(`${BASE}/?admin=1`)
  await a.locator('.admin-input').first().fill(ADMIN_EMAIL)
  await a.locator('.admin-input').nth(1).fill(ADMIN_PASSWORD)
  await a.locator('.admin-submit-btn').click()
  await a.locator('.admin-input').first().waitFor({ state: 'detached', timeout: 15000 })
  await toCard(a, 'Łomianki')
  const pills = await a.locator('.card .entry-list-link').count()
  console.log(LABEL, '2 admin card, entry list pills:', pills)
  await a.locator('.card').first().screenshot({ path: path.join(OUT, `${LABEL}-2-admin-card.png`) })
  if (pills > 0) {
    await a.locator('.card .entry-list-link').first().evaluate((el) => el.click())
    await a.locator('td.el-name').first().waitFor({ timeout: 15000 })
    await a.waitForTimeout(800)
    console.log(LABEL, '2 admin window: rows', await a.locator('tbody tr').count(),
      '„Edytuj”', await a.locator('button.el-edit').count(), '„Usuń”', await a.locator('button.el-remove').count(),
      'note:', JSON.stringify(((await a.locator('.el-started-note').allInnerTexts())[0] || '').trim()),
      'first tile', (await a.locator('.el-metric .el-v').first().innerText()).trim())
    await a.screenshot({ path: path.join(OUT, `${LABEL}-3-admin-window.png`) })
  }
  await a.close()

  // 3 — the public page.
  const pub = await page(b, CE)
  await pub.goto(`${BASE}/register.html?event=PEW5efs-2026-2027&view=list`)
  await pub.waitForTimeout(3000)
  const rows = await pub.locator('tbody tr').count()
  const closed = await pub.locator('.el-closed').allInnerTexts()
  const empty = await pub.locator('.el-empty').allInnerTexts()
  console.log(LABEL, '3 public page: rows', rows, 'closed', JSON.stringify(closed), 'empty', JSON.stringify(empty))
  await pub.screenshot({ path: path.join(OUT, `${LABEL}-4-public-page.png`) })
  await pub.close()
  await b.close()
})()
