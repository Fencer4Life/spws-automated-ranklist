<!-- The table of UI elements of a form tab, and the text that says how to read
     each column: the table of the function `drawForm` of the accepted mock
     (doc/plans/telemetry-dashboard-mock-2026-12-08.html, rev 5).
     ADR-126, release 5. Test: HFORM.20, HFORM.23. -->
<p class="small">{ht('elements_hours')}</p>
<div class="scroll">
  <table class="elements">
    <thead>
      <tr>
        <th>{ht('th_element')}</th><th>{ht('th_kind')}</th><th class="n">{ht('th_uses')}</th><th class="n">{ht('th_per100')}</th>
        <th class="n">{ht('th_phone')}</th><th class="n">{ht('th_desktop')}</th><th class="n">{ht('th_change')}</th>
        <th class="n">{ht('th_rage')}</th><th class="n">{ht('th_dead')}</th><th class="n">{ht('th_invalid')}</th><th>{ht('th_look')}</th>
      </tr>
    </thead>
    <tbody>
      {#each rows as r (r.name)}
        <tr>
          <td><code>{r.name}</code></td>
          <td>{ht(`kind_${elementKind(r.name, form, kinds[r.name])}`)}</td>
          <td class="n">{fmt(r.uses)}</td>
          <td class="n"><b>{f1(r.per100)}</b></td>
          <td class="n">{f1(r.ph100)}</td>
          <td class="n">{f1(r.de100)}</td>
          <td class="n">{#if r.change === null}–{:else}<span class={r.change >= 0 ? 'up' : 'down'}>{r.change >= 0 ? '+' : '−'}{fmt(Math.abs(r.change))} %</span>{/if}</td>
          <td class="n">{fmt(r.rage)}</td>
          <td class="n">{fmt(r.dead)}</td>
          <td class="n">{fmt(r.invalid)}</td>
          <td>{#if r.flag}<span class="flag {r.flag}">{flagText(r.flag)}</span>{:else}–{/if}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<div class="how">
  <h4>{ht('how_title')}</h4>
  <div class="scroll">
    <table>
      <thead><tr><th>{ht('th_column')}</th><th>{ht('th_counts')}</th><th>{ht('th_read')}</th><th>{ht('th_not')}</th></tr></thead>
      <tbody>
        <tr><td>{ht('th_uses')}</td><td>{ht('how_uses_1')}</td><td>{ht('how_uses_2')}</td><td>{ht('how_uses_3')}</td></tr>
        <tr><td>{ht('how_kind_0')}</td><td>{ht('how_kind_1')}</td><td>{ht('how_kind_2')}</td><td>{ht('how_kind_3')}</td></tr>
        <tr><td>{ht('th_per100')}</td><td>{ht('how_per100_1')}</td><td>{ht('how_per100_2')}</td><td>{ht('how_per100_3')}</td></tr>
        <tr><td>{ht('how_devices_0')}</td><td>{ht('how_devices_1')}</td><td>{ht('how_devices_2')}</td><td>{ht('how_devices_3')}</td></tr>
        <tr><td>{ht('th_change')}</td><td>{ht('how_change_1')}</td><td>{ht('how_change_2')}</td><td>{ht('how_change_3')}</td></tr>
        <tr><td>{ht('th_rage')}</td><td>{ht('how_rage_1')}</td><td>{ht('how_rage_2')}</td><td>{ht('how_rage_3')}</td></tr>
        <tr><td>{ht('th_dead')}</td><td>{ht('how_dead_1')}</td><td>{ht('how_dead_2')}</td><td>{ht('how_dead_3')}</td></tr>
        <tr><td>{ht('th_invalid')}</td><td>{ht('how_invalid_1')}</td><td>{ht('how_invalid_2')}</td><td>{ht('how_invalid_3')}</td></tr>
        <tr>
          <td>{ht('th_look')}</td>
          <td>{ht('how_look_1')}</td>
          <td class="rules">
            <span><span class="flag conf">{flagText('conf')}</span> {ht('how_look_conf')}</span>
            <span><span class="flag never">{flagText('never')}</span> {ht('how_look_never')}</span>
            <span><span class="flag gap">{flagText('gap')}</span> {ht('how_look_gap')}</span>
            <span><span class="flag core">{flagText('core')}</span> {ht('how_look_core')}</span>
          </td>
          <td>{ht('how_look_3')}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <p class="small"><b>{ht('how_start_k')}</b> {ht('how_start')}</p>
</div>

<script lang="ts">
  import { ht, fmt, f1 } from '../../lib/health/text'
  import { elementKind, type ElementRow } from '../../lib/health/forms'
  import { flagText } from '../../lib/health/flags'

  let {
    form,
    rows,
    kinds = {},
  }: {
    form: string
    /** The rows of elementRows, from the most used down. */
    rows: ElementRow[]
    /** The kind that the heat map measured for each name. */
    kinds?: Record<string, string>
  } = $props()
</script>

<style>
  .elements td { white-space: nowrap; }
  .flag { display: inline-block; font: 700 11px var(--h-mono); padding: 2px 7px; border-radius: 999px; border: 1px solid var(--h-line-strong); white-space: nowrap; }
  .flag.never { border-color: var(--h-danger); color: var(--h-danger); }
  .flag.conf { border-color: #c9520f; color: #8f3806; background: #fdeee4; }
  .flag.gap { border-color: var(--h-warn); color: var(--h-warn); }
  .flag.core { border-color: var(--h-accent); color: var(--h-accent); background: var(--h-accent-soft); }
  .how { background: #fbfcfd; border: 1px solid var(--h-line); border-radius: 10px; padding: 6px 16px 10px; margin-top: 14px; font-size: 14px; }
  .how h4 { margin: 10px 0 4px; font-size: 14.5px; }
  .how td, .how th { font-size: 13.5px; }
  .rules span { display: block; margin: 2px 0; }
  @media (max-width: 700px) {
    .how td { min-width: 170px; }
    .how td:first-child { min-width: 80px; }
  }
</style>
