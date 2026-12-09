<!-- The Health dashboard: the admin screen of the accepted mock
     (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5). The shell holds
     the tab strip, the filter row and the selected tab. It reads two functions
     of the database: fn_health_dashboard (the Health snapshots and the numbers
     of this moment) and fn_telemetry_report (the counts of the public forms).
     The tabs System and Database (release 4), and one tab for each form of the
     Form registry (release 5).

     App.svelte loads this file with a dynamic import, so a visitor never
     downloads it (guard G6, TMPERF.07). ADR-126. Tests: HDASH.29–30, HFORM.24. -->
<div class="dash">
  <TabStrip tabs={RELEASED_TABS} selected={tab} onselect={select} />
  <FilterRow {filters} {tab} places={FORMS.find((f) => f.id === tab)?.places ?? []} onchange={change} />
  <div class="body">
    {#if error}
      <div class="failed" role="alert">
        <p>{ht('read_failed', { error })}</p>
        <button onclick={read}>{ht('read_again')}</button>
      </div>
    {:else if !health || !report}
      <p class="small">{ht('reading', { env })}</p>
    {:else}
      {#if reading}<p class="small reading" aria-live="polite">{ht('reading_again')}</p>{/if}
      {#if tab === 'database'}
        <DatabaseTab {health} {filters} {env} {egressBytes} {today} onmeasure={read} />
      {:else if tab === 'system'}
        <SystemTab {report} {filters} {health} {today} onsavesecret={saveSecret} ondeletesecret={deleteSecret} />
      {:else}
        {#key tab}<FormTab form={tab} {report} {filters} />{/key}
      {/if}
    {/if}
  </div>
</div>

<script lang="ts">
  import { onMount } from 'svelte'
  import TabStrip from './TabStrip.svelte'
  import FilterRow from './FilterRow.svelte'
  import SystemTab from './SystemTab.svelte'
  import DatabaseTab from './DatabaseTab.svelte'
  import FormTab from './FormTab.svelte'
  import { FORMS } from '../../lib/telemetry/registry'
  import { RELEASED_TABS } from '../../lib/health/tabs'
  import { ht } from '../../lib/health/text'
  import { LOAD, type HealthLoad } from '../../lib/health/api'
  import { addDays, dayList, parseReport, periodRange, todayWarsaw, type Filters, type Report } from '../../lib/health/slice'
  import type { HealthData } from '../../lib/health/database'

  let {
    env,
    seasonStart = null,
    today = todayWarsaw(),
    load = LOAD,
  }: {
    /** The environment that the admin UI reads: CERT or PROD. */
    env: string
    /** The first day of the active season, for the period Season. */
    seasonStart?: string | null
    /** The day of today in Warsaw. A test gives a fixed day. */
    today?: string
    /** The four calls to the database. A test gives its own. */
    load?: HealthLoad
  } = $props()

  /** The first day of a read for the period All: before each day that has data. */
  const FAR = '2020-01-01'

  // The start state of the mock: the last 90 days, one dot for each week.
  const start = (): Filters => ({
    period: '90', group: 'week', days: 'all', hours: 'all', device: 'all', place: 'all',
    ...periodRange('90', today, seasonStart, null),
  })

  let tab = $state('system')
  let filters: Filters = $state(start())
  // The two answers are never changed in place: read() gives new ones. $state.raw
  // keeps them without a proxy on each row, so a read of the counts stays fast.
  let health: HealthData | null = $state.raw(null)
  let report: Report | null = $state.raw(null)
  let error: string | null = $state(null)
  let reading = $state(false)
  let turn = 0

  // I4: no API gives the egress. The sum of the answer sizes of the public forms is an estimate.
  const egressBytes = $derived.by(() => {
    if (!report) return 0
    const inPeriod = new Set(dayList(filters.from, filters.to))
    let sum = 0
    for (const c of report.counts) if (c.action === 'request' && inPeriod.has(c.day)) sum += c.bytes
    return sum
  })

  async function read() {
    const mine = ++turn
    reading = true
    error = null
    const all = filters.period === 'all'
    const from = all ? FAR : filters.from
    // The counts of the period before come in the same answer, for the change of the tile Views.
    const before = all ? FAR : addDays(filters.from, -dayList(filters.from, filters.to).length)
    try {
      const [h, raw] = await Promise.all([load.health(from, filters.to), load.report(before, filters.to)])
      if (mine !== turn) return
      const parsed = parseReport(raw)
      if (all) {
        // The period All starts at the first day that has a count or a snapshot.
        const firstSnapshot = h.snapshots.map((s) => s.dt_day).sort()[0] ?? null
        const first = [parsed.firstDay, firstSnapshot].filter((d): d is string => !!d).sort()[0] ?? null
        filters = { ...filters, ...periodRange('all', today, seasonStart, first) }
      }
      health = h
      report = parsed
    } catch (e) {
      if (mine !== turn) return
      error = e instanceof Error ? e.message : String(e)
    } finally {
      if (mine === turn) reading = false
    }
  }

  /** A new tab reads nothing again. The filter Opened from belongs to one form, so it goes back to All. */
  function select(id: string) {
    tab = id
    if (filters.place !== 'all') filters = { ...filters, place: 'all' }
  }

  function change(patch: Partial<Filters>) {
    if (patch.period && patch.period !== 'custom') {
      filters = { ...filters, period: patch.period, ...periodRange(patch.period, today, seasonStart, null) }
      read()
    } else if (patch.from || patch.to) {
      filters = { ...filters, ...patch }
      read()
    } else {
      // The group, the days, the hours, the device: the data on the screen is sufficient.
      filters = { ...filters, ...patch }
    }
  }

  async function saveSecret(name: string, expires: string) {
    try {
      await load.saveSecret(name, expires)
      await read()
    } catch (e) {
      error = e instanceof Error ? e.message : String(e)
    }
  }

  async function deleteSecret(name: string) {
    try {
      await load.deleteSecret(name)
      await read()
    } catch (e) {
      error = e instanceof Error ? e.message : String(e)
    }
  }

  onMount(() => {
    read()
  })
</script>

<style>
  /* The look of the accepted mock. The variables have the prefix --h-, so that
     they do not change a colour of the application around the dashboard. */
  .dash {
    --h-surface: #fff; --h-surface-2: #f1f3f6; --h-ink: #0f1319; --h-muted: #414b59; --h-faint: #6b7686;
    --h-line: #dfe4ec; --h-line-strong: #b3bdcc; --h-accent: #12467e; --h-accent-soft: #dbe7f5;
    --h-good: #1d6b3a; --h-warn: #8a5a00; --h-danger: #a12727; --h-mono: ui-monospace, SFMono-Regular, Menlo, monospace;
    border: 1px solid var(--h-line-strong); border-radius: 14px; background: var(--h-surface); color: var(--h-ink);
    margin: 16px auto; max-width: 1240px; overflow: hidden; font-family: system-ui, sans-serif; font-size: 15px; line-height: 1.5;
    text-align: left;
  }
  .body { padding: 18px 22px 26px; }
  .failed { border-left: 4px solid var(--h-danger); padding: 4px 16px; }
  .failed button, .dash :global(button.measure), .dash :global(.secret-form button) {
    font: 600 13.5px system-ui, sans-serif; padding: 6px 12px; border: 1px solid var(--h-accent); border-radius: 8px;
    background: var(--h-accent); color: #fff; cursor: pointer;
  }
  .dash :global(.secret-form button:disabled) { background: var(--h-surface-2); color: var(--h-faint); border-color: var(--h-line-strong); cursor: default; }
  .reading { margin: 0 0 8px; }

  .dash :global(.sec) {
    font: 700 12.5px var(--h-mono); letter-spacing: 0.07em; text-transform: uppercase; color: var(--h-muted);
    margin: 26px 0 10px; padding-top: 14px; border-top: 1px solid var(--h-line);
  }
  .dash :global(.sec:first-child), .dash :global(.sechead:first-child .sec) { margin-top: 0; padding-top: 0; border-top: 0; }
  .dash :global(.sechead) { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px; margin-bottom: 10px; }
  .dash :global(.sechead .sec) { margin-bottom: 0; }
  .dash :global(.tiles) { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 0 0 16px; }
  .dash :global(.tile) { border: 1px solid var(--h-line); border-radius: 10px; padding: 10px 14px; }
  .dash :global(.tile .k) { font: 700 11px var(--h-mono); letter-spacing: 0.05em; text-transform: uppercase; color: var(--h-faint); }
  .dash :global(.tile .v) { font-size: 26px; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.25; }
  .dash :global(.tile .s) { font-size: 12.5px; color: var(--h-muted); min-height: 1.5em; }
  .dash :global(.up) { color: #006c10; }
  .dash :global(.down) { color: var(--h-danger); }
  .dash :global(.grid2) { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 18px; }
  .dash :global(.card) { border: 1px solid var(--h-line); border-radius: 10px; padding: 12px 14px; min-width: 0; }
  .dash :global(.card.gap) { margin-top: 18px; }
  .dash :global(.card h4) { margin: 0 0 2px; font-size: 15px; }
  .dash :global(.card .sub) { font-size: 12.5px; color: var(--h-faint); margin: 0 0 6px; }
  .dash :global(.sub-head) { margin: 18px 0 6px; font-size: 15px; }
  .dash :global(.legend) { display: flex; flex-wrap: wrap; gap: 6px 8px; margin: 4px 0 6px; }
  .dash :global(.legend button) {
    all: unset; cursor: pointer; font-size: 12.5px; padding: 2px 9px 2px 6px; border: 1px solid var(--h-line);
    border-radius: 999px; display: inline-flex; align-items: center; gap: 6px;
  }
  .dash :global(.legend button:focus-visible) { outline: 2px solid var(--h-accent); }
  .dash :global(.legend button.off) { opacity: 0.38; }
  .dash :global(.legend i) { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
  .dash :global(.linkbtn) { all: unset; cursor: pointer; font-size: 12.5px; font-weight: 400; color: var(--h-accent); text-decoration: underline; margin-left: 8px; }
  .dash :global(.linkbtn:focus-visible) { outline: 2px solid var(--h-accent); }
  .dash :global(.scroll) { overflow-x: auto; }
  .dash :global(table) { border-collapse: collapse; width: 100%; font: 14.5px/1.4 system-ui, sans-serif; }
  .dash :global(th), .dash :global(td) { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--h-line); vertical-align: top; }
  .dash :global(th) { font: 700 12px var(--h-mono); letter-spacing: 0.05em; text-transform: uppercase; color: var(--h-muted); background: var(--h-surface-2); }
  .dash :global(td.n), .dash :global(th.n) { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  /* A table of runs and of dates moves sideways on a narrow screen; its cells do not wrap. */
  .dash :global(table.work td), .dash :global(table.secrets td) { white-space: nowrap; }
  .dash :global(code) { font: 13.5px var(--h-mono); background: var(--h-surface-2); padding: 1px 5px; border-radius: 4px; }
  .dash :global(td .name) { color: var(--h-faint); font-size: 13px; margin-left: 8px; }
  .dash :global(.st) { font: 700 12.5px var(--h-mono); }
  .dash :global(.st.ok) { color: var(--h-good); }
  .dash :global(.st.bad) { color: var(--h-danger); }
  .dash :global(.st.wait) { color: var(--h-warn); }
  .dash :global(.st a) { color: inherit; }
  .dash :global(.small) { font-size: 13px; color: var(--h-muted); }
  .dash :global(.secret-form) { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin-top: 10px; }
  .dash :global(.secret-form label) { font: 700 11.5px var(--h-mono); letter-spacing: 0.05em; text-transform: uppercase; color: var(--h-faint); }
  .dash :global(.secret-form input) { font: 13.5px system-ui, sans-serif; padding: 5px 8px; border: 1px solid var(--h-line-strong); border-radius: 8px; background: #fff; color: var(--h-ink); }
  .dash :global(.secret-form input[type='text']) { font-family: var(--h-mono); min-width: 220px; }
  .dash :global(.secret-form .small) { flex-basis: 100%; }
  @media (max-width: 900px) {
    .dash :global(.grid2) { grid-template-columns: 1fr; }
  }
  @media (max-width: 700px) {
    .dash { margin: 8px 0; border-radius: 0; border-left: 0; border-right: 0; }
    .body { padding: 14px 12px 20px; }
    .dash :global(.tiles) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .dash :global(.tile .v) { font-size: 21px; }
    .dash :global(td), .dash :global(th) { min-width: 68px; }
    .dash :global(td code) { white-space: nowrap; }
    /* A wide table moves sideways: only its first column wraps. */
    .dash :global(table.limits td:not(:first-child)), .dash :global(table.largest td:not(:first-child)) { white-space: nowrap; }
  }
</style>
