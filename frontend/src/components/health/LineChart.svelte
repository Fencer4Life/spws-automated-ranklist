<!-- The line chart of the Health dashboard, the function `lineChart` of the
     accepted mock: one dot for each value, a thin dashed line that connects the
     dots of one series, value labels where they fit, limit lines, and a pointer
     that shows each value of one dot. A value that is absent has no dot.
     ADR-126. Tests: HDASH.23–24. -->
<div class="chart" {@attach watchWidth}>
  {#if n}
    <svg viewBox="0 0 {W} {H}" role="img" aria-label={label} bind:this={svg}>
      {#each grid as g (g.v)}
        <line x1={L} x2={W - R} y1={Y(g.v)} y2={Y(g.v)} stroke={g.v ? '#e7e7e7' : '#c2c2c2'} stroke-width="1" />
        <text class="ytick" x={L - 8} y={Y(g.v) + 4} text-anchor="end" font-size="11.5" fill="#666">{tickText(g.v, tk.step)}</text>
      {/each}
      {#each xLabels as i (i)}
        <text x={X(i)} y={H - 9} text-anchor={i === 0 && n > 1 ? 'start' : 'middle'} font-size="11.5" fill="#666">{series[0].pts[i].label.replace(weekPrefix, '')}</text>
      {/each}
      {#each lines as l (l.label)}
        <line class="limit" x1={L} x2={W - R} y1={Y(l.y)} y2={Y(l.y)} stroke={l.color} stroke-width="1.5" stroke-dasharray="6 4" />
        {#if small}
          <text x={W - R - 4} y={Y(l.y) - 5} text-anchor="end" font-size="11" fill="#191919" stroke="#fff" stroke-width="3" paint-order="stroke">{l.label}</text>
        {:else}
          <text x={W - R + 6} y={Y(l.y) + 4} font-size="11.5" fill="#191919">{l.label}</text>
        {/if}
      {/each}
      {#each series as s (s.name)}
        <path class="series" d={path(s)} fill="none" stroke={s.color} stroke-width="1.1" stroke-linejoin="round" stroke-dasharray="4 4" opacity="0.8" />
        {#each s.pts as p, i (i)}
          {#if p.y !== null}
            <circle class="dot" cx={X(i)} cy={Y(p.y)} r={radius} fill={s.hollow ? '#fff' : s.color} stroke={s.hollow ? s.color : '#fff'} stroke-width={s.hollow ? 1.6 : radius >= 2.8 ? 1.5 : 0} />
            {#if labels && (n - 1 - i) % every === 0}
              <text class="val" x={Math.min(X(i), W - R - 2)} y={Y(p.y) - 9} text-anchor={i === n - 1 && n > 1 ? 'end' : 'middle'} font-size="11" font-weight="600" fill="#191919" stroke="#fff" stroke-width="3" paint-order="stroke">{value(p.y)}</text>
            {/if}
          {/if}
        {/each}
      {/each}
      {#each ends as e (e.name)}
        <circle cx={W - R + 8} cy={e.y - 4} r="4" fill={e.hollow ? '#fff' : e.color} stroke={e.color} stroke-width="1.6" />
        <text class="end" x={W - R + 16} y={e.y} font-size="12" fill="#191919">{e.name}</text>
      {/each}
      <line class="cross" y1={T} y2={H - B} x1={cross === null ? 0 : X(cross)} x2={cross === null ? 0 : X(cross)} stroke="#191919" stroke-width="1" opacity={cross === null ? 0 : 0.35} />
      <rect class="hit" x={L} y={T} width={W - L - R} height={H - T - B} fill="transparent" role="presentation" onmousemove={point} onmouseleave={leave} />
    </svg>
    {#if n > 120}
      <p class="small">{ht('chart_points', { n: fmt(n) })}</p>
    {/if}
  {/if}
  <div class="tip" style:display={tip ? 'block' : 'none'} style:left="{tip?.x ?? 0}px" style:top="{tip?.y ?? 0}px">
    {#if tip}
      <b>{tip.title}</b>
      {#each tip.rows as r (r.name)}
        <br /><span class="swatch" style:background={r.hollow ? '#fff' : r.color} style:border-color={r.color}></span>{r.name}: <b>{r.y === null ? '–' : unit ? `${value(r.y)} ${unit}` : value(r.y)}</b>
      {/each}
    {/if}
  </div>
</div>

<script lang="ts">
  import { ticks, tickText, fmt, f1 } from '../../lib/health/ticks'
  import { ht } from '../../lib/health/text'

  interface Series {
    name: string
    color: string
    /** An empty dot: the second series of one colour (a desktop against a phone). */
    hollow?: boolean
    pts: { label: string; y: number | null }[]
  }

  let {
    series,
    label,
    lines = [],
    labels = false,
    unit = '',
    height = 300,
    right = 110,
    width,
  }: {
    series: Series[]
    /** The text of the chart for a screen reader. */
    label: string
    /** The limit lines: a dashed line across the chart, with its text. */
    lines?: { y: number; label: string; color: string }[]
    /** Show the value at the dots. */
    labels?: boolean
    /** The unit of the values, for example MB. A value then has one decimal. */
    unit?: string
    height?: number
    /** The space at the right, for the names of the series and the texts of the limit lines. */
    right?: number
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
  let svg: SVGSVGElement | undefined = $state()
  let cross: number | null = $state(null)
  let tip: { x: number; y: number; title: string; rows: { name: string; color: string; hollow?: boolean; y: number | null }[] } | null = $state(null)

  const W = $derived(width ?? (measured || 720))
  const H = $derived(height)
  const small = $derived(W < 520)
  const L = $derived(small ? 40 : 52)
  const R = $derived(small ? 14 : right)
  const T = $derived(labels ? 26 : 14)
  const B = 30
  const n = $derived(series.length ? series[0].pts.length : 0)
  const tk = $derived.by(() => {
    let top = 0
    for (const s of series) for (const p of s.pts) if (p.y !== null && p.y > top) top = p.y
    for (const l of lines) if (l.y > top) top = l.y
    return ticks(top)
  })
  const grid = $derived(Array.from({ length: Math.floor(tk.max / tk.step + 1e-9) + 1 }, (_, g) => ({ v: g * tk.step })))
  const X = $derived((i: number) => (n <= 1 ? L + (W - L - R) / 2 : L + (i * (W - L - R)) / (n - 1)))
  const Y = $derived((v: number) => T + (H - T - B) * (1 - v / tk.max))
  const value = $derived((v: number) => (unit ? f1(v) : fmt(v)))
  // The x axis shows the day of a week with no words: "week of 7 Dec 26" is "7 Dec 26" there.
  const weekPrefix = $derived(ht('week_of', { day: '' }))

  // A label on the x axis for each few dots, so that the texts do not cover each other.
  const xLabels = $derived.by(() => {
    const step = Math.max(1, Math.ceil(n / (W < 420 ? 3 : W < 700 ? 5 : 8)))
    const out: number[] = []
    for (let i = 0; i < n; i += step) out.push(i)
    return out
  })
  const radius = $derived(n <= 40 ? 4 : n <= 120 ? 2.8 : n <= 400 ? 1.8 : 1.1)
  // A value label at each `every` dots, counted from the last dot, which always has one.
  const every = $derived.by(() => {
    // 1.3: the label of the last dot ends at the dot, so it needs more space than a label in the centre.
    const lw = (value(tk.max).length * 6.6 + 10) * 1.3
    return Math.max(1, Math.ceil(n / Math.max(2, Math.floor((W - L - R) / lw))))
  })

  function path(s: Series): string {
    let d = ''
    let pen = false
    s.pts.forEach((p, i) => {
      if (p.y === null) {
        pen = false
        return
      }
      d += `${pen ? 'L' : 'M'}${X(i).toFixed(1)},${Y(p.y).toFixed(1)}`
      pen = true
    })
    return d
  }

  // The names at the end of the lines: two to four series, on a wide chart.
  const ends = $derived.by(() => {
    if (small || series.length < 2 || series.length > 4) return []
    const out: { name: string; color: string; hollow?: boolean; y: number }[] = []
    for (const s of series) {
      const last = [...s.pts].reverse().find((p) => p.y !== null)
      if (last && last.y !== null) out.push({ name: s.name, color: s.color, hollow: s.hollow, y: Y(last.y) })
    }
    out.sort((a, b) => a.y - b.y)
    let below = -99
    for (const e of out) {
      e.y = Math.max(e.y + 4, below + 14)
      below = e.y
    }
    return out
  })

  function point(ev: MouseEvent) {
    if (!n || !svg) return
    const box = svg.getBoundingClientRect()
    const px = box.width ? ((ev.clientX - box.left) * W) / box.width : ev.clientX
    const i = n <= 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((px - L) / ((W - L - R) / (n - 1)))))
    cross = i
    const rows = series
      .map((s) => ({ name: s.name, color: s.color, hollow: s.hollow, y: s.pts[i]?.y ?? null }))
      .sort((a, b) => (b.y ?? -1) - (a.y ?? -1))
    let x = ev.clientX + 14
    let y = ev.clientY + 14
    if (x + 310 > window.innerWidth) x = Math.max(4, ev.clientX - 310)
    if (y + 40 + rows.length * 18 > window.innerHeight) y = Math.max(4, ev.clientY - 50 - rows.length * 18)
    tip = { x, y, title: series[0].pts[i].label, rows }
  }

  function leave() {
    cross = null
    tip = null
  }
</script>

<style>
  .chart { position: relative; }
  svg { width: 100%; height: auto; display: block; }
  svg text { font-family: system-ui, sans-serif; }
  .small { font-size: 13px; color: var(--h-muted); margin: 4px 0 0; }
  .tip {
    position: fixed; pointer-events: none; background: #101418; color: #fff; font: 12.5px/1.45 system-ui, sans-serif;
    padding: 8px 10px; border-radius: 8px; max-width: 300px; z-index: 9; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  }
  .tip b { font-weight: 700; }
  .swatch { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 6px; border: 1px solid; box-sizing: border-box; }
</style>
