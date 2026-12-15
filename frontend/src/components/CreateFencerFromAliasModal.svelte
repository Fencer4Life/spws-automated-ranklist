<!--
  Phase 5.5 (ADR-058+059) — modal form for "Create new fencer from alias".

  Replaces the four sequential window.prompt() calls in App.svelte's
  handleAliasCreate. Prepopulated from the alias's staging context:
    surname / first name parsed from the scraped alias string,
    BY suggested from (categoryHint, seasonEndYear) via estimateBirthYear.

  ADR-129 release 2 (S6): the one form to make a fencer, with FencerFormFields.
  (CreateFencerModal, which nothing used, is gone.) Before that, the two key
  additions are:
    1. BY suggestion from V-cat × season (renders an inline hint).
    2. Stricter validation (BY required, in [1900, 2030]).

  Plan-test-ID 5.2 (frontend/tests/CreateFencerFromAliasModal.test.ts).
-->

{#if open}
  <div class="modal-overlay" role="presentation" onclick={() => { onclose() }}>
    <div data-field="create-fencer-from-alias-modal" class="modal-box" role="dialog" {@attach holdMove} aria-modal="true" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <div class="modal-header">
        <h3>{t('fencer_create_title')}</h3>
        <button class="close-btn" onclick={() => { onclose() }}>&times;</button>
      </div>

      <div class="scraped-info">
        <span class="label">Alias:</span>
        <span class="scraped-name">{alias}</span>
        {#if effectiveCategoryHint}
          <span class="ctx-pill" data-field="ctx-pill">{effectiveCategoryHint}{seasonEndYear ? ` · ${seasonEndYear}` : ''}</span>
        {/if}
      </div>

      {#if sourceBracketUrl}
        <div class="source-bracket-row">
          <span class="label">{t('fencer_source_bracket')}</span>
          <a
            data-field="source-bracket-link"
            href={sourceBracketUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            {t('fencer_verify_ftl')}
          </a>
        </div>
      {/if}

      <div class="form-body">
        <FencerFormFields
          bind:surname
          bind:firstName
          bind:gender
          bind:birthYear={birthYearInput}
          bind:estimated
          {estimate}
          category={effectiveCategoryHint}
          {seasonEndYear}
        />
      </div>

      <div class="modal-footer">
        <button class="cancel-btn" onclick={() => { onclose() }}>{t('import_cancel')}</button>
        <button
          data-field="confirm-btn"
          class="confirm-btn"
          disabled={!isValid}
          onclick={() => { handleConfirm() }}
        >
          {t('fencer_create_do')}
        </button>
      </div>
    </div>
  </div>
{/if}

<script lang="ts">
  // ADR-127: an open window holds the move to a new release (versionGuard.ts).
  import { holdMove } from '../lib/versionGuard'
  import { estimateBirthYear } from '../lib/birthYearEstimate'
  import { birthYearRange, inRange } from '../lib/birthYearRange'
  import { t } from '../lib/locale.svelte'
  import FencerFormFields from './FencerFormFields.svelte'

  type GenderType = 'M' | 'F'

  export interface NewFencerData {
    txt_surname: string
    txt_first_name: string
    int_birth_year: number
    enum_gender: GenderType
    // ADR-129 release 2 (S6): the one form has the accuracy of the year.
    bool_birth_year_estimated: boolean
  }

  let {
    open = false,
    alias = '',
    fromFencerId = 0,
    categoryHint = null as string | null,
    sourceCategoryHint = null as string | null,
    seasonEndYear = null as number | null,
    sourceBracketUrl = null as string | null,
    onconfirm = (_data: NewFencerData) => {},
    onclose = () => {},
  }: {
    open?: boolean
    alias?: string
    fromFencerId?: number
    categoryHint?: string | null
    sourceCategoryHint?: string | null
    seasonEndYear?: number | null
    sourceBracketUrl?: string | null
    onconfirm?: (data: NewFencerData) => void
    onclose?: () => void
  } = $props()

  // 5.18.5 — prefer source-bracket V-cat (parsed.category_hint at ingestion)
  // over destination V-cat (where stage 7 placed the row). For wrong-match
  // misroutes the destination is wrong; the source is what the operator
  // actually wants for BY pre-fill. Falls back to destination when source
  // is null (joint-pool source bracket, V-cat unknown until stage 7).
  const effectiveCategoryHint = $derived(sourceCategoryHint ?? categoryHint)

  let surname = $state('')
  let firstName = $state('')
  let gender: GenderType = $state('M')
  let birthYearInput: number | undefined = $state(undefined as number | undefined)
  let estimated = $state(true)

  // Computed BY suggestion based on alias staging context (source-preferred).
  const estimate = $derived(estimateBirthYear(effectiveCategoryHint, seasonEndYear))

  // Reset form whenever the modal opens with new context.
  $effect(() => {
    if (open) {
      const spaceIdx = alias.indexOf(' ')
      surname = spaceIdx > 0 ? alias.substring(0, spaceIdx) : alias
      firstName = spaceIdx > 0 ? alias.substring(spaceIdx + 1) : ''
      gender = 'M'
      birthYearInput = estimate ? estimate.suggested : undefined
      estimated = true
    }
  })

  // Confirm button gating: a surname, a first name, and a year in the
  // registration range of FR-182 (ADR-129 release 2, S6: the rule of the database).
  const isValid = $derived(
    !!surname.trim() &&
    !!firstName.trim() &&
    Number.isFinite(birthYearInput) &&
    inRange(birthYearInput, birthYearRange(seasonEndYear)),
  )

  function handleConfirm() {
    onconfirm({
      txt_surname: surname.trim(),
      txt_first_name: firstName.trim(),
      int_birth_year: birthYearInput as number,
      enum_gender: gender,
      bool_birth_year_estimated: estimated,
    })
  }
</script>

<style>
  .modal-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.5);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
  }
  .modal-box {
    background: #fff;
    border-radius: 8px;
    width: 460px;
    max-width: 95vw;
    box-shadow: 0 4px 24px rgba(0, 0, 0, 0.15);
  }
  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px 20px;
    border-bottom: 1px solid #e0e0e0;
  }
  .modal-header h3 {
    margin: 0;
    font-size: 16px;
    color: #333;
  }
  .close-btn {
    border: none;
    background: none;
    font-size: 22px;
    cursor: pointer;
    color: #666;
    padding: 0 4px;
  }
  .scraped-info {
    padding: 14px 20px;
    background: #f8f9fa;
    display: flex;
    gap: 8px;
    align-items: center;
    flex-wrap: wrap;
  }
  .label {
    font-size: 13px;
    color: #666;
  }
  .scraped-name {
    font-weight: 600;
    font-size: 14px;
    color: #333;
    flex: 1;
  }
  .ctx-pill {
    font-size: 11px;
    background: #ffeac4;
    color: #b07d2b;
    padding: 2px 8px;
    border-radius: 11px;
    font-weight: 600;
  }
  .source-bracket-row {
    padding: 8px 20px;
    background: #f0f7ff;
    display: flex;
    gap: 8px;
    align-items: center;
    font-size: 12px;
    border-bottom: 1px solid #d8e8f5;
  }
  .source-bracket-row a {
    color: #0969da;
    text-decoration: none;
    font-weight: 500;
  }
  .source-bracket-row a:hover {
    text-decoration: underline;
  }
  .form-body {
    padding: 16px 20px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  /* The fields and their styles are in FencerFormFields.svelte (ADR-129 release 2, S6). */
  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
    padding: 14px 20px;
    border-top: 1px solid #e0e0e0;
  }
  .cancel-btn {
    padding: 8px 18px;
    border: 1px solid #ccc;
    border-radius: 4px;
    background: #fff;
    color: #555;
    font-size: 14px;
    cursor: pointer;
  }
  .confirm-btn {
    padding: 8px 18px;
    border: none;
    border-radius: 4px;
    background: #1a7f37;
    color: #fff;
    font-size: 14px;
    cursor: pointer;
    font-weight: 600;
  }
  .confirm-btn:disabled {
    background: #b8d4be;
    cursor: not-allowed;
  }
</style>
