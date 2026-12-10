// Three proofs on LOCAL, in a real browser, with the real database:
//   1. a choice in the ranklist adds 1 to its count in tbl_telemetry_count;
//   1b. the drilldown modal (a window, rule R9): its opener adds 1 on the ranklist,
//      its open adds 1 view of the form drilldown, its close and its read count there;
//   2. guard G8: the time from a click to the next paint, with the Telemetry
//      module and with no module.
// Use: node scripts/telemetry/local-proof.mjs <dist with the module> <dist with no module> <out.json>
// It needs the LOCAL Supabase stack (docker). It reads the public LOCAL address
// and key from frontend/index.html, gives each file from the disk, and reads the
// count with psql inside the database container. It writes to LOCAL only.
// ADR-126, plan telemetry-implementation-plan rev 4, release 3.
// The ADR-126 amendment of 2026-12-10: the page sends each batch as a GET to
// fn_telemetry_ping, and on CERT and PROD the Telemetry collector writes the sums
// from the edge log. LOCAL has no edge log (decision D4). This script therefore
// keeps the batch of each ping that the browser sends, and writes it through
// fn_telemetry_add, the checks that the collector uses, before each count read.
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
/** The batches of the pings that the browser sent and that this script did not write yet. */
const pending = []
/** The collector of LOCAL: each batch through fn_telemetry_add, for the hour of now. */
function deliver() {
  while (pending.length) {
    const batch = JSON.stringify(pending.shift()).replace(/'/g, "''")
    sql(`SELECT fn_telemetry_add('${batch}'::jsonb, now())`)
  }
}
const TODAY = "(now() AT TIME ZONE 'Europe/Warsaw')::date"
// action: 1 use, 6 request. The form and the names are fixed text of this script.
const countOf = (name, form = 'ranklist', action = 1) => {
  deliver()
  return Number(sql(
  `SELECT coalesce(sum(c.int_count), 0) FROM tbl_telemetry_count c JOIN tbl_telemetry_name n ON n.id_name = c.id_name ` +
  `WHERE n.txt_form = '${form}' AND n.txt_name = '${name}' AND c.int_action = ${action} AND c.dt_day = ${TODAY}`))
}
const requestsOf = (form) => {
  deliver()
  return Number(sql(
  `SELECT coalesce(sum(c.int_count), 0) FROM tbl_telemetry_count c JOIN tbl_telemetry_name n ON n.id_name = c.id_name ` +
  `WHERE n.txt_form = '${form}' AND c.int_action = 6 AND c.dt_day = ${TODAY}`))
}
const viewsOf = (form = 'ranklist') => {
  deliver()
  return Number(sql(
  `SELECT coalesce(sum(v.int_views), 0) FROM tbl_telemetry_view v JOIN tbl_telemetry_name n ON n.id_name = v.id_form ` +
  `WHERE n.txt_name = '${form}' AND v.dt_day = ${TODAY}`))
}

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
    if (!r.url().includes('/rpc/fn_telemetry_ping')) return
    telemetry.push(r.status())
    const d = new URL(r.url()).searchParams.get('p_d')
    if (d) pending.push(JSON.parse(d))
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

// 1b · a window (rule R9): the drilldown modal counts on its own form, and its opener on the ranklist
// (plan doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html, signed 9 Dec 2026).
const windowNow = () => ({
  opener: countOf('row-open-drilldown'),
  views: viewsOf('drilldown'),
  close: countOf('close', 'drilldown'),
  requests: requestsOf('drilldown'),
  oldClose: countOf('drilldown-close'),
})
const windowBefore = windowNow()
const second = await open(browser, withModule)
await second.page.locator('spws-ranklist [data-tm="row-open-drilldown"]:visible').first().click()
const dialog = second.page.locator('spws-ranklist [data-tm-form="drilldown"]')
await dialog.waitFor({ timeout: 10000 })
await dialog.locator('.table-section, .empty').first().waitFor({ timeout: 10000 })
await dialog.locator('[data-tm="close"]').click()
await second.page.waitForTimeout(500)
await second.page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
await second.page.waitForTimeout(1500)
await second.page.close()
const windowAfter = windowNow()
const drilldown = {
  before: windowBefore,
  after: windowAfter,
  responses: second.telemetry,
  ok:
    windowAfter.opener === windowBefore.opener + 1 &&
    windowAfter.views === windowBefore.views + 1 &&
    windowAfter.close === windowBefore.close + 1 &&
    windowAfter.requests > windowBefore.requests &&
    windowAfter.oldClose === windowBefore.oldClose,
}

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

const result = { day: new Date().toISOString().slice(0, 10), count, drilldown, g8: { with: stats(times.with), without: stats(times.without) } }
writeFileSync(outFile, JSON.stringify(result, null, 2))
console.log(JSON.stringify(result, null, 2))
process.exit(count.ok && drilldown.ok ? 0 : 1)
