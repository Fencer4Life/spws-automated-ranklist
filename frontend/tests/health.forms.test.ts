// HFORM.01–HFORM.24 — the form tabs of the Health dashboard: the tiles, the table
// of UI elements, the column Look at, the steps of the registration, the places,
// and the heat map. The accepted mock is the reference
// (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5, function drawForm).
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 5.
// Each row of this file is invented.
import { describe, it, expect, vi, beforeAll, afterAll } from 'vitest'
import { render, fireEvent, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import { setLocale } from '../src/lib/locale.svelte'
import { parseReport, type Filters, type RawReport } from '../src/lib/health/slice'
import {
  elementRows, elementNames, stepNames, formTiles, formViews, placeRows, registrationFunnel, heatNotes, elementKind, openerRate,
} from '../src/lib/health/forms'
import {
  measure, contentBottom, heatBoxes, sketchPlaces, elementDoc, pageDoc, frameBase, frameOf, findNamed, scopeBottom, FRAMES, RAMP_USE, RAMP_CONF,
  PHONE_WIDTH, DESKTOP_WIDTH, type Place,
} from '../src/lib/health/heatmap'
import { FORMS } from '../src/lib/telemetry/registry'
import { healthTabs, RELEASED_TABS, tabLabel, formName } from '../src/lib/health/tabs'
import FormTab from '../src/components/health/FormTab.svelte'
import ElementTable from '../src/components/health/ElementTable.svelte'
import HeatMap from '../src/components/health/HeatMap.svelte'
import HealthDashboard from '../src/components/health/HealthDashboard.svelte'
import type { HealthData } from '../src/lib/health/database'

// The tests read the English texts. HFORM.23 reads the Polish texts.
beforeAll(() => setLocale('en'))
afterAll(() => setLocale('pl'))

const F: Filters = {
  period: '7', from: '2026-12-07', to: '2026-12-13', group: 'day', days: 'all', hours: 'all', device: 'all', place: 'all',
}
const DAYS = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13']
const BEFORE = ['2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06']

// action: 1 use, 2 rage, 3 dead, 4 invalid, 5 step, 6 request, 7 error; device: 1 phone, 2 desktop
const NAMES: RawReport['names'] = [
  [1, 'form', '', 'registration'], [2, 'form', '', 'entrylist'], [3, 'form', '', 'ranklist'],
  [10, 'place', '', 'page'], [11, 'place', '', 'calendar'], [12, 'place', '', 'form'],
  [20, 'element', 'registration', 'surname'], [21, 'element', 'registration', 'consent-send'],
  [22, 'element', 'registration', 'identity'], [23, 'element', 'registration', 'consent'],
  [24, 'element', 'registration', 'payment'], [25, 'element', 'registration', 'identity-check'],
  [26, 'element', 'registration', 'closed'], [27, 'element', 'registration', 'edit-entry'],
  [28, 'element', 'registration', 'rpc-fn-register'], [29, 'element', 'registration', 'render-error'],
  [30, 'element', 'registration', 'birth-year'], [31, 'element', 'registration', 'old-button'],
  [32, 'element', 'registration', 'first-name'],
  [50, 'element', 'entrylist', 'search'], [51, 'element', 'entrylist', 'filter-weapon'],
]
const view = (day: string, hour: number, form: number, place: number, device: number, views: number, noaction = 0): RawReport['views'][number] =>
  [day, hour, form, place, device, views, noaction, 0, 0, 0, 0, 0, 0, 0, 0, 0]
const count = (day: string, name: number, place: number, action: number, device: number, n: number, ms = 0, bytes = 0): RawReport['counts'][number] =>
  [day, name, place, action, device, n, ms, bytes]

const RAW: RawReport = {
  names: NAMES,
  views: [
    // registration: 100 views in the period, 60 on a phone; 80 in the calendar window, 20 on its own page
    view('2026-12-07', 10, 1, 11, 1, 60, 12),
    view('2026-12-07', 10, 1, 11, 2, 20, 3),
    view('2026-12-08', 20, 1, 10, 2, 20, 5),
    // the period before: 50 views
    view('2026-12-01', 10, 1, 11, 1, 50),
    // the entry list: 50 from the registration form, 50 in the calendar window
    view('2026-12-09', 11, 2, 12, 1, 30),
    view('2026-12-09', 11, 2, 12, 2, 20),
    view('2026-12-09', 12, 2, 11, 2, 50),
  ],
  counts: [
    count('2026-12-07', 20, 11, 1, 1, 30), // surname: 30 on a phone
    count('2026-12-08', 20, 10, 1, 2, 20), //  and 20 on a desktop
    count('2026-12-01', 20, 11, 1, 1, 25), //  the period before: 25
    count('2026-12-07', 21, 11, 1, 1, 20), // consent-send
    count('2026-12-08', 21, 10, 1, 2, 10),
    count('2026-12-08', 30, 10, 1, 2, 8), //  birth-year: desktop only -> phone gap
    count('2026-12-08', 30, 10, 4, 2, 1), //  one refused value
    count('2026-12-07', 32, 11, 1, 1, 10), // first-name
    count('2026-12-07', 32, 11, 2, 1, 2), //  rage
    count('2026-12-07', 32, 11, 4, 1, 2), //  refused -> 4 signals for each 100 views: confusion
    count('2026-12-07', 27, 11, 1, 1, 2), //  edit-entry: 2 on a phone, 2 on a desktop
    count('2026-12-08', 27, 10, 1, 2, 2),
    count('2026-12-07', 31, 11, 1, 1, 3), //  old-button: a name with no data-tm today
    // steps
    count('2026-12-07', 22, 11, 5, 1, 50), count('2026-12-08', 22, 10, 5, 2, 30), // identity 80
    count('2026-12-07', 23, 11, 5, 1, 40), count('2026-12-08', 23, 10, 5, 2, 22), // consent 62
    count('2026-12-07', 24, 11, 5, 1, 20), count('2026-12-08', 24, 10, 5, 2, 8), //  payment 28
    count('2026-12-07', 25, 11, 5, 1, 9), //  identity-check
    count('2026-12-08', 26, 10, 5, 2, 6), //  closed
    // requests and errors
    count('2026-12-07', 28, 11, 6, 1, 200, 60000, 100000),
    count('2026-12-07', 28, 11, 7, 1, 2),
    count('2026-12-08', 29, 10, 7, 2, 1),
    // the entry list
    count('2026-12-09', 50, 12, 1, 1, 10),
    count('2026-12-09', 51, 11, 1, 2, 5),
  ],
  size: { bytes: 100000, limit_kb: 10000, keep_days: 62, names: 21, view_rows: 7, count_rows: 27 },
}
const REPORT = parseReport(RAW)
const REG_NAMES = ['birth-year', 'club', 'consent-send', 'edit-entry', 'first-name', 'surname']

describe('the numbers of a form tab (mock: drawForm, elStats)', () => {
  it('HFORM.01 each UI element: uses, uses for each 100 views, phone and desktop, the change, the three signals of confusion', () => {
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    const surname = rows.find((r) => r.name === 'surname')!
    expect(surname).toMatchObject({ uses: 50, per100: 50, ph100: 50, de100: 50, prev: 25, change: 100, rage: 0, dead: 0, invalid: 0, conf100: 0 })
    const first = rows.find((r) => r.name === 'first-name')!
    expect(first).toMatchObject({ uses: 10, rage: 2, invalid: 2, conf100: 4, change: null })
    // a name of the code with no count: zero, the flag Never used
    expect(rows.find((r) => r.name === 'club')).toMatchObject({ uses: 0, per100: 0, flag: 'never' })
  })

  it('HFORM.02 the table ignores the filter Hours; the filters Days, Device and Opened from apply', () => {
    const night = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, { ...F, hours: 'night' })
    expect(night.find((r) => r.name === 'surname')).toMatchObject({ uses: 50, per100: 50 })
    const phone = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, { ...F, device: 'phone' })
    expect(phone.find((r) => r.name === 'surname')).toMatchObject({ uses: 30, per100: 50 })
    const page = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, { ...F, place: 'page' })
    expect(page.find((r) => r.name === 'surname')).toMatchObject({ uses: 20, per100: 100 })
    const monday = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, { ...F, days: '1' })
    expect(monday.find((r) => r.name === 'surname')).toMatchObject({ uses: 30, per100: 37.5 }) // 30 of 80 views
  })

  it('HFORM.03 steps, requests and errors are not UI elements; a name with counts and no data-tm today stays', () => {
    const names = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F).map((r) => r.name)
    expect(names).not.toContain('identity')
    expect(names).not.toContain('rpc-fn-register')
    expect(names).not.toContain('render-error')
    expect(names).toContain('old-button')
    // the names of the code: the generated list without the steps of the Form registry
    expect(stepNames('registration')).toEqual(expect.arrayContaining(['identity', 'consent', 'payment', 'closed']))
    expect(elementNames('registration')).toEqual(expect.arrayContaining(['surname', 'consent-send', 'birth-year']))
    expect(elementNames('registration')).not.toContain('payment')
    expect(stepNames('calculator')).toEqual([])
    expect(elementNames('calculator')).toEqual(expect.arrayContaining(['participants', 'result-box']))
  })

  it('HFORM.04 the rows go from the most used down, and each row has the first rule of the column Look at', () => {
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    expect(rows.map((r) => r.name)).toEqual(['surname', 'consent-send', 'first-name', 'birth-year', 'edit-entry', 'old-button', 'club'])
    expect(rows.map((r) => r.flag)).toEqual(['core', 'core', 'conf', 'gap', null, null, 'never'])
  })

  it('HFORM.05 the tiles: views and the change, actions in a view, views with no action, the phone share', () => {
    const t = formTiles(REPORT, 'registration', DAYS, BEFORE, F)
    expect(t).toMatchObject({ views: 100, before: 50, change: { pct: 100, up: true }, phone: 60, noaction: 20 })
    // the uses of all UI elements (50 + 30 + 8 + 10 + 4 + 3) for each view
    expect(t.actions).toBeCloseTo(1.05)
    // the filter Hours applies to the views and to the views with no action
    expect(formTiles(REPORT, 'registration', DAYS, BEFORE, { ...F, hours: 'evening' })).toMatchObject({ views: 20, noaction: 25 })
    expect(formViews(REPORT, 'registration', DAYS, { ...F, hours: 'evening' }, { hours: false })).toBe(100)
    expect(formTiles(REPORT, 'ranklist', DAYS, BEFORE, F)).toMatchObject({ views: 0, actions: null, noaction: null, phone: null })
  })

  it('HFORM.06 the tiles: the request errors and the render errors of this form only', () => {
    const t = formTiles(REPORT, 'registration', DAYS, BEFORE, F)
    expect(t.requestErrors).toBeCloseTo(1) // 2 errors of 200 requests
    expect(t.renderErrors).toBe(1)
    expect(formTiles(REPORT, 'entrylist', DAYS, BEFORE, F)).toMatchObject({ requestErrors: null, renderErrors: 0 })
  })

  it('HFORM.07 the places: the views, the share and the phone share of each place, and the number of each form', () => {
    expect(placeRows(REPORT, 'registration', ['calendar', 'page'], DAYS, F)).toEqual([
      { place: 'calendar', views: 80, share: 80, phone: 75, extra: 25 }, // payment: 20 of 80 views
      { place: 'page', views: 20, share: 20, phone: 0, extra: 40 }, //      payment: 8 of 20 views
    ])
    expect(placeRows(REPORT, 'entrylist', ['calendar', 'form', 'page'], DAYS, F)).toEqual([
      { place: 'calendar', views: 50, share: 50, phone: 0, extra: 10 }, // filters and search: 5 for each 50 views
      { place: 'form', views: 50, share: 50, phone: 60, extra: 20 },
      { place: 'page', views: 0, share: 0, phone: null, extra: null },
    ])
    // the table compares the places: the filter Opened from does not apply to it
    expect(placeRows(REPORT, 'registration', ['calendar', 'page'], DAYS, { ...F, place: 'page' })[0].views).toBe(80)
  })

  it('HFORM.08 the steps of the registration: of 100 views, how many reach each step; the largest loss; the side steps', () => {
    const f = registrationFunnel(REPORT, DAYS, F)
    expect(f.steps.map((s) => [s.key, s.per100, s.loss])).toEqual([
      ['views', 100, 0], ['identity', 80, 20], ['consent', 62, 18], ['send', 30, 32], ['payment', 28, 2],
    ])
    expect(f.biggest).toEqual({ key: 'send', loss: 32 })
    expect(Object.fromEntries(f.side.map((s) => [s.key, s.per100]))).toEqual({
      identity_check: 9, closed: 6, expired: 0, external: 0, not_found: 0, edit_entry: 4, entry_list: 0,
    })
    expect(registrationFunnel(REPORT, ['2026-12-13'], F).biggest).toBeNull()
  })

  it('HFORM.09 the sentences of the heat map: the most used, almost no use, the most confusion, the phone gaps', () => {
    const notes = heatNotes(elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F))
    expect(notes.most?.name).toBe('surname')
    expect(notes.cold).toEqual(['club'])
    expect(notes.confused?.name).toBe('first-name')
    expect(notes.gaps).toEqual(['birth-year'])
    expect(heatNotes([]).most).toBeNull()
  })

  it('HFORM.10 the kind of a UI element: a step, a read, the kind that the picture measured, else a control', () => {
    expect(elementKind('read-end', 'table')).toBe('read')
    expect(elementKind('payment', 'registration')).toBe('step')
    expect(elementKind('surname', 'registration', 'input')).toBe('input')
    expect(elementKind('surname', 'registration')).toBe('control')
  })
})

describe('the heat map (decision M1 A: the real form with example data, coloured in place)', () => {
  it('HFORM.11 the places: each element with a data-tm name, in the shadow roots too; no element that is not on the screen', () => {
    document.body.innerHTML = `
      <button data-tm="a">A</button><select data-tm="b"></select><div data-tm="c" data-tm-kind="area"></div>
      <a data-tm="hidden" href="#">h</a><a data-tm="away" href="#">x</a><div id="host"></div>`
    const host = document.getElementById('host')!.attachShadow({ mode: 'open' })
    host.innerHTML = '<input data-tm="d"><a data-tm="e" href="#">e</a>'
    const rect = (x: number, y: number, w: number, h: number) => () => ({ x, y, left: x, top: y, width: w, height: h, right: x + w, bottom: y + h, toJSON() {} }) as DOMRect
    const at = (sel: string, root: ParentNode, r: () => DOMRect) => ((root.querySelector(sel) as HTMLElement).getBoundingClientRect = r)
    at('[data-tm="a"]', document, rect(10, 20, 100, 30))
    at('[data-tm="b"]', document, rect(10, 60, 100, 30))
    at('[data-tm="c"]', document, rect(0, 100, 300, 80))
    at('[data-tm="hidden"]', document, rect(0, 0, 0, 0)) //  no size
    at('[data-tm="away"]', document, rect(-400, 0, 300, 40)) // a closed menu, left of the screen
    at('[data-tm="d"]', host, rect(10, 200, 120, 30))
    at('[data-tm="e"]', host, rect(140, 200, 60, 30))
    const places = measure(document, 375)
    expect(places.map((p) => [p.name, p.kind])).toEqual([['a', 'button'], ['b', 'select'], ['c', 'area'], ['d', 'input'], ['e', 'link']])
    expect(places[0]).toMatchObject({ x: 10, y: 20, w: 100, h: 30 })
    // the height of the form: the lowest edge of an element with a size, not the height of the frame
    expect(contentBottom(document)).toBe(230)
    document.body.innerHTML = ''
  })

  it('HFORM.12 the colour of a box: seven steps of one ramp, from the value against the largest value; zero has no colour', () => {
    const places: Place[] = ['surname', 'club', 'first-name', 'x'].map((name, i) => ({ name, x: 0, y: i * 40, w: 100, h: 30, kind: 'input' }))
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    const use = heatBoxes(places, rows, 'use')
    expect(use.map((b) => [b.name, b.step])).toEqual([['surname', 6], ['club', -1], ['first-name', 1], ['x', -1]])
    expect(use[0].fill).toBe(RAMP_USE[6])
    expect(use[0].ink).toBe('#fff')
    expect(use[2].ink).toBe('#191919')
    const conf = heatBoxes(places, rows, 'conf')
    expect(conf.find((b) => b.name === 'first-name')).toMatchObject({ step: 6, fill: RAMP_CONF[6], value: 4 })
    expect(RAMP_USE).toHaveLength(7)
    expect(RAMP_CONF).toHaveLength(7)
  })

  it('HFORM.13 the sketch: one box for each UI element, one column on a phone, three columns on a desktop', () => {
    const phone = sketchPlaces(['a', 'b', 'c', 'd'], PHONE_WIDTH)
    expect(new Set(phone.map((p) => p.x)).size).toBe(1)
    expect(phone.map((p) => p.name)).toEqual(['a', 'b', 'c', 'd'])
    const desk = sketchPlaces(['a', 'b', 'c', 'd'], DESKTOP_WIDTH)
    expect(new Set(desk.map((p) => p.x)).size).toBe(3)
    expect(desk.every((p) => p.x + p.w <= DESKTOP_WIDTH)).toBe(true)
  })

  it('HFORM.14 the frame: the demo element on the same origin with the bundle; a plain page that sends no count', () => {
    expect(frameBase('', 'https://example.test/app/index.html?admin=1')).toBe('https://example.test/app/')
    expect(frameBase('https://cdn.test/spws', 'https://site.test/ranking/')).toBe('https://cdn.test/spws/')
    const doc = elementDoc('spws-ranklist', 'https://cdn.test/spws/')
    expect(doc).toContain('<base href="https://cdn.test/spws/">')
    expect(doc).toContain('<spws-ranklist demo asset-base="https://cdn.test/spws/"></spws-ranklist>')
    expect(doc).toContain('<script type="module" src="https://cdn.test/spws/assets/main.ce.js"></script>')
    const page = pageDoc(
      '<!doctype html><html><head><title>T</title></head><body><div data-supabase-cert-url="https://x.test" data-supabase-cert-key="k" id="cfg"></div><p>text</p></body></html>',
      'https://cdn.test/spws/',
    )
    expect(page).toContain('<base href="https://cdn.test/spws/">')
    // the page keeps its database address for its own data, and data-tm-off stops its counts (TM.44d)
    expect(page).toContain('data-supabase-cert-url="https://x.test"')
    expect(page).toMatch(/<html[^>]* data-tm-off=""/)
    expect(page).toContain('<p>text</p>')
  })

  it('HFORM.15 each form of the Form registry has a frame or a sketch; the frame forms are the ones whose example data shows the controls', () => {
    expect(Object.keys(FRAMES).sort()).toEqual(['calculator', 'calendar', 'ranklist', 'table'])
    expect(FRAMES.ranklist).toEqual({ kind: 'element', tag: 'spws-ranklist' })
    expect(FRAMES.table).toEqual({ kind: 'page', file: 'tabela-punktacji.html' })
    for (const f of FORMS) expect(elementNames(f.id).length).toBeGreaterThan(0)
  })
})

describe('the components of a form tab', () => {
  it('HFORM.16 the form tab: the title with the period, the six tiles of the mock', () => {
    const { container } = render(FormTab, { props: { form: 'registration', report: REPORT, filters: F } })
    expect(container.querySelector('.sec')?.textContent).toBe('1 · Registration · 7 Dec 2026 to 13 Dec 2026')
    const tiles = [...container.querySelectorAll('.tile')].map((t) => [t.querySelector('.k')?.textContent, t.querySelector('.v')?.textContent])
    expect(tiles).toEqual([
      ['Views', '100'], ['Actions in a view', '1.1'], ['Views with no action', '20 %'],
      ['Phone share', '60 %'], ['Request errors', '1.0 %'], ['Render errors', '1'],
    ])
    expect(container.textContent).toContain('▲ +100 % against the period before')
  })

  it('HFORM.17 too few views: a note says that a difference is possibly chance', () => {
    const few = render(FormTab, { props: { form: 'ranklist', report: REPORT, filters: F } })
    expect(few.container.querySelector('.note.few')?.textContent).toContain('The period has 0 views of this form.')
    const many = render(FormTab, { props: { form: 'registration', report: REPORT, filters: F } })
    expect(many.container.querySelector('.note.few')).toBeNull()
  })

  it('HFORM.18 a form with two places or more has the table of the places; a form with one place has none', () => {
    const reg = render(FormTab, { props: { form: 'registration', report: REPORT, filters: F } })
    const table = reg.container.querySelector('table.places') as HTMLTableElement
    expect([...table.querySelectorAll('th')].map((t) => t.textContent)).toEqual(['Opened from', 'Views', 'Share', 'Phone share', 'Reach the payment step'])
    expect([...table.querySelectorAll('tbody tr')].map((r) => [...r.querySelectorAll('td')].map((d) => d.textContent))).toEqual([
      ['Calendar window', '80', '80 %', '75 %', '25 %'],
      ['Own page', '20', '20 %', '0 %', '40 %'],
    ])
    const rank = render(FormTab, { props: { form: 'ranklist', report: REPORT, filters: F } })
    expect(rank.container.querySelector('table.places')).toBeNull()
  })

  it('HFORM.19 the registration has its steps and the side steps; the entry list says what it does not count', () => {
    const reg = render(FormTab, { props: { form: 'registration', report: REPORT, filters: F } })
    const steps = [...reg.container.querySelectorAll('.funnel .stp')].map((s) => s.textContent)
    expect(steps).toEqual(['The form opens100', 'Identity step80', 'Consent step62', 'Sends30', 'Payment details shown28'])
    expect([...reg.container.querySelectorAll('.funnel .arr.big')].map((a) => a.textContent)).toEqual(['→−20', '→−18', '→−32'])
    expect(reg.container.textContent).toContain('The largest loss is before “Sends”: 32 of 100 views do not continue.')
    expect(reg.container.querySelector('table.side')?.textContent).toContain('Identity check9')
    const list = render(FormTab, { props: { form: 'entrylist', report: REPORT, filters: F } })
    expect(list.container.textContent).toContain('Not counted: the remove and edit buttons of each row.')
    expect(list.container.querySelector('.funnel')).toBeNull()
  })

  it('HFORM.20 the table of UI elements: one row for each, the column Look at, and the text that says how to read each column', () => {
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    const { container } = render(ElementTable, { props: { form: 'registration', rows, kinds: { surname: 'input' } } })
    const heads = [...container.querySelectorAll('table.elements th')].map((t) => t.textContent)
    expect(heads).toEqual(['UI element', 'Kind', 'Uses', 'For each 100 views', 'Phone', 'Desktop', 'Change', 'Rage', 'No action', 'Refused', 'Look at'])
    const first = [...container.querySelectorAll('table.elements tbody tr')][0]
    expect([...first.querySelectorAll('td')].map((d) => d.textContent)).toEqual(['surname', 'field', '50', '50.0', '50.0', '50.0', '+100 %', '0', '0', '0', 'Core'])
    expect([...container.querySelectorAll('table.elements .flag')].map((f) => f.textContent)).toEqual(['Core', 'Core', 'Confusion', 'Phone gap', 'Never used'])
    expect(container.querySelector('.how h4')?.textContent).toBe('How to read this table')
    expect(container.querySelectorAll('.how tbody tr')).toHaveLength(9)
    expect(container.textContent).toContain('a count of a UI element has no hour')
  })

  it('HFORM.21 the heat map: the sketch when the form has no frame; the switch Use / Confusion colours the boxes again; the sentences', async () => {
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    const { container } = render(HeatMap, { props: { form: 'registration', names: REG_NAMES, rows, device: 'all' } })
    expect(container.querySelector('iframe')).toBeNull()
    expect(container.querySelector('.card .sub')?.textContent).toContain('the picture is a sketch')
    const box = (name: string) => container.querySelector(`rect.box[data-name="${name}"]`) as SVGRectElement
    expect(box('surname').getAttribute('fill')).toBe(RAMP_USE[6])
    expect(box('club').getAttribute('stroke-dasharray')).toBe('4 3')
    await fireEvent.click([...container.querySelectorAll('.seg button')][1] as HTMLElement) // Confusion
    expect(box('first-name').getAttribute('fill')).toBe(RAMP_CONF[6])
    expect(container.querySelector('h4')?.textContent).toBe('Confusion: signals for each 100 views')
    const notes = container.querySelector('.notes')?.textContent ?? ''
    expect(notes).toContain('Most used: surname, 50.0 uses for each 100 views.')
    expect(notes).toContain('Almost no use: club.')
    expect(notes).toContain('Phone gap: birth-year.')
  })

  it('HFORM.22 a form with a frame draws the real form in a frame of the same origin, with no telemetry address and no input', () => {
    const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
    const { container } = render(HeatMap, { props: { form: 'ranklist', names: ['filter-weapon'], rows, device: 'phone' } })
    const frame = container.querySelector('iframe') as HTMLIFrameElement
    expect(frame).not.toBeNull()
    expect(frame.getAttribute('srcdoc')).toContain('<spws-ranklist demo')
    expect(frame.getAttribute('width')).toBe(String(PHONE_WIDTH))
    expect(frame.hasAttribute('inert')).toBe(true)
    expect(frame.getAttribute('tabindex')).toBe('-1')
    expect(container.textContent).toContain('The picture of the form loads')
  })
})

describe('the shell with the form tabs', () => {
  function load() {
    const data: HealthData = { snapshots: [], secrets: [], now: {
      db_bytes: 1, files_bytes: 1, audit_day_bytes: 1, audit_day_rows: 1, keep_days: 30, limit_db_mb: 250, limit_files_mb: 500,
      limit_audit_day_kb: 2000, tables: [], connections: { total: 1, active: 1, max: 60 }, queues: { recompute: 0 }, audit_last_move: null,
      telemetry: { bytes: 1, limit_kb: 10000, keep_days: 62, names: 1, view_rows: 1, count_rows: 1 },
    } }
    return {
      health: vi.fn(async () => data),
      report: vi.fn(async () => RAW),
      saveSecret: vi.fn(async () => {}),
      deleteSecret: vi.fn(async () => {}),
    }
  }

  it('HFORM.23 the form tab is Polish when the language is Polish', async () => {
    setLocale('pl')
    try {
      const rows = elementRows(REPORT, 'registration', REG_NAMES, DAYS, BEFORE, F)
      const { container } = render(ElementTable, { props: { form: 'registration', rows, kinds: {} } })
      expect([...container.querySelectorAll('table.elements th')].map((t) => t.textContent).slice(0, 4)).toEqual(['Element UI', 'Rodzaj', 'Użycia', 'Na 100 odsłon'])
      expect([...container.querySelectorAll('table.elements .flag')].map((f) => f.textContent)).toEqual(['Rdzeń', 'Rdzeń', 'Dezorientacja', 'Luka na telefonie', 'Nieużywany'])
      const tab = render(FormTab, { props: { form: 'registration', report: REPORT, filters: F } })
      expect(tab.container.querySelector('.sec')?.textContent).toBe('1 · Formularz zgłoszenia · 7 gru 2026 – 13 gru 2026')
      expect(tab.container.textContent).not.toMatch(/health_[a-z]/)
    } finally {
      setLocale('en')
    }
  })

  it('HFORM.24 the strip has each tab of the Form registry; a form tab draws its form, the filter Opened from has the places of the form, and a new tab reads nothing again', async () => {
    expect(RELEASED_TABS.map((t) => t.id)).toEqual(healthTabs().map((t) => t.id))
    // The number of tabs comes from the Form registry: two health tabs and one tab for each form.
    const total = FORMS.length + 2
    expect(RELEASED_TABS).toHaveLength(total)
    const l = load()
    const { container } = render(HealthDashboard, { props: { env: 'PROD', seasonStart: '2026-09-01', today: '2026-12-13', load: l } })
    await waitFor(() => expect(container.querySelector('.tiles')).not.toBeNull())
    const reads = l.report.mock.calls.length
    const tabs = () => [...container.querySelectorAll('[role="tab"]')] as HTMLElement[]
    expect(tabs()).toHaveLength(total)
    const at = (id: string) => healthTabs().findIndex((t) => t.id === id)
    await fireEvent.click(tabs()[at('registration')])
    await tick()
    expect(container.querySelector('.where')?.textContent).toBe(`Tab ${at('registration') + 1} of ${total}: Registration form`)
    expect(container.querySelector('.sec')?.textContent).toContain('1 · Registration ·')
    const places = [...container.querySelectorAll('.seg[data-k="place"] button')].map((b) => b.textContent)
    expect(places).toEqual(['All', 'Calendar window', 'Own page'])
    await fireEvent.click(container.querySelectorAll('.seg[data-k="place"] button')[2] as HTMLElement)
    expect(container.querySelector('.tile .v')?.textContent).toBe('20')
    // a tab with one place: the filter is gone, and its value goes back to All
    await fireEvent.click(tabs()[at('ranklist')])
    await tick()
    expect(container.querySelector('.seg[data-k="place"]')).toBeNull()
    await fireEvent.click(tabs()[at('registration')])
    await tick()
    expect(container.querySelector('.seg[data-k="place"] button.on')?.textContent).toBe('All')
    expect(l.report.mock.calls.length).toBe(reads)
  })
})

// HFORM.25–HFORM.27 — a window of the Form registry: the drilldown modal (plan
// doc/plans/telemetry-drilldown-modal-form-plan-2026-12-09.html, signed 9 Dec 2026).
// Each row is invented.
describe('a window: the tab of the drilldown modal', () => {
  // names: 1 form ranklist, 2 form drilldown, 10 place page, 13 place ranklist, 60 the opener, 61 close
  const WIN: RawReport = {
    names: [
      [1, 'form', '', 'ranklist'], [2, 'form', '', 'drilldown'], [10, 'place', '', 'page'], [13, 'place', '', 'ranklist'],
      [60, 'element', 'ranklist', 'row-open-drilldown'], [61, 'element', 'drilldown', 'close'],
    ],
    views: [
      view('2026-12-07', 10, 1, 10, 1, 150), // ranklist: 150 views on a phone
      view('2026-12-08', 20, 1, 10, 2, 50), //  and 50 on a desktop
      view('2026-12-07', 10, 2, 13, 1, 60), //  drilldown: 60 views
    ],
    counts: [
      count('2026-12-07', 60, 10, 1, 1, 45), // the opener: 45 uses on a phone
      count('2026-12-08', 60, 10, 1, 2, 15), //  and 15 on a desktop
      count('2026-12-07', 61, 13, 1, 1, 40), // close
    ],
    size: { bytes: 1, limit_kb: 10000, keep_days: 62, names: 6, view_rows: 3, count_rows: 3 },
  }
  const report = parseReport(WIN)

  it('HFORM.25 the sentence of the opener: the uses of the opener for each 100 views of the opener form; no number with no view', () => {
    expect(openerRate(report, 'drilldown', DAYS, F)).toEqual({ form: 'ranklist', rate: 30 }) // 60 opens for 200 views
    expect(openerRate(report, 'drilldown', DAYS, { ...F, device: 'phone' })).toEqual({ form: 'ranklist', rate: 30 }) // 45 / 150
    expect(openerRate(report, 'drilldown', DAYS, { ...F, device: 'desktop' })).toEqual({ form: 'ranklist', rate: 30 }) // 15 / 50
    expect(openerRate(report, 'drilldown', BEFORE, F)).toEqual({ form: 'ranklist', rate: null })
    expect(openerRate(report, 'ranklist', DAYS, F)).toBeNull() // a form with no opener
    const { container } = render(FormTab, { props: { form: 'drilldown', report, filters: F } })
    expect(container.querySelector('.opener')?.textContent).toBe('Opened from Ranklist. Opens for each 100 views of that form: 30.0')
    const none = render(FormTab, { props: { form: 'ranklist', report, filters: F } })
    expect(none.container.querySelector('.opener')).toBeNull()
  })

  it('HFORM.26 the frame of a window: the frame of its opener form and a click on the opener; the read takes only the places inside the root of the window', () => {
    expect(frameOf('drilldown')).toEqual({ ...FRAMES.ranklist, open: 'row-open-drilldown', scope: 'drilldown' })
    expect(frameOf('ranklist')).toEqual(FRAMES.ranklist)
    expect(frameOf('registration')).toBeNull()
    // A page with a row that opens the window, and the window with its root mark, inside a shadow root.
    const host = document.createElement('div')
    document.body.appendChild(host)
    const shadow = host.attachShadow({ mode: 'open' })
    shadow.innerHTML =
      '<table><tr data-tm="row-open-drilldown"><td>A</td></tr></table>' +
      '<div role="dialog" data-tm-form="drilldown"><button data-tm="close">x</button><a data-tm="tournament-link" href="#">t</a></div>'
    const rect = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(
      () => ({ top: 5, bottom: 25, left: 5, right: 105, width: 100, height: 20, x: 5, y: 5, toJSON: () => ({}) }) as DOMRect,
    )
    try {
      expect(measure(document, 375).map((p) => p.name).sort()).toEqual(['close', 'row-open-drilldown', 'tournament-link'])
      expect(measure(document, 375, 'drilldown').map((p) => p.name).sort()).toEqual(['close', 'tournament-link'])
      expect(findNamed(document, 'row-open-drilldown')?.tagName).toBe('TR')
      expect(findNamed(document, 'no-such-control')).toBeNull()
      expect(scopeBottom(document, 'drilldown')).toBe(25)
    } finally {
      rect.mockRestore()
      host.remove()
    }
  })

  it('HFORM.27 the tab of a window stands after the tab of its opener form, in its group; its texts exist in Polish and in English', () => {
    const tabs = healthTabs()
    const i = tabs.findIndex((t) => t.id === 'ranklist')
    expect(tabs[i + 1]).toMatchObject({ id: 'drilldown', kind: tabs[i].kind })
    const drilldown = tabs[i + 1]
    expect(tabLabel(drilldown)).toEqual(['Drilldown', 'modal'])
    expect(formName('drilldown')).toBe('Drilldown modal')
    setLocale('pl')
    try {
      expect(tabLabel(drilldown)).toEqual(['Karta', 'wyników'])
      expect(formName('drilldown')).toBe('Karta wyników')
      const { container } = render(FormTab, { props: { form: 'drilldown', report, filters: F } })
      expect(container.querySelector('.opener')?.textContent).toBe('Otwierane z: Ranking. Otwarcia na 100 odsłon tego formularza: 30,0')
      expect(container.textContent).not.toMatch(/health_[a-z]/)
    } finally {
      setLocale('en')
    }
  })
})
