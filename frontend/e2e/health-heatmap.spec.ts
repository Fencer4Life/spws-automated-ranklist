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
  await page.locator('.tnav.r').click()
  await page.locator('[role="tab"]').nth(10).click()
  await expect(page.locator('.where')).toHaveText('Tab 11 of 11: Season rules')
  await expect.poll(() => inView(10)).toBe(true)

  // the ranklist: the frame draws the real form in its phone layout, with a box on each control
  await page.locator('.tnav.l').click()
  await page.locator('.tnav.l').click()
  await page.locator('[role="tab"]').nth(2).click()
  await expect(page.locator('.where')).toHaveText('Tab 3 of 11: Ranklist form')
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
