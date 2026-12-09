// HFORM.E2E — the Health dashboard on a phone width, in a real browser (plan
// telemetry-implementation-plan rev 4, release 5: "one Playwright test on a phone
// width, for the selected tab and for the heat map"). ADR-126.
//
// The page is the test page of scripts/health/serve.mjs with the example data:
// no database. The webServer of playwright.config.ts builds dist-ce first, so the
// frame of the heat map loads the main.ce.js of this checkout.
import { test, expect } from '@playwright/test'
import { rmSync } from 'node:fs'
import { buildHarness, serveHarness, giveData, ORIGIN } from '../scripts/health/serve.mjs'
import { exampleData } from '../scripts/health/example.mjs'
import { FORMS } from '../src/lib/telemetry/registry.ts'

let dist = ''
test.beforeAll(async () => {
  dist = await buildHarness()
})
test.afterAll(() => {
  if (dist) rmSync(dist, { recursive: true, force: true })
})

test.use({ viewport: { width: 375, height: 812 } })

test('HFORM.E2E on a phone, the selected tab stays in view, and the heat map colours the real form in its phone layout', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await giveData(page, { ...exampleData(), locale: 'en' })
  await serveHarness(page, dist)
  await page.goto(ORIGIN + '/harness.html')
  await page.locator('.tiles').first().waitFor()

  const strip = page.locator('[role="tablist"]')
  const inView = async (index: number) => {
    const s = await strip.boundingBox()
    const t = await page.locator('[role="tab"]').nth(index).boundingBox()
    return !!s && !!t && t.x >= s.x - 1 && t.x + t.width <= s.x + s.width + 1
  }

  // the last tab: the strip moves sideways, and the selected tab is in view
  const total = FORMS.length + 2
  const last = total - 1
  await page.locator('.tnav.r').click()
  await page.locator('[role="tab"]').nth(last).click()
  await expect(page.locator('.where')).toHaveText(`Tab ${total} of ${total}: Season rules`)
  await expect.poll(() => inView(last)).toBe(true)

  // the ranklist: the frame draws the real form in its phone layout, with a box on each control
  await page.locator('.tnav.l').click()
  await page.locator('.tnav.l').click()
  await page.locator('.tnav.l').click()
  await page.locator('[role="tab"]').nth(2).click()
  await expect(page.locator('.where')).toHaveText(`Tab 3 of ${total}: Ranklist form`)
  await expect.poll(() => inView(2)).toBe(true)
  const frame = page.locator('.heatwrap iframe')
  await expect(frame).toHaveAttribute('width', '375')
  await expect(page.locator('.heatwrap .card .sub').first()).toContainText('in the phone layout')
  await expect.poll(() => page.locator('.overlay rect.box').count(), { timeout: 20000 }).toBeGreaterThan(5)
  await expect(page.locator('.heatwrap')).toContainText(/The picture shows \d+ of \d+ UI elements/)
  // the boxes stand on the controls of the form in the frame
  const weapon = await page.locator('.overlay rect.box[data-name="filter-weapon"]').first().boundingBox()
  const inner = await page.frameLocator('.heatwrap iframe').locator('spws-ranklist').locator('[data-tm="filter-weapon"]').first().boundingBox()
  expect(weapon && inner).toBeTruthy()
  expect(Math.abs(weapon!.x - inner!.x)).toBeLessThan(3)
  expect(Math.abs(weapon!.y - inner!.y)).toBeLessThan(3)
  // the frame is a picture: it takes no click and no focus
  await expect(frame).toHaveAttribute('inert', '')
  await expect(frame).toHaveAttribute('tabindex', '-1')

  // the switch Confusion colours the boxes with the orange ramp
  await page.locator('.heatwrap .seg button').nth(1).click()
  await expect(page.locator('.heatwrap h4').first()).toHaveText('Confusion: signals for each 100 views')
  expect(errors).toEqual([])
})

// HFORM.E2E2 — the tab of a window: the drilldown modal (plan
// doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html, signed 9 Dec 2026).
// The frame draws the ranklist, opens the modal with its opener, and the boxes
// stand on the controls of the open modal, on a phone and on a desktop.
for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`HFORM.E2E2 at ${viewport.width} px, the tab Drilldown draws the open modal, and each box is on its control within 3 pixels`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(String(e)))
    await page.setViewportSize(viewport)
    await giveData(page, { ...exampleData(), locale: 'en' })
    await serveHarness(page, dist)
    await page.goto(ORIGIN + '/harness.html')
    await page.locator('.tiles').first().waitFor()
    const index = FORMS.findIndex((f) => f.id === 'drilldown') + 2
    await page.locator('[role="tab"]').nth(index).click()
    await expect(page.locator('.where')).toHaveText(`Tab ${index + 1} of ${FORMS.length + 2}: Drilldown modal`)
    await expect(page.locator('.opener')).toContainText('Opened from Ranklist.')
    await expect.poll(() => page.locator('.overlay rect.box').count(), { timeout: 20000 }).toBeGreaterThan(3)
    // only the controls of the modal have a box; the rows of the ranklist behind it have none
    await expect(page.locator('.overlay rect.box[data-name="row-open-drilldown"]')).toHaveCount(0)
    const modal = page.frameLocator('.heatwrap iframe').locator('spws-ranklist').locator('[data-tm-form="drilldown"]')
    await expect(modal).toBeVisible()
    for (const name of ['close', 'export-ods', 'tournament-link']) {
      const box = await page.locator(`.overlay rect.box[data-name="${name}"]`).first().boundingBox()
      // A phone shows the result cards and hides the table: take the control that the visitor sees.
      const inner = await modal.locator(`[data-tm="${name}"]:visible`).first().boundingBox()
      expect(box && inner, name).toBeTruthy()
      expect(Math.abs(box!.x - inner!.x), name).toBeLessThan(3)
      expect(Math.abs(box!.y - inner!.y), name).toBeLessThan(3)
    }
    expect(errors).toEqual([])
  })
}
