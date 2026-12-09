<!--
  The load of the Health dashboard file (ADR-126 guard G6, ADR-127 section 4.3 of
  doc/plans/page-moves-to-newest-release-plan-2026-12-09.html).
  App.svelte gives the dynamic import, so a visitor never downloads the
  dashboard code (TMPERF.07). Before the import the page asks the version guard
  for a check: if the server has a new release, the page moves before it asks for
  a file that is gone. If the import fails anyway, the page asks for a move. If the
  guard stops the move (a second move to the same build within 2 minutes), the
  admin gets the message and the button.
-->
{#if phase === 'loading'}
  <p class="health-loading">{t('health_loading')}</p>
{:else if phase === 'moving'}
  <p class="health-loading">{t('version_moving')}</p>
{:else if phase === 'ready' && Dashboard}
  <Dashboard {env} {seasonStart} />
{:else}
  <div class="health-loading" role="alert">
    <p>{t('health_load_failed')}</p>
    {#if offerMove}
      <p>{t('version_move_failed')}</p>
      <p><button type="button" class="move-now" data-tm-skip="admin" onclick={moveNow}>{t('version_move_button')}</button></p>
    {/if}
    <p class="load-error">{error}</p>
  </div>
{/if}

<script lang="ts">
  import { onMount, type Component } from 'svelte'
  import { t } from '../lib/locale.svelte'
  import { versionGuard, type VersionGuard } from '../lib/versionGuard'

  type DashboardProps = { env: 'CERT' | 'PROD'; seasonStart: string | null }

  let {
    load,
    env,
    seasonStart,
    guard = versionGuard,
  }: {
    load: () => Promise<{ default: Component<any> }>
    env: DashboardProps['env']
    seasonStart: string | null
    guard?: Pick<VersionGuard, 'check' | 'moveAfterFailure' | 'move'>
  } = $props()

  let phase = $state<'loading' | 'moving' | 'ready' | 'failed'>('loading')
  let Dashboard = $state<Component<any> | null>(null)
  let error = $state('')
  let offerMove = $state(false)

  onMount(() => {
    void start()
  })

  async function start() {
    if ((await guard.check()) === 'moved') {
      phase = 'moving'
      return
    }
    try {
      Dashboard = (await load()).default
      phase = 'ready'
    } catch (err) {
      error = err instanceof Error ? err.message : String(err)
      const result = await guard.moveAfterFailure()
      if (result === 'moved') {
        phase = 'moving'
        return
      }
      // 'off' is LOCAL and the tests: no new release exists, so no button.
      offerMove = result !== 'off'
      phase = 'failed'
    }
  }

  async function moveNow() {
    phase = 'moving'
    await guard.move({ force: true })
  }
</script>

<style>
  .health-loading {
    max-width: 46rem;
    margin: 48px auto;
    padding: 0 26px;
    color: var(--muted, #414b59);
  }
  .health-loading p {
    margin: 0 0 10px;
  }
  .move-now {
    font: inherit;
    padding: 6px 14px;
    border: 1px solid var(--accent, #12467e);
    border-radius: 6px;
    background: var(--accent, #12467e);
    color: #fff;
    cursor: pointer;
  }
  .load-error {
    font-size: 0.8em;
    overflow-wrap: anywhere;
  }
</style>
