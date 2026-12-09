// The picture page of the Health dashboard. It draws the real components with
// data that the picture script gives (window.__HEALTH__), and never calls a
// database. scripts/health/pictures.mjs builds this page and takes the pictures.
// ADR-126, plan telemetry-implementation-plan rev 4, release 4.
import { mount } from 'svelte'
import HealthDashboard from '../../src/components/health/HealthDashboard.svelte'
// `@sidebar` is the menu component of this checkout, or the file of an earlier
// commit for the picture "before" (the alias of pictures.mjs).
import Sidebar from '@sidebar'
import { setLocale } from '../../src/lib/locale.svelte'

const data = window.__HEALTH__
const target = document.getElementById('target')
// The language of the picture: Polish (the language that the application starts in) or English.
setLocale(data.locale === 'en' ? 'en' : 'pl')

if (data.view === 'menu') {
  mount(Sidebar, {
    target,
    props: { open: true, currentView: data.current ?? 'ranklist', isAdmin: true, onnavigate() {}, onclose() {} },
  })
} else {
  mount(HealthDashboard, {
    target,
    props: {
      env: data.env,
      today: data.today,
      seasonStart: data.seasonStart ?? null,
      load: {
        health: async () => data.health,
        report: async () => data.report,
        saveSecret: async () => {},
        deleteSecret: async () => {},
      },
    },
  })
}
