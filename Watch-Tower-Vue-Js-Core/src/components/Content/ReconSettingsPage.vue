<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART RECONNAISSANCE"
      title="Policy & Emergency Controls"
      subtitle="The execution policy bounds what recon may do. You can narrow limits here; the engine also clamps them itself. The kill switch stops everything immediately."
    />

    <AsyncState :loading="policyLoading" :error="policyError" @retry="reloadPolicy">
      <div v-if="policy" class="grid gap-6 lg:grid-cols-3">
        <!-- Kill switch -->
        <section class="panel p-6">
          <h2 class="mb-1 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Global kill switch</h2>
          <div class="mt-4 flex items-center gap-3">
            <span :class="['h-3 w-3 rounded-full', killSwitch.kill_switch ? 'bg-red-500 animate-pulse' : 'bg-emerald-400']" />
            <p class="text-sm font-semibold" :class="killSwitch.kill_switch ? 'text-red-300' : 'text-emerald-300'">
              {{ killSwitch.kill_switch ? 'ENGAGED — all recon halted' : 'Disengaged — recon allowed' }}
            </p>
          </div>
          <dl v-if="killSwitch.kill_switch" class="mt-3 space-y-1 text-xs text-gray-500">
            <div class="flex justify-between gap-2"><dt>engaged by</dt><dd class="font-mono">{{ killSwitch.engaged_by || '—' }}</dd></div>
            <div class="flex justify-between gap-2"><dt>reason</dt><dd class="truncate">{{ killSwitch.reason || '—' }}</dd></div>
            <div class="flex justify-between gap-2"><dt>at</dt><dd>{{ formatDateTime(killSwitch.engaged_at) }}</dd></div>
          </dl>
          <input v-if="!killSwitch.kill_switch" v-model="killReason" class="field mt-4 w-full" placeholder="Reason (required for the audit trail)…" autocomplete="off" />
          <div class="mt-4">
            <button v-if="!killSwitch.kill_switch" class="w-full rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-2 text-sm font-semibold text-red-300 transition-colors hover:bg-red-500/20" :disabled="!killReason.trim() || busy" @click="engage">Engage kill switch</button>
            <button v-else class="w-full rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-4 py-2 text-sm font-semibold text-emerald-300 transition-colors hover:bg-emerald-400/20" :disabled="busy" @click="disengage">Disengage kill switch</button>
          </div>
          <p v-if="killMessage" class="mt-3 text-xs" :class="killMessageOk ? 'text-emerald-400' : 'text-red-400'">{{ killMessage }}</p>
          <p class="mt-4 text-[11px] leading-snug text-gray-600">Engaging cancels queued and running runs immediately and signals tracked tool processes (SIGTERM, best effort).</p>
        </section>

        <!-- Nuclei gate -->
        <section class="panel p-6">
          <h2 class="mb-1 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Template-based checks (nuclei)</h2>
          <p class="mt-3 text-sm text-gray-400">Nuclei is <span :class="policy.nuclei_enabled ? 'text-amber-300' : 'text-emerald-300'">{{ policy.nuclei_enabled ? 'ENABLED' : 'disabled (default)' }}</span>.</p>
          <p class="mt-2 text-[11px] leading-snug text-gray-600">Only reviewed, allowlisted templates may run — never intrusive, destructive, DoS, brute-force or state-changing templates. Enabling requires allowlisting template IDs below.</p>
          <label class="mt-4 flex cursor-pointer items-center justify-between rounded-lg border px-4 py-3 transition-colors" :class="policy.nuclei_enabled ? 'border-amber-400/30 bg-amber-400/5' : 'border-white/10'">
            <span class="text-sm text-gray-300">Allow reviewed template checks</span>
            <input type="checkbox" class="h-5 w-5 accent-amber-400" :checked="policy.nuclei_enabled" @change="toggleNuclei" />
          </label>
          <fieldset class="mt-4">
            <legend class="font-mono text-[10px] uppercase tracking-wider text-gray-500">Allowlisted template IDs</legend>
            <label v-for="(meta, templateId) in approvedTemplates" :key="templateId" class="mt-2 flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-white/[0.06] px-3 py-2 text-xs text-gray-400 hover:text-gray-200">
              <span class="font-mono">{{ templateId }} <span class="text-gray-600">· {{ meta.category }} · {{ meta.severity }}</span></span>
              <input type="checkbox" class="accent-amber-400" :value="templateId" v-model="permittedTemplateIds" />
            </label>
          </fieldset>
        </section>

        <!-- Numeric limits -->
        <section class="panel p-6">
          <h2 class="mb-1 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Execution limits</h2>
          <p class="mt-1 text-[11px] text-gray-600">Effective values from the stored policy merged over the hard-coded defaults.</p>
          <div class="mt-4 grid grid-cols-2 gap-3">
            <label v-for="field in LIMIT_FIELDS" :key="field.key" class="block">
              <span class="font-mono text-[9px] uppercase tracking-wider text-gray-500">{{ field.label }}</span>
              <input v-model.number="limitDraft[field.key]" type="number" :step="field.step" min="1" class="field mt-1 w-full" />
            </label>
          </div>
          <button class="btn-primary mt-4 w-full text-xs" :disabled="busy" @click="saveLimits">Save limits & template allowlist</button>
          <div v-if="(policyWarnings || []).length" class="mt-4 space-y-1.5">
            <p v-for="warning in policyWarnings" :key="warning" class="rounded-lg border border-amber-400/20 bg-amber-400/5 px-3 py-2 text-[11px] leading-snug text-amber-300/90">⚠ {{ warning }}</p>
          </div>
          <p v-if="policyMessage" class="mt-3 text-xs" :class="policyMessageOk ? 'text-emerald-400' : 'text-red-400'">{{ policyMessage }}</p>
        </section>
      </div>
    </AsyncState>

    <!-- Audit trail -->
    <section class="panel mt-8 p-6">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent audit trail</h2>
        <div class="flex items-center gap-2">
          <input v-model="auditFilter" class="field w-44" placeholder="filter action…" @keyup.enter="loadAudit" />
          <button class="btn-ghost text-xs" @click="loadAudit">Filter</button>
        </div>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full min-w-[760px] text-left text-xs">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-3 py-2">When</th>
              <th class="px-3 py-2">Action</th>
              <th class="px-3 py-2">Actor</th>
              <th class="px-3 py-2">Decision</th>
              <th class="px-3 py-2">Target</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="entry in auditRows" :key="entry.id">
              <td class="whitespace-nowrap px-3 py-2 text-gray-500">{{ formatDateTime(entry.timestamp) }}</td>
              <td class="px-3 py-2 font-mono text-[11px] text-gray-300">{{ entry.action }}</td>
              <td class="px-3 py-2 text-gray-400">{{ entry.actor }}</td>
              <td class="px-3 py-2 text-gray-400">{{ entry.decision || '—' }}</td>
              <td class="max-w-[240px] truncate px-3 py-2 font-mono text-[11px] text-gray-500">{{ entry.target || '—' }}</td>
            </tr>
            <tr v-if="!auditRows.length">
              <td colspan="5" class="px-3 py-6 text-center text-gray-500">No audit entries recorded yet.</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { formatDateTime } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const LIMIT_FIELDS = [
  { key: 'max_requests_per_second', label: 'Req / second', step: 0.5 },
  { key: 'max_concurrency', label: 'Max concurrency', step: 1 },
  { key: 'max_targets_per_execution', label: 'Max targets / run', step: 10 },
  { key: 'max_workflow_duration_seconds', label: 'Max run duration (s)', step: 60 },
  { key: 'max_response_bytes', label: 'Max response bytes', step: 100000 },
  { key: 'connect_timeout_seconds', label: 'Connect timeout (s)', step: 1 },
  { key: 'read_timeout_seconds', label: 'Read timeout (s)', step: 1 },
  { key: 'redirect_limit', label: 'Redirect limit', step: 1 },
  { key: 'max_retries', label: 'Max retries', step: 1 },
  { key: 'max_runs_per_program_per_hour', label: 'Runs / program / hour', step: 1 },
]

const policy = ref(null)
const policyLoading = ref(true)
const policyError = ref(null)
const policyWarnings = ref([])
const approvedTemplates = ref({})
const permittedTemplateIds = ref([])
const limitDraft = reactive({})
const busy = ref(false)
const policyMessage = ref('')
const policyMessageOk = ref(true)

const killSwitch = ref({ kill_switch: false })
const killReason = ref('')
const killMessage = ref('')
const killMessageOk = ref(true)

const auditRows = ref([])
const auditFilter = ref('')

async function reloadPolicy() {
  policyError.value = null
  try {
    const response = await api.reconPolicy()
    const payload = response.data ?? response
    policy.value = payload.policy
    policyWarnings.value = payload.warnings || []
    approvedTemplates.value = payload.nuclei_approved_templates || {}
    permittedTemplateIds.value = [...(payload.policy?.permitted_template_ids || [])]
    for (const field of LIMIT_FIELDS) {
      limitDraft[field.key] = payload.policy?.[field.key]
    }
  } catch (exception) {
    policyError.value = exception?.message || 'Could not load the policy'
  } finally {
    policyLoading.value = false
  }
}

async function reloadKillSwitch() {
  try {
    const response = await api.reconKillSwitch()
    killSwitch.value = response.data ?? response
  } catch {
    killSwitch.value = { kill_switch: false }
  }
}

async function loadAudit() {
  try {
    const response = await api.reconAuditLogs({
      per_page: 15,
      action: auditFilter.value.trim() || undefined,
    })
    auditRows.value = response.data ?? response ?? []
  } catch {
    auditRows.value = []
  }
}

async function patchPolicy(payload, successMessage) {
  busy.value = true
  policyMessage.value = ''
  try {
    const response = await api.updateReconPolicy(payload)
    const updated = response.data ?? response
    policy.value = updated.policy ?? policy.value
    policyWarnings.value = updated.warnings || policyWarnings.value
    policyMessage.value = successMessage
    policyMessageOk.value = true
    await reloadPolicy()
  } catch (exception) {
    policyMessage.value = exception?.message || 'Could not update the policy'
    policyMessageOk.value = false
  } finally {
    busy.value = false
  }
}

function toggleNuclei(event) {
  const enabled = event.target.checked
  if (enabled && !window.confirm('Enable template-based checks? Only reviewed allowlisted templates can run. Intrusive templates are never permitted.')) {
    event.target.checked = false
    return
  }
  patchPolicy({ nuclei_enabled: enabled }, enabled ? 'Nuclei enabled — only allowlisted templates may run.' : 'Nuclei disabled.')
}

function saveLimits() {
  const payload = {}
  for (const field of LIMIT_FIELDS) {
    const value = Number(limitDraft[field.key])
    if (Number.isFinite(value) && value > 0) payload[field.key] = value
  }
  payload.permitted_template_ids = permittedTemplateIds.value
  patchPolicy(payload, 'Limits saved.')
}

async function engage() {
  if (!killReason.value.trim()) return
  busy.value = true
  killMessage.value = ''
  try {
    const response = await api.engageKillSwitch({ reason: killReason.value.trim() })
    const engaged = response.data ?? response
    killMessage.value = `Kill switch engaged — ${engaged.runs_cancelled ?? 0} run(s) cancelled.`
    killMessageOk.value = true
    killReason.value = ''
  } catch (exception) {
    killMessage.value = exception?.message || 'Could not engage the kill switch'
    killMessageOk.value = false
  } finally {
    busy.value = false
    reloadKillSwitch()
    loadAudit()
  }
}

async function disengage() {
  busy.value = true
  killMessage.value = ''
  try {
    await api.disengageKillSwitch()
    killMessage.value = 'Kill switch disengaged — new runs are accepted again.'
    killMessageOk.value = true
  } catch (exception) {
    killMessage.value = exception?.message || 'Could not disengage the kill switch'
    killMessageOk.value = false
  } finally {
    busy.value = false
    reloadKillSwitch()
    loadAudit()
  }
}

onMounted(() => {
  reloadPolicy()
  reloadKillSwitch()
  loadAudit()
})
</script>
