// N2 of doc/plans/playwright-in-ci-brainstorm-2026-12-09.html: the registration form
// in the real bundle (register.html of dist-ce), with a stub in place of the database.
// A fencer types an entry, sends it and sees the payment step with its styles.
// The defect of Aug 2026 was there: the form rendered with no styles (ADR-079 amend).
//
// The event and the fencer are invented. The stub answers each request that the
// form sends on this path, and the test fails on any other request.

import { test, expect, type Page, type Route } from '@playwright/test'

const DATABASE = 'http://127.0.0.1:54321' // the LOCAL pair that register.html holds
const CODE = 'INV-N2-TEST'
const EVENT_ID = 9101
const FENCER_ID = 4242
const ENTRY_ID = 777

function isoInDays(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10)
}

const EVENT = {
  id_event: EVENT_ID,
  txt_code: CODE,
  txt_name: 'Invented Cup N2',
  txt_season_code: `SPWS-${new Date().getFullYear()}-${new Date().getFullYear() + 1}`,
  dt_start: isoInDays(40),
  dt_end: isoInDays(41),
  dt_registration_deadline: isoInDays(30),
  arr_weapons: ['EPEE', 'FOIL', 'SABRE'],
  num_entry_fee: 120,
  num_entry_fee_2w: 180,
  num_entry_fee_3w: 220,
  txt_entry_fee_currency: 'PLN',
  bool_use_spws_registration: true,
  url_registration: null,
  txt_payee: 'Invented Payee Club',
  txt_iban: 'PL00 0000 0000 0000 0000 0000 0000',
  txt_payment_source: 'EVENT',
  txt_location: 'Invented Hall',
}

interface Stub {
  created: Record<string, unknown>[]
  unknown: string[]
}

async function stubDatabase(page: Page): Promise<Stub> {
  const stub: Stub = { created: [], unknown: [] }
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  await page.route(`${DATABASE}/**`, async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path === '/rest/v1/vw_calendar' && url.searchParams.get('txt_code') === `eq.${CODE}`) return json(route, EVENT)
    if (path === '/rest/v1/vw_registration_entry_list') return json(route, [])
    if (path === '/rest/v1/rpc/fn_registration_name_suggestions') return json(route, [])
    if (path === '/rest/v1/rpc/fn_match_registration_fencer') return json(route, FENCER_ID)
    if (path === '/rest/v1/rpc/fn_create_registration') {
      stub.created.push(route.request().postDataJSON() as Record<string, unknown>)
      return json(route, ENTRY_ID)
    }
    if (path === '/rest/v1/rpc/fn_telemetry_record') return route.fulfill({ status: 204, body: '' })
    if (path === '/rest/v1/rpc/fn_telemetry_ping') return json(route, true)
    stub.unknown.push(`${route.request().method()} ${path}${url.search}`)
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{}' })
  })
  return stub
}

test.describe('Registration form in the real bundle (N2)', () => {
  test('N2.1 a fencer types an entry, sends it and sees the styled payment step', async ({ page }) => {
    const stub = await stubDatabase(page)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))

    await page.goto(`/register.html?event=${CODE}&lang=en`)
    const form = page.locator('spws-registration')

    // Step 1: who fences, and in which weapon.
    await form.locator('[data-tm="surname"]').fill('Testowy')
    await form.locator('[data-tm="first-name"]').fill('Jan')
    await form.locator('[data-tm="gender"]').selectOption('M')
    await form.locator('[data-tm="birth-year"]').fill('1970')
    await form.locator('[data-tm="birth-year"]').press('Escape')
    await form.locator('[data-tm="weapons"][value="EPEE"]').check()
    await form.locator('[data-tm="first-name"]').click() // leaves the surname box: its name form is written
    const next = form.locator('[data-tm="identity-continue"]')
    await expect(next).toBeEnabled()
    await next.click()

    // Step 2: the consent. The button sends nothing before the box is ticked.
    await form.locator('[data-tm="consent"]').check()
    await form.locator('[data-tm="consent-send"]').click()

    // Step 3: the payment details of the event, with the styles of the form.
    const panel = form.locator('.reg-panel')
    await expect(form.locator('.reg-ok')).toBeVisible()
    await expect(panel).toContainText(EVENT.txt_payee)
    await expect(panel).toContainText(EVENT.txt_iban)
    await expect(panel).toContainText('120 PLN')
    await expect(panel).toContainText(CODE)
    await expect(panel).toHaveCSS('border-top-style', 'solid')
    await expect(panel).toHaveCSS('background-color', 'rgb(13, 27, 42)')
    await expect(form.locator('.reg-ok')).toHaveCSS('color', 'rgb(74, 222, 128)')

    // The form sent what the fencer typed, linked to the matched fencer.
    expect(stub.created).toHaveLength(1)
    expect(stub.created[0]).toMatchObject({
      p_event: EVENT_ID,
      p_surname: 'TESTOWY',
      p_first_name: 'Jan',
      p_gender: 'M',
      p_birth_year: 1970,
      p_weapons: ['EPEE'],
      p_id_fencer: FENCER_ID,
    })
    expect(stub.unknown, 'each request of the form has its stub').toEqual([])
    expect(errors).toEqual([])
  })
})
