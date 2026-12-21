<!-- FR-203, FR-205 — the Parts page of one event, register.html?view=parts&k=<key>.
     The page is for the organizer only: it shows the parts only after the database
     answers that `k` is the live letter key of the event. Each other case shows one
     line and no event data. `demo` shows the invented demo event with no request.
     `demo` is a Boolean attribute, as on the other SPWS elements (CE.DEMO.01). -->
<svelte:options customElement={{ tag: 'spws-letter-parts', props: { demo: { type: 'Boolean' } } }} />

{#if info}
  <LetterParts event={info} {env} {shortLinks} {registerPage} />
{:else if closed}
  <p class="letter-not-found">{t('parts_link_invalid')}</p>
{/if}

<script lang="ts">
  import LetterParts from '../components/LetterParts.svelte'
  import { initClient, fetchEventForRegistration, fetchEventShortLinks, checkEventLetterKey } from '../lib/api'
  import { t } from '../lib/locale.svelte'
  import { DEMO_LETTER_EVENT, type LetterEnv, type LetterEvent } from '../lib/letterContent'

  let {
    'supabase-cert-url': supabaseCertUrl = '',
    'supabase-cert-key': supabaseCertKey = '',
    'supabase-prod-url': supabaseProdUrl = '',
    'supabase-prod-key': supabaseProdKey = '',
    event = '',
    k = '',
    demo = false,
  }: {
    'supabase-cert-url'?: string
    'supabase-cert-key'?: string
    'supabase-prod-url'?: string
    'supabase-prod-key'?: string
    event?: string
    k?: string
    demo?: boolean
  } = $props()

  // The letter key: the attribute `k`, else ?k= of the address (as the revenue report).
  const key = $derived(
    k || (typeof location !== 'undefined' ? new URLSearchParams(location.search).get('k') : '') || '',
  )

  // The page reads one database: the cert pair for LOCAL and CERT, the prod pair for
  // PROD (register.html). A short link holds the PROD event ID, so only PROD reads
  // the switch of the event (FR-200).
  // svelte-ignore state_referenced_locally
  const env: LetterEnv = supabaseCertUrl ? 'CERT' : 'PROD'
  const registerPage = `${window.location.origin}${window.location.pathname}`

  // svelte-ignore state_referenced_locally
  let info = $state<LetterEvent | null>(demo ? DEMO_LETTER_EVENT : null)
  let shortLinks = $state(false)
  let closed = $state(false)

  // initClient runs synchronously (module init), as in RegistrationElement.
  // svelte-ignore state_referenced_locally
  if (!demo) {
    const url = supabaseCertUrl || supabaseProdUrl
    const key = supabaseCertKey || supabaseProdKey
    if (url && key) initClient(url, key)
  }

  $effect(() => {
    if (demo) return
    const letterKey = key
    if (!event || !letterKey) {
      closed = true
      return
    }
    let live = true
    void (async () => {
      let found: LetterEvent | null = null
      let ok = false
      try {
        found = (await fetchEventForRegistration(event)) as unknown as LetterEvent | null
        ok = found ? await checkEventLetterKey(found.id_event, letterKey) : false
      } catch {
        ok = false
      }
      if (!live) return
      if (!found || !ok) {
        closed = true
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
