<!-- The column chart of the Health dashboard, the function `colChart` of the
     accepted mock: one column for each value, with a round top, its value above
     it where it fits, and the text of the column at the pointer.
     ADR-126. Test: HDASH.25. -->
<div class="chart" {@attach watchWidth}>
  <svg viewBox="0 0 {W} {H}" role="img" aria-label={label}>
    {#each grid as g (g.v)}
      <line x1={L} x2={W - R} y1={Y(g.v)} y2={Y(g.v)} stroke={g.v ? '#e7e7e7' : '#c2c2c2'} />
      <text x={L - 8} y={Y(g.v) + 4} text-anchor="end" font-size="11.5" fill="#666">{tickText(g.v, tk.step)}</text>
    {/each}
    {#each cols as c, i (i)}
      {@const x = L + i * bw + bw * 0.22}
      {@const w = bw * 0.56}
      <path class="col" d={bar(x, w, c.y)} fill={color} role="presentation" onmousemove={(ev) => point(ev, c.tip)} onmouseleave={() => (tip = null)} />
      {#if c.y > 0 && (bw >= 30 || c.y === top)}
        <text class="val" x={x + w / 2} y={Y(c.y) - 5} text-anchor="middle" font-size="11.5" fill="#191919">{f1(c.y)}</text>
      {/if}
      {#if bw >= 20 || i % 3 === 0}
        <text class="xlabel" x={x + w / 2} y={H - 9} text-anchor="middle" font-size="11.5" fill="#666">{c.label}</text>
      {/if}
    {/each}
  </svg>
  <div class="tip" style:display={tip ? 'block' : 'none'} style:left="{tip?.x ?? 0}px" style:top="{tip?.y ?? 0}px">{tip?.text ?? ''}</div>
</div>

<script lang="ts">
  import { ticks, tickText, f1 } from '../../lib/health/ticks'

  let {
    cols,
    label,
    color = '#257de0',
    height = 240,
    width,
  }: {
    cols: { label: string; y: number; tip: string }[]
    /** The text of the chart for a screen reader. */
    label: string
    color?: string
    height?: number
    /** A fixed width. If absent, the chart draws at the width of its box. */
    width?: number
  } = $props()

  let measured = $state(0)

  // The chart draws at the width of its box, so its text stays readable on a phone.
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
  let tip: { x: number; y: number; text: string } | null = $state(null)

  const W = $derived(width ?? (measured || 480))
  const H = $derived(height)
  const L = 40
  const R = 8
  const T = 18
  const B = 30
  const top = $derived(Math.max(0, ...cols.map((c) => c.y)))
  const tk = $derived(ticks(Math.max(top, 0.1)))
  const grid = $derived(Array.from({ length: Math.floor(tk.max / tk.step + 1e-9) + 1 }, (_, g) => ({ v: g * tk.step })))
  const Y = $derived((v: number) => T + (H - T - B) * (1 - v / tk.max))
  const bw = $derived(cols.length ? (W - L - R) / cols.length : W - L - R)

  // A column with a round top, anchored to the baseline. A short column gets a smaller radius.
  function bar(x: number, w: number, v: number): string {
    const base = Y(0)
    const y = Y(v)
    const r = Math.max(0, Math.min(4, base - y, w / 2))
    if (base - y <= 0) return ''
    return `M${x},${base}V${y + r}q0,${-r} ${r},${-r}H${x + w - r}q${r},0 ${r},${r}V${base}Z`
  }

  function point(ev: MouseEvent, text: string) {
    let x = ev.clientX + 14
    let y = ev.clientY + 14
    if (x + 310 > window.innerWidth) x = Math.max(4, ev.clientX - 310)
    if (y + 60 > window.innerHeight) y = Math.max(4, ev.clientY - 60)
    tip = { x, y, text }
  }
</script>

<style>
  .chart { position: relative; }
  svg { width: 100%; height: auto; display: block; }
  svg text { font-family: system-ui, sans-serif; }
  .tip {
    position: fixed; pointer-events: none; background: #101418; color: #fff; font: 12.5px/1.45 system-ui, sans-serif;
    padding: 8px 10px; border-radius: 8px; max-width: 300px; z-index: 9; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  }
</style>
