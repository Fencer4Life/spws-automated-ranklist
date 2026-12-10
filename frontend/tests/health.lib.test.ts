// HDASH.01–HDASH.18 — the plain functions of the Health dashboard (lib/health/).
// They are the functions of the accepted mock
// (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5), with the real data
// of fn_telemetry_report and fn_health_dashboard in place of the formula.
// ADR-126 (signed 2026-12-08), plan telemetry-implementation-plan rev 4, release 4.
// Each row of this file is invented.
import { describe, it, expect, vi, beforeAll, afterAll } from 'vitest'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { ticks, tickText, fmt, f1 } from '../src/lib/health/ticks'
import { dowLong, dowShort, ht } from '../src/lib/health/text'
import { setLocale } from '../src/lib/locale.svelte'
import enTexts from '../src/lib/health/locales/en.json'
import plTexts from '../src/lib/health/locales/pl.json'
import appEn from '../src/lib/locales/en.json'
import appPl from '../src/lib/locales/pl.json'
import {
  periodRange, dayList, dayOk, hourOk, bucketKey, buckets, parseReport, viewCells,
  sumViews, busiest, byHour, delta, periodText, todayWarsaw, dayText, periodLabel, hoursLabel, daysLabel,
  type Filters, type RawReport,
} from '../src/lib/health/slice'
import { flag } from '../src/lib/health/flags'
import { workflowRows, requestSignals, secretRows } from '../src/lib/health/signals'
import {
  together, sizePoints, growth, yearsToLimit, limitRows, tableRows, WAL_FILES_DAY_ALERT,
  type Snapshot, type HealthNow,
} from '../src/lib/health/database'
import { healthTabs, RELEASED_TABS, tabLabel, formName } from '../src/lib/health/tabs'
import { FORMS } from '../src/lib/telemetry/registry'

// The tests of the numbers read the English texts. HDASH.31 reads the Polish texts.
beforeAll(() => setLocale('en'))
afterAll(() => setLocale('pl'))

const F: Filters = {
  period: '7', from: '2026-12-07', to: '2026-12-13', group: 'day', days: 'all', hours: 'all', device: 'all', place: 'all',
}

// names: 1 form ranklist, 2 form calendar, 3 place page, 4 place calendar,
// 5 element ranklist/filter-weapon, 6 element calendar/read-vw-calendar, 7 element ranklist/render-error
const RAW: RawReport = {
  names: [
    [1, 'form', '', 'ranklist'], [2, 'form', '', 'calendar'], [3, 'place', '', 'page'], [4, 'place', '', 'calendar'],
    [5, 'element', 'ranklist', 'filter-weapon'], [6, 'element', 'calendar', 'read-vw-calendar'],
    [7, 'element', 'ranklist', 'render-error'],
  ],
  views: [
    // day, hour, form, place, device, views, noaction, 9 speed classes
    ['2026-12-07', 9, 1, 3, 1, 10, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0], // Monday, phone
    ['2026-12-07', 9, 1, 3, 2, 6, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0], //  Monday, desktop
    ['2026-12-07', 20, 1, 3, 1, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-08', 9, 1, 3, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], //  Tuesday
    ['2026-12-12', 14, 1, 3, 1, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], // Saturday
    ['2026-12-08', 9, 2, 3, 1, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ['2026-12-08', 9, 2, 4, 1, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  ],
  counts: [
    // day, name, place, action, device, count, ms, bytes
    ['2026-12-07', 5, 3, 1, 1, 7, 0, 0],
    ['2026-12-08', 6, 3, 6, 1, 4, 5600, 80000], // request, phone: 1,400 ms each
    ['2026-12-08', 6, 3, 6, 2, 10, 3000, 200000], // request, desktop: 300 ms each
    ['2026-12-08', 6, 3, 7, 1, 1, 0, 0], // error
    ['2026-12-09', 7, 3, 7, 2, 2, 0, 0], // render error
  ],
  size: { bytes: 400000, limit_kb: 10000, keep_days: 62, names: 7, view_rows: 7, count_rows: 5 },
}

describe('the axis ticks (mock: ticks, tickText)', () => {
  it('HDASH.01 a step is 1, 2, 5 or 10 times a power of ten, and 2.5 only from 10; the maximum is a full step', () => {
    expect(ticks(7)).toEqual({ step: 2, max: 8 })
    expect(ticks(100)).toEqual({ step: 25, max: 100 })
    expect(ticks(157.8)).toEqual({ step: 50, max: 200 })
    expect(ticks(500)).toEqual({ step: 200, max: 600 })
    expect(ticks(0)).toEqual({ step: 0.5, max: 1 })
    expect(ticks(-3)).toEqual(ticks(0))
    for (const m of [1, 3, 9, 12, 48, 730, 9800]) {
      const t = ticks(m)
      expect(t.max).toBeGreaterThanOrEqual(m)
      expect(t.max / t.step).toBeLessThanOrEqual(5)
    }
  })

  it('HDASH.02 a tick below a step of 1 has one decimal; a larger tick has the thousands sign', () => {
    expect(tickText(0.5, 0.5)).toBe('0.5')
    // a step below 0.1 needs two decimals: 0.05 and 0.10 are not the same text
    expect([0, 0.05, 0.1].map((v) => tickText(v, 0.05))).toEqual(['0.00', '0.05', '0.10'])
    expect(tickText(1500, 500)).toBe('1,500')
    expect(fmt(9800.4)).toBe('9,800')
    expect(f1(1.26)).toBe('1.3')
  })
})

describe('the period, the days and the hours (mock: setPeriod, dayOk, hourOk)', () => {
  it('HDASH.03 a period ends today; the season starts at the season start; all starts at the first day with data', () => {
    expect(periodRange('7', '2026-12-13', null, null)).toEqual({ from: '2026-12-07', to: '2026-12-13' })
    expect(periodRange('30', '2026-12-13', null, null)).toEqual({ from: '2026-11-14', to: '2026-12-13' })
    expect(periodRange('365', '2026-12-13', null, null).from).toBe('2025-12-14')
    expect(periodRange('season', '2026-12-13', '2026-09-01', null).from).toBe('2026-09-01')
    expect(periodRange('all', '2026-12-13', '2026-09-01', '2026-12-08').from).toBe('2026-12-08')
    // no season and no data: the period is today
    expect(periodRange('season', '2026-12-13', null, null)).toEqual({ from: '2026-12-13', to: '2026-12-13' })
    expect(periodRange('all', '2026-12-13', null, null)).toEqual({ from: '2026-12-13', to: '2026-12-13' })
    expect(dayList('2026-12-30', '2027-01-02')).toEqual(['2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02'])
    expect(periodText('2026-12-07', '2026-12-13')).toBe('7 Dec 2026 to 13 Dec 2026')
    // 23:30 UTC is the next day in Warsaw
    expect(todayWarsaw(new Date('2026-12-13T23:30:00Z'))).toBe('2026-12-14')
  })

  it('HDASH.04 the filter Days: all, Monday to Friday, the weekend, one day', () => {
    expect(dayOk('2026-12-07', 'all')).toBe(true)
    expect(dayOk('2026-12-07', 'wd')).toBe(true) //  Monday
    expect(dayOk('2026-12-12', 'wd')).toBe(false) // Saturday
    expect(dayOk('2026-12-12', 'we')).toBe(true)
    expect(dayOk('2026-12-13', 'we')).toBe(true) //  Sunday
    expect(dayOk('2026-12-13', '0')).toBe(true)
    expect(dayOk('2026-12-07', '1')).toBe(true)
    expect(dayOk('2026-12-07', '2')).toBe(false)
  })

  it('HDASH.05 the filter Hours: all, a part of the day, one hour', () => {
    expect(hourOk(3, 'all')).toBe(true)
    expect([0, 5, 6].map((h) => hourOk(h, 'night'))).toEqual([true, true, false])
    expect([5, 6, 11, 12].map((h) => hourOk(h, 'morning'))).toEqual([false, true, true, false])
    expect([11, 12, 17, 18].map((h) => hourOk(h, 'afternoon'))).toEqual([false, true, true, false])
    expect([17, 18, 23].map((h) => hourOk(h, 'evening'))).toEqual([false, true, true])
    expect([6, 7, 8].map((h) => hourOk(h, 'h7'))).toEqual([false, true, false])
  })
})

describe('the groups (mock: bucketKey, buckets)', () => {
  it('HDASH.06 one label for each group; a week starts on its Monday', () => {
    expect(bucketKey('2026-12-09', 7, 'hour')).toBe('9 Dec 07:00')
    expect(bucketKey('2026-12-09', 7, 'day')).toBe('9 Dec 26')
    expect(bucketKey('2026-12-09', 7, 'week')).toBe('week of 7 Dec 26') // Wednesday -> Monday 7 Dec
    expect(bucketKey('2026-12-13', 7, 'week')).toBe('week of 7 Dec 26') // Sunday -> the same week
    expect(bucketKey('2026-12-09', 7, 'month')).toBe('Dec 2026')
    expect(bucketKey('2026-12-09', 7, 'year')).toBe('2026')
  })

  it('HDASH.07 a group adds its hours; the filters Days and Hours leave rows out; a day with no row is 0', () => {
    const cells = viewCells(parseReport(RAW).views)
    const days = dayList(F.from, F.to)
    const value = (d: string, h: number) => cells.get('ranklist', d, h, 'all')
    const byDay = buckets(days, F, value)
    expect(byDay.map((p) => p.label)).toEqual(['7 Dec 26', '8 Dec 26', '9 Dec 26', '10 Dec 26', '11 Dec 26', '12 Dec 26', '13 Dec 26'])
    expect(byDay.map((p) => p.y)).toEqual([20, 2, 0, 0, 0, 8, 0])
    expect(buckets(days, { ...F, group: 'week' }, value)).toEqual([{ label: 'week of 7 Dec 26', y: 30 }])
    expect(buckets(days, { ...F, days: 'we' }, value).map((p) => p.y)).toEqual([8, 0])
    expect(buckets(days, { ...F, hours: 'evening' }, value).map((p) => p.y)).toEqual([4, 0, 0, 0, 0, 0, 0])
    expect(buckets(['2026-12-07'], { ...F, group: 'hour' }, value)).toHaveLength(24)
  })

  it('HDASH.35 a month name and a day name are made one time for each language; 90 days of a chart make no new date formatter', () => {
    const days = dayList('2026-09-15', '2026-12-13')
    const value = () => 1
    const groups = ['hour', 'day', 'week', 'month', 'year'] as const
    // the first call of each language makes the names
    for (const lang of ['pl', 'en'] as const) {
      setLocale(lang)
      for (const group of groups) buckets(days, { ...F, group }, value)
      ;[0, 1, 2, 3, 4, 5, 6].forEach((w) => { dowShort(w); dowLong(w) })
    }
    const made = vi.spyOn(Intl, 'DateTimeFormat')
    try {
      for (const lang of ['pl', 'en'] as const) {
        setLocale(lang)
        for (const group of groups) expect(buckets(days, { ...F, group }, value).reduce((s, p) => s + p.y, 0)).toBe(90 * 24)
        ;[0, 1, 2, 3, 4, 5, 6].forEach((w) => { dowShort(w); dowLong(w) })
      }
      expect(made).not.toHaveBeenCalled()
      // the names of one language never show in the other
      setLocale('pl')
      expect(bucketKey('2026-12-09', 7, 'month')).toBe('gru 2026')
      expect(dowLong(1)).toBe('Poniedziałek')
      setLocale('en')
      expect(bucketKey('2026-12-09', 7, 'month')).toBe('Dec 2026')
      expect(dowLong(1)).toBe('Monday')
    } finally {
      made.mockRestore()
      setLocale('en')
    }
  })
})

describe('the report of fn_telemetry_report (rows as arrays)', () => {
  it('HDASH.08 each number of a name becomes its text: the form, the place, the element, the device, the action', () => {
    const r = parseReport(RAW)
    expect(r.views[0]).toMatchObject({ day: '2026-12-07', hour: 9, form: 'ranklist', place: 'page', device: 'phone', views: 10, noaction: 4 })
    expect(r.views[1].device).toBe('desktop')
    expect(r.counts[1]).toMatchObject({ day: '2026-12-08', form: 'calendar', name: 'read-vw-calendar', place: 'page', action: 'request', device: 'phone', count: 4, ms: 5600, bytes: 80000 })
    expect(r.counts[0].action).toBe('use')
    expect(r.counts[3].action).toBe('error')
    expect(r.forms).toEqual(['calendar', 'ranklist'])
    expect(r.firstDay).toBe('2026-12-07')
    // a row whose name the list does not hold is left out, not invented
    const broken = parseReport({ ...RAW, views: [['2026-12-07', 9, 99, 3, 1, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]] })
    expect(broken.views).toEqual([])
    expect(parseReport({ names: [], views: [], counts: [], size: RAW.size }).firstDay).toBeNull()
  })

  it('HDASH.09 the sum of a form by device and place; an average day of the week; an average hour', () => {
    const cells = viewCells(parseReport(RAW).views)
    const days = dayList(F.from, F.to)
    expect(sumViews(cells, 'ranklist', days, F)).toBe(30)
    expect(sumViews(cells, 'ranklist', days, F, 'phone')).toBe(22)
    expect(sumViews(cells, 'ranklist', days, { ...F, device: 'desktop' })).toBe(8)
    expect(sumViews(cells, 'calendar', days, F)).toBe(8)
    expect(sumViews(cells, 'calendar', days, { ...F, place: 'calendar' })).toBe(3)
    // the filter Days does not apply to the average day of the week; the filter Hours does
    const week = busiest(cells, ['ranklist'], days, { ...F, days: 'we' })
    expect(week).toEqual([0, 20, 2, 0, 0, 0, 8]) // Sun..Sat, one day of each in the period
    expect(busiest(cells, ['ranklist'], days, { ...F, hours: 'evening' })[1]).toBe(4)
    // the filter Hours does not apply to the average hour; the filter Days does
    const hours = byHour(cells, ['ranklist'], days, { ...F, hours: 'night' })
    expect(hours).toHaveLength(24)
    expect(hours[9]).toBeCloseTo(18 / 7)
    expect(byHour(cells, ['ranklist'], days, { ...F, days: '1' })[9]).toBe(16)
  })

  it('HDASH.10 the change against the period before; no number without an earlier period', () => {
    expect(delta(120, 100)).toEqual({ pct: 20, up: true })
    expect(delta(50, 100)).toEqual({ pct: 50, up: false })
    expect(delta(50, 0)).toBeNull()
  })
})

describe('the column Look at (mock: flag)', () => {
  it('HDASH.11 four fixed rules, in this sequence: Confusion, Never used, Phone gap, Core', () => {
    const base = { uses: 40, dead: 0, per100: 10, ph100: 10, de100: 10, conf100: 0 }
    expect(flag({ ...base, conf100: 3 })).toBe('conf')
    expect(flag({ ...base, conf100: 3, uses: 0 })).toBe('conf') // the first rule that is true
    expect(flag({ ...base, uses: 0.4, dead: 0.4 })).toBe('never')
    expect(flag({ ...base, uses: 0.4, dead: 2 })).toBeNull() //  dead clicks are a use attempt
    expect(flag({ ...base, de100: 2, ph100: 0.9 })).toBe('gap')
    expect(flag({ ...base, de100: 1.9, ph100: 0 })).toBeNull()
    expect(flag({ ...base, per100: 30 })).toBe('core')
    expect(flag(base)).toBeNull()
  })
})

describe('the signals of the tab System', () => {
  it('HDASH.12 one row for each workflow of the snapshot: the timer, the last run, the state', () => {
    const rows = workflowRows([
      { workflow: 'recompute-drain.yml', name: 'Recompute drain', conclusion: 'success', at: '2026-12-13T04:02:11Z', url: 'https://example.test/run/1', timer: ['*/15 * * * *'] },
      { workflow: 'evf-sync.yml', name: 'EVF sync', conclusion: 'failure', at: '2026-12-11T05:00:00Z', url: 'https://example.test/run/2', timer: ['0 5 * * *', '0 17 * * *'] },
      { workflow: 'ci.yml', name: 'CI', conclusion: 'in_progress', at: '2026-12-13T04:00:00Z', url: 'https://example.test/run/3' },
    ])
    expect(rows.map((r) => r.state)).toEqual(['bad', 'ok', 'wait']) // a failed run is the first row
    expect(rows[0]).toMatchObject({ workflow: 'evf-sync.yml', timer: '0 5 * * *, 0 17 * * *', last: '11 Dec 2026, 05:00 UTC', text: 'failed', url: 'https://example.test/run/2' })
    expect(rows[1]).toMatchObject({ timer: '*/15 * * * *', text: 'success' })
    expect(rows[2]).toMatchObject({ timer: '–', text: 'in_progress' })
    // a read that failed is one row, not an empty table
    expect(workflowRows([{ error: 'HTTPError: 403' }])).toEqual([
      { workflow: 'GitHub Actions API', name: '', timer: '–', last: '–', state: 'bad', text: 'not read: HTTPError: 403', url: null },
    ])
    expect(workflowRows([])).toEqual([])
  })

  it('HDASH.13 the request errors, the slowest request and the render errors of the period', () => {
    const counts = parseReport(RAW).counts
    const s = requestSignals(counts, dayList('2026-12-07', '2026-12-13'), 'all')
    expect(s.requests).toBe(14)
    expect(s.errors).toBe(1)
    expect(s.renderErrors).toBe(2)
    expect(s.slowest).toEqual({ form: 'calendar', name: 'read-vw-calendar', ms: 1400, device: 'phone', count: 4 })
    // the filter Device applies
    expect(requestSignals(counts, dayList('2026-12-07', '2026-12-13'), 'desktop').slowest?.ms).toBe(300)
    // a day outside the period does not count
    const none = requestSignals(counts, ['2026-12-07'], 'all')
    expect(none).toEqual({ requests: 0, errors: 0, renderErrors: 0, slowest: null })
  })

  it('HDASH.14 a secret: expired, in the 14 days before its date, or good; the nearest date first', () => {
    const rows = secretRows([
      { name: 'FTL_API_KEY', expires: '2027-06-01' },
      { name: 'GH_DISPATCH_PAT', expires: '2026-12-27' },
      { name: 'OLD_TOKEN', expires: '2026-12-12' },
    ], '2026-12-13')
    expect(rows.map((r) => [r.name, r.days, r.state])).toEqual([
      ['OLD_TOKEN', -1, 'bad'], ['GH_DISPATCH_PAT', 14, 'wait'], ['FTL_API_KEY', 170, 'ok'],
    ])
    expect(rows[0].text).toBe('expired 1 day ago')
    expect(rows[1].text).toBe('expires in 14 days')
    expect(rows[2].text).toBe('170 days left')
    expect(secretRows([{ name: 'A_KEY', expires: '2026-12-28' }], '2026-12-13')[0].state).toBe('ok')
  })
})

const NOW: HealthNow = {
  db_bytes: 70_000_000, files_bytes: 5_000_000, audit_day_bytes: 120_000, audit_day_rows: 300,
  keep_days: 30, limit_db_mb: 250, limit_files_mb: 500, limit_audit_day_kb: 2000,
  tables: [{ table: 'tbl_audit_log', bytes: 30_000_000, rows: 54000 }, { table: 'tbl_result', bytes: 2_400_000, rows: 9000 }, { table: 'tbl_new', bytes: 100_000, rows: 5 }],
  connections: { total: 14, active: 2, max: 60 },
  queues: { recompute: 0 },
  audit_last_move: '2026-12-01T03:20:00Z',
  telemetry: { bytes: 400_000, limit_kb: 10000, keep_days: 62, names: 7, view_rows: 7, count_rows: 5 },
}

function snap(day: string, dbMb: number, peerMb: number | null, extra: Record<string, unknown> = {}): Snapshot {
  return {
    dt_day: day, txt_env: 'PROD', num_db_bytes: dbMb * 1_000_000, num_files_bytes: 5_000_000,
    num_audit_day_bytes: 100_000, num_audit_day_rows: 200, num_telemetry_bytes: 300_000,
    jsonb_detail: {
      tables: [{ table: 'tbl_audit_log', bytes: 29_000_000, rows: 50000 }, { table: 'tbl_result', bytes: 2_400_000, rows: 9000 }],
      api: {
        management: { disk_used_bytes: 900_000_000, disk_size_bytes: 2_000_000_000, requests_day: 4200, requests_7day: [] },
        workflows: [],
        ...(peerMb === null ? {} : { peer: { env: 'CERT', db_bytes: peerMb * 1_000_000, files_bytes: 3_000_000 } }),
        ...extra,
      },
    },
  }
}

describe('the numbers of the tab Database', () => {
  it('HDASH.36 the row WAL files of a day: the number of the last snapshot, the alert value 200, and no number without a snapshot', () => {
    const wal = (files: number | null) =>
      Object.fromEntries(limitRows(NOW, snap('2026-12-13', 70, 88, { wal: { archived: 1051, at: '2026-12-13T05:00:00Z', files_day: files } }), 'PROD', 0).map((r) => [r.id, r])).wal
    expect(WAL_FILES_DAY_ALERT).toBe(200)
    expect(wal(120)).toMatchObject({ label: 'WAL files of a day, PROD', value: '120', limit: '200', part: '60 %', state: 'ok', source: 'pg_stat_archiver' })
    expect(wal(351)).toMatchObject({ value: '351', part: '176 %', state: 'wait' })
    expect(wal(null)).toMatchObject({ value: 'not measured', state: 'wait' })
    expect(Object.fromEntries(limitRows(NOW, null, 'PROD', 0).map((r) => [r.id, r])).wal).toMatchObject({ value: 'not measured', state: 'wait' })
  })

  it('HDASH.15 CERT and PROD together when the snapshot holds the other environment; the rows of the table All limits', () => {
    expect(together(snap('2026-12-13', 70, 88))).toEqual({ db: 158_000_000, files: 8_000_000, peer: 'CERT' })
    expect(together(snap('2026-12-13', 70, null))).toEqual({ db: 70_000_000, files: 5_000_000, peer: null })

    const rows = limitRows(NOW, snap('2026-12-13', 70, 88), 'PROD', 123_000_000)
    const by = Object.fromEntries(rows.map((r) => [r.id, r]))
    expect(by.db).toMatchObject({ label: 'Database size, CERT + PROD', value: '158.0 MB', limit: '500 MB', part: '32 %', state: 'ok' })
    expect(by.files).toMatchObject({ value: '8.0 MB', limit: '1,000 MB', part: '1 %', state: 'ok' })
    expect(by.telemetry).toMatchObject({ value: '0.40 MB', limit: '10 MB', part: '4 %', state: 'ok' })
    expect(by.audit).toMatchObject({ value: '120 kB', limit: '2,000 kB', part: '6 %', state: 'ok' })
    expect(by.connections).toMatchObject({ value: '14', limit: '60', part: '23 %', state: 'ok' })
    expect(by.disk).toMatchObject({ value: '0.90 GB', limit: '2.00 GB', part: '45 %', state: 'ok' })
    expect(by.requests).toMatchObject({ value: '4,200', limit: '–', part: '–' })
    expect(by.egress).toMatchObject({ value: '0.123 GB', limit: '5 GB', part: '2 %', state: 'wait' })
    expect(by.pause).toMatchObject({ state: 'ok' })

    // above the alert of the Size check, and above the limit of the plan
    expect(Object.fromEntries(limitRows({ ...NOW, db_bytes: 180_000_000 }, snap('2026-12-13', 180, 88), 'PROD', 0).map((r) => [r.id, r])).db.state).toBe('wait')
    expect(Object.fromEntries(limitRows({ ...NOW, db_bytes: 420_000_000 }, snap('2026-12-13', 420, 88), 'PROD', 0).map((r) => [r.id, r])).db.state).toBe('bad')
    // telemetry at 70 % and at the limit, as the Health snapshot
    const tm = (bytes: number) => Object.fromEntries(limitRows({ ...NOW, telemetry: { ...NOW.telemetry, bytes } }, null, 'PROD', 0).map((r) => [r.id, r])).telemetry.state
    expect([tm(6_900_000), tm(7_000_000), tm(10_000_000)]).toEqual(['ok', 'wait', 'bad'])
    // no snapshot: one environment only, and the numbers of the Management API are not there
    const alone = Object.fromEntries(limitRows(NOW, null, 'PROD', 0).map((r) => [r.id, r]))
    expect(alone.db).toMatchObject({ label: 'Database size, PROD', value: '70.0 MB', part: '14 %' })
    expect(alone.disk).toMatchObject({ value: 'not measured', state: 'wait' })
    expect(alone.pause.state).toBe('wait')
  })

  it('HDASH.16 the growth of the period, and the years to the limit; no number without two snapshots', () => {
    const snaps = [snap('2026-11-13', 60, 80), snap('2026-12-13', 70, 88)]
    expect(growth(snaps)).toEqual({ mb: 18, days: 30 })
    expect(yearsToLimit(158, { mb: 18, days: 30 })).toBeCloseTo((500 - 158) / (18 / 30 * 365), 5)
    expect(growth([snap('2026-12-13', 70, 88)])).toBeNull()
    expect(growth([])).toBeNull()
    expect(yearsToLimit(158, { mb: 0, days: 30 })).toBeNull()
    expect(yearsToLimit(158, { mb: -4, days: 30 })).toBeNull()
    // a snapshot with no number of the other environment is compared on this environment only
    expect(growth([snap('2026-11-13', 60, null), snap('2026-12-13', 70, 88)])).toEqual({ mb: 10, days: 30 })
  })

  it('HDASH.17 one dot for each snapshot day: this environment, and the two together where the snapshot has both', () => {
    const p = sizePoints([snap('2026-12-11', 68, null), snap('2026-12-12', 69, 87), snap('2026-12-13', 70, 88)], 'PROD')
    expect(p.own.map((x) => [x.label, x.y])).toEqual([['11 Dec 26', 68], ['12 Dec 26', 69], ['13 Dec 26', 70]])
    expect(p.both.map((x) => x.y)).toEqual([null, 156, 158])
    expect(p.peer).toBe('CERT')
    expect(sizePoints([], 'PROD')).toEqual({ own: [], both: [], peer: null })

    const rows = tableRows(NOW.tables, snap('2026-11-13', 60, 80).jsonb_detail.tables)
    expect(rows).toEqual([
      { table: 'tbl_audit_log', mb: 30, rows: 54000, growthMb: 1 },
      { table: 'tbl_result', mb: 2.4, rows: 9000, growthMb: 0 },
      { table: 'tbl_new', mb: 0.1, rows: 5, growthMb: null },
    ])
  })
})

describe('the tabs', () => {
  it('HDASH.18 System and Database, then one tab for each entry of the Form registry, each label in two lines', () => {
    const tabs = healthTabs()
    expect(tabs.slice(0, 2)).toEqual([
      { id: 'system', label: ['System', 'health'], kind: 'health' },
      { id: 'database', label: ['Database', 'limits'], kind: 'health' },
    ])
    expect(tabs.slice(2).map((t) => t.id)).toEqual(FORMS.map((f) => f.id))
    expect(tabs.slice(2).map((t) => t.label)).toEqual(FORMS.map((f) => f.label))
    expect(tabs.find((t) => t.id === 'calculator')?.kind).toBe('informational')
    // release 4 shows the two health tabs; the form tabs are release 5
    // release 5: each tab of the Form registry (release 4 had System and Database only)
    expect(RELEASED_TABS.map((t) => t.id)).toEqual(tabs.map((t) => t.id))
  })
})

describe('the two languages of the dashboard', () => {
  it('HDASH.31 the plain functions give Polish texts, Polish numbers and Polish dates when the language is Polish', () => {
    setLocale('pl')
    try {
      expect(fmt(10799)).toBe('10\u00a0799')
      expect(f1(120)).toBe('120,0')
      expect(dayText('2026-12-09')).toBe('9 gru 26')
      expect(bucketKey('2026-12-09', 7, 'week')).toBe('tydz. od 7 gru 26')
      expect(bucketKey('2026-12-09', 7, 'month')).toBe('gru 2026')
      expect(periodText('2026-12-07', '2026-12-13')).toBe('7 gru 2026 – 13 gru 2026')
      expect(dowLong(1)).toBe('Poniedziałek')
      expect([periodLabel('7'), periodLabel('season'), hoursLabel('h7'), hoursLabel('night'), daysLabel('1'), daysLabel('wd')]).toEqual([
        '7 dni', 'Sezon', '07:00–07:59', 'Noc, 00–06', 'Poniedziałek', 'Poniedziałek–piątek',
      ])
      // the three plural forms of Polish
      const texts = secretRows([
        { name: 'A_KEY', expires: '2026-12-12' }, { name: 'B_KEY', expires: '2026-12-14' }, { name: 'C_KEY', expires: '2026-12-15' },
        { name: 'D_KEY', expires: '2026-12-18' }, { name: 'E_KEY', expires: '2027-06-01' },
      ], '2026-12-13').map((r) => r.text)
      expect(texts).toEqual(['wygasł 1 dzień temu', 'wygasa za 1 dzień', 'wygasa za 2 dni', 'wygasa za 5 dni', 'zostało 170 dni'])
      expect(workflowRows([{ workflow: 'a.yml', conclusion: 'failure', at: '2026-12-11T05:00:00Z' }])[0]).toMatchObject({ text: 'błąd', last: '11 gru 2026, 05:00 UTC' })
      const db = limitRows(NOW, snap('2026-12-13', 70, 88), 'PROD', 0)[0]
      expect(db).toMatchObject({ label: 'Rozmiar bazy danych, CERT + PROD', value: '158,0 MB', text: 'dobrze' })
      expect([formName('ranklist'), formName('entrylist')]).toEqual(['Ranking', 'Lista zgłoszonych'])
      expect(healthTabs().slice(0, 2).map(tabLabel)).toEqual([['System', 'stan'], ['Baza danych', 'limity']])
    } finally {
      setLocale('en')
    }
    // English, and a form with no text key: the label of the Form registry
    expect([formName('entrylist'), formName('a-new-form')]).toEqual(['Entry list', 'a-new-form'])
    expect(tabLabel({ id: 'ftl', label: ['FTL', 'export'], kind: 'form' })).toEqual(['FTL', 'export'])
  })

  it('HDASH.32 each text key that the dashboard code uses is in the two locale files of the dashboard, and each key has a use', () => {
    const en: Record<string, string> = enTexts
    const pl: Record<string, string> = plTexts
    const src = join(__dirname, '..', 'src')
    const files = [join(src, 'lib', 'health'), join(src, 'components', 'health')].flatMap((dir) =>
      readdirSync(dir).filter((f) => /\.(ts|svelte)$/.test(f)).map((f) => join(dir, f)),
    )
    const code = files.map((f) => readFileSync(f, 'utf8')).join('\n')
    const keys = Object.keys(en)
    expect(keys.length).toBeGreaterThan(150)
    // the two files hold the same keys, and no text is empty
    expect(Object.keys(pl).sort()).toEqual([...keys].sort())
    expect(keys.filter((k) => !en[k].trim() || !pl[k].trim())).toEqual([])

    const fixed = [...code.matchAll(/\bht\('([a-z0-9_]+)'/g)].map((m) => m[1])
    const plural = [...code.matchAll(/\bhp\('([a-z0-9_]+)'/g)].flatMap((m) => ['one', 'few', 'many'].map((p) => `${m[1]}_${p}`))
    // a key with a variable part: ht(`period_${value}`), htOr(`form_${id}`, …)
    const prefixes = [...code.matchAll(/\bht(?:Or)?\(`([a-z0-9_]+)\$\{/g)].map((m) => m[1])
    expect(fixed.length).toBeGreaterThan(100)
    expect(prefixes.length).toBeGreaterThan(5)
    expect([...fixed, ...plural].filter((k) => !(k in en))).toEqual([])
    expect(prefixes.filter((p) => !keys.some((k) => k.startsWith(p)))).toEqual([])
    const used = new Set([...fixed, ...plural])
    expect(keys.filter((k) => !used.has(k) && !prefixes.some((p) => k.startsWith(p)))).toEqual([])
    // no component of the dashboard reads a text of the application with a different key
    expect([...code.matchAll(/[^a-z]t\('([a-z0-9_]+)'/g)].map((m) => m[1])).toEqual([])
    // a key that the files do not have shows with the prefix health_, so a test of the screen finds it
    expect(ht('no_such_text')).toBe('health_no_such_text')
  })

  it('HDASH.34 the texts are in the locale files of the dashboard: the public bundle holds only the two texts that the application shows before the dashboard file arrives', () => {
    for (const shared of [appEn, appPl]) {
      expect(Object.keys(shared).filter((k) => k.startsWith('health_')).sort()).toEqual(['health_load_failed', 'health_loading'])
    }
    // a text that is the same in the two languages needs a reason (the rule of TR.03)
    const SAME: Record<string, string> = {
      tab_system_1: 'a word that is the same in Polish and English',
      days_we: 'a word that is the same in Polish and English',
      th_limit: 'a word that is the same in Polish and English',
      th_workflow: 'the GitHub Actions name of a workflow, used as is in Polish',
      kind_link: 'a word that is the same in Polish and English',
    }
    const en: Record<string, string> = enTexts
    const pl: Record<string, string> = plTexts
    const letters = (text: string) => /\p{L}/u.test(text.replace(/\{[a-z]+\}/g, '').replace(/\b(MB|kB|GB|UTC)\b/g, ''))
    expect(Object.keys(en).filter((k) => en[k] === pl[k] && letters(en[k]) && !(k in SAME))).toEqual([])
  })
})
