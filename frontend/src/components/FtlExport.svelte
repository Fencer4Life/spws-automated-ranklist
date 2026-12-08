<svelte:boundary onerror={() => renderError('ftl')}>
<div class="ftl" {@attach telemetry('ftl')}>
  <header class="ftl-top">
    <!-- The SPWS mark, linked home. REQUIRED, not decorative: the WordPress
         page hides the theme's header, navigation and footer (ADR-090 §7), so
         this is the only route back to weteraniszermierki.pl from the download
         page. Same classes, href and label key as the calendar embed's own
         mark (App.svelte), so one CSS vocabulary covers both surfaces. -->
    <div class="ftl-top-row">
      <a data-tm="home-link"
        class="embed-home"
        href="https://weteraniszermierki.pl"
        aria-label={t('embed_home_label')}
        title={t('embed_home_label')}
      >
        <img src={assetUrl('SPWS-logo.png')} alt="SPWS" class="embed-logo" />
      </a>
      <div class="ftl-top-actions">
        <div class="ftl-lang">
          <button data-tm="lang-toggle"
            type="button"
            class:on={getLocale() === 'pl'}
            data-field="ftl-lang-pl"
            aria-label={t('ftl_lang_pl')}
            title={t('ftl_lang_pl')}
            onclick={() => setLocale('pl')}>🇵🇱</button
          >
          <button data-tm="lang-toggle"
            type="button"
            class:on={getLocale() === 'en'}
            data-field="ftl-lang-en"
            aria-label={t('ftl_lang_en')}
            title={t('ftl_lang_en')}
            onclick={() => setLocale('en')}>🇬🇧</button
          >
        </div>
        <!-- A way out. The corner × is what people reach for, and its absence
             reads as a missing control rather than a considered omission — the
             same reasoning RegistrationForm records for its own ×. There is no
             parent to dismiss to on this surface, so it leaves for the
             association's site: an <a>, because it navigates. -->
        <a data-tm="close"
          class="ftl-close"
          data-field="ftl-close"
          href="https://weteraniszermierki.pl"
          aria-label={t('ftl_close')}
          title={t('ftl_close')}>&times;</a
        >
      </div>
    </div>
    <!-- Beneath the row, not in it: this title is roughly three times the width
         of the calendar's, and will not share a 375px line with the mark and
         the controls without being clipped. -->
    <h2>{t('ftl_title')}</h2>
  </header>

  {#if events.length > 1}
    <p class="ftl-picklead">{t('ftl_pick')}</p>
    <div class="ftl-cards">
      {#each events as ev (ev.id_event)}
        <button data-tm="event-select"
          type="button"
          class="ftl-card"
          class:on={ev.id_event === selectedId}
          data-field="ftl-event-card"
          onclick={() => onselect?.(ev.id_event)}
        >
          <span class="cd">{ev.txt_code}</span>
          <span class="cn">{ev.txt_name}</span>
          <span class="cm"
            >{ev.txt_location} · {formatDate(ev.dt_start)} · {t('ftl_pick_meta', {
              n: ev.int_registrations,
            })}</span
          >
        </button>
      {/each}
    </div>
  {/if}

  {#if selected}
    <p class="ftl-event" data-field="ftl-event-line">
      {selected.txt_name}
      <span class="loc">{(selected.txt_location ?? '').toUpperCase()}</span>
      <span class="code">{selected.txt_code}</span>
    </p>
  {/if}

  {#if notFound}
    <p class="ftl-empty">{t('ftl_event_not_found')}</p>
  {:else if loading}
    <p class="ftl-empty">{t('ftl_loading')}</p>
  {:else if events.length === 0}
    <!-- No events at all. This is also what a missing or revoked token looks
         like, because the refusal happens in Postgres and returns no rows — so
         the line has to be true in both cases and give nothing away in either.
         "Nobody has entered yet" would be an active falsehood for a stale link. -->
    <p class="ftl-empty" data-field="ftl-no-events">{t('ftl_no_events')}</p>
  {:else if files.length === 0}
    <p class="ftl-empty">{t('ftl_empty')}</p>
  {:else}
    <p class="ftl-intro">{t('ftl_intro')}</p>

    <div class="ftl-actions">
      <button data-tm="download-all"
        type="button"
        class="ftl-all"
        data-field="ftl-download-all"
        disabled={busy}
        onclick={downloadAll}
      >
        {busy ? t('ftl_preparing') : t('ftl_download_all')}
      </button>
      <span class="ftl-meta">
        {t('ftl_file_count', { count: files.length })}
        {#if takenAt}· {t('ftl_archive_taken_at')}: {takenAt}{/if}
      </span>
    </div>
    <!-- FR-174: an event EVF organises is seeded by the EVF ranking; the page
         says so and when it was read. Any other event shows nothing here. -->
    {#if seedRanking === 'EVF'}
      <p class="ftl-seed-source" data-field="ftl-seed-source">
        {seedReadDate ? t('ftl_seed_source_evf', { date: seedReadDate }) : t('ftl_seed_source_evf_none')}
      </p>
      <!-- FR-177: what an EVF event needs, the same words as in the ZIP's two
           text files (lib/exportArchive.ts, evfBlock). -->
      <section class="ftl-evf" data-field="ftl-evf-block">
        <h3>{evf.heading}</h3>
        {#each evf.paragraphs as paragraph, i (i)}
          <p>{paragraph}</p>
        {/each}
      </section>
    {/if}

    {#each groups as group (group.weapon)}
      <div class="ftl-acc" class:open={open[group.weapon]} data-field="ftl-weapon-group">
        <button data-tm="weapon-open"
          type="button"
          class="ftl-acc-head"
          data-field="ftl-weapon-head"
          aria-expanded={open[group.weapon] ? 'true' : 'false'}
          onclick={() => (open[group.weapon] = !open[group.weapon])}
        >
          <span class="chev" aria-hidden="true">▶</span>
          <span class="w">{t(`ftl_w_${group.weapon}`)}</span>
          <span class="sum">{group.summary}</span>
          <span class="nf">{t('ftl_file_count', { count: group.files.length })}</span>
        </button>
        {#if open[group.weapon]}
          <div class="ftl-acc-body">
            <div class="ftl-table-wrap">
              <table class="ftl-table">
                <thead>
                  <tr>
                    <th>{t('ftl_col_file')}</th>
                    <th>{t('ftl_col_contents')}</th>
                    <th class="ftl-num">{t('ftl_col_fencers')}</th>
                    <th>{t('ftl_col_purpose')}</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {#each group.files as file (file.filename)}
                    <tr>
                      <td class="ftl-file">
                        <code data-field="ftl-filename">{file.filename}</code>
                        <span class="ftl-intitle" data-field="ftl-title">{file.title}</span>
                      </td>
                      <td data-field="ftl-kind">{kindLabel(file.kind)}</td>
                      <td class="ftl-num" data-field="ftl-count">{file.count}</td>
                      <td
                        data-field="ftl-purpose"
                        class:warn={file.importAs === 'PICKLIST'}
                      >
                        {purposeLabel(file.importAs)}
                      </td>
                      <td>
                        <button data-tm="download-one"
                          type="button"
                          class="ftl-one"
                          data-field="ftl-download-one"
                          disabled={busy}
                          onclick={() => downloadOne(file.filename)}
                        >
                          {t('ftl_download_one')}
                        </button>
                      </td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </div>
        {/if}
      </div>
    {/each}

    <section class="ftl-howto">
      <h3>{t('ftl_howto_title')}</h3>
      <p class="ftl-lead">{t('ftl_howto_lead')}</p>
      <ol class="ftl-steps">
        {#each STEP_NUMBERS as n (n)}
          <li data-field="ftl-step">
            <h4>{t(`ftl_step${n}_h`)}</h4>
            <p>{n === 2 && !withPoolsMixed ? t('ftl_step2_b_nomix') : t(`ftl_step${n}_b`)}</p>
            {#if n === 8}
              <p class="ftl-contact">{contact || t('ftl_contact_fallback')}</p>
            {/if}
          </li>
        {/each}
      </ol>
    </section>
  {/if}
</div>
</svelte:boundary>

<script lang="ts">
  import { telemetry, renderError } from '../lib/telemetry/attach'
  // The organizer-facing half of the FTL export. It holds no data access of its
  // own: the custom element fetches and this renders, which keeps it testable
  // against a fixed entry list and keeps the generation logic in
  // lib/ftlSeedExport.ts where the Python twin can be compared to it line for
  // line.
  //
  // Design of record: doc/plans/ftl-export-page-2026-09-12.html.
  import { t, getLocale, pluralKey, setLocale } from '../lib/locale.svelte'
  import { assetUrl } from '../lib/assetBase'
  import { downloadBytes, downloadText } from '../lib/download'
  import { buildZip } from '../lib/zip'
  import { buildArchiveEntries, evfBlock, formatReadDate } from '../lib/exportArchive'
  import {
    buildEventSeedFiles,
    eventHasPoolsMixed,
    WEAPON_ORDER,
    type ExportEntryRow,
    type RosterRow,
    type SeedFile,
  } from '../lib/ftlSeedExport'
  import type { FtlExportEvent } from '../lib/types'

  const STEP_NUMBERS = [1, 2, 3, 4, 5, 6, 7, 8]

  let {
    events = [],
    selectedId = null,
    entries = [],
    rosters = {},
    loading = false,
    notFound = false,
    takenAt = '',
    contact = '',
    onselect,
    onrefresh,
  }: {
    events?: FtlExportEvent[]
    selectedId?: number | null
    entries?: ExportEntryRow[]
    rosters?: Record<string, RosterRow[]>
    loading?: boolean
    notFound?: boolean
    takenAt?: string
    contact?: string
    onselect?: (id: number) => void
    onrefresh?: () => Promise<{ entries: ExportEntryRow[]; rosters: Record<string, RosterRow[]> }>
  } = $props()

  let open = $state<Record<string, boolean>>({})
  let busy = $state(false)

  const selected = $derived(events.find((e) => e.id_event === selectedId) ?? null)
  const eventCode = $derived(selected?.txt_code ?? '')
  // FR-181: only a PPW or MPW event has a POOLS-MIXED file, so only its summary
  // line and its step 2 name one.
  const withPoolsMixed = $derived(eventHasPoolsMixed(eventCode))

  // FR-177: the root's Championnat of an EVF event's files is the event's name.
  // The rows say whether EVF organises the event (FR-174, txt_ranking). An event
  // of ours, or an EVF event with no name, gets '' and the builder writes SPWS.
  function championnatFor(rows: ExportEntryRow[]): string {
    const name = selected?.txt_name ?? ''
    return rows[0]?.txt_ranking === 'EVF' && name.trim() !== '' ? name : ''
  }

  // Derived for RENDERING only. The download paths rebuild from a fresh read —
  // see downloadAll. DateFichierXML stays empty, matching the Python exporter
  // and the validated reference files: stamping the generation moment would make
  // two downloads of an unchanged entry list differ, and the organizer's first
  // question on the morning of the event is "is this the same file I already
  // imported?".
  const files = $derived<SeedFile[]>(
    entries.length > 0 && eventCode
      ? buildEventSeedFiles(entries, eventCode, '', rosters, championnatFor(entries))
      : [],
  )

  // One collapsed section per weapon. Twenty-eight flat rows put the instruction
  // below the fold, and the instruction is the part nobody has read yet.
  const groups = $derived(
    WEAPON_ORDER.map((weapon) => {
      const own = files.filter((f) => f.weapon === weapon)
      const de = own.filter((f) => f.kind === 'DE').length
      const roster = own.find((f) => f.kind === 'ROSTER')
      const counts = { de, r: roster ? roster.count : 0 }
      return {
        weapon,
        files: own,
        // I187: the count of DE tables takes the plural of the language.
        summary: withPoolsMixed
          ? t(`ftl_sum_line_${pluralKey(de)}`, counts)
          : t(`ftl_sum_line_nomix_${pluralKey(de)}`, counts),
      }
    }).filter((g) => g.files.length > 0),
  )

  // FR-174: every row of one event names the same ranking and read time.
  const seedRanking = $derived(entries[0]?.txt_ranking ?? null)
  const seedReadDate = $derived(formatReadDate(entries[0]?.ts_ranking_read, getLocale()))
  // FR-177: the block below that line, for an EVF event only.
  const evf = $derived(evfBlock(getLocale(), entries[0]?.ts_ranking_read))

  function formatDate(iso: string | null): string {
    if (!iso) return ''
    const [y, m, d] = iso.split('-')
    return `${d}.${m}.${y}`
  }

  function kindLabel(kind: string): string {
    if (kind === 'MIXALL') return t('ftl_kind_mixall')
    if (kind === 'ROSTER') return t('ftl_kind_roster')
    return t('ftl_kind_de')
  }

  function purposeLabel(importAs: string): string {
    return importAs === 'PICKLIST' ? t('ftl_import_picklist') : t('ftl_import_competition')
  }

  /**
   * Re-read the entry list, then build. This is the difference between a file
   * that is current and a file that merely looks current: a page opened at 08:00
   * and used at 10:00 would otherwise hand over the 08:00 list with nothing on
   * screen to say so. One call, ~30 ms for a full event. The rows come back too:
   * the ZIP's text files name the ranking and the read date of the same read.
   */
  async function freshRead(): Promise<{ files: SeedFile[]; rows: ExportEntryRow[] }> {
    if (!onrefresh) return { files, rows: entries }
    const latest = await onrefresh()
    return {
      files: buildEventSeedFiles(
        latest.entries,
        eventCode,
        '',
        latest.rosters,
        championnatFor(latest.entries),
      ),
      rows: latest.entries,
    }
  }

  async function withBusy(work: () => Promise<void>): Promise<void> {
    busy = true
    try {
      await work()
    } finally {
      busy = false
    }
  }

  function downloadOne(filename: string): void {
    void withBusy(async () => {
      const { files: current } = await freshRead()
      const file = current.find((f) => f.filename === filename)
      if (file) downloadText(file.filename, file.xml)
    })
  }

  function downloadAll(): void {
    void withBusy(async () => {
      const { files: current, rows } = await freshRead()
      if (current.length === 0) return
      const zip = buildZip(
        buildArchiveEntries(current, {
          eventCode,
          eventName: selected?.txt_name ?? '',
          eventLocation: selected?.txt_location ?? '',
          takenAt,
          seedRanking: rows[0]?.txt_ranking ?? null,
          rankingRead: rows[0]?.ts_ranking_read ?? null,
        }),
      )
      downloadBytes(`${eventCode}_FTL.zip`, zip, 'application/zip')
    })
  }
</script>

<style>
  /* The public-embed palette shared with RegistrationForm and EntryList: a dark
     card on the page's dark shell. Matching them matters more than looking new —
     an organizer arriving from the entry list should see the same site. */
  .ftl {
    max-width: 900px;
    margin: 0 auto;
    background: #16213e;
    border: 1px solid #0f3460;
    border-radius: 12px;
    padding: 22px;
    color: #e0e0e0;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }

  /* Two rows at every width: the mark and the controls share the first, the
     title has the second to itself. One row for all three is what the calendar
     does, but its name is short; "Pliki XML do pobrania w formacie
     FencingTimeLive" is roughly three times that and could not share a 375px
     line without being clipped or shrunk to unreadability. */
  .ftl-top {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .ftl-top-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }

  .ftl-top-actions {
    display: flex;
    align-items: center;
    gap: 10px;
    flex: 0 0 auto;
  }

  /* The mark keeps its full height and never shrinks: it is a route out of a
     page whose host chrome has been hidden. */
  .ftl-top .embed-home {
    display: inline-flex;
    align-items: center;
    flex: 0 0 auto;
  }

  .ftl-top .embed-logo {
    height: 26px;
    width: auto;
    display: block;
  }

  /* Matches RegistrationForm's own × so the control reads the same on both
     public surfaces. */
  .ftl-close {
    font-size: 24px;
    line-height: 1;
    cursor: pointer;
    color: #7fbadc;
    padding: 0 2px;
    text-decoration: none;
  }

  .ftl-close:hover {
    color: #fff;
  }

  .ftl-top h2 {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 600;
    color: #fff;
  }

  @media (max-width: 430px) {
    .ftl-top {
      gap: 8px;
    }
    .ftl-top .embed-logo {
      height: 22px;
    }
    .ftl-top h2 {
      font-size: 1.1rem;
    }
  }

  .ftl-lang {
    display: inline-flex;
    border: 1px solid #1a4a8a;
    border-radius: 6px;
    overflow: hidden;
    flex: none;
  }

  .ftl-lang button {
    padding: 5px 10px;
    border: 0;
    background: #0d1b2a;
    font-size: 17px;
    line-height: 1;
    cursor: pointer;
    color: #7fd8ff;
  }

  .ftl-lang button + button {
    border-left: 1px solid #1a4a8a;
  }

  .ftl-lang button.on {
    background: #1a4a8a;
  }

  .ftl-picklead {
    margin: 16px 0 8px;
    color: #7fbadc;
    font-size: 0.85rem;
  }

  .ftl-cards {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 18px;
  }

  .ftl-card {
    flex: 1 1 230px;
    text-align: left;
    background: #0d1b2a;
    border: 1px solid #1a3a63;
    border-radius: 10px;
    padding: 11px 13px;
    cursor: pointer;
    font-family: inherit;
    color: #c3cede;
  }

  .ftl-card:hover {
    border-color: #1a4a8a;
  }

  .ftl-card.on {
    border-color: #00d4ff;
    background: #102a44;
    box-shadow: inset 0 0 0 1px #00d4ff;
  }

  .ftl-card .cd {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.76rem;
    color: #8894a8;
  }

  .ftl-card .cn {
    display: block;
    color: #fff;
    font-weight: 600;
    font-size: 0.92rem;
    margin: 3px 0 4px;
    line-height: 1.3;
  }

  .ftl-card .cm {
    font-size: 0.8rem;
    color: #7fbadc;
  }

  .ftl-event {
    margin: 2px 0 16px;
    color: #7fbadc;
    font-size: 1.02rem;
  }

  .ftl-event .loc {
    color: #fff;
    font-weight: 600;
    letter-spacing: 0.04em;
  }

  .ftl-event .code {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.82em;
    color: #8894a8;
    margin-left: 8px;
  }

  .ftl-intro {
    margin: 0 0 16px;
    line-height: 1.55;
    color: #c3cede;
  }

  .ftl-empty {
    margin: 16px 0 0;
    color: #8894a8;
    line-height: 1.55;
  }

  .ftl-actions {
    display: flex;
    align-items: baseline;
    gap: 12px;
    margin-bottom: 16px;
    flex-wrap: wrap;
  }

  .ftl-all {
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    color: #7fd8ff;
    border-radius: 8px;
    padding: 10px 18px;
    font-size: 0.95rem;
    font-weight: 600;
    cursor: pointer;
  }

  .ftl-all:hover:not(:disabled) {
    border-color: #00d4ff;
    color: #00d4ff;
  }

  .ftl-all:disabled,
  .ftl-one:disabled {
    opacity: 0.55;
    cursor: default;
  }

  .ftl-meta {
    color: #8894a8;
    font-size: 0.9rem;
  }

  /* FR-174: the ranking an EVF event is seeded by, under the actions. */
  .ftl-seed-source {
    margin: -6px 0 16px;
    color: #8894a8;
    font-size: 0.9rem;
    /* A whole number of pixels, so everything below moves by whole pixels. */
    line-height: 20px;
  }

  /* FR-177: the block for an EVF event, under the line of the EVF ranking. */
  .ftl-evf {
    margin: 0 0 16px;
    padding: 12px 16px;
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    border-left: 4px solid #7fd8ff;
    border-radius: 8px;
  }

  /* Whole-pixel line heights, so the block's height is a whole number of pixels
     and everything below it moves by whole pixels (as .ftl-seed-source). */
  .ftl-evf h3 {
    margin: 0 0 6px;
    font-size: 0.96rem;
    line-height: 22px;
    color: #fff;
    font-weight: 600;
  }

  .ftl-evf p {
    margin: 0 0 8px;
    line-height: 22px;
    font-size: 0.9rem;
    color: #c3cede;
  }

  .ftl-evf p:last-child {
    margin-bottom: 0;
  }

  /* Accordion */
  .ftl-acc {
    border: 1px solid #1a3a63;
    border-radius: 10px;
    overflow: hidden;
    margin-bottom: 10px;
  }

  .ftl-acc-head {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 12px;
    background: #0d1b2a;
    border: 0;
    padding: 12px 14px;
    cursor: pointer;
    text-align: left;
    font-family: inherit;
    color: #e0e0e0;
  }

  .ftl-acc-head:hover {
    background: #102a44;
  }

  .ftl-acc-head .chev {
    color: #7fd8ff;
    font-size: 0.8rem;
    width: 12px;
    flex: none;
    transition: transform 0.15s;
  }

  .ftl-acc.open .ftl-acc-head .chev {
    transform: rotate(90deg);
  }

  .ftl-acc-head .w {
    font-weight: 700;
    letter-spacing: 0.05em;
    color: #fff;
    font-size: 0.95rem;
    flex: none;
    min-width: 74px;
  }

  .ftl-acc-head .sum {
    color: #7fbadc;
    font-size: 0.85rem;
  }

  .ftl-acc-head .nf {
    margin-left: auto;
    color: #8894a8;
    font-size: 0.82rem;
    white-space: nowrap;
    flex: none;
  }

  .ftl-acc-body {
    border-top: 1px solid #1a3a63;
  }

  /* Wide content scrolls inside its own box: five columns, and the venue laptop
     may be 1024px wide. */
  .ftl-table-wrap {
    overflow-x: auto;
  }

  .ftl-table {
    border-collapse: collapse;
    width: 100%;
    font-size: 0.9rem;
  }

  .ftl-table th,
  .ftl-table td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid #16273f;
    vertical-align: top;
  }

  .ftl-table th {
    font-weight: 600;
    color: #7fbadc;
    border-bottom: 1px solid #1a4a8a;
    white-space: nowrap;
  }

  .ftl-num {
    text-align: right;
  }

  .ftl-file code {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.82rem;
    color: #e0e0e0;
    display: block;
    word-break: break-all;
  }

  .ftl-intitle {
    display: block;
    color: #8894a8;
    font-size: 0.82rem;
    margin-top: 3px;
  }

  .warn {
    color: #f0b967;
  }

  .ftl-one {
    background: transparent;
    border: 1px solid #1a4a8a;
    color: #7fd8ff;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 0.85rem;
    cursor: pointer;
    white-space: nowrap;
  }

  .ftl-one:hover:not(:disabled) {
    border-color: #00d4ff;
    color: #00d4ff;
  }

  /* The instruction */
  .ftl-howto {
    margin-top: 26px;
    border-top: 1px solid #1a4a8a;
    padding-top: 18px;
  }

  .ftl-howto h3 {
    margin: 0 0 4px;
    font-size: 1.08rem;
    color: #fff;
    font-weight: 600;
  }

  .ftl-lead {
    margin: 0 0 16px;
    color: #8894a8;
    font-size: 0.86rem;
    line-height: 1.5;
  }

  .ftl-steps {
    margin: 0;
    padding: 0;
    list-style: none;
    counter-reset: s;
  }

  .ftl-steps li {
    counter-increment: s;
    position: relative;
    padding: 0 0 16px 44px;
    margin-bottom: 14px;
    border-bottom: 1px solid #16273f;
  }

  .ftl-steps li:last-child {
    border-bottom: 0;
    margin-bottom: 0;
  }

  .ftl-steps li::before {
    content: counter(s);
    position: absolute;
    left: 0;
    top: 0;
    width: 29px;
    height: 29px;
    border-radius: 50%;
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    color: #7fd8ff;
    font-weight: 700;
    font-size: 0.9rem;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .ftl-steps h4 {
    margin: 4px 0 5px;
    font-size: 0.96rem;
    color: #fff;
    font-weight: 600;
  }

  .ftl-steps p {
    margin: 0;
    line-height: 1.6;
    font-size: 0.9rem;
    color: #c3cede;
  }

  .ftl-contact {
    margin-top: 6px !important;
    color: #7fd8ff !important;
  }

  @media (max-width: 640px) {
    .ftl {
      padding: 16px;
    }

    .ftl-table {
      font-size: 0.82rem;
    }
  }
</style>
