<!-- The filter row of the Health dashboard: one row slices each chart and each
     table. The two dates are the boundaries of all data. The tab Database has
     one measure in a day, so it gets the period and the two dates only.
     ADR-126, mock rev 5. Tests: HDASH.21–22. -->
<div class="filters">
  <span>
    <span class="lbl" id="{uid}-period">{ht('filter_period')}</span>
    <span class="seg" data-k="period" role="group" aria-labelledby="{uid}-period">
      {#each PERIODS as value (value)}
        <button class:on={filters.period === value} aria-pressed={filters.period === value} onclick={() => onchange({ period: value })}>{periodLabel(value)}</button>
      {/each}
    </span>
  </span>
  <span>
    <label class="lbl" for="{uid}-from">{ht('filter_from')}</label>
    <input type="date" id="{uid}-from" value={filters.from} max={filters.to} onchange={(e) => setFrom(e.currentTarget.value)} />
    <label class="lbl second" for="{uid}-to">{ht('filter_to')}</label>
    <input type="date" id="{uid}-to" value={filters.to} onchange={(e) => setTo(e.currentTarget.value)} />
  </span>
  {#if tab === 'database'}
    <span class="small">{ht('filter_database_note')}</span>
  {:else}
    <span>
      <span class="lbl" id="{uid}-group">{ht('filter_group')}</span>
      <span class="seg" data-k="group" role="group" aria-labelledby="{uid}-group">
        {#each GROUPS as value (value)}
          <button class:on={filters.group === value} aria-pressed={filters.group === value} onclick={() => onchange({ group: value })}>{groupLabel(value)}</button>
        {/each}
      </span>
    </span>
    <span>
      <label class="lbl" for="{uid}-days">{ht('filter_days')}</label>
      <select id="{uid}-days" value={filters.days} onchange={(e) => onchange({ days: e.currentTarget.value })}>
        {#each DAY_VALUES as value (value)}<option {value}>{daysLabel(value)}</option>{/each}
      </select>
    </span>
    <span>
      <label class="lbl" for="{uid}-hours">{ht('filter_hours')}</label>
      <select id="{uid}-hours" value={filters.hours} onchange={(e) => onchange({ hours: e.currentTarget.value })}>
        {#each HOUR_VALUES as value (value)}<option {value}>{hoursLabel(value)}</option>{/each}
      </select>
    </span>
    <span>
      <span class="lbl" id="{uid}-device">{ht('filter_device')}</span>
      <span class="seg" data-k="device" role="group" aria-labelledby="{uid}-device">
        {#each DEVS as value (value)}
          <button class:on={filters.device === value} aria-pressed={filters.device === value} onclick={() => onchange({ device: value })}>{deviceLabel(value)}</button>
        {/each}
      </span>
    </span>
    {#if places.length > 1}
      <span>
        <span class="lbl" id="{uid}-place">{ht('filter_place')}</span>
        <span class="seg" data-k="place" role="group" aria-labelledby="{uid}-place">
          {#each ['all', ...places] as value (value)}
            <button class:on={filters.place === value} aria-pressed={filters.place === value} onclick={() => onchange({ place: value })}>{value === 'all' ? ht('filter_place_all') : ht(`place_${value}`)}</button>
          {/each}
        </span>
      </span>
    {/if}
  {/if}
</div>

<script lang="ts">
  import {
    PERIODS, GROUPS, DAY_VALUES, HOUR_VALUES, DEVS, periodLabel, groupLabel, daysLabel, hoursLabel, deviceLabel,
    type Filters,
  } from '../../lib/health/slice'
  import { ht } from '../../lib/health/text'

  let {
    filters,
    tab,
    places = [],
    onchange,
  }: {
    filters: Filters
    tab: string
    /** The places of a form tab (decision F1 A). The filter shows with two places or more. */
    places?: string[]
    onchange: (patch: Partial<Filters>) => void
  } = $props()

  const uid = $props.id()

  // A typed date makes a custom period. The two dates stay in sequence.
  function setFrom(value: string) {
    if (!value) return
    onchange({ period: 'custom', from: value, to: value > filters.to ? value : filters.to })
  }

  function setTo(value: string) {
    if (!value) return
    onchange({ period: 'custom', from: value < filters.from ? value : filters.from, to: value })
  }
</script>

<style>
  .filters {
    display: flex; flex-wrap: wrap; gap: 14px 22px; align-items: center; padding: 12px 20px;
    border-bottom: 1px solid var(--h-line); background: #fbfcfd;
  }
  .lbl { font: 700 11.5px var(--h-mono); letter-spacing: 0.05em; text-transform: uppercase; color: var(--h-faint); margin-right: 6px; }
  .lbl.second { margin-left: 8px; }
  .seg { display: inline-flex; border: 1px solid var(--h-line-strong); border-radius: 8px; overflow: hidden; }
  .seg button { all: unset; cursor: pointer; padding: 5px 11px; font-size: 13.5px; white-space: nowrap; border-right: 1px solid var(--h-line); }
  .seg button:last-child { border-right: 0; }
  .seg button.on { background: var(--h-accent); color: #fff; }
  .seg button:focus-visible { outline: 2px solid var(--h-accent); outline-offset: -2px; }
  input[type='date'] { font: 13.5px system-ui, sans-serif; padding: 4px 6px; border: 1px solid var(--h-line-strong); border-radius: 8px; background: #fff; color: var(--h-ink); }
  select { font-size: 13.5px; padding: 5px 8px; border: 1px solid var(--h-line-strong); border-radius: 8px; background: #fff; color: var(--h-ink); }
  .small { font-size: 13px; color: var(--h-muted); }
  @media (max-width: 700px) {
    .filters { padding: 10px 12px; gap: 10px 14px; }
    .seg button { padding: 5px 7px; font-size: 12.5px; }
  }
</style>
