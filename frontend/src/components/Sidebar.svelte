<svelte:window onkeydown={closeOnEscape} />

{#if open}
  <div class="sidebar-overlay" onclick={onclose} role="presentation"></div>
{/if}
<!-- Slid off-screen while closed, not removed, so it is inert then: its links
     are no keyboard or screen-reader stops nobody can see (ADR-090 amendment
     2026-10-06). Open, it is unchanged. -->
<nav class="sidebar" class:open inert={!open}>
  <div class="sidebar-brand">
    <!-- The Pages copy of the app has no other route back to the association's
         site — PROD deployment step 1, plan §03. On a WordPress page the body
         gives the address (href-home). -->
    <a data-tm="menu-home" href={links?.home ?? 'https://weteraniszermierki.pl'} class="sidebar-home" aria-label={t('embed_home_label')}>
      <img src={assetUrl('SPWS-logo.png')} alt="SPWS" class="sidebar-logo" />
    </a>
  </div>
  <ul class="nav-list">
  {#if links}
    <!-- chrome="site" (ADR-090 amendment 2026-10-03, FR-148): on the
         association's WordPress pages every entry is its own page, opened in
         the same tab from the address the page body gives. -->
    {#each SITE_ENTRIES as entry (entry.page)}
      <li>
        <a data-tm="menu-site-link"
          class="nav-item"
          class:active={currentView === entry.page}
          aria-current={currentView === entry.page ? 'page' : undefined}
          href={links[entry.link]}
          onclick={(e) => followSiteLink(e, entry.page)}
        >
          {t(entry.label)}
        </a>
      </li>
    {/each}
  {:else}
    <li>
      <button data-tm="menu-ranklist"
        class="nav-item"
        class:active={currentView === 'ranklist'}
        onclick={() => { onnavigate('ranklist'); onclose() }}
      >
        {t('nav_ranklist')}
      </button>
    </li>
    <li>
      <button data-tm="menu-calendar"
        class="nav-item"
        class:active={currentView === 'calendar'}
        onclick={() => { onnavigate('calendar'); onclose() }}
      >
        {t('nav_calendar')}
      </button>
    </li>
    <li>
      <!-- TYMCZASOWE, jednorazowy wyjątek (ADR-085). Kalkulator jest samodzielną
           stroną statyczną w frontend/public/, a nie widokiem aplikacji — stąd
           odnośnik zamiast przycisku. Gdy proponowana formuła stanie się
           obowiązującą punktacją SPWS, ta pozycja i strona znikają, a ich miejsce
           zajmuje kalkulator liczący silnikiem ranklisty.
           Język strony bierze się z języka ustawionego w rankingu. -->
      <a data-tm="menu-calculator"
        class="nav-item"
        href="kalkulator-punktow.html?lang={getLocale()}"
        target="_blank"
        rel="noopener"
        onclick={onclose}
      >
        {t('nav_calculator')}
      </a>
    </li>
    <li>
      <!-- Załącznik nr 1 do Regulaminu powoływania reprezentacji — tabela punktacji.
           Druga (i ostatnia) strona statyczna publikowana tą drogą; ADR-092 zapisuje
           to jako WYJĄTEK, nie wzorzec — trzecia taka strona wymaga własnej decyzji.
           Dokument jest dwujęzyczny sam z siebie: przełącznik PL/EN działa na samym
           CSS, więc strona czyta się także przy wyłączonym JavaScripcie. Parametr
           ?lang= jest tylko podpowiedzią z aplikacji, nigdy warunkiem — po przyjęciu
           załącznika strona przenosi się na WordPressa, gdzie nie ma ani tej szuflady,
           ani tego parametru. -->
      <a data-tm="menu-points-table"
        class="nav-item"
        href="tabela-punktacji.html?lang={getLocale()}"
        target="_blank"
        rel="noopener"
        onclick={onclose}
      >
        {t('nav_points_table')}
      </a>
    </li>
  {/if}
  </ul>

  {#if isAdmin}
    <div class="admin-session">
      <span class="admin-badge">ADMIN</span>
      <span class="admin-timer">{adminTimerText}</span>
      <button data-tm-skip="admin" class="admin-logout-btn" onclick={onlogout}>{t('admin_logout')}</button>
    </div>
    <div class="admin-section">
      <div class="admin-section-title">{t('admin_section')}</div>
      <ul class="nav-list">
        <li><button data-tm-skip="admin" class="nav-item admin-item" class:active={currentView === 'admin_seasons'} onclick={() => { onnavigate('admin_seasons'); onclose() }}>{t('nav_admin_seasons')}</button></li>
        <li><button data-tm-skip="admin" class="nav-item admin-item" class:active={currentView === 'admin_events'} onclick={() => { onnavigate('admin_events'); onclose() }}>{t('nav_admin_events')}</button></li>
        <li><button data-tm-skip="admin" class="nav-item admin-item" class:active={currentView === 'admin_fencers'} onclick={() => { onnavigate('admin_fencers'); onclose() }}>{t('nav_admin_fencers')}</button></li>
        <li><button data-tm-skip="admin" class="nav-item admin-item" class:active={currentView === 'admin_health'} onclick={() => { onnavigate('admin_health'); onclose() }}>{t('nav_admin_health')}</button></li>
      </ul>
    </div>
  {/if}
</nav>

<script lang="ts">
  import type { AppView, SiteLinks, SitePage } from '../lib/types'
  import { t, getLocale } from '../lib/locale.svelte'
  import { assetUrl } from '../lib/assetBase'

  let {
    open = false,
    currentView = 'ranklist' as AppView | SitePage,
    isAdmin = false,
    adminTimerText = '',
    // Given only on the association's WordPress pages (chrome="site").
    links = undefined,
    onnavigate = (_view: AppView) => {},
    onclose = () => {},
    onlogout = () => {},
  }: {
    open?: boolean
    currentView?: AppView | SitePage
    isAdmin?: boolean
    adminTimerText?: string
    links?: SiteLinks
    onnavigate?: (view: AppView) => void
    onclose?: () => void
    onlogout?: () => void
  } = $props()

  // The four public pages, in drawer order, with today's drawer labels.
  const SITE_ENTRIES: { page: SitePage; link: keyof SiteLinks; label: string }[] = [
    { page: 'ranklist', link: 'ranking', label: 'nav_ranklist' },
    { page: 'calendar', link: 'calendar', label: 'nav_calendar' },
    { page: 'calculator', link: 'calculator', label: 'nav_calculator' },
    { page: 'table', link: 'table', label: 'nav_points_table' },
  ]

  // A same-tab link, with two exceptions that keep the visitor where they are.
  // The entry for the page already open only closes the drawer: following it
  // would just reload the page. And a signed-in admin is on /ranking/, the only
  // page that admits sign-in, where App resets the sign-in at mount: there the
  // Ranking entry returns to the list in place, and the calendar entry opens
  // the calendar in place, instead of loading another page and losing the
  // session (WP.NAV.05, I7: otherwise the entry list's „Usuń” is unreachable
  // on PROD). The calculator and the points table stay links.
  const IN_PLACE_WHEN_SIGNED_IN: Partial<Record<SitePage, AppView>> = {
    ranklist: 'ranklist',
    calendar: 'calendar',
  }

  function followSiteLink(e: MouseEvent, page: SitePage) {
    const inPlace = IN_PLACE_WHEN_SIGNED_IN[page]
    if (page === currentView) {
      e.preventDefault()
    } else if (inPlace && isAdmin) {
      e.preventDefault()
      onnavigate(inPlace)
    }
    onclose()
  }

  // Esc closes the drawer in every mode (WP.NAV.02).
  function closeOnEscape(e: KeyboardEvent) {
    if (open && e.key === 'Escape') onclose()
  }
</script>

<style>
  .sidebar-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.4);
    z-index: 99;
  }
  .sidebar {
    position: fixed;
    top: 0;
    left: -260px;
    width: 260px;
    height: 100%;
    background: #fff;
    z-index: 100;
    transition: left 0.25s ease;
    display: flex;
    flex-direction: column;
    padding: 0;
  }
  /* The shadow only while open: on the closed drawer, parked at -260 px, its
     blur leaked a grey strip along the page's left edge. */
  .sidebar.open {
    left: 0;
    box-shadow: 2px 0 8px rgba(0, 0, 0, 0.15);
  }
  .sidebar-brand {
    padding: 20px 20px 12px;
  }
  .sidebar-home {
    display: inline-block;
    line-height: 0;
  }
  .sidebar-logo {
    width: 120px;
    height: auto;
  }
  .nav-list {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .nav-item {
    display: block;
    width: 100%;
    padding: 12px 20px;
    border: none;
    background: none;
    text-align: left;
    /* szuflada leży poza kontenerem aplikacji, więc nie dziedziczy jej kroju:
       przyciski spadały do Arialu, a odnośnik do Timesa. Deklarujemy wprost. */
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 15px;
    color: #333;
    cursor: pointer;
    transition: background 0.15s;
  }
  .nav-item:hover {
    background: #f0f2f5;
  }
  /* pozycja kalkulatora jest odnośnikiem, więc potrzebuje tego, czego przycisk
     nie potrzebował — zdjęcia podkreślenia i wyrównania do wysokości pozostałych */
  a.nav-item {
    text-decoration: none;
    box-sizing: border-box;
  }
  .nav-item.active {
    color: #4a90d9;
    font-weight: 600;
    background: #eef3fb;
  }
  .admin-section {
    border-top: 1px solid #e0e0e0;
    padding-top: 8px;
  }
  .admin-section-title {
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    color: #999;
    padding: 8px 20px 4px;
    letter-spacing: 0.5px;
  }
  .admin-item {
    color: #ff6b35;
  }
  .admin-session {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 20px;
    border-top: 1px solid #e0e0e0;
    margin-top: auto;
  }
  .admin-badge {
    background: #ff6b35;
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 3px;
  }
  .admin-timer {
    font-size: 11px;
    color: #999;
  }
  .admin-logout-btn {
    margin-left: auto;
    color: #ff6b35;
    background: none;
    border: none;
    cursor: pointer;
    font-size: 12px;
    font-weight: 600;
  }
  .admin-logout-btn:hover {
    text-decoration: underline;
  }
</style>
