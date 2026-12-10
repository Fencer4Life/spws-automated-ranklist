// The numbers of the tab Database of the accepted mock: the Free plan limits,
// the size over time, the table of all limits and the largest tables.
// The data is fn_health_dashboard: the Health snapshots of the period, and the
// numbers of this moment. ADR-126 and ADR-125 (the Size check and its limits).
// Plain code with no DOM. Tests: HDASH.15–17.

import { ht, fmt, dec } from './text'
import { dayText, type Point, type TelemetrySize } from './slice'
import type { Secret, State, WorkflowRun } from './signals'

const MB = 1_000_000
const GB = 1_000_000_000

/** The limits of the Supabase Free plan. The alerts below them are in the configuration row of ADR-125. */
export const FREE_PLAN_DB_MB = 500
export const FREE_PLAN_FILES_MB = 1000
export const FREE_PLAN_EGRESS_GB = 5
export const FREE_PLAN_PAUSE_DAYS = 7
/** The growth budget of the database, plan section 1. */
export const GROWTH_BUDGET_MB_MONTH = 3.2
/** The first message of the telemetry limit, as WARN_SHARE of the Health snapshot. */
export const TELEMETRY_WARN_SHARE = 70
/** The alert value of the WAL files of a day, as WAL_FILES_DAY_ALERT of the Health snapshot. */
export const WAL_FILES_DAY_ALERT = 200
export const USAGE_PAGE = 'https://supabase.com/dashboard/org/_/usage'

export interface TableSize {
  table: string
  bytes: number
  rows: number
}

export interface Management {
  disk_used_bytes?: number
  disk_size_bytes?: number
  requests_day?: number
  requests_7day?: unknown[]
  error?: string
}

export interface SnapshotDetail {
  tables?: TableSize[]
  connections?: { total: number; active: number; max: number }
  queues?: { recompute: number }
  audit_last_move?: string | null
  limits?: Record<string, number>
  api?: {
    management?: Management
    workflows?: WorkflowRun[]
    /** The size of the other environment (release 4). */
    peer?: { env: string; db_bytes: number; files_bytes: number }
    alert_state?: unknown
    /** The WAL file counter (fn_wal_counter) and the WAL files of a day. */
    wal?: { archived?: number; at?: string; files_day?: number | null; error?: string }
  }
}

/** One row of tbl_health_snapshot. */
export interface Snapshot {
  dt_day: string
  txt_env: string
  num_db_bytes: number | null
  num_files_bytes: number | null
  num_audit_day_bytes: number | null
  num_audit_day_rows: number | null
  num_telemetry_bytes: number | null
  jsonb_detail: SnapshotDetail
}

/** The numbers of this moment: fn_size_report, fn_health_measure and fn_telemetry_size. */
export interface HealthNow {
  db_bytes: number
  files_bytes: number
  audit_day_bytes: number
  audit_day_rows: number
  keep_days: number
  limit_db_mb: number
  limit_files_mb: number
  limit_audit_day_kb: number
  tables: TableSize[]
  connections: { total: number; active: number; max: number }
  queues: { recompute: number }
  audit_last_move: string | null
  telemetry: Partial<TelemetrySize>
}

/** The answer of fn_health_dashboard. */
export interface HealthData {
  snapshots: Snapshot[]
  secrets: Secret[]
  now: HealthNow
}

/** The last snapshot of one environment, or null. */
export function latestSnapshot(snapshots: Snapshot[], env: string): Snapshot | null {
  let last: Snapshot | null = null
  for (const s of snapshots) if (s.txt_env === env && (!last || s.dt_day > last.dt_day)) last = s
  return last
}

/** The database and the files of one snapshot, with the other environment where the snapshot holds it. */
export function together(s: Snapshot): { db: number; files: number; peer: string | null } {
  const peer = s.jsonb_detail?.api?.peer
  return {
    db: (s.num_db_bytes ?? 0) + (peer?.db_bytes ?? 0),
    files: (s.num_files_bytes ?? 0) + (peer?.files_bytes ?? 0),
    peer: peer?.env ?? null,
  }
}

export interface SizePoints {
  /** The database of this environment, in MB. */
  own: Point[]
  /** The two environments together, in MB. Null on a day whose snapshot has one environment. */
  both: { label: string; y: number | null }[]
  /** The name of the other environment, or null when no snapshot holds it. */
  peer: string | null
}

/** One dot for each snapshot day of the environment. */
export function sizePoints(snapshots: Snapshot[], env: string): SizePoints {
  const rows = snapshots.filter((s) => s.txt_env === env).sort((a, b) => a.dt_day.localeCompare(b.dt_day))
  const out: SizePoints = { own: [], both: [], peer: null }
  for (const s of rows) {
    const t = together(s)
    const label = dayText(s.dt_day)
    out.own.push({ label, y: (s.num_db_bytes ?? 0) / MB })
    out.both.push({ label, y: t.peer ? t.db / MB : null })
    if (t.peer) out.peer = t.peer
  }
  return out
}

export interface Growth {
  mb: number
  days: number
}

/**
 * The growth of the database from the first snapshot to the last one. The two
 * environments together when the two snapshots hold both; if not, this
 * environment only. Null with less than two snapshots.
 */
export function growth(snapshots: Snapshot[]): Growth | null {
  const rows = [...snapshots].sort((a, b) => a.dt_day.localeCompare(b.dt_day))
  if (rows.length < 2) return null
  const first = rows[0]
  const last = rows[rows.length - 1]
  const days = Math.round((Date.parse(`${last.dt_day}T00:00:00Z`) - Date.parse(`${first.dt_day}T00:00:00Z`)) / 864e5)
  if (days <= 0) return null
  const a = together(first)
  const b = together(last)
  const bytes = a.peer && b.peer ? b.db - a.db : (last.num_db_bytes ?? 0) - (first.num_db_bytes ?? 0)
  return { mb: bytes / MB, days }
}

/** The years to the limit of the Free plan at this growth. Null when the database does not grow. */
export function yearsToLimit(mbNow: number, g: Growth | null): number | null {
  if (!g || g.mb <= 0) return null
  return (FREE_PLAN_DB_MB - mbNow) / ((g.mb / g.days) * 365)
}

export interface LimitRow {
  id: string
  label: string
  value: string
  limit: string
  part: string
  state: State
  text: string
  source: string
  href?: string
}

const pct = (part: number, whole: number) => (whole > 0 ? `${Math.round((part / whole) * 100)} %` : '–')

/**
 * The rows of the table "All limits". `latest` is the last Health snapshot of
 * the environment: it holds the other environment and the Management API numbers.
 * `egressBytes` is the sum of the answer sizes that the public forms measured.
 */
export function limitRows(now: HealthNow, latest: Snapshot | null, env: string, egressBytes: number): LimitRow[] {
  const peer = latest?.jsonb_detail?.api?.peer ?? null
  const management = latest?.jsonb_detail?.api?.management
  const measured = !!management && !management.error
  const envs = peer ? [env, peer.env].sort().join(' + ') : env
  const rows: LimitRow[] = []

  const dbMb = (now.db_bytes + (peer?.db_bytes ?? 0)) / MB
  rows.push({
    id: 'db', label: ht('limit_db', { envs }), value: `${dec(dbMb, 1)} MB`, limit: `${fmt(FREE_PLAN_DB_MB)} MB`,
    part: pct(dbMb, FREE_PLAN_DB_MB),
    state: dbMb >= FREE_PLAN_DB_MB ? 'bad' : dbMb >= now.limit_db_mb ? 'wait' : 'ok',
    text: dbMb >= FREE_PLAN_DB_MB ? ht('above_limit') : dbMb >= now.limit_db_mb ? ht('above_alert_mb', { n: fmt(now.limit_db_mb) }) : ht('good'),
    source: 'fn_size_report',
  })

  const filesMb = (now.files_bytes + (peer?.files_bytes ?? 0)) / MB
  rows.push({
    id: 'files', label: ht('limit_files', { envs }), value: `${dec(filesMb, 1)} MB`, limit: `${fmt(FREE_PLAN_FILES_MB)} MB`,
    part: pct(filesMb, FREE_PLAN_FILES_MB),
    state: filesMb >= FREE_PLAN_FILES_MB ? 'bad' : filesMb >= now.limit_files_mb ? 'wait' : 'ok',
    text: filesMb >= FREE_PLAN_FILES_MB ? ht('above_limit') : filesMb >= now.limit_files_mb ? ht('above_alert_mb', { n: fmt(now.limit_files_mb) }) : ht('good'),
    source: 'fn_size_report',
  })

  const tmBytes = now.telemetry?.bytes ?? 0
  const tmLimit = (now.telemetry?.limit_kb ?? 0) * 1000
  const share = tmLimit ? (tmBytes / tmLimit) * 100 : 0
  rows.push({
    id: 'telemetry', label: ht('limit_telemetry', { env }), value: `${dec(tmBytes / MB, 2)} MB`,
    limit: tmLimit ? `${fmt(tmLimit / MB)} MB` : '–', part: pct(tmBytes, tmLimit),
    state: share >= 100 ? 'bad' : share >= TELEMETRY_WARN_SHARE ? 'wait' : 'ok',
    text: share >= 100 ? ht('tm_at_limit') : share >= TELEMETRY_WARN_SHARE ? ht('tm_above_share', { n: TELEMETRY_WARN_SHARE }) : ht('good'),
    source: 'fn_telemetry_size',
  })

  const auditKb = now.audit_day_bytes / 1000
  rows.push({
    id: 'audit', label: ht('limit_audit', { env }), value: `${fmt(auditKb)} kB`, limit: `${fmt(now.limit_audit_day_kb)} kB`,
    part: pct(auditKb, now.limit_audit_day_kb),
    state: auditKb >= now.limit_audit_day_kb ? 'wait' : 'ok',
    text: auditKb >= now.limit_audit_day_kb ? ht('above_alert') : ht('good'),
    source: 'fn_size_report',
  })

  // Each closed WAL file costs 16 MB of disk work: the Disk IO Budget of the compute.
  const walDay = latest?.jsonb_detail?.api?.wal?.files_day
  rows.push(
    typeof walDay === 'number'
      ? {
          id: 'wal', label: ht('limit_wal', { env }), value: fmt(walDay), limit: fmt(WAL_FILES_DAY_ALERT),
          part: pct(walDay, WAL_FILES_DAY_ALERT), state: walDay >= WAL_FILES_DAY_ALERT ? 'wait' : 'ok',
          text: walDay >= WAL_FILES_DAY_ALERT ? ht('above_alert') : ht('good'), source: 'pg_stat_archiver',
        }
      : { id: 'wal', label: ht('limit_wal', { env }), value: ht('not_measured'), limit: fmt(WAL_FILES_DAY_ALERT), part: '–', state: 'wait', text: ht('no_number'), source: 'pg_stat_archiver' },
  )

  const conn = now.connections ?? { total: 0, active: 0, max: 0 }
  rows.push({
    id: 'connections', label: ht('limit_connections', { env }), value: fmt(conn.total), limit: fmt(conn.max), part: pct(conn.total, conn.max),
    state: conn.max && conn.total / conn.max >= 0.8 ? 'wait' : 'ok',
    text: conn.max && conn.total / conn.max >= 0.8 ? ht('above_80') : ht('good'),
    source: 'SQL',
  })

  const used = management?.disk_used_bytes ?? 0
  const size = management?.disk_size_bytes ?? 0
  rows.push(
    measured && size
      ? {
          id: 'disk', label: ht('limit_disk', { env }), value: `${dec(used / GB, 2)} GB`, limit: `${dec(size / GB, 2)} GB`, part: pct(used, size),
          state: used / size >= 0.8 ? 'wait' : 'ok', text: used / size >= 0.8 ? ht('above_80') : ht('good'), source: 'Management API',
        }
      : { id: 'disk', label: ht('limit_disk', { env }), value: ht('not_measured'), limit: '–', part: '–', state: 'wait', text: ht('no_number'), source: 'Management API' },
  )

  rows.push(
    measured
      ? { id: 'requests', label: ht('limit_requests', { env }), value: fmt(management?.requests_day ?? 0), limit: '–', part: '–', state: 'ok', text: ht('no_limit'), source: 'Management API' }
      : { id: 'requests', label: ht('limit_requests', { env }), value: ht('not_measured'), limit: '–', part: '–', state: 'wait', text: ht('no_number'), source: 'Management API' },
  )

  rows.push({
    id: 'egress', label: ht('limit_egress'), value: `${dec(egressBytes / GB, 3)} GB`, limit: `${FREE_PLAN_EGRESS_GB} GB`,
    part: pct(egressBytes / GB, FREE_PLAN_EGRESS_GB), state: 'wait',
    text: ht('egress_estimate'), source: ht('usage_page'), href: USAGE_PAGE,
  })

  const active = measured && (management?.requests_day ?? 0) > 0
  rows.push({
    id: 'pause', label: ht('limit_pause', { env }), value: active ? ht('pause_active') : measured ? ht('pause_idle') : ht('not_measured'),
    limit: ht('pause_days', { n: FREE_PLAN_PAUSE_DAYS }), part: '–', state: active ? 'ok' : 'wait',
    text: active ? ht('good') : measured ? ht('pause_warn') : ht('no_number'), source: 'Management API',
  })
  return rows
}

export interface TableRow {
  table: string
  mb: number
  rows: number
  /** The growth against the first snapshot of the period, in MB. Null when that snapshot has no such table. */
  growthMb: number | null
}

/** The largest tables of this moment, with the growth against an earlier snapshot. */
export function tableRows(now: TableSize[], earlier: TableSize[] | undefined): TableRow[] {
  const before = new Map((earlier ?? []).map((t) => [t.table, t.bytes]))
  return (now ?? []).map((t) => {
    const old = before.get(t.table)
    return { table: t.table, mb: t.bytes / MB, rows: t.rows, growthMb: old === undefined ? null : (t.bytes - old) / MB }
  })
}
