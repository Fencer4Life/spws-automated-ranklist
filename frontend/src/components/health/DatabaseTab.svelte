<!-- The tab Database of the Health dashboard (mock rev 5, decision M4 A): numbers,
     one chart of the size against the limit of the Free plan and the alert of
     the Size check (ADR-125), the table of all limits, and the largest tables.
     The limit of the Free plan is for CERT and PROD together. The admin UI reads
     one environment, and each Health snapshot holds the size of the other one.
     ADR-126. Test: HDASH.28. -->
<div class="sechead">
  <div class="sec">{ht('db_limits', { scope, day: dayTextLong(today) })}</div>
  <button class="measure" onclick={onmeasure}>{ht('measure_now')}</button>
</div>
<div class="tiles">
  <div class="tile">
    <div class="k">{ht('db_size')}</div>
    <div class="v">{dec(dbMb, 1)} MB</div>
    <div class="s">
      {#if peer}
        {ht('db_size_sub_both', { share: share(dbMb, FREE_PLAN_DB_MB), limit: FREE_PLAN_DB_MB, env, own: dec(health.now.db_bytes / MB, 1), peer: peer.env, other: dec(peer.db_bytes / MB, 1) })}
      {:else}
        {ht('db_size_sub_one', { share: share(dbMb, FREE_PLAN_DB_MB), limit: FREE_PLAN_DB_MB, env })}
      {/if}
    </div>
  </div>
  <div class="tile"><div class="k">{ht('db_free')}</div><div class="v">{fmt(FREE_PLAN_DB_MB - dbMb)} MB</div><div class="s">{ht('db_free_sub', { limit: fmt(health.now.limit_db_mb) })}</div></div>
  <div class="tile">
    <div class="k">{ht('db_growth')}</div>
    <div class="v">{grown ? `${dec(grown.mb, 1)} MB` : '–'}</div>
    <div class="s">
      {#if grown}
        {hp('db_growth_days', grown.days)} ·
        <span class={monthly <= GROWTH_BUDGET_MB_MONTH ? 'up' : 'down'}>{monthly <= GROWTH_BUDGET_MB_MONTH ? ht('db_growth_below', { budget }) : ht('db_growth_above', { budget })}</span>
      {:else}
        {ht('db_growth_none')}
      {/if}
    </div>
  </div>
  <div class="tile"><div class="k">{ht('db_years')}</div><div class="v">{yearsText}</div><div class="s">{years === null ? ht('db_years_none') : ht('db_years_sub')}</div></div>
  <div class="tile"><div class="k">{ht('db_audit')}</div><div class="v">{fmt(health.now.audit_day_bytes / 1000)} kB</div><div class="s">{ht('db_audit_sub', { limit: fmt(health.now.limit_audit_day_kb), rows: fmt(health.now.audit_day_rows) })}</div></div>
  <div class="tile"><div class="k">{ht('db_files')}</div><div class="v">{dec(filesMb, 1)} MB</div><div class="s">{ht('db_files_sub', { share: share(filesMb, FREE_PLAN_FILES_MB), limit: fmt(FREE_PLAN_FILES_MB), alert: fmt(health.now.limit_files_mb) })}</div></div>
  <div class="tile"><div class="k">{ht('db_telemetry')}</div><div class="v">{dec(telemetryBytes / MB, 2)} MB</div><div class="s">{ht('db_telemetry_sub', { share: share(telemetryBytes, telemetryLimit), limit: fmt(telemetryLimit / MB) })}</div></div>
</div>

<div class="card">
  <h4>{peer ? ht('db_chart_both', { scope, env }) : ht('db_chart_one', { env })}</h4>
  <p class="sub">{ht('db_chart_sub')}</p>
  {#if points.own.length}
    <LineChart series={sizeSeries} lines={limitLines} right={150} unit="MB" labels label={ht('aria_db')} />
  {:else}
    <!-- The text is fixed text of the locale files, with <code> for the name of the job. -->
    <p class="small">{@html ht('db_no_snapshot')}</p>
  {/if}
</div>

<div class="sec">{ht('db_all', { when: latest ? ht('db_when_both', { day: dayTextLong(latest.dt_day) }) : ht('db_when_now') })}</div>
<div class="scroll">
  <table class="limits">
    <thead><tr><th>{ht('th_limit')}</th><th class="n">{ht('th_value')}</th><th class="n">{ht('th_limit')}</th><th class="n">{ht('th_part')}</th><th>{ht('th_state')}</th><th>{ht('th_source')}</th></tr></thead>
    <tbody>
      {#each limits as r (r.id)}
        <tr>
          <td>{r.label}</td><td class="n">{r.value}</td><td class="n">{r.limit}</td><td class="n">{r.part}</td>
          <td><span class="st {r.state}">{MARK[r.state]} {r.text}</span></td>
          <td>{#if r.href}<a href={r.href} target="_blank" rel="noopener">{r.source}</a>{:else}<code>{r.source}</code>{/if}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>
<p class="small">{ht('db_egress_note')}</p>

<div class="sec">{ht('db_tables', { env })}</div>
<div class="scroll">
  <table class="largest">
    <thead><tr><th>{ht('th_table')}</th><th class="n">{ht('th_size')}</th><th class="n">{ht('th_rows')}</th><th class="n">{ht('db_growth')}</th><th>{ht('th_note')}</th></tr></thead>
    <tbody>
      {#each tables as t (t.table)}
        <tr>
          <td><code>{t.table}</code></td>
          <td class="n">{dec(t.mb, 1)} MB</td>
          <td class="n">{fmt(t.rows)}</td>
          <td class="n">{t.growthMb === null ? '–' : Math.abs(t.growthMb) < 0.05 ? '0' : `${t.growthMb > 0 ? '+' : '−'}${dec(Math.abs(t.growthMb), 1)} MB`}</td>
          <td>{note(t.table)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>
<p class="small">{ht('db_tables_note')}</p>

<script lang="ts">
  import LineChart from './LineChart.svelte'
  import { ht, hp, fmt, dec } from '../../lib/health/text'
  import { dayTextLong, type Filters } from '../../lib/health/slice'
  import type { State } from '../../lib/health/signals'
  import {
    latestSnapshot, sizePoints, growth, yearsToLimit, limitRows, tableRows,
    FREE_PLAN_DB_MB, FREE_PLAN_FILES_MB, GROWTH_BUDGET_MB_MONTH, type HealthData,
  } from '../../lib/health/database'

  let {
    health,
    filters,
    env,
    egressBytes,
    today,
    onmeasure,
  }: {
    health: HealthData
    filters: Filters
    /** The environment that the admin UI reads: CERT or PROD. */
    env: string
    /** The sum of the answer sizes of the public forms in the period. */
    egressBytes: number
    today: string
    onmeasure: () => void
  } = $props()

  const MB = 1_000_000
  const MARK: Record<State, string> = { ok: '✓', bad: '✗', wait: '!' }
  const share = (part: number, whole: number) => (whole > 0 ? `${Math.round((part / whole) * 100)} %` : '–')

  const own = $derived(health.snapshots.filter((s) => s.txt_env === env && s.dt_day >= filters.from && s.dt_day <= filters.to))
  const latest = $derived(latestSnapshot(health.snapshots, env))
  const peer = $derived(latest?.jsonb_detail?.api?.peer ?? null)
  const envs = $derived(peer ? [env, peer.env].sort() : [env])
  /** The environments that the limit of the Free plan counts: both, or the one that the admin UI reads. */
  const scope = $derived(peer ? ht('db_together', { a: envs[0], b: envs[1] }) : env)
  const dbMb = $derived((health.now.db_bytes + (peer?.db_bytes ?? 0)) / MB)
  const filesMb = $derived((health.now.files_bytes + (peer?.files_bytes ?? 0)) / MB)
  const telemetryBytes = $derived(health.now.telemetry?.bytes ?? 0)
  const telemetryLimit = $derived((health.now.telemetry?.limit_kb ?? 0) * 1000)

  const grown = $derived(growth(own))
  const monthly = $derived(grown ? (grown.mb / grown.days) * 30 : 0)
  const budget = $derived(dec(GROWTH_BUDGET_MB_MONTH, 1))
  const years = $derived(yearsToLimit(dbMb, grown))
  const yearsText = $derived(years === null ? '–' : years >= 100 ? ht('db_years_more') : years >= 10 ? fmt(years) : dec(years, 1))

  const points = $derived(sizePoints(own, env))
  const sizeSeries = $derived(
    points.peer
      ? [
          { name: envs.join(' + '), color: '#257de0', pts: points.both },
          { name: env, color: '#3a4250', hollow: true, pts: points.own },
        ]
      : [{ name: env, color: '#257de0', pts: points.own }],
  )
  const limitLines = $derived([
    { y: FREE_PLAN_DB_MB, label: ht('db_line_limit', { n: FREE_PLAN_DB_MB }), color: '#dc3c3d' },
    { y: health.now.limit_db_mb, label: ht('db_line_alert', { n: health.now.limit_db_mb }), color: '#f18a59' },
  ])

  const limits = $derived(limitRows(health.now, latest, env, egressBytes))
  const tables = $derived(tableRows(health.now.tables, own.length ? own[0].jsonb_detail?.tables : undefined))

  function note(table: string): string {
    if (table === 'tbl_audit_log') {
      return health.now.audit_last_move
        ? ht('note_audit_moved', { day: dayTextLong(health.now.audit_last_move), days: health.now.keep_days })
        : ht('note_audit', { days: health.now.keep_days })
    }
    if (table.startsWith('tbl_telemetry_')) return ht('note_telemetry')
    if (table === 'tbl_health_snapshot') return ht('note_snapshot')
    return ''
  }
</script>
