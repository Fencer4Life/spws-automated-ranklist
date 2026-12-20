<!--
  FR-199 — the club box of the registration form and of the admin edit of an
  entry (plan club-in-registration-form-plan-2026-12-20 rev 3; tests CLUB.24–28
  in frontend/tests/ClubSuggest.test.ts).

  The box accepts only a club of the club table (rule R9). From two typed
  letters, 200 ms after the last keystroke, it asks fn_fencing_club_suggestions
  for at most eight clubs; the clubs of the form's country come first. A line
  shows the short name, and below it the long name and the town as a guide
  (rule R3). After a pick the box shows the short name (rule R4) and `clubId`
  holds the club. A text with no pick becomes empty when the fencer leaves the
  box. A failed request leaves the box usable, with no club. The list works as
  the name list under SURNAME does (NameSuggest.svelte).
-->
<div class="reg-cs">
  <input data-tm="club"
    name="club"
    autocomplete="off"
    role="combobox"
    aria-autocomplete="list"
    aria-expanded={open}
    aria-controls={LIST_ID}
    aria-activedescendant={open && active >= 0 ? optionId(active) : undefined}
    placeholder={t('reg_club_placeholder')}
    value={clubName}
    oninput={onInput}
    onkeydown={onKeyDown}
    onblur={onBlur}
  />
  {#if open}
    <ul id={LIST_ID} class="reg-cs-list" role="listbox" aria-label={t('reg_club_list_label')} onmousedown={keepFocus}>
      {#each rows as row, i (row.id)}
        <li data-tm="club-suggestion"
          id={optionId(i)}
          class="reg-cs-row"
          class:on={i === active}
          role="option"
          tabindex="-1"
          aria-selected={i === active}
          onclick={() => pick(row)}
          onkeydown={(e) => { if (e.key === 'Enter') pick(row) }}
        >
          <span class="reg-cs-names">
            <span class="reg-cs-short">{row.shortName}</span>
            {#if guide(row)}<span class="reg-cs-guide">{guide(row)}</span>{/if}
          </span>
          {#if row.country !== country}<span class="reg-cs-country">{row.country}</span>{/if}
        </li>
      {/each}
      {#if rows.length === 0}<li class="reg-cs-none" role="presentation">{t('reg_club_none')}</li>{/if}
      <li class="reg-cs-foot" role="presentation">{t('reg_club_footer')}</li>
    </ul>
  {/if}
  {#if notPicked}<p class="reg-cs-note" role="status">{t('reg_club_pick_only')}</p>{/if}
</div>

<script lang="ts">
  import { t } from '../lib/locale.svelte'
  import { fetchClubSuggestions } from '../lib/api'
  import type { FencingClub } from '../lib/types'

  let {
    clubId = $bindable(null),
    clubName = $bindable(''),
    country = '',
  }: {
    // The club of the entry, or null. The form sends it as p_id_club.
    clubId?: number | null
    // The text of the box: the short name of the picked club, or what the
    // fencer types before a pick.
    clubName?: string
    // The country of the form: its clubs come first, and a club of a different
    // country shows its country code.
    country?: string
  } = $props()

  const LIST_ID = 'reg-cs-list'
  const WAIT_MS = 200

  // null: no answer to show. An empty list: the answer has no club.
  let found = $state<FencingClub[] | null>(null)
  let active = $state(-1)
  let notPicked = $state(false)
  const rows = $derived(found ?? [])
  const open = $derived(found !== null)

  let timer: ReturnType<typeof setTimeout> | null = null
  // Only the latest request may fill the list; an earlier answer arriving late
  // is dropped.
  let asked = 0

  /** The club that the box holds (the tests read it). */
  export function picked(): number | null {
    return clubId
  }

  function optionId(i: number): string {
    return `reg-cs-opt-${i}`
  }

  // The second line: the long name and the town; for a club with a different
  // alphabet, its Latin names (decision D12).
  function guide(row: FencingClub): string {
    return [row.longName, row.shortNameLatin, row.longNameLatin, row.town].filter((part) => part).join(' · ')
  }

  function close() {
    found = null
    active = -1
  }

  function cancel() {
    if (timer) clearTimeout(timer)
    timer = null
    asked += 1
  }

  function onInput(e: Event) {
    const text = (e.target as HTMLInputElement).value
    clubName = text
    // A typed letter is not a pick: the box holds no club until the next pick.
    clubId = null
    notPicked = false
    const typed = text.trim()
    cancel()
    if (typed.length < 2) {
      close()
      return
    }
    const mine = asked
    timer = setTimeout(() => {
      timer = null
      fetchClubSuggestions(typed, country)
        .then((clubs) => {
          if (mine !== asked) return
          found = clubs
          active = -1
        })
        .catch(() => {
          if (mine === asked) close()
        })
    }, WAIT_MS)
  }

  function pick(row: FencingClub) {
    cancel()
    close()
    clubId = row.id
    clubName = row.shortName
    notPicked = false
  }

  function onKeyDown(e: KeyboardEvent) {
    if (!open) return
    if (e.key === 'Escape') {
      cancel()
      close()
      return
    }
    if (rows.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      active = (active + 1) % rows.length
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      active = active <= 0 ? rows.length - 1 : active - 1
    } else if (e.key === 'Enter') {
      if (active >= 0) {
        e.preventDefault()
        pick(rows[active])
      }
    }
  }

  // A press on the list keeps the focus in the box, so the blur below does not
  // close the list before the click lands (as the name list does).
  function keepFocus(e: MouseEvent) {
    e.preventDefault()
  }

  function onBlur() {
    cancel()
    close()
    // Rule R9: the entry keeps no club text. A text with no pick goes.
    if (clubId == null && clubName.trim() !== '') notPicked = true
    if (clubId == null) clubName = ''
  }
</script>

<style>
  .reg-cs {
    position: relative;
  }
  /* The form's own rule for a box (RegistrationForm.svelte), so the club box
     looks as the others do: Svelte scopes styles per component. */
  input {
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
  /* The list of the name list under SURNAME (NameSuggest.svelte). */
  .reg-cs-list {
    position: absolute;
    top: 100%;
    left: 0;
    right: 0;
    z-index: 6;
    margin: 4px 0 0;
    padding: 4px 0;
    list-style: none;
    background: #0d1b2a;
    border: 1px solid #1a4a8a;
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    max-height: 360px;
    overflow-y: auto;
  }
  .reg-cs-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    min-height: 40px;
    padding: 6px 11px;
    box-sizing: border-box;
    cursor: pointer;
    color: #e0e0e0;
    font-size: 0.9em;
  }
  .reg-cs-row.on,
  .reg-cs-row:hover {
    background: #13304f;
  }
  .reg-cs-names {
    display: flex;
    flex-direction: column;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .reg-cs-short {
    font-weight: 700;
  }
  .reg-cs-guide,
  .reg-cs-country {
    color: #7fbadc;
    font-size: 0.82em;
  }
  .reg-cs-country {
    flex-shrink: 0;
  }
  .reg-cs-none {
    padding: 8px 11px;
    color: #e0e0e0;
    font-size: 0.9em;
  }
  .reg-cs-foot {
    padding: 7px 11px 5px;
    border-top: 1px solid #1a4a8a;
    color: #7fbadc;
    font-size: 0.8em;
  }
  .reg-cs-note {
    margin: 4px 0 0;
    color: #ffd76a;
    font-size: 0.82em;
  }
</style>
