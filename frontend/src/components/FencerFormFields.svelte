<!--
  ADR-129 release 2 (S6, C5; the sheet approved on 15 Dec 2026): the one set of
  fields that makes a fencer. The window of the tab "Aliasy" and the row form of
  the tab "Dopasowania" both use it. The year is checked against the registration
  range of FR-182, the rule that the fencers table applies.
-->
<div class="fencer-form-fields">
  <div class="field-row">
    <label class="form-field">
      <span class="field-label">{t('identity_surname')}</span>
      <input data-field="surname-input" type="text" class="field-input surname" value={surname}
        oninput={(e) => { surname = (e.currentTarget as HTMLInputElement).value.toUpperCase() }} />
    </label>
    <label class="form-field">
      <span class="field-label">{t('identity_first_name')}</span>
      <input data-field="first-name-input" type="text" class="field-input" bind:value={firstName} />
    </label>
  </div>
  <div class="field-row">
    <label class="form-field">
      <span class="field-label">{t('identity_gender')}</span>
      <select data-field="gender-select" class="field-input" class:gender-mismatch-select={genderWarning} bind:value={gender}>
        <option value="M">M</option>
        <option value="F">F</option>
      </select>
      {#if genderWarning}
        <span class="mismatch-warn">⚠ {genderWarning}</span>
      {/if}
    </label>
    <label class="form-field">
      <span class="field-label">{t('identity_birth_year')}</span>
      <input data-field="birth-year-input" type="number" class="field-input" bind:value={birthYear} placeholder="e.g. 1970" />
      {#if estimate && category}
        <span data-field="by-hint" class="hint">
          {t('fencer_create_hint', { year: estimate.suggested, category, min: estimate.range[0], max: estimate.range[1] })}
        </span>
      {/if}
    </label>
    <label class="form-field">
      <span class="field-label">{t('identity_birth_year_type')}</span>
      <select data-field="birth-year-estimated" class="field-input" bind:value={estimated}>
        <option value={false}>{t('identity_birth_year_exact')}</option>
        <option value={true}>{t('identity_birth_year_estimated')}</option>
      </select>
    </label>
  </div>
  {#if outOfRange}
    <div data-field="birth-year-range" class="warning-box">
      {t('reg_year_out_of_range', { min: range.min, max: range.max })}
    </div>
  {/if}
</div>

<script lang="ts">
  import { t } from '../lib/locale.svelte'
  import { birthYearRange, inRange } from '../lib/birthYearRange'
  import type { BirthYearEstimate } from '../lib/birthYearEstimate'

  let {
    surname = $bindable(''),
    firstName = $bindable(''),
    gender = $bindable('M' as 'M' | 'F'),
    birthYear = $bindable(undefined as number | undefined),
    estimated = $bindable(true),
    estimate = null as BirthYearEstimate | null,
    category = null as string | null,
    seasonEndYear = null as number | null,
    genderWarning = '',
  }: {
    surname?: string
    firstName?: string
    gender?: 'M' | 'F'
    birthYear?: number | undefined
    estimated?: boolean
    estimate?: BirthYearEstimate | null
    category?: string | null
    seasonEndYear?: number | null
    genderWarning?: string
  } = $props()

  let range = $derived(birthYearRange(seasonEndYear))
  let outOfRange = $derived(birthYear != null && String(birthYear).length === 4 && !inRange(birthYear, range))
</script>

<style>
  .fencer-form-fields { display: flex; flex-direction: column; gap: 8px; }
  .field-row { display: flex; gap: 12px; }
  .form-field { flex: 1; display: flex; flex-direction: column; gap: 4px; }
  .field-label { font-size: 12px; font-weight: 600; color: #555; }
  .field-input { padding: 7px 10px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }
  .surname { font-weight: 600; }
  .hint { font-size: 12px; color: #a07400; font-style: italic; }
  .warning-box { padding: 8px 12px; background: #fff3cd; border: 1px solid #ffc107; border-radius: 4px; font-size: 12px; color: #856404; }
  .mismatch-warn { font-size: 11px; color: #c33; }
  .gender-mismatch-select { border-color: #c33; }
  @media (max-width: 640px) { .field-row { flex-direction: column; gap: 8px; } }
</style>
