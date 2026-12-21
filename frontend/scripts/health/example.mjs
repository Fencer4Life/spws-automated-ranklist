// Example data for the pictures of the Health dashboard, in the shape of the
// answers of fn_health_dashboard and fn_telemetry_report. A formula makes each
// number, as in the accepted mock: no number here is a measured number.
// ADR-126, plan telemetry-implementation-plan rev 4, releases 4 and 5.

import { TELEMETRY_NAMES } from '../../src/lib/telemetry/names.generated.ts'
import { FORMS as REGISTRY } from '../../src/lib/telemetry/registry.ts'

const DAY = 864e5
const iso = (t) => new Date(t).toISOString().slice(0, 10)

function rng(seed) {
  return () => {
    seed |= 0
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// The forms of the Form registry, with the views of an average day and the phone share.
const FORMS = [
  ['ranklist', 46, 0.62], ['drilldown', 17, 0.64], ['calendar', 31, 0.66], ['registration', 9, 0.7], ['entrylist', 12, 0.58], ['ftl', 1.2, 0.1],
  ['revenue', 0.8, 0.2], ['letter', 5, 0.75], ['letter-parts', 0.6, 0.35], ['calculator', 6, 0.5], ['table', 4, 0.45], ['rules', 3, 0.55],
]
// A new form of the Form registry needs its line above: the guide of doc/claude/ui-telemetry.md.
const NO_LINE = REGISTRY.map((f) => f.id).filter((id) => !FORMS.some(([form]) => form === id))
if (NO_LINE.length) throw new Error(`example.mjs: no example line for the form ${NO_LINE.join(', ')}`)
/** The opener of a window opens it one time for each view of the window (field opener of the Form registry). */
const perDayOf = (id) => FORMS.find(([form]) => form === id)?.[1] ?? 0
const OPENER_RATE = Object.fromEntries(
  REGISTRY.filter((f) => f.opener).map((f) => [`${f.opener.form}|${f.opener.name}`, (100 * perDayOf(f.id)) / perDayOf(f.opener.form)]),
)
const WEEK = [0.72, 1.1, 1.0, 0.95, 1.0, 1.05, 0.9] // Sunday to Saturday
const HOUR = [0.3, 0.15, 0.1, 0.08, 0.08, 0.15, 0.5, 1.2, 2, 2.6, 2.8, 2.8, 3, 2.8, 2.6, 2.6, 2.8, 3.2, 3.8, 4.4, 4.6, 3.8, 2.2, 1]
const HOUR_SUM = HOUR.reduce((a, c) => a + c, 0)

/** The share of the views of each place of a form that opens in more than one place (mock rev 5). */
const PLACES = { registration: [['calendar', 0.62], ['page', 0.38]], entrylist: [['calendar', 0.45], ['form', 0.35], ['page', 0.2]] }
/** Of 100 views of the registration, how many reach each step, and the side steps (mock rev 5). */
const STEPS = {
  identity: 64, consent: 62, payment: 57, 'identity-check': 9, closed: 6, expired: 2, external: 3, 'not-found': 1, 'entry-list': 5,
}

/** The parts with no action (data-tm-kind="area"): a click on one is a click with no action (decision C1 A). */
const AREAS = new Set(['column-title', 'entry-row', 'event-card', 'report-card', 'pool-title', 'result-box', 'table-cell', 'premium-cell', 'chart-row', 'result-row'])

/** A fixed number from a name: the uses of an element for each 100 views, 0 for some names. */
function rateOf(name) {
  let h = 7
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0
  if (h % 7 === 0) return 0
  return [0.4, 2, 5, 9, 14, 22, 31, 48, 66][h % 9]
}

export function exampleData(today = '2026-12-08', days = 200) {
  const random = rng(20261208)
  const end = Date.parse(`${today}T00:00:00Z`)
  const names = []
  const id = {}
  const add = (kind, form, name) => {
    names.push([names.length + 1, kind, form, name])
    id[`${kind}|${form}|${name}`] = names.length
    return names.length
  }
  for (const [form] of FORMS) add('form', '', form)
  for (const place of ['page', 'calendar', 'form']) add('place', '', place)
  const requests = [
    ['ranklist', 'call-fn-ranking-full', 420, 1400, 38000], ['ranklist', 'read-tbl-season', 90, 160, 900],
    ['calendar', 'read-vw-calendar', 260, 610, 52000], ['registration', 'call-fn-create-registration', 380, 700, 300],
    ['entrylist', 'read-vw-registration-entry-list', 180, 420, 9000],
  ]
  for (const [form, name] of requests) add('element', form, name)
  add('element', 'calendar', 'render-error')
  // Each UI element and each step of the code (release 5): the names of names.generated.ts.
  for (const [form] of FORMS) for (const name of Object.keys(TELEMETRY_NAMES[form] ?? {})) if (!id[`element|${form}|${name}`]) add('element', form, name)
  const steps = new Set(REGISTRY.find((f) => f.id === 'registration')?.extra ?? [])
  const pick = (shares) => {
    let r = random()
    for (const [place, share] of shares) if ((r -= share) <= 0) return place
    return shares[shares.length - 1][0]
  }

  const views = []
  const counts = []
  const page = id['place||page']
  for (let d = days - 1; d >= 0; d--) {
    const t = end - d * DAY
    const day = iso(t)
    const date = new Date(t)
    const season = 0.75 + 0.5 * (1 - d / days) + (date.getUTCMonth() === 9 ? 0.25 : 0)
    for (const [form, perDay, phoneShare] of FORMS) {
      for (let hour = 0; hour < 24; hour++) {
        const mean = (perDay * WEEK[date.getUTCDay()] * season * HOUR[hour]) / HOUR_SUM
        const n = Math.max(0, Math.round(mean * (0.6 + 0.8 * random())))
        if (!n) continue
        // each view gets its device and its "no action" by chance, so a small hour keeps both devices
        let phone = 0
        for (let k = 0; k < n; k++) if (random() < phoneShare) phone++
        const idle = (count, share) => {
          let x = 0
          for (let k = 0; k < count; k++) if (random() < share) x++
          return x
        }
        // a form of one place opens on its page; a form of more places splits its views
        const place = PLACES[form] ? id[`place||${pick(PLACES[form])}`] : page
        if (phone) views.push([day, hour, id[`form||${form}`], place, 1, phone, idle(phone, 0.3), 0, 0, 0, 0, 0, 0, 0, 0, 0])
        if (n - phone) views.push([day, hour, id[`form||${form}`], place, 2, n - phone, idle(n - phone, 0.2), 0, 0, 0, 0, 0, 0, 0, 0, 0])
      }
    }
    // The uses of each UI element, the steps of the registration and some signals of confusion.
    const dayViews = new Map()
    for (const v of views) if (v[0] === day) dayViews.set(`${v[2]}|${v[3]}|${v[4]}`, (dayViews.get(`${v[2]}|${v[3]}|${v[4]}`) ?? 0) + v[5])
    for (const [form] of FORMS) {
      for (const name of Object.keys(TELEMETRY_NAMES[form] ?? {})) {
        const isStep = form === 'registration' && steps.has(name)
        const area = AREAS.has(name)
        const rate = isStep ? (STEPS[name] ?? 0) : area ? 4 : name === 'consent-send' ? 58 : (OPENER_RATE[`${form}|${name}`] ?? rateOf(name))
        if (!rate) continue
        for (const [key, n] of dayViews) {
          const [formId, place, device] = key.split('|').map(Number)
          if (formId !== id[`form||${form}`]) continue
          // a phone uses some controls less: a phone gap for each fifth name
          const factor = device === 1 && rateOf(`${name}-gap`) === 2 ? 0.3 : 1
          const uses = Math.round((n * rate * factor) / 100 + (random() - 0.5) * 0.8)
          if (uses > 0) counts.push([day, id[`element|${form}|${name}`], place, isStep ? 5 : area ? 3 : 1, device, uses, 0, 0])
          if (!isStep && rateOf(`${name}-rage`) === 2 && random() < 0.5) counts.push([day, id[`element|${form}|${name}`], place, 2, device, 1, 0, 0])
          if (!isStep && rateOf(`${name}-invalid`) === 5 && random() < 0.5) counts.push([day, id[`element|${form}|${name}`], place, 4, device, 1, 0, 0])
        }
      }
    }
    for (const [form, name, desktopMs, phoneMs, bytes] of requests) {
      const perDay = FORMS.find((f) => f[0] === form)[1] * season
      const phone = Math.round(perDay * 0.6 * (0.7 + 0.6 * random()))
      const desktop = Math.round(perDay * 0.4 * (0.7 + 0.6 * random()))
      const element = id[`element|${form}|${name}`]
      if (phone) counts.push([day, element, page, 6, 1, phone, Math.round(phone * phoneMs * (0.8 + 0.4 * random())), phone * bytes])
      if (desktop) counts.push([day, element, page, 6, 2, desktop, Math.round(desktop * desktopMs * (0.8 + 0.4 * random())), desktop * bytes])
      if (random() < 0.04) counts.push([day, element, page, 7, 1, 1, 0, 0])
    }
  }

  const workflows = [
    { workflow: 'recompute-drain.yml', name: 'Recompute drain', conclusion: 'success', at: `${today}T04:00:11Z`, url: 'https://example.invalid/run/1', timer: ['*/15 * * * *'] },
    { workflow: 'results-sync.yml', name: 'Results sync', conclusion: 'success', at: `${today}T03:13:40Z`, url: 'https://example.invalid/run/2', timer: ['13 * * * *'] },
    { workflow: 'event-close.yml', name: 'Daily Event Close', conclusion: 'success', at: `${today}T04:17:02Z`, url: 'https://example.invalid/run/3', timer: ['17 4 * * *'] },
    { workflow: 'evf-sync.yml', name: 'EVF sync', conclusion: 'failure', at: `${iso(end - 2 * DAY)}T05:00:09Z`, url: 'https://example.invalid/run/4', timer: ['0 5 * * *'] },
    { workflow: 'audit-archive.yml', name: 'Audit archive', conclusion: 'success', at: `${today.slice(0, 8)}01T03:20:00Z`, url: 'https://example.invalid/run/5', timer: ['20 3 1 * *'] },
    { workflow: 'ci.yml', name: 'CI', conclusion: 'success', at: `${iso(end - DAY)}T19:42:00Z`, url: 'https://example.invalid/run/6', timer: [] },
  ]
  const snapshots = []
  let own = 62
  let peer = 78
  for (let d = 89; d >= 0; d--) {
    const day = iso(end - d * DAY)
    own += 0.08 + 0.06 * random()
    peer += 0.1 + 0.08 * random()
    if (day.slice(8) === '01') {
      // the monthly move of the audit rows to files
      own -= 1.6
      peer -= 2.1
    }
    snapshots.push({
      dt_day: day, txt_env: 'PROD', num_db_bytes: Math.round(own * 1e6), num_files_bytes: 5_200_000,
      num_audit_day_bytes: 120_000, num_audit_day_rows: 310, num_telemetry_bytes: 380_000,
      jsonb_detail: {
        tables: [
          { table: 'tbl_audit_log', bytes: Math.round((own - 40) * 1e6), rows: 41000 },
          { table: 'tbl_result', bytes: 2_400_000, rows: 9100 }, { table: 'tbl_match_candidate', bytes: 1_900_000, rows: 5200 },
          { table: 'tbl_telemetry_count', bytes: 210_000, rows: 1900 },
        ],
        api: {
          management: { disk_used_bytes: 910_000_000, disk_size_bytes: 8_000_000_000, requests_day: 4200, requests_7day: [] },
          workflows,
          ...(d < 60 ? { peer: { env: 'CERT', db_bytes: Math.round(peer * 1e6), files_bytes: 2_900_000 } } : {}),
        },
      },
    })
  }
  const last = snapshots[snapshots.length - 1]
  const health = {
    snapshots,
    secrets: [
      { name: 'GH_DISPATCH_PAT', expires: iso(end + 9 * DAY) }, { name: 'SUPABASE_ACCESS_TOKEN', expires: iso(end + 190 * DAY) },
      { name: 'FTL_API_KEY', expires: iso(end + 320 * DAY) },
    ],
    now: {
      db_bytes: last.num_db_bytes + 40_000, files_bytes: 5_200_000, audit_day_bytes: 120_000, audit_day_rows: 310,
      keep_days: 30, limit_db_mb: 250, limit_files_mb: 500, limit_audit_day_kb: 2000,
      tables: [
        { table: 'tbl_audit_log', bytes: last.jsonb_detail.tables[0].bytes + 30_000, rows: 41200 },
        { table: 'tbl_result', bytes: 2_420_000, rows: 9180 }, { table: 'tbl_match_candidate', bytes: 1_900_000, rows: 5200 },
        { table: 'tbl_telemetry_count', bytes: 240_000, rows: 2100 }, { table: 'tbl_health_snapshot', bytes: 180_000, rows: 90 },
      ],
      connections: { total: 14, active: 2, max: 60 },
      queues: { recompute: 0 },
      audit_last_move: `${today.slice(0, 8)}01T03:20:00Z`,
      telemetry: { bytes: 420_000, limit_kb: 10000, keep_days: 62, names: names.length, view_rows: views.length, count_rows: counts.length },
    },
  }
  return {
    env: 'PROD', today, seasonStart: '2026-09-01', health,
    report: { names, views, counts, size: health.now.telemetry },
  }
}
