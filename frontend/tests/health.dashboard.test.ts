// HDASH.19–HDASH.30 — the components of the Health dashboard: the tab strip, the
// filter row, the two charts, the tab System, the tab Database, the shell, and
// the admin menu entry. The accepted mock is the reference
// (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5).
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 4.
// Each row of this file is invented.
import { describe, it, expect, vi, beforeAll, afterAll } from 'vitest'
import { tick } from 'svelte'
import { setLocale } from '../src/lib/locale.svelte'
import { render, fireEvent, waitFor } from '@testing-library/svelte'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import TabStrip from '../src/components/health/TabStrip.svelte'
import FilterRow from '../src/components/health/FilterRow.svelte'
import LineChart from '../src/components/health/LineChart.svelte'
import ColumnChart from '../src/components/health/ColumnChart.svelte'
import SystemTab from '../src/components/health/SystemTab.svelte'
import DatabaseTab from '../src/components/health/DatabaseTab.svelte'
import HealthDashboard from '../src/components/health/HealthDashboard.svelte'
import Sidebar from '../src/components/Sidebar.svelte'
import DashboardLoader from '../src/components/DashboardLoader.svelte'
import FakeDashboard from './helpers/FakeDashboard.svelte'
import type { CheckResult, MoveResult } from '../src/lib/versionGuard'
import { healthTabs } from '../src/lib/health/tabs'
import { parseReport, type Filters, type RawReport } from '../src/lib/health/slice'
import type { HealthData } from '../src/lib/health/database'
import type { AppView } from '../src/lib/types'
import { ADMIN_COMPONENTS, FORMS } from '../src/lib/telemetry/registry'
import pl from '../src/lib/locales/pl.json'
import en from '../src/lib/locales/en.json'

// The tests of the screen read the English texts. HDASH.33 reads the Polish texts.
beforeAll(() => setLocale('en'))
afterAll(() => setLocale('pl'))

const F: Filters = {
  period: '7', from: '2026-12-07', to: '2026-12-13', group: 'day', days: 'all', hours: 'all', device: 'all', place: 'all',
}

const RAW: RawReport = {
  names: [
    [1, 'form', '', 'ranklist'], [2, 'form', '', 'calendar'], [3, 'place', '', 'page'],
    [5, 'element', 'ranklist', 'filter-weapon'], [6, 'element', 'calendar', 'read-vw-calendar'],
    [7, 'element', 'ranklist', 'render-error'],
  ],
  views: [
    ['2026-12-01', 9, 1, 3, 1, 10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], // the period before
    ['2026-12-07', 9, 1, 3, 1, 10, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-07', 9, 1, 3, 2, 6, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-07', 20, 1, 3, 1, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-12', 14, 1, 3, 1, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-08', 9, 2, 3, 1, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  ],
  counts: [
    ['2026-12-08', 6, 3, 6, 1, 4, 5600, 80000],
    ['2026-12-08', 6, 3, 6, 2, 10, 3000, 200000],
    ['2026-12-08', 6, 3, 7, 1, 1, 0, 0],
    ['2026-12-09', 7, 3, 7, 2, 2, 0, 0],
  ],
  size: { bytes: 400000, limit_kb: 10000, keep_days: 62, names: 6, view_rows: 6, count_rows: 4 },
}

function health(): HealthData {
  const detail = (peer: number) => ({
    tables: [{ table: 'tbl_audit_log', bytes: 29_000_000, rows: 50000 }],
    api: {
      management: { disk_used_bytes: 900_000_000, disk_size_bytes: 2_000_000_000, requests_day: 4200, requests_7day: [] },
      workflows: [
        { workflow: 'recompute-drain.yml', name: 'Recompute drain', conclusion: 'success', at: '2026-12-13T04:02:11Z', url: 'https://example.test/run/1', timer: ['*/15 * * * *'] },
        { workflow: 'evf-sync.yml', name: 'EVF sync', conclusion: 'failure', at: '2026-12-11T05:00:00Z', url: 'https://example.test/run/2', timer: ['0 5 * * *'] },
      ],
      peer: { env: 'CERT', db_bytes: peer, files_bytes: 3_000_000 },
    },
  })
  const snap = (day: string, db: number, peer: number) => ({
    dt_day: day, txt_env: 'PROD', num_db_bytes: db, num_files_bytes: 5_000_000, num_audit_day_bytes: 100_000,
    num_audit_day_rows: 200, num_telemetry_bytes: 300_000, jsonb_detail: detail(peer),
  })
  return {
    snapshots: [snap('2026-12-11', 68_000_000, 86_000_000), snap('2026-12-12', 69_000_000, 87_000_000), snap('2026-12-13', 70_000_000, 88_000_000)],
    secrets: [{ name: 'GH_DISPATCH_PAT', expires: '2026-12-20' }],
    now: {
      db_bytes: 70_000_000, files_bytes: 5_000_000, audit_day_bytes: 120_000, audit_day_rows: 300,
      keep_days: 30, limit_db_mb: 250, limit_files_mb: 500, limit_audit_day_kb: 2000,
      tables: [{ table: 'tbl_audit_log', bytes: 30_000_000, rows: 54000 }, { table: 'tbl_result', bytes: 2_400_000, rows: 9000 }],
      connections: { total: 14, active: 2, max: 60 },
      queues: { recompute: 3 },
      audit_last_move: '2026-12-01T03:20:00Z',
      telemetry: { bytes: 400_000, limit_kb: 10000, keep_days: 62, names: 6, view_rows: 6, count_rows: 4 },
    },
  }
}

const tileText = (c: HTMLElement, key: string) =>
  [...c.querySelectorAll('.tile')].find((t) => t.querySelector('.k')?.textContent === key)?.querySelector('.v')?.textContent

describe('the tab strip (mock rev 4: one strip, two lines, the selected tab in view)', () => {
  it('HDASH.19 one strip of tabs with two lines each; the selected tab is marked; the line below gives its position', async () => {
    const onselect = vi.fn()
    const { container } = render(TabStrip, { props: { tabs: healthTabs(), selected: 'database', onselect } })
    const strip = container.querySelector('[role="tablist"]') as HTMLElement
    const tabs = [...strip.querySelectorAll('[role="tab"]')] as HTMLElement[]
    const total = healthTabs().length
    expect(tabs).toHaveLength(total)
    expect(tabs.every((b) => b.querySelectorAll('br').length === 1)).toBe(true)
    expect(tabs.filter((b) => b.getAttribute('aria-selected') === 'true').map((b) => b.textContent)).toEqual(['Databaselimits'])
    expect(tabs[1].classList.contains('on')).toBe(true)
    expect(container.querySelector('.where')?.textContent).toBe(`Tab 2 of ${total}: Database limits`)
    await fireEvent.click(tabs[healthTabs().findIndex((t) => t.id === 'registration')])
    expect(onselect).toHaveBeenCalledWith('registration')
  })

  it('HDASH.20 a line divides the health tabs, the forms and the informational positions; the arrows show only when the strip is too wide', () => {
    const { container } = render(TabStrip, { props: { tabs: healthTabs(), selected: 'system', onselect: vi.fn() } })
    const kids = [...(container.querySelector('[role="tablist"]') as HTMLElement).children]
    const seps = kids.map((k, i) => (k.classList.contains('sep') ? i : -1)).filter((i) => i >= 0)
    // after System and Database, and after the group of the forms: the six forms and the
    // drilldown modal, which stands in the group of its opener form (decision D4 of 9 Dec 2026)
    const health = healthTabs().filter((t) => t.kind === 'health').length
    const forms = healthTabs().filter((t) => t.kind === 'form').length
    expect(seps).toEqual([health, health + 1 + forms])
    // 21 Dec 2026: the Letter page and the Parts page of the invitation letter (FR-202, FR-203)
    expect(forms).toBe(9)
    // jsdom has no layout: the strip fits, so the two arrows are hidden
    expect([...container.querySelectorAll('.tnav')].map((b) => b.classList.contains('hide'))).toEqual([true, true])
    expect(container.querySelector('.tnav.l')?.getAttribute('aria-label')).toBe('Earlier tabs')
    // two tabs (release 4): no dividing line
    const two = render(TabStrip, { props: { tabs: healthTabs().slice(0, 2), selected: 'system', onselect: vi.fn() } })
    expect(two.container.querySelectorAll('.sep')).toHaveLength(0)
    expect(two.container.querySelector('.where')?.textContent).toBe('Tab 1 of 2: System health')
  })

  // ADR-128: HFORM.E2E in WebKit found it. Safari went on with the smooth move of an
  // arrow after the strip centred the selected tab, and the tab ended out of view.
  it('HDASH.20b after a selection the strip keeps the selected tab in its centre for 700 ms, and an arrow ends that time', async () => {
    const now = vi.spyOn(performance, 'now').mockReturnValue(1000)
    const tabs = healthTabs()
    const { container, rerender } = render(TabStrip, { props: { tabs, selected: 'system', onselect: vi.fn() } })
    const strip = container.querySelector('[role="tablist"]') as HTMLElement & { scrollBy: (o: ScrollToOptions) => void }
    strip.scrollBy = vi.fn()
    Object.defineProperty(strip, 'clientWidth', { configurable: true, value: 200 })
    ;[...strip.querySelectorAll<HTMLElement>('[role="tab"]')].forEach((b, i) => {
      Object.defineProperty(b, 'offsetLeft', { configurable: true, value: i * 100 })
      Object.defineProperty(b, 'offsetWidth', { configurable: true, value: 80 })
    })
    const last = tabs[tabs.length - 1].id
    const centre = (tabs.length - 1) * 100 - (200 - 80) / 2

    await rerender({ tabs, selected: last, onselect: vi.fn() })
    expect(strip.scrollLeft).toBe(centre)
    // a smooth move that still runs scrolls the strip away: the strip puts the tab back
    now.mockReturnValue(1600)
    strip.scrollLeft = 70
    await fireEvent.scroll(strip)
    expect(strip.scrollLeft).toBe(centre)
    // after 700 ms the strip scrolls freely
    now.mockReturnValue(1800)
    strip.scrollLeft = 70
    await fireEvent.scroll(strip)
    expect(strip.scrollLeft).toBe(70)
    // an arrow ends the time at once
    await rerender({ tabs, selected: tabs[0].id, onselect: vi.fn() })
    now.mockReturnValue(1900)
    await fireEvent.click(container.querySelector('.tnav.r') as HTMLElement)
    expect(strip.scrollBy).toHaveBeenCalledWith({ left: 140, behavior: 'smooth' })
    strip.scrollLeft = 140
    await fireEvent.scroll(strip)
    expect(strip.scrollLeft).toBe(140)
    now.mockRestore()
  })
})

describe('the filter row (one row slices each chart and each table)', () => {
  it('HDASH.21 the tab System: period, two dates, group, days, hours, device; each control reports its change', async () => {
    const onchange = vi.fn()
    const { container } = render(FilterRow, { props: { filters: F, tab: 'system', onchange } })
    const labels = [...container.querySelectorAll('.lbl')].map((l) => l.textContent)
    expect(labels).toEqual(['Period', 'From', 'To', 'Group by', 'Days', 'Hours', 'Device'])
    const seg = (k: string) => [...container.querySelectorAll(`.seg[data-k="${k}"] button`)] as HTMLElement[]
    expect(seg('period').map((b) => b.textContent)).toEqual(['7 days', '30 days', '90 days', 'Season', '1 year', 'All'])
    expect(seg('period').filter((b) => b.classList.contains('on')).map((b) => b.textContent)).toEqual(['7 days'])
    expect(seg('group').map((b) => b.textContent)).toEqual(['Hour', 'Day', 'Week', 'Month', 'Year'])
    expect(seg('device').map((b) => b.textContent)).toEqual(['All', 'Phone', 'Desktop'])
    await fireEvent.click(seg('period')[2])
    expect(onchange).toHaveBeenLastCalledWith({ period: '90' })
    await fireEvent.click(seg('group')[2])
    expect(onchange).toHaveBeenLastCalledWith({ group: 'week' })
    await fireEvent.click(seg('device')[1])
    expect(onchange).toHaveBeenLastCalledWith({ device: 'phone' })
    const [days, hours] = [...container.querySelectorAll('select')] as HTMLSelectElement[]
    expect(days.options).toHaveLength(10)
    expect(hours.options).toHaveLength(29) // all, four parts of the day, 24 hours
    await fireEvent.change(days, { target: { value: 'we' } })
    expect(onchange).toHaveBeenLastCalledWith({ days: 'we' })
    await fireEvent.change(hours, { target: { value: 'h7' } })
    expect(onchange).toHaveBeenLastCalledWith({ hours: 'h7' })
    // a typed date sets the period to a custom one, and keeps the two dates in sequence
    const [from, to] = [...container.querySelectorAll('input[type="date"]')] as HTMLInputElement[]
    expect([from.value, to.value]).toEqual(['2026-12-07', '2026-12-13'])
    await fireEvent.change(from, { target: { value: '2026-12-10' } })
    expect(onchange).toHaveBeenLastCalledWith({ period: 'custom', from: '2026-12-10', to: '2026-12-13' })
    await fireEvent.change(to, { target: { value: '2026-12-05' } })
    expect(onchange).toHaveBeenLastCalledWith({ period: 'custom', from: '2026-12-05', to: '2026-12-05' })
  })

  it('HDASH.22 the tab Database: the period and the two dates only, and one sentence that says why', () => {
    const { container } = render(FilterRow, { props: { filters: F, tab: 'database', onchange: vi.fn() } })
    expect([...container.querySelectorAll('.lbl')].map((l) => l.textContent)).toEqual(['Period', 'From', 'To'])
    expect(container.querySelectorAll('select')).toHaveLength(0)
    expect(container.textContent).toContain('it has one measure in a day')
  })
})

describe('the line chart (mock: dots, a thin dashed line, value labels, limit lines)', () => {
  const series = [
    { name: 'Ranklist', color: '#257de0', pts: [{ label: '7 Dec 26', y: 20 }, { label: '8 Dec 26', y: 2 }, { label: '9 Dec 26', y: 0 }] },
    { name: 'Calendar', color: '#f47230', pts: [{ label: '7 Dec 26', y: 0 }, { label: '8 Dec 26', y: 5 }, { label: '9 Dec 26', y: null }] },
  ]

  it('HDASH.23 one dot for each value and one dashed line for each series; a limit line has its text; a value that is absent has no dot', () => {
    const { container } = render(LineChart, {
      props: { series, label: 'Views over time', labels: true, lines: [{ y: 500, label: 'Free plan limit: 500', color: '#dc3c3d' }] },
    })
    const svg = container.querySelector('svg') as SVGElement
    expect(svg.getAttribute('role')).toBe('img')
    expect(svg.getAttribute('aria-label')).toBe('Views over time')
    expect(svg.querySelectorAll('circle.dot')).toHaveLength(5) // 3 + 2: the absent value has no dot
    const paths = [...svg.querySelectorAll('path.series')]
    expect(paths).toHaveLength(2)
    expect(paths.every((p) => p.getAttribute('stroke-dasharray') === '4 4')).toBe(true)
    expect(svg.querySelector('line.limit')?.getAttribute('stroke')).toBe('#dc3c3d')
    expect(svg.textContent).toContain('Free plan limit: 500')
    // the y axis reaches the limit line: 500 gives steps of 200 to 600
    expect([...svg.querySelectorAll('text.ytick')].map((t) => t.textContent)).toEqual(['0', '200', '400', '600'])
    // the value labels; the last dot always has one
    expect([...svg.querySelectorAll('text.val')].map((t) => t.textContent)).toContain('20')
    // the names at the end of the lines (two to four series)
    expect([...svg.querySelectorAll('text.end')].map((t) => t.textContent).sort()).toEqual(['Calendar', 'Ranklist'])
  })

  it('HDASH.24 the pointer shows the label and each value of that dot, the largest value first; many points get one sentence', async () => {
    const { container } = render(LineChart, { props: { series, label: 'Views over time' } })
    const hit = container.querySelector('rect.hit') as SVGElement
    await fireEvent.mouseMove(hit, { clientX: 0, clientY: 0 })
    const tip = container.querySelector('.tip') as HTMLElement
    expect(tip.style.display).toBe('block')
    expect(tip.textContent).toContain('7 Dec 26')
    expect(tip.textContent?.indexOf('Ranklist')).toBeLessThan(tip.textContent?.indexOf('Calendar') as number)
    await fireEvent.mouseLeave(hit)
    expect(tip.style.display).toBe('none')
    expect(container.textContent).not.toContain('points. Select')

    const many = Array.from({ length: 121 }, (_, i) => ({ label: `d${i}`, y: i }))
    const big = render(LineChart, { props: { series: [{ name: 'A', color: '#257de0', pts: many }], label: 'Many' } })
    expect(big.container.textContent).toContain('121 points. Select a shorter interval or a larger group')
    // no series: no chart, and no error
    expect(render(LineChart, { props: { series: [], label: 'None' } }).container.querySelectorAll('circle')).toHaveLength(0)
  })
})

describe('the column chart', () => {
  it('HDASH.25 one column for each value, with its label; the pointer shows the text of the column', async () => {
    const cols = [{ label: 'Mon', y: 20, tip: 'Monday: 20.0 views' }, { label: 'Tue', y: 2, tip: 'Tuesday: 2.0 views' }]
    const { container } = render(ColumnChart, { props: { cols, label: 'Views on an average day of the week' } })
    const svg = container.querySelector('svg') as SVGElement
    expect(svg.getAttribute('aria-label')).toBe('Views on an average day of the week')
    const bars = [...svg.querySelectorAll('path.col')]
    expect(bars).toHaveLength(2)
    expect([...svg.querySelectorAll('text.xlabel')].map((t) => t.textContent)).toEqual(['Mon', 'Tue'])
    expect([...svg.querySelectorAll('text.val')].map((t) => t.textContent)).toEqual(['20.0', '2.0'])
    // a column with no value has no label and no shape
    const empty = render(ColumnChart, { props: { cols: [{ label: 'Mon', y: 0, tip: 'none' }, { label: 'Tue', y: 3, tip: 'three' }], label: 'With an empty column' } })
    expect([...empty.container.querySelectorAll('text.val')].map((t) => t.textContent)).toEqual(['3.0'])
    await fireEvent.mouseMove(bars[1], { clientX: 5, clientY: 5 })
    expect((container.querySelector('.tip') as HTMLElement).textContent).toBe('Tuesday: 2.0 views')
  })
})

describe('the tab System', () => {
  const props = () => ({
    report: parseReport(RAW), filters: F, health: health(), today: '2026-12-13',
    onsavesecret: vi.fn(), ondeletesecret: vi.fn(),
  })

  it('HDASH.26 seven tiles of the traffic; a click on a name hides a form; a button shows the numbers as a table', async () => {
    const { container } = render(SystemTab, { props: props() })
    expect([...container.querySelectorAll('.tiles .k')].map((k) => k.textContent)).toEqual([
      'Views', 'Views in a day', 'Phone share', 'Busiest day', 'Quietest day', 'Busiest hour', 'Most viewed form',
    ])
    expect(tileText(container, 'Views')).toBe('33') // 28 of the ranklist and 5 of the calendar
    expect(tileText(container, 'Views in a day')).toBe('4.7')
    expect(tileText(container, 'Phone share')).toBe('82 %') // 27 of 33
    expect(tileText(container, 'Busiest day')).toBe('Monday')
    expect(tileText(container, 'Busiest hour')).toBe('09:00')
    expect(tileText(container, 'Most viewed form')).toBe('Ranklist')
    expect([...container.querySelectorAll('.tile')].find((t) => t.querySelector('.k')?.textContent === 'Most viewed form')?.querySelector('.s')?.textContent).toBe('28 views')
    // 33 views against 10 in the 7 days before
    expect(container.querySelector('.tiles .up')?.textContent).toBe('▲ +230 %')
    expect(container.querySelector('.sec')?.textContent).toBe('1 · Traffic of the public forms · 7 Dec 2026 to 13 Dec 2026')

    // the legend has one name for each form of the Form registry
    const legend = [...container.querySelectorAll('.legend button')] as HTMLElement[]
    const forms = FORMS.length
    expect(legend).toHaveLength(forms)
    expect(container.querySelectorAll('svg')[0].querySelectorAll('path.series')).toHaveLength(forms)
    const calendar = FORMS.findIndex((f) => f.id === 'calendar')
    await fireEvent.click(legend[calendar])
    expect(legend[calendar].classList.contains('off')).toBe(true)
    expect(container.querySelectorAll('svg')[0].querySelectorAll('path.series')).toHaveLength(forms - 1)
    expect(tileText(container, 'Views')).toBe('28')

    await fireEvent.click(container.querySelector('.linkbtn') as HTMLElement)
    const table = container.querySelector('.card table') as HTMLElement
    expect(table.querySelectorAll('tbody tr')).toHaveLength(7) // 7 days: less than the 14 groups of the table
    expect(table.querySelector('tbody tr')?.textContent).toContain('7 Dec 26')
    expect(container.querySelector('.linkbtn')?.textContent).toBe('show the chart')
  })

  it('HDASH.27 the scheduled work and the data flow from the Health snapshot; the admin writes the date of a secret', async () => {
    const p = props()
    const { container } = render(SystemTab, { props: p })
    const secs = [...container.querySelectorAll('.sec')].map((s) => s.textContent)
    expect(secs[1]).toBe('2 · Scheduled work · Health snapshot of 13 Dec 2026')
    expect(secs[2]).toBe('3 · Data flow and errors')
    const work = container.querySelector('table.work') as HTMLElement
    expect([...work.querySelectorAll('th')].map((h) => h.textContent)).toEqual(['Workflow', 'Timer', 'Last run', 'State'])
    const rows = [...work.querySelectorAll('tbody tr')]
    expect(rows[0].textContent).toContain('evf-sync.yml') // the failed run is the first row
    expect(rows[0].querySelector('.st.bad a')?.getAttribute('href')).toBe('https://example.test/run/2')
    expect(rows[1].textContent).toContain('*/15 * * * *')

    const flow = container.querySelector('table.flow') as HTMLElement
    const cell = (signal: string) => [...flow.querySelectorAll('tbody tr')].find((r) => r.children[0].textContent === signal)
    expect(cell('Recompute queue')?.children[1].textContent).toBe('3 rows wait')
    expect(cell('Recompute queue')?.querySelector('.st')?.classList.contains('wait')).toBe(true)
    expect(cell('Request errors of the public forms')?.children[1].textContent).toBe('1 of 14 requests')
    expect(cell('Slowest request')?.children[1].textContent).toBe('calendar / read-vw-calendar: 1.4 s on a phone')
    expect(cell('Render errors')?.children[1].textContent).toBe('2')
    expect(cell('Last move of the audit rows')?.children[1].textContent).toBe('1 Dec 2026')

    const secrets = container.querySelector('table.secrets') as HTMLElement
    expect(secrets.querySelector('tbody tr')?.textContent).toContain('GH_DISPATCH_PAT')
    expect(secrets.querySelector('tbody .st')?.textContent).toContain('expires in 7 days')
    await fireEvent.click(secrets.querySelector('tbody button.remove') as HTMLElement)
    expect(p.ondeletesecret).toHaveBeenCalledWith('GH_DISPATCH_PAT')
    const [name, date] = [...container.querySelectorAll('.secret-form input')] as HTMLInputElement[]
    const save = container.querySelector('.secret-form button') as HTMLButtonElement
    expect(save.disabled).toBe(true)
    await fireEvent.input(name, { target: { value: 'ftl api key' } }) // not a secret name
    await fireEvent.input(date, { target: { value: '2027-06-01' } })
    expect(save.disabled).toBe(true)
    await fireEvent.input(name, { target: { value: 'FTL_API_KEY' } })
    expect(save.disabled).toBe(false)
    await fireEvent.click(save)
    expect(p.onsavesecret).toHaveBeenCalledWith('FTL_API_KEY', '2027-06-01')

    // no snapshot yet: one sentence, not an empty table
    const none = render(SystemTab, { props: { ...props(), health: { ...health(), snapshots: [] } } })
    expect(none.container.querySelector('table.work')).toBeNull()
    expect(none.container.textContent).toContain('No Health snapshot in this period')
  })
})

describe('the tab Database', () => {
  it('HDASH.28 the tiles, the size against the two limit lines, the table of all limits and the largest tables', async () => {
    const onmeasure = vi.fn()
    const { container } = render(DatabaseTab, {
      props: { health: health(), filters: F, env: 'PROD', egressBytes: 280_000, today: '2026-12-13', onmeasure },
    })
    expect(container.querySelector('.sec')?.textContent).toBe('1 · The Free plan limits · CERT and PROD together · 13 Dec 2026')
    expect([...container.querySelectorAll('.tiles .k')].map((k) => k.textContent)).toEqual([
      'Database size', 'Free space', 'Growth of the period', 'Years to the limit', 'Audit rows, last day', 'File storage', 'Telemetry',
    ])
    expect(tileText(container, 'Database size')).toBe('158.0 MB')
    expect(tileText(container, 'Free space')).toBe('342 MB')
    expect(tileText(container, 'Growth of the period')).toBe('4.0 MB') // 154 to 158 in 2 days
    expect(tileText(container, 'Audit rows, last day')).toBe('120 kB')
    expect(tileText(container, 'File storage')).toBe('8.0 MB')
    expect(tileText(container, 'Telemetry')).toBe('0.40 MB')
    expect(container.querySelector('.tile .s')?.textContent?.trim()).toBe('32 % of 500 MB · PROD 70.0 · CERT 88.0')

    const svg = container.querySelector('svg') as SVGElement
    expect([...svg.querySelectorAll('line.limit')]).toHaveLength(2)
    expect(svg.textContent).toContain('Free plan limit: 500')
    expect(svg.textContent).toContain('Alert: 250')
    expect(svg.querySelectorAll('path.series')).toHaveLength(2) // PROD, and CERT and PROD together

    const limits = container.querySelector('table.limits') as HTMLElement
    expect([...limits.querySelectorAll('th')].map((h) => h.textContent)).toEqual(['Limit', 'Value', 'Limit', 'Part', 'State', 'Source'])
    expect(limits.querySelectorAll('tbody tr').length).toBeGreaterThanOrEqual(9)
    expect(limits.querySelector('tbody tr')?.textContent).toContain('Database size, CERT + PROD')
    expect(limits.querySelector('a[href*="supabase.com/dashboard"]')?.textContent).toBe('Supabase Usage page')

    const largest = container.querySelector('table.largest') as HTMLElement
    expect(largest.querySelector('tbody tr')?.textContent).toContain('tbl_audit_log')
    expect(largest.querySelector('tbody tr')?.textContent).toContain('30.0 MB')
    expect(largest.querySelector('tbody tr')?.textContent).toContain('+1.0 MB')

    await fireEvent.click(container.querySelector('button.measure') as HTMLElement)
    expect(onmeasure).toHaveBeenCalledOnce()
  })
})

describe('the shell and the admin view', () => {
  const load = () => ({
    health: vi.fn(async () => health()),
    report: vi.fn(async () => RAW),
    saveSecret: vi.fn(async () => {}),
    deleteSecret: vi.fn(async () => {}),
  })

  it('HDASH.29 the shell reads the two functions for the period and the period before, and shows the tab System, then the tab Database', async () => {
    const l = load()
    const { container } = render(HealthDashboard, { props: { env: 'PROD', seasonStart: '2026-09-01', today: '2026-12-13', load: l } })
    expect(container.textContent).toContain('The dashboard reads the numbers')
    await waitFor(() => expect(container.querySelector('.tiles')).not.toBeNull())
    // the default period of the mock is 90 days; the period before it comes in the same answer
    expect(l.report).toHaveBeenCalledWith('2026-06-17', '2026-12-13')
    expect(l.health).toHaveBeenCalledWith('2026-09-15', '2026-12-13')
    // release 5: one tab for each form of the Form registry
    const total = healthTabs().length
    expect([...container.querySelectorAll('[role="tab"]')]).toHaveLength(total)
    expect(container.querySelector('.where')?.textContent).toBe(`Tab 1 of ${total}: System health`)
    expect(container.querySelector('.sec')?.textContent).toContain('1 · Traffic of the public forms')

    await fireEvent.click(container.querySelectorAll('[role="tab"]')[1])
    expect(container.querySelector('.sec')?.textContent).toContain('1 · The Free plan limits')
    expect(container.querySelectorAll('.filters select')).toHaveLength(0)

    // a new period reads again
    await fireEvent.click(container.querySelector('.seg[data-k="period"] button') as HTMLElement) // 7 days
    await waitFor(() => expect(l.health).toHaveBeenLastCalledWith('2026-12-07', '2026-12-13'))
    expect(l.report).toHaveBeenLastCalledWith('2026-11-30', '2026-12-13')

    // the button "Measure now" reads the two functions again
    const before = l.health.mock.calls.length
    await fireEvent.click(container.querySelector('button.measure') as HTMLElement)
    await waitFor(() => expect(l.health.mock.calls.length).toBe(before + 1))
  })

  it('HDASH.33 the dashboard is Polish when the language is Polish, and it follows the language switch with no new read', async () => {
    setLocale('pl')
    const l = load()
    try {
      const { container } = render(HealthDashboard, { props: { env: 'PROD', seasonStart: '2026-09-01', today: '2026-12-13', load: l } })
      await waitFor(() => expect(container.querySelector('.tiles')).not.toBeNull())
      const text = () => container.textContent ?? ''
      expect([...container.querySelectorAll('[role="tab"]')].map((b) => b.textContent)).toEqual([
        'Systemstan', 'Baza danychlimity', 'Rankingformatka', 'Kartawyników', 'Kalendarzformatka', 'Formularzzgłoszenia', 'Listazgłoszonych',
        'EksportFTL', 'Raportwpływów', 'Stronakomunikatu', 'Elementykomunikatu', 'Kalkulatorpunktów', 'Tabelapunktacji', 'Regułysezonu',
      ])
      expect(container.querySelector('.where')?.textContent).toBe(`Karta 1 z ${healthTabs().length}: System stan`)
      expect([...container.querySelectorAll('.filters .lbl')].map((x) => x.textContent)).toEqual(['Okres', 'Od', 'Do', 'Grupuj', 'Dni', 'Godziny', 'Urządzenie'])
      expect([...container.querySelectorAll('.tiles .k')].map((k) => k.textContent)).toContain('Odsłony')
      expect(container.querySelector('.sec')?.textContent).toBe('1 · Ruch na formularzach publicznych · 15 wrz 2026 – 13 gru 2026')
      expect(text()).toContain('3 · Przepływ danych i błędy')
      expect(text()).toContain('Sekrety z terminem ważności')
      expect([...container.querySelectorAll('.legend button')].map((b) => b.textContent)).toContain('Lista zgłoszonych')
      expect(text()).not.toMatch(/health_[a-z]/) // no key shows in place of a text
      await fireEvent.click(container.querySelectorAll('[role="tab"]')[1])
      expect(container.querySelector('.sec')?.textContent).toBe('1 · Limity planu Free · CERT i PROD razem · 13 gru 2026')
      expect(tileText(container, 'Rozmiar bazy danych')).toBe('158,0 MB')
      expect(container.querySelector('button.measure')?.textContent).toBe('Zmierz teraz')
      expect(text()).not.toMatch(/health_[a-z]/)

      const reads = l.health.mock.calls.length
      setLocale('en')
      await tick()
      expect(container.querySelector('.sec')?.textContent).toBe('1 · The Free plan limits · CERT and PROD together · 13 Dec 2026')
      expect(tileText(container, 'Database size')).toBe('158.0 MB')
      expect(l.health.mock.calls.length).toBe(reads)
    } finally {
      setLocale('en')
    }
  })

  it('HDASH.30 a failed read shows the error and a button to read again; the admin menu has the entry; no public file loads the dashboard at the start', async () => {
    const l = load()
    l.health.mockRejectedValueOnce(new Error('HEALTH_ADMIN_ONLY'))
    const { container } = render(HealthDashboard, { props: { env: 'CERT', seasonStart: null, today: '2026-12-13', load: l } })
    await waitFor(() => expect(container.querySelector('[role="alert"]')).not.toBeNull())
    expect(container.querySelector('[role="alert"]')?.textContent).toContain('HEALTH_ADMIN_ONLY')
    await fireEvent.click(container.querySelector('[role="alert"] button') as HTMLElement)
    await waitFor(() => expect(container.querySelector('.tiles')).not.toBeNull())

    // the menu entry is the fourth admin entry
    const onnavigate = vi.fn()
    const side = render(Sidebar, { props: { open: true, currentView: 'admin_health' as AppView, isAdmin: true, onnavigate, onclose: vi.fn() } })
    const items = [...side.container.querySelectorAll('.admin-item')] as HTMLElement[]
    expect(items).toHaveLength(4)
    expect(items[3].classList.contains('active')).toBe(true)
    await fireEvent.click(items[3])
    expect(onnavigate).toHaveBeenCalledWith('admin_health')
    expect((pl as Record<string, string>).nav_admin_health).toBeTruthy()
    expect((en as Record<string, string>).nav_admin_health).toBe('Health')

    // the view loads the dashboard with a dynamic import (guard G6), and rule R7 lists each component
    const app = readFileSync(join(__dirname, '..', 'src', 'App.svelte'), 'utf8')
    expect(app).toMatch(/currentView === 'admin_health'/)
    expect(app).toMatch(/import\('\.\/components\/health\/HealthDashboard\.svelte'\)/)
    for (const c of ['HealthDashboard', 'TabStrip', 'FilterRow', 'LineChart', 'ColumnChart', 'SystemTab', 'DatabaseTab']) {
      expect(ADMIN_COMPONENTS).toContain(`components/health/${c}.svelte`)
    }
  })
})

// VERGUARD.10 — the admin page and the dashboard file (ADR-127; plan
// doc/plans/page-moves-to-newest-release-plan-2026-12-09.html, section 4.3).
// Before the import of the dashboard file the page asks the version guard for a
// check. When the import fails, it asks for a move. When the guard stops the move,
// the page shows T2, the button T3 and the error. DashboardLoader.svelte holds
// these steps; App.svelte gives it the dynamic import.
describe('VERGUARD.10 the dashboard loader', () => {
  function fakeGuard(check: CheckResult, after: MoveResult = 'moved') {
    return {
      check: vi.fn(async (): Promise<CheckResult> => check),
      moveAfterFailure: vi.fn(async (): Promise<MoveResult> => after),
      move: vi.fn(async (_options?: { force?: boolean }): Promise<MoveResult> => 'moved'),
    }
  }
  const good = () => vi.fn(async () => ({ default: FakeDashboard }))
  const broken = () => vi.fn(async (): Promise<{ default: typeof FakeDashboard }> => {
    throw new TypeError('Failed to fetch dynamically imported module: https://x/assets/HealthDashboard-OLD.js')
  })

  it('checks the version first, then imports the dashboard file of the same build', async () => {
    const guard = fakeGuard('same')
    const load = good()
    const { container } = render(DashboardLoader, { props: { load, env: 'PROD', seasonStart: '2026-09-01', guard } })
    await waitFor(() => expect(container.querySelector('.fake-dash')?.textContent).toBe('PROD 2026-09-01'))
    expect(guard.check.mock.invocationCallOrder[0]).toBeLessThan(load.mock.invocationCallOrder[0])
    expect(guard.moveAfterFailure).not.toHaveBeenCalled()
  })

  it('does not import when the check moves the page, and shows T1', async () => {
    const guard = fakeGuard('moved')
    const load = good()
    const { container } = render(DashboardLoader, { props: { load, env: 'PROD', seasonStart: null, guard } })
    await waitFor(() => expect(container.textContent).toContain('Loading the new version of the application…'))
    expect(load).not.toHaveBeenCalled()
  })

  it('asks for a move when the import fails, and shows T1 while the page moves', async () => {
    const guard = fakeGuard('same', 'moved')
    const { container } = render(DashboardLoader, { props: { load: broken(), env: 'PROD', seasonStart: null, guard } })
    await waitFor(() => expect(container.textContent).toContain('Loading the new version of the application…'))
    expect(guard.moveAfterFailure).toHaveBeenCalledTimes(1)
  })

  it('a stopped move shows the text of today, T2, the button T3 and the error; the button moves with no limit', async () => {
    const guard = fakeGuard('same', 'stopped')
    const { container } = render(DashboardLoader, { props: { load: broken(), env: 'PROD', seasonStart: null, guard } })
    await waitFor(() => expect(container.querySelector('[role="alert"]')).not.toBeNull())
    const alert = container.querySelector('[role="alert"]') as HTMLElement
    expect(alert.textContent).toContain('The Health dashboard did not load.')
    expect(alert.textContent).toContain('A new version of the application is on the server. It did not load.')
    expect(alert.textContent).toContain('HealthDashboard-OLD.js')
    const button = alert.querySelector('button') as HTMLButtonElement
    expect(button.textContent).toBe('Load the new version')
    expect(button.getAttribute('data-tm-skip')).toBe('admin')
    await fireEvent.click(button)
    expect(guard.move).toHaveBeenCalledWith({ force: true })
  })

  it('with the stamp dev (LOCAL) a failed import shows only the text of today and the error', async () => {
    const guard = fakeGuard('off', 'off')
    const { container } = render(DashboardLoader, { props: { load: broken(), env: 'CERT', seasonStart: null, guard } })
    await waitFor(() => expect(container.querySelector('[role="alert"]')).not.toBeNull())
    expect(container.textContent).toContain('The Health dashboard did not load.')
    expect(container.textContent).not.toContain('A new version')
    expect(container.querySelector('[role="alert"] button')).toBeNull()
  })

  it('the three texts are in Polish and in English', async () => {
    const plText = pl as Record<string, string>
    const enText = en as Record<string, string>
    expect([plText.version_moving, plText.version_move_failed, plText.version_move_button]).toEqual([
      'Wczytywanie nowej wersji aplikacji…',
      'Na serwerze jest nowa wersja aplikacji. Nie udało się jej wczytać.',
      'Wczytaj nową wersję',
    ])
    expect([enText.version_moving, enText.version_move_failed, enText.version_move_button]).toEqual([
      'Loading the new version of the application…',
      'A new version of the application is on the server. It did not load.',
      'Load the new version',
    ])
    setLocale('pl')
    try {
      const guard = fakeGuard('same', 'stopped')
      const { container } = render(DashboardLoader, { props: { load: broken(), env: 'PROD', seasonStart: null, guard } })
      await waitFor(() => expect(container.querySelector('[role="alert"] button')?.textContent).toBe('Wczytaj nową wersję'))
    } finally {
      setLocale('en')
    }
  })

  it('App.svelte gives the loader the dynamic import, and the loader is an admin component outside components/health', () => {
    const app = readFileSync(join(__dirname, '..', 'src', 'App.svelte'), 'utf8')
    expect(app).toMatch(/<DashboardLoader[\s\S]*?load=\{\(\) => import\('\.\/components\/health\/HealthDashboard\.svelte'\)\}/)
    expect(app).not.toMatch(/\{#await import\('\.\/components\/health/)
    expect(ADMIN_COMPONENTS).toContain('components/DashboardLoader.svelte')
  })
})
