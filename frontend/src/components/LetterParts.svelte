<!-- FR-203 — the Parts page of the invitation letter, „Elementy do komunikatu”
     (plan doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 2,
     signed 21 Dec 2026; ADR-133). The organizer takes the Word file, single parts
     or nothing. The page needs no account and asks for no input. Each part comes
     from lib/letterContent.ts, as on the Letter page and in the Word file. -->
<svelte:boundary onerror={() => renderError('letter-parts')}>
<div class="lp-page" {@attach telemetry('letter-parts')}>
  <article class="lp-card lp-screen">
    <header class="lp-head">
      <div class="lp-bar"><span class="lp-kicker">{t('parts_title')}</span><LangToggle /></div>
      <h1 data-field="parts-name">{name}</h1>
      <p class="lp-sub" data-field="parts-sub">{[event.txt_code, event.txt_location, dates].filter(Boolean).join(' · ')}</p>
    </header>

    <p class="lp-lead"><strong>{t('parts_lead_strong')}</strong> {t('parts_lead')}</p>
    <button data-tm="parts-word" type="button" class="lp-primary" onclick={downloadWord} disabled={busy}>{t('parts_word')}</button>
    <div class="lp-two">
      <button data-tm="parts-pdf" type="button" class="lp-secondary" onclick={printLetter}>{t('parts_pdf')}</button>
      <button data-tm="parts-copy-all" type="button" class="lp-secondary" onclick={copyAll}>
        {copied === 'all' ? t('parts_copied') : t('parts_copy_all')}
      </button>
    </div>
    <!-- FR-206: the ready post for Facebook, and one picture with the QR codes. -->
    <div class="lp-post" data-field="parts-post">
      <button data-tm="parts-copy-post" type="button" class="lp-secondary" onclick={copyPost}>
        {copied === 'post' ? t('parts_copied') : t('parts_copy_post')}
      </button>
      {#if postCodes.length > 0}
        <button data-tm="parts-post-qr-copy" type="button" class="lp-secondary" onclick={copyPostPicture}>
          {copied === 'post-qr' ? t('parts_copied') : t('parts_post_qr_copy')}
        </button>
        <button data-tm="parts-post-qr-png" type="button" class="lp-secondary" onclick={downloadPostPicture}>{t('parts_qr_png')}</button>
      {/if}
    </div>
    <p class="lp-post-hint" data-field="parts-post-hint">{t('parts_post_hint')}</p>
    {#if error}
      <p class="lp-error" data-field="parts-error">{error}</p>
    {/if}

    <h2 class="lp-kicker lp-section">{t('parts_single')}</h2>
    <div class="lp-grid">
      {#each parts as part (part.id)}
        {#if part.id === 'when-where'}
          <p class="lp-tip" data-field="parts-tip">{t('parts_tip')}</p>
        {/if}
        <section class="lp-part" data-part={part.id}>
          {#if part.kind === 'qr'}
            <!-- qrSvg draws only squares from our own link text: no outside markup. -->
            <div class="lp-qr">{@html qrImages[part.id] ?? ''}</div>
          {/if}
          <div class="lp-body">
            <h3>{part.title}</h3>
            <p class="lp-summary">
              <span>{part.summary}</span>
              {#if part.kind === 'qr' && part.link}
                <!-- A small button next to the link: the organizer need not select the long text. -->
                <button
                  data-tm="parts-link-copy"
                  type="button"
                  class="lp-link-copy"
                  class:done={copied === `${part.id}-link`}
                  aria-label={copied === `${part.id}-link` ? t('parts_copied') : t('parts_link_copy')}
                  title={copied === `${part.id}-link` ? t('parts_copied') : t('parts_link_copy')}
                  onclick={() => copyLink(part)}
                >
                  {#if copied === `${part.id}-link`}
                    <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3.2 3.2L13 5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
                  {:else}
                    <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 3.2V3A1.5 1.5 0 0 0 9 1.5H4A1.5 1.5 0 0 0 2.5 3v5A1.5 1.5 0 0 0 4 9.5h.2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
                  {/if}
                </button>
              {/if}
            </p>
            <div class="lp-buttons">
              {#if part.kind === 'qr'}
                <button data-tm="parts-qr-copy" type="button" onclick={() => copyQr(part)}>
                  {copied === part.id ? t('parts_copied') : t('parts_qr_copy')}
                </button>
                <button data-tm="parts-qr-png" type="button" onclick={() => downloadPng(part)}>{t('parts_qr_png')}</button>
              {:else}
                <button data-tm="parts-copy" type="button" onclick={() => copyPart(part)}>
                  {copied === part.id ? t('parts_copied') : t('parts_copy')}
                </button>
              {/if}
            </div>
          </div>
        </section>
      {/each}
    </div>

    <p class="lp-own" data-field="parts-own"><strong>{t('parts_own_strong')}</strong> {t('parts_own')}</p>
  </article>

  <!-- The print view: „Pobierz PDF” prints this letter on A4 (decision P9 A). -->
  <article class="lp-print" aria-hidden="true">
    <p class="lp-print-kicker">{t('letter_title')}</p>
    <h1>{name}</h1>
    <p class="lp-print-code">{event.txt_code} · {weapons}</p>
    {#each parts.filter((p) => p.kind === 'text') as part (part.id)}
      <!-- The parts are our own markup: each value is escaped in lib/letterContent.ts. -->
      <div class="lp-print-part">{@html part.html}</div>
    {/each}
    <div class="lp-print-codes">
      {#each parts.filter((p) => p.kind === 'qr') as part (part.id)}
        <figure>{@html qrImages[part.id] ?? ''}<figcaption>{part.title}</figcaption></figure>
      {/each}
    </div>
  </article>
</div>
</svelte:boundary>

<script lang="ts">
  import { onMount } from 'svelte'
  import { telemetry, renderError } from '../lib/telemetry/attach'
  import LangToggle from './LangToggle.svelte'
  import { t, getLocale } from '../lib/locale.svelte'
  import { assetUrl } from '../lib/assetBase'
  import {
    dateRange, eventFullName, letterFullText, letterLinks, letterParts, letterPost, letterWeapons, postLinks, weaponName,
    type LetterEnv, type LetterEvent, type LetterPart,
  } from '../lib/letterContent'

  let {
    event,
    env,
    registerPage,
  }: {
    event: LetterEvent
    /** The environment of the page: the post uses the short links only on PROD. */
    env: LetterEnv
    /** The address of register.html. */
    registerPage: string
  } = $props()

  // The QR module and the Word module load on demand: a fencer on the Letter page
  // never downloads the Word library (LDOCX.05).
  const loadQr = () => import('../lib/qrCode')
  const loadDocx = () => import('../lib/letterDocx')

  const locale = $derived(getLocale())
  const name = $derived(eventFullName(event.txt_code, event.txt_name, locale))
  const dates = $derived(dateRange(event.dt_start, event.dt_end, locale))
  const weapons = $derived(letterWeapons(event).map((w) => weaponName(w, locale)).join(' · '))
  // The parts and the Word file use the stored links. The post uses the short links on PROD.
  const links = $derived(letterLinks(event))
  const linksOfPost = $derived(postLinks(event, env))
  const parts = $derived(letterParts(event, links, locale))

  let qrImages = $state<Record<string, string>>({})
  let copied = $state<string | null>(null)
  let error = $state('')
  let busy = $state(false)
  let copiedTimer: ReturnType<typeof setTimeout> | undefined

  async function drawCodes(list: LetterPart[]) {
    const { qrSvg } = await loadQr()
    const images: Record<string, string> = {}
    for (const part of list) if (part.kind === 'qr' && part.link) images[part.id] = qrSvg(part.link)
    qrImages = images
  }
  onMount(() => { void drawCodes(parts) })
  $effect(() => { void drawCodes(parts) })

  function said(id: string) {
    copied = id
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => (copied = null), 2000)
  }

  function fail(e: unknown) {
    error = `${t('parts_error')} (${e instanceof Error ? e.message : String(e)})`
  }

  async function writeBoth(id: string, text: string, html: string) {
    error = ''
    try {
      await navigator.clipboard.write([
        new ClipboardItem({
          'text/html': new Blob([html], { type: 'text/html' }),
          'text/plain': new Blob([text], { type: 'text/plain' }),
        }),
      ])
      said(id)
    } catch {
      // A browser with no formatted copy still copies the plain text.
      try {
        await navigator.clipboard.writeText(text)
        said(id)
      } catch (e) {
        fail(e)
      }
    }
  }

  // FR-206 — a Facebook post takes plain text only, so the copy is plain text. The
  // picture is a second copy: one paste cannot carry the text and the picture.
  const postCodes = $derived(
    [
      { label: t('letter_docx_qr_reg'), link: linksOfPost.registration },
      { label: t('letter_docx_qr_lst'), link: linksOfPost.entryList },
    ].filter((c) => c.link !== ''),
  )

  async function copyPost() {
    error = ''
    try {
      await navigator.clipboard.writeText(letterPost(event, linksOfPost, locale))
      said('post')
    } catch (e) {
      fail(e)
    }
  }

  async function postPicture(): Promise<Blob> {
    const { postQrPngBlob } = await loadQr()
    return postQrPngBlob(name, postCodes)
  }

  const copyPostPicture = () => writePicture('post-qr', postPicture())

  async function downloadPostPicture() {
    error = ''
    try {
      const { postPictureFileName } = await loadQr()
      saveFile(await postPicture(), postPictureFileName(event.txt_code))
    } catch (e) {
      fail(e)
    }
  }

  async function copyLink(part: LetterPart) {
    error = ''
    try {
      await navigator.clipboard.writeText(part.link ?? '')
      said(`${part.id}-link`)
    } catch (e) {
      fail(e)
    }
  }

  const copyPart = (part: LetterPart) => writeBoth(part.id, part.text, part.html)

  function copyAll() {
    const all = letterFullText(event, parts, locale)
    return writeBoth('all', all.text, all.html)
  }

  async function pngBlob(part: LetterPart): Promise<Blob> {
    const { qrPngBytes } = await loadQr()
    return new Blob([qrPngBytes(part.link ?? '', 12) as BlobPart], { type: 'image/png' })
  }

  // A picture goes to the clipboard in the tap itself: Safari and iOS refuse a
  // write that comes after a wait. So the picture is a promise inside the item,
  // and the browser waits for it.
  function writePicture(id: string, picture: Promise<Blob>) {
    error = ''
    try {
      navigator.clipboard.write([new ClipboardItem({ 'image/png': picture })]).then(() => said(id), fail)
    } catch (e) {
      // a browser with no ClipboardItem
      picture.catch(() => {})
      fail(e)
    }
  }

  const copyQr = (part: LetterPart) => writePicture(part.id, pngBlob(part))

  function saveFile(blob: Blob, fileName: string) {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = fileName
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function downloadPng(part: LetterPart) {
    error = ''
    try {
      const { qrFileName } = await loadQr()
      const kind = part.id === 'qr-reg' ? 'reg' : part.id === 'qr-lst' ? 'lst' : 'map'
      saveFile(await pngBlob(part), qrFileName(event.txt_code, kind, 'png'))
    } catch (e) {
      fail(e)
    }
  }

  async function logoBytes(): Promise<Uint8Array | undefined> {
    try {
      const reply = await fetch(assetUrl('SPWS-logo.png'))
      return reply.ok ? new Uint8Array(await reply.arrayBuffer()) : undefined
    } catch {
      return undefined
    }
  }

  async function downloadWord() {
    error = ''
    busy = true
    try {
      const { buildLetterDocx, letterDocxName } = await loadDocx()
      const bytes = await buildLetterDocx(event, links, locale, { logo: await logoBytes() })
      const type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
      saveFile(new Blob([bytes as BlobPart], { type }), letterDocxName(event.txt_code))
    } catch (e) {
      fail(e)
    } finally {
      busy = false
    }
  }

  function printLetter() {
    window.print()
  }
</script>

<style>
  .lp-page {
    --lp-accent: #12467e;
    --lp-red: #b3261e;
    --lp-ink: #161b24;
    --lp-muted: #55606f;
    --lp-line: #d5dae2;
    --lp-soft: #eef3f9;
    background: #eef1f5;
    min-height: 100vh;
    padding: 16px 12px 32px;
    box-sizing: border-box;
    font-family: system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    color: var(--lp-ink);
    font-size: 17px;
    line-height: 1.45;
  }
  .lp-card {
    background: #fff;
    max-width: 860px;
    margin: 0 auto;
    border-radius: 16px;
    box-shadow: 0 4px 18px rgba(0, 0, 0, 0.1);
    overflow: hidden;
    padding-bottom: 20px;
  }
  .lp-head {
    background: linear-gradient(160deg, #0f2f57, #12467e);
    color: #fff;
    padding: 16px 20px 18px;
  }
  .lp-bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .lp-kicker {
    font-size: 13px;
    font-weight: 800;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--lp-accent);
    margin: 0;
  }
  .lp-head .lp-kicker { color: #bcd2ea; }
  h1 { font-family: 'Iowan Old Style', Charter, Georgia, serif; font-size: 28px; line-height: 1.15; margin: 6px 0 4px; }
  .lp-sub { margin: 0; font-size: 14px; color: #dbe7f5; }
  .lp-lead { margin: 16px 20px 0; }
  button { font: inherit; cursor: pointer; }
  .lp-primary {
    display: block;
    width: calc(100% - 40px);
    margin: 12px 20px 0;
    background: var(--lp-red);
    color: #fff;
    border: 0;
    border-radius: 12px;
    padding: 14px 12px;
    font-weight: 800;
    font-size: 18px;
  }
  .lp-primary:disabled { opacity: 0.6; cursor: progress; }
  .lp-two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 10px 20px 0; }
  .lp-secondary {
    background: #fff;
    color: var(--lp-accent);
    border: 2px solid var(--lp-accent);
    border-radius: 12px;
    padding: 11px 8px;
    font-weight: 800;
  }
  .lp-error { margin: 10px 20px 0; font-size: 14px; color: var(--lp-muted); }
  .lp-post { display: grid; grid-template-columns: 1fr; gap: 10px; margin: 10px 20px 0; }
  @media (min-width: 720px) { .lp-post { grid-template-columns: 2fr 2fr 1fr; } }
  .lp-post-hint { margin: 8px 20px 0; font-size: 14px; color: var(--lp-muted); }
  .lp-error { color: var(--lp-red); }
  .lp-section { margin: 22px 20px 0; }
  .lp-grid { display: grid; grid-template-columns: 1fr; gap: 10px; margin: 10px 20px 0; }
  @media (min-width: 720px) { .lp-grid { grid-template-columns: 1fr 1fr; } .lp-tip { grid-column: 1 / -1; } }
  .lp-part {
    display: flex;
    gap: 12px;
    align-items: center;
    border: 1px solid var(--lp-line);
    border-radius: 12px;
    padding: 12px;
  }
  .lp-qr { flex: 0 0 84px; width: 84px; height: 84px; }
  .lp-qr :global(svg) { width: 100%; height: 100%; display: block; }
  .lp-body { flex: 1; min-width: 0; }
  h3 { margin: 0; font-size: 17px; }
  .lp-summary { margin: 2px 0 0; font-size: 14px; color: var(--lp-muted); white-space: pre-line; overflow-wrap: anywhere; }
  .lp-link-copy {
    display: inline-flex; align-items: center; justify-content: center; vertical-align: middle;
    width: 30px; height: 30px; margin: -4px 0 -4px 4px; padding: 0;
    background: #fff; color: var(--lp-accent); border: 1.5px solid var(--lp-line); border-radius: 8px; cursor: pointer;
  }
  .lp-link-copy:hover, .lp-link-copy:focus-visible { border-color: var(--lp-accent); }
  .lp-link-copy.done { color: #1c6b3a; border-color: #1c6b3a; }
  .lp-link-copy svg { width: 16px; height: 16px; display: block; }
  .lp-buttons { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
  .lp-buttons button {
    background: #fff;
    color: var(--lp-accent);
    border: 2px solid var(--lp-accent);
    border-radius: 9px;
    padding: 6px 14px;
    font-weight: 800;
    font-size: 15px;
    min-height: 40px;
  }
  .lp-tip { margin: 0; background: #fbefcf; color: #5c3d00; border-radius: 10px; padding: 10px 12px; font-size: 15px; }
  .lp-own { margin: 18px 20px 0; font-size: 15px; color: var(--lp-muted); }
  .lp-own strong { color: var(--lp-ink); }
  .lp-print { display: none; }

  @media print {
    @page { size: A4; margin: 16mm; }
    .lp-page { background: #fff; padding: 0; min-height: 0; font-size: 11pt; }
    .lp-screen { display: none; }
    .lp-print { display: block; }
    .lp-print h1 { font-size: 22pt; margin: 2pt 0; }
    .lp-print-kicker { font-size: 9pt; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase; color: var(--lp-accent); margin: 0; }
    .lp-print-code { margin: 0 0 8pt; padding-bottom: 6pt; border-bottom: 1.5pt solid var(--lp-accent); color: var(--lp-muted); font-size: 9pt; }
    .lp-print-part { break-inside: avoid; }
    .lp-print-part :global(p) { margin: 0 0 6pt; }
    .lp-print-part :global(table) { margin: 0 0 8pt; }
    .lp-print-codes { display: flex; gap: 14mm; justify-content: center; margin-top: 8mm; break-inside: avoid; }
    .lp-print-codes figure { margin: 0; text-align: center; font-size: 9pt; font-weight: 700; }
    .lp-print-codes :global(svg) { width: 32mm; height: 32mm; display: block; }
  }
</style>
