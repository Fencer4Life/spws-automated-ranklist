<!-- ADR-126: the telemetry root of the registration form. It stays for each step. display:contents adds no box. -->
<div style="display:contents" {@attach telemetry('registration', tmPlace)}>
<svelte:boundary onerror={() => renderError('registration')}>
{#if step === 'list' && event}
  <!-- The roster REPLACES the card rather than nesting inside it: EntryList
       renders its own full .el-card with its own header and LangToggle, so
       nesting would stack two headers and two language toggles. Crucially
       RegistrationForm itself is never unmounted, which is what keeps the
       payment step's $derived transfer details alive.

       The × means "leave this list" on both hosts, but the destination differs
       because the hosts do. In the modal `onclose` dismisses the whole modal to
       the calendar. Standalone there is no parent to dismiss to, so it falls
       back to the same step the back button returns to — deliberately the same
       action as back, because the corner × is what people reach for and its
       absence read as a missing control rather than a considered omission. -->
  <EntryList
    eventId={event.id_event}
    onback={backFromList}
    backLabel={listReturnStep === 'payment' ? t('reg_back_to_payment') : t('reg_back')}
    onclose={onclose ?? backFromList}
    tmPlace="form"
  />
{:else}
<div class="reg-card">
  <div class="reg-top">
    <div class="reg-title-block">
      {#if event}<div class="reg-evt-name">{event.txt_name}</div>{/if}
    </div>
    <div class="reg-top-actions">
      <LangToggle />
      {#if onclose}
        <button data-tm="close" class="reg-close" onclick={onclose} aria-label="Close">&times;</button>
      {/if}
    </div>
  </div>

  {#if step === 'loading'}
    <p class="reg-muted">…</p>
  {:else if step === 'not_found'}
    <p class="reg-muted">{t('reg_event_not_found')}</p>
  {:else if step === 'external'}
    <p class="reg-muted">{t('reg_external_registration_note')}</p>
    {#if event?.url_registration}
      <a data-tm="external-registration-link" class="reg-btn" href={event.url_registration} target="_blank" rel="noopener">{t('reg_external_registration_link')} &rarr;</a>
    {/if}
  {:else if step === 'expired'}
    <p class="reg-muted">{t('reg_status_expired')}</p>
  {:else if step === 'closed'}
    <p class="reg-muted">{t('reg_status_closed')}</p>
    <p class="reg-muted">{t('reg_status_closed_note')}</p>
    <button data-tm="entry-list-link" class="reg-btn" onclick={openList}>{t('reg_entry_list_link')} &rarr;</button>
  {:else if step === 'identity'}
    <p class="reg-stepline">{isEditing ? t('reg_edit_title') : t('reg_step1_title')}</p>
    {#if isEditing}
      <p class="reg-edit-notice">{t('reg_edit_notice')}</p>
    {/if}

    <div class="reg-grid2">
      <div class="reg-fld">
        <label class="reg-lbl" for="reg-surname">{t('reg_surname')}</label>
        <!-- FR-167: no text-transform here. onSurnameInput already writes the
             capitals, and a title must show in its own form („Dr. KOVÁCS”).
             FR-173: the box carries the name list (NameSuggest owns the input). -->
        <NameSuggest value={surname} eventId={event?.id_event ?? null} oninput={onSurnameInput} onblur={writeNameForm} onpick={onPickSuggestion} />
      </div>
      <label class="reg-fld">
        <span class="reg-lbl">{t('reg_first_name')}</span>
        <input data-tm="first-name" name="firstName" autocomplete="given-name" bind:value={firstName} onblur={writeNameForm} />
      </label>
      <label class="reg-fld">
        <span class="reg-lbl">{t('reg_gender')}</span>
        <select data-tm="gender" name="gender" bind:value={gender}>
          <option value="" disabled>{t('reg_gender_choose')}</option>
          <option value="M">{t('reg_gender_m')}</option>
          <option value="F">{t('reg_gender_f')}</option>
        </select>
      </label>
      <div class="reg-fld">
        <YearPicker bind:this={yearPicker} bind:year={birthYear} range={yearRange} {vcat} hintDecade={yearHintDecade} />
      </div>
    </div>

    <div class="reg-fld">
      <CountryPicker bind:code={country} />
    </div>

    <p class="reg-lbl reg-weapon-heading">{t('reg_weapon_choose')}</p>
    <div class="reg-grid3">
      {#each (['EPEE', 'FOIL', 'SABRE'] as const) as w}
        <label class="reg-wrow">
          <input data-tm="weapons" type="checkbox" value={w} checked={weapons.includes(w)} onchange={() => toggleWeapon(w)} />
          <span>{weaponLabel(w)} {#if weapons.includes(w) && vcat}<span class="reg-wcat">&middot; {vcat}</span>{/if}</span>
        </label>
      {/each}
    </div>

    <div class="reg-catrow">
      <span class="reg-lbl">{t('reg_category_computed')}</span>
      <span class="reg-chip">{vcat ?? '—'}</span>
    </div>

    <label class="reg-fld">
      <span class="reg-lbl">{t('reg_club_optional')}</span>
      <ClubSuggest bind:clubId bind:clubName={club} {country} />
    </label>

    <div class="reg-feebar">
      <div>
        <span class="reg-lbl">{t('reg_entry_fee')}</span><br />
        <span class="reg-muted">{t('reg_weapons_count', { n: weapons.length })}</span>
      </div>
      <div class="reg-feeval">{fee != null ? `${fee} ${currency}` : '—'}</div>
    </div>

    <p class="reg-muted reg-by-note">{t('reg_by_visibility_note')}</p>

    <div class="reg-end">
      <button data-tm="identity-continue" class="reg-btn reg-continue" disabled={!canContinue} onclick={submitIdentity}>{isEditing ? t('reg_save_changes') : t('reg_continue')}</button>
    </div>
  {:else if step === 'identity_check'}
    <!-- Reached only when the exact-tuple lookup missed. Each branch asks one
         question and offers a way out that believes the fencer. -->
    {#if identityPrompt === 'swap' && identityCandidates[0]}
      <p class="reg-rodo-heading">{t('reg_swap_title')}</p>
      <div class="reg-idcheck">
        <p class="reg-stepline">{t('reg_swap_intro')}</p>
        <p class="reg-idname">{identityCandidates[0].surname.toUpperCase()} {identityCandidates[0].firstName}</p>
        <p class="reg-muted">{t('reg_swap_typed', { typed: `${surname} ${firstName}` })}</p>
      </div>
      <div class="reg-end reg-idactions">
        <button data-tm="check-accept-swap" class="reg-btn reg-continue reg-id-accept" onclick={acceptSwap}>{t('reg_swap_accept')}</button>
        <button data-tm="check-keep-typed" class="reg-btn reg-id-keep" onclick={keepAsTyped}>{t('reg_swap_keep')}</button>
      </div>
    {:else if identityPrompt === 'birth_year'}
      <p class="reg-rodo-heading">{t('reg_by_title')}</p>
      <!-- Every candidate, never just the first. Where two fencers share a
           name, this list is the only safe resolution: the person reading it
           is the one who knows which of them they are. -->
      {#each identityCandidates as c (c.idFencer)}
        <div class="reg-idcheck">
          <p class="reg-idname">
            {t('reg_by_candidate', {
              name: `${c.surname.toUpperCase()} ${c.firstName}`,
              year: c.birthYear ?? '—',
            })}
          </p>
          <p class="reg-muted">{t('reg_by_declared', { year: birthYear ?? '' })}</p>
          <div class="reg-end reg-idactions">
            <button data-tm="check-year-adopt" class="reg-btn reg-continue reg-id-adopt" onclick={() => answerBirthYear(c, 'ADOPT_DECLARED')}>
              {t('reg_by_adopt', { year: birthYear ?? '' })}
            </button>
            <!-- Only when that candidate HAS a year to copy. fn_confirm_
                 registration_identity raises on FIX_REGISTRATION against a
                 NULL birth year, and a raise here strands a real entrant
                 mid-registration. Adopting the declared year is the answer
                 that fits a candidate we hold without one. -->
            {#if c.birthYear != null}
              <button data-tm="check-year-fix" class="reg-btn reg-id-fix" onclick={() => answerBirthYear(c, 'FIX_REGISTRATION')}>
                {t('reg_by_fix')}
              </button>
            {/if}
          </div>
        </div>
      {/each}
      <div class="reg-end reg-idactions">
        <button data-tm="check-year-other-person" class="reg-btn reg-id-other" onclick={() => answerBirthYear(identityCandidates[0], 'DIFFERENT_PERSON')}>
          {t('reg_by_other')}
        </button>
      </div>
    {:else if identityPrompt === 'reversed'}
      <!-- FR-167: a newcomer whose surname is a known given name and whose
           given name is not. Asked once; either answer is believed. -->
      <p class="reg-rodo-heading">{t('reg_reversed_title')}</p>
      <div class="reg-idcheck">
        <p class="reg-stepline">
          {t('reg_reversed_intro', {
            given: canonicalGivenName(surnameWithoutTitle(surname)),
            surname: canonicalGivenName(firstName),
          })}
        </p>
        <p class="reg-idname">{swappedNames().surname} {swappedNames().firstName}</p>
      </div>
      <div class="reg-end reg-idactions">
        <button data-tm="check-reversed-swap" class="reg-btn reg-continue reg-id-reversed-swap" onclick={swapNewPerson}>{t('reg_reversed_swap')}</button>
        <button data-tm="check-reversed-keep" class="reg-btn reg-id-reversed-keep" onclick={confirmNewPerson}>{t('reg_reversed_keep')}</button>
      </div>
    {:else if identityPrompt === 'new_person'}
      <p class="reg-rodo-heading">{t('reg_new_title')}</p>
      <div class="reg-idcheck">
        <p class="reg-stepline">{t('reg_new_intro')}</p>
        <p class="reg-idname">{surname} {firstName}</p>
      </div>
      <div class="reg-end reg-idactions">
        <button data-tm="check-new-confirm" class="reg-btn reg-continue reg-id-confirm" onclick={confirmNewPerson}>{t('reg_new_confirm')}</button>
        <button data-tm="check-new-swap" class="reg-btn reg-id-swap" onclick={swapNewPerson}>{t('reg_new_swap')}</button>
        <button data-tm="check-new-fix" class="reg-btn reg-id-fix-name" onclick={backToNameBoxes}>{t('reg_new_fix')}</button>
      </div>
    {/if}
  {:else if step === 'rodo'}
    {#if isNewFencer}
      <div class="reg-notice">{t('reg_new_fencer_notice')}</div>
    {/if}
    {#if duplicateWarning}
      <div class="reg-notice">{t('reg_duplicate_warning')}</div>
    {/if}
    <p class="reg-rodo-heading">{t('reg_rodo_title')}</p>
    <p class="reg-stepline">{t('reg_rodo_controller')}</p>
    <div class="reg-panel">
      <p class="reg-panel-title">{t('reg_rodo_basis_title')}</p>
      <div class="reg-brow"><span>{t('reg_rodo_basis_identity')}</span><span class="reg-basis">{t('reg_rodo_basis_identity_law')}</span></div>
      <div class="reg-brow"><span>{t('reg_rodo_basis_weapon')}</span><span class="reg-basis">{t('reg_rodo_basis_weapon_law')}</span></div>
      <div class="reg-brow"><span>{t('reg_rodo_basis_email')}</span><span class="reg-basis">{t('reg_rodo_basis_email_law')}</span></div>
      <div class="reg-brow"><span>{t('reg_rodo_basis_club')}</span><span class="reg-basis">{t('reg_rodo_basis_club_law')}</span></div>
      <div class="reg-brow"><span>{t('reg_rodo_basis_country')}</span><span class="reg-basis">{t('reg_rodo_basis_country_law')}</span></div>
    </div>
    <p class="reg-muted">{t('reg_rodo_retention_note')}</p>
    <p class="reg-muted">{t('reg_rodo_by_note')}</p>
    <p class="reg-muted">{t('reg_rodo_country_note')}</p>
    <p class="reg-muted reg-counts-note">{t('reg_rodo_counts_note')}</p>
    <p class="reg-lbl">{t('reg_rodo_rights_title')}</p>
    <div class="reg-rights">
      <span class="reg-rchip">{t('reg_rodo_right_access')}</span>
      <span class="reg-rchip">{t('reg_rodo_right_rectify')}</span>
      <span class="reg-rchip">{t('reg_rodo_right_erase')}</span>
      <span class="reg-rchip">{t('reg_rodo_right_object')}</span>
    </div>
    <label class="reg-ack">
      <input data-tm="consent"
        type="checkbox"
        class="reg-rodo-checkbox"
        class:reg-invalid={consentInvalid}
        bind:checked={consentChecked}
        onchange={() => {
          if (consentChecked) consentInvalid = false
        }}
      />
      <span>{t('reg_rodo_accept_label')}</span>
    </label>
    <p class="reg-muted">{t('reg_rodo_legitimate_note')}</p>
    {#if submitError}
      <div class="reg-error">
        {yearRefused ? t('reg_year_out_of_range', { min: yearRange.min, max: yearRange.max }) : t('reg_submit_error')}
      </div>
    {/if}
    <div class="reg-end reg-end-split">
      <button data-tm="consent-back" class="reg-back" onclick={backToIdentity}>&larr; {t('reg_back')}</button>
      <button data-tm="consent-send" class="reg-btn reg-rodo-accept" class:reg-btn-inactive={!consentChecked} disabled={submitting} onclick={acceptRodo}>
        {submitting ? t('reg_submitting') : t('reg_rodo_accept_button')}
      </button>
    </div>
  {:else if step === 'payment'}
    <p class="reg-ok">{t('reg_payment_confirmed')}</p>
    <div class="reg-panel">
      <div class="reg-phead">
        <span class="reg-panel-title">{t('reg_payment_details_title')}</span>
        <button data-tm="copy-all" class="reg-cp" onclick={copyAll}>{copiedField === 'all' ? t('reg_copied') : t('reg_copy_all')}</button>
      </div>
      <div class="reg-prow"><span class="reg-pk">{t('reg_payee_label')}</span><span class="reg-pv">{effectivePayee}</span><button data-tm="copy-payee" class="reg-cp" onclick={() => copy('payee', effectivePayee)}>{copiedField === 'payee' ? t('reg_copied') : '⧉'}</button></div>
      <div class="reg-prow"><span class="reg-pk">{t('reg_iban_label')}</span><span class="reg-pv">{effectiveIban}</span><button data-tm="copy-account" class="reg-cp" onclick={() => copy('iban', effectiveIban)}>{copiedField === 'iban' ? t('reg_copied') : '⧉'}</button></div>
      <div class="reg-prow"><span class="reg-pk">{t('reg_title_label')}</span><span class="reg-pv">{title}</span><button data-tm="copy-title" class="reg-cp" onclick={() => copy('title', title)}>{copiedField === 'title' ? t('reg_copied') : '⧉'}</button></div>
      <div class="reg-prow"><span class="reg-pk">{t('reg_amount_label')}</span><span class="reg-pv">{fee != null ? `${fee} ${currency}` : '—'}</span><button data-tm="copy-amount" class="reg-cp" onclick={() => copy('amount', `${fee} ${currency}`)}>{copiedField === 'amount' ? t('reg_copied') : '⧉'}</button></div>
    </div>
    <p class="reg-muted">
      {paymentDeadline ? t('reg_payment_deadline_note', { date: paymentDeadline }) : t('reg_payment_deadline_note_generic')}
    </p>
    <div class="reg-payment-actions">
      <button data-tm="edit-entry" class="reg-btn reg-edit" onclick={editEntry}>{t('reg_edit')}</button>
      <button data-tm="entry-list-link" class="reg-entry-list-link" onclick={openList}>{t('reg_entry_list_link')} &rarr;</button>
    </div>
  {/if}
</div>
{/if}
</svelte:boundary>
</div>

<script lang="ts">
  import { holdUpgrade } from '../lib/versionGuard'
  import { telemetry, renderError, step as telemetryStep } from '../lib/telemetry/attach'
  import { t, getLocale } from '../lib/locale.svelte'
  import LangToggle from './LangToggle.svelte'
  import EntryList from './EntryList.svelte'
  import {
    fetchEventForRegistration,
    matchRegistrationFencer,
    fetchIdentityCandidates,
    confirmRegistrationIdentity,
    createRegistration,
    updateRegistration,
    fetchEntryList,
    checkRegistrationName,
    setRegistrationNameSource,
  } from '../lib/api'
  import { canonicalGivenName, normaliseNames, surnameWithoutTitle } from '../lib/registrationName'
  import { newEditToken } from '../lib/editToken'
  import { birthYearToVcat } from '../lib/birthYearEstimate'
  import { birthYearRange, inRange, isYearRefusal, vcatDecade } from '../lib/birthYearRange'
  import YearPicker from './YearPicker.svelte'
  import CountryPicker from './CountryPicker.svelte'
  import NameSuggest from './NameSuggest.svelte'
  import ClubSuggest from './ClubSuggest.svelte'
  import { DEFAULT_COUNTRY, isFencingCountry } from '../lib/fencingCountries'
  import { WEAPON_PL } from '../lib/orgPayment'
  import type {
    RegistrationEventInfo,
    GenderType,
    WeaponType,
    IdentityCandidate,
    IdentityAction,
    NameSource,
    NameSuggestion,
  } from '../lib/types'

  // v1.1 (2026-09-13, ADR-079 open item 2): the club field is now actually
  // stored, which reverses what v1.0's RODO text told the fencer about it —
  // a genuine text change, not a silent schema addition.
  // v1.2 (FR-169, D3): the consent screen names the country as a public detail.
  // v1.3 (ADR-126, D8): the consent screen has one sentence about the anonymous
  // counts of the Telemetry module. A count is not personal data (ADR-078).
  // v1.4 (FR-195, R1 = A, 19 Dec 2026): the entry stays as the record of the
  // event; the text no longer says that we delete it (ADR-078 amendment).
  // v1.5 (FR-199, D6 = A, 20 Dec 2026): the club line names the public results
  // of the event. The seed files take the club only from an entry with this
  // version or a later one (fn_consent_version_at_least).
  const CONSENT_VERSION = 'v1.5'

  let {
    eventCode = '',
    // Empty (the default on every current call site — CalendarView passes no
    // payment props at all) falls back to the shared association details, so
    // the in-app modal shows the same account number as the standalone page.
    payee = '',
    iban = '',
    onclose,
    tmPlace = 'page',
  }: {
    // ADR-126 F1 A: where the form opens: page, or calendar (RegistrationModal).
    tmPlace?: string
    eventCode?: string
    payee?: string
    iban?: string
    // Modal-embed (RegistrationModal, opened from CalendarView) — when
    // provided, renders a close (×) affordance and routes the entry-list
    // link through a view-switch callback instead of a page navigation.
    // Undefined on the standalone register.html page (nothing to close to).
    onclose?: () => void
  } = $props()

  // 'identity_check' sits between 'identity' and 'rodo' and is reached ONLY
  // when the exact-tuple lookup missed. Everyone it matches — 36 of PPW1's 43
  // on PROD — walks past it without knowing it exists.
  type Step = 'loading' | 'not_found' | 'external' | 'expired' | 'closed' | 'identity' | 'identity_check' | 'rodo' | 'payment' | 'list'
  let step = $state<Step>('loading')
  // ADR-126: one step count each time the form shows a step. `loading` is the
  // wait before the first step, and it gets no count.
  const TM_STEP: Record<Step, string | null> = {
    loading: null, not_found: 'not-found', external: 'external', expired: 'expired', closed: 'closed',
    identity: 'identity', identity_check: 'identity-check', rodo: 'consent', payment: 'payment', list: 'entry-list',
  }
  $effect(() => {
    const name = TM_STEP[step]
    if (name) telemetryStep(name, 'registration')
  })
  // Where the roster was opened from. Not hardcoded to 'payment': the closed
  // step carries the same affordance, and someone who arrived after the
  // deadline never reached a payment screen — back must not invent one.
  let listReturnStep = $state<Step>('payment')
  // Edit handle for this row, held for as long as this component lives and no
  // longer. Nothing is written to the device: localStorage bound the capability
  // to one origin and one device, so a fencer who registered on a phone could
  // not correct from a laptop. A returning fencer re-enters the tuple they
  // declared, which upserts onto their row and mints a fresh handle.
  let registrationId = $state<number | null>(null)
  let editToken = $state<string | null>(null)
  let isEditing = $state(false)
  let event = $state<RegistrationEventInfo | null>(null)

  let surname = $state('')
  let firstName = $state('')
  // No default. A pre-set 'M' was silently recorded for every woman who did
  // not touch the select, and that value feeds her sub-ranking category, the
  // public entry list and the FTL seed file — so it is declared, not guessed.
  let gender = $state<GenderType | ''>('')
  let birthYear = $state<number | null>(null)
  // FR-169: the declared fencing country, „Polska” pre-chosen (Q4 B).
  let country = $state(DEFAULT_COUNTRY)
  let weapons = $state<WeaponType[]>([])
  // FR-199: the text of the club box, and the club of the club table that the
  // box holds. Only a picked club gives an ID; the entry keeps no club text.
  let club = $state('')
  let clubId = $state<number | null>(null)
  let fencerId = $state<number | null>(null)
  let consentChecked = $state(false)
  let consentInvalid = $state(false)
  let copiedField = $state<string | null>(null)
  // True when the exact (surname, first name, BY) lookup found nobody. The
  // registration is still written, with id_fencer NULL — tbl_registration
  // carries the full declaration on its own and the FTL seed exporter already
  // handles unranked newcomers. tbl_fencer is never written (ADR-079 §1).
  let isNewFencer = $state(false)
  // Which prompt the resolution ladder landed on, and the candidates behind it.
  // 'none' is the overwhelmingly common outcome and renders nothing at all.
  type IdentityPrompt = 'none' | 'swap' | 'birth_year' | 'reversed' | 'new_person'
  let identityPrompt = $state<IdentityPrompt>('none')
  let identityCandidates = $state<IdentityCandidate[]>([])
  // The answer, held until the registration exists. The confirmation RPC is
  // authorised by that row's edit token, so it cannot be called from here —
  // acceptRodo() replays it once createRegistration has returned an id and a
  // token. Deliberate: a master-data write that needs the handle for a row the
  // caller just created is not reachable by a passing visitor.
  let pendingIdentity = $state<{ idFencer: number; action: IdentityAction } | null>(null)
  let submitting = $state(false)
  let submitError = $state(false)
  let duplicateWarning = $state(false)

  const seasonEndYear = $derived.by(() => {
    if (!event) return null
    const m = event.txt_season_code.match(/(\d{4})$/)
    return m ? parseInt(m[1], 10) : null
  })
  const vcat = $derived(birthYearToVcat(birthYear, seasonEndYear))
  // FR-168: only years that give a category, and not more than 120 years ago.
  const yearRange = $derived(birthYearRange(seasonEndYear))
  // The database refused the year (an old cached page): shown as the range line.
  let yearRefused = $state(false)

  // ADR-127: a move to a new release reloads the page and deletes what the
  // fencer typed. The form holds the move from the first typed character until
  // it sends the entry (the payment step); the move comes at the next check.
  const typingEntry = $derived(
    (step === 'identity' || step === 'identity_check' || step === 'rodo')
      && (surname !== '' || firstName !== '' || gender !== '' || birthYear !== null || weapons.length > 0 || club !== ''),
  )
  $effect(() => {
    if (typingEntry) return holdUpgrade()
  })
  const fee = $derived.by(() => {
    if (!event || weapons.length === 0) return null
    if (weapons.length === 1) return event.num_entry_fee
    if (weapons.length === 2) return event.num_entry_fee_2w
    return event.num_entry_fee_3w
  })
  const canContinue = $derived(
    surname.trim() !== '' && firstName.trim() !== '' && inRange(birthYear, yearRange) && weapons.length > 0 && gender !== '',
  )
  // Transfer note. The association asks for "Imię, Nazwisko, broń, kategoria
  // wiekowa" — first name FIRST, then weapons and the age category, which the
  // previous format (code + surname + first name) carried none of. The event
  // code is kept in front of it: several PPW rounds and a cup final share one
  // account, and without it a statement line cannot be attributed to a
  // competition.
  const title = $derived.by(() => {
    if (!event) return ''
    const parts = [
      event.txt_code,
      firstName.toUpperCase(),
      surname.toUpperCase(),
      weapons.map((w) => WEAPON_PL[w] ?? w).join('+'),
    ]
    if (vcat) parts.push(vcat)
    return parts.filter((p) => p !== '').join(' ')
  })
  // Resolved by vw_calendar — the event's override, else the organizer default.
  // The payee/iban props remain for a host that wants to force a value, but no
  // current caller sets them: register.html passed empty strings and the
  // calendar modal passed nothing, which is why every event showed the same
  // account until 2026-09-02.
  // The fee is quoted, copied and put in the transfer note in the event's own
  // currency. Null falls back to the association's home currency, which is what
  // the many events carrying no value already showed.
  const currency = $derived(event?.txt_entry_fee_currency?.trim() || 'PLN')

  const effectivePayee = $derived(payee || event?.txt_payee || '')
  const effectiveIban = $derived(iban || event?.txt_iban || '')

  // The date the payment note quotes. Deliberately the SAME expression the
  // D10 window guard in fn_create_registration enforces —
  // COALESCE(dt_registration_deadline, dt_start) — so the fencer is told the
  // date the system will actually stop accepting, not a separate hand-written
  // rule that can drift away from it.
  const paymentDeadline = $derived.by(() => {
    const iso = event?.dt_registration_deadline ?? event?.dt_start
    if (!iso) return null
    const d = new Date(`${iso}T00:00:00`)
    if (Number.isNaN(d.getTime())) return null
    return d.toLocaleDateString(getLocale() === 'pl' ? 'pl-PL' : 'en-GB', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    })
  })

  $effect(() => {
    const code = eventCode
    if (!code) {
      step = 'not_found'
      return
    }
    fetchEventForRegistration(code).then((ev) => {
      event = ev
      if (!ev) {
        step = 'not_found'
        return
      }
      if (!ev.bool_use_spws_registration) {
        step = 'external'
        return
      }
      const today = new Date().toISOString().slice(0, 10)
      if (ev.dt_end && today > ev.dt_end) {
        step = 'expired'
        return
      }
      const cutoff = ev.dt_registration_deadline ?? ev.dt_start
      if (cutoff && today > cutoff) {
        step = 'closed'
        return
      }
      step = 'identity'
    }).catch(() => {
      step = 'not_found'
    })
  })

  function weaponLabel(w: WeaponType): string {
    if (w === 'EPEE') return t('reg_weapon_epee')
    if (w === 'FOIL') return t('reg_weapon_foil')
    return t('reg_weapon_sabre')
  }

  function toggleWeapon(w: WeaponType) {
    weapons = weapons.includes(w) ? weapons.filter((x) => x !== w) : [...weapons, w]
  }

  function onSurnameInput(e: Event) {
    surname = (e.target as HTMLInputElement).value.toUpperCase()
  }

  // FR-167 — the name form, written when a name box is left and again on
  // „Dalej”: given name in title case, surname in capitals, any title moved in
  // front of the surname („szabó dr.” → „Dr.” before the surname).
  function writeNameForm() {
    const n = normaliseNames(surname, firstName)
    surname = n.surname
    firstName = n.firstName
  }

  // FR-173 — a pick from the name list under SURNAME. It fills the names (in
  // the same name form as typing), gender, country and an empty club box, and
  // moves to the year box with the grid on the category's decade. It NEVER
  // fills the year: every person gives their own, which is the only check on
  // an entry (the user's rule, D2). „Dalej” then runs today's check unchanged.
  let picked = $state<{ source: NameSource; surname: string; firstName: string } | null>(null)
  let yearHintDecade = $state<number | null>(null)
  let yearPicker = $state<{ focusBox: () => void } | null>(null)

  function onPickSuggestion(s: NameSuggestion) {
    const n = normaliseNames(s.surname, s.firstName)
    surname = n.surname
    firstName = n.firstName
    gender = s.gender
    if (s.country && isFencingCountry(s.country)) country = s.country
    // FR-199: the club of the person's newest entry is a start value. A box
    // that has a text or a club stays as it is.
    if (s.clubId != null && s.club && clubId == null && club.trim() === '') {
      clubId = s.clubId
      club = s.club
    }
    picked = { source: s.source, surname: n.surname, firstName: n.firstName }
    yearHintDecade = vcatDecade(s.vcat, seasonEndYear)
    yearPicker?.focusBox()
  }

  // The pick still stands only while both names are what it wrote.
  const nameSource = $derived<NameSource | 'TYPED'>(
    picked && picked.surname === surname && picked.firstName === firstName ? picked.source : 'TYPED',
  )

  // The two fields exchanged, a title staying in front of the new surname.
  function swappedNames(): { surname: string; firstName: string } {
    const bare = surnameWithoutTitle(surname)
    const titles = surname.slice(0, surname.length - bare.length).trim()
    return normaliseNames(`${titles} ${firstName}`, bare)
  }


  async function submitIdentity() {
    if (!canContinue) return
    submitError = false
    // Editing goes through a different RPC. fn_create_registration dedupes an
    // unmatched entrant BY the declared name and birth year, so re-submitting a
    // corrected spelling there would insert a SECOND row instead of fixing the
    // first. fn_update_registration writes by primary key, which is what makes
    // the name correctable. Consent is not re-collected: it was given at
    // submission and a typo fix is not a new consent event.
    if (isEditing && registrationId != null && editToken) {
      await saveEdit()
      return
    }
    // Normalise the declared identity once, here, rather than at each consumer.
    // canContinue already validates with .trim(), but the raw strings were what
    // got submitted — two of the first fourteen live PROD entries were stored as
    // "Gary " and "KUCIĘBA ". Trimming at this single funnel covers the match
    // lookup, the duplicate check, the transfer note and the RPC payload alike.
    // Not done in the input handler on purpose: that would stop the fencer from
    // typing the space inside a compound name. trg_trim_registration_names
    // closes the same gap in the database for callers that never see this form.
    // FR-167: trimming is part of the name form, which also collapses doubled
    // spaces, writes the given name's capitals and moves a title in front.
    writeNameForm()
    // A miss is no longer a dead end: it means "not in tbl_fencer yet", which
    // is the normal state for a newcomer or for someone correcting a birth
    // year we only ever estimated. Both continue to RODO and are written with
    // id_fencer NULL; final identity matching happens at ingestion (ADR-079 §3).
    let id: number | null = null
    try {
      id = await matchRegistrationFencer(surname, firstName, birthYear as number)
    } catch {
      // Treat a lookup failure as "no match" rather than blocking the entry.
      // The declaration is what matters; the link is an optimisation.
      id = null
    }
    fencerId = id
    isNewFencer = id == null

    // RUNG 1 — exactly one exact match. Today's behaviour, untouched: no
    // second lookup, no prompt, straight on to RODO. This is the path 36 of
    // PPW1's 43 registrations take, and it must stay byte-for-byte what it was.
    if (id != null) {
      identityPrompt = 'none'
      pendingIdentity = null
      await checkForExistingEntry()
      step = 'rodo'
      return
    }

    // Only a MISS gets here, and a miss is not the dead end it looks like. Of
    // PPW1's seven misses on PROD, three were near misses (BUJKO, STAŃCZYK,
    // KRZYSZTOF Łęcki) and four were genuine newcomers.
    await resolveIdentity()
  }

  // Rungs 3 to 6 of the plan's §7 ladder. The "exactly one" guard is the ORDER
  // itself rather than a condition repeated on each rule, which is what keeps
  // the same-name case safe: where two people share a name, rung 5 shows both
  // and lets the one human who knows the answer pick. Software never picks.
  async function resolveIdentity() {
    identityPrompt = 'none'
    pendingIdentity = null
    identityCandidates = []

    let candidates: IdentityCandidate[] = []
    try {
      candidates = await fetchIdentityCandidates(surname, firstName, birthYear as number)
    } catch {
      // Same posture as the exact lookup above: a lookup failure must never
      // block an entry. Fall through as an unprompted newcomer — the
      // declaration is what matters, and identity is re-derived at ingestion.
      candidates = []
    }

    const swapped = candidates.filter((c) => c.kind === 'SWAPPED')
    const byNull = candidates.filter((c) => c.kind === 'BY_NULL')
    const byDiffers = candidates.filter((c) => c.kind === 'BY_DIFFERS')
    // Everybody the typed name reaches. SWAPPED is excluded because it is a
    // different name orientation, hence a different person, not a namesake.
    // More than one of these and the name does not identify anybody on its
    // own — the triplet does — so no rung below may pick between them.
    const namesakes = candidates.filter((c) => c.kind !== 'SWAPPED')

    if (swapped.length === 1) {
      // RUNG 3 — the two name fields were typed into each other's boxes. A hit
      // on the exchanged pair is near-certain proof, which is why this asks
      // rather than tells.
      identityCandidates = swapped
      identityPrompt = 'swap'
    } else if (byNull.length === 1 && namesakes.length === 1) {
      // RUNG 4 — we hold this person with no birth year at all, which the exact
      // matcher structurally cannot reach (NULL is never equal to anything).
      // Populate it silently: there is nothing to contradict and nothing to ask.
      //
      // Only when the name reaches ONE fencer. With two namesakes and a NULL
      // year on one of them, counting BY_NULL rows alone made this rung pick —
      // linking the entry and writing a year onto somebody who may not be the
      // registrant, silently, and guard 3 cannot catch it because NULL is
      // tier 1. PROD carries two such pairs today (KRAWCZYK Pawel, MLYNEK
      // Janusz, the latter holding nineteen results). Ambiguity falls to
      // rung 5, which asks. ADR-093: the lookup returns every candidate so
      // that software never picks.
      identityCandidates = byNull
      pendingIdentity = { idFencer: byNull[0].idFencer, action: 'ADOPT_DECLARED' }
      fencerId = byNull[0].idFencer
      isNewFencer = false
    } else if (namesakes.length > 0) {
      // RUNG 5 — a confirmed birth year is never overwritten silently. Every
      // candidate is listed, not just the first: this is the MŁYNEK case.
      //
      // Every NAMESAKE, not only the ones whose year differs. A namesake we
      // hold with no birth year is still a person the registrant might be, and
      // leaving them off the list would make picking themselves impossible —
      // they would answer "different person" and be minted a second time,
      // which is the duplicate this whole block exists to prevent.
      identityCandidates = namesakes
      identityPrompt = 'birth_year'
    } else {
      // RUNG 6 — nobody at all, so we are about to mint a brand-new identity.
      // That is exactly the population rung 3 cannot help: it needs a fencer
      // already in the table, so a first-time international entrant writing
      // their name in a different order goes unnoticed. Costs nothing for
      // anyone who matched, because nobody who matched reaches this line.
      //
      // FR-167: before the read-back, one question when the surname box holds
      // a known given name and the given-name box does not — the four reversed
      // pairs PROD held on 21 Nov 2026, none of whom we knew. A failed check
      // asks nothing: the read-back below still shows the name.
      let reversed = false
      try {
        const check = await checkRegistrationName(surname, firstName)
        reversed = check.surnameIsGivenName && !check.givenNameKnown
      } catch {
        reversed = false
      }
      identityPrompt = reversed ? 'reversed' : 'new_person'
    }

    await checkForExistingEntry()
    step = identityPrompt === 'none' ? 'rodo' : 'identity_check'
  }

  // B — "that's me, swap them". Rewriting the two fields locally is the whole
  // fix: the ordinary exact matcher then finds ŁĘCKI Krzysztof #168 on its own,
  // and he matches cleanly on every future entry. No master-data write at all.
  async function acceptSwap() {
    const c = identityCandidates[0]
    if (!c) return
    surname = c.surname
    firstName = c.firstName
    identityPrompt = 'none'
    identityCandidates = []
    fencerId = c.idFencer
    isNewFencer = false
    await checkForExistingEntry()
    step = 'rodo'
  }

  // B — "leave it as I typed it". Believed without argument; the entry is
  // written exactly as declared and resolved at ingestion, as today.
  function keepAsTyped() {
    identityPrompt = 'none'
    identityCandidates = []
    pendingIdentity = null
    step = 'rodo'
  }

  // D — the three answers. Only ADOPT_DECLARED reaches tbl_fencer, and only
  // because a person explicitly said their own declared year is the right one.
  function answerBirthYear(candidate: IdentityCandidate, action: IdentityAction) {
    if (action === 'DIFFERENT_PERSON') {
      // Nothing is written and nothing is linked. The fencer row is created at
      // scraping time exactly as it is today.
      pendingIdentity = null
      fencerId = null
      isNewFencer = true
    } else {
      pendingIdentity = { idFencer: candidate.idFencer, action }
      fencerId = candidate.idFencer
      isNewFencer = false
      if (action === 'FIX_REGISTRATION' && candidate.birthYear != null) {
        // The person said the table was right, so the declaration moves. Mirror
        // it locally too, or the form would go on displaying the year they just
        // disowned — and fn_create_registration would write it.
        birthYear = candidate.birthYear
      }
    }
    identityPrompt = 'none'
    identityCandidates = []
    step = 'rodo'
  }

  // Rung 6 — the canonical-form echo, with a swap button. Nobody is accused of
  // a mistake; they are asked to check a name we have never seen before.
  function confirmNewPerson() {
    identityPrompt = 'none'
    step = 'rodo'
  }

  // FR-167: „Popraw” — back to the boxes, values kept, to fix a name that no
  // list could judge („GREG Marlow”).
  function backToNameBoxes() {
    identityPrompt = 'none'
    step = 'identity'
  }

  async function swapNewPerson() {
    // Both fields in the name form after the exchange (FR-167): the new
    // surname in capitals with any title still in front, the new given name
    // in title case — so the lookup goes out exactly as the row will be stored.
    const swapped = swappedNames()
    surname = swapped.surname
    firstName = swapped.firstName
    // The exchanged pair may well be someone we already hold — run the whole
    // ladder again rather than assuming a newcomer.
    const id = await matchRegistrationFencer(surname, firstName, birthYear as number).catch(() => null)
    if (id != null) {
      fencerId = id
      isNewFencer = false
      identityPrompt = 'none'
      await checkForExistingEntry()
      step = 'rodo'
      return
    }
    await resolveIdentity()
  }

  // Soft duplicate guard. The hard one is a partial unique index on
  // (id_event, surname, first name, BY) WHERE id_fencer IS NULL — Postgres
  // treats NULLs as distinct, so the table's UNIQUE(id_event, id_fencer) does
  // not constrain unmatched rows at all. That index needs a migration; this
  // read catches the honest double-submit in the meantime and only warns.
  async function checkForExistingEntry() {
    duplicateWarning = false
    if (!event) return
    try {
      const rows = await fetchEntryList(event.id_event)
      const s = surname.trim().toLowerCase()
      const f = firstName.trim().toLowerCase()
      duplicateWarning = rows.some(
        (r) => r.txt_surname.trim().toLowerCase() === s && r.txt_first_name.trim().toLowerCase() === f,
      )
    } catch {
      // Best-effort only — never block a registration because the roster
      // lookup failed.
    }
  }

  // Return to the identity form to correct what was submitted. State is intact
  // because nothing was unmounted, so the fields are already populated.
  function editEntry() {
    isEditing = true
    step = 'identity'
  }

  // Opening the roster is a step change, not a navigation. It used to be an
  // <a> to ?event=X&view=list, which made register.html mount spws-entry-list
  // INSTEAD of spws-registration; the form ceased to exist and the transfer
  // details — payee, IBAN, title, amount, all $derived from form state — were
  // unrecoverable without registering again.
  function openList() {
    listReturnStep = step
    step = 'list'
  }

  function backFromList() {
    step = listReturnStep
  }

  async function saveEdit() {
    if (submitting || registrationId == null || !editToken) return
    submitting = true
    submitError = false
    try {
      await updateRegistration({
        idRegistration: registrationId,
        editToken,
        surname,
        firstName,
        gender: gender as GenderType,
        birthYear: birthYear as number,
        weapons,
        clubId,
        country,
      })
      step = 'payment'
    } catch (e) {
      // The RPC raises on a closed window, on a stale token, and when the
      // corrected identity collides with another entry at the same event —
      // and on a year outside the range (FR-168), shown as its own line.
      yearRefused = isYearRefusal(e)
      submitError = true
    } finally {
      submitting = false
    }
  }

  async function backToIdentity() {
    submitError = false
    step = 'identity'
  }

  async function acceptRodo() {
    if (!consentChecked) {
      consentInvalid = true
      return
    }
    if (!event || submitting) return
    submitting = true
    submitError = false
    try {
      const token = editToken ?? newEditToken()
      const id = await createRegistration({
        eventId: event.id_event,
        surname,
        firstName,
        gender: gender as GenderType,
        birthYear: birthYear as number,
        weapons,
        fencerId,
        consentVersion: CONSENT_VERSION,
        editToken: token,
        clubId,
        country,
      })
      registrationId = id
      editToken = token

      // Replay the identity answer now that the row — and therefore the
      // capability that authorises the write — exists. Deliberately AFTER the
      // registration is safely stored: the declaration is the thing that must
      // not be lost, and a correction to the master fencer row is an
      // improvement on top of it, never a precondition for it. So a failure
      // here is swallowed rather than surfaced as a registration error; the
      // entry stands and identity is re-derived at ingestion, as it is today.
      if (pendingIdentity) {
        try {
          await confirmRegistrationIdentity({
            idRegistration: id,
            editToken: token,
            idFencer: pendingIdentity.idFencer,
            action: pendingIdentity.action,
          })
        } catch {
          // Intentionally silent — see above.
        }
        pendingIdentity = null
      }

      // FR-173 (D10): how the name arrived, for a name still as the pick wrote
      // it. Like the replay above it comes after the entry is stored and a
      // failure is swallowed: the entry then reads TYPED.
      if (nameSource !== 'TYPED') {
        try {
          await setRegistrationNameSource(id, token, nameSource)
        } catch {
          // Intentionally silent — see above.
        }
      }

      step = 'payment'
    } catch (e) {
      // The RPC raises on a closed registration window (D10 guard), and the
      // network can fail. Without this the fencer just sees a button that
      // does nothing, with no way to tell a bug from a slow connection. A
      // year outside the range (FR-168, an old cached page) is its own line.
      yearRefused = isYearRefusal(e)
      submitError = true
    } finally {
      submitting = false
    }
  }

  async function copy(label: string, value: string) {
    try {
      await navigator.clipboard.writeText(value)
    } catch {
      // best-effort only; clipboard access can be denied by the browser
    }
    copiedField = label
    setTimeout(() => {
      copiedField = null
    }, 1300)
  }

  function copyAll() {
    copy('all', `${effectivePayee}\n${effectiveIban}\n${title}\n${fee != null ? `${fee} ${currency}` : ''}`)
  }
</script>

<style>
  .reg-card {
    max-width: 640px;
    margin: 0 auto;
    background: #16213e;
    border: 1px solid #0f3460;
    border-radius: 12px;
    padding: 22px;
    color: #e0e0e0;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }
  .reg-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    margin-bottom: 18px;
  }
  .reg-top-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .reg-close {
    background: none;
    border: none;
    font-size: 24px;
    line-height: 1;
    cursor: pointer;
    color: #7fbadc;
    padding: 0 2px;
  }
  .reg-close:hover {
    color: #fff;
  }
  .reg-evt-name {
    font-weight: 600;
    color: #fff;
    font-size: 1.05em;
  }
  .reg-stepline {
    color: #7fbadc;
    font-size: 0.82em;
    margin-bottom: 12px;
  }
  .reg-rodo-heading {
    font-weight: 600;
    color: #fff;
    font-size: 1em;
    margin-bottom: 4px;
  }
  .reg-fld {
    display: flex;
    flex-direction: column;
    gap: 5px;
    margin-bottom: 12px;
  }
  .reg-lbl {
    font-size: 0.8em;
    color: #7fbadc;
  }
  input, select {
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    color: #e0e0e0;
    padding: 8px 10px;
    border-radius: 8px;
    font-size: 0.92em;
    font-family: inherit;
    width: 100%;
    box-sizing: border-box;
  }
  .reg-grid2 {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .reg-grid3 {
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    gap: 8px;
    margin-bottom: 10px;
  }
  @media (max-width: 480px) {
    .reg-grid2, .reg-grid3 {
      grid-template-columns: 1fr;
    }
  }
  .reg-wrow {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 9px 11px;
    border: 1px solid #1a4a8a;
    border-radius: 8px;
    cursor: pointer;
  }
  .reg-wrow input {
    width: auto;
  }
  .reg-wcat {
    color: #7fd8ff;
    font-size: 0.8em;
  }
  .reg-catrow {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 14px;
  }
  .reg-chip, .reg-rchip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 0.82em;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(0, 212, 255, 0.12);
    color: #7fd8ff;
  }
  .reg-feebar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    border-radius: 8px;
    padding: 11px 13px;
    margin-bottom: 12px;
  }
  .reg-feeval {
    font-size: 1.35em;
    font-weight: 600;
    color: #fff;
  }
  .reg-muted {
    color: #8894a8;
    font-size: 0.85em;
    line-height: 1.5;
  }
  .reg-by-note {
    margin-bottom: 16px;
  }
  .reg-end {
    display: flex;
    justify-content: flex-end;
    margin-top: 8px;
  }
  .reg-end-split {
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .reg-back {
    background: none;
    border: none;
    color: #7fbadc;
    font-family: inherit;
    font-size: 0.9em;
    cursor: pointer;
    padding: 8px 2px;
    min-height: 40px;
  }
  .reg-back:hover {
    color: #fff;
  }
  .reg-error {
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 0.9em;
    line-height: 1.55;
    background: rgba(255, 92, 92, 0.14);
    color: #ff9c9c;
    margin-bottom: 14px;
  }
  .reg-btn {
    background: #00d4ff;
    color: #0d1b2a;
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
    font-weight: 600;
    cursor: pointer;
    font-size: 0.92em;
    min-height: 40px;
    text-decoration: none;
    display: inline-block;
  }
  .reg-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .reg-notice {
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 0.9em;
    line-height: 1.55;
    background: rgba(240, 159, 39, 0.12);
    color: #f0b967;
    margin-bottom: 18px;
  }
  /* The identity prompts. Deliberately styled as a panel rather than as a
     warning: none of these is an error, and two of the three are us asking
     the fencer to confirm something we are unsure about. */
  .reg-idcheck {
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 14px;
  }
  .reg-idname {
    font-size: 1.15em;
    font-weight: 600;
    color: #fff;
    margin: 6px 0;
  }
  .reg-idactions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .reg-panel {
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 14px;
  }
  .reg-panel-title {
    font-weight: 600;
    font-size: 0.92em;
    color: #fff;
  }
  .reg-brow {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 0;
    border-top: 1px solid #1a2c4a;
    font-size: 0.85em;
  }
  .reg-basis {
    color: #7fd8ff;
    font-size: 0.82em;
    white-space: nowrap;
  }
  .reg-rights {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin-bottom: 16px;
  }
  .reg-ack {
    display: flex;
    gap: 10px;
    align-items: flex-start;
    margin-bottom: 8px;
    cursor: pointer;
  }
  .reg-ack span {
    min-width: 0;
    flex: 1;
  }
  .reg-rodo-checkbox {
    appearance: none;
    -webkit-appearance: none;
    width: 20px;
    height: 20px;
    flex: none;
    margin: 1px 0 0;
    border: 2px solid #1a4a8a;
    border-radius: 5px;
    background: #0d1b2a;
    cursor: pointer;
    position: relative;
  }
  .reg-rodo-checkbox:checked {
    background: #00d4ff;
    border-color: #00d4ff;
  }
  .reg-rodo-checkbox:checked::after {
    content: '';
    position: absolute;
    left: 6px;
    top: 2px;
    width: 5px;
    height: 10px;
    border: solid #0d1b2a;
    border-width: 0 2px 2px 0;
    transform: rotate(45deg);
  }
  .reg-rodo-checkbox.reg-invalid {
    background: rgba(255, 92, 92, 0.45);
    border-color: #ff5c5c;
  }
  .reg-btn-inactive {
    opacity: 0.5;
  }
  .reg-ok {
    color: #4ade80;
    font-size: 0.95em;
    margin-bottom: 14px;
  }
  .reg-phead {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 10px 0 4px;
  }
  .reg-prow {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 9px 0;
    border-top: 1px solid #1a2c4a;
    flex-wrap: wrap;
  }
  .reg-pk {
    flex: none;
    width: 90px;
    color: #7fbadc;
    font-size: 0.8em;
  }
  .reg-pv {
    flex: 1;
    font-family: 'SF Mono', Menlo, Consolas, monospace;
    font-size: 0.85em;
    word-break: break-all;
    color: #e6edf5;
    min-width: 0;
  }
  .reg-cp {
    flex: none;
    font-size: 0.78em;
    padding: 6px 10px;
    border: 1px solid #1a4a8a;
    border-radius: 8px;
    background: #16213e;
    color: #9fc4dc;
    cursor: pointer;
    min-height: 36px;
  }
  .reg-payment-actions {
    display: flex;
    align-items: center;
    gap: 14px;
    flex-wrap: wrap;
  }
  .reg-edit-notice {
    color: #7fd8ff;
    font-size: 0.85em;
    margin: 0 0 12px;
  }
  .reg-entry-list-link {
    display: inline-block;
    margin-top: 8px;
    color: #00d4ff;
    text-decoration: none;
    font-size: 0.9em;
    /* button reset — this was an <a> until the roster became an in-place step;
       keeping the link's appearance so the affordance reads unchanged */
    background: none;
    border: none;
    font-family: inherit;
    cursor: pointer;
    padding: 0;
  }
</style>
