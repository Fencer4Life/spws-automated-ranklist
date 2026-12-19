{#if open}
  <div class="modal-overlay" role="presentation" onclick={onclose}>
    <div role="dialog" {@attach holdMove} aria-modal="true" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      {#if view === 'list' && eventId != null}
        <EntryList eventId={eventId} {onclose} {canRemove} {eventName} {registrationOpen} {eventStarted} tmPlace="calendar" />
      {:else}
        <RegistrationForm {eventCode} {payee} {iban} {onclose} tmPlace="calendar" />
      {/if}
    </div>
  </div>
{/if}

<script lang="ts">
  // ADR-127: an open window holds the move to a new release (versionGuard.ts).
  import { holdMove } from '../lib/versionGuard'
  import RegistrationForm from './RegistrationForm.svelte'
  import EntryList from './EntryList.svelte'

  let {
    open = false,
    eventCode = '',
    eventId = null as number | null,
    // Cold entry only — CalendarView.openEntryListModal opens the roster
    // directly from a calendar card. The in-flow route no longer comes
    // through here: RegistrationForm owns its own `list` step so the form
    // is never unmounted and the payment details survive the round trip.
    view = 'form' as 'form' | 'list',
    // Empty means "use lib/orgPayment.ts" — CalendarView passes no payment
    // props at all, so this default is what the in-app modal actually shows.
    payee = '',
    iban = '',
    onclose,
    // FR-166 — forwarded to the entry list: whether a signed-in administrator
    // may remove entries, the event's name for the confirmation, and whether
    // registration is still open. Defaults are a visitor's view.
    canRemove = false,
    eventName = '',
    registrationOpen = true,
    // FR-195: the event started; the list has no „Usuń” from then.
    eventStarted = false,
  }: {
    open?: boolean
    eventCode?: string
    eventId?: number | null
    view?: 'form' | 'list'
    payee?: string
    iban?: string
    onclose?: () => void
    canRemove?: boolean
    eventName?: string
    registrationOpen?: boolean
    eventStarted?: boolean
  } = $props()
</script>

<style>
  /* Same overlay/backdrop-close interaction pattern as DrilldownModal — pops
     the registration flow over the calendar; closing (backdrop click or the
     embedded component's own ×) returns to the calendar, no navigation. */
  .modal-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.5);
    padding: 40px 16px;
    z-index: 1000;
    overflow-y: auto;
  }

  @media (max-width: 600px) {
    .modal-overlay {
      padding: 0;
    }
    /* Full-bleed on phone screens — reaches into RegistrationForm/EntryList's
       own scoped card classes (their internal styling otherwise matches the
       mockups already; only the modal-embed page-shell needs to adapt). */
    .modal-overlay :global(.reg-card),
    .modal-overlay :global(.el-card) {
      box-sizing: border-box;
      border-radius: 0;
      max-width: 100vw;
      width: 100vw;
      min-height: 100vh;
      margin: 0;
    }
  }
</style>
