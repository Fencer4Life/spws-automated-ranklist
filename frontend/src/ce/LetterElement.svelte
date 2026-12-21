<!-- FR-202 — the Letter page of one event, register.html?view=letter.
     `demo` is a Boolean attribute, as on the other SPWS elements (CE.DEMO.01). -->
<svelte:options customElement={{ tag: 'spws-event-letter', props: { demo: { type: 'Boolean' } } }} />

{#if info}
  <LetterPage event={info} {registerPage} />
{:else if missing}
  <p class="letter-not-found">{t('reg_event_not_found')}</p>
{/if}

<script lang="ts">
  import LetterPage from '../components/LetterPage.svelte'
  import { initClient, fetchEventForRegistration } from '../lib/api'
  import { t } from '../lib/locale.svelte'
  import { DEMO_LETTER_EVENT, type LetterEvent } from '../lib/letterContent'

  let {
    'supabase-cert-url': supabaseCertUrl = '',
    'supabase-cert-key': supabaseCertKey = '',
    'supabase-prod-url': supabaseProdUrl = '',
    'supabase-prod-key': supabaseProdKey = '',
    event = '',
    demo = false,
  }: {
    'supabase-cert-url'?: string
    'supabase-cert-key'?: string
    'supabase-prod-url'?: string
    'supabase-prod-key'?: string
    event?: string
    demo?: boolean
  } = $props()

  // The page reads one database: the cert pair for LOCAL and CERT, the prod pair for
  // PROD (register.html). The Letter page uses the stored links of the event.
  const registerPage = `${window.location.origin}${window.location.pathname}`

  // svelte-ignore state_referenced_locally
  let info = $state<LetterEvent | null>(demo ? DEMO_LETTER_EVENT : null)
  let missing = $state(false)

  // initClient runs synchronously (module init), as in RegistrationElement.
  // svelte-ignore state_referenced_locally
  if (!demo) {
    const url = supabaseCertUrl || supabaseProdUrl
    const key = supabaseCertKey || supabaseProdKey
    if (url && key) initClient(url, key)
  }

  $effect(() => {
    if (demo || !event) return
    let live = true
    void (async () => {
      const found = (await fetchEventForRegistration(event)) as unknown as LetterEvent | null
      if (!live) return
      if (!found) {
        missing = true
        return
      }
      info = found
    })()
    return () => {
      live = false
    }
  })
</script>

<style>
  .letter-not-found {
    font-family: system-ui, sans-serif;
    text-align: center;
    padding: 40px 16px;
    color: #55606f;
  }
</style>
