// A proof in a real browser that the page script of a plain page counts and
// sends. Use: node scripts/telemetry/page-proof.mjs <dist folder>
// The script gives each file from the disk and catches the telemetry request,
// so it needs no server and no database. ADR-126, rule R2, release 3.
import { chromium } from '@playwright/test'
import { readFileSync, existsSync } from 'node:fs'
import { join, extname } from 'node:path'

const dist = process.argv[2]
const ORIGIN = 'http://forms.test'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.png': 'image/png', '.svg': 'image/svg+xml' }
const browser = await chromium.launch()
const page = await browser.newPage()
const sent = []
const errors = []
page.on('pageerror', (e) => errors.push(String(e)))
await page.route('**/*', (route) => {
  const req = route.request()
  const url = new URL(req.url())
  if (url.pathname.endsWith('/rpc/fn_telemetry_record')) {
    sent.push(JSON.parse(req.postData()).p_body)
    return route.fulfill({ status: 200, contentType: 'application/json', body: 'null' })
  }
  if (url.origin !== ORIGIN) return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' })
  const file = join(dist, decodeURIComponent(url.pathname))
  if (!existsSync(file)) return route.fulfill({ status: 404, body: '' })
  return route.fulfill({ contentType: TYPES[extname(file)] ?? 'application/octet-stream', body: readFileSync(file) })
})
await page.goto(ORIGIN + '/kalkulator-punktow.html')
await page.waitForLoadState('networkidle')
const named = await page.evaluate(() => document.querySelectorAll('[data-tm]').length)
await page.fill('#participants', '24')
await page.locator('#participants').blur()
await page.locator('div.result').click()
const typed = await page.inputValue('#participants')
await page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
await page.waitForTimeout(500)
await browser.close()
const body = JSON.stringify(sent)
console.log(JSON.stringify({ named, typed, pageErrors: errors, sent }, null, 1))
const ok = named > 10 && sent.length > 0 && body.includes('"participants"') && body.includes('"result-box"') && !errors.length
console.log(ok ? 'RESULT: the page script counts and sends' : 'RESULT: FAILED')
process.exit(ok ? 0 : 1)
