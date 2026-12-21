<!-- FR-202 — the Letter page, „Strona komunikatu” (plan
     doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2, signed
     21 Dec 2026; ADR-133). The facts of one event for a fencer on a phone, from the
     event data alone. The own letter of the organizer has priority: its button
     stands first. The page shows no schedule, because the event has no start times
     (decision P3 A). -->
<svelte:boundary onerror={() => renderError('letter')}>
<div class="le-page" {@attach telemetry('letter')}>
  <article class="le-card">
    <header class="le-head">
      <div class="le-bar"><span class="le-kicker">{t('letter_title')}</span><LangToggle /></div>
      <h1 data-field="letter-name">{name}</h1>
      <p class="le-code" data-field="letter-code">{event.txt_code}</p>
      <p class="le-weapons">
        {#each weapons as weapon (weapon)}<span data-field="letter-weapon">{weaponName(weapon, locale)}</span>{/each}
      </p>
    </header>

    {#if ownLetter}
      <a data-tm="letter-own" class="le-secondary le-own" href={ownLetter} target="_blank" rel="noopener noreferrer">{t('letter_own')}</a>
    {/if}

    {#if dates}
      <div class="le-row">
        <div>
          <strong data-field="letter-dates">{dates}</strong>
          <small>{days}</small>
          <button data-tm="letter-calendar" type="button" class="le-link" onclick={addToCalendar}>{t('letter_add_calendar')}</button>
        </div>
      </div>
    {/if}
    {#if place}
      <div class="le-row">
        <div>
          <strong data-field="letter-place">{place}</strong>
          {#if links.map}
            <a data-tm="letter-map" class="le-link" href={links.map} target="_blank" rel="noopener noreferrer">{t('letter_map_open')}</a>
          {/if}
        </div>
      </div>
    {/if}
    {#if fees.length > 0}
      <div class="le-row">
        <div>
          <strong data-field="letter-fee">{fees.map((f) => f.amount).join(' · ')}</strong>
          <small>{fees.map((f) => f.label).join(' · ')}</small>
        </div>
      </div>
    {/if}

    {#if registrationOpen && links.registration}
      <a data-tm="letter-register" class="le-primary" href={links.registration}>
        {event.dt_registration_deadline ? t('letter_register_until', { date: dayMonth(event.dt_registration_deadline, locale) }) : t('letter_register')}
      </a>
    {:else if links.registration}
      <p class="le-closed" data-field="letter-closed">{t('letter_closed')}</p>
    {/if}
    <div class="le-two">
      {#if links.entryList}
        <a data-tm="letter-entry-list" class="le-secondary" href={links.entryList}>{t('letter_entry_list')}</a>
      {/if}
      {#if event.txt_organizer_email}
        <a data-tm="letter-contact" class="le-secondary" href={`mailto:${event.txt_organizer_email}`}>{t('letter_contact')}</a>
      {/if}
    </div>

    {#each blocks as block (block.id)}
      <details class="le-block" data-block={block.id}>
        <summary data-tm="letter-block">{block.title}</summary>
        <p>{block.text.split('\n').slice(1).join('\n')}</p>
      </details>
    {/each}

    <footer class="le-foot">
      <img src={assetUrl('SPWS-logo.png')} alt="SPWS" />
      <a data-tm="letter-parts-link" href={partsPageLink(registerPage, event.txt_code)}>{t('letter_for_organizer')}</a>
    </footer>
  </article>
</div>
</svelte:boundary>

<script lang="ts">
  import { telemetry, renderError } from '../lib/telemetry/attach'
  import LangToggle from './LangToggle.svelte'
  import { t, getLocale } from '../lib/locale.svelte'
  import { assetUrl } from '../lib/assetBase'
  import { todayIso } from '../lib/calendarMonths'
  import {
    dateRange, dayMonth, eventFullName, eventIcs, feeLines, isLetterPageLink, letterLinks, letterPageLink,
    letterParts, letterWeapons, partsPageLink, placeLine, weaponName, weekdayRange,
    type LetterEnv, type LetterEvent,
  } from '../lib/letterContent'

  let {
    event,
    env,
    shortLinks,
    registerPage,
    today = todayIso(),
  }: {
    event: LetterEvent
    env: LetterEnv
    shortLinks: boolean
    registerPage: string
    today?: string
  } = $props()

  const locale = $derived(getLocale())
  const name = $derived(eventFullName(event.txt_code, event.txt_name, locale))
  const weapons = $derived(letterWeapons(event))
  const dates = $derived(dateRange(event.dt_start, event.dt_end, locale))
  const days = $derived(weekdayRange(event.dt_start, event.dt_end, locale))
  const place = $derived(placeLine(event.txt_location, event.txt_venue_address))
  const links = $derived(letterLinks(event, { env, shortLinks, registerPage }))
  const fees = $derived(feeLines(event, locale))
  // The blocks that a fencer opens with one tap. The schedule is not one of them.
  const blocks = $derived(letterParts(event, links, locale).filter((p) => p.id === 'payment' || p.id === 'rules'))
  // The calendar button can hold the Letter page itself (FR-204): that is no own letter.
  const ownLetter = $derived(
    event.url_invitation && !isLetterPageLink(event.url_invitation, event.txt_code) ? event.url_invitation : '',
  )
  // The rule of the calendar card (registrationState): the last day, else the start day.
  const registrationOpen = $derived.by(() => {
    const cutoff = event.dt_registration_deadline ?? event.dt_start
    return !!cutoff && today <= cutoff.slice(0, 10)
  })

  function addToCalendar() {
    const ics = eventIcs(event, locale, letterPageLink(registerPage, event.txt_code))
    const url = URL.createObjectURL(new Blob([ics], { type: 'text/calendar' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `${event.txt_code}.ics`
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
</script>

<style>
  .le-page {
    --le-accent: #12467e;
    --le-red: #b3261e;
    --le-ink: #161b24;
    --le-muted: #55606f;
    --le-line: #d5dae2;
    background: #eef1f5;
    min-height: 100vh;
    padding: 16px 12px 32px;
    box-sizing: border-box;
    font-family: system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    color: var(--le-ink);
    font-size: 18px;
    line-height: 1.45;
  }
  .le-card {
    background: #fff;
    max-width: 560px;
    margin: 0 auto;
    border-radius: 16px;
    box-shadow: 0 4px 18px rgba(0, 0, 0, 0.1);
    overflow: hidden;
    padding-bottom: 8px;
  }
  .le-head { background: linear-gradient(160deg, #0f2f57, #12467e); color: #fff; padding: 16px 20px 18px; }
  .le-bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .le-kicker { font-size: 13px; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase; color: #bcd2ea; }
  h1 { font-family: 'Iowan Old Style', Charter, Georgia, serif; font-size: 30px; line-height: 1.12; margin: 6px 0 2px; }
  .le-code { margin: 0; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px; color: #bcd2ea; letter-spacing: 0.04em; }
  .le-weapons { margin: 10px 0 0; display: flex; flex-wrap: wrap; gap: 6px; }
  .le-weapons span { border: 1.5px solid #fff; border-radius: 20px; padding: 1px 12px; font-size: 15px; font-weight: 700; }
  .le-row { padding: 14px 20px; border-bottom: 1px solid var(--le-line); }
  .le-row strong { display: block; font-size: 20px; }
  .le-row small { display: block; color: var(--le-muted); font-size: 15px; }
  .le-link {
    display: inline-block;
    background: none;
    border: 0;
    padding: 6px 0 0;
    font: inherit;
    font-size: 16px;
    font-weight: 700;
    color: var(--le-accent);
    text-decoration: underline;
    cursor: pointer;
  }
  .le-primary, .le-secondary, .le-closed {
    display: block;
    text-align: center;
    border-radius: 12px;
    font-weight: 800;
    text-decoration: none;
    box-sizing: border-box;
  }
  .le-primary { margin: 16px 20px 0; padding: 15px 12px; background: var(--le-red); color: #fff; font-size: 20px; }
  .le-closed { margin: 16px 20px 0; padding: 15px 12px; background: #e6e9ee; color: var(--le-muted); font-size: 18px; }
  .le-secondary { padding: 12px 8px; background: #fff; color: var(--le-accent); border: 2px solid var(--le-accent); font-size: 17px; }
  .le-own { margin: 16px 20px 2px; }
  .le-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 10px 20px 14px; }
  .le-two:empty { display: none; }
  .le-block { border-top: 1px solid var(--le-line); padding: 0 20px; }
  .le-block summary { padding: 14px 0; font-weight: 700; cursor: pointer; }
  .le-block p { margin: 0 0 14px; white-space: pre-line; color: var(--le-ink); font-size: 17px; overflow-wrap: anywhere; }
  .le-foot { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; padding: 14px 20px 8px; border-top: 1px solid var(--le-line); }
  .le-foot img { height: 30px; width: auto; }
  .le-foot a { font-size: 14px; color: var(--le-muted); }
</style>
