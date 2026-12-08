// Two proofs on LOCAL, in a real browser, with the real database:
//   1. a choice in the ranklist adds 1 to its count in tbl_telemetry_count;
//   2. guard G8: the time from a click to the next paint, with the Telemetry
//      module and with no module.
// Use: node scripts/telemetry/local-proof.mjs <dist with the module> <dist with no module> <out.json>
// It needs the LOCAL Supabase stack (docker). It reads the public LOCAL address
// and key from frontend/index.html, gives each file from the disk, and reads the
// count with psql inside the database container. It writes to LOCAL only.
// ADR-126, plan telemetry-implementation-plan rev 4, release 3.
import { chromium } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync, existsSync } from 'node:fs'
import { dirname, extname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const [withModule, noModule, outFile] = process.argv.slice(2)
const HERE = dirname(fileURLToPath(import.meta.url))
const index = readFileSync(join(HERE, '..', '..', 'index.html'), 'utf8')
const URL_LOCAL = /supabase-cert-url="([^"]+)"/.exec(index)[1]
const KEY_LOCAL = /supabase-cert-key="([^"]+)"/.exec(index)[1]
// The page is on the same machine as LOCAL, so the browser lets it call LOCAL.
const ORIGIN = 'http://127.0.0.1:4999'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.png': 'image/png', '.svg': 'image/svg+xml' }
const PAGE = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><script type="module" src="/assets/main.ce.js"></script><body style="margin:0"><spws-ranklist supabase-cert-url="${URL_LOCAL}" supabase-cert-key="${KEY_LOCAL}"></spws-ranklist>`

function sql(query) {
  return execFileSync('docker', ['exec', 'supabase_db_SPWSranklist', 'psql', '-U', 'postgres', '-At', '-c', query], { encoding: 'utf8' }).trim()
}
const TODAY = "(now() AT TIME ZONE 'Europe/Warsaw')::date"
const countOf = (name) => Number(sql(
  `SELECT coalesce(sum(c.int_count), 0) FROM tbl_telemetry_count c JOIN tbl_telemetry_name n ON n.id_name = c.id_name ` +
  `WHERE n.txt_form = 'ranklist' AND n.txt_name = '${name}' AND c.int_action = 1 AND c.dt_day = ${TODAY}`))
const viewsOf = () => Number(sql(
  `SELECT coalesce(sum(v.int_views), 0) FROM tbl_telemetry_view v JOIN tbl_telemetry_name n ON n.id_name = v.id_form ` +
  `WHERE n.txt_name = 'ranklist' AND v.dt_day = ${TODAY}`))

async function open(browser, dist) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const telemetry = []
  await page.route(ORIGIN + '/**', (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/form.html') return route.fulfill({ contentType: 'text/html', body: PAGE })
    const file = join(dist, decodeURIComponent(path))
    if (!existsSync(file)) return route.fulfill({ status: 404, body: '' })
    return route.fulfill({ contentType: TYPES[extname(file)] ?? 'application/octet-stream', body: readFileSync(file) })
  })
  page.on('response', (r) => {
    if (r.url().includes('/rpc/fn_telemetry_record')) telemetry.push(r.status())
  })
  await page.goto(ORIGIN + '/form.html')
  await page.locator('spws-ranklist tbody tr').first().waitFor({ timeout: 20000 })
  return { page, telemetry }
}

/** The time from a click on the language switch to the next paint, in ms. */
async function clickTimes(page, rounds) {
  return page.evaluate(async (n) => {
    const root = document.querySelector('spws-ranklist').shadowRoot
    const buttons = [...root.querySelectorAll('.lang-toggle button')]
    const out = []
    for (let i = 0; i < n; i++) {
      const button = buttons[i % buttons.length]
      const t0 = performance.now()
      button.click()
      await new Promise((done) => requestAnimationFrame(() => {
        const ch = new MessageChannel()
        ch.port1.onmessage = () => done()
        ch.port2.postMessage(0)
      }))
      out.push(performance.now() - t0)
      await new Promise((r) => setTimeout(r, 30))
    }
    return out
  }, rounds)
}

const stats = (xs) => {
  const s = [...xs].sort((a, b) => a - b)
  const at = (q) => s[Math.min(s.length - 1, Math.floor(q * s.length))]
  return { n: s.length, median: +at(0.5).toFixed(2), p90: +at(0.9).toFixed(2), max: +s[s.length - 1].toFixed(2) }
}

// The page comes from this script, not from a server. Chrome then asks for a
// permission before a call to the local machine. The proof needs that call.
const browser = await chromium.launch({ args: ['--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests'] })

// 1 · the count
const before = { use: countOf('filter-weapon'), views: viewsOf() }
const first = await open(browser, withModule)
const select = first.page.locator('spws-ranklist select[data-tm="filter-weapon"]')
const options = await select.locator('option').evaluateAll((os) => os.map((o) => o.value))
const current = await select.inputValue()
await select.selectOption(options.find((o) => o !== current))
await first.page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
await first.page.waitForTimeout(1500)
await first.page.close()
const after = { use: countOf('filter-weapon'), views: viewsOf() }
const count = { before, after, responses: first.telemetry, ok: after.use === before.use + 1 && after.views === before.views + 1 }

// 2 · guard G8: three rounds for each build, one after the other
const times = { with: [], without: [] }
for (let round = 0; round < 3; round++) {
  for (const [key, dist] of [['without', noModule], ['with', withModule]]) {
    const { page } = await open(browser, dist)
    await clickTimes(page, 10) // warm-up, not measured
    times[key].push(...(await clickTimes(page, 60)))
    await page.close()
  }
}
await browser.close()

const result = { day: new Date().toISOString().slice(0, 10), count, g8: { with: stats(times.with), without: stats(times.without) } }
writeFileSync(outFile, JSON.stringify(result, null, 2))
console.log(JSON.stringify(result, null, 2))
process.exit(count.ok ? 0 : 1)
