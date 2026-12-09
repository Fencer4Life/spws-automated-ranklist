<!-- The heat map of a form tab (decision M1 A): the real form with its example
     data, with a coloured box on each UI element. A form whose example data
     does not show its controls gets a sketch: one box for each UI element.
     The frame has the origin of the dashboard (srcdoc), so this component reads
     the place of each element itself (lib/health/heatmap.ts). The frame is
     inert: the admin cannot click the form, and the form sends no count.
     A window (rule R9) takes the frame of its opener form: when the page is
     still, the heat map clicks the opener, and then reads only the places inside
     the root of the window. ADR-126, release 5; the drilldown plan of 9 Dec 2026.
     Tests: HFORM.21–22, HFORM.26, e2e/health-heatmap.spec.ts. -->
<svelte:window bind:innerWidth />
<div class="heatwrap">
  <div class="card">
    <h4>{metric === 'use' ? ht('heat_use') : ht('heat_conf')}</h4>
    <p class="sub">
      {#if !frame}{ht('heat_sketch')}
      {:else if status === 'failed'}{ht('heat_failed')}
      {:else if status === 'loading'}{ht('heat_loading')}
      {:else}{width === PHONE_WIDTH ? ht('heat_frame_phone') : ht('heat_frame_desktop')}{/if}
    </p>
    <span class="seg" role="group" aria-label={ht('aria_metric')}>
      <button class:on={metric === 'use'} aria-pressed={metric === 'use'} onclick={() => (metric = 'use')}>{ht('metric_use')}</button>
      <button class:on={metric === 'conf'} aria-pressed={metric === 'conf'} onclick={() => (metric = 'conf')}>{ht('metric_conf')}</button>
    </span>
    <div class="viewport" {@attach watchWidth} style:height="{stageHeight * scale}px">
      <div class="stage" style:width="{width}px" style:height="{stageHeight}px" style:transform="scale({scale})">
        {#if frame && status !== 'failed' && srcdoc}
          {#key srcdoc}
            <iframe
              bind:this={frameEl}
              title={ht('aria_frame', { form: formName(form) })}
              {srcdoc}
              width={width}
              height={FRAME_HEIGHT}
              tabindex="-1"
              inert
              aria-hidden="true"
              onload={start}
            ></iframe>
          {/key}
        {/if}
        <svg class="overlay" class:sketch={!showFrame} viewBox="0 0 {width} {stageHeight}" width={width} height={stageHeight} role="img" aria-label={ht('aria_heat', { form: formName(form) })}>
          {#each boxes as b, i (i)}
            <rect
              class="box"
              data-name={b.name}
              x={b.x} y={b.y} width={b.w} height={b.h} rx="6"
              fill={b.fill}
              fill-opacity={showFrame ? (b.step < 0 ? 0 : 0.72) : 1}
              stroke={b.step < 0 ? '#b3bdcc' : showFrame ? b.fill : '#fff'}
              stroke-width={b.step < 0 ? 1 : 2}
              stroke-dasharray={b.step < 0 ? '4 3' : undefined}
              role="presentation"
              onmousemove={(ev) => point(ev, b.name)}
              onmouseleave={() => (tip = null)}
            />
            {#if !showFrame}
              <text x={b.x + 8} y={b.y + Math.min(b.h / 2 + 4, 18)} font-size="11.5" font-weight="700" fill={b.ink}>{short(b.name, b.w)}</text>
            {/if}
            <text class="val" x={b.x + b.w - 6} y={b.y + Math.min(b.h / 2 + 4, 18)} text-anchor="end" font-size="11.5" font-weight="700" fill={showFrame ? '#191919' : b.ink} stroke={showFrame ? '#fff' : 'none'} stroke-width="3" paint-order="stroke">{b.value > 0 ? f1(b.value) : '0'}</text>
          {/each}
        </svg>
      </div>
    </div>
    <div class="ramp">
      <span class="zero"></span> 0 &nbsp; {ht('ramp_less')}
      {#each metric === 'use' ? RAMP_USE : RAMP_CONF as c (c)}<i style:background={c}></i>{/each}
      {ht('ramp_more')} · {ht('ramp_note')}
    </div>
    {#if showFrame}
      <p class="small">{ht('heat_cover', { n: covered, total: names.length })}</p>
    {/if}
  </div>
  <div class="card notes">
    <h4>{ht('notes_title')}</h4>
    <p class="sub">{ht('notes_sub')}</p>
    <ul>
      {#if notes.most}
        <li><b>{ht('note_most_k')}</b> <code>{notes.most.name}</code>, {ht('note_most', { n: f1(notes.most.per100) })}</li>
      {:else}
        <li>{ht('note_none')}</li>
      {/if}
      {#if notes.cold.length}
        <li><b>{ht('note_cold_k')}</b> {#each notes.cold as n, i (n)}{i ? ', ' : ''}<code>{n}</code>{/each}. {ht('note_cold')}</li>
      {/if}
      {#if notes.confused}
        <li><b>{ht('note_conf_k')}</b> <code>{notes.confused.name}</code>, {ht('note_conf', { n: f1(notes.confused.conf100) })}</li>
      {:else}
        <li>{ht('note_conf_none')}</li>
      {/if}
      {#if notes.gaps.length}
        <li><b>{ht('note_gap_k')}</b> {#each notes.gaps as n, i (n)}{i ? ', ' : ''}<code>{n}</code>{/each}. {ht('note_gap')}</li>
      {/if}
    </ul>
  </div>
  <div class="tip" style:display={tip ? 'block' : 'none'} style:left="{tip?.x ?? 0}px" style:top="{tip?.y ?? 0}px">
    {#if tip && tipRow}
      <b>{tip.name}</b> · {ht(`kind_${elementKind(tip.name, form, kindOf(tip.name))}`)}<br />
      {ht('tip_uses', { n: fmt(tipRow.uses), per100: f1(tipRow.per100) })}<br />
      {ht('tip_devices', { ph: f1(tipRow.ph100), de: f1(tipRow.de100) })}<br />
      {ht('tip_signals', { rage: fmt(tipRow.rage), dead: fmt(tipRow.dead), invalid: fmt(tipRow.invalid) })}
    {:else if tip}
      <b>{tip.name}</b>
    {/if}
  </div>
</div>

<script lang="ts">
  import { onDestroy } from 'svelte'
  import { ht, fmt, f1 } from '../../lib/health/text'
  import { heatNotes, elementKind, type ElementRow } from '../../lib/health/forms'
  import {
    frameOf, findNamed, scopeBottom, PHONE_WIDTH, DESKTOP_WIDTH, FRAME_HEIGHT, RAMP_USE, RAMP_CONF, measure, contentBottom, heatBoxes, sketchPlaces, elementDoc, pageDoc, frameBase,
    type Metric, type Place,
  } from '../../lib/health/heatmap'
  import { formName } from '../../lib/health/tabs'
  import { getAssetBase } from '../../lib/assetBase'
  import type { DeviceFilter } from '../../lib/health/slice'

  let {
    form,
    names,
    rows,
    device,
    onplaces,
  }: {
    form: string
    /** The UI elements of the form in the code. */
    names: string[]
    rows: ElementRow[]
    /** The filter Device: a phone shows the phone layout of the form. */
    device: DeviceFilter
    /** The places that the frame measured, for the kinds of the table. */
    onplaces?: (places: Place[]) => void
  } = $props()

  /** The height of the picture while the frame loads. */
  const LOADING_HEIGHT = 600
  const WAIT_MS = 8000
  const POLL_MS = 250

  let metric: Metric = $state('use')
  let measured = $state(0)
  let status = $state<'loading' | 'ready' | 'failed'>('loading')
  let places: Place[] = $state([])
  let frameHeight = $state(LOADING_HEIGHT)
  let srcdoc = $state('')
  let frameEl: HTMLIFrameElement | undefined = $state()
  let tip: { x: number; y: number; name: string } | null = $state(null)
  let timer: ReturnType<typeof setTimeout> | undefined

  const frame = $derived(frameOf(form))
  let innerWidth = $state(1024)
  // A narrow screen (the breakpoint of the dashboard) shows the phone layout of the form, as the filter Phone does.
  const width = $derived(device === 'phone' || (device !== 'desktop' && innerWidth < 700) ? PHONE_WIDTH : DESKTOP_WIDTH)
  const showFrame = $derived(!!frame && status === 'ready')
  const sketch = $derived(sketchPlaces(names, width))
  const shown = $derived(showFrame ? places : !frame || status === 'failed' ? sketch : [])
  const stageHeight = $derived(
    showFrame ? Math.min(frameHeight, FRAME_HEIGHT) : frame && status === 'loading' ? LOADING_HEIGHT : Math.max(60, ...sketch.map((p) => p.y + p.h + 8)),
  )
  const scale = $derived(measured > 0 ? Math.min(1, measured / width) : 1)
  const boxes = $derived(heatBoxes(shown, rows, metric))
  const notes = $derived(heatNotes(rows))
  // Only a box inside the picture counts: a floating button of a short page is below its end.
  const covered = $derived(new Set(places.filter((p) => p.y < stageHeight).map((p) => p.name)).size)
  const tipRow = $derived(tip ? (rows.find((r) => r.name === tip!.name) ?? null) : null)

  const base = () => frameBase(getAssetBase(), document.baseURI)

  // A new form or a new layout: a new frame.
  $effect(() => {
    const f = frame
    const w = width
    clearTimeout(timer)
    status = 'loading'
    places = []
    srcdoc = ''
    if (!f) return
    void w
    if (f.kind === 'element') {
      srcdoc = elementDoc(f.tag, base())
      return
    }
    const file = f.file
    let gone = false
    fetch(base() + file)
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then((html) => {
        if (!gone) srcdoc = pageDoc(html, base())
      })
      .catch(() => {
        if (!gone) status = 'failed'
      })
    return () => {
      gone = true
    }
  })

  /**
   * Read the places until two reads give the same count, or the wait ends. For a
   * window: first the page until it is still, then one click on the opener, then
   * the places inside the root of the window only.
   */
  function start() {
    clearTimeout(timer)
    const began = Date.now()
    let last = -1
    let opened = !frame?.open
    const tick = () => {
      const doc = frameEl?.contentDocument
      const found = doc ? measure(doc, width, opened ? frame?.scope : undefined) : []
      if (found.length && found.length === last) {
        if (!opened) {
          const opener = doc ? findNamed(doc, frame!.open!) : null
          if (opener) {
            opener.click()
            opened = true
            last = -1
            timer = setTimeout(tick, POLL_MS)
            return
          }
        } else {
          places = found
          frameHeight = doc ? (frame?.scope ? scopeBottom(doc, frame.scope) : contentBottom(doc)) + 16 : LOADING_HEIGHT
          status = 'ready'
          onplaces?.(found)
          return
        }
      }
      last = found.length
      if (Date.now() - began > WAIT_MS) {
        status = 'failed'
        return
      }
      timer = setTimeout(tick, POLL_MS)
    }
    timer = setTimeout(tick, POLL_MS)
  }

  onDestroy(() => clearTimeout(timer))

  // The picture draws at the width of its box: a desktop form is smaller on a narrow screen.
  function watchWidth(node: HTMLElement) {
    const read = () => {
      measured = node.clientWidth
    }
    read()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(read)
    observer.observe(node)
    return () => observer.disconnect()
  }

  const kindOf = (name: string) => places.find((p) => p.name === name)?.kind

  /** A name that is too long for its box ends with an ellipsis. */
  function short(name: string, w: number): string {
    return name.length * 6.4 + 38 > w ? `${name.slice(0, Math.max(4, Math.floor((w - 46) / 6.4)))}…` : name
  }

  function point(ev: MouseEvent, name: string) {
    let x = ev.clientX + 14
    let y = ev.clientY + 14
    if (x + 310 > window.innerWidth) x = Math.max(4, ev.clientX - 310)
    if (y + 110 > window.innerHeight) y = Math.max(4, ev.clientY - 120)
    tip = { x, y, name }
  }
</script>

<style>
  /* One column: a desktop form is 1,024 pixels wide, and a narrow card makes its text too small to read. */
  .heatwrap { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; align-items: start; }
  .seg { display: inline-flex; border: 1px solid var(--h-line-strong); border-radius: 8px; overflow: hidden; margin: 2px 0 10px; }
  .seg button { all: unset; cursor: pointer; padding: 4px 11px; font-size: 13px; border-right: 1px solid var(--h-line); }
  .seg button:last-child { border-right: 0; }
  .seg button.on { background: var(--h-accent); color: #fff; }
  .seg button:focus-visible { outline: 2px solid var(--h-accent); outline-offset: -2px; }
  .viewport { position: relative; overflow: hidden; border: 1px solid var(--h-line); border-radius: 10px; background: #fff; }
  .stage { position: absolute; top: 0; left: 0; transform-origin: top left; }
  iframe { position: absolute; top: 0; left: 0; border: 0; pointer-events: none; background: #fff; }
  .overlay { position: absolute; top: 0; left: 0; }
  .overlay text { pointer-events: none; font-family: system-ui, sans-serif; }
  .ramp { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; color: var(--h-muted); margin-top: 6px; }
  .ramp i { width: 26px; height: 10px; display: inline-block; }
  .ramp .zero { border: 1px dashed var(--h-line-strong); width: 26px; height: 10px; display: inline-block; }
  .notes ul { padding-left: 18px; margin: 6px 0; }
  .notes li { margin: 4px 0; }
  .tip {
    position: fixed; pointer-events: none; background: #101418; color: #fff; font: 12.5px/1.45 system-ui, sans-serif;
    padding: 8px 10px; border-radius: 8px; max-width: 300px; z-index: 9; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  }
  .tip b { font-weight: 700; }
</style>
