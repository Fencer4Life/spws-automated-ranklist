// Pictures of each public form from a built dist-ce folder, with the example
// data (the attribute demo), at a desktop width and a phone width.
// Use:  node scripts/telemetry/pixels.mjs shoot <dist-ce folder> <out folder>
//       node scripts/telemetry/pixels.mjs compare <folder a> <folder b>
// No server: the script gives each file to the browser from the disk.
// Plan telemetry-implementation-plan rev 4, release 3: "Compare the pixels of
// each form before and after. The result must be zero different pixels."
import { chromium } from '@playwright/test'
import { readFileSync, writeFileSync, mkdirSync, readdirSync, existsSync } from 'node:fs'
import { join, extname } from 'node:path'

const ORIGIN = 'http://forms.test'
const TYPES = { '.js': 'text/javascript', '.html': 'text/html', '.css': 'text/css', '.png': 'image/png', '.svg': 'image/svg+xml', '.json': 'application/json' }
const SIZES = { desktop: { width: 1280, height: 900 }, phone: { width: 375, height: 812 } }

const el = (tag) => `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><script type="module" src="/assets/main.ce.js"></script><body style="margin:0"><${tag} demo></${tag}>`

/** Each picture: a name, a page, and the clicks before the picture. */
const SHOTS = [
  { name: 'ranklist', html: el('spws-ranklist') },
  { name: 'ranklist-drilldown', html: el('spws-ranklist'), click: 'tbody tr' },
  { name: 'ranklist-menu', html: el('spws-ranklist'), click: 'button[aria-label="Menu"]' },
  // The Season rules window has no picture: the example data has no rules link.
  { name: 'calendar', html: el('spws-calendar') },
  { name: 'registration', html: el('spws-registration') },
  { name: 'entrylist', html: el('spws-entry-list') },
  { name: 'ftl', html: el('spws-ftl-export') },
  { name: 'revenue', html: el('spws-revenue-report') },
  { name: 'calculator', path: '/kalkulator-punktow.html' },
  { name: 'table', path: '/tabela-punktacji.html' },
]

async function shoot(dist, out) {
  mkdirSync(out, { recursive: true })
  const browser = await chromium.launch()
  const log = []
  for (const [size, viewport] of Object.entries(SIZES)) {
    for (const shot of SHOTS) {
      const context = await browser.newContext({ viewport, deviceScaleFactor: 1, reducedMotion: 'reduce', locale: 'pl-PL', timezoneId: 'Europe/Warsaw' })
      const page = await context.newPage()
      await page.clock.setFixedTime(new Date('2026-12-08T10:00:00+01:00'))
      await page.route('**/*', (route) => {
        const url = new URL(route.request().url())
        if (url.origin !== ORIGIN) return route.abort()
        if (shot.html && url.pathname === '/form.html') return route.fulfill({ contentType: 'text/html', body: shot.html })
        const file = join(dist, decodeURIComponent(url.pathname))
        if (!existsSync(file)) return route.fulfill({ status: 404, body: '' })
        return route.fulfill({ contentType: TYPES[extname(file)] ?? 'application/octet-stream', body: readFileSync(file) })
      })
      await page.goto(ORIGIN + (shot.path ?? '/form.html'))
      await page.waitForLoadState('networkidle')
      // No motion, also inside each shadow root, where a page style does not reach.
      await page.evaluate(() => {
        const css = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}'
        const add = (root) => {
          const s = document.createElement('style')
          s.textContent = css
          root.appendChild(s)
        }
        add(document.head)
        document.querySelectorAll('*').forEach((e) => e.shadowRoot && add(e.shadowRoot))
      })
      let note = ''
      if (shot.click) {
        const target = page.locator(shot.click).first()
        if (await target.count()) await target.click()
        else note = ` (no element for "${shot.click}")`
      }
      await page.waitForTimeout(shot.click ? 1500 : 300)
      const file = `${shot.name}-${size}.png`
      writeFileSync(join(out, file), await page.screenshot({ fullPage: true }))
      log.push(file + note)
      await context.close()
    }
  }
  await browser.close()
  console.log(log.join('\n'))
}

async function compare(a, b) {
  const browser = await chromium.launch()
  const page = await browser.newPage()
  let different = 0
  for (const file of readdirSync(a).filter((f) => f.endsWith('.png')).sort()) {
    const [x, y] = [a, b].map((d) => (existsSync(join(d, file)) ? readFileSync(join(d, file)).toString('base64') : null))
    if (!y) {
      console.log(`${file}: MISSING in the second folder`)
      different++
      continue
    }
    const result = await page.evaluate(async ([p, q]) => {
      const load = async (b64) => {
        const img = new Image()
        img.src = 'data:image/png;base64,' + b64
        await img.decode()
        const c = document.createElement('canvas')
        c.width = img.width
        c.height = img.height
        const ctx = c.getContext('2d')
        ctx.drawImage(img, 0, 0)
        return { w: img.width, h: img.height, d: ctx.getImageData(0, 0, img.width, img.height).data }
      }
      const [m, n] = [await load(p), await load(q)]
      if (m.w !== n.w || m.h !== n.h) return { size: `${m.w}x${m.h} against ${n.w}x${n.h}`, pixels: -1 }
      let pixels = 0
      const box = [m.w, m.h, 0, 0]
      for (let i = 0; i < m.d.length; i += 4) {
        if (m.d[i] === n.d[i] && m.d[i + 1] === n.d[i + 1] && m.d[i + 2] === n.d[i + 2] && m.d[i + 3] === n.d[i + 3]) continue
        pixels++
        const px = (i / 4) % m.w
        const py = Math.floor(i / 4 / m.w)
        box[0] = Math.min(box[0], px); box[1] = Math.min(box[1], py); box[2] = Math.max(box[2], px); box[3] = Math.max(box[3], py)
      }
      return { size: `${m.w}x${m.h}` + (pixels ? ` in the box ${box.join(',')}` : ''), pixels }
    }, [x, y])
    if (result.pixels !== 0) different++
    console.log(`${file}: ${result.pixels === -1 ? 'DIFFERENT SIZE ' + result.size : result.pixels + ' different pixels'} (${result.size})`)
  }
  await browser.close()
  console.log(different === 0 ? 'RESULT: zero different pixels' : `RESULT: ${different} picture(s) differ`)
  process.exit(different === 0 ? 0 : 1)
}

const [mode, one, two] = process.argv.slice(2)
if (mode === 'shoot') await shoot(one, two)
else if (mode === 'compare') await compare(one, two)
else {
  console.error('use: pixels.mjs shoot <dist> <out> | compare <a> <b>')
  process.exit(2)
}
