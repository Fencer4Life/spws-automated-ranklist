<!--
  The Admin view "Fencers" (ADR-129 release 2; the sheet approved by the user on
  15 Dec 2026). The three tabs in the order "Rok urodzenia", "Aliasy",
  "Dopasowania", with a count of what waits (S1); the merge and the delete of a
  fencer (S3); the send of each change on CERT to PROD (S4, D13 A); one fencer
  search (S5); the kept delete decisions (Q1 A). App gives the data, its own
  handlers and the API calls; the tests give their own (tests/FencerView.test.ts).
-->
<div class="fencer-tabs">
  <span class="fencer-count">{t('fencer_header_count', { count: fencers.length })}</span>
  <div class="tab-bar">
    {#each TABS as tab (tab.id)}
      <button class="tab-btn" class:active={fencerTab === tab.id} data-tab={tab.id} onclick={() => { selectTab(tab.id) }}>
        {t(tab.label)}
        {#if tab.id === 'birth_year_review' && birthWait > 0}<span data-field="tab-count" class="tab-count">{birthWait}</span>{/if}
        {#if tab.id === 'aliases' && aliasWait > 0}<span data-field="tab-count" class="tab-count">{aliasWait}</span>{/if}
      </button>
    {/each}
  </div>
</div>

{#if viewError}
  <div data-field="fencer-view-error" class="error-banner">{viewError}</div>
{/if}

{#if fencerTab === 'identities'}
  <IdentityManager
    {candidates}
    {fencers}
    {isAdmin}
    errorMsg={identityError}
    {onapprove}
    {onassign}
    {oncreatenew}
    {ondismiss}
    {onundismiss}
    onupdategender={(id, g) => { void saved(onupdategender(id, g), id) }}
  />
{:else if fencerTab === 'birth_year_review'}
  <!-- Above the review list: a pending proposal is the one thing on this screen
       that waits on a person. -->
  <IdentityProposals {proposals} {isAdmin} {deciding} onapply={onapplyproposal} onreject={onrejectproposal} />
  {#key started}
    <BirthYearReview
      {fencers}
      {isAdmin}
      errorMsg={birthYearError}
      {seasonEndYear}
      initialFilter={birthFilter}
      {origins}
      {sendStates}
      {deleted}
      showProd={isCert}
      onupdatebirthyear={(id, by, est) => { void saved(onupdatebirthyear(id, by, est), id) }}
      onupdategender={(id, g) => { void saved(onupdategender(id, g), id) }}
      onupdatename={(id, s, f) => { void saved(api.updateFencerName(id, s, f), id) }}
      {onfetchhistory}
      onfetchregistrations={(id) => api.fetchFencerRegistrations(id)}
      onmerge={(f) => { mergeFrom = f; searchFor = 'merge' }}
      ondelete={(f) => { void askDelete(f) }}
      onsendagain={(id) => { void sendAgain(id) }}
      onallowdeleted={(idDeleted) => { void allowAgain(idDeleted) }}
    />
  {/key}
{:else}
  <FencerAliasManager
    fencers={aliasFencers}
    {isAdmin}
    errorMsg={aliasError}
    onkeep={onaliaskeep}
    ontransfer={(fromId, alias) => { transferAlias = { fromId, alias }; searchFor = 'transfer' }}
    oncreate={onaliascreate}
    ondiscard={onaliasdiscard}
  />
{/if}

<FencerSearchModal
  open={searchFor !== null}
  {fencers}
  title={searchFor === 'merge' ? t('fencer_merge_title') : t('fencer_transfer_title')}
  contextLabel={searchFor === 'merge' ? t('fencer_merge_context') : t('fencer_transfer_context')}
  scrapedName={searchFor === 'merge' && mergeFrom ? describe(mergeFrom) : transferAlias ? transferAlias.alias : ''}
  confirmLabel={searchFor === 'merge' ? t('fencer_next') : t('fencer_transfer_do')}
  initialQuery={searchFor === 'merge' && mergeFrom ? mergeFrom.txt_surname.toLowerCase() : ''}
  excludeId={searchFor === 'merge' ? (mergeFrom?.id_fencer ?? null) : null}
  onconfirm={(id) => { void picked(id) }}
  onclose={() => { searchFor = null }}
/>

<FencerActionConfirm
  open={confirm !== null}
  action={confirm?.action ?? 'MERGE'}
  rows={confirm?.rows ?? []}
  {busy}
  onconfirm={() => { void confirmed() }}
  onclose={() => { confirm = null }}
/>

<script lang="ts">
  import { onMount } from 'svelte'
  import { t } from '../lib/locale.svelte'
  import {
    aliasWaitCount, birthYearWaitCount, startBirthYearFilter, startTab, type FencerOrigin, type FencerTab,
  } from '../lib/fencerAdmin'
  import type {
    BirthYearFilter, DeletedFencer, FencerListItem, FencerRegistration, FencerSendState, FencerTournamentRow,
    FencerWithAliases, GenderType, IdentityProposal, MatchCandidate,
  } from '../lib/types'
  import IdentityManager from './IdentityManager.svelte'
  import IdentityProposals from './IdentityProposals.svelte'
  import BirthYearReview from './BirthYearReview.svelte'
  import FencerAliasManager from './FencerAliasManager.svelte'
  import FencerSearchModal from './FencerSearchModal.svelte'
  import FencerActionConfirm from './FencerActionConfirm.svelte'

  type SendRow = FencerSendState & { id_fencer: number; jsonb_payload?: Record<string, unknown> }
  /** The calls of release 2; App gives those of lib/api.ts. */
  export interface FencerViewApi {
    fetchFencersMadeByIngest: () => Promise<{
      id_fencer: number; txt_event_code: string; dt_made: string
      bool_waits?: boolean; jsonb_results?: FencerOrigin['results']
    }[]>
    fetchFencerRegistrations: (id: number) => Promise<FencerRegistration[]>
    updateFencerName: (id: number, surname: string, firstName: string) => Promise<void>
    adminMergeFencers: (survivor: number, duplicate: number) => Promise<void>
    deleteIngestFencer: (id: number) => Promise<number>
    fetchDeletedFencers: () => Promise<DeletedFencer[]>
    allowDeletedFencer: (idDeleted: number) => Promise<void>
    fetchFencerSendStates: () => Promise<SendRow[]>
    recordFencerSave: (id: number) => Promise<void>
    restartFencerSend: (id: number) => Promise<void>
    sendFencerToProd: (id: number) => Promise<unknown>
    transferFencerAlias: (fromId: number, toId: number, alias: string) => Promise<unknown>
  }

  const noop = () => {}
  let {
    candidates = [] as MatchCandidate[],
    fencers = [] as FencerListItem[],
    proposals = [] as IdentityProposal[],
    aliasFencers = [] as FencerWithAliases[],
    deciding = null as number | null,
    isAdmin = false,
    isCert = false,
    seasonEndYear = null as number | null,
    identityError = null as string | null,
    birthYearError = null as string | null,
    aliasError = null as string | null,
    // The send waits this long after a save, so a save of the name, the year and
    // the gender starts one run (D13 A). The tests give 0.
    sendDelayMs = 800,
    api,
    onapprove = noop as (id: number, fencerId: number) => void,
    onassign = noop as (id: number, fencerId: number) => void,
    oncreatenew = noop as (id: number, s: string, f: string, g: GenderType, by?: number, est?: boolean) => void,
    ondismiss = noop as (id: number) => void,
    onundismiss = noop as (id: number) => void,
    onapplyproposal = noop as (id: number) => void,
    onrejectproposal = noop as (id: number) => void,
    onupdatebirthyear = (async () => {}) as (id: number, by: number, est: boolean) => Promise<void> | void,
    onupdategender = (async () => {}) as (id: number, g: GenderType) => Promise<void> | void,
    onfetchhistory = (async () => []) as (id: number) => Promise<FencerTournamentRow[]>,
    reloadFencers = async () => {},
    reloadAliases = async () => {},
    onaliaskeep = noop as (id: number, alias: string) => void,
    onaliascreate = noop as (id: number, alias: string) => void,
    onaliasdiscard = noop as (id: number, alias: string) => void,
  }: {
    candidates?: MatchCandidate[]
    fencers?: FencerListItem[]
    proposals?: IdentityProposal[]
    aliasFencers?: FencerWithAliases[]
    deciding?: number | null
    isAdmin?: boolean
    isCert?: boolean
    seasonEndYear?: number | null
    identityError?: string | null
    birthYearError?: string | null
    aliasError?: string | null
    sendDelayMs?: number
    api: FencerViewApi
    onapprove?: (id: number, fencerId: number) => void
    onassign?: (id: number, fencerId: number) => void
    oncreatenew?: (id: number, s: string, f: string, g: GenderType, by?: number, est?: boolean) => void
    ondismiss?: (id: number) => void
    onundismiss?: (id: number) => void
    onapplyproposal?: (id: number) => void
    onrejectproposal?: (id: number) => void
    onupdatebirthyear?: (id: number, by: number, est: boolean) => Promise<void> | void
    onupdategender?: (id: number, g: GenderType) => Promise<void> | void
    onfetchhistory?: (id: number) => Promise<FencerTournamentRow[]>
    reloadFencers?: () => Promise<void>
    reloadAliases?: () => Promise<void>
    onaliaskeep?: (id: number, alias: string) => void
    onaliascreate?: (id: number, alias: string) => void
    onaliasdiscard?: (id: number, alias: string) => void
  } = $props()

  const TABS: { id: FencerTab; label: string }[] = [
    { id: 'birth_year_review', label: 'fencer_tab_birth_year' },
    { id: 'aliases', label: 'fencer_tab_aliases' },
    { id: 'identities', label: 'fencer_tab_matches' },
  ]

  let fencerTab = $state<FencerTab>('birth_year_review')
  let started = $state(false)
  let birthFilter = $state<BirthYearFilter>('ALL')
  let origins = $state<Record<number, FencerOrigin>>({})
  // Release 3 (R10): the start filter needs the fencers that wait, so the view
  // starts when the extras are there (or their read failed).
  let extrasLoaded = $state(false)
  let sendStates = $state<Record<number, SendRow>>({})
  let deleted = $state<DeletedFencer[]>([])
  let viewError = $state<string | null>(null)
  let searchFor = $state<'merge' | 'transfer' | null>(null)
  let mergeFrom = $state<FencerListItem | null>(null)
  let transferAlias = $state<{ fromId: number; alias: string } | null>(null)
  let confirm = $state<{ action: 'MERGE' | 'DELETE'; rows: [string, string][]; run: () => Promise<void> } | null>(null)
  let busy = $state(false)
  const timers = new Map<number, ReturnType<typeof setTimeout>>()

  let birthWait = $derived(birthYearWaitCount(fencers, proposals.length, origins))
  let aliasWait = $derived(aliasWaitCount(aliasFencers))

  // S1: the start tab and the start filter, once, when the data is there.
  $effect(() => {
    if (started || !extrasLoaded || (fencers.length === 0 && aliasFencers.length === 0)) return
    fencerTab = startTab(birthWait, aliasWait)
    birthFilter = startBirthYearFilter(fencers, origins)
    started = true
  })

  onMount(() => {
    void loadExtras()
  })

  function message(e: unknown): string {
    return e instanceof Error ? e.message : String(e)
  }

  async function loadExtras() {
    try {
      const made = await api.fetchFencersMadeByIngest()
      origins = Object.fromEntries(made.map((m) => [m.id_fencer, {
        event: m.txt_event_code, date: m.dt_made, waits: m.bool_waits === true, results: m.jsonb_results ?? [],
      }]))
      deleted = await api.fetchDeletedFencers()
      if (isCert) await loadSendStates()
    } catch (e: unknown) {
      viewError = message(e)
    } finally {
      extrasLoaded = true
    }
  }

  async function loadSendStates() {
    const rows = await api.fetchFencerSendStates()
    sendStates = Object.fromEntries(rows.map((r) => [r.id_fencer, r]))
  }

  function selectTab(tab: FencerTab) {
    fencerTab = tab
    if (tab === 'aliases') void reloadAliases()
  }

  function describe(f: FencerListItem): string {
    const kind = f.bool_birth_year_estimated ? t('birth_year_filter_estimated') : t('birth_year_filter_confirmed')
    return `${f.txt_surname} ${f.txt_first_name} · ${f.int_birth_year ?? '—'} ${kind.toLowerCase()} · #${f.id_fencer}`
  }

  // D13 A: each save of a fencer on CERT starts "fencer to PROD". The saves of
  // one click come together, so they start one run.
  async function saved(write: Promise<void> | void, id: number) {
    try {
      await write
    } catch {
      return // App shows the error of the write; nothing is sent.
    }
    if (!isCert) return
    clearTimeout(timers.get(id))
    timers.set(id, setTimeout(() => { timers.delete(id); void send(id, api.recordFencerSave) }, sendDelayMs))
  }

  // The page writes no action and no payload: the database records them
  // (a save here; a merge, a delete and a take-back in their own functions).
  async function send(id: number, record: (id: number) => Promise<void>) {
    try {
      await record(id)
      await api.sendFencerToProd(id)
      await loadSendStates()
    } catch (e: unknown) {
      viewError = message(e)
    }
  }

  async function dispatchOnly(id: number) {
    // The database recorded the send (merge, delete, take-back); start the run.
    if (!isCert) return
    try {
      await api.sendFencerToProd(id)
      await loadSendStates()
    } catch (e: unknown) {
      viewError = message(e)
    }
  }

  async function sendAgain(id: number) {
    await send(id, api.restartFencerSend)
  }

  async function picked(id: number) {
    const what = searchFor
    searchFor = null
    if (what === 'transfer' && transferAlias) {
      const { fromId, alias } = transferAlias
      transferAlias = null
      try {
        await api.transferFencerAlias(fromId, id, alias)
        await reloadAliases()
      } catch (e: unknown) {
        viewError = message(e)
      }
      return
    }
    if (what !== 'merge' || !mergeFrom) return
    const dup = mergeFrom
    const survivor = fencers.find((f) => f.id_fencer === id)
    if (!survivor) return
    const results = (await onfetchhistory(dup.id_fencer).catch(() => [])).length
    confirm = {
      action: 'MERGE',
      rows: [
        [t('fencer_merge_goes'), describe(dup)],
        [t('fencer_merge_stays'), describe(survivor)],
        [t('fencer_merge_moves'), t('fencer_results_count', { count: results })],
        [t('fencer_merge_alias'), `${dup.txt_surname} ${dup.txt_first_name}`],
      ],
      run: async () => {
        await api.adminMergeFencers(survivor.id_fencer, dup.id_fencer)
        await reloadFencers()
        await dispatchOnly(survivor.id_fencer)
      },
    }
  }

  async function askDelete(f: FencerListItem) {
    const results = (await onfetchhistory(f.id_fencer).catch(() => [])).length
    const o = origins[f.id_fencer]
    confirm = {
      action: 'DELETE',
      rows: [
        [t('fencer_delete_who'), describe(f)],
        [t('fencer_delete_made_by'), o ? `${o.event} (${o.date})` : '—'],
        [t('fencer_delete_also'), t('fencer_results_count', { count: results })],
      ],
      run: async () => {
        await api.deleteIngestFencer(f.id_fencer)
        await reloadFencers()
        deleted = await api.fetchDeletedFencers()
        await dispatchOnly(f.id_fencer)
      },
    }
  }

  async function confirmed() {
    if (!confirm) return
    busy = true
    try {
      await confirm.run()
      confirm = null
    } catch (e: unknown) {
      viewError = message(e)
    } finally {
      busy = false
    }
  }

  async function allowAgain(idDeleted: number) {
    const d = deleted.find((x) => x.id_fencer_deleted === idDeleted)
    try {
      await api.allowDeletedFencer(idDeleted)
      deleted = await api.fetchDeletedFencers()
      if (d) await dispatchOnly(d.id_fencer)
    } catch (e: unknown) {
      viewError = message(e)
    }
  }
</script>

<style>
  .fencer-tabs { padding: 0 16px; position: sticky; top: 0; background: #fff; z-index: 10; border-bottom: 1px solid #eee; }
  .fencer-count { font-size: 14px; font-weight: 600; color: #555; display: block; padding-top: 8px; margin-bottom: 8px; }
  .tab-bar { display: flex; gap: 0; border-bottom: 2px solid #dee2e6; }
  .tab-btn { padding: 8px 16px; border: none; background: none; font-size: 13px; font-weight: 600; color: #888; cursor: pointer; border-bottom: 2px solid transparent; margin-bottom: -2px; }
  .tab-btn:hover { color: #555; }
  .tab-btn.active { color: #4a90d9; border-bottom-color: #4a90d9; }
  .tab-count { display: inline-block; min-width: 18px; padding: 1px 6px; margin-left: 4px; border-radius: 10px; background: #fff3cd; color: #856404; font-size: 11px; text-align: center; }
  .error-banner { margin: 8px 16px; padding: 8px 12px; background: #fff0f0; border: 1px solid #fcc; border-radius: 4px; color: #c33; font-size: 13px; }
</style>
