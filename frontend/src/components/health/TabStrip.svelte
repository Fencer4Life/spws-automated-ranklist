<!-- The tab strip of the Health dashboard (mock rev 4): one strip, never two rows.
     Each label has two lines. If the tabs do not fit, the strip moves sideways,
     and the selected tab moves to the centre. The line below the strip gives the
     name and the position of the selected tab. ADR-126. Tests: HDASH.19–20. -->
<div class="tabbar">
  <button class="tnav l" class:hide={!over} disabled={atStart} aria-label={ht('tabs_earlier')} onclick={() => move(-1)}>‹</button>
  <div class="tabs" role="tablist" bind:this={strip} onscroll={onScroll}>
    {#each tabs as t, i (t.id)}
      {#if i > 0 && t.kind !== tabs[i - 1].kind}<span class="sep"></span>{/if}
      <button role="tab" aria-selected={t.id === selected} class:on={t.id === selected} onclick={() => onselect(t.id)}>{tabLabel(t)[0]}<br>{tabLabel(t)[1]}</button>
    {/each}
  </div>
  <button class="tnav r" class:hide={!over} disabled={atEnd} aria-label={ht('tabs_later')} onclick={() => move(1)}>›</button>
</div>
<div class="where">{ht('tab_position', { n: position, total: tabs.length })} <b>{current ? tabLabel(current).join(' ') : ''}</b></div>

<svelte:window onresize={navState} />

<script lang="ts">
  import { tabLabel, type HealthTab } from '../../lib/health/tabs'
  import { ht } from '../../lib/health/text'

  let {
    tabs,
    selected,
    onselect,
  }: {
    tabs: HealthTab[]
    selected: string
    onselect: (id: string) => void
  } = $props()

  let strip: HTMLElement | undefined = $state()
  let over = $state(false)
  let atStart = $state(true)
  let atEnd = $state(true)

  const position = $derived(tabs.findIndex((t) => t.id === selected) + 1)
  const current = $derived(tabs.find((t) => t.id === selected))

  function navState() {
    if (!strip) return
    over = strip.scrollWidth > strip.clientWidth + 2
    atStart = strip.scrollLeft <= 2
    atEnd = strip.scrollLeft >= strip.scrollWidth - strip.clientWidth - 2
  }

  // After a selection, the strip keeps the selected tab in its centre for a short
  // time. Safari (WebKit) goes on with a smooth move of the arrows after the strip
  // sets its position, and the move ended with the selected tab out of view
  // (ADR-128, found by HFORM.E2E in WebKit). An arrow ends the time at once.
  const KEEP_MS = 700
  let keepUntil = 0

  function centreSelected() {
    const on = strip?.querySelector<HTMLElement>('button.on')
    if (strip && on) strip.scrollLeft = on.offsetLeft - (strip.clientWidth - on.offsetWidth) / 2
  }

  function onScroll() {
    if (performance.now() < keepUntil) centreSelected()
    navState()
  }

  function move(direction: number) {
    keepUntil = 0
    strip?.scrollBy({ left: direction * strip.clientWidth * 0.7, behavior: 'smooth' })
  }

  // The selected tab is always in view: the strip moves it to its centre.
  $effect(() => {
    void selected
    void tabs.length
    centreSelected()
    keepUntil = performance.now() + KEEP_MS
    navState()
  })
</script>

<style>
  .tabbar { display: flex; align-items: stretch; background: var(--h-surface-2); border-bottom: 1px solid var(--h-line); }
  .tabs { display: flex; flex: 1; min-width: 0; overflow-x: auto; position: relative; scrollbar-width: none; padding: 6px 4px 0; }
  .tabs::-webkit-scrollbar { display: none; }
  .tabs button {
    all: unset; cursor: pointer; flex: 0 0 auto; box-sizing: border-box; min-width: 96px; padding: 7px 12px 8px;
    text-align: center; font: 700 12.5px/1.3 var(--h-mono); color: var(--h-muted); border-radius: 9px 9px 0 0; white-space: nowrap;
  }
  .tabs button:hover { background: #e6eaf0; }
  .tabs button:focus-visible, .tnav:focus-visible { outline: 2px solid var(--h-accent); outline-offset: -2px; }
  .tabs button.on { background: var(--h-accent); color: #fff; box-shadow: 0 0 0 2px var(--h-accent); }
  .sep { flex: 0 0 1px; background: var(--h-line-strong); margin: 8px 6px; }
  .tnav {
    all: unset; cursor: pointer; flex: 0 0 34px; display: flex; align-items: center; justify-content: center;
    font: 700 22px system-ui, sans-serif; color: var(--h-accent); background: var(--h-surface-2);
  }
  .tnav.l { border-right: 1px solid var(--h-line); }
  .tnav.r { border-left: 1px solid var(--h-line); }
  .tnav[disabled] { color: var(--h-line-strong); cursor: default; }
  .tnav.hide { display: none; }
  .where { font: 700 12px var(--h-mono); color: var(--h-muted); padding: 6px 20px; border-bottom: 1px solid var(--h-line); background: var(--h-surface); }
  .where b { color: var(--h-accent); }
  @media (max-width: 700px) {
    .tabs button { min-width: 84px; padding: 7px 9px 8px; }
  }
</style>
