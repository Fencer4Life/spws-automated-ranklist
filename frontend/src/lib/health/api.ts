// The four calls of the Health dashboard. A signed-in admin only: the database
// refuses each one for a visitor (ADR-126, pgTAP 155 and 156).
// This file is in lib/health/, so the public bundle does not load it (guard G6).

import { getClient } from '../api'
import type { HealthData } from './database'
import type { RawReport } from './slice'

/** The Health snapshots of the period, the secrets, and the numbers of this moment. */
export async function fetchHealth(from: string, to: string): Promise<HealthData> {
  const { data, error } = await getClient().rpc('fn_health_dashboard', { p_from: from, p_to: to })
  if (error) throw new Error(error.message)
  return data as HealthData
}

/** The counts of the Telemetry module for the period. */
export async function fetchReport(from: string, to: string): Promise<RawReport> {
  const { data, error } = await getClient().rpc('fn_telemetry_report', { p_from: from, p_to: to })
  if (error) throw new Error(error.message)
  return data as RawReport
}

/** Decision D10: the name of a secret and the date on which it expires. Never a value. */
export async function saveSecret(name: string, expires: string): Promise<void> {
  const { error } = await getClient()
    .from('tbl_health_secret')
    .upsert({ txt_name: name, dt_expires: expires, ts_updated: new Date().toISOString() }, { onConflict: 'txt_name' })
  if (error) throw new Error(error.message)
}

export async function deleteSecret(name: string): Promise<void> {
  const { error } = await getClient().from('tbl_health_secret').delete().eq('txt_name', name)
  if (error) throw new Error(error.message)
}

export interface HealthLoad {
  health: (from: string, to: string) => Promise<HealthData>
  report: (from: string, to: string) => Promise<RawReport>
  saveSecret: (name: string, expires: string) => Promise<void>
  deleteSecret: (name: string) => Promise<void>
}

export const LOAD: HealthLoad = { health: fetchHealth, report: fetchReport, saveSecret, deleteSecret }
