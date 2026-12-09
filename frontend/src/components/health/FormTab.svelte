<!-- A form tab of the Health dashboard: the function `drawForm` of the accepted
     mock (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5). Six tiles,
     the views over time, the average hour, the places (a form that opens in
     more than one place, decision F1 A), the steps of the registration, the
     heat map and the table of UI elements. One tab for each entry of the Form
     registry: a new form needs no code here. A window (a form with an opener,
     rule R9) also gets the sentence of its opener. ADR-126, release 5; the
     drilldown plan of 9 Dec 2026. Tests: HFORM.16–19, HFORM.23–25. -->
<div class="sec">{title}</div>
<div class="tiles">
  <div class="tile">
    <div class="k">{ht('ft_views')}</div>
    <div class="v">{fmt(tiles.views)}</div>
    <div class="s">
      {#if tiles.change}
        <span class={tiles.change.up ? 'up' : 'down'}>{tiles.change.up ? '▲ +' : '▼ −'}{tiles.change.pct} %</span> {ht('against_before')}
      {:else}
        {ht('no_earlier')}
      {/if}
    </div>
  </div>
  <div class="tile"><div class="k">{ht('ft_actions')}</div><div class="v">{tiles.actions === null ? '–' : f1(tiles.actions)}</div><div class="s">{ht('ft_actions_sub')}</div></div>
  <div class="tile"><div class="k">{ht('ft_noaction')}</div><div class="v">{pct(tiles.noaction)}</div><div class="s">{ht('ft_noaction_sub')}</div></div>
  <div class="tile"><div class="k">{ht('ft_phone')}</div><div class="v">{pct(tiles.phone)}</div><div class="s">{ht('ft_phone_sub')}</div></div>
  <div class="tile">
    <div class="k">{ht('ft_req_errors')}</div>
    <div class="v">{tiles.requestErrors === null ? '–' : `${f1(tiles.requestErrors)} %`}</div>
    <div class="s">{tiles.requestErrors === null ? ht('ft_req_errors_none') : ht('ft_req_errors_sub')}</div>
  </div>
  <div class="tile"><div class="k">{ht('ft_render_errors')}</div><div class="v">{fmt(tiles.renderErrors)}</div><div class="s">{ht('ft_render_errors_sub')}</div></div>
</div>

{#if opener}
  <!-- A window of the Form registry (rule R9): how much of the use of its opener form goes into it. -->
  <div class="note opener">{opener.rate === null
    ? ht('opener_none', { form: formName(opener.form) })
    : ht('opener_rate', { form: formName(opener.form), n: f1(opener.rate) })}</div>
{/if}

{#if tiles.views < 30}
  <div class="note few"><p>{ht('few_views', { n: fmt(tiles.views) })}</p></div>
{/if}

<div class="card">
  <h4>{ht('form_chart')}</h4>
  <p class="sub">{ht('form_chart_sub', { unit: unitLabel(filters.group) })}</p>
  <LineChart series={[{ name: formName(form), color: formColor(form), pts: series }]} height={230} right={20} labels label={ht('aria_form_views')} />
</div>
<div class="card gap">
  <h4>{ht('card_hours')}</h4>
  <p class="sub">{ht('card_hours_sub')}</p>
  <ColumnChart cols={hourCols} height={220} label={ht('card_hours')} />
</div>

{#if places.length > 1}
  <div class="sec">{ht('places_title')}</div>
  <div class="scroll">
    <table class="places">
      <thead>
        <tr>
          <th>{ht('th_place')}</th><th class="n">{ht('th_views')}</th><th class="n">{ht('th_share')}</th><th class="n">{ht('th_phone_share')}</th>
          {#if form === 'registration'}<th class="n">{ht('th_reach_payment')}</th>{:else if form === 'entrylist'}<th class="n">{ht('th_filter_uses')}</th>{/if}
        </tr>
      </thead>
      <tbody>
        {#each placeTable as p (p.place)}
          <tr>
            <td>{ht(`place_${p.place}`)}</td>
            <td class="n">{fmt(p.views)}</td>
            <td class="n">{Math.round(p.share)} %</td>
            <td class="n">{pct(p.phone)}</td>
            {#if form === 'registration'}<td class="n">{pct(p.extra)}</td>{:else if form === 'entrylist'}<td class="n">{p.extra === null ? '–' : f1(p.extra)}</td>{/if}
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
  <p class="small">{ht('places_note')}</p>
{/if}

{#if funnel}
  <div class="sec">{ht('steps_title')}</div>
  <div class="funnel">
    {#each funnel.steps as s, i (s.key)}
      {#if i}<div class="arr" class:big={s.loss >= 10}>→<span>−{fmt(s.loss)}</span></div>{/if}
      <div class="stp"><div class="small">{ht(`step_${s.key}`)}</div><div class="num">{fmt(s.per100)}</div></div>
    {/each}
  </div>
  <p class="small">
    {funnel.biggest ? ht('steps_loss', { step: ht(`step_${funnel.biggest.key}`), n: fmt(funnel.biggest.loss) }) : ht('steps_no_loss')}
  </p>
  <div class="scroll">
    <table class="side">
      <thead><tr><th>{ht('th_side')}</th><th class="n">{ht('th_of100')}</th><th>{ht('th_means')}</th></tr></thead>
      <tbody>
        {#each funnel.side as s (s.key)}
          <tr><td>{ht(`side_${s.key}`)}</td><td class="n">{fmt(s.per100)}</td><td>{ht(`side_${s.key}_means`)}</td></tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}

{#if form === 'entrylist'}
  <div class="note"><p><b>{ht('entrylist_note_k')}</b> {ht('entrylist_note')}</p></div>
{/if}

<div class="sec">{ht('heat_title')}</div>
<HeatMap {form} {names} {rows} device={filters.device} onplaces={(found) => (kinds = Object.fromEntries(found.map((p) => [p.name, p.kind])))} />

<div class="sec">{ht('elements_title')}</div>
<ElementTable {form} {rows} {kinds} />

<script lang="ts">
  import LineChart from './LineChart.svelte'
  import ColumnChart from './ColumnChart.svelte'
  import HeatMap from './HeatMap.svelte'
  import ElementTable from './ElementTable.svelte'
  import { ht, fmt, f1 } from '../../lib/health/text'
  import { addDays, buckets, byHour, dayList, deviceLabel, periodText, unitLabel, viewCells, type Filters, type Report } from '../../lib/health/slice'
  import { elementNames, elementRows, formTiles, openerRate, placeRows, registrationFunnel } from '../../lib/health/forms'
  import { formColor, formName } from '../../lib/health/tabs'
  import { FORMS } from '../../lib/telemetry/registry'

  let {
    form,
    report,
    filters,
  }: {
    /** The id of the form in the Form registry. */
    form: string
    /** The counts of the period and of the period before it. */
    report: Report
    filters: Filters
  } = $props()

  const two = (n: number) => (n < 10 ? '0' : '') + n
  const pct = (n: number | null) => (n === null ? '–' : `${Math.round(n)} %`)

  /** The kind of each UI element that the heat map measured. */
  let kinds: Record<string, string> = $state({})

  const days = $derived(dayList(filters.from, filters.to))
  const before = $derived(dayList(addDays(filters.from, -days.length), addDays(filters.from, -1)))
  const places = $derived(FORMS.find((f) => f.id === form)?.places ?? [])
  const names = $derived(elementNames(form))
  const tiles = $derived(formTiles(report, form, days, before, filters))
  const rows = $derived(elementRows(report, form, names, days, before, filters))
  const placeTable = $derived(placeRows(report, form, places, days, filters))
  const funnel = $derived(form === 'registration' ? registrationFunnel(report, days, filters) : null)
  const opener = $derived(openerRate(report, form, days, filters))
  const cells = $derived(viewCells(report.views))
  const series = $derived(buckets(days, filters, (day, hour) => cells.get(form, day, hour, filters.device, filters.place)))
  const hourCols = $derived(
    byHour(cells, [form], days, filters).map((v, h) => ({ label: two(h), y: v, tip: ht('tip_hour', { h: two(h), n: f1(v) }) })),
  )
  const title = $derived(
    filters.device === 'all'
      ? ht('form_title', { form: formName(form), range: periodText(filters.from, filters.to) })
      : ht('form_title_device', { form: formName(form), range: periodText(filters.from, filters.to), device: deviceLabel(filters.device).toLowerCase() }),
  )
</script>

<style>
  .note { border-left: 4px solid var(--h-accent); background: var(--h-surface); padding: 2px 16px; margin: 0 0 14px; border-radius: 0 8px 8px 0; }
  .note.few { border-left-color: var(--h-warn); }
  .note.opener { padding: 10px 16px; }
  .funnel { display: flex; flex-wrap: wrap; align-items: stretch; margin: 6px 0 4px; }
  .stp { border: 1px solid var(--h-line); border-radius: 10px; padding: 8px 12px; min-width: 128px; }
  .stp .num { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .arr { display: flex; flex-direction: column; justify-content: center; align-items: center; padding: 0 8px; font: 700 12px var(--h-mono); color: var(--h-faint); }
  .arr.big { color: var(--h-danger); }
  @media (max-width: 700px) {
    .stp { min-width: 0; flex: 1 1 40%; }
  }
</style>
