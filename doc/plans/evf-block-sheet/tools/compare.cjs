// FR-177 picture sheet: compares two capture folders of ftl.cjs, decoded in Chromium (no
// extra dependencies; the method of pixdiff.cjs and rowdiff.cjs of the earlier sheets).
//
// usage: node compare.cjs <frontend dir (for playwright)> <before dir> <after dir> [out.json]
//
// A view with no new block (no entry in <after dir>/blocks.json): every pixel is compared in
// place, and the two pictures must have the same size.
// A view with the new block: the rows above the block's top are compared in place; each
// before-row from the block's top down is compared with the after-row shifted by the block's
// height plus its bottom margin. That shift must be a whole number of pixels.
const path = require('path')
const fs = require('fs')
const { chromium } = require(path.join(process.argv[2], 'node_modules/playwright'))
const [A, B, OUT] = [process.argv[3], process.argv[4], process.argv[5]]
const blocksFile = path.join(B, 'blocks.json')
const blocks = fs.existsSync(blocksFile) ? JSON.parse(fs.readFileSync(blocksFile, 'utf8')) : {}

;(async () => {
  const b = await chromium.launch()
  const p = await b.newPage()
  const results = []
  for (const name of fs.readdirSync(A).filter((f) => f.endsWith('.png')).sort()) {
    const fb = path.join(B, name)
    if (!fs.existsSync(fb)) {
      results.push({ name, missing: true })
      continue
    }
    const blk = blocks[name] || null
    const r = await p.evaluate(
      async ([x, y, blk]) => {
        const load = async (s) => {
          const img = await createImageBitmap(await (await fetch('data:image/png;base64,' + s)).blob())
          const c = new OffscreenCanvas(img.width, img.height)
          const g = c.getContext('2d')
          g.drawImage(img, 0, 0)
          return { w: img.width, h: img.height, d: g.getImageData(0, 0, img.width, img.height).data }
        }
        const [i, j] = [await load(x), await load(y)]
        // The number of differing pixels in one row pair, and their x-range.
        let x0 = 1e9
        let x1 = -1
        const rowDiff = (ri, rj) => {
          let n = 0
          x0 = 1e9
          x1 = -1
          for (let c = 0; c < i.w; c++) {
            const a = (ri * i.w + c) * 4
            const bb = (rj * j.w + c) * 4
            if (i.d[a] !== j.d[bb] || i.d[a + 1] !== j.d[bb + 1] || i.d[a + 2] !== j.d[bb + 2] || i.d[a + 3] !== j.d[bb + 3]) {
              n++
              x0 = Math.min(x0, c)
              x1 = Math.max(x1, c)
            }
          }
          return n
        }
        if (i.w !== j.w) return { size: `${i.w}x${i.h} vs ${j.w}x${j.h}`, error: 'width differs' }
        if (!blk) {
          if (i.h !== j.h) return { size: `${i.w}x${i.h} vs ${j.w}x${j.h}`, error: 'height differs' }
          let diff = 0
          for (let r = 0; r < i.h; r++) diff += rowDiff(r, r)
          return { size: `${i.w}x${i.h}`, diff }
        }
        const top = Math.round(blk.top)
        const shift = blk.outer
        if (!Number.isInteger(shift)) return { error: `the block's height ${shift} is not a whole number of pixels` }
        if (j.h - i.h !== shift) return { size: `${i.w}x${i.h} vs ${j.w}x${j.h}`, error: `height grew by ${j.h - i.h}, the block takes ${shift}` }
        let above = 0
        for (let r = 0; r < top; r++) above += rowDiff(r, r)
        const runs = []
        let below = 0
        let cur = null
        for (let r = top; r < i.h; r++) {
          const n = rowDiff(r, r + shift)
          below += n
          if (n) {
            if (cur && cur.to === r - 1) {
              cur.to = r
              cur.px += n
              cur.x0 = Math.min(cur.x0, x0)
              cur.x1 = Math.max(cur.x1, x1)
            } else {
              cur = { from: r, to: r, px: n, x0, x1 }
              runs.push(cur)
            }
          }
        }
        return { size: `${i.w}x${i.h} vs ${j.w}x${j.h}`, top, shift, above, below, runs }
      },
      [fs.readFileSync(path.join(A, name)).toString('base64'), fs.readFileSync(fb).toString('base64'), blk],
    )
    results.push({ name, ...r })
  }
  if (OUT) fs.writeFileSync(OUT, JSON.stringify(results, null, 1))
  for (const r of results) {
    if (r.missing) console.log(r.name, 'MISSING')
    else if (r.error) console.log(r.name, 'ERROR', r.error, r.size || '')
    else if (r.shift === undefined) console.log(r.name, r.diff === 0 ? 'identical' : `DIFFERENT diff=${r.diff}`)
    else console.log(r.name, `block at row ${r.top}, +${r.shift} px; above ${r.above} px differ; below ${r.below} px differ in ${r.runs.length} run(s)`)
  }
  await b.close()
})()
