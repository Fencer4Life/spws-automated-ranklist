{#if isAdmin}
  <div class="event-manager">
    <div class="event-header">
      <h3>{t('nav_admin_events')}</h3>
      <!-- Phase 3 (ADR-044): season selector at top of EventManager. Lets admin
           switch the displayed season without going via the global header.
           Bound through onseasonchange so App.svelte can refetch events. -->
      <label class="season-selector-label" data-field="event-season-selector-label">
        {t('event_season_selector_label')}
        <select
          data-field="event-season-selector"
          value={selectedSeasonId ?? ''}
          onchange={(e) => {
            const v = (e.target as HTMLSelectElement).value
            const id = v === '' ? null : Number(v)
            onseasonchange(id)
          }}
        >
          {#each seasons as s}
            <option value={s.id_season}>
              {s.txt_code}{s.bool_active ? ' — aktywny' : ''}
            </option>
          {/each}
        </select>
      </label>
      <button data-field="add-event-btn" class="add-btn" onclick={() => { openCreateForm() }}>
        {t('event_add')}
      </button>
    </div>

    <div data-field="event-list" class="event-list">
      {#each filteredEvents as event}
        {@const displayStatus = getEventDisplayStatus(event.enum_status, event.dt_end, event.dt_start)}
        <div class="event-card">
          {#if showForm && editingId === event.id_event}
            <div data-field="event-form" class="event-form">
              <!-- Phase 3 (ADR-044): editable txt_code with cascade hint. Save
                   path uses fn_update_event v2 which rebuilds child tournament
                   codes from their enum fields. -->
              <label class="annotate-new" data-field="form-event-code-label">
                {t('event_code_label')}
                <input data-field="form-event-code" type="text" bind:value={draftCode} />
                {#if draftCode && draftCode !== event.txt_code}
                  <div class="cascade-hint" data-field="form-event-code-cascade-hint">
                    {t('event_code_cascade_hint')}
                  </div>
                {/if}
              </label>
              <label>{t('event_name_label')} <input data-field="form-name" type="text" bind:value={draftName} /></label>
              <label>{t('event_location_label')} <input data-field="form-location" type="text" bind:value={draftLocation} /></label>
              <label>{t('event_start_label')} <input data-field="form-dt-start" type="date" bind:value={draftDtStart} /></label>
              <label>{t('event_end_label')} <input data-field="form-dt-end" type="date" bind:value={draftDtEnd} /></label>
              <label>{t('event_country_label')} <input data-field="form-country" type="text" bind:value={draftCountry} /></label>
              <label>{t('event_venue_label')} <input data-field="form-venue" type="text" bind:value={draftVenue} /></label>
              <div class="url-section">
                <div class="url-section-header">{t('event_results_url_label')}</div>
                <div class="url-row">
                  <span data-field="url-num-1" class="url-num primary">URL #1</span>
                  <input data-field="form-url-event" type="text" bind:value={draftUrlEvent} />
                </div>
                {#if urlExtrasOpen}
                  <div class="url-row">
                    <span data-field="url-num-2" class="url-num">URL #2</span>
                    <input data-field="form-url-event-2" type="text" bind:value={draftUrlEvent2} placeholder={t('event_results_url_extra_placeholder')} />
                  </div>
                  <div class="url-row">
                    <span data-field="url-num-3" class="url-num">URL #3</span>
                    <input data-field="form-url-event-3" type="text" bind:value={draftUrlEvent3} placeholder={t('event_results_url_extra_placeholder')} />
                  </div>
                  <div class="url-row">
                    <span data-field="url-num-4" class="url-num">URL #4</span>
                    <input data-field="form-url-event-4" type="text" bind:value={draftUrlEvent4} placeholder={t('event_results_url_extra_placeholder')} />
                  </div>
                  <div class="url-row">
                    <span data-field="url-num-5" class="url-num">URL #5</span>
                    <input data-field="form-url-event-5" type="text" bind:value={draftUrlEvent5} placeholder={t('event_results_url_extra_placeholder')} />
                  </div>
                {/if}
                <button data-field="url-extras-disclosure" type="button" class="disclosure-btn" onclick={() => { urlExtrasOpen = !urlExtrasOpen }}>
                  {urlExtrasOpen ? t('event_results_url_disclosure_hide') : t('event_results_url_disclosure_show')}
                  <span class="filled-count">{t('event_results_url_filled_count').replace('{n}', String(extrasFilledCount))}</span>
                </button>
              </div>
              <label>{t('event_invitation_label')} <input data-field="form-invitation" type="text" bind:value={draftInvitation} /></label>
              <label>{t('event_registration_deadline_label')} <input data-field="form-registration-deadline" type="date" bind:value={draftRegistrationDeadline} /></label>
              <label>{t('event_registration_label')} <input data-field="form-registration" type="text" bind:value={draftRegistration} readonly={draftUseSpwsRegistration} /></label>
              <label>{t('event_entry_fee_label')}
                <div class="fee-row">
                  <input data-field="form-entry-fee" type="number" bind:value={draftEntryFee} />
                  <select data-field="form-currency" bind:value={draftCurrency}>
                    <option value="PLN">PLN</option><option value="EUR">EUR</option><option value="USD">USD</option>
                  </select>
                </div>
              </label>
              <!-- P2.8 (ADR-079/080 §5): isolated new "Rejestracja SPWS" section —
                   add-only, does not alter any existing field/binding/RPC above. -->
              <div class="spws-registration-section" data-field="spws-registration-section">
                <div class="spws-registration-title">{t('event_spws_registration_section_title')}</div>
                <label class="toggle-label">
                  <input data-field="form-use-spws-registration" type="checkbox"
                    checked={draftUseSpwsRegistration}
                    onchange={(e) => { draftUseSpwsRegistration = e.currentTarget.checked; onToggleSpwsRegistration() }} />
                  {t('event_use_spws_registration_label')}
                </label>
                <!-- FR-175: the entry list may show the ranking place. Only with
                     our registration; unticking that switches this off too. -->
                <label class="toggle-label">
                  <input data-field="form-show-seed" type="checkbox"
                    bind:checked={draftShowSeed}
                    disabled={!draftUseSpwsRegistration} />
                  {t('event_show_seed_label')}
                </label>
                <p class="show-seed-hint" data-field="form-show-seed-hint">{t('event_show_seed_hint')}</p>
                <!-- FR-200 rev 5: the switch of the event for short links. Only on
                     PROD (the short link holds the PROD event ID, E3 A); only with
                     our registration, as the switch above. -->
                {#if activeEnv === 'PROD'}
                  <label class="toggle-label">
                    <input data-field="form-short-links-on" type="checkbox"
                      bind:checked={draftShortLinks}
                      disabled={!draftUseSpwsRegistration} />
                    {t('event_short_links_label')}
                  </label>
                  <p class="show-seed-hint" data-field="form-short-links-hint">{t('event_short_links_hint')}</p>
                {/if}
                <label>{t('event_entry_fee_2w_label')}
                  <input data-field="form-entry-fee-2w" type="number" bind:value={draftEntryFee2w} />
                </label>
                <label>{t('event_entry_fee_3w_label')}
                  <input data-field="form-entry-fee-3w" type="number" bind:value={draftEntryFee3w} />
                </label>
                <!-- ADR-079 amend — entry-list URL, derived (read-only) from the
                     toggle; shown so the admin can copy the shareable link. -->
                <label>{t('event_entry_list_url_label')}
                  <input data-field="form-entry-list-url" type="text" bind:value={draftUrlEntryList} readonly />
                </label>
                <!-- FR-176: the organiser's revenue forecast link. Active only when
                     the STORED event has our registration on; the key is created,
                     copied, opened and replaced here, never by saving the form. -->
                <div class="revenue-link" data-field="form-revenue-link">
                  <span class="revenue-link-label">{t('rev_link_label')}</span>
                  {#if !event.bool_use_spws_registration}
                    <p class="revenue-hint">{t('rev_link_inactive')}</p>
                  {:else}
                    {#if revenueToken}
                      <input data-field="form-revenue-url" type="text" value={revenueUrl} readonly />
                      <div class="revenue-buttons">
                        <button type="button" data-field="form-revenue-copy" onclick={copyRevenueLink}>
                          {revenueCopied ? t('rev_link_copied') : t('rev_link_copy')}
                        </button>
                        <a data-field="form-revenue-open" href={revenueUrl} target="_blank" rel="noopener noreferrer">{t('rev_link_open')}</a>
                        <button type="button" data-field="form-revenue-new" disabled={revenueBusy} onclick={replaceRevenueLink}>{t('rev_link_new')}</button>
                      </div>
                    {:else}
                      <div class="revenue-buttons">
                        <button type="button" data-field="form-revenue-create" disabled={revenueBusy} onclick={issueRevenueLink}>{t('rev_link_create')}</button>
                      </div>
                    {/if}
                    <p class="revenue-hint">{t('rev_link_hint')}</p>
                  {/if}
                  {#if revenueError}
                    <p class="field-error" data-field="form-revenue-error">{revenueError}</p>
                  {/if}
                </div>
                <!-- FR-200 / FR-201: the short links and their QR codes. Only on
                     PROD (the link holds the PROD event ID), only with our
                     registration stored on. The QR code is made in this browser. -->
                {#if activeEnv !== 'PROD' || draftShortLinks}
                <div class="revenue-link short-links" data-field="form-short-links">
                  <span class="revenue-link-label">{t('short_links_title')}</span>
                  {#if activeEnv !== 'PROD'}
                    <p class="revenue-hint" data-field="form-short-links-cert">{t('short_links_cert')}</p>
                  {:else if !event.bool_use_spws_registration}
                    <p class="revenue-hint">{t('rev_link_inactive')}</p>
                  {:else}
                    {#each shortRows(event.id_event) as row (row.kind)}
                      <div class="short-row">
                        <span class="short-row-label">{row.label}</span>
                        <input data-field="form-short-{row.kind}-url" type="text" value={row.link} readonly />
                        <div class="revenue-buttons">
                          <button type="button" data-field="form-short-{row.kind}-copy" onclick={() => copyShortLink(row.kind, row.link)}>
                            {shortCopied === row.kind ? t('rev_link_copied') : t('rev_link_copy')}
                          </button>
                          <button type="button" data-field="form-short-{row.kind}-qr" onclick={() => toggleQr(row.kind, row.link)}>
                            {shortQrOpen[row.kind] ? t('short_links_qr_hide') : t('short_links_qr')}
                          </button>
                        </div>
                        {#if shortQrOpen[row.kind]}
                          <!-- qrSvg draws only squares from our own link text: no outside markup. -->
                          <div class="short-qr" data-field="form-short-{row.kind}-qr-image">{@html shortQrSvg[row.kind]}</div>
                          <div class="revenue-buttons">
                            <button type="button" data-field="form-short-{row.kind}-png" onclick={() => downloadQrPng(row.kind, event, row.link)}>{t('short_links_png')}</button>
                            <button type="button" data-field="form-short-{row.kind}-svg" onclick={() => downloadQrSvg(row.kind, event, row.link)}>{t('short_links_svg')}</button>
                          </div>
                        {/if}
                      </div>
                    {/each}
                    <p class="revenue-hint">{t('short_links_hint')}</p>
                  {/if}
                  {#if shortError}
                    <p class="field-error" data-field="form-short-error">{shortError}</p>
                  {/if}
                </div>
                {/if}
                <!-- FR-204: the invitation letter as a proposal. The two links and
                     one ready message for the organizer. The field „URL komunikatu”
                     keeps the own letter of the organizer, which has priority. -->
                {#if isSpwsEvent(event)}
                <div class="revenue-link letter-links" data-field="form-letter">
                  <span class="revenue-link-label">{t('event_letter_title')}</span>
                  {#each letterRows(event) as row (row.kind)}
                    <div class="short-row">
                      <span class="short-row-label">{row.label}</span>
                      {#if row.link}
                        <input data-field="form-letter-{row.kind}-url" type="text" value={row.link} readonly />
                        <div class="revenue-buttons">
                          <button type="button" data-field="form-letter-{row.kind}-copy" onclick={() => copyLetter(row.kind, row.link)}>
                            {letterCopied === row.kind ? t('rev_link_copied') : t('rev_link_copy')}
                          </button>
                          <a data-field="form-letter-{row.kind}-open" href={row.link} target="_blank" rel="noopener noreferrer">{t('event_letter_open')}</a>
                          {#if row.kind === 'parts'}
                            <button type="button" data-field="form-letter-parts-new" disabled={letterBusy} onclick={replaceLetterKey}>{t('rev_link_new')}</button>
                          {/if}
                        </div>
                      {:else}
                        <div class="revenue-buttons">
                          <button type="button" data-field="form-letter-parts-create" disabled={letterBusy} onclick={issueLetterKey}>{t('rev_link_create')}</button>
                        </div>
                      {/if}
                    </div>
                  {/each}
                  {#if activeEnv === 'PROD'}
                    {#if letterToken}
                      <p class="letter-message" data-field="form-letter-message">{letterMessage(event)}</p>
                    {/if}
                    <div class="revenue-buttons">
                      <button type="button" data-field="form-letter-message-copy" disabled={!letterToken} onclick={() => copyLetter('message', letterMessage(event))}>
                        {letterCopied === 'message' ? t('rev_link_copied') : t('event_letter_message_copy')}
                      </button>
                    </div>
                    <p class="revenue-hint" data-field="form-letter-key-hint">{t('event_letter_key_hint')}</p>
                  {:else}
                    <!-- The deployed register.html reads only PROD, so a letter key of the
                         CERT database opens nothing. Only the PROD panel makes the key. -->
                    <p class="revenue-hint" data-field="form-letter-cert">{t('event_letter_cert')}</p>
                  {/if}
                  <p class="revenue-hint" data-field="form-letter-hint">{t('event_letter_hint')}</p>
                  {#if letterError}
                    <p class="field-error" data-field="form-letter-error">{letterError}</p>
                  {/if}
                </div>
                {/if}
                <!-- Payment override. Leaving these empty is the normal case and
                     must not read as an error: the event then shows its
                     organizer's default account. -->
                <label>{t('event_payee_label')}
                  <input data-field="form-payee" type="text" bind:value={draftPayee}
                    placeholder={t('event_payee_placeholder')} />
                </label>
                <label>{t('event_iban_label')}
                  <input data-field="form-iban" type="text" bind:value={draftIban}
                    placeholder={t('event_iban_placeholder')} />
                </label>
                {#if ibanError}
                  <div data-field="form-iban-error" class="field-error">{t('event_iban_invalid')}</div>
                {/if}
                <div class="read-only-field"><span>{t('event_payment_source_label')}</span>
                  <span data-field="form-payment-source" class="read-only-value">
                    {event.txt_payment_source === 'EVENT'
                      ? t('event_payment_source_event')
                      : event.txt_payment_source === 'ORGANIZER'
                        ? t('event_payment_source_organizer')
                        : t('event_payment_source_none')}
                  </span>
                </div>
              </div>
              <label>{t('event_organizer_label')}
                <select data-field="form-organizer" bind:value={draftOrganizerId}>
                  <option value={0}>--</option>
                  {#each organizers as org}<option value={org.id_organizer}>{org.txt_code}</option>{/each}
                </select>
              </label>
              <label>{t('event_weapons_label')}
                <div data-field="form-weapons" class="weapons-row">
                  {#each WEAPON_OPTIONS as w}<label class="weapon-check"><input type="checkbox" checked={draftWeapons.has(w)} onchange={() => { toggleWeapon(w) }} /> {weaponLabel(w)}</label>{/each}
                </div>
              </label>
              {#if getAvailableStatuses(event).length > 0}
                <label>{t('event_status_label')}
                  <select data-field="event-status-select" bind:value={draftStatus}>
                    <option value={event.enum_status}>{event.enum_status}</option>
                    {#each getAvailableStatuses(event) as next}
                      <option value={next}>{next}</option>
                    {/each}
                  </select>
                </label>
              {/if}
              <!-- Phase 3 (ADR-044): id_prior_event picker. Filtered to events
                   whose season's dt_end < this event's season's dt_start
                   (chronologically prior). NULL on save = "leave unchanged". -->
              <label class="annotate-new" data-field="form-prior-event-label">
                {t('event_prior_event_label')}
                <select data-field="form-prior-event" bind:value={draftPriorEventId}>
                  <option value={null}>{t('event_prior_event_none')}</option>
                  {#each priorEventCandidates(event) as candidate}
                    <option value={candidate.id_event}>
                      {candidate.txt_code}{candidate.txt_location ? ` — ${candidate.txt_location}` : ''}
                    </option>
                  {/each}
                </select>
                <div class="cascade-hint" data-field="form-prior-event-hint">
                  {t('event_prior_event_hint')}
                </div>
              </label>
              <div class="form-actions">
                <button data-field="form-save-btn" class="save-btn" onclick={() => { handleSave() }}>{t('event_save')}</button>
                <button data-field="form-cancel-btn" class="cancel-btn" onclick={() => { closeForm() }}>{t('event_cancel')}</button>
              </div>
            </div>
          {/if}
          <div data-field="event-row" class="event-row">
            <button data-field="expand-btn"
                    class="expand-btn"
                    class:refreshing={refreshState.get(event.id_event) === 'visible'}
                    class:refresh-success={refreshState.get(event.id_event) === 'success'}
                    class:refresh-failed={refreshState.get(event.id_event) === 'failed'}
                    onclick={() => { toggleExpand(event.id_event) }}>
              {#if refreshState.get(event.id_event) === 'visible'}◐{:else if refreshState.get(event.id_event) === 'success'}✓{:else if refreshState.get(event.id_event) === 'failed'}⚠{:else}{expandedIds.has(event.id_event) ? '▼' : '▶'}{/if}
            </button>
            <span data-field="event-name" class="event-cell">{event.txt_name}</span>
            <span data-field="event-location" class="event-cell">{event.txt_location ?? ''}</span>
            <span data-field="event-weapons" class="event-cell event-weapons">{formatWeapons(event.arr_weapons ?? [])}</span>
            <span data-field="event-dates" class="event-cell">{event.dt_start ?? ''}{event.dt_end && event.dt_end !== event.dt_start ? ` – ${event.dt_end}` : ''}</span>
            {#if event.url_event}
              <span class="event-cell"><a class="event-url-link" href={event.url_event} target="_blank" rel="noopener" title={event.url_event}>🔗</a></span>
            {/if}
            <span data-field="event-status-badge" class="event-cell status-badge {displayStatus.cssClass}">{t(displayStatus.labelKey)}</span>
            <span data-field="tournament-count" class="event-cell tournament-count-badge">{tournamentsForEvent(event.id_event).length}</span>
            <span class="event-cell"></span>
            <span class="event-cell actions">
              {#if event.url_event}
                <button data-field="event-import-btn" class="action-btn import-btn" title={t('tooltip_import_event')} onclick={() => { handleDispatchEvent(event) }}>⬇</button>
              {/if}
              <button data-field="edit-btn" class="icon-btn" title={t('tooltip_edit_event')} onclick={() => { openEditForm(event) }}>&#9998;</button>
              <button data-field="delete-btn" class="icon-btn delete" title={t('tooltip_delete_event')} onclick={() => { if (confirm(t('confirm_delete_event'))) ondelete(event.id_event) }}>&#128465;</button>
            </span>
          </div>

          {#if dispatchStatus.get(event.id_event)}
            {@const ds = dispatchStatus.get(event.id_event)!}
            {@const rs = refreshState.get(event.id_event)}
            <div data-field="dispatch-status-{event.id_event}"
                 class="dispatch-status dispatch-{rs === 'visible' || rs === 'success' ? 'pending' : ds.phase}">
              {#if rs === 'visible'}
                <span class="dispatch-msg">🔄 Refreshing tournament data…</span>
              {:else if rs === 'success'}
                <span class="dispatch-msg">✓ Refreshed at {new Date().toTimeString().slice(0, 8)}</span>
              {:else}
                <span class="dispatch-msg">{ds.message}</span>
                {#if ds.link}
                  <a class="dispatch-link" href={ds.link} target="_blank" rel="noopener">view run on GitHub Actions ↗</a>
                {/if}
              {/if}
            </div>
          {/if}

          {#if expandedIds.has(event.id_event)}
            <div data-field="tournament-list" class="tournament-list">
              {#each tournamentsForEvent(event.id_event) as tourn}
                {#if editingTournId === tourn.id_tournament}
                  <div data-field="tourn-edit-form" class="tourn-edit-form">
                    <label>{t('tournament_code')}
                      <input data-field="tourn-edit-code" type="text" bind:value={tournEditCode} />
                    </label>
                    <label>{t('tournament_url')}
                      <input data-field="tourn-edit-url" type="text" bind:value={tournEditUrl} />
                    </label>
                    <label>{t('tournament_status')}
                      <select data-field="tourn-edit-status" bind:value={tournEditStatus}>
                        <option value="PLANNED">PLANNED</option>
                        <option value="PENDING">PENDING</option>
                        <option value="IMPORTED">IMPORTED</option>
                        <option value="SCORED">SCORED</option>
                        <option value="REJECTED">REJECTED</option>
                      </select>
                    </label>
                    <label>{t('tournament_status_reason')}
                      <input data-field="tourn-edit-reason" type="text" bind:value={tournEditReason} />
                    </label>
                    <div class="form-actions">
                      <button data-field="tourn-edit-save" class="save-btn" onclick={() => { handleTournEditSave() }}>{t('event_save')}</button>
                      <button class="cancel-btn" onclick={() => { editingTournId = null }}>{t('event_cancel')}</button>
                    </div>
                  </div>
                {:else}
                  <div data-field="tournament-row" class="tourn-row">
                    <span data-field="tourn-code" class="tourn-cell tourn-code">
                      {#if tourn.url_results}
                        <a href={tourn.url_results} target="_blank" rel="noopener noreferrer" class="tourn-code-link">{tourn.txt_code}</a>
                      {:else}
                        {tourn.txt_code}
                      {/if}
                    </span>
                    <span class="tourn-cell tourn-type-badge">{tourn.enum_type}</span>
                    <span class="tourn-cell">{tourn.enum_weapon}</span>
                    <span class="tourn-cell">{tourn.enum_age_category} {tourn.enum_gender}</span>
                    <span data-field="tourn-import-status" class="tourn-cell import-badge {importStatusClass(tourn.enum_import_status)}">{tourn.enum_import_status}</span>
                    <span data-field="tourn-participants" class="tourn-cell">{tourn.int_participant_count ?? '—'}</span>
                    {#if skipUrlForTournament(event, tourn)}
                      <span class="tourn-cell skip-ingest-cell">
                        <label class="skip-ingest-label" title={t('tooltip_skip_ingestion')}>
                          <input data-field="tourn-skip-ingest" type="checkbox"
                                 checked={isSourceSkipped(event, skipUrlForTournament(event, tourn))}
                                 onchange={() => { toggleSourceSkip(event, skipUrlForTournament(event, tourn)) }} />
                          {t('skip_ingestion')}
                        </label>
                      </span>
                    {/if}
                    <span class="tourn-cell actions">
                      <button data-field="tourn-import-btn" class="action-btn import-btn" title={t('tooltip_import_tournament')} onclick={() => { handleDispatchTournament(tourn) }}>⬇</button>
                      <button data-field="tourn-edit-btn" class="icon-btn" title={t('tooltip_edit_tournament')} onclick={() => { openTournEditForm(tourn) }}>&#9998;</button>
                      <button data-field="tourn-delete-btn" class="icon-btn delete" title={t('tooltip_delete_tournament')} onclick={() => { if (confirm(t('confirm_delete_tournament'))) ondeletetournament(tourn.id_tournament) }}>&#128465;</button>
                    </span>
                  </div>
                {/if}
              {/each}

              {#if creatingTournForEvent === event.id_event}
                <div data-field="tourn-create-form" class="tourn-edit-form">
                  <label>{t('weapon')}
                    <select data-field="tourn-create-weapon" bind:value={tournCreateWeapon}>
                      <option value="EPEE">{t('epee')}</option>
                      <option value="FOIL">{t('foil')}</option>
                      <option value="SABRE">{t('sabre')}</option>
                    </select>
                  </label>
                  <label>{t('gender')}
                    <select data-field="tourn-create-gender" bind:value={tournCreateGender}>
                      <option value="M">{t('men')}</option>
                      <option value="F">{t('women')}</option>
                    </select>
                  </label>
                  <label>{t('category')}
                    <select data-field="tourn-create-category" bind:value={tournCreateCategory}>
                      <option value="V0">V0</option>
                      <option value="V1">V1</option>
                      <option value="V2">V2</option>
                      <option value="V3">V3</option>
                      <option value="V4">V4</option>
                    </select>
                  </label>
                  <label>{t('tournament_type')}
                    <select data-field="tourn-create-type" bind:value={tournCreateType}>
                      <option value="PPW">PPW</option>
                      <option value="MPW">MPW</option>
                      <option value="PEW">PEW</option>
                      <option value="MEW">MEW</option>
                      <option value="MSW">MSW</option>
                      <option value="PSW">PSW</option>
                    </select>
                  </label>
                  <label>{t('tournament_url')}
                    <input data-field="tourn-create-url" type="text" bind:value={tournCreateUrl} />
                  </label>
                  <div class="form-actions">
                    <button data-field="tourn-create-save" class="save-btn" onclick={() => { handleTournCreateSave(event) }}>{t('event_save')}</button>
                    <button class="cancel-btn" onclick={() => { creatingTournForEvent = null }}>{t('event_cancel')}</button>
                  </div>
                </div>
              {:else}
                <button data-field="tourn-add-btn" class="action-btn add-btn" title={t('tooltip_add_tournament')} onclick={() => { creatingTournForEvent = event.id_event }}>+ {t('tooltip_add_tournament')}</button>
              {/if}
            </div>
          {/if}
        </div>
      {/each}

      {#if showForm && editingId === null}
        <div data-field="event-form" class="event-form">
          <label>{t('event_name_label')} <input data-field="form-name" type="text" bind:value={draftName} /></label>
          <label>{t('event_location_label')} <input data-field="form-location" type="text" bind:value={draftLocation} /></label>
          <label>{t('event_start_label')} <input data-field="form-dt-start" type="date" bind:value={draftDtStart} /></label>
          <label>{t('event_end_label')} <input data-field="form-dt-end" type="date" bind:value={draftDtEnd} /></label>
          <label>{t('event_country_label')} <input data-field="form-country" type="text" bind:value={draftCountry} /></label>
          <label>{t('event_venue_label')} <input data-field="form-venue" type="text" bind:value={draftVenue} /></label>
          <label>{t('event_results_url_label')} <input data-field="form-url-event" type="text" bind:value={draftUrlEvent} /></label>
          <label>{t('event_invitation_label')} <input data-field="form-invitation" type="text" bind:value={draftInvitation} /></label>
          <label>{t('event_registration_deadline_label')} <input data-field="form-registration-deadline" type="date" bind:value={draftRegistrationDeadline} /></label>
          <label>{t('event_registration_label')} <input data-field="form-registration" type="text" bind:value={draftRegistration} /></label>
          <label>{t('event_entry_fee_label')}
            <div class="fee-row">
              <input data-field="form-entry-fee" type="number" bind:value={draftEntryFee} />
              <select data-field="form-currency" bind:value={draftCurrency}>
                <option value="PLN">PLN</option><option value="EUR">EUR</option><option value="USD">USD</option>
              </select>
            </div>
          </label>
          <label>{t('event_organizer_label')}
            <select data-field="form-organizer" bind:value={draftOrganizerId}>
              <option value={0}>--</option>
              {#each organizers as org}<option value={org.id_organizer}>{org.txt_code}</option>{/each}
            </select>
          </label>
          <label>{t('event_weapons_label')}
            <div data-field="form-weapons" class="weapons-row">
              {#each WEAPON_OPTIONS as w}<label class="weapon-check"><input type="checkbox" checked={draftWeapons.has(w)} onchange={() => { toggleWeapon(w) }} /> {weaponLabel(w)}</label>{/each}
            </div>
          </label>
          <div class="form-actions">
            <button data-field="form-save-btn" class="save-btn" onclick={() => { handleSave() }}>{t('event_save')}</button>
            <button data-field="form-cancel-btn" class="cancel-btn" onclick={() => { closeForm() }}>{t('event_cancel')}</button>
          </div>
        </div>
      {/if}
    </div>

    <!-- Phase 3 (ADR-044): collapsible panel listing CREATED-status skeletons
         in the active season. Sits at the bottom of the event list so admin
         sees the full calendar first; the panel itself is collapsed by default
         to avoid clutter once skeletons exist. -->
    <div class="skel-panel" data-field="event-skel-panel">
      <button
        type="button"
        class="skel-panel-header"
        data-field="event-skel-panel-header"
        onclick={() => { skelPanelOpen = !skelPanelOpen }}
      >
        <span class="skel-chevron" data-field="event-skel-chevron">{skelPanelOpen ? '▼' : '▶'}</span>
        <span class="skel-title">{t('event_skel_panel_title')}</span>
        <span class="skel-count" data-field="event-skel-panel-count">
          {t('event_skel_panel_count').replace('{n}', String(skeletonEvents.length))}
        </span>
      </button>
      {#if skelPanelOpen}
        <div class="skel-panel-body" data-field="event-skel-panel-body">
          {#if skeletonEvents.length === 0}
            <div class="skel-empty">{t('event_skel_empty')}</div>
          {:else}
            {#each skeletonEvents as skel}
              <div class="skel-row" data-field="event-skel-row">
                <span class="skel-row-code">{skel.txt_code}</span>
                <span class="skel-row-name">{skel.txt_location ?? '—'}</span>
                <span class="event-status-badge status-created" data-field="event-skel-row-badge">
                  {t('event_status_created')}
                </span>
              </div>
            {/each}
          {/if}
        </div>
      {/if}
    </div>
  </div>
{/if}

<script lang="ts">
  import type { CalendarEvent, Season, Organizer, WeaponType, Tournament, TournamentType, GenderType, AgeCategory } from '../lib/types'
  import { t, getLocale } from '../lib/locale.svelte'
  import { letterPageLink, partsPageLink, organizerMessage, type LetterEvent } from '../lib/letterContent'
  import { isBlank, isValidIban } from '../lib/iban'
  import { getEventDisplayStatus } from '../lib/eventStatus'
  import { requestDispatch, setEventSourceOverride, fetchEventShowSeed, fetchEventShortLinks, fetchEventReportToken, issueEventReportToken, fetchEventLetterToken, issueEventLetterToken } from '../lib/api'
  import { reportUrl } from '../lib/revenueReport'
  import { shortRegistrationLink, shortEntryListLink, shortRevenueLink } from '../lib/shortLink'
  import { assetUrl } from '../lib/assetBase'

  // ADR-041: Per-event dispatch status, rendered inline below each event-row.
  type DispatchPhase = 'pending' | 'success' | 'error'
  type DispatchState = { phase: DispatchPhase; message: string; link?: string; ts: number }
  let dispatchStatus: Map<number, DispatchState> = $state(new Map())

  // ADR-041 follow-up — refresh state machine (per event):
  //   idle ─▶ pending ─[<200ms]──▶ success-flash (1.5s) ─▶ idle
  //               ↘[≥200ms]─▶ visible (spinner shown) ─▶ success-flash ─▶ idle
  //                                              ↘[error]─▶ failed (3s) ─▶ idle
  type RefreshPhase = 'pending' | 'visible' | 'success' | 'failed'
  let refreshState: Map<number, RefreshPhase> = $state(new Map())
  // Auto-refresh timers scheduled by dispatchAndTrack (per-event). A second
  // dispatch on the same event clears the prior timer (latest wins).
  const dispatchTimers: Map<number, ReturnType<typeof setTimeout>> = new Map()

  function setRefreshState(id: number, phase: RefreshPhase | null) {
    const next = new Map(refreshState)
    if (phase == null) next.delete(id)
    else next.set(id, phase)
    refreshState = next
  }

  // Delayed-show pattern: only render the spinner if the refresh takes >200 ms.
  // Sub-200ms refreshes complete silently — no flicker on fast networks.
  // After a successful refresh, also clear the dispatch banner — its purpose
  // was to track the dispatch + downstream refresh, which is now complete.
  // Only clear if the banner hasn't been replaced by a newer dispatch since
  // this refresh started (compare ts).
  async function runRefreshFor(eventId: number) {
    setRefreshState(eventId, 'pending')
    const dispatchTsAtStart = dispatchStatus.get(eventId)?.ts
    const visibilityTimer = setTimeout(() => {
      if (refreshState.get(eventId) === 'pending') {
        setRefreshState(eventId, 'visible')
      }
    }, 200)
    try {
      await onrefresh()
      clearTimeout(visibilityTimer)
      setRefreshState(eventId, 'success')
      setTimeout(() => {
        if (refreshState.get(eventId) === 'success') {
          setRefreshState(eventId, null)
          const cur = dispatchStatus.get(eventId)
          if (cur && cur.ts === dispatchTsAtStart) {
            const next = new Map(dispatchStatus)
            next.delete(eventId)
            dispatchStatus = next
          }
        }
      }, 1500)
    } catch {
      clearTimeout(visibilityTimer)
      setRefreshState(eventId, 'failed')
      setTimeout(() => {
        if (refreshState.get(eventId) === 'failed') setRefreshState(eventId, null)
      }, 3000)
    }
  }

  function setDispatchStatus(id: number, s: DispatchState) {
    const next = new Map(dispatchStatus)
    next.set(id, s)
    dispatchStatus = next
    if (s.phase !== 'pending') {
      // Auto-clear terminal states after 5 minutes so the row doesn't
      // accumulate stale banners forever.
      const stamp = s.ts
      setTimeout(() => {
        const m = new Map(dispatchStatus)
        const cur = m.get(id)
        if (cur && cur.ts === stamp) {
          m.delete(id)
          dispatchStatus = m
        }
      }, 5 * 60 * 1000)
    }
  }

  async function dispatchAndTrack(
    statusId: number,
    workflow: 'populate-urls.yml' | 'scrape-tournament.yml',
    inputs: Record<string, string>,
    label: string,
  ) {
    setDispatchStatus(statusId, {
      phase: 'pending',
      message: `⏳ Triggering ${workflow.replace('.yml', '')} for ${label}…`,
      ts: Date.now(),
    })
    try {
      const result = await requestDispatch(workflow, inputs)
      if (result.ok) {
        setDispatchStatus(statusId, {
          phase: 'success',
          message: `✓ Triggered: ${label}`,
          link: result.runs_url,
          ts: Date.now(),
        })
        // Auto-refresh ~40s after dispatch success — workflow runs ~20-30s
        // on GH Actions, 40s gives slack. New dispatch on the same event
        // clears the prior timer (latest wins, no double-fire).
        const prev = dispatchTimers.get(statusId)
        if (prev) clearTimeout(prev)
        const timerId = setTimeout(() => { void runRefreshFor(statusId) }, 40_000)
        dispatchTimers.set(statusId, timerId)
      } else {
        setDispatchStatus(statusId, {
          phase: 'error',
          message: `✗ Dispatch failed: ${result.message}`,
          ts: Date.now(),
        })
      }
    } catch (e: unknown) {
      setDispatchStatus(statusId, {
        phase: 'error',
        message: `✗ Dispatch failed: ${e instanceof Error ? e.message : String(e)}`,
        ts: Date.now(),
      })
    }
  }

  function handleDispatchEvent(event: CalendarEvent) {
    return dispatchAndTrack(
      event.id_event,
      'populate-urls.yml',
      { event_code: event.txt_code, target: activeEnv.toLowerCase() },
      event.txt_code,
    )
  }

  // Tournament dispatch is keyed off the parent event's id so the inline
  // status renders next to the event row (where the tournament list lives).
  function handleDispatchTournament(tourn: Tournament) {
    return dispatchAndTrack(
      tourn.id_event,
      'scrape-tournament.yml',
      { tournament_code: tourn.txt_code, target: activeEnv.toLowerCase() },
      tourn.txt_code,
    )
  }

  // Validator-aware transition map (ADR-077 §1/§6). Mirrors fn_validate_event_transition
  // (migrations 20250301000003, 20260425000005, 20260828000011 and 20261129000003)
  // EXACTLY: the dropdown must offer only transitions the DB trigger accepts, otherwise
  // saving an offered-but-invalid status throws "Invalid event status transition: X → Y"
  // at the trigger. Every list is the set of NEW states permitted FROM that OLD state;
  // the universal `* → CREATED` rollback (reset-to-skeleton) is included in each.
  // PLANNED → COMPLETED is valid since I139 (2026-11-29) and offered (I140, Q6 B;
  // Vitest 9.88). Keep in sync with the validator if it changes.
  const STATUS_TRANSITIONS: Record<string, string[]> = {
    CREATED:     ['PLANNED', 'CANCELLED'],
    // SCHEDULED and CHANGED are retired (migration 20260828000011): documented
    // by ADR-077 as set by the EVF sync, never implemented, zero rows ever. The
    // validator no longer accepts a transition into either, so offering them
    // here would only produce "Invalid event status transition" on save. What
    // CHANGED was meant to flag — EVF moving a date — is now the "moved from"
    // pill on the event card, anchored to dt_start_first_published.
    PLANNED:     ['IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'CREATED'],
    IN_PROGRESS: ['SCORED', 'COMPLETED', 'PLANNED', 'CANCELLED', 'CREATED'],
    SCORED:      ['COMPLETED', 'IN_PROGRESS', 'CREATED'],
    COMPLETED:   ['SCORED', 'IN_PROGRESS', 'PLANNED', 'CREATED'],
    CANCELLED:   ['CREATED'],
  }

  function getAvailableStatuses(event: CalendarEvent): string[] {
    const today = new Date().toISOString().slice(0, 10)
    // Date gate (unchanged, 9.49): a past event's status isn't editable via this dropdown.
    if (event.dt_start != null && event.dt_start < today) return []
    return (STATUS_TRANSITIONS[event.enum_status] ?? []).filter(s => s !== event.enum_status)
  }

  let {
    events = [] as CalendarEvent[],
    priorEvents = [] as CalendarEvent[],
    seasons = [] as Season[],
    organizers = [] as Organizer[],
    tournaments = [] as Tournament[],
    selectedSeasonId = null as number | null,
    isAdmin = false,
    oncreate = (_evt: Record<string, unknown>) => {},
    onupdate = (_id: number, _evt: Record<string, unknown>) => {},
    onupdatestatus = (_id: number, _status: string) => {},
    // FR-175: the event's "show the ranking place" switch, written apart from
    // the event's fields as its status is.
    onupdateshowseed = (_id: number, _show: boolean) => {},
    // FR-200 rev 5: the switch of the event for short links, written apart from
    // the event's fields as FR-175's switch is.
    onupdateshortlinks = (_id: number, _on: boolean) => {},
    ondelete = (_id: number) => {},
    ondeletetournament = (_id: number) => {},
    onedittournament = (_id: number, _params: Record<string, unknown>) => {},
    oncreatetournament = (_eventId: number, _params: Record<string, unknown>) => {},
    // ADR-041 follow-up: parent provides a re-fetch hook (typically
    // App.reloadAdminEvents). Fired automatically 40s after a successful
    // dispatch and on every accordion expand.
    onrefresh = () => Promise.resolve(),
    // ADR-041: which Supabase env the admin is currently viewing. Threaded
    // into workflow_dispatch as `target` so the script writes to the right DB.
    activeEnv = 'CERT' as 'CERT' | 'PROD',
    // Phase 3 (ADR-044): season selector at top of EventManager calls this on
    // change. App.svelte updates its `selectedSeasonId` state and refetches.
    onseasonchange = (_id: number | null) => {},
  }: {
    events?: CalendarEvent[]
    priorEvents?: CalendarEvent[]
    seasons?: Season[]
    organizers?: Organizer[]
    tournaments?: Tournament[]
    selectedSeasonId?: number | null
    isAdmin?: boolean
    oncreate?: (evt: Record<string, unknown>) => void
    onupdate?: (id: number, evt: Record<string, unknown>) => void
    onupdatestatus?: (id: number, status: string) => void
    onupdateshowseed?: (id: number, show: boolean) => void
    onupdateshortlinks?: (id: number, on: boolean) => void
    ondelete?: (id: number) => void
    ondeletetournament?: (id: number) => void
    onedittournament?: (id: number, params: Record<string, unknown>) => void
    oncreatetournament?: (eventId: number, params: Record<string, unknown>) => void
    onrefresh?: () => void | Promise<void>
    activeEnv?: 'CERT' | 'PROD'
    onseasonchange?: (id: number | null) => void
  } = $props()

  let showForm = $state(false)
  let editingId: number | null = $state(null)
  // Phase 3 (ADR-044): editable event code + prior-event picker.
  let draftCode = $state('')
  let draftPriorEventId: number | null = $state(null)
  let draftName = $state('')
  let draftLocation = $state('')
  let draftDtStart = $state('')
  let draftDtEnd = $state('')
  let draftCountry = $state('')
  let draftVenue = $state('')
  let draftInvitation = $state('')
  let draftRegistration = $state('')
  let draftRegistrationDeadline = $state('')
  let draftEntryFee: number | null = $state(null)
  let draftCurrency = $state('PLN')
  // P2.8 (ADR-079/080) — EventManager "Rejestracja SPWS" section.
  let draftUseSpwsRegistration = $state(false)
  let draftEntryFee2w: number | null = $state(null)
  let draftEntryFee3w: number | null = $state(null)
  // FR-175 — the "show the ranking place" switch. It is not in vw_calendar
  // (per environment, never synced), so the form reads it when it opens.
  let draftShowSeed = $state(false)
  let storedShowSeed = false
  // FR-200 rev 5 — the switch „Krótkie linki i kody QR” (tbl_event.bool_short_links).
  // Per environment and shown only on PROD (E3 A); the form reads it when it opens
  // and writes it at „Zapisz” only when it changed (E5 A).
  let draftShortLinks = $state(false)
  let storedShortLinks = false
  // ADR-079 amend — entry-list URL, derived alongside draftRegistration when the
  // SPWS-registration toggle is on (see onToggleSpwsRegistration).
  let draftUrlEntryList = $state('')
  // Per-event payment override (migration 20260902000001). Blank is the normal
  // case: the event then shows its organizer's default account.
  let draftPayee = $state('')
  let draftIban = $state('')
  let ibanError = $state(false)

  // ADR-079 amend — ticking the toggle derives self-contained absolute
  // register.html URLs (form + entry list) from where register.html lives +
  // the event code, so a calendar embedded cross-origin (e.g. WordPress) is
  // self-sufficient; unticking clears both. Deliberate exception to the
  // "URLs are always hand-entered" rule. Called on the checkbox's `onchange`
  // (user action only) — NOT a reactive $effect, which would clobber a
  // toggle-OFF event's hand-entered url_registration when the form opens.
  //
  // register.html lives on the file host, so the link is built from the asset
  // base (FR-149, ADR-109). On github.io the base is empty and this resolves
  // against the page, as before; on weteraniszermierki.pl/ranking/ the page
  // address would give /ranking/register.html, which does not exist.
  function onToggleSpwsRegistration() {
    if (draftUseSpwsRegistration) {
      const base = new URL(assetUrl('register.html'), window.location.href).href
      const q = `?event=${encodeURIComponent(draftCode)}`
      draftRegistration = `${base}${q}`
      draftUrlEntryList = `${base}${q}&view=list`
    } else {
      draftRegistration = ''
      draftUrlEntryList = ''
      // FR-175: the ranking place goes with our registration.
      draftShowSeed = false
      // FR-200 rev 5: so do the short links.
      draftShortLinks = false
    }
  }
  // FR-176 — the revenue forecast link. The key lives in tbl_event_report_token,
  // not in the event row: the form reads it when it opens, and only the block's
  // buttons create or replace it (saving the form never touches it).
  let revenueToken = $state<string | null>(null)
  let revenueCode = $state('')
  let revenueBusy = $state(false)
  let revenueCopied = $state(false)
  let revenueError = $state('')
  let revenueCopiedTimer: ReturnType<typeof setTimeout> | undefined
  // FR-200 (X4): on PROD the block shows the short link /rev/?evt=<ID>&k=<22>.
  // On CERT it keeps the long link: a CERT event ID is not a PROD event ID (D9).
  const revenueUrl = $derived(
    revenueToken
      ? activeEnv === 'PROD' && draftShortLinks && editingId != null
        ? shortRevenueLink(editingId, revenueToken)
        : reportUrl(new URL(assetUrl('register.html'), window.location.href).href, revenueCode, revenueToken)
      : '',
  )

  // FR-200 / FR-201 — the short links of the form and of the entry list, and
  // their QR codes (plan doc/plans/shorter-registration-links-and-qr-codes-plan-2026-12-20.html,
  // rev 4). Built from the STORED event ID, only on PROD (D9). The stored links
  // url_registration / url_entry_list do not change (D4).
  //
  // The QR module (with qrcode-generator) is a dynamic import: only an admin who
  // clicks „Kod QR” downloads it, and main.ce.js does not grow (SLINK.11).
  type ShortKind = 'reg' | 'lst'
  const loadQr = () => import('../lib/qrCode')
  let shortQrOpen = $state<Record<ShortKind, boolean>>({ reg: false, lst: false })
  let shortQrSvg = $state<Record<ShortKind, string>>({ reg: '', lst: '' })
  let shortCopied = $state<ShortKind | null>(null)
  let shortError = $state('')
  let shortCopiedTimer: ReturnType<typeof setTimeout> | undefined

  function shortRows(id: number) {
    return [
      { kind: 'reg' as const, label: t('short_links_reg'), link: shortRegistrationLink(id) },
      { kind: 'lst' as const, label: t('short_links_lst'), link: shortEntryListLink(id) },
    ]
  }

  async function copyShortLink(kind: ShortKind, link: string) {
    shortError = ''
    try {
      await navigator.clipboard.writeText(link)
      shortCopied = kind
      clearTimeout(shortCopiedTimer)
      shortCopiedTimer = setTimeout(() => (shortCopied = null), 2000)
    } catch (e) {
      shortError = e instanceof Error ? e.message : String(e)
    }
  }

  function saveFile(blob: Blob, name: string) {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = name
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function toggleQr(kind: ShortKind, link: string) {
    shortError = ''
    if (shortQrOpen[kind]) {
      shortQrOpen = { ...shortQrOpen, [kind]: false }
      return
    }
    try {
      const { qrSvg } = await loadQr()
      shortQrSvg = { ...shortQrSvg, [kind]: qrSvg(link) }
      shortQrOpen = { ...shortQrOpen, [kind]: true }
    } catch (e) {
      shortError = e instanceof Error ? e.message : String(e)
    }
  }

  async function downloadQrPng(kind: ShortKind, ev: CalendarEvent, link: string) {
    shortError = ''
    try {
      const { qrPngBlob, pngCaption, qrFileName } = await loadQr()
      const blob = await qrPngBlob(link, pngCaption(ev.txt_code, ev.txt_name ?? '', link))
      saveFile(blob, qrFileName(ev.txt_code, kind, 'png'))
    } catch (e) {
      shortError = e instanceof Error ? e.message : String(e)
    }
  }

  async function downloadQrSvg(kind: ShortKind, ev: CalendarEvent, link: string) {
    shortError = ''
    try {
      const { qrSvg, qrFileName } = await loadQr()
      saveFile(new Blob([qrSvg(link)], { type: 'image/svg+xml' }), qrFileName(ev.txt_code, kind, 'svg'))
    } catch (e) {
      shortError = e instanceof Error ? e.message : String(e)
    }
  }

  async function issueRevenueLink() {
    if (editingId == null) return
    const id = editingId
    revenueBusy = true
    revenueError = ''
    try {
      const token = await issueEventReportToken(id)
      if (editingId === id) revenueToken = token
    } catch (e) {
      if (editingId === id) revenueError = e instanceof Error ? e.message : String(e)
    } finally {
      revenueBusy = false
    }
  }

  function replaceRevenueLink() {
    if (!confirm(t('rev_link_replace_confirm'))) return
    void issueRevenueLink()
  }

  // FR-204, FR-205 — the invitation letter as a proposal (plan
  // doc/plans/invitation-letter-ready-parts-plan-2026-12-21.html, rev 3). The block
  // gives the link of the Letter page, the link of the Parts page and one ready
  // message for the organizer. Only an event with SPWS as its organizer has it.
  // The Parts page is for the organizer only: its link holds the letter key of the
  // event, which an admin makes and replaces here (as the revenue forecast key).
  type LetterKind = 'page' | 'parts' | 'message'
  let letterCopied = $state<LetterKind | null>(null)
  let letterError = $state('')
  let letterToken = $state<string | null>(null)
  let letterBusy = $state(false)
  let letterCopiedTimer: ReturnType<typeof setTimeout> | undefined
  const registerPageBase = () => new URL(assetUrl('register.html'), window.location.href).href

  function isSpwsEvent(e: CalendarEvent): boolean {
    const code = e.txt_organizer_code ?? organizers.find((o) => o.id_organizer === e.id_organizer)?.txt_code
    return code === 'SPWS'
  }

  function letterRows(e: CalendarEvent) {
    return [
      { kind: 'page' as const, label: t('event_letter_page'), link: letterPageLink(registerPageBase(), e.txt_code) },
      // Only the PROD panel has the row of the Parts page (see the block above).
      ...(activeEnv === 'PROD'
        ? [{
            kind: 'parts' as const,
            label: t('event_letter_parts'),
            link: letterToken ? partsPageLink(registerPageBase(), e.txt_code, letterToken) : '',
          }]
        : []),
    ]
  }

  function letterMessage(e: CalendarEvent): string {
    if (!letterToken) return ''
    return organizerMessage(e as unknown as LetterEvent, partsPageLink(registerPageBase(), e.txt_code, letterToken), getLocale())
  }

  async function issueLetterKey() {
    if (editingId == null) return
    const id = editingId
    letterBusy = true
    letterError = ''
    try {
      const token = await issueEventLetterToken(id)
      if (editingId === id) letterToken = token
    } catch (e) {
      if (editingId === id) letterError = e instanceof Error ? e.message : String(e)
    } finally {
      letterBusy = false
    }
  }

  function replaceLetterKey() {
    if (!confirm(t('rev_link_replace_confirm'))) return
    void issueLetterKey()
  }

  async function copyLetter(kind: LetterKind, text: string) {
    letterError = ''
    try {
      await navigator.clipboard.writeText(text)
      letterCopied = kind
      clearTimeout(letterCopiedTimer)
      letterCopiedTimer = setTimeout(() => (letterCopied = null), 2000)
    } catch (e) {
      letterError = e instanceof Error ? e.message : String(e)
    }
  }

  async function copyRevenueLink() {
    revenueError = ''
    try {
      await navigator.clipboard.writeText(revenueUrl)
      revenueCopied = true
      clearTimeout(revenueCopiedTimer)
      revenueCopiedTimer = setTimeout(() => (revenueCopied = false), 2000)
    } catch (e) {
      revenueError = e instanceof Error ? e.message : String(e)
    }
  }

  let draftUrlEvent = $state('')
  let draftUrlEvent2 = $state('')
  let draftUrlEvent3 = $state('')
  let draftUrlEvent4 = $state('')
  let draftUrlEvent5 = $state('')
  let urlExtrasOpen = $state(false)
  const extrasFilledCount = $derived(
    [draftUrlEvent2, draftUrlEvent3, draftUrlEvent4, draftUrlEvent5]
      .filter(s => s.trim().length > 0).length
  )
  let draftOrganizerId = $state(0)
  let draftWeapons: Set<WeaponType> = $state(new Set(['EPEE', 'FOIL', 'SABRE']))
  let draftStatus = $state('')

  let expandedIds: Set<number> = $state(new Set())

  // Tournament edit state
  let editingTournId: number | null = $state(null)
  let tournEditCode = $state('')
  let tournEditUrl = $state('')
  let tournEditStatus = $state('PLANNED')
  let tournEditReason = $state('')

  function openTournEditForm(tourn: Tournament) {
    editingTournId = tourn.id_tournament
    tournEditCode = tourn.txt_code
    tournEditUrl = tourn.url_results ?? ''
    tournEditStatus = tourn.enum_import_status
    tournEditReason = tourn.txt_import_status_reason ?? ''
  }

  function handleTournEditSave() {
    if (editingTournId == null) return
    onedittournament(editingTournId, {
      code: tournEditCode,
      urlResults: tournEditUrl,
      importStatus: tournEditStatus,
      statusReason: tournEditReason,
    })
    editingTournId = null
  }

  // Tournament create state
  let creatingTournForEvent: number | null = $state(null)
  let tournCreateWeapon = $state('EPEE')
  let tournCreateGender = $state('M')
  let tournCreateCategory = $state('V2')
  let tournCreateType = $state('PPW')
  let tournCreateUrl = $state('')

  function handleTournCreateSave(event: CalendarEvent) {
    oncreatetournament(event.id_event, {
      weapon: tournCreateWeapon,
      gender: tournCreateGender,
      category: tournCreateCategory,
      type: tournCreateType,
      urlResults: tournCreateUrl || null,
      dtTournament: event.dt_start,
    })
    creatingTournForEvent = null
    tournCreateWeapon = 'EPEE'
    tournCreateGender = 'M'
    tournCreateCategory = 'V2'
    tournCreateType = 'PPW'
    tournCreateUrl = ''
  }

  // N13.6 — per-tournament "skip ingestion" checkbox (overlap-clobber resolution).
  // Purely additive to the existing tournament accordion: a committed tournament maps
  // to the FTL source round that produced it (via json_ingest_sources); ticking the box
  // adds that round's URL to the event's skip list (persisted via fn_set_event_source_override),
  // so the next from-URL re-ingest leaves that source out. Old events (no json_ingest_sources)
  // show no checkbox — the accordion is untouched for them.
  let sourceSkips: Map<number, Set<string>> = $state(new Map())

  function skipSetFor(event: CalendarEvent): Set<string> {
    let s = sourceSkips.get(event.id_event)
    if (!s) {
      s = new Set(event.json_source_overrides?.skip ?? [])
      sourceSkips.set(event.id_event, s)
    }
    return s
  }
  // The FTL source-round URL that produced this committed tournament ('' if unknown).
  function skipUrlForTournament(event: CalendarEvent, tourn: Tournament): string {
    for (const s of event.json_ingest_sources ?? []) {
      if (s.status === 'committed'
          && s.weapon === tourn.enum_weapon && s.gender === tourn.enum_gender
          && (s.committed_categories ?? []).includes(tourn.enum_age_category)) {
        return s.url ?? ''
      }
    }
    return ''
  }
  function isSourceSkipped(event: CalendarEvent, url: string): boolean {
    return skipSetFor(event).has(url)
  }
  async function toggleSourceSkip(event: CalendarEvent, url: string) {
    if (!url) return
    const s = skipSetFor(event)
    if (s.has(url)) { s.delete(url) } else { s.add(url) }
    sourceSkips = new Map(sourceSkips)            // trigger reactivity
    await setEventSourceOverride(event.id_event, { skip: [...s] })
  }

  function toggleExpand(eventId: number) {
    const next = new Set(expandedIds)
    const wasExpanded = next.has(eventId)
    if (wasExpanded) {
      next.delete(eventId)
    } else {
      next.add(eventId)
      // ADR-041 follow-up: collapsed → expanded triggers a refresh so the
      // tournament list reflects any URLs populated by a prior dispatch.
      // Collapsing (▼ → ▶) is a no-op for refresh.
      void runRefreshFor(eventId)
    }
    expandedIds = next
  }

  function tournamentsForEvent(eventId: number): Tournament[] {
    return tournaments.filter(t => t.id_event === eventId)
  }

  function importStatusClass(status: string): string {
    switch (status) {
      case 'SCORED': return 'import-scored'
      case 'IMPORTED': return 'import-imported'
      case 'PLANNED': return 'import-planned'
      case 'PENDING': return 'import-pending'
      case 'REJECTED': return 'import-rejected'
      default: return ''
    }
  }

  const WEAPON_OPTIONS: WeaponType[] = ['EPEE', 'FOIL', 'SABRE']

  function toggleWeapon(w: WeaponType) {
    const next = new Set(draftWeapons)
    if (next.has(w)) {
      if (next.size > 1) next.delete(w)  // keep at least one
    } else {
      next.add(w)
    }
    draftWeapons = next
  }

  function weaponLabel(w: WeaponType): string {
    switch (w) {
      case 'EPEE': return t('epee')
      case 'FOIL': return t('foil')
      case 'SABRE': return t('sabre')
    }
  }

  function formatWeapons(weapons: WeaponType[]): string {
    return weapons.map(weaponLabel).join(' + ')
  }

  let filteredEvents = $derived(
    selectedSeasonId != null
      ? events.filter(e => e.id_season === selectedSeasonId)
      : events
  )

  // Phase 3 (ADR-044) — events with enum_status='CREATED' (skeletons). Surfaced
  // in the collapsible panel at the bottom of the EventManager.
  let skeletonEvents = $derived(filteredEvents.filter(e => e.enum_status === 'CREATED'))
  let skelPanelOpen = $state(false)

  // Phase 3 (ADR-044) — id_prior_event picker candidates: events from
  // chronologically-prior seasons. We don't expose the raw FK to events from
  // the same or future seasons because those would be invalid carry-over
  // sources.
  function priorEventCandidates(currentEvent: CalendarEvent): CalendarEvent[] {
    const currentSeason = seasons.find(s => s.id_season === currentEvent.id_season)
    if (!currentSeason) return []
    const immediatePrior = seasons
      .filter(s => s.dt_end < currentSeason.dt_start)
      .sort((a, b) => b.dt_end.localeCompare(a.dt_end))[0]
    if (!immediatePrior) return []
    return priorEvents
      .filter(e => e.id_season === immediatePrior.id_season)
      .sort((a, b) => a.txt_code.localeCompare(b.txt_code))
  }

  function openCreateForm() {
    editingId = null
    draftCode = ''
    draftPriorEventId = null
    draftName = ''
    draftLocation = ''
    draftDtStart = ''
    draftDtEnd = ''
    draftCountry = ''
    draftVenue = ''
    draftInvitation = ''
    draftRegistration = ''
    draftUrlEntryList = ''
    draftPayee = ''
    draftIban = ''
    ibanError = false
    draftRegistrationDeadline = ''
    draftEntryFee = null
    draftCurrency = 'PLN'
    draftUseSpwsRegistration = false
    draftShowSeed = false
    storedShowSeed = false
    draftShortLinks = false
    storedShortLinks = false
    draftEntryFee2w = null
    draftEntryFee3w = null
    draftUrlEvent = ''
    draftUrlEvent2 = ''
    draftUrlEvent3 = ''
    draftUrlEvent4 = ''
    draftUrlEvent5 = ''
    urlExtrasOpen = false
    draftOrganizerId = 0
    draftWeapons = new Set(['EPEE', 'FOIL', 'SABRE'] as WeaponType[])
    showForm = true
  }

  function openEditForm(event: CalendarEvent) {
    editingId = event.id_event
    draftCode = event.txt_code
    draftPriorEventId = event.id_prior_event ?? null
    draftName = event.txt_name
    draftLocation = event.txt_location ?? ''
    draftDtStart = event.dt_start ?? ''
    draftDtEnd = event.dt_end ?? ''
    draftCountry = event.txt_country ?? ''
    draftVenue = event.txt_venue_address ?? ''
    draftInvitation = event.url_invitation ?? ''
    draftRegistration = event.url_registration ?? ''
    draftUrlEntryList = event.url_entry_list ?? ''
    // The event's own override, never the resolved value — see types.ts.
    draftPayee = event.txt_event_payee ?? ''
    draftIban = event.txt_event_iban ?? ''
    ibanError = false
    draftRegistrationDeadline = event.dt_registration_deadline ?? ''
    draftEntryFee = event.num_entry_fee
    draftCurrency = event.txt_entry_fee_currency ?? 'PLN'
    draftUseSpwsRegistration = event.bool_use_spws_registration ?? false
    draftShowSeed = false
    storedShowSeed = false
    draftShortLinks = false
    storedShortLinks = false
    // The answer may come after the form moved to another event: keep it only
    // while this event's form is still the open one.
    const openedId = event.id_event
    void fetchEventShowSeed(openedId).then((show) => {
      if (editingId !== openedId) return
      draftShowSeed = show
      storedShowSeed = show
    })
    if (activeEnv === 'PROD') {
      void fetchEventShortLinks(openedId).then((on) => {
        if (editingId !== openedId) return
        draftShortLinks = on
        storedShortLinks = on
      })
    }
    // FR-176: the event's report key, with the same guard against a form that
    // has moved on to another event.
    revenueToken = null
    revenueCode = event.txt_code
    // FR-200: a form opened on another event starts with its QR codes closed.
    shortQrOpen = { reg: false, lst: false }
    shortQrSvg = { reg: '', lst: '' }
    shortCopied = null
    shortError = ''
    revenueCopied = false
    revenueError = ''
    if (event.bool_use_spws_registration) {
      void fetchEventReportToken(openedId).then((token) => {
        if (editingId !== openedId) return
        revenueToken = token
      })
    }
    // FR-205: a form opened on another event starts with no letter key.
    letterToken = null
    letterCopied = null
    letterError = ''
    if (activeEnv === 'PROD' && isSpwsEvent(event)) {
      void fetchEventLetterToken(openedId).then((token) => {
        if (editingId !== openedId) return
        letterToken = token
      })
    }
    draftEntryFee2w = event.num_entry_fee_2w ?? null
    draftEntryFee3w = event.num_entry_fee_3w ?? null
    draftUrlEvent = event.url_event ?? ''
    draftUrlEvent2 = event.url_event_2 ?? ''
    draftUrlEvent3 = event.url_event_3 ?? ''
    draftUrlEvent4 = event.url_event_4 ?? ''
    draftUrlEvent5 = event.url_event_5 ?? ''
    urlExtrasOpen = !!(event.url_event_2 || event.url_event_3 || event.url_event_4 || event.url_event_5)
    draftOrganizerId = event.id_organizer ?? 0
    draftWeapons = new Set((event.arr_weapons ?? ['EPEE', 'FOIL', 'SABRE']) as WeaponType[])
    draftStatus = event.enum_status
    showForm = true
  }

  function closeForm() {
    showForm = false
    editingId = null
  }

  // ADR-040: trim whitespace, drop empties, dedupe preserving first occurrence,
  // pad with NULL to length 5. Slot positions are non-semantic — compaction
  // guarantees the "URL #1 is the canonical primary URL" invariant.
  function compactUrls(urls: (string | null | undefined)[]): (string | null)[] {
    const seen = new Set<string>()
    const compact: string[] = []
    for (const u of urls) {
      const trimmed = (u ?? '').trim()
      if (trimmed && !seen.has(trimmed)) {
        seen.add(trimmed)
        compact.push(trimmed)
      }
    }
    const padded: (string | null)[] = [...compact]
    while (padded.length < 5) padded.push(null)
    return padded.slice(0, 5)
  }

  function handleSave() {
    // Vetted here so the administrator is told why, at the field. The database
    // CHECK is what actually binds; this exists so the failure is understood at
    // the point it happens rather than arriving as a constraint violation.
    // Blank is valid and means "inherit the organizer account".
    ibanError = !isBlank(draftIban) && !isValidIban(draftIban)
    if (ibanError) return

    const compact = compactUrls([draftUrlEvent, draftUrlEvent2, draftUrlEvent3, draftUrlEvent4, draftUrlEvent5])
    const params = {
      name: draftName,
      location: draftLocation || undefined,
      dtStart: draftDtStart || undefined,
      dtEnd: draftDtEnd || undefined,
      urlEvent: compact[0] ?? undefined,
      country: draftCountry || undefined,
      venueAddress: draftVenue || undefined,
      invitation: draftInvitation || undefined,
      registration: draftRegistration || undefined,
      registrationDeadline: draftRegistrationDeadline || undefined,
      entryFee: draftEntryFee ?? undefined,
      entryFeeCurrency: draftCurrency || undefined,
      // P2.8 (ADR-079/080) — "Rejestracja SPWS" section. The toggle is always
      // sent (never "leave unchanged") since it's an explicit checkbox on this
      // form; fee tiers follow entryFee's undefined-when-empty convention.
      useSpwsRegistration: draftUseSpwsRegistration,
      entryFee2w: draftEntryFee2w ?? undefined,
      entryFee3w: draftEntryFee3w ?? undefined,
      // ADR-079 amend — entry-list URL, always sent with the form (like
      // `registration`); '' when the toggle is off so the RPC clears it.
      urlEntryList: draftUrlEntryList || undefined,
      // Always sent: '' explicitly clears the override and falls the event back
      // to its organizer's account. No organizer e-mail is sent: the column is
      // retired and fn_update_event leaves it unchanged (ADR-080 amendment
      // 2026-10-24).
      payee: draftPayee.trim(),
      iban: draftIban.trim(),
      organizerId: draftOrganizerId || undefined,
      weapons: [...draftWeapons],
      urlEvent2: compact[1],
      urlEvent3: compact[2],
      urlEvent4: compact[3],
      urlEvent5: compact[4],
      // Phase 3 (ADR-044): only send `code` when it changed (so update v2's
      // cascade doesn't fire on no-op saves). The picker is authoritative for
      // the carry-over FK: a chosen event sets the link, "— none —" sends the
      // -1 sentinel so fn_update_event clears it (a bare NULL would mean "leave
      // unchanged", which can't express an explicit unlink — migration
      // 20260627000001).
      code: editingId != null && draftCode && filteredEvents.find((e) => e.id_event === editingId)?.txt_code !== draftCode
        ? draftCode
        : undefined,
      priorEventId: draftPriorEventId ?? -1,
    }
    if (editingId != null) {
      onupdate(editingId, params)
      const originalEvent = filteredEvents.find(e => e.id_event === editingId)
      if (originalEvent && draftStatus !== originalEvent.enum_status) {
        onupdatestatus(editingId, draftStatus)
      }
      // FR-175: what the box means is "on with our registration"; send it only
      // when that differs from what is stored.
      const showSeed = draftUseSpwsRegistration && draftShowSeed
      if (showSeed !== storedShowSeed) {
        onupdateshowseed(editingId, showSeed)
      }
      // FR-200 rev 5: the same rule for the switch of the short links, on PROD only.
      if (activeEnv === 'PROD') {
        const shortLinks = draftUseSpwsRegistration && draftShortLinks
        if (shortLinks !== storedShortLinks) {
          onupdateshortlinks(editingId, shortLinks)
        }
      }
    } else {
      oncreate(params)
    }
    closeForm()
  }

  function handleStatusChange(_eventId: number, _newStatus: string) {
  }
</script>

<style>
  .event-manager {
    padding: 16px;
  }
  /* Phase 3 (ADR-044): inline season selector at top of EventManager. */
  .season-selector-label {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: #555;
    margin-right: auto;
  }
  .season-selector-label select {
    padding: 5px 8px;
    border: 1px solid #ccc;
    border-radius: 4px;
    background: #fff;
    font-size: 13px;
    color: #333;
    font-family: inherit;
  }
  /* Phase 3 — txt_code + id_prior_event annotated fields. */
  .event-form .annotate-new {
    border-left: 3px solid #fbbf24;
    padding-left: 10px;
    background: rgba(251, 191, 36, 0.05);
  }
  .event-form .cascade-hint {
    font-size: 12px;
    color: #8a6d1b;
    margin-top: 4px;
    padding: 4px 8px;
    background: rgba(251, 191, 36, 0.10);
    border-radius: 4px;
  }
  .letter-message { margin: 6px 0; padding: 8px 10px; border: 1px dashed var(--border, #b9c1cc); border-radius: 8px; font-size: 0.85rem; overflow-wrap: anywhere; }
  /* P2.8 (ADR-079/080) — "Rejestracja SPWS" section. */
  .spws-registration-section {
    display: flex;
    flex-direction: column;
    gap: 8px;
    border-left: 3px solid #4a90d9;
    padding: 8px 10px;
    background: rgba(74, 144, 217, 0.05);
    border-radius: 4px;
  }
  .spws-registration-title {
    font-weight: 600;
    font-size: 13px;
    color: #2c5f8a;
  }
  .spws-registration-section .toggle-label {
    flex-direction: row !important;
    align-items: center;
    gap: 6px !important;
  }
  /* FR-175 — the hint under the "show the ranking place" box. It takes no
     width of its own (contain: inline-size), so it wraps inside the section's
     width instead of widening it, and the form keeps its layout. A whole-pixel
     line height keeps everything below it on whole pixels. */
  .show-seed-hint {
    margin: -4px 0 0 22px;
    font-size: 12px;
    line-height: 16px;
    color: #666;
    contain: inline-size;
  }
  /* FR-176 — the revenue forecast link. Nothing in it sets the section's
     width (I32): the input may shrink, the buttons wrap, the hint takes no
     width of its own, and line heights are whole pixels. */
  .revenue-link {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
  }
  .revenue-link-label {
    font-size: 13px;
    line-height: 18px;
  }
  .revenue-link input {
    min-width: 0;
    width: 100%;
    box-sizing: border-box;
  }
  .revenue-buttons {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    min-width: 0;
  }
  /* The three controls are whole pixels tall (22px), so nothing below the
     block lands on a fraction of a pixel. „Otwórz” is a link (it opens a new
     tab) dressed as its two neighbours. */
  .revenue-buttons button,
  .revenue-buttons a {
    box-sizing: border-box;
    display: inline-flex;
    align-items: center;
    height: 22px;
    padding: 0 8px;
    border: 1px solid #767676;
    border-radius: 3px;
    background: #efefef;
    color: #000;
    font: inherit;
    font-size: 13px;
    line-height: 18px;
    text-decoration: none;
    cursor: pointer;
  }
  .revenue-buttons button:disabled {
    opacity: 0.6;
    cursor: progress;
  }
  .short-row {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }
  .short-row-label {
    font-size: 12px;
    line-height: 16px;
    color: #444;
  }
  .short-qr {
    width: 160px;
    height: 160px;
  }
  .short-qr :global(svg) {
    display: block;
    width: 100%;
    height: 100%;
  }
  .revenue-hint {
    margin: 0;
    font-size: 12px;
    line-height: 16px;
    color: #666;
    contain: inline-size;
  }
  /* Phase 3 — Skeletons collapsible panel at bottom. */
  .skel-panel {
    margin-top: 16px;
    border: 1px dashed #b794f6;
    border-radius: 6px;
    background: #f7f3ff;
    overflow: hidden;
  }
  .skel-panel-header {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 14px;
    background: #ede4fb;
    border: none;
    cursor: pointer;
    text-align: left;
    font: inherit;
    color: #4a2a8a;
    font-weight: 700;
  }
  .skel-panel-header:hover {
    background: #e2d4f6;
  }
  .skel-chevron {
    font-size: 11px;
    color: #6b46c1;
  }
  .skel-title {
    flex: 1;
    font-size: 13px;
  }
  .skel-count {
    background: #b794f6;
    color: #fff;
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 11px;
    font-weight: 700;
  }
  .skel-panel-body {
    padding: 8px 14px 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .skel-empty {
    font-size: 13px;
    color: #888;
    font-style: italic;
    padding: 8px 0;
  }
  .skel-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 6px 8px;
    background: #fff;
    border: 1px solid #e2d4f6;
    border-left: 3px solid #b794f6;
    border-radius: 4px;
    font-size: 13px;
  }
  .skel-row-code {
    font-family: 'SF Mono', Monaco, monospace;
    font-weight: 700;
    color: #4a2a8a;
    min-width: 80px;
  }
  .skel-row-name {
    flex: 1;
    color: #555;
  }
  .event-status-badge.status-created {
    background: #2a2a3a;
    color: #fff;
    border: 1px dashed #888;
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
  }
  .event-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 16px;
  }
  .event-header h3 {
    margin: 0;
    font-size: 18px;
    color: #333;
  }
  .add-btn {
    padding: 8px 16px;
    border: none;
    border-radius: 4px;
    background: #4a90d9;
    color: #fff;
    font-size: 14px;
    cursor: pointer;
  }
  .add-btn:hover {
    background: #3a7bc8;
  }
  .event-form {
    display: flex;
    gap: 12px;
    align-items: flex-end;
    padding: 12px;
    margin-bottom: 8px;
    background: #eef4fb;
    border: 1px solid #b8d4ee;
    border-radius: 4px;
    flex-wrap: wrap;
  }
  .event-form label {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 13px;
    color: #555;
  }
  .event-form input,
  .event-form select {
    padding: 6px 10px;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-size: 14px;
  }
  .weapons-row {
    display: flex;
    gap: 10px;
  }
  .weapon-check {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 4px;
    font-size: 13px;
    cursor: pointer;
  }
  .event-weapons {
    font-size: 12px;
    color: #4a90d9;
  }
  /* ADR-041 follow-up: expand triangle morphs into spinner / status glyph
     during refresh. Colours stay subtle so the calendar isn't visually busy. */
  .expand-btn.refreshing {
    color: #2a5a9a;
    animation: spws-spin 1.1s linear infinite;
    display: inline-block;
  }
  .expand-btn.refresh-success { color: #2a7a3a; }
  .expand-btn.refresh-failed  { color: #c33; }
  @keyframes spws-spin { to { transform: rotate(360deg); } }

  .dispatch-status {
    margin: 6px 12px 8px 12px;
    padding: 8px 12px;
    border-radius: 4px;
    font-size: 13px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  .dispatch-status.dispatch-pending { background: #f0f6ff; border: 1px solid #b8d4ee; color: #2a5a9a; }
  .dispatch-status.dispatch-success { background: #f0fff4; border: 1px solid #b8e6c4; color: #2a7a3a; }
  .dispatch-status.dispatch-error   { background: #fff0f0; border: 1px solid #fcc;    color: #c33; }
  .dispatch-status .dispatch-link { color: inherit; text-decoration: underline; font-weight: 600; }
  .url-section {
    display: flex;
    flex-direction: column;
    gap: 6px;
    width: 100%;
    padding: 10px 12px;
    border: 1px dashed #b8d4ee;
    border-radius: 4px;
    background: rgba(74, 144, 217, 0.04);
  }
  .url-section-header {
    font-size: 12px;
    font-weight: 600;
    color: #4a90d9;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }
  .url-row {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .url-row input { flex: 1; }
  .url-num {
    font-size: 11px;
    font-family: monospace;
    color: #888;
    background: #fff;
    border: 1px solid #ccc;
    border-radius: 4px;
    padding: 4px 8px;
    min-width: 56px;
    text-align: center;
  }
  .url-num.primary { color: #4a90d9; border-color: #4a90d9; background: rgba(74, 144, 217, 0.08); }
  .disclosure-btn {
    align-self: flex-start;
    background: none;
    border: none;
    color: #4a90d9;
    font-size: 12px;
    cursor: pointer;
    padding: 4px 0;
  }
  .disclosure-btn:hover { text-decoration: underline; }
  .filled-count { color: #888; margin-left: 4px; }
  .fee-row {
    display: flex;
    gap: 6px;
  }
  .fee-row input {
    flex: 1;
    min-width: 80px;
  }
  .fee-row select {
    width: 70px;
  }
  .form-actions {
    display: flex;
    gap: 8px;
    align-items: flex-end;
  }
  .save-btn {
    padding: 6px 14px;
    border: none;
    border-radius: 4px;
    background: #2ecc71;
    color: #fff;
    font-size: 13px;
    cursor: pointer;
  }
  .cancel-btn {
    padding: 6px 14px;
    border: 1px solid #ccc;
    border-radius: 4px;
    background: #fff;
    color: #555;
    font-size: 13px;
    cursor: pointer;
  }
  .event-list {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .event-row {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 10px 12px;
    background: #fff;
    border: 1px solid #e8e8e8;
    border-radius: 4px;
  }
  .event-row:hover {
    background: #f8f9fa;
  }
  .event-cell {
    font-size: 14px;
    color: #333;
  }
  .event-cell.actions {
    margin-left: auto;
    display: flex;
    gap: 6px;
  }
  .status-badge {
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 10px;
    font-weight: 600;
  }
  .status-completed { background: #d4edda; color: #155724; }
  .status-scheduled { background: #cce5ff; color: #004085; }
  .status-planned { background: #e2e3e5; color: #383d41; }
  .status-cancelled { background: #f8d7da; color: #721c24; }
  .status-inprogress { background: #fff3cd; color: #856404; }
  .status-changed { background: #ffe0cc; color: #8a4500; }
  .status-awaiting { background: #fef3c7; color: #92400e; }
  .status-created { background: #ede0ff; color: #5b21b6; }
  .status-scored { background: #d3efe9; color: #00564a; }
  .event-url-link {
    text-decoration: none;
    font-size: 14px;
  }
  .event-url-link:hover {
    opacity: 0.7;
  }
  .icon-btn {
    border: 1px solid #ccc;
    background: #fff;
    cursor: pointer;
    font-size: 14px;
    padding: 4px 8px;
    border-radius: 4px;
    color: #555;
    transition: all 0.15s;
  }
  .icon-btn:hover {
    background: #f0f0f0;
    border-color: #999;
    color: #222;
  }
  .icon-btn.delete {
    color: #999;
  }
  .icon-btn.delete:hover {
    background: #ffeef0;
    border-color: #c33;
    color: #c33;
  }
  .event-card {
    margin-bottom: 2px;
  }
  .expand-btn {
    border: none;
    background: none;
    cursor: pointer;
    font-size: 12px;
    padding: 4px;
    color: #4a90d9;
    min-width: 20px;
  }
  .tournament-count-badge {
    background: #e0e8f0;
    color: #4a90d9;
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 11px;
    font-weight: 600;
    min-width: 24px;
    text-align: center;
  }
  .tournament-list {
    background: #f4f6f8;
    border: 1px solid #e0e0e0;
    border-top: none;
    border-radius: 0 0 4px 4px;
    padding: 4px 12px 8px 32px;
  }
  .tourn-edit-form {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    padding: 10px;
    background: #f5f7f0;
    border: 1px solid #d4dcc8;
    border-radius: 4px;
    margin-bottom: 6px;
    font-size: 13px;
  }
  .tourn-edit-form label {
    display: flex;
    flex-direction: column;
    gap: 2px;
    font-size: 11px;
    font-weight: 600;
    color: #666;
  }
  .tourn-edit-form input,
  .tourn-edit-form select {
    padding: 4px 8px;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-size: 13px;
  }
  .add-btn {
    margin-top: 6px;
    font-size: 12px;
    color: #4a90d9;
    background: none;
    border: 1px dashed #4a90d9;
    border-radius: 4px;
    padding: 4px 12px;
    cursor: pointer;
  }
  .add-btn:hover {
    background: #f0f6ff;
  }
  .tourn-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 6px 0;
    border-bottom: 1px solid #e8e8e8;
    font-size: 13px;
  }
  .tourn-row:last-child {
    border-bottom: none;
  }
  .tourn-cell {
    color: #333;
  }
  .tourn-code {
    font-family: monospace;
    font-size: 12px;
    color: #4a90d9;
    min-width: 180px;
  }
  .tourn-code-link {
    color: inherit;
    text-decoration: none;
  }
  .tourn-code-link:hover {
    text-decoration: underline;
  }
  .tourn-code-link::after {
    content: " ↗";
    font-size: 10px;
    color: #999;
  }
  .tourn-type-badge {
    font-size: 10px;
    padding: 1px 6px;
    border-radius: 8px;
    font-weight: 600;
    background: #d4edda;
    color: #155724;
  }
  .import-badge {
    font-size: 10px;
    padding: 1px 6px;
    border-radius: 8px;
    font-weight: 600;
  }
  .import-scored { background: #d4edda; color: #155724; }
  .import-imported { background: #cce5ff; color: #004085; }
  .import-planned { background: #e2e3e5; color: #383d41; }
  .import-pending { background: #fff3cd; color: #856404; }
  .import-rejected { background: #f8d7da; color: #721c24; }
  .action-btn {
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 12px;
    cursor: pointer;
    font-weight: 600;
    border: 1px solid;
  }
  .import-btn {
    background: #d4edda;
    color: #155724;
    border-color: #155724;
  }
  .import-btn:hover {
    background: #c3e6cb;
  }

  /* LAYOUT.01 (24 Oct 2026): on a phone the header and each row wrap instead
     of widening the page (694 px at a 375 px viewport before). Desktop rules
     above are untouched; this block applies only below 600 px. */
  @media (max-width: 600px) {
    .event-header {
      flex-wrap: wrap;
      gap: 8px;
    }
    .season-selector-label {
      flex-wrap: wrap;
      min-width: 0;
    }
    .season-selector-label select {
      max-width: 100%;
    }
    .event-row {
      flex-wrap: wrap;
      gap: 6px 12px;
    }
    /* The name takes the rest of the first line, beside the expand arrow,
       and wraps inside it rather than dropping below the arrow. */
    .event-cell[data-field="event-name"] {
      flex: 1 1 calc(100% - 48px);
      min-width: 0;
    }
  }
</style>
