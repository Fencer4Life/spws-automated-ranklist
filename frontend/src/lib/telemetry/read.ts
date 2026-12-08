// The read counts of a page of text (design decision 4, mock rev 3): one use of
// read-half when the middle of the text shows, one use of read-end when its end
// shows. It adds no element: it watches two elements that the text already has.
// It works inside the frame of <spws-document> too, where the page never scrolls.
// ADR-126 (signed 2026-12-08), names page rev 3. Test: TM.43.
import { mark } from './attach'

/** The first element at or below the middle of the text, and its last element. */
function middleAndEnd(root: HTMLElement): Element[] {
  const top = root.getBoundingClientRect().top
  const middle = root.scrollHeight / 2
  let half: Element | undefined
  let end: Element | undefined
  for (const el of root.querySelectorAll('*')) {
    const r = el.getBoundingClientRect()
    if (!r.height) continue
    if (!half && r.top - top + root.scrollTop >= middle) half = el
    end = el
  }
  return half && end ? [half, end] : []
}

export function watchRead(root: HTMLElement, form: string, targets?: Element[]): () => void {
  try {
    if (typeof IntersectionObserver === 'undefined') return () => undefined
    const [half, end] = targets ?? middleAndEnd(root)
    if (!half || !end) return () => undefined
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue
        mark(e.target === half ? 'read-half' : 'read-end', form)
        io.unobserve(e.target)
        // One element can be the middle and the end of a short text.
        if (half === end) mark('read-end', form)
      }
    })
    io.observe(half)
    if (end !== half) io.observe(end)
    return () => io.disconnect()
  } catch {
    return () => undefined // guard G2
  }
}
