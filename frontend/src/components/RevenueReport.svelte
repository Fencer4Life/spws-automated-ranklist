<!-- FR-176 — the event revenue forecast, as the organiser reads it.
     A light document (plan Q1 = A): the same palette, fonts, block order and
     words as the .ods it offers, so page, sheet and print are one design. The
     numbers come from one pure module (lib/revenueReport.ts) that the file
     reads too. Declared fees, never payments. -->
<svelte:boundary onerror={() => renderError('revenue')}>
<div class="rr-page" {@attach telemetry('revenue')}>
  <article data-tm="report-card" data-tm-kind="area" class="rr-card">
    <div class="rr-bar">
      <LangToggle />
      {#if phase === 'ready' && actual?.hasList}
        <div class="rr-switch" role="group" data-testid="rev-switch">
          <button data-tm="view-forecast" type="button" aria-pressed={view === 'forecast'} onclick={() => (view = 'forecast')}>{t('revA_switch_forecast')}</button>
          <button data-tm="view-actual" type="button" aria-pressed={view === 'actual'} onclick={() => (view = 'actual')}>{t('revA_switch_actual')}</button>
        </div>
      {/if}
      {#if phase === 'ready'}
        <button data-tm="download" type="button" class="rr-download" onclick={download} disabled={downloading}>{t('rev_download')}</button>
      {/if}
    </div>

    {#if phase === 'loading'}
      <p class="rr-message">{t('rev_loading')}</p>
    {:else if phase === 'notfound'}
      <p class="rr-message">{t('reg_event_not_found')}</p>
    {:else if phase === 'inactive'}
      <p class="rr-message" data-testid="rev-inactive">{t('rev_inactive')}</p>
    {:else if model && event && shown}
      <header class="rr-head">
        <h1>{showActual ? t('revA_title') : t('rev_title')}</h1>
        <h2>{event.txt_name}</h2>
        <p class="rr-sub">{[dates, event.txt_location ?? ''].filter(Boolean).join(' · ')}</p>
        <p class="rr-asof" data-testid="rev-as-of">{showActual ? t('revA_as_of', { when: asOf }) : t('rev_as_of', { when: asOf })}</p>
        {#if showActual && actual && !actual.resultsFinal}
          <p class="rr-not-final" data-testid="rev-not-final">{t('revA_not_final')}</p>
        {/if}
      </header>

      <section class="rr-figures">
        <div class="rr-figure">
          <span class="rr-label">{showActual ? t('revA_fig_people') : t('rev_fig_entries')}</span>
          <span class="rr-value" data-testid="rev-fig-entries">{shown.totals.entries}</span>
        </div>
        <div class="rr-figure">
          <span class="rr-label">{t('rev_fig_starts')}</span>
          <span class="rr-value" data-testid="rev-fig-starts">{shown.totals.starts}</span>
        </div>
        <div class="rr-figure">
          <span class="rr-label">{t('rev_fig_revenue', { cur: shown.currency })}</span>
          <span class="rr-value" data-testid="rev-fig-revenue">{money(tierRevenue)}</span>
        </div>
      </section>

      {@render tiersTable(shown)}
      {@render weaponsTable(shown, showActual && !!actual?.hasUnknownGender)}

      <section class="rr-notes">
        <p>{t('rev_note_share')}</p>
        {#if showActual}
          <p>{t('revA_note_amounts')}</p>
          <p>{t('revA_note_o1')}</p>
        {/if}
        {#if !shown.hasFees}
          <p>{t('rev_note_no_fee')}</p>
        {:else}
          {#if shown.fallbackEntries.two > 0}
            <p>{t('rev_note_missing', { n: 2, count: shown.fallbackEntries.two })}</p>
          {/if}
          {#if shown.fallbackEntries.three > 0}
            <p>{t('rev_note_missing', { n: 3, count: shown.fallbackEntries.three })}</p>
          {/if}
        {/if}
      </section>

      <!-- In print the entries start a new page, as the file's second tab does. -->
      {#if showActual && actual}
        {@render actualLists(actual)}
      {:else}
      <section class="rr-new-page">
        <h3>{t('rev_entries_title')}</h3>
        {#if model.entries.length === 0}
          <p class="rr-empty">{t('rev_no_entries')}</p>
        {:else}
          <div class="rr-scroll">
            <table class="rr-table rr-entries" data-testid="rev-entries">
              <colgroup><col style="--mm: 10" /><col style="--mm: 62" /><col style="--mm: 12" /><col style="--mm: 12" /><col style="--mm: 16" /><col style="--mm: 16" /><col style="--mm: 16" /><col style="--mm: 14" /><col style="--mm: 22" /></colgroup>
              <thead>
                <tr>
                  <th class="num">{t('rev_th_no')}</th>
                  <th>{t('rev_th_name')}</th>
                  <th class="mid">{t('rev_th_gender')}</th>
                  <th class="mid">{t('rev_th_cat')}</th>
                  {#each WEAPONS as w (w)}<th class="mid">{t(`rev_w_${w}`)}</th>{/each}
                  <th class="mid">{t('rev_th_weapons')}</th>
                  <th class="num">{t('rev_th_fee')}</th>
                </tr>
              </thead>
              <tbody class="rr-rows">
                {#each model.entries as e, i (e.id)}
                  <tr>
                    <td class="num">{i + 1}</td>
                    <td class="name">{e.name}</td>
                    <td class="mid">{t(`rev_g_${e.gender}`)}</td>
                    <td class="mid">{e.category ?? ''}</td>
                    {#each WEAPONS as w (w)}<td class="mid">{e.weapons.includes(w) ? '✓' : ''}</td>{/each}
                    <td class="mid">{e.weapons.length}</td>
                    <td class="num fit" style={fit(money(e.fee ?? 0), 22)}>{money(e.fee ?? 0)}</td>
                  </tr>
                {/each}
              </tbody>
              <!-- The file's total row. A second tbody, not a tfoot: a browser
                   repeats a tfoot on every printed page. -->
              <tbody class="rr-total">
                <tr>
                  <td></td>
                  <td>{t('rev_total')}</td>
                  <td></td><td></td><td></td><td></td><td></td>
                  <td class="mid">{model.totals.starts}</td>
                  <td class="num fit" style={fit(money(model.totals.revenue), 22)}>{money(model.totals.revenue)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        {/if}
      </section>
      {/if}
      {#if downloadError}
        <p class="rr-error" role="alert">{downloadError}</p>
      {/if}
    {/if}
  </article>
</div>
</svelte:boundary>

{#snippet tiersTable(m: RevenueModel)}
  <section>
    <h3>{t('rev_by_tiers')}</h3>
    <div class="rr-scroll">
      <table class="rr-table rr-narrow" data-testid="rev-tiers">
        <colgroup><col style="--mm: 44" /><col style="--mm: 24" /><col style="--mm: 32" /><col style="--mm: 24" /></colgroup>
        <thead>
          <tr>
            <th>{showActual ? t('revA_th_tier') : t('rev_th_entry')}</th>
            <th class="num">{t('rev_th_people')}</th>
            <th class="num">{t('rev_th_fee')}</th>
            <th class="num">{t('rev_total')}</th>
          </tr>
        </thead>
        <tbody>
          {#each m.tiers as tier (tier.weapons)}
            <tr>
              <td>{t(`rev_tier_${tier.weapons}`)}</td>
              <td class="num">{tier.entries}</td>
              <td class="num fit" style={fit(tier.fee == null ? '' : money(tier.fee), 32)}>{tier.fee == null ? '' : money(tier.fee)}</td>
              <td class="num fit" style={fit(money(tier.total), 24)}>{money(tier.total)}</td>
            </tr>
          {/each}
        </tbody>
        <tfoot>
          <tr>
            <td>{t('rev_total')}</td>
            <td class="num">{m.totals.entries}</td>
            <td></td>
            <td class="num fit" style={fit(money(tierRevenue), 24)}>{money(tierRevenue)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
{/snippet}

{#snippet weaponsTable(m: RevenueModel, withX: boolean)}
  <section>
    <h3>{t('rev_by_weapon')}</h3>
    <div class="rr-scroll">
      <table class="rr-table" data-testid="rev-weapons">
        <colgroup><col style="--mm: 44" /><col style="--mm: 24" /><col style="--mm: 32" /><col style="--mm: 24" /><col style="--mm: 32" />{#if withX}<col style="--mm: 24" /><col style="--mm: 32" />{/if}<col style="--mm: 24" /></colgroup>
        <thead>
          <tr>
            <th>{t('rev_th_weapon')}</th>
            <th class="num">{t('rev_th_f_starts')}</th>
            <th class="num">{t('rev_th_f_revenue')}</th>
            <th class="num">{t('rev_th_m_starts')}</th>
            <th class="num">{t('rev_th_m_revenue')}</th>
            {#if withX}
              <th class="num">{t('revA_th_x_starts')}</th>
              <th class="num">{t('revA_th_x_revenue')}</th>
            {/if}
            <th class="num">{t('rev_total')}</th>
          </tr>
        </thead>
        <tbody>
          {#each m.byWeapon as w (w.weapon)}
            <tr>
              <td>{t(`rev_w_${w.weapon}`)}</td>
              <td class="num">{w.F.starts}</td>
              <td class="num fit" style={fit(money(w.F.revenue), 32)}>{money(w.F.revenue)}</td>
              <td class="num">{w.M.starts}</td>
              <td class="num fit" style={fit(money(w.M.revenue), 32)}>{money(w.M.revenue)}</td>
              {#if withX}
                <td class="num">{w.X.starts}</td>
                <td class="num fit" style={fit(money(w.X.revenue), 32)}>{money(w.X.revenue)}</td>
              {/if}
              <td class="num fit" style={fit(money(w.total), 24)}>{money(w.total)}</td>
            </tr>
          {/each}
        </tbody>
        <tfoot>
          <tr>
            <td>{t('rev_total')}</td>
            <td class="num">{m.totals.F.starts}</td>
            <td class="num fit" style={fit(money(m.totals.F.revenue), 32)}>{money(m.totals.F.revenue)}</td>
            <td class="num">{m.totals.M.starts}</td>
            <td class="num fit" style={fit(money(m.totals.M.revenue), 32)}>{money(m.totals.M.revenue)}</td>
            {#if withX}
              <td class="num">{m.totals.X.starts}</td>
              <td class="num fit" style={fit(money(m.totals.X.revenue), 32)}>{money(m.totals.X.revenue)}</td>
            {/if}
            <td class="num fit" style={fit(money(m.totals.F.revenue + m.totals.M.revenue + m.totals.X.revenue), 24)}>{money(m.totals.F.revenue + m.totals.M.revenue + m.totals.X.revenue)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
{/snippet}

{#snippet weaponNames(ws: WeaponType[])}{ws.map((w) => t(`rev_w_${w}`)).join(', ')}{/snippet}

{#snippet actualLists(a: ActualRevenueModel)}
  <section class="rr-new-page">
    <h3>{t('revA_fencers_title')}</h3>
    {#if a.entries.length === 0}
      <p class="rr-empty">{t('revA_list_empty')}</p>
    {:else}
      <div class="rr-scroll">
        <table class="rr-table rr-entries" data-testid="rev-fencers">
          <colgroup><col style="--mm: 10" /><col style="--mm: 52" /><col style="--mm: 12" /><col style="--mm: 10" /><col style="--mm: 12" /><col style="--mm: 14" /><col style="--mm: 14" /><col style="--mm: 14" /><col style="--mm: 12" /><col style="--mm: 22" /></colgroup>
          <thead>
            <tr>
              <th class="num">{t('rev_th_no')}</th>
              <th>{t('rev_th_name')}</th>
              <th class="mid">{t('revA_th_country')}</th>
              <th class="mid">{t('rev_th_gender')}</th>
              <th class="mid">{t('rev_th_cat')}</th>
              {#each WEAPONS as w (w)}<th class="mid">{t(`rev_w_${w}`)}</th>{/each}
              <th class="mid">{t('rev_th_weapons')}</th>
              <th class="num">{t('rev_th_fee')}</th>
            </tr>
          </thead>
          <tbody class="rr-rows">
            {#each a.entries as e, i (e.id)}
              <tr>
                <td class="num">{i + 1}</td>
                <td class="name">{e.name}</td>
                <td class="mid">{a.countries[e.id - 1] ?? ''}</td>
                <td class="mid">{e.gender ? t(`rev_g_${e.gender}`) : ''}</td>
                <td class="mid">{e.category ?? ''}</td>
                {#each WEAPONS as w (w)}<td class="mid">{e.weapons.includes(w) ? '✓' : ''}</td>{/each}
                <td class="mid">{e.weapons.length}</td>
                <td class="num fit" style={fit(money(e.fee ?? 0), 22)}>{money(e.fee ?? 0)}</td>
              </tr>
            {/each}
          </tbody>
          <tbody class="rr-total">
            <tr>
              <td></td>
              <td>{t('rev_total')}</td>
              <td></td><td></td><td></td><td></td><td></td><td></td>
              <td class="mid">{a.totals.starts}</td>
              <td class="num fit" style={fit(money(a.totals.revenue), 22)}>{money(a.totals.revenue)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  <section data-testid="rev-refunds">
    <h3>{t('revA_list_refunds')}</h3>
    {#if a.refunds.length === 0}
      <p class="rr-empty">{t('revA_list_empty')}</p>
    {:else}
      <div class="rr-scroll">
        <table class="rr-table">
          <thead>
            <tr>
              <th>{t('rev_th_name')}</th>
              <th>{t('revA_th_weapons_no_start')}</th>
              <th class="num">{t('revA_th_declared')}</th>
              <th class="num">{t('revA_th_counted')}</th>
              <th class="num">{t('revA_th_refund')}</th>
            </tr>
          </thead>
          <tbody>
            {#each a.refunds as r, i (i)}
              <tr>
                <td class="name">{r.name}</td>
                <td>{@render weaponNames(r.weapons)}</td>
                <td class="num">{money(r.declared ?? 0)}</td>
                <td class="num">{money(r.counted)}</td>
                <td class="num">{money(r.refund ?? 0)}</td>
              </tr>
            {/each}
          </tbody>
          <tfoot>
            <tr><td>{t('rev_total')}</td><td></td><td></td><td></td><td class="num">{money(a.refundTotal)}</td></tr>
          </tfoot>
        </table>
      </div>
    {/if}
  </section>

  <section data-testid="rev-no-entry">
    <h3>{t('revA_list_no_entry')}</h3>
    {#if a.noEntry.length === 0}
      <p class="rr-empty">{t('revA_list_empty')}</p>
    {:else}
      <div class="rr-scroll">
        <table class="rr-table">
          <thead><tr><th>{t('rev_th_name')}</th><th class="mid">{t('revA_th_country')}</th><th>{t('rev_th_weapon')}</th></tr></thead>
          <tbody>
            {#each a.noEntry as r, i (i)}
              <tr><td class="name">{r.name}</td><td class="mid">{r.country ?? ''}</td><td>{@render weaponNames(r.weapons)}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  <section data-testid="rev-excluded">
    <h3>{t('revA_list_excluded')}</h3>
    {#if a.excluded.length === 0}
      <p class="rr-empty">{t('revA_list_empty')}</p>
    {:else}
      <div class="rr-scroll">
        <table class="rr-table">
          <thead><tr><th>{t('rev_th_name')}</th><th class="mid">{t('revA_th_country')}</th><th>{t('rev_th_weapon')}</th></tr></thead>
          <tbody>
            {#each a.excluded as r, i (i)}
              <tr><td class="name">{r.name}</td><td class="mid">{r.country ?? ''}</td><td>{t(`rev_w_${r.weapon}`)}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  <section data-testid="rev-scratched">
    <h3>{t('revA_list_scratched')}</h3>
    {#if a.scratched.length === 0}
      <p class="rr-empty">{t('revA_list_empty')}</p>
    {:else}
      <div class="rr-scroll">
        <table class="rr-table">
          <thead><tr><th>{t('rev_th_name')}</th><th class="mid">{t('revA_th_country')}</th><th>{t('rev_th_weapon')}</th><th class="mid">{t('revA_th_took_part')}</th></tr></thead>
          <tbody>
            {#each a.scratched as r, i (i)}
              <tr><td class="name">{r.name}</td><td class="mid">{r.country ?? ''}</td><td>{t(`rev_w_${r.weapon}`)}</td><td class="mid">{r.tookPart ? t('revA_yes') : t('revA_no')}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>
{/snippet}

<script lang="ts">
  import { telemetry, renderError } from '../lib/telemetry/attach'
  import LangToggle from './LangToggle.svelte'
  import { fetchActualRevenueReport, fetchEventForRegistration, fetchRevenueReport } from '../lib/api'
  import {
    buildActualRevenueModel,
    buildRevenueModel,
    formatMoney,
    WEAPONS,
    type ActualRevenueModel,
    type RevenueModel,
  } from '../lib/revenueReport'
  import { buildRevenueOds, odsFileName } from '../lib/revenueReportOds'
  import { getLocale, t } from '../lib/locale.svelte'
  import type { RegistrationEventInfo, WeaponType } from '../lib/types'

  let { eventCode, token }: { eventCode: string; token: string } = $props()

  let phase = $state<'loading' | 'notfound' | 'inactive' | 'ready'>('loading')
  let event = $state<RegistrationEventInfo | null>(null)
  let model = $state<RevenueModel | null>(null)
  // FR-197: the actual report, when the event has a participation list.
  let actual = $state<ActualRevenueModel | null>(null)
  let view = $state<'forecast' | 'actual'>('forecast')
  const showActual = $derived(view === 'actual' && !!actual?.hasList)
  const shown = $derived<RevenueModel | null>(showActual ? actual : model)
  let downloading = $state(false)
  let downloadError = $state('')

  const lang = $derived<'pl' | 'en'>(getLocale() === 'en' ? 'en' : 'pl')
  const locale = $derived(lang === 'en' ? 'en-GB' : 'pl-PL')
  const tierRevenue = $derived(shown ? shown.tiers.reduce((s, tier) => s + tier.total, 0) : 0)

  // Event dates are calendar dates: read and shown in UTC so no zone shifts them.
  const dates = $derived.by(() => {
    if (!event?.dt_start) return ''
    const f = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
    const start = new Date(`${event.dt_start}T00:00:00Z`)
    const end = new Date(`${event.dt_end ?? event.dt_start}T00:00:00Z`)
    return end > start ? f.formatRange(start, end) : f.format(start)
  })

  // The minute of the report, as Warsaw sees it.
  const asOf = $derived.by(() => {
    if (!shown) return ''
    const at = new Date(shown.generatedAt)
    const day = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Warsaw' }).format(at)
    const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Europe/Warsaw' }).format(at)
    return `${day}, ${time}`
  })

  // Print shrinks a money text to fit its column, as the file's cells do (I42):
  // the cell carries its column's width in mm and its text's length.
  function fit(text: string, mm: number): string {
    return `--mm: ${mm}; --chars: ${text.length}`
  }

  function money(value: number): string {
    if (!shown?.hasFees) return '—'
    return `${formatMoney(value, lang)} ${shown.currency}`
  }

  $effect(() => {
    const code = eventCode
    const key = token
    let cancelled = false
    phase = 'loading'
    fetchEventForRegistration(code).then(async (ev) => {
      if (cancelled) return
      if (!ev) {
        phase = 'notfound'
        return
      }
      event = ev
      if (!key) {
        phase = 'inactive'
        return
      }
      const [raw, rawActual] = await Promise.all([
        fetchRevenueReport(ev.id_event, key),
        fetchActualRevenueReport(ev.id_event, key),
      ])
      if (cancelled) return
      if (!raw) {
        phase = 'inactive'
        return
      }
      model = buildRevenueModel(raw)
      actual = rawActual ? buildActualRevenueModel(rawActual) : null
      // A page with a list opens on the actual report (plan release 3).
      view = actual?.hasList ? 'actual' : 'forecast'
      phase = 'ready'
    })
    return () => {
      cancelled = true
    }
  })

  // Print. A rule inside this element cannot set the paper or the page footer
  // (the element lives in a shadow tree), so while the report shows, the
  // document itself carries them: A4 with the file's 15 mm margins and the
  // file's footer (event · title and „stan na …” · page X of Y). Chrome and
  // Edge print the footer; a browser that does not know page-margin boxes
  // ignores them and prints the rest.
  const cssText = (s: string) => `"${s.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/[\n\r\f]/g, ' ')}"`
  $effect(() => {
    if (phase !== 'ready' || !event || !model) return
    const foot = 'font: 8pt Arial, sans-serif; color: #6b7482;'
    const style = document.createElement('style')
    style.setAttribute('data-spws-revenue-print', '')
    style.textContent =
      `@page { size: A4 portrait; margin: 15mm;\n` +
      `  @bottom-left { content: ${cssText(event.txt_name)}; ${foot} }\n` +
      `  @bottom-center { content: ${cssText(`${showActual ? t('revA_title') : t('rev_title')} · ${t('rev_stan_na', { when: asOf })}`)}; ${foot} }\n` +
      `  @bottom-right { content: ${cssText(`${t('rev_page')} `)} counter(page) ${cssText(` ${t('rev_page_of')} `)} counter(pages); ${foot} }\n` +
      `}\n` +
      `@media print { html, body { background: #fff !important; margin: 0 !important; padding: 0 !important; } }\n`
    document.head.appendChild(style)
    return () => style.remove()
  })

  // The file is of the minute it is downloaded: the report is read again, the
  // page shows that reading, and the file is built from the same model.
  async function download() {
    if (!event) return
    downloading = true
    downloadError = ''
    try {
      const [raw, rawActual] = await Promise.all([
        fetchRevenueReport(event.id_event, token),
        fetchActualRevenueReport(event.id_event, token),
      ])
      if (!raw) {
        phase = 'inactive'
        return
      }
      model = buildRevenueModel(raw)
      actual = rawActual ? buildActualRevenueModel(rawActual) : null
      if (!actual?.hasList) view = 'forecast'
      // FR-197: the file has the actual tabs when the event has a list.
      const bytes = buildRevenueOds(
        model,
        { eventName: event.txt_name, eventCode: event.txt_code, dates, place: event.txt_location ?? '', asOf },
        lang,
        actual,
      )
      const blob = new Blob([bytes as BlobPart], { type: 'application/vnd.oasis.opendocument.spreadsheet' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = odsFileName(event.txt_code, model.generatedAt, lang)
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (e) {
      downloadError = e instanceof Error ? e.message : String(e)
    } finally {
      downloading = false
    }
  }
</script>

<style>
  .rr-page {
    --rr-accent: #12467e;
    --rr-soft: #dbe7f5;
    --rr-total: #dce2ec;
    --rr-stripe: #f3f6fa;
    --rr-hair: #c9d1dc;
    --rr-ink: #0f1319;
    --rr-secondary: #414b59;
    --rr-notes: #6b7482;
    background: #eef1f5;
    min-height: 100vh;
    padding: 24px 16px;
    box-sizing: border-box;
    color: var(--rr-ink);
    font-family: Arial, 'Liberation Sans', sans-serif;
    font-size: 14px;
    line-height: 1.4;
  }
  .rr-card {
    max-width: 900px;
    margin: 0 auto;
    background: #fff;
    border-radius: 6px;
    box-shadow: 0 1px 4px rgba(15, 19, 25, 0.12);
    padding: 24px 28px 32px;
    box-sizing: border-box;
    min-width: 0;
  }
  .rr-bar {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .rr-download {
    background: var(--rr-accent);
    color: #fff;
    border: 0;
    border-radius: 4px;
    padding: 8px 14px;
    font: inherit;
    font-weight: 700;
    cursor: pointer;
  }
  .rr-download:disabled {
    opacity: 0.6;
    cursor: progress;
  }
  .rr-switch {
    display: inline-flex;
    border: 1px solid var(--rr-accent);
    border-radius: 4px;
    overflow: hidden;
    margin-right: auto;
  }
  .rr-switch button {
    background: #fff;
    color: var(--rr-accent);
    border: 0;
    padding: 7px 12px;
    font: inherit;
    font-weight: 700;
    cursor: pointer;
  }
  .rr-switch button[aria-pressed='true'] {
    background: var(--rr-accent);
    color: #fff;
  }
  .rr-not-final {
    display: inline-block;
    margin: 8px 0 0;
    padding: 3px 8px;
    border-radius: 4px;
    background: #f4e6c8;
    color: #7a4d02;
    font-weight: 700;
    font-size: 13px;
  }
  .rr-message {
    text-align: center;
    color: var(--rr-secondary);
    margin: 48px 0;
  }
  .rr-head h1 {
    font-family: Georgia, 'Liberation Serif', serif;
    color: var(--rr-accent);
    font-size: 30px;
    margin: 8px 0 4px;
  }
  .rr-head h2 {
    font-size: 19px;
    margin: 0 0 4px;
  }
  .rr-sub {
    color: var(--rr-secondary);
    margin: 0 0 4px;
  }
  .rr-asof {
    color: var(--rr-notes);
    font-style: italic;
    font-size: 13px;
    margin: 0;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--rr-hair);
  }
  .rr-figures {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    background: var(--rr-soft);
    border: 1px solid var(--rr-hair);
    margin: 18px 0 10px;
  }
  .rr-figure {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 10px 6px 12px;
    min-width: 0;
  }
  .rr-label {
    color: var(--rr-secondary);
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    text-align: center;
  }
  .rr-value {
    font-size: 24px;
    font-weight: 700;
    margin-top: 4px;
    white-space: nowrap;
  }
  h3 {
    color: var(--rr-accent);
    font-size: 16px;
    margin: 22px 0 6px;
    padding-bottom: 3px;
    border-bottom: 2px solid var(--rr-accent);
  }
  .rr-scroll {
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }
  .rr-table {
    border-collapse: collapse;
    width: 100%;
    font-variant-numeric: tabular-nums;
  }
  .rr-narrow {
    width: auto;
    min-width: 60%;
  }
  .rr-table th {
    background: var(--rr-accent);
    color: #fff;
    font-weight: 700;
    text-align: left;
    padding: 6px 8px;
    vertical-align: bottom;
  }
  .rr-table td {
    padding: 5px 8px;
    border-bottom: 1px solid var(--rr-hair);
    white-space: nowrap;
  }
  .rr-table tfoot td {
    background: var(--rr-total);
    font-weight: 700;
    border-top: 2px solid var(--rr-accent);
    border-bottom: 0;
  }
  .rr-entries tbody.rr-rows tr:nth-child(even) td {
    background: var(--rr-stripe);
  }
  .rr-table tbody.rr-total td {
    background: var(--rr-total);
    font-weight: 700;
    border-top: 2px solid var(--rr-accent);
    border-bottom: 0;
  }
  .rr-table .num {
    text-align: right;
  }
  .rr-table .mid {
    text-align: center;
  }
  .rr-notes p {
    color: var(--rr-notes);
    font-size: 12px;
    margin: 6px 0 0;
  }
  .rr-empty {
    color: var(--rr-secondary);
  }
  .rr-error {
    color: #a3261b;
    margin-top: 12px;
  }
  @media (max-width: 600px) {
    .rr-card {
      padding: 16px;
    }
    /* A phone's third of the card holds „3 100,00 PLN” only at a smaller size,
       and the currency may go to a second line (I40). */
    .rr-value {
      font-size: 17px;
      white-space: normal;
      text-align: center;
      overflow-wrap: anywhere;
    }
  }
  /* Print: basically what the .ods prints. The paper (A4, 15 mm) and the footer
     are set for the document by the script above; here the summary keeps page 1,
     the entries start a new page with their header on every page, the columns
     take the file's millimetres (180 mm in all), and the fills are printed. */
  @media print {
    .rr-page {
      background: #fff;
      padding: 0;
      min-height: 0;
      font-size: 10pt;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }
    .rr-card {
      box-shadow: none;
      border-radius: 0;
      max-width: none;
      width: 180mm;
      margin: 0;
      padding: 0;
    }
    .rr-bar {
      display: none;
    }
    .rr-not-final {
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }
    .rr-head h1 {
      font-size: 20pt;
      margin-top: 0;
    }
    .rr-head h2 {
      font-size: 13pt;
    }
    .rr-asof {
      font-size: 9pt;
    }
    .rr-value {
      font-size: 16pt;
    }
    .rr-label {
      font-size: 8pt;
    }
    h3 {
      font-size: 11pt;
      break-after: avoid;
    }
    .rr-new-page {
      break-before: page;
    }
    .rr-new-page h3 {
      margin-top: 0;
    }
    .rr-scroll {
      overflow: visible;
    }
    .rr-table {
      table-layout: fixed;
      width: 180mm;
    }
    .rr-narrow {
      width: 124mm;
      min-width: 0;
    }
    .rr-table col {
      width: calc(var(--mm) * 1mm);
    }
    .rr-table thead {
      display: table-header-group;
    }
    .rr-table tr {
      break-inside: avoid;
    }
    /* The file's row heights: 6 mm a row, 7 mm a header (more when its
       words wrap), so a list breaks into pages as the file does. */
    .rr-table th,
    .rr-table td {
      padding: 0 1.5mm;
      line-height: 1.2;
      overflow: hidden;
      text-overflow: clip;
    }
    .rr-table td {
      height: 6mm;
    }
    .rr-table th {
      height: 7mm;
      padding-top: 0.8mm;
      padding-bottom: 0.8mm;
    }
    .rr-table th {
      white-space: normal;
    }
    .rr-notes p {
      font-size: 8pt;
    }
    /* An Arial money text averages about 0.53 em a character (0.58 bold): the
       text keeps 10 pt while it fits the column less its padding, and shrinks
       only below that (I42), so „150,00 EUR” stays as large as in the file. */
    .rr-table td.fit {
      font-size: min(10pt, calc((var(--mm) * 1mm - 3mm) / (var(--chars) * 0.53)));
    }
    .rr-table tfoot td.fit,
    .rr-table tbody.rr-total td.fit {
      font-size: min(10pt, calc((var(--mm) * 1mm - 3mm) / (var(--chars) * 0.58)));
    }
    /* Fill whole rows, not cells, so no hairline gap shows between cells. */
    .rr-table thead tr {
      background: var(--rr-accent);
    }
    .rr-table tfoot tr,
    .rr-table tbody.rr-total tr {
      background: var(--rr-total);
    }
  }
</style>
