// The page script of a plain HTML page (rule R2). The generator bundles this
// file and writes it into kalkulator-punktow.html, tabela-punktacji.html and
// their embed/ copies. It is the same Telemetry module as in the Svelte forms.
// ADR-126 (signed 2026-12-08), plan rev 4, releases 3 and 5. Tests: TM.44, TM.44b, TM.44d.
import { configureTelemetry, telemetry } from './attach'
import { watchRead } from './read'
import type { PageNames } from './pages'

export function start(page: PageNames & { form: string }): void {
  try {
    const each = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)]
    for (const [selector, name] of Object.entries(page.names)) {
      each(selector).forEach((el, i) => {
        const n = typeof name === 'string' ? name : name[i]
        if (n) el.dataset.tm = n
      })
    }
    for (const [selector, name] of Object.entries(page.areas)) {
      for (const el of each(selector)) {
        el.dataset.tm = name
        el.dataset.tmKind = 'area'
      }
    }
    // The heat map of the Health dashboard shows this page in a frame, with data-tm-off
    // on the page: the names stay for the picture, and the page counts nothing (ADR-126, release 5).
    if (document.documentElement.hasAttribute('data-tm-off')) return
    // The database address of the page: the same element that the page reads.
    const d = document.querySelector<HTMLElement>('[data-supabase-cert-url]')?.dataset
    const url = (d?.supabaseCertUrl || d?.supabaseProdUrl || '').replace(/\/+$/, '')
    const key = d?.supabaseCertKey || d?.supabaseProdKey || ''
    if (!url || !key) return
    configureTelemetry({
      url,
      key,
      // A stored sign-in session of the project: only an admin has one (rule R7).
      isAdmin: () => localStorage.getItem(`sb-${new URL(url).hostname.split('.')[0]}-auth-token`) !== null,
    })
    telemetry(page.form)(document.body)
    if (page.read) watchRead(document.documentElement, page.form)
  } catch {
    // guard G2: the telemetry never breaks the page
  }
}
