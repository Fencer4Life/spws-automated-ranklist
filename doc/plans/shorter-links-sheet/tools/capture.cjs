// Short links sheet (FR-200, FR-201) captures and browser checks. Invented data only.
// usage: node capture.cjs <frontend dir (for playwright)> <output dir> <mode> <built dir> [<checkout root>]
//   mode "form": <built dir> is the form harness. Pictures of the section
//     „Rejestracja SPWS” of the event form: CERT, and PROD with the switch of
//     the event off and on (rev 5), QR closed and open.
//   mode "short": <built dir> is a CE build (dist-ce) with assets/short-link.js,
//     <checkout root> holds doc/wordpress/. Opens each Short page in Chromium
//     and WebKit, with fakes of the database and of the file host, and prints
//     where the browser goes. Also pictures of the page line.
const path = require('path')
const fs = require('fs')
const { chromium, webkit } = require(path.join(process.argv[2], 'node_modules/playwright'))

const OUT = process.argv[3]
const MODE = process.argv[4]
const DIST = process.argv[5]
const ROOT = process.argv[6]
fs.mkdirSync(OUT, { recursive: true })
const BASE = 'http://site.local'
const FILE_HOST = 'https://fencer4life.github.io/spws-automated-ranklist/'
const PROD = 'https://ywgymtgcyturldazcpmw.supabase.co'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json' }
const KEY = '11111111-2222-4333-8444-555555555555' // invented
const KEY22 = 'ERERESIiQzOERFVVVVVVVQ' // the same 16 bytes in base64url
const WIDTHS = { desktop: 1280, phone: 375 }

function serve(p, dir, prefix) {
  return p.route(`${prefix}**`, (route) => {
    const rel = decodeURIComponent(new URL(route.request().url()).pathname).replace(new URL(prefix).pathname, '/')
    const file = path.join(dir, rel)
    if (!file.startsWith(dir) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      return route.fulfill({ status: 404, body: 'not in build: ' + file })
    }
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(file)] || 'application/octet-stream', body: fs.readFileSync(file) })
  })
}

async function settledShot(p, locator) {
  const r = await locator.boundingBox()
  const clip = { x: Math.max(0, r.x - 8), y: Math.max(0, r.y - 8), width: r.width + 16, height: r.height + 16 }
  let prev = await p.screenshot({ clip, animations: 'disabled', fullPage: true })
  for (let k = 0; k < 15; k++) {
    await p.waitForTimeout(150)
    const next = await p.screenshot({ clip, animations: 'disabled', fullPage: true })
    if (next.equals(prev)) return prev
    prev = next
  }
  return prev
}

;(async () => {
  if (MODE === 'form') {
    const b = await chromium.launch({ args: ['--force-color-profile=srgb', '--font-render-hinting=none', '--force-device-scale-factor=1'] })
    const STATES = {
      // Rev 5: `short` is the stored switch of the event (tbl_event.bool_short_links).
      'cert': { env: 'CERT', qr: null, short: false },
      'prod-off': { env: 'PROD', qr: null, short: false },
      'prod-on': { env: 'PROD', qr: null, short: true },
      'prod-on-qr': { env: 'PROD', qr: 'reg', short: true },
    }
    for (const [wName, width] of Object.entries(WIDTHS)) {
      for (const [state, s] of Object.entries(STATES)) {
        const p = await b.newPage({ viewport: { width, height: 3000 } })
        const errs = []
        p.on('pageerror', (e) => errs.push(e.message))
        await serve(p, DIST, `${BASE}/`)
        await p.route('http://stub.local/**', (route) => {
          const url = route.request().url()
          let body = []
          if (url.includes('/rest/v1/tbl_event_report_token')) body = { uuid_token: KEY }
          else if (url.includes('/rest/v1/tbl_event') && url.includes('bool_short_links')) body = { bool_short_links: s.short }
          else if (url.includes('/rest/v1/tbl_event')) body = { bool_show_seed: false }
          else if (url.includes('/rpc/')) body = null
          return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
        })
        await p.goto(`${BASE}/index.html?env=${s.env}`)
        await p.locator('[data-field="edit-btn"]').first().click()
        const sec = p.locator('[data-field="spws-registration-section"]').first()
        await sec.waitFor({ timeout: 20000 })
        await p.waitForTimeout(500)
        if (s.qr) {
          const btn = p.locator(`[data-field="form-short-${s.qr}-qr"]`)
          if (await btn.count()) { await btn.click(); await p.waitForTimeout(500) }
        }
        await p.mouse.move(0, 0)
        fs.writeFileSync(path.join(OUT, `form__${wName}__${state}.png`), await settledShot(p, sec))
        const sw = await p.evaluate(() => document.documentElement.scrollWidth)
        console.log(`form ${wName} ${state}: scrollWidth ${sw} (width ${width})`, errs.length ? errs : '')
        await p.close()
      }
    }
    await b.close()
  }

  if (MODE === 'short') {
    const CASES = [
      ['reg', '?evt=87', `${FILE_HOST}register.html?event=TEST3-2026-2027`],
      ['lst', '?evt=87&lang=en', `${FILE_HOST}register.html?event=TEST3-2026-2027&view=list&lang=en`],
      ['xml', `?k=${KEY22}`, `${BASE}/pliki-zasilajace-xml-ftl/?k=${KEY}`],
      ['rev', `?evt=87&k=${KEY22}`, `${FILE_HOST}register.html?event=TEST3-2026-2027&view=revenue&k=${KEY}`],
      ['reg', '?evt=99999', null],
      ['reg', '?evt=https%3A%2F%2Fevil.example', null],
      ['xml', '?k=short', null],
    ]
    let failed = 0
    for (const [engineName, engine] of [['chromium', chromium], ['webkit', webkit]]) {
      const b = await engine.launch()
      for (const [kind, search, expected] of CASES) {
        const p = await b.newPage({ viewport: { width: 375, height: 700 } })
        const body = fs.readFileSync(path.join(ROOT, 'doc/wordpress', `${kind}.html`), 'utf8').replace(/^<!-- Reference copy[\s\S]*?-->\n?/, '').replaceAll('@@SUPABASE_PROD_KEY@@', 'stub-anon-key')
        const reads = []
        await p.route(`${BASE}/${kind}/**`, (r) => r.fulfill({ status: 200, contentType: 'text/html', body: `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><body>${body}</body>` }))
        await p.route(`${FILE_HOST}assets/short-link.js`, (r) => r.fulfill({ status: 200, contentType: 'text/javascript', body: fs.readFileSync(path.join(DIST, 'assets/short-link.js')) }))
        await p.route(`${FILE_HOST}register.html**`, (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<p>register page (fake)</p>' }))
        await p.route(`${BASE}/pliki-zasilajace-xml-ftl/**`, (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<p>XML page (fake)</p>' }))
        await p.route(`${PROD}/**`, (r) => {
          const u = new URL(r.request().url())
          reads.push(u.pathname + u.search + ' apikey=' + (r.request().headers()['apikey'] || ''))
          const id = (u.searchParams.get('id_event') || '').replace('eq.', '')
          return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(id === '87' ? [{ txt_code: 'TEST3-2026-2027' }] : []) })
        })
        await p.goto(`${BASE}/${kind}/${search}`)
        let landed = null
        if (expected) {
          try { await p.waitForURL(expected, { timeout: 8000 }); landed = p.url() } catch { landed = p.url() }
        } else {
          await p.locator('[data-short="none"]').waitFor({ state: 'visible', timeout: 8000 }).catch(() => {})
          landed = p.url()
          if (engineName === 'chromium') {
            const tag = search.includes('evil') ? 'evil' : search.includes('99999') ? 'no-event' : 'bad-token'
            fs.writeFileSync(path.join(OUT, `short__phone__${kind}-${tag}.png`), await p.screenshot())
          }
        }
        const ok = expected ? landed === expected : landed === `${BASE}/${kind}/${search}` && await p.locator('[data-short="none"]').isVisible()
        if (!ok) failed++
        console.log(`${ok ? 'PASS' : 'FAIL'} ${engineName} /${kind}/${search} -> ${landed}${reads.length ? '  reads: ' + reads.join(' | ') : ''}`)
        await p.close()
      }
      await b.close()
    }
    console.log(failed ? `${failed} FAILED` : 'all Short page checks passed')
    process.exitCode = failed ? 1 : 0
  }
})()
