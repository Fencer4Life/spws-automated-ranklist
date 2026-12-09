<!-- The tab System of the Health dashboard (mock rev 5):
       1 the traffic of the public forms, from the counts of the Telemetry module;
       2 the scheduled work, from the last Health snapshot;
       3 the data flow and the errors, and the secrets that expire (decision D10).
     The filter row slices section 1 and the request signals of section 3.
     ADR-126. Tests: HDASH.26–27. -->
<div class="sec">{ht('sys_traffic', { range: periodText(filters.from, filters.to) })}</div>
<div class="tiles">
  <div class="tile">
    <div class="k">{ht('tile_views')}</div>
    <div class="v">{fmt(cur)}</div>
    <div class="s">
      {#if change}
        <span class={change.up ? 'up' : 'down'}>{change.up ? '▲ +' : '▼ −'}{change.pct} %</span> {ht('against_before')}
      {:else}
        {ht('no_earlier')}
      {/if}
    </div>
  </div>
  <div class="tile"><div class="k">{ht('tile_views_day')}</div><div class="v">{f1(cur / Math.max(1, days.length))}</div><div class="s">{ht('tile_views_day_sub')}</div></div>
  <div class="tile"><div class="k">{ht('tile_phone')}</div><div class="v">{allDevices ? `${Math.round((phone / allDevices) * 100)} %` : '–'}</div><div class="s">{ht('tile_phone_sub')}</div></div>
  <div class="tile"><div class="k">{ht('tile_busiest_day')}</div><div class="v">{cur ? dowLong(busyDay) : '–'}</div><div class="s">{cur ? ht('tile_busiest_day_sub', { n: f1(week[busyDay]), day: dowLong(busyDay) }) : ' '}</div></div>
  <div class="tile"><div class="k">{ht('tile_quietest_day')}</div><div class="v">{cur ? dowLong(quietDay) : '–'}</div><div class="s">{ht('tile_quietest_day_sub')}</div></div>
  <div class="tile"><div class="k">{ht('tile_busiest_hour')}</div><div class="v">{cur ? `${two(busyHour)}:00` : '–'}</div><div class="s">{cur ? ht('tile_busiest_hour_sub', { n: f1(hours[busyHour]) }) : ' '}</div></div>
  <div class="tile"><div class="k">{ht('tile_top_form')}</div><div class="v">{topForm ? topForm.name : '–'}</div><div class="s">{topForm ? hp('views', topForm.views) : ' '}</div></div>
</div>

<div class="card">
  <h4>{ht('card_views')} <button class="linkbtn" onclick={() => (table = !table)}>{table ? ht('show_chart') : ht('show_table')}</button></h4>
  <p class="sub">{ht('card_views_sub', { unit: unitLabel(filters.group) })}</p>
  <div class="legend">
    {#each forms as f (f.id)}
      <button class:off={off[f.id]} aria-pressed={!off[f.id]} onclick={() => (off[f.id] = !off[f.id])}><i style:background={f.color}></i>{f.name}</button>
    {/each}
  </div>
  {#if !series.length}
    <p class="small">{ht('select_form')}</p>
  {:else if table}
    <div class="scroll">
      <table>
        <thead><tr><th>{groupLabel(filters.group)}</th>{#each series as s (s.name)}<th class="n">{s.name}</th>{/each}</tr></thead>
        <tbody>
          {#each lastGroups as i (i)}
            <tr><td>{series[0].pts[i].label}</td>{#each series as s (s.name)}<td class="n">{fmt(s.pts[i].y)}</td>{/each}</tr>
          {/each}
        </tbody>
      </table>
    </div>
    <p class="small">{ht('table_last14')}</p>
  {:else}
    <LineChart {series} labels={series.length <= 2} label={ht('aria_views')} />
  {/if}
</div>

<div class="grid2">
  <div class="card">
    <h4>{ht('card_week')}</h4>
    <p class="sub">{ht('card_week_sub')}</p>
    <ColumnChart cols={weekCols} label={ht('card_week')} />
  </div>
  <div class="card">
    <h4>{ht('card_devices')}</h4>
    <p class="sub">{ht('card_devices_sub')}</p>
    {#if ids.length}
      <LineChart series={deviceSeries} height={240} right={84} label={ht('aria_devices')} />
    {/if}
  </div>
</div>

{#if ids.length}
  <div class="card gap">
    <h4>{ht('card_hours')}</h4>
    <p class="sub">{ht('card_hours_sub')}</p>
    <ColumnChart cols={hourCols} height={220} label={ht('card_hours')} />
  </div>
{/if}

<div class="sec">{ht('sys_work')}{latest ? ` · ${ht('snapshot_of', { day: dayTextLong(latest.dt_day) })}` : ''}</div>
{#if latest && !work.length}
  <p class="small">{ht('work_none', { day: dayTextLong(latest.dt_day) })}</p>
{:else if latest}
  <div class="scroll">
    <table class="work">
      <thead><tr><th>{ht('th_workflow')}</th><th>{ht('th_timer')}</th><th>{ht('th_last_run')}</th><th>{ht('th_state')}</th></tr></thead>
      <tbody>
        {#each work as w (w.workflow)}
          <tr>
            <td><code>{w.workflow}</code>{#if w.name}<span class="name">{w.name}</span>{/if}</td>
            <td>{#if w.timer === '–'}–{:else}<code>{w.timer}</code>{/if}</td>
            <td>{w.last}</td>
            <td><span class="st {w.state}">{MARK[w.state]} {#if w.url}<a href={w.url} target="_blank" rel="noopener">{w.text}</a>{:else}{w.text}{/if}</span></td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
  <!-- The text is fixed text of the locale files, with <code> for the two code names. -->
  <p class="small">{@html ht('work_note')}</p>
{:else}
  <p class="small">{@html ht('no_snapshot')}</p>
{/if}

<div class="sec">{ht('sys_flow')}</div>
<div class="scroll">
  <table class="flow">
    <thead><tr><th>{ht('th_signal')}</th><th>{ht('th_value')}</th><th>{ht('th_state')}</th></tr></thead>
    <tbody>
      {#each flow as r (r.id)}
        <tr><td>{r.signal}</td><td>{r.value}</td><td><span class="st {r.state}">{MARK[r.state]} {r.text}</span></td></tr>
      {/each}
    </tbody>
  </table>
</div>
<p class="small">{ht('flow_note')}</p>

<h4 class="sub-head">{ht('secrets_title')}</h4>
<div class="scroll">
  <table class="secrets">
    <thead><tr><th>{ht('th_secret')}</th><th>{ht('th_expires')}</th><th>{ht('th_state')}</th><th></th></tr></thead>
    <tbody>
      {#each secrets as s (s.name)}
        <tr>
          <td><code>{s.name}</code></td>
          <td>{dayTextLong(s.expires)}</td>
          <td><span class="st {s.state}">{MARK[s.state]} {s.text}</span></td>
          <td><button class="linkbtn remove" onclick={() => ondeletesecret(s.name)} aria-label={ht('secret_remove_aria', { name: s.name })}>{ht('secret_remove')}</button></td>
        </tr>
      {:else}
        <tr><td colspan="4" class="small">{ht('secret_none')}</td></tr>
      {/each}
    </tbody>
  </table>
</div>
<div class="secret-form">
  <label for="{uid}-name">{ht('secret_name')}</label>
  <input id="{uid}-name" type="text" placeholder="GH_DISPATCH_PAT" bind:value={newName} autocomplete="off" spellcheck="false" />
  <label for="{uid}-date">{ht('th_expires')}</label>
  <input id="{uid}-date" type="date" bind:value={newDate} />
  <button disabled={!canSave} onclick={save}>{ht('secret_save')}</button>
  <span class="small">{ht('secret_note', { days: SECRET_WINDOW_DAYS })}</span>
</div>

<script lang="ts">
  import LineChart from './LineChart.svelte'
  import ColumnChart from './ColumnChart.svelte'
  import { ht, hp, fmt, f1, dec, dowShort, dowLong } from '../../lib/health/text'
  import {
    addDays, dayList, viewCells, sumViews, busiest, byHour, buckets, delta, periodText, dayTextLong, groupLabel, unitLabel,
    type Filters, type Report,
  } from '../../lib/health/slice'
  import { workflowRows, requestSignals, secretRows, SECRET_NAME, SECRET_WINDOW_DAYS, type State } from '../../lib/health/signals'
  import type { HealthData, Snapshot } from '../../lib/health/database'
  import { formList } from '../../lib/health/tabs'

  let {
    report,
    filters,
    health,
    today,
    onsavesecret,
    ondeletesecret,
  }: {
    /** The counts of the period and of the period before it. */
    report: Report
    filters: Filters
    health: HealthData
    today: string
    onsavesecret: (name: string, expires: string) => void
    ondeletesecret: (name: string) => void
  } = $props()

  const uid = $props.id()
  const MARK: Record<State, string> = { ok: '✓', bad: '✗', wait: '!' }
  const two = (n: number) => (n < 10 ? '0' : '') + n
  // The names follow the language of the application.
  const forms = $derived(formList())

  /** The forms that the admin hid with a click on the legend. */
  let off: Record<string, boolean> = $state({})
  let table = $state(false)
  let newName = $state('')
  let newDate = $state('')

  const days = $derived(dayList(filters.from, filters.to))
  const before = $derived(dayList(addDays(filters.from, -days.length), addDays(filters.from, -1)))
  const cells = $derived(viewCells(report.views))
  const on = $derived(forms.filter((f) => !off[f.id]))
  const ids = $derived(on.map((f) => f.id))
  const total = (list: string[], device = filters.device) => ids.reduce((sum, id) => sum + sumViews(cells, id, list, filters, device), 0)

  const cur = $derived(total(days))
  const change = $derived(delta(cur, total(before)))
  const phone = $derived(total(days, 'phone'))
  const allDevices = $derived(total(days, 'all'))
  const week = $derived(busiest(cells, ids, days, filters))
  const busyDay = $derived(week.indexOf(Math.max(...week)))
  const quietDay = $derived(week.indexOf(Math.min(...week)))
  const hours = $derived(byHour(cells, ids, days, filters))
  const busyHour = $derived(hours.indexOf(Math.max(...hours)))
  const topForm = $derived.by(() => {
    const best = on
      .map((f) => ({ name: f.name, views: sumViews(cells, f.id, days, filters) }))
      .sort((a, b) => b.views - a.views)[0]
    return best && best.views > 0 ? best : null
  })

  const series = $derived(
    on.map((f) => ({
      name: f.name,
      color: f.color,
      pts: buckets(days, filters, (day, hour) => cells.get(f.id, day, hour, filters.device, filters.place)),
    })),
  )
  const lastGroups = $derived.by(() => {
    const count = series.length ? series[0].pts.length : 0
    return Array.from({ length: Math.min(14, count) }, (_, i) => count - Math.min(14, count) + i)
  })
  const deviceSeries = $derived(
    (['phone', 'desktop'] as const).map((device) => ({
      name: ht(`device_${device}`),
      color: '#3a4250',
      hollow: device === 'desktop',
      pts: buckets(days, filters, (day, hour) => ids.reduce((sum, id) => sum + cells.get(id, day, hour, device, filters.place), 0)),
    })),
  )
  const weekCols = $derived(
    [1, 2, 3, 4, 5, 6, 0].map((w) => ({ label: dowShort(w), y: week[w], tip: ht('tip_weekday', { day: dowLong(w), n: f1(week[w]) }) })),
  )
  const hourCols = $derived(
    hours.map((v, h) => ({ label: two(h), y: v, tip: ht('tip_hour', { h: two(h), n: f1(v) }) })),
  )

  // The last Health snapshot of the period holds the last run of each workflow.
  const latest = $derived.by(() => {
    let last: Snapshot | null = null
    for (const s of health.snapshots) if (!last || s.dt_day > last.dt_day) last = s
    return last
  })
  const work = $derived(workflowRows(latest?.jsonb_detail?.api?.workflows ?? []))

  const signals = $derived(requestSignals(report.counts, days, filters.device))
  const flow = $derived.by(() => {
    const queue = health.now.queues?.recompute ?? 0
    const rate = signals.requests ? signals.errors / signals.requests : 0
    const slow = signals.slowest
    const move = health.now.audit_last_move
    const rows: { id: string; signal: string; value: string; state: State; text: string }[] = [
      { id: 'queue', signal: ht('flow_queue'), value: hp('flow_queue_value', queue), state: queue ? 'wait' : 'ok', text: queue ? ht('flow_queue_wait') : ht('good') },
      {
        id: 'errors',
        signal: ht('flow_errors'),
        value: ht('flow_errors_value', { errors: fmt(signals.errors), requests: fmt(signals.requests) }),
        state: !signals.errors ? 'ok' : rate >= 0.01 ? 'wait' : 'ok',
        text: !signals.errors ? ht('good') : rate >= 0.01 ? ht('flow_errors_look') : ht('flow_errors_low'),
      },
      {
        id: 'slowest',
        signal: ht('flow_slowest'),
        value: slow
          ? ht('flow_slowest_value', {
              form: slow.form,
              name: slow.name,
              time: slow.ms >= 1000 ? `${dec(slow.ms / 1000, 1)} s` : `${fmt(slow.ms)} ms`,
              device: ht(`on_${slow.device}`),
            })
          : '–',
        state: slow && slow.ms >= 1000 ? 'wait' : 'ok',
        text: !slow ? ht('flow_slowest_none') : slow.ms >= 1000 ? ht('flow_slowest_look') : ht('good'),
      },
      { id: 'render', signal: ht('flow_render'), value: fmt(signals.renderErrors), state: signals.renderErrors ? 'bad' : 'ok', text: signals.renderErrors ? ht('flow_render_bad') : ht('good') },
      { id: 'move', signal: ht('flow_move'), value: move ? dayTextLong(move) : ht('flow_move_none'), state: 'ok', text: move ? ht('good') : ht('flow_move_first') },
    ]
    return rows
  })

  const secrets = $derived(secretRows(health.secrets ?? [], today))
  const canSave = $derived(SECRET_NAME.test(newName) && /^\d{4}-\d{2}-\d{2}$/.test(newDate))

  function save() {
    if (!canSave) return
    onsavesecret(newName, newDate)
    newName = ''
    newDate = ''
  }
</script>
