<!-- FR-203 — the Parts page of one event, register.html?view=parts.
     `demo` is a Boolean attribute, as on the other SPWS elements (CE.DEMO.01). -->
<svelte:options customElement={{ tag: 'spws-letter-parts', props: { demo: { type: 'Boolean' } } }} />

{#if info}
  <LetterParts event={info} {env} {shortLinks} {registerPage} />
{:else if missing}
  <p class="letter-not-found">{t('reg_event_not_found')}</p>
{/if}

<script lang="ts">
  import LetterParts from '../components/LetterParts.svelte'
  import { initClient, fetchEventForRegistration, fetchEventShortLinks } from '../lib/api'
  import { t } from '../lib/locale.svelte'
  import { DEMO_LETTER_EVENT, type LetterEnv, type LetterEvent } from '../lib/letterContent'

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
  // PROD (register.html). A short link holds the PROD event ID, so only PROD reads
  // the switch of the event (FR-200).
  // svelte-ignore state_referenced_locally
  const env: LetterEnv = supabaseCertUrl ? 'CERT' : 'PROD'
  const registerPage = `${window.location.origin}${window.location.pathname}`

  // svelte-ignore state_referenced_locally
  let info = $state<LetterEvent | null>(demo ? DEMO_LETTER_EVENT : null)
  let shortLinks = $state(false)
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
      const on = env === 'PROD' ? await fetchEventShortLinks(found.id_event) : false
      if (!live) return
      shortLinks = on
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
