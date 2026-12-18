<template>
  <div class="pt-24 pb-16 text-white">
    <div class="container-page">
      <AsyncState
        :loading="loading"
        :error="error"
        :empty="!loading && !error && !finding"
        empty-text="Finding not found."
        empty-hint="It may belong to a program you do not have access to."
        @retry="loadAll"
      >
        <template v-if="finding">
          <PageHeader
            badge="FINDING"
            :title="finding.title || 'Untitled finding'"
            :subtitle="finding.endpoint"
          >
            <template #actions>
              <button class="btn-ghost text-xs" @click="loadAll">Refresh</button>
            </template>
          </PageHeader>

          <!-- Global action error (409 conflict, 422 gate, 403 role…) -->
          <p
            v-if="actionError"
            role="alert"
            class="mb-5 rounded-xl border border-red-400/30 bg-red-500/10 px-4 py-3 text-[13px] text-red-300"
          >
            {{ actionError }}
          </p>

          <div class="mb-6 flex flex-wrap items-center gap-2">
            <span class="rounded border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider" :class="statusClass(finding.status)">
              {{ finding.status }}
            </span>
            <span class="rounded border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider" :class="severityClass(finding.severity)">
              {{ finding.severity || 'UNSCORED' }}
            </span>
            <span class="rounded border border-white/15 bg-white/[0.04] px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider text-gray-400">
              validation: {{ finding.validation_status }}
            </span>
            <span
              class="rounded border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider"
              :class="scopeClass(finding.scope?.scope_status)"
            >
              scope: {{ finding.scope?.scope_status || 'UNKNOWN' }}
            </span>
            <span class="font-mono text-[11px] text-gray-600">{{ finding.category }}</span>
            <span v-if="finding.confidence !== null && finding.confidence !== undefined" class="font-mono text-[11px] text-gray-500">
              confidence {{ finding.confidence }}
            </span>
          </div>

          <!-- Tabs -->
          <div class="mb-6 flex flex-wrap gap-1.5 border-b border-white/[0.07] pb-3">
            <button
              v-for="item in TABS"
              :key="item.id"
              class="rounded-lg px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider transition-colors"
              :class="tab === item.id ? 'border border-cyan-400/40 bg-cyan-400/10 text-cyan-300' : 'border border-transparent text-gray-500 hover:text-gray-300'"
              @click="tab = item.id"
            >
              {{ item.label }}
            </button>
          </div>

          <!-- ══════════════ Overview ══════════════ -->
          <section v-if="tab === 'overview'" class="grid gap-6 lg:grid-cols-3">
            <div class="panel p-5 lg:col-span-2">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Details</h2>
              <dl class="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Program</dt>
                  <dd class="mt-0.5 font-mono text-[13px] text-cyan-300/90">{{ finding.program_id }}</dd>
                </div>
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Endpoint</dt>
                  <dd class="mt-0.5 break-all font-mono text-[13px] text-gray-300">{{ finding.endpoint }}</dd>
                </div>
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Scope at ingest</dt>
                  <dd class="mt-0.5 text-[13px] text-gray-400">
                    {{ finding.scope?.scope_status }}
                    <span class="text-gray-600">— {{ finding.scope?.reason || 'no reason recorded' }}</span>
                  </dd>
                </div>
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Asset</dt>
                  <dd class="mt-0.5 font-mono text-[13px] text-gray-400">{{ finding.asset_id || '—' }}</dd>
                </div>
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">First observed</dt>
                  <dd class="mt-0.5 font-mono text-[12px] text-gray-500">{{ formatDateTime(finding.first_observed_at) }}</dd>
                </div>
                <div>
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Last observed</dt>
                  <dd class="mt-0.5 font-mono text-[12px] text-gray-500">{{ formatDateTime(finding.last_observed_at) }}</dd>
                </div>
                <div v-if="finding.researcher_severity">
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Researcher severity</dt>
                  <dd class="mt-0.5 text-[13px] text-gray-300">
                    {{ finding.researcher_severity }}
                    <span class="text-gray-600">— {{ finding.severity_rationale }}</span>
                  </dd>
                </div>
                <div v-if="finding.assigned_to">
                  <dt class="text-[11px] uppercase tracking-wider text-gray-600">Assigned to</dt>
                  <dd class="mt-0.5 font-mono text-[13px] text-gray-400">{{ finding.assigned_to }}</dd>
                </div>
              </dl>

              <p class="mt-5 rounded-lg border border-white/[0.07] bg-white/[0.02] px-3 py-2 text-[11px] leading-relaxed text-gray-600">
                Scanner output is an observation, not a confirmed vulnerability. Validation status,
                severity and confidence are independent — none of them alone changes the lifecycle state.
              </p>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Lifecycle</h2>

              <div class="mb-4 flex flex-col gap-2">
                <span class="text-[11px] uppercase tracking-wider text-gray-600">Allowed next states</span>
                <div class="flex flex-wrap gap-1.5">
                  <span
                    v-for="next in nextStatuses"
                    :key="next"
                    class="rounded border border-cyan-400/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] text-cyan-300"
                  >
                    {{ next }}
                  </span>
                  <span v-if="nextStatuses.length === 0" class="font-mono text-[11px] text-gray-600">terminal state</span>
                </div>
              </div>

              <label class="mb-2 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Move to</span>
                <select v-model="transitionForm.to" class="field cursor-pointer">
                  <option value="" disabled>Select state…</option>
                  <option v-for="next in nextStatuses" :key="next" :value="next">{{ next }}</option>
                </select>
              </label>

              <label class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Reason (required)</span>
                <textarea
                  v-model.trim="transitionForm.reason"
                  rows="2"
                  class="field resize-none"
                  placeholder="Why is this transition justified?"
                ></textarea>
              </label>

              <button
                class="btn-primary w-full text-xs"
                :disabled="busy || !transitionForm.to || transitionForm.reason.length < 3"
                @click="submitTransition"
              >
                Apply transition
              </button>

              <p class="mt-3 text-[11px] leading-relaxed text-gray-600">
                VALIDATED needs evidence, REPORT_READY needs a complete verified report and the
                current scope re-check; SUBMITTED and ACCEPTED are manual records only.
              </p>
            </div>
          </section>

          <!-- ══════════════ Evidence ══════════════ -->
          <section v-else-if="tab === 'evidence'" class="grid gap-6 lg:grid-cols-3">
            <div class="panel p-5 lg:col-span-2">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Evidence ({{ evidence.length }})</h2>

              <AsyncState
                :loading="evidenceLoading"
                :error="evidenceError"
                :empty="!evidenceLoading && evidence.length === 0"
                empty-text="No evidence attached yet."
                empty-hint="Evidence requires the researcher role on this program."
                @retry="loadEvidence"
              >
                <ul class="divide-y divide-white/[0.06]">
                  <li v-for="item in evidence" :key="item.id" class="py-4">
                    <div class="flex items-start justify-between gap-4">
                      <div class="min-w-0">
                        <div class="flex flex-wrap items-center gap-2">
                          <span class="rounded border border-cyan-400/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] uppercase text-cyan-300">
                            {{ item.type }}
                          </span>
                          <span class="font-mono text-[10px] text-gray-600">{{ item.redaction_status }}</span>
                          <span class="font-mono text-[10px] text-gray-600">{{ item.sensitivity }}</span>
                        </div>
                        <p v-if="item.summary" class="mt-1.5 text-[13px] text-gray-300">{{ item.summary }}</p>
                        <pre class="mt-2 overflow-x-auto rounded-lg bg-black/40 p-3 font-mono text-[11px] leading-relaxed text-gray-400">{{ JSON.stringify(item.content, null, 2) }}</pre>
                        <p class="mt-1.5 font-mono text-[10px] text-gray-700">
                          sha256 {{ (item.sha256 || '').slice(0, 16) }}… · {{ formatDateTime(item.created_at) }}
                        </p>
                      </div>
                      <button
                        class="shrink-0 rounded-lg border border-red-400/30 px-2.5 py-1.5 text-[10px] uppercase tracking-wider text-red-300/80 transition-colors hover:bg-red-500/10"
                        :disabled="busy"
                        @click="archiveEvidence(item.id)"
                      >
                        Archive
                      </button>
                    </div>
                  </li>
                </ul>
              </AsyncState>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Add evidence</h2>

              <label class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Type</span>
                <select v-model="evidenceForm.type" class="field cursor-pointer">
                  <option value="status_code">status_code</option>
                  <option value="header_names">header_names</option>
                  <option value="researcher_note">researcher_note</option>
                  <option value="steps">steps</option>
                  <option value="scanner_output">scanner_output (reference)</option>
                  <option value="event">event</option>
                </select>
              </label>

              <label v-if="evidenceForm.type === 'status_code'" class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">HTTP status</span>
                <input v-model.number="evidenceForm.statusCode" type="number" min="100" max="599" class="field font-mono" />
              </label>

              <label v-else-if="evidenceForm.type === 'header_names'" class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">
                  Header names (comma separated — values are rejected)
                </span>
                <input v-model="evidenceForm.headerNames" type="text" class="field font-mono" placeholder="content-type, x-frame-options" />
              </label>

              <label v-else-if="evidenceForm.type === 'scanner_output'" class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Tool</span>
                <input v-model="evidenceForm.tool" type="text" class="field font-mono" placeholder="nuclei / manual / …" />
              </label>

              <label v-else-if="evidenceForm.type === 'event'" class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Event name</span>
                <input v-model="evidenceForm.eventName" type="text" class="field" placeholder="admin login observed" />
              </label>

              <label v-if="['researcher_note', 'steps'].includes(evidenceForm.type)" class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Text (secrets are redacted)</span>
                <textarea v-model="evidenceForm.text" rows="5" class="field resize-y" placeholder="Observation details…"></textarea>
              </label>

              <label class="mb-3 block">
                <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Summary (optional)</span>
                <input v-model="evidenceForm.summary" type="text" class="field" placeholder="One line context" />
              </label>

              <button class="btn-primary w-full text-xs" :disabled="busy" @click="submitEvidence">
                Store evidence
              </button>
            </div>
          </section>

          <!-- ══════════════ History ══════════════ -->
          <section v-else-if="tab === 'history'" class="grid gap-6 lg:grid-cols-2">
            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Status history</h2>
              <ol v-if="history.length" class="space-y-3">
                <li v-for="(event, index) in [...history].reverse()" :key="index" class="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
                  <div class="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span class="text-gray-600">{{ event.from }}</span>
                    <span class="text-cyan-400">→</span>
                    <span class="text-cyan-300">{{ event.to }}</span>
                    <span class="ml-auto text-gray-700">{{ formatDateTime(event.created_at) }}</span>
                  </div>
                  <p class="mt-1.5 text-[12px] text-gray-400">{{ event.reason }}</p>
                  <p class="mt-1 font-mono text-[10px] text-gray-700">by {{ event.actor_name || event.actor }}</p>
                </li>
              </ol>
              <p v-else class="text-[13px] text-gray-600">No transitions recorded yet.</p>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Validation history</h2>

              <div class="mb-4 rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
                <div class="mb-2 flex flex-wrap gap-2">
                  <select v-model="validationForm.validation_status" class="field w-auto cursor-pointer text-xs">
                    <option v-for="status in VALIDATION_STATUSES" :key="status" :value="status">{{ status }}</option>
                  </select>
                  <input v-model.number="validationForm.confidence" type="number" min="0" max="100" class="field w-24 font-mono text-xs" placeholder="conf" />
                </div>
                <textarea
                  v-model.trim="validationForm.explanation"
                  rows="2"
                  class="field mb-2 resize-none text-xs"
                  placeholder="Why this evaluation? (required)"
                ></textarea>
                <button
                  class="btn-ghost w-full text-xs"
                  :disabled="busy || validationForm.explanation.length < 3"
                  @click="submitValidation"
                >
                  Record validation
                </button>
                <p class="mt-2 text-[10px] leading-relaxed text-gray-600">
                  CONFIRMED_BY_RESEARCHER is only ever recorded through this explicit action and
                  requires attached evidence.
                </p>
              </div>

              <ol v-if="validationHistory.length" class="space-y-3">
                <li v-for="(record, index) in validationHistory" :key="index" class="rounded-lg border border-white/[0.07] p-3">
                  <div class="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span class="text-cyan-300">{{ record.validation_status }}</span>
                    <span class="text-gray-600">{{ record.method }}</span>
                    <span v-if="record.confidence !== null && record.confidence !== undefined" class="text-gray-500">
                      {{ record.confidence }}%
                    </span>
                    <span class="ml-auto text-gray-700">{{ formatDateTime(record.created_at) }}</span>
                  </div>
                  <p class="mt-1.5 text-[12px] text-gray-400">{{ record.explanation }}</p>
                </li>
              </ol>
              <p v-else class="text-[13px] text-gray-600">No validation records yet.</p>
            </div>
          </section>

          <!-- ══════════════ Reports ══════════════ -->
          <section v-else-if="tab === 'reports'" class="grid gap-6 lg:grid-cols-3">
            <div class="panel p-5 lg:col-span-2">
              <div class="mb-4 flex items-center justify-between gap-3">
                <h2 class="font-mono text-[11px] uppercase tracking-widest text-gray-500">
                  Report draft
                  <span v-if="reportVersion" class="text-cyan-400/70">· v{{ reportVersion }}</span>
                </h2>
                <div v-if="reportId" class="flex flex-wrap gap-1.5">
                  <button class="btn-ghost text-[10px]" :disabled="busy" @click="exportReport('markdown')">Export .md</button>
                  <button class="btn-ghost text-[10px]" :disabled="busy" @click="exportReport('html')">Export .html</button>
                  <button class="btn-ghost text-[10px]" :disabled="busy" @click="exportReport('json')">Export .json</button>
                </div>
              </div>

              <div class="grid gap-3 sm:grid-cols-2">
                <label class="block sm:col-span-2">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Title</span>
                  <input v-model="reportForm.title" type="text" class="field" />
                </label>
                <label class="block sm:col-span-2">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Summary</span>
                  <textarea v-model="reportForm.summary" rows="2" class="field resize-y"></textarea>
                </label>
                <label class="block sm:col-span-2">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Description</span>
                  <textarea v-model="reportForm.description" rows="4" class="field resize-y"></textarea>
                </label>
                <label class="block sm:col-span-2">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Reproduction steps</span>
                  <textarea v-model="reportForm.reproduction_steps" rows="4" class="field resize-y"></textarea>
                </label>
                <label class="block">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Expected behavior</span>
                  <textarea v-model="reportForm.expected_behavior" rows="3" class="field resize-y"></textarea>
                </label>
                <label class="block">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Actual behavior</span>
                  <textarea v-model="reportForm.actual_behavior" rows="3" class="field resize-y"></textarea>
                </label>
                <label class="block sm:col-span-2">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Security impact</span>
                  <textarea v-model="reportForm.impact" rows="3" class="field resize-y"></textarea>
                </label>
                <label class="block">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">Remediation</span>
                  <textarea v-model="reportForm.remediation" rows="2" class="field resize-y"></textarea>
                </label>
                <label class="block">
                  <span class="mb-1 block text-[11px] uppercase tracking-wider text-gray-600">References</span>
                  <textarea v-model="reportForm.references" rows="2" class="field resize-y"></textarea>
                </label>
              </div>

              <label class="mt-3 flex items-center gap-2 text-[12px] text-gray-400">
                <input v-model="reportForm.reproduction_verified" type="checkbox" class="accent-cyan-400" />
                Reproduction steps were verified by me (researcher)
              </label>

              <div class="mt-4 flex flex-wrap items-center gap-2">
                <button class="btn-primary text-xs" :disabled="busy" @click="saveReport">
                  {{ reportId ? 'Save new version' : 'Create draft' }}
                </button>
                <span v-if="reportMissing.length" class="font-mono text-[10px] text-yellow-300/70">
                  missing for readiness: {{ reportMissing.join(', ') }}
                </span>
                <span v-else-if="reportId" class="font-mono text-[10px] text-emerald-400/70">
                  all required sections present
                </span>
              </div>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Versions</h2>
              <ul v-if="reports.length" class="space-y-2">
                <li
                  v-for="item in reports"
                  :key="item.id"
                  class="flex items-center justify-between rounded-lg border border-white/[0.07] px-3 py-2"
                >
                  <span class="font-mono text-[12px]" :class="item.version === reportVersion ? 'text-cyan-300' : 'text-gray-500'">
                    v{{ item.version }}
                  </span>
                  <span class="font-mono text-[10px] text-gray-700">{{ formatDateTime(item.created_at) }}</span>
                  <button
                    v-if="item.version !== reportVersion"
                    class="text-[10px] uppercase tracking-wider text-gray-500 hover:text-cyan-300"
                    @click="loadReportVersion(item)"
                  >
                    view
                  </button>
                </li>
              </ul>
              <p v-else class="text-[13px] text-gray-600">No report draft yet.</p>

              <p class="mt-4 text-[11px] leading-relaxed text-gray-600">
                Exports are escaped attachments and never a submission. Saving creates an immutable
                new version — concurrent edits fail with a conflict you can resolve by reloading.
              </p>
            </div>
          </section>

          <!-- ══════════════ Duplicates ══════════════ -->
          <section v-else-if="tab === 'duplicates'" class="grid gap-6 lg:grid-cols-2">
            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Candidate duplicates</h2>

              <AsyncState
                :loading="duplicatesLoading"
                :error="duplicatesError"
                :empty="!duplicatesLoading && duplicates.length === 0"
                empty-text="No similar findings in this program."
                @retry="loadDuplicates"
              >
                <ul class="space-y-2">
                  <li
                    v-for="candidate in duplicates"
                    :key="candidate.id"
                    class="flex flex-wrap items-center gap-3 rounded-lg border border-white/[0.07] px-3 py-2.5"
                  >
                    <div class="min-w-0 flex-1">
                      <p class="truncate text-[13px] text-gray-300">{{ candidate.title }}</p>
                      <p class="truncate font-mono text-[10px] text-gray-600">
                        {{ candidate.similarity }} · {{ candidate.status }} · {{ candidate.endpoint }}
                      </p>
                    </div>
                    <input
                      v-model="mergeReason"
                      type="text"
                      class="field w-36 text-xs"
                      placeholder="reason"
                    />
                    <button
                      class="btn-ghost text-[10px]"
                      :disabled="busy || mergeReason.length < 3"
                      @click="mergeWith(candidate.id)"
                    >
                      Merge into this
                    </button>
                    <button
                      class="btn-ghost text-[10px]"
                      :disabled="busy || mergeReason.length < 3"
                      @click="markRelated(candidate.id)"
                    >
                      Mark related
                    </button>
                  </li>
                </ul>
              </AsyncState>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Relationships</h2>
              <ul v-if="relationships.length" class="space-y-3">
                <li v-for="rel in relationships" :key="rel.id" class="rounded-lg border border-white/[0.07] p-3">
                  <div class="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span class="text-cyan-300">{{ rel.kind }}</span>
                    <span
                      class="rounded border px-1.5 py-0.5 text-[10px]"
                      :class="rel.status === 'ACTIVE' ? 'border-emerald-400/40 text-emerald-300' : 'border-white/15 text-gray-500'"
                    >
                      {{ rel.status }}
                    </span>
                    <span class="ml-auto text-gray-700">{{ formatDateTime(rel.updated_at || rel.created_at) }}</span>
                  </div>
                  <p class="mt-1.5 font-mono text-[10px] text-gray-600">
                    {{ rel.left_id }} ↔ {{ rel.right_id }}
                  </p>
                  <p class="mt-1 text-[12px] text-gray-400">{{ rel.reason }}</p>

                  <div v-if="rel.kind === 'MERGED_INTO' && rel.status === 'ACTIVE' && rel.left_id === finding.id" class="mt-2">
                    <input
                      v-model="separateReason"
                      type="text"
                      class="field mb-2 text-xs"
                      placeholder="reason to separate"
                    />
                    <button
                      class="btn-ghost text-[10px]"
                      :disabled="busy || separateReason.length < 3"
                      @click="separate(rel.id)"
                    >
                      Separate this merge
                    </button>
                  </div>
                  <p v-if="rel.kind === 'MERGED_INTO' && rel.status === 'ACTIVE' && rel.left_id !== finding.id" class="mt-1.5 text-[10px] text-gray-700">
                    Canonical side — open the duplicate to separate.
                  </p>
                </li>
              </ul>
              <p v-else class="text-[13px] text-gray-600">No relationships recorded.</p>
            </div>
          </section>

          <!-- ══════════════ Notes ══════════════ -->
          <section v-else-if="tab === 'notes'" class="grid gap-6 lg:grid-cols-2">
            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Workspace notes</h2>

              <AsyncState
                :loading="notesLoading"
                :error="notesError"
                :empty="!notesLoading && notes.length === 0"
                empty-text="No notes yet."
                empty-hint="Notes are visible to reviewer roles on this program only."
                @retry="loadNotes"
              >
                <ul class="space-y-3">
                  <li v-for="note in notes" :key="note.id" class="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
                    <p class="whitespace-pre-wrap text-[13px] text-gray-300">{{ note.note }}</p>
                    <p class="mt-1.5 font-mono text-[10px] text-gray-700">
                      {{ note.actor_name || note.actor }} · {{ formatDateTime(note.created_at) }}
                    </p>
                  </li>
                </ul>
              </AsyncState>
            </div>

            <div class="panel p-5">
              <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">Add note</h2>
              <textarea
                v-model="noteForm.note"
                rows="6"
                class="field mb-3 resize-y"
                placeholder="Analyst context, next steps, questions…"
              ></textarea>
              <button
                class="btn-primary w-full text-xs"
                :disabled="busy || noteForm.note.trim().length < 1"
                @click="submitNote"
              >
                Save note
              </button>
            </div>
          </section>
        </template>
      </AsyncState>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { api, ApiError } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { formatDateTime } from '../../utils/format'
import PageHeader from '../ui/PageHeader.vue'
import AsyncState from '../ui/AsyncState.vue'

const props = defineProps({
  id: { type: String, required: true },
})

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'evidence', label: 'Evidence' },
  { id: 'history', label: 'History' },
  { id: 'reports', label: 'Reports' },
  { id: 'duplicates', label: 'Duplicates' },
  { id: 'notes', label: 'Notes' },
]

// Mirror of the server lifecycle table (display only — the server enforces).
const TRANSITIONS = {
  NEW: ['NEEDS_TRIAGE', 'ARCHIVED'],
  NEEDS_TRIAGE: ['UNDER_REVIEW', 'FALSE_POSITIVE', 'DUPLICATE', 'ARCHIVED'],
  UNDER_REVIEW: ['AWAITING_EVIDENCE', 'REQUIRES_MANUAL_VALIDATION', 'VALIDATED', 'FALSE_POSITIVE', 'DUPLICATE', 'INFORMATIVE'],
  AWAITING_EVIDENCE: ['UNDER_REVIEW', 'ARCHIVED'],
  REQUIRES_MANUAL_VALIDATION: ['UNDER_REVIEW', 'VALIDATED', 'FALSE_POSITIVE'],
  VALIDATED: ['REPORT_READY', 'UNDER_REVIEW', 'FALSE_POSITIVE'],
  REPORT_READY: ['SUBMITTED', 'UNDER_REVIEW'],
  SUBMITTED: ['ACCEPTED', 'DUPLICATE', 'INFORMATIVE', 'REJECTED'],
  ACCEPTED: ['RESOLVED'],
  RESOLVED: ['REOPENED', 'ARCHIVED'],
  REOPENED: ['UNDER_REVIEW', 'RESOLVED'],
  DUPLICATE: ['UNDER_REVIEW', 'ARCHIVED'],
  INFORMATIVE: ['UNDER_REVIEW', 'ARCHIVED'],
  REJECTED: ['UNDER_REVIEW', 'ARCHIVED'],
  FALSE_POSITIVE: ['UNDER_REVIEW', 'ARCHIVED'],
  ARCHIVED: ['REOPENED'],
}

const VALIDATION_STATUSES = [
  'UNREVIEWED', 'EVIDENCE_RECEIVED', 'PRELIMINARY_VALIDATION',
  'REQUIRES_MANUAL_VALIDATION', 'STRONG_EVIDENCE',
  'CONFIRMED_BY_RESEARCHER', 'FALSE_POSITIVE', 'INCONCLUSIVE',
]

const tab = ref('overview')
const busy = ref(false)
const actionError = ref(null)

const { data, loading, error, load: loadAll } = useApi(() => api.finding(props.id))
const finding = computed(() => data.value?.data ?? null)

const nextStatuses = computed(() => TRANSITIONS[finding.value?.status] ?? [])

// ---- evidence -------------------------------------------------------------
const evidence = ref([])
const evidenceLoading = ref(false)
const evidenceError = ref(null)
const evidenceForm = reactive({
  type: 'status_code',
  statusCode: 200,
  headerNames: '',
  text: '',
  tool: '',
  eventName: '',
  summary: '',
})

async function loadEvidence() {
  evidenceLoading.value = true
  evidenceError.value = null
  try {
    const result = await api.findingEvidence(props.id)
    evidence.value = result.data ?? []
  } catch (exception) {
    evidenceError.value = exception instanceof ApiError ? exception.message : 'Failed to load evidence'
  } finally {
    evidenceLoading.value = false
  }
}

// ---- history / validation -------------------------------------------------
const history = ref([])
const validationHistory = ref([])
const validationForm = reactive({
  validation_status: 'PRELIMINARY_VALIDATION',
  confidence: null,
  explanation: '',
})

async function loadHistory() {
  try {
    const result = await api.findingHistory(props.id)
    history.value = result.data ?? []
  } catch {
    history.value = []
  }
  try {
    const result = await api.findingValidationHistory(props.id)
    validationHistory.value = result.data ?? []
  } catch {
    validationHistory.value = []
  }
}

// ---- reports --------------------------------------------------------------
const reports = ref([])
const reportId = ref(null)
const reportVersion = ref(null)
const reportForm = reactive({
  title: '',
  summary: '',
  description: '',
  reproduction_steps: '',
  expected_behavior: '',
  actual_behavior: '',
  impact: '',
  remediation: '',
  references: '',
  reproduction_verified: false,
})

const REQUIRED_REPORT_FIELDS = [
  'title', 'summary', 'description', 'reproduction_steps',
  'expected_behavior', 'actual_behavior', 'impact',
]

const reportMissing = computed(() => {
  const missing = REQUIRED_REPORT_FIELDS.filter(
    (field) => !String(reportForm[field] || '').trim()
  )
  if (!reportForm.reproduction_verified) missing.push('reproduction_verified')
  return missing
})

async function loadReports() {
  try {
    const result = await api.findingReports(props.id)
    reports.value = result.data ?? []
    const latest = reports.value[0] || null
    if (latest) applyReport(latest)
  } catch {
    reports.value = []
  }
}

function applyReport(report) {
  reportId.value = report.id
  reportVersion.value = report.version
  for (const field of REQUIRED_REPORT_FIELDS.concat(['remediation', 'references'])) {
    reportForm[field] = report.fields?.[field] ?? ''
  }
  reportForm.reproduction_verified = Boolean(report.reproduction_verified)
}

function loadReportVersion(report) {
  applyReport(report)
}

// ---- duplicates -----------------------------------------------------------
const duplicates = ref([])
const duplicatesLoading = ref(false)
const duplicatesError = ref(null)
const mergeReason = ref('')
const separateReason = ref('')

// Relationships arrive with the finding detail payload.
const relationships = computed(() => finding.value?.relationships ?? [])

async function loadDuplicates() {
  duplicatesLoading.value = true
  duplicatesError.value = null
  try {
    const result = await api.findingDuplicates(props.id)
    duplicates.value = result.data ?? []
  } catch (exception) {
    duplicatesError.value = exception instanceof ApiError ? exception.message : 'Failed to load candidates'
  } finally {
    duplicatesLoading.value = false
  }
}

// ---- notes ----------------------------------------------------------------
const notes = ref([])
const notesLoading = ref(false)
const notesError = ref(null)
const noteForm = reactive({ note: '' })

async function loadNotes() {
  notesLoading.value = true
  notesError.value = null
  try {
    const result = await api.findingNotes(props.id)
    notes.value = result.data ?? []
  } catch (exception) {
    notesError.value = exception instanceof ApiError ? exception.message : 'Failed to load notes'
  } finally {
    notesLoading.value = false
  }
}

// ---- actions --------------------------------------------------------------
async function run(action) {
  busy.value = true
  actionError.value = null
  try {
    await action()
    return true
  } catch (exception) {
    if (exception instanceof ApiError) {
      actionError.value =
        exception.status === 409
          ? `${exception.message} — use Refresh to reload the latest state.`
          : exception.message
    } else {
      actionError.value = exception?.message || 'Operation failed.'
    }
    return false
  } finally {
    busy.value = false
  }
}

async function submitTransition() {
  const ok = await run(() =>
    api.transitionFinding(props.id, {
      to_status: transitionForm.to,
      reason: transitionForm.reason,
    })
  )
  if (ok) {
    transitionForm.to = ''
    transitionForm.reason = ''
    await loadAll()
    await loadHistory()
  }
}

const transitionForm = reactive({ to: '', reason: '' })

async function submitEvidence() {
  let content
  switch (evidenceForm.type) {
    case 'status_code':
      content = { status_code: Number(evidenceForm.statusCode) }
      break
    case 'header_names':
      content = {
        header_names: evidenceForm.headerNames
          .split(',')
          .map((name) => name.trim())
          .filter(Boolean),
      }
      break
    case 'researcher_note':
    case 'steps':
      content = { text: evidenceForm.text }
      break
    case 'scanner_output':
      content = { tool: evidenceForm.tool || 'manual' }
      break
    case 'event':
      content = { name: evidenceForm.eventName }
      break
    default:
      content = {}
  }

  const ok = await run(() =>
    api.addFindingEvidence(props.id, {
      type: evidenceForm.type,
      content,
      summary: evidenceForm.summary || undefined,
    })
  )
  if (ok) {
    evidenceForm.text = ''
    evidenceForm.summary = ''
    evidenceForm.headerNames = ''
    await loadEvidence()
    await loadAll()
  }
}

async function archiveEvidence(evidenceId) {
  const ok = await run(() => api.archiveFindingEvidence(props.id, evidenceId))
  if (ok) await loadEvidence()
}

async function submitValidation() {
  const payload = {
    validation_status: validationForm.validation_status,
    method: 'RESEARCHER_REVIEW',
    explanation: validationForm.explanation,
  }
  if (validationForm.confidence !== null && validationForm.confidence !== undefined && validationForm.confidence !== '') {
    payload.confidence = Number(validationForm.confidence)
  }
  const ok = await run(() => api.validateFinding(props.id, payload))
  if (ok) {
    validationForm.explanation = ''
    validationForm.confidence = null
    await loadAll()
    await loadHistory()
  }
}

async function saveReport() {
  const fields = {}
  for (const field of REQUIRED_REPORT_FIELDS.concat(['remediation', 'references'])) {
    fields[field] = reportForm[field]
  }

  if (!reportId.value) {
    const ok = await run(() =>
      api.createFindingReport(props.id, {
        fields,
        reproduction_verified: reportForm.reproduction_verified,
      })
    )
    if (ok) {
      await loadReports()
      await loadAll()
    }
    return
  }

  const ok = await run(() =>
    api.updateFindingReport(reportId.value, {
      version: reportVersion.value,
      fields,
      reproduction_verified: reportForm.reproduction_verified,
    })
  )
  if (ok) {
    await loadReports()
  }
}

async function exportReport(format) {
  await run(async () => {
    const { blob, filename } = await api.exportFindingReport(reportId.value, format)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  })
}

async function mergeWith(targetId) {
  const ok = await run(() =>
    api.mergeFinding(props.id, { target_id: targetId, reason: mergeReason.value })
  )
  if (ok) {
    mergeReason.value = ''
    await loadAll()
    await loadDuplicates()
  }
}

async function markRelated(targetId) {
  const ok = await run(() =>
    api.markFindingsRelated(props.id, { target_id: targetId, reason: mergeReason.value })
  )
  if (ok) {
    mergeReason.value = ''
    await loadAll()
    await loadDuplicates()
  }
}

async function separate(relationshipId) {
  const ok = await run(() =>
    api.separateFinding(props.id, { relationship_id: relationshipId, reason: separateReason.value })
  )
  if (ok) {
    separateReason.value = ''
    await loadAll()
    await loadDuplicates()
  }
}

async function submitNote() {
  const ok = await run(() => api.addFindingNote(props.id, { note: noteForm.note }))
  if (ok) {
    noteForm.note = ''
    await loadNotes()
  }
}

// ---- lifecycle ------------------------------------------------------------
watch(
  () => props.id,
  () => loadAll()
)

watch(tab, (value) => {
  if (value === 'evidence') loadEvidence()
  if (value === 'history') loadHistory()
  if (value === 'reports') loadReports()
  if (value === 'duplicates') loadDuplicates()
  if (value === 'notes') loadNotes()
})

// Status history feeds the lifecycle tab badge; cheap and read-only.
loadHistory().catch(() => {})

function statusClass(status) {
  if (['VALIDATED', 'REPORT_READY', 'SUBMITTED', 'ACCEPTED', 'RESOLVED'].includes(status)) {
    return 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300'
  }
  if (['FALSE_POSITIVE', 'DUPLICATE', 'REJECTED', 'ARCHIVED'].includes(status)) {
    return 'border-white/15 bg-white/[0.04] text-gray-500'
  }
  if (['NEW', 'NEEDS_TRIAGE'].includes(status)) {
    return 'border-cyan-400/40 bg-cyan-500/10 text-cyan-300'
  }
  return 'border-yellow-400/40 bg-yellow-500/10 text-yellow-200'
}

function severityClass(severity) {
  switch (severity) {
    case 'CRITICAL':
      return 'border-red-500/50 bg-red-500/15 text-red-300'
    case 'HIGH':
      return 'border-orange-400/40 bg-orange-500/10 text-orange-300'
    case 'MEDIUM':
      return 'border-yellow-400/40 bg-yellow-500/10 text-yellow-200'
    case 'LOW':
      return 'border-blue-400/40 bg-blue-500/10 text-blue-300'
    default:
      return 'border-white/10 bg-white/[0.03] text-gray-600'
  }
}

function scopeClass(status) {
  if (status === 'IN_SCOPE') return 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300'
  if (status === 'OUT_OF_SCOPE') return 'border-red-400/40 bg-red-500/10 text-red-300'
  if (status === 'CONFLICT') return 'border-yellow-400/40 bg-yellow-500/10 text-yellow-200'
  return 'border-white/15 bg-white/[0.04] text-gray-500'
}
</script>
