{#if isAdmin}
  <div data-field="birth-year-review" class="birth-year-review">
    <div class="filter-bar">
      <div class="status-counts">
        {#if statusCounts.new > 0}
          <span data-field="count-new" class="count-badge new">
            {t('birth_year_filter_new')}: {statusCounts.new}
          </span>
        {/if}
        <span data-field="count-estimated" class="count-badge estimated">
          {t('birth_year_filter_estimated')}: {statusCounts.estimated}
        </span>
        <span data-field="count-missing" class="count-badge missing">
          {t('birth_year_filter_missing')}: {statusCounts.missing}
        </span>
        <span data-field="count-confirmed" class="count-badge confirmed">
          {t('birth_year_filter_confirmed')}: {statusCounts.confirmed}
        </span>
      </div>
      <div class="filters">
        <select data-field="status-filter" class="filter-select" bind:value={statusFilter}>
          <option value="ALL">{t('birth_year_filter_all')}</option>
          <option value="NEW">{t('birth_year_filter_new')}</option>
          <option value="ESTIMATED">{t('birth_year_filter_estimated')}</option>
          <option value="MISSING">{t('birth_year_filter_missing')}</option>
          <option value="CONFIRMED">{t('birth_year_filter_confirmed')}</option>
        </select>
        <select data-field="gender-filter" class="filter-select" bind:value={genderFilter}>
          <option value="BOTH">{t('birth_year_filter_gender_both')}</option>
          <option value="M">M</option>
          <option value="F">F</option>
        </select>
        <input
          data-field="search-box"
          type="text"
          class="search-box"
          placeholder={t('birth_year_search_placeholder')}
          bind:value={searchQuery}
        />
      </div>
    </div>

    <div class="fencer-list">
      {#each filteredFencers as fencer (fencer.id_fencer)}
        {@const expanded = expandedFencerId === fencer.id_fencer}
        <div data-field="fencer-row" class="fencer-card" class:expanded>
          <div
            class="card-header"
            role="button"
            tabindex="0"
            aria-expanded={expanded}
            onclick={() => { toggleExpand(fencer.id_fencer) }}
            onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleExpand(fencer.id_fencer) } }}
          >
            <div class="header-left">
              <span class="fencer-name">{fencer.txt_surname} {fencer.txt_first_name}</span>
              {#if fencer.txt_club}
                <span class="fencer-detail">{fencer.txt_club}</span>
              {/if}
              {#if waits(fencer)}
                <span data-field="new-results" class="fencer-detail">{newResultsLine(fencer)}</span>
              {/if}
            </div>
            <div class="header-right">
              {#if fencer.enum_gender}
                <span class="gender-badge">{fencer.enum_gender}</span>
              {/if}
              {#if waits(fencer)}
                <!-- Release 3 (R10): the declared year, or the category of the result. -->
                <span data-field="new-year" class="birth-year-display">{newYearText(fencer)}</span>
                <span data-field="waits-badge" class="prod-badge waits">{t('fencer_new_waits_badge')}</span>
              {:else}
                <span class="birth-year-display">{fencer.int_birth_year ?? '—'}</span>
                <span data-field="by-status-badge" class="by-status-badge {birthYearStatusClass(fencer)}">
                  {birthYearStatusLabel(fencer)}
                </span>
              {/if}
              {#if showProd && sendStates[fencer.id_fencer]?.txt_state === 'REFUSED'}
                <span data-field="prod-refused-badge" class="prod-badge refused">{t('fencer_prod_refused_badge')}</span>
              {/if}
              <span class="expand-toggle">{expanded ? '▲' : '▼'}</span>
            </div>
          </div>

          {#if expanded}
            <div data-field="edit-form" class="edit-form">
              {#if displayError}
                <div class="error-banner">{displayError}</div>
              {/if}

              <!-- Read-only fencer info -->
              <div class="readonly-fields">
                <div class="ro-row">
                  <span class="ro-label">{t('identity_gender')}</span>
                  <span class="ro-value">{fencer.enum_gender ?? '—'}</span>
                </div>
                <div class="ro-row">
                  <span class="ro-label">{t('birth_year_club')}</span>
                  <span class="ro-value">{fencer.txt_club ?? '—'}</span>
                </div>
                <div class="ro-row">
                  <span class="ro-label">{t('birth_year_nationality')}</span>
                  <span class="ro-value">{fencer.txt_nationality ?? '—'}</span>
                </div>
              </div>

              {#if origins[fencer.id_fencer]}
                <div data-field="origin-line" class="origin-line">
                  {#if fencer.int_birth_year != null && !fencer.bool_birth_year_estimated}
                    {t('fencer_origin_declared', { event: origins[fencer.id_fencer].event, date: origins[fencer.id_fencer].date })}
                  {:else}
                    {t('fencer_origin', { event: origins[fencer.id_fencer].event, date: origins[fencer.id_fencer].date, category: newestCategory(tournamentHistory) ?? '—' })}
                  {/if}
                </div>
              {/if}

              <div class="reg-section">
                <h4>{t('fencer_registrations')}</h4>
                {#each registrations as r (r.id_registration)}
                  {@const note = declaredYearNote(r.int_birth_year, tournamentHistory)}
                  <div data-field="registration-row" class="reg-row">
                    <span class="t-code">{r.txt_event_code}</span>
                    <span class="reg-name">{r.txt_surname} {r.txt_first_name}</span>
                    <span>{r.enum_gender}</span>
                    <span>{t('fencer_reg_year')} <b>{r.int_birth_year}</b></span>
                    <span>{(r.arr_weapons ?? []).join(', ')}</span>
                    <span>{r.txt_country ?? ''}</span>
                    <span class="reg-date">{r.dt_created}</span>
                  </div>
                  <div data-field="registration-note" class="reg-note" data-fits={note ? String(note.fits) : 'unknown'}>
                    {#if !r.bool_linked}{t('fencer_reg_unlinked')}{/if}
                    {#if note}
                      {t(note.fits ? 'fencer_reg_fits' : 'fencer_reg_not_fits', { year: r.int_birth_year, category: note.category })}
                    {/if}
                  </div>
                {:else}
                  <div data-field="no-registration" class="no-history">{t('fencer_no_registration')}</div>
                {/each}
              </div>

              <!-- Editable name (Q2 A) and birth year -->
              <div class="edit-fields">
                <div class="field-row">
                  <label class="form-field">
                    <span class="field-label">{t('identity_surname')}</span>
                    <input data-field="surname-input" type="text" class="field-input surname" value={editSurname}
                      oninput={(e) => { editSurname = (e.currentTarget as HTMLInputElement).value.toUpperCase() }} />
                  </label>
                  <label class="form-field">
                    <span class="field-label">{t('identity_first_name')}</span>
                    <input data-field="first-name-input" type="text" class="field-input" bind:value={editFirstName} />
                  </label>
                </div>
                <div class="field-row">
                  <label class="form-field">
                    <span class="field-label">{t('identity_gender')}</span>
                    <select data-field="gender-select" class="field-input" bind:value={editGender}>
                      <option value="">—</option>
                      <option value="M">M</option>
                      <option value="F">F</option>
                    </select>
                  </label>
                  <label class="form-field">
                    <span class="field-label">{t('identity_birth_year')}</span>
                    <input data-field="birth-year-input" type="text" inputmode="numeric" class="field-input" value={editYearText} oninput={onYearInput} placeholder="e.g. 1970" />
                  </label>
                  <label class="form-field">
                    <span class="field-label">{t('identity_birth_year_type')}</span>
                    <select data-field="birth-year-estimated" class="field-input" bind:value={editEstimated}>
                      <option value={false}>{t('identity_birth_year_exact')}</option>
                      <option value={true}>{t('identity_birth_year_estimated')}</option>
                    </select>
                  </label>
                </div>

                {#if yearOutOfRange}
                  <div data-field="birth-year-range" class="warning-box">
                    {t('reg_year_out_of_range', { min: yearRange.min, max: yearRange.max })}
                  </div>
                {/if}

                {#if birthYearHint}
                  <div data-field="birth-year-hint" class="hint-box">
                    {birthYearHint}
                  </div>
                {/if}

                {#if moves}
                  <div data-field="moves-box" class="moves-box" class:none={moves.total === 0} data-total={moves.total}>
                    {#if moves.total === 0}
                      <b>{t('fencer_moves_none', { year: editBirthYear ?? '' })}</b>
                    {:else}
                      <b>{t(`fencer_moves_total_${pluralKey(moves.total)}`, { year: editBirthYear ?? '', count: moves.total })}</b>
                      {#each moves.seasons as m (m.season)}
                        <div class="moves-season">
                          <span class="moves-code">{m.season}</span>
                          <span class="moves-n">{m.rows.length}</span>
                          <span class="moves-list">{m.rows.map((r) => `${r.code} → ${r.to}`).join(' · ')}</span>
                        </div>
                      {/each}
                      <div class="moves-foot">{t('fencer_moves_after')}</div>
                    {/if}
                    {#if moves.stay > 0}
                      <div data-field="moves-stay" class="moves-foot">{t('fencer_moves_stay', { count: moves.stay })}</div>
                    {/if}
                  </div>
                {:else if inconsistencyWarning}
                  <div data-field="inconsistency-flag" class="warning-box">
                    ⚠ {inconsistencyWarning}
                  </div>
                {/if}
              </div>

              <!-- Tournament history -->
              <div class="history-section">
                <h4>{t('birth_year_tournament_history')}</h4>
                {#if historyLoading}
                  <div class="loading">Loading...</div>
                {:else if Object.keys(historyBySeason).length === 0}
                  <div class="no-history">—</div>
                {:else}
                  {#each Object.entries(historyBySeason) as [season, rows]}
                    <div data-field="season-group" class="season-group">
                      <div class="season-header">{season}</div>
                      {#each rows as row}
                        <div data-field="tournament-row" class="tournament-row">
                          <span class="t-category">{row.enum_age_category}</span>
                          <span class="t-weapon">{row.enum_weapon}</span>
                          <span class="t-gender">{row.enum_gender}</span>
                          <span class="t-code">{row.txt_tournament_code}</span>
                          <span class="t-place">#{row.int_place}</span>
                          {#if row.num_final_score != null}
                            <span class="t-score">{row.num_final_score} pts</span>
                          {/if}
                          {#if row.txt_location}
                            <span class="t-location">{row.txt_location}</span>
                          {/if}
                        </div>
                      {/each}
                    </div>
                  {/each}
                {/if}
              </div>

              <div class="form-actions">
                <button data-field="save-btn" class="action-btn save" disabled={!inRange(editBirthYear, yearRange) || !editSurname.trim() || !editFirstName.trim()} onclick={() => { handleSave(fencer) }}>
                  {waits(fencer) && showProd ? t('fencer_save_and_send') : t('fencer_save')}
                </button>
                <button class="action-btn cancel" onclick={() => { expandedFencerId = null }}>
                  {t('import_cancel')}
                </button>
                <span class="spacer"></span>
                <button data-field="merge-btn" class="action-btn other" onclick={() => { onmerge(fencer) }}>
                  {t('fencer_merge_btn')}
                </button>
                {#if origins[fencer.id_fencer]}
                  <button data-field="delete-btn" class="action-btn danger" onclick={() => { ondelete(fencer) }}>
                    {t('fencer_delete_btn')}
                  </button>
                {/if}
              </div>
              {#if showProd && sendStates[fencer.id_fencer]}
                {@const st = sendStates[fencer.id_fencer]}
                <div data-field="prod-line" class="prod-line {st.txt_state.toLowerCase()}" data-state={st.txt_state}>
                  <span><b>PROD:</b>
                    {#if st.txt_state === 'SENDING'}{t('fencer_prod_sending')}
                    {:else if st.txt_state === 'WRITTEN'}{t('fencer_prod_written', { date: shortTime(st.ts_updated) })}
                    {:else}{t('fencer_prod_refused', { reason: st.txt_reason ?? '' })}{/if}
                  </span>
                  <button data-field="prod-again" class="prod-again" onclick={() => { onsendagain(fencer.id_fencer) }}>
                    {t('fencer_prod_again')}
                  </button>
                </div>
              {/if}
            </div>
          {/if}
        </div>
      {/each}
    </div>
    {#if deleted.length > 0}
      <div data-field="deleted-list" class="deleted-box">
        <div class="deleted-title">{t('fencer_deleted_title', { count: deleted.length })}</div>
        {#each deleted as d (d.id_fencer_deleted)}
          <div class="deleted-row">
            <span class="fencer-name">{d.txt_surname} {d.txt_first_name}</span>
            <span class="fencer-detail">{d.txt_event_code ?? ''} · {t('fencer_deleted_on', { date: d.dt_deleted })}</span>
            <button data-field="allow-deleted" class="prod-again" onclick={() => { onallowdeleted(d.id_fencer_deleted) }}>
              {t('fencer_allow_again')}
            </button>
          </div>
        {/each}
      </div>
    {/if}
  </div>
{/if}

<script lang="ts">
  import type { FencerListItem, FencerTournamentRow, BirthYearFilter, GenderType, AgeCategory } from '../lib/types'
  import { t, pluralKey } from '../lib/locale.svelte'
  import { resultsMovedBy, declaredYearNote, newestCategory, type FencerOrigin } from '../lib/fencerAdmin'
  import type { FencerRegistration, FencerSendState, DeletedFencer } from '../lib/types'
  import { birthYearRange, cleanYearInput, inRange, isYearRefusal } from '../lib/birthYearRange'

  let {
    fencers = [] as FencerListItem[],
    // ADR-129 release 2 (the sheet of 15 Dec 2026). The view gives the filter to
    // start with (S1), the fencers that an ingest made (S2), the state of each
    // send to PROD (S4, CERT only) and the kept delete decisions (Q1 A).
    initialFilter = 'ALL' as BirthYearFilter,
    origins = {} as Record<number, FencerOrigin>,
    sendStates = {} as Record<number, FencerSendState>,
    deleted = [] as DeletedFencer[],
    showProd = false,
    isAdmin = false,
    errorMsg = null as string | null,
    // FR-182: the later year of the newest season. The fencers table refuses a
    // birth year outside the registration range, which counts from it.
    seasonEndYear: newestSeasonEndYear = null as number | null,
    onupdatebirthyear = (_fencerId: number, _birthYear: number, _estimated: boolean) => {},
    onupdategender = (_fencerId: number, _gender: GenderType) => {},
    onfetchhistory = (_fencerId: number): Promise<FencerTournamentRow[]> => Promise.resolve([]),
    onfetchregistrations = (_fencerId: number): Promise<FencerRegistration[]> => Promise.resolve([]),
    onupdatename = (_fencerId: number, _surname: string, _firstName: string) => {},
    onmerge = (_fencer: FencerListItem) => {},
    ondelete = (_fencer: FencerListItem) => {},
    onsendagain = (_fencerId: number) => {},
    onallowdeleted = (_idDeleted: number) => {},
  }: {
    fencers?: FencerListItem[]
    isAdmin?: boolean
    errorMsg?: string | null
    seasonEndYear?: number | null
    onupdatebirthyear?: (fencerId: number, birthYear: number, estimated: boolean) => void
    onupdategender?: (fencerId: number, gender: GenderType) => void
    onfetchhistory?: (fencerId: number) => Promise<FencerTournamentRow[]>
    initialFilter?: BirthYearFilter
    origins?: Record<number, FencerOrigin>
    sendStates?: Record<number, FencerSendState>
    deleted?: DeletedFencer[]
    showProd?: boolean
    onfetchregistrations?: (fencerId: number) => Promise<FencerRegistration[]>
    onupdatename?: (fencerId: number, surname: string, firstName: string) => void
    onmerge?: (fencer: FencerListItem) => void
    ondelete?: (fencer: FencerListItem) => void
    onsendagain?: (fencerId: number) => void
    onallowdeleted?: (idDeleted: number) => void
  } = $props()

  // svelte-ignore state_referenced_locally
  let statusFilter = $state<BirthYearFilter>(initialFilter)
  let editSurname = $state('')
  let editFirstName = $state('')
  let registrations: FencerRegistration[] = $state([])
  let genderFilter = $state<GenderType | 'BOTH'>('BOTH')
  let searchQuery = $state('')
  let expandedFencerId: number | null = $state(null)
  // The year as typed: digits only, four at most (FR-182). The number is derived.
  let editYearText = $state('')
  let editBirthYear: number | undefined = $derived(editYearText === '' ? undefined : Number(editYearText))
  let editEstimated = $state(false)
  let editGender = $state('')
  let tournamentHistory: FencerTournamentRow[] = $state([])
  let historyLoading = $state(false)

  const AGE_THRESHOLDS: Record<AgeCategory, number> = { V0: 30, V1: 40, V2: 50, V3: 60, V4: 70 }

  // FR-182: the registration range, the same rule the database applies.
  let yearRange = $derived(birthYearRange(newestSeasonEndYear))
  // The range line waits for four digits, so it never shows while a year is typed.
  let yearOutOfRange = $derived(editYearText.length === 4 && !inRange(editBirthYear, yearRange))
  // The database's refusal of a year is shown as the range, not as its error code.
  let displayError = $derived(
    errorMsg && isYearRefusal({ message: errorMsg })
      ? t('reg_year_out_of_range', { min: yearRange.min, max: yearRange.max })
      : errorMsg,
  )

  function onYearInput(e: Event) {
    const el = e.currentTarget as HTMLInputElement
    const kept = cleanYearInput(el.value)
    if (el.value !== kept) el.value = kept
    editYearText = kept
  }

  // Release 3 (R10): a new fencer of an ingest that PROD does not have yet.
  function waits(f: FencerListItem): boolean {
    return origins[f.id_fencer]?.waits === true
  }

  /** "ur. 1962" for a declared year; else the category of his result. */
  function newYearText(f: FencerListItem): string {
    if (f.int_birth_year != null && !f.bool_birth_year_estimated) {
      return t('fencer_new_year_declared', { year: f.int_birth_year })
    }
    const category = origins[f.id_fencer]?.results?.[0]?.category
    return category ? t('fencer_new_category_estimated', { category }) : birthYearStatusLabel(f)
  }

  /** The event, then each result of the event: category, weapon, place. */
  function newResultsLine(f: FencerListItem): string {
    const o = origins[f.id_fencer]
    const results = (o.results ?? []).map((r) =>
      t('fencer_new_result', { category: r.category, weapon: t(`fencer_new_weapon_${r.weapon}`), place: r.place ?? '—' }),
    )
    return [o.event, results.join('; ')].filter((x) => x).join(' · ')
  }

  let statusCounts = $derived({
    new: fencers.filter(waits).length,
    estimated: fencers.filter(f => f.int_birth_year != null && f.bool_birth_year_estimated).length,
    missing: fencers.filter(f => f.int_birth_year == null).length,
    confirmed: fencers.filter(f => f.int_birth_year != null && !f.bool_birth_year_estimated).length,
  })

  let filteredFencers = $derived((() => {
    let list = fencers
    if (statusFilter === 'NEW') list = list.filter(waits)
    else if (statusFilter === 'ESTIMATED') list = list.filter(f => f.int_birth_year != null && f.bool_birth_year_estimated)
    else if (statusFilter === 'MISSING') list = list.filter(f => f.int_birth_year == null)
    else if (statusFilter === 'CONFIRMED') list = list.filter(f => f.int_birth_year != null && !f.bool_birth_year_estimated)

    if (genderFilter !== 'BOTH') list = list.filter(f => f.enum_gender === genderFilter)

    if (searchQuery.length > 0) {
      const q = searchQuery.toLowerCase()
      list = list.filter(f => f.txt_surname.toLowerCase().includes(q) || f.txt_first_name.toLowerCase().includes(q))
    }

    return [...list].sort((a, b) => a.txt_surname.localeCompare(b.txt_surname))
  })())

  let historyBySeason = $derived((() => {
    const groups: Record<string, FencerTournamentRow[]> = {}
    for (const row of tournamentHistory) {
      const key = row.txt_season_code
      if (!groups[key]) groups[key] = []
      groups[key].push(row)
    }
    return groups
  })())

  let birthYearHint = $derived((() => {
    if (tournamentHistory.length === 0) return null
    // Find youngest category (lowest threshold = V0)
    let youngestCat: AgeCategory | null = null
    let youngestThreshold = Infinity
    let hintSeason = ''
    for (const row of tournamentHistory) {
      const threshold = AGE_THRESHOLDS[row.enum_age_category]
      if (threshold < youngestThreshold) {
        youngestThreshold = threshold
        youngestCat = row.enum_age_category
        hintSeason = row.txt_season_code
      }
    }
    if (youngestCat == null) return null
    // Compute expected range from season end year
    const seasonEndYear = parseInt(hintSeason.replace(/.*(\d{4})$/, '$1')) || null
    if (!seasonEndYear) return null
    const newest = seasonEndYear - youngestThreshold
    const oldest = newest - 9
    return t('birth_year_age_hint', { cat: youngestCat, season: hintSeason, min: oldest, max: newest })
  })())

  let inconsistencyWarning = $derived((() => {
    // ADR-056 Stage-0 (2026-06-13): warn for BOTH confirmed AND estimated birth
    // years. A reconciled (was-CONFIRMED → downgraded-to-estimated) value, or
    // any estimate that disagrees with a bracket the fencer actually competed
    // in, is the loud admin signal for a possible organizer-bracket error.
    // The check is season-aware (uses each row's own season), so it does not
    // fire on legitimate ageing across band boundaries.
    if (!editBirthYear) return null
    for (const row of tournamentHistory) {
      const seasonEndYear = parseInt(row.txt_season_code.replace(/.*(\d{4})$/, '$1')) || null
      if (!seasonEndYear) continue
      const age = seasonEndYear - editBirthYear
      const expectedCat = ageCategoryFromAge(age)
      if (expectedCat && expectedCat !== row.enum_age_category) {
        return t('birth_year_inconsistency') + `: ${row.txt_tournament_code} (${row.enum_age_category}) — ${t('birth_year_age_hint', { cat: expectedCat, season: row.txt_season_code, min: '', max: '' }).split(':')[0]}`
      }
    }
    return null
  })())

  // S10 (C12): the results that the typed year files under another category.
  let moves = $derived(
    resultsMovedBy(tournamentHistory, editBirthYear, fencers.find((f) => f.id_fencer === expandedFencerId)?.int_birth_year ?? null),
  )

  function shortTime(ts: string): string {
    const d = new Date(ts)
    if (Number.isNaN(d.getTime())) return ts
    const p = (n: number) => String(n).padStart(2, '0')
    return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()}, ${p(d.getHours())}:${p(d.getMinutes())}`
  }

  function ageCategoryFromAge(age: number): AgeCategory | null {
    if (age >= 70) return 'V4'
    if (age >= 60) return 'V3'
    if (age >= 50) return 'V2'
    if (age >= 40) return 'V1'
    if (age >= 30) return 'V0'
    return null
  }

  function birthYearStatusClass(f: FencerListItem): string {
    if (f.int_birth_year == null) return 'missing'
    return f.bool_birth_year_estimated ? 'estimated' : 'confirmed'
  }

  function birthYearStatusLabel(f: FencerListItem): string {
    if (f.int_birth_year == null) return t('birth_year_filter_missing')
    return f.bool_birth_year_estimated ? t('birth_year_filter_estimated') : t('birth_year_filter_confirmed')
  }

  async function toggleExpand(fencerId: number) {
    if (expandedFencerId === fencerId) {
      expandedFencerId = null
      return
    }
    const fencer = fencers.find(f => f.id_fencer === fencerId)
    editEstimated = fencer?.bool_birth_year_estimated ?? true
    editGender = (fencer?.enum_gender as string) || ''
    editYearText = fencer?.int_birth_year != null ? String(fencer.int_birth_year) : ''
    editSurname = fencer?.txt_surname ?? ''
    editFirstName = fencer?.txt_first_name ?? ''
    registrations = []

    // Set expanded AFTER form values are ready
    expandedFencerId = fencerId

    // S2: the registrations with his name. A failed read leaves the list empty.
    onfetchregistrations(fencerId).then((r) => { if (expandedFencerId === fencerId) registrations = r }).catch(() => {})

    // Load tournament history
    historyLoading = true
    tournamentHistory = []
    try {
      tournamentHistory = await onfetchhistory(fencerId)
      // Auto-suggest if no birth year: youngest boundary of youngest category
      if (editBirthYear == null && tournamentHistory.length > 0) {
        let youngestThreshold = Infinity
        let suggestSeason = ''
        for (const row of tournamentHistory) {
          const threshold = AGE_THRESHOLDS[row.enum_age_category]
          if (threshold < youngestThreshold) {
            youngestThreshold = threshold
            suggestSeason = row.txt_season_code
          }
        }
        const seasonEndYear = parseInt(suggestSeason.replace(/.*(\d{4})$/, '$1')) || null
        if (seasonEndYear) {
          editYearText = String(seasonEndYear - youngestThreshold)
          editEstimated = true
        }
      }
    } catch {
      // history fetch failed — form still usable
    } finally {
      historyLoading = false
    }
  }

  function handleSave(fencer: FencerListItem) {
    // FR-182: the button is off outside the range. A click that arrives anyway
    // (a delegated listener sees one on a disabled button) sends nothing.
    if (editBirthYear == null || !inRange(editBirthYear, yearRange)) return
    // Q2 A: a changed name first. The database keeps the old name as an alias.
    if (editSurname.trim() !== fencer.txt_surname || editFirstName.trim() !== fencer.txt_first_name) {
      onupdatename(fencer.id_fencer, editSurname.trim(), editFirstName.trim())
    }
    onupdatebirthyear(fencer.id_fencer, editBirthYear, editEstimated)
    const newGender = editGender as GenderType
    if (newGender && newGender !== fencer.enum_gender) {
      onupdategender(fencer.id_fencer, newGender)
    }
    expandedFencerId = null
  }
</script>

<style>
  .birth-year-review { padding: 0; }
  .filter-bar { margin-bottom: 12px; position: sticky; top: 60px; background: #fff; z-index: 9; padding: 8px 0; }
  .status-counts { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 8px; }
  .count-badge { font-size: 11px; padding: 2px 8px; border-radius: 10px; font-weight: 600; }
  .count-badge.new { background: #cfe2ff; color: #084298; }
  .count-badge.estimated { background: #fff3cd; color: #856404; }
  .count-badge.missing { background: #f8d7da; color: #721c24; }
  .count-badge.confirmed { background: #d4edda; color: #155724; }
  .filters { display: flex; gap: 8px; flex-wrap: wrap; }
  .filter-select { padding: 6px 10px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }
  .search-box { padding: 6px 10px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; width: 200px; }

  .fencer-list { display: flex; flex-direction: column; gap: 6px; }
  .fencer-card { border: 1px solid #e0e0e0; border-radius: 6px; background: #fff; }
  .fencer-card.expanded { border-color: #4a90d9; box-shadow: 0 2px 8px rgba(74,144,217,0.15); }
  .card-header { display: flex; align-items: center; justify-content: space-between; padding: 10px 14px; cursor: pointer; gap: 10px; }
  .card-header:hover { background: #f8f9fa; }
  .header-left { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .header-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .fencer-name { font-weight: 600; font-size: 14px; color: #333; }
  .fencer-detail { font-size: 12px; color: #555; }
  .gender-badge { font-size: 11px; padding: 1px 5px; border-radius: 6px; font-weight: 600; background: #e9ecef; color: #555; }
  .birth-year-display { font-size: 13px; font-weight: 600; color: #333; }
  .by-status-badge { font-size: 11px; padding: 2px 8px; border-radius: 10px; font-weight: 600; }
  .by-status-badge.estimated { background: #fff3cd; color: #856404; }
  .by-status-badge.missing { background: #f8d7da; color: #721c24; }
  .by-status-badge.confirmed { background: #d4edda; color: #155724; }
  .expand-toggle { color: #888; font-size: 12px; }

  .edit-form { padding: 14px; border-top: 1px solid #e0e0e0; background: #f8f9fa; }
  .error-banner { margin-bottom: 10px; padding: 8px 12px; background: #fff0f0; border: 1px solid #fcc; border-radius: 4px; color: #c33; font-size: 13px; }
  .readonly-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 16px; margin-bottom: 14px; padding: 10px; background: #fff; border-radius: 4px; border: 1px solid #eee; }
  .ro-row { display: flex; gap: 6px; align-items: baseline; }
  .ro-label { font-size: 12px; font-weight: 600; color: #888; min-width: 80px; }
  .ro-value { font-size: 13px; color: #333; }

  .edit-fields { margin-bottom: 14px; }
  .field-row { display: flex; gap: 12px; margin-bottom: 8px; }
  .form-field { flex: 1; display: flex; flex-direction: column; gap: 4px; }
  .field-label { font-size: 12px; font-weight: 600; color: #555; }
  .field-input { padding: 7px 10px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }

  .hint-box { padding: 8px 12px; background: #e8f4fd; border: 1px solid #bee5eb; border-radius: 4px; font-size: 12px; color: #0c5460; margin-bottom: 8px; }
  .warning-box { padding: 8px 12px; background: #fff3cd; border: 1px solid #ffc107; border-radius: 4px; font-size: 12px; color: #856404; margin-bottom: 8px; }

  .history-section { margin-bottom: 14px; }
  .history-section h4 { font-size: 13px; color: #555; margin: 0 0 8px; }
  .loading, .no-history { font-size: 12px; color: #888; }
  .season-group { margin-bottom: 8px; }
  .season-header { font-size: 12px; font-weight: 700; color: #4a90d9; padding: 4px 0; border-bottom: 1px solid #e0e0e0; margin-bottom: 4px; }
  .tournament-row { display: flex; gap: 8px; padding: 3px 0; font-size: 12px; color: #333; flex-wrap: wrap; }
  .t-category { font-weight: 600; color: #555; }
  .t-weapon { color: #555; }
  .t-gender { color: #888; }
  .t-code { color: #4a90d9; }
  .t-place { font-weight: 600; }
  .t-score { color: #155724; }
  .t-location { color: #888; font-style: italic; }

  .form-actions { display: flex; gap: 8px; }
  .action-btn { padding: 7px 16px; border: none; border-radius: 4px; font-size: 13px; cursor: pointer; font-weight: 600; }
  .action-btn.save { background: #4a90d9; color: #fff; }
  .action-btn.save:disabled { background: #b0c4de; cursor: not-allowed; }
  .action-btn.cancel { background: #e9ecef; color: #555; }

  @media (max-width: 600px) {
    .field-row { flex-direction: column; gap: 8px; }
    .readonly-fields { grid-template-columns: 1fr; }
    .filters { flex-direction: column; }
    .search-box { width: 100%; }
  }
  /* ADR-129 release 2 (the sheet of 15 Dec 2026) */
  .origin-line { font-size: 12px; color: #555; margin-bottom: 12px; padding: 8px 12px; background: #fff; border: 1px solid #eee; border-left: 3px solid #856404; border-radius: 4px; }
  .reg-section { margin-bottom: 14px; }
  .reg-section h4 { font-size: 13px; color: #555; margin: 0 0 8px; }
  .reg-row { display: flex; gap: 12px; align-items: baseline; flex-wrap: wrap; font-size: 12px; color: #333; padding: 6px 10px; background: #fff; border: 1px solid #eee; border-radius: 4px; }
  .reg-name { font-weight: 600; }
  .reg-date { color: #888; }
  .reg-note { font-size: 12px; color: #0c5460; margin: 4px 0 8px 2px; }
  .surname { font-weight: 600; }
  .moves-box { padding: 10px 12px; background: #fff3cd; border: 1px solid #ffc107; border-radius: 4px; font-size: 12px; color: #664d03; margin-bottom: 8px; }
  .moves-box.none { background: #d4edda; border-color: #b7dfc2; color: #155724; }
  .moves-season { display: flex; gap: 8px; align-items: baseline; margin-top: 6px; }
  .moves-code { font-weight: 600; min-width: 118px; }
  .moves-n { min-width: 18px; padding: 0 6px; border-radius: 10px; background: #fff; text-align: center; font-weight: 600; }
  .moves-foot { margin-top: 6px; }
  .spacer { flex: 1; }
  .action-btn.other { background: #fff; color: #2c6fb3; border: 1px solid #4a90d9; }
  .action-btn.danger { background: #fff; color: #b02a37; border: 1px solid #dc3545; }
  .prod-line { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 12px; padding: 8px 12px; border-radius: 4px; font-size: 12px; }
  .prod-line.written { background: #d4edda; color: #155724; }
  .prod-line.sending { background: #e8f4fd; color: #0c5460; }
  .prod-line.refused { background: #f8d7da; color: #721c24; }
  .prod-again { padding: 4px 10px; border: 1px solid #999; border-radius: 4px; background: #fff; color: #333; font-size: 12px; cursor: pointer; }
  .prod-badge { font-size: 11px; padding: 2px 8px; border-radius: 10px; font-weight: 600; }
  .prod-badge.refused { background: #f8d7da; color: #721c24; }
  .prod-badge.waits { background: #cfe2ff; color: #084298; }
  .deleted-box { margin-top: 18px; padding: 10px 14px; border: 1px dashed #ccc; border-radius: 6px; }
  .deleted-title { font-size: 12px; font-weight: 600; color: #555; margin-bottom: 6px; }
  .deleted-row { display: flex; align-items: center; gap: 12px; font-size: 12px; }
  .deleted-row .prod-again { margin-left: auto; }
</style>
