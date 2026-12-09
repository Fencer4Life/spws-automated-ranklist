// N3 of doc/plans/playwright-in-ci-brainstorm-2026-12-09.html: the drilldown window
// of the ranklist, in the real bundle (index.ce.html, its demo data, no database).
// A click on a fencer opens the window, and each way to close it closes it.
// The drilldown window is half of the ranking display, and no browser test opened it.

import { test, expect, type Page } from '@playwright/test'

const rows = (page: Page) => page.locator('spws-ranklist tr[data-tm="row-open-drilldown"]')
const dialog = (page: Page) => page.locator('spws-ranklist [role="dialog"]')

async function openFirstFencer(page: Page): Promise<string> {
  const row = rows(page).first()
  await expect(row).toBeVisible()
  const name = (await row.locator('td').nth(1).innerText()).trim()
  await row.click()
  await expect(dialog(page)).toBeVisible()
  return name
}

test.describe('Ranklist drilldown window (N3)', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/index.ce.html')
  })

  test('N3.1 a click on a fencer opens the window of that fencer, with results', async ({ page }) => {
    const name = await openFirstFencer(page)
    await expect(dialog(page)).toHaveAttribute('aria-label', name)
    await expect(dialog(page)).toHaveAttribute('aria-modal', 'true')
    await expect(dialog(page).locator('.table-section tbody tr').first()).toBeVisible()
  })

  test('N3.2 the close button closes the window', async ({ page }) => {
    await openFirstFencer(page)
    await dialog(page).locator('button[data-tm="close"]').click()
    await expect(dialog(page)).toHaveCount(0)
    await expect(rows(page).first()).toBeVisible()
  })

  test('N3.3 the Escape key closes the window', async ({ page }) => {
    await openFirstFencer(page)
    await page.keyboard.press('Escape')
    await expect(dialog(page)).toHaveCount(0)
  })

  test('N3.4 a click outside the window closes it, a click inside does not', async ({ page }) => {
    await openFirstFencer(page)
    await dialog(page).locator('.modal-head').click()
    await expect(dialog(page)).toBeVisible()
    await page.locator('spws-ranklist .modal-overlay').click({ position: { x: 5, y: 5 } })
    await expect(dialog(page)).toHaveCount(0)
  })
})
