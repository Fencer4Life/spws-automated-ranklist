<!--
  ADR-129 release 2 (S3, C3; the sheet approved on 15 Dec 2026): the window that
  confirms "This is a fencer that we have" (MERGE) or "Delete the fencer" (DELETE).
  The caller gives the lines; the window writes nothing itself.
-->
{#if open}
  <div class="modal-overlay" role="presentation" onclick={() => { if (!busy) onclose() }}>
    <div data-field="fencer-action-confirm" data-action={action} class="modal-box" role="dialog" {@attach holdMove} aria-modal="true" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <div class="modal-header">
        <h3>{t(action === 'MERGE' ? 'fencer_merge_confirm_title' : 'fencer_delete_title')}</h3>
        <button class="close-btn" disabled={busy} onclick={() => { onclose() }}>&times;</button>
      </div>
      <div class="body">
        {#each rows as r, i (i)}
          <div data-field="confirm-row" class="row"><span class="label">{r[0]}</span><span class="value">{r[1]}</span></div>
        {/each}
        <div data-field="confirm-note" class="note" class:danger={action === 'DELETE'}>
          {#if action === 'DELETE'}{t('fencer_delete_note')} {/if}{t('fencer_to_prod_note')}
        </div>
      </div>
      <div class="modal-footer">
        <button data-field="cancel-btn" class="cancel-btn" disabled={busy} onclick={() => { onclose() }}>{t('import_cancel')}</button>
        <button data-field="confirm-btn" class="confirm-btn" class:danger={action === 'DELETE'} disabled={busy} onclick={() => { onconfirm() }}>
          {t(action === 'MERGE' ? 'fencer_merge_do' : 'fencer_delete_do')}
        </button>
      </div>
    </div>
  </div>
{/if}

<script lang="ts">
  // ADR-127: an open window holds the move to a new release (versionGuard.ts).
  import { holdMove } from '../lib/versionGuard'
  import { t } from '../lib/locale.svelte'

  let {
    open = false,
    action = 'MERGE' as 'MERGE' | 'DELETE',
    rows = [] as [string, string][],
    busy = false,
    onconfirm = () => {},
    onclose = () => {},
  }: {
    open?: boolean
    action?: 'MERGE' | 'DELETE'
    rows?: [string, string][]
    busy?: boolean
    onconfirm?: () => void
    onclose?: () => void
  } = $props()
</script>

<style>
  .modal-overlay { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.5); display: flex; align-items: center; justify-content: center; z-index: 1000; }
  .modal-box { background: #fff; border-radius: 8px; width: 560px; max-width: 95vw; display: flex; flex-direction: column; box-shadow: 0 4px 24px rgba(0, 0, 0, 0.15); }
  .modal-header { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid #e0e0e0; }
  .modal-header h3 { margin: 0; font-size: 16px; color: #333; }
  .close-btn { border: none; background: none; font-size: 22px; color: #666; padding: 0 4px; cursor: pointer; }
  .body { padding: 14px 20px; display: flex; flex-direction: column; gap: 8px; }
  .row { display: flex; gap: 10px; align-items: baseline; }
  .label { font-size: 12px; font-weight: 600; color: #888; min-width: 110px; }
  .value { font-size: 13px; color: #333; }
  .note { margin-top: 6px; padding: 8px 12px; background: #e8f4fd; border: 1px solid #bee5eb; border-radius: 4px; font-size: 12px; color: #0c5460; }
  .note.danger { background: #fff3cd; border-color: #ffc107; color: #856404; }
  .modal-footer { display: flex; justify-content: flex-end; gap: 10px; padding: 14px 20px; border-top: 1px solid #e0e0e0; }
  .cancel-btn { padding: 8px 18px; border: 1px solid #ccc; border-radius: 4px; background: #fff; color: #555; font-size: 14px; cursor: pointer; }
  .confirm-btn { padding: 8px 18px; border: none; border-radius: 4px; background: #4a90d9; color: #fff; font-size: 14px; cursor: pointer; }
  .confirm-btn.danger { background: #dc3545; }
  .confirm-btn:disabled, .cancel-btn:disabled { opacity: 0.6; cursor: not-allowed; }
</style>
