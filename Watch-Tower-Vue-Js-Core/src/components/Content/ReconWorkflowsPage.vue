<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART RECONNAISSANCE"
      title="Workflow Catalog"
      subtitle="Built-in and custom reconnaissance workflows. Built-ins cannot be edited — duplicate them. Execution is always authorized per target by the scope gate."
    >
      <template #actions>
        <RouterLink to="/recon/schedules" class="btn-ghost text-xs">Schedules</RouterLink>
        <RouterLink to="/recon/runs" class="btn-ghost text-xs">Runs</RouterLink>
      </template>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-3">
      <select v-model="triggerFilter" class="field max-w-[190px]" @change="applyFilters">
        <option value="">All triggers</option>
        <option value="MANUAL">MANUAL</option>
        <option value="SCHEDULED">SCHEDULED</option>
        <option value="EVENT">EVENT</option>
      </select>
      <select v-model="enabledFilter" class="field max-w-[170px]" @change="applyFilters">
        <option value="">Enabled + disabled</option>
        <option value="1">Enabled only</option>
        <option value="0">Disabled only</option>
      </select>
      <select v-model="builtinFilter" class="field max-w-[170px]" @change="applyFilters">
        <option value="">Built-in + custom</option>
        <option value="1">Built-in</option>
        <option value="0">Custom</option>
      </select>
      <button class="btn-ghost text-xs" @click="load">Refresh</button>
    </div>

    <p v-if="actionMessage" class="mb-3 text-xs text-emerald-400">{{ actionMessage }}</p>
    <p v-if="actionError" class="mb-3 text-xs text-red-400">{{ actionError }}</p>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No workflows match this filter."
      @retry="load"
    >
      <div class="grid gap-4 lg:grid-cols-2">
        <article v-for="workflow in rows" :key="workflow.id" class="panel flex flex-col p-5">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h2 class="truncate text-base font-semibold text-gray-100">{{ workflow.name }}</h2>
                <span v-if="workflow.builtin_key" class="rounded-full border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-gray-500">built-in</span>
              </div>
              <p class="mt-0.5 font-mono text-[11px] text-gray-500">{{ workflow.key }} · v{{ workflow.version }} · {{ workflow.trigger }}</p>
            </div>
            <span :class="['shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider', workflow.enabled ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300' : 'border-white/15 bg-white/5 text-gray-500']">
              {{ workflow.enabled ? 'enabled' : 'disabled' }}
            </span>
          </div>
          <p class="mt-2 line-clamp-2 text-sm text-gray-400">{{ workflow.description }}</p>
          <p class="mt-2 font-mono text-[10px] text-gray-600">
            {{ (workflow.steps || []).length }} step(s): {{ (workflow.steps || []).map(s => s.type).join(' → ') }}
          </p>
          <div class="mt-auto flex flex-wrap items-center gap-2 pt-4">
            <button class="rounded-lg border border-cyan-400/30 px-2.5 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-400/10" :disabled="!workflow.enabled" @click="openExecute(workflow)">Execute</button>
            <button class="rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-gray-400 transition-colors hover:text-white" @click="toggleEnabled(workflow)">{{ workflow.enabled ? 'Disable' : 'Enable' }}</button>
            <button class="rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-gray-400 transition-colors hover:text-white" @click="duplicate(workflow)">Duplicate</button>
            <button class="rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-gray-400 transition-colors hover:text-white" @click="validate(workflow)">Validate</button>
            <span v-if="validationResults[workflow.id]" class="font-mono text-[10px]" :class="validationResults[workflow.id].valid ? 'text-emerald-400' : 'text-amber-400'">
              {{ validationResults[workflow.id].valid ? '✓ valid' : `${validationResults[workflow.id].problems.length} problem(s)` }}
            </span>
          </div>
          <p v-if="validationResults[workflow.id] && !validationResults[workflow.id].valid" class="mt-2 font-mono text-[10px] leading-snug text-amber-400/90">
            {{ validationResults[workflow.id].problems.join(' · ') }}
          </p>
        </article>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>

    <!-- Execute modal -->
    <div v-if="executing" class="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" @click.self="executing = null">
      <div class="w-full max-w-md rounded-2xl border border-white/10 bg-[#10151d] p-6 shadow-2xl">
        <h3 class="text-lg font-semibold text-gray-100">Execute “{{ executing.name }}”</h3>
        <p class="mt-1 text-xs text-gray-500">The run is queued with trigger MANUAL and executed by the Python engine. Only IN_SCOPE targets of the program are used.</p>
        <label class="mt-4 block font-mono text-[10px] uppercase tracking-wider text-gray-500">Program ID</label>
        <input v-model="executeForm.program_id" class="field mt-1 w-full" placeholder="e.g. 665f1c…" autocomplete="off" />
        <div v-if="preview" class="mt-3 rounded-lg border border-white/[0.06] bg-white/[0.03] p-3 font-mono text-[11px] text-gray-400">
          <p>selection: {{ preview.selection }} · cap: {{ preview.cap }}</p>
          <p>{{ preview.count }} target(s) would be used{{ preview.truncated_preview ? ' (preview truncated)' : '' }}</p>
          <p v-for="t in preview.targets.slice(0, 5)" :key="t.target" class="truncate text-gray-500">→ {{ t.target }}</p>
        </div>
        <p v-if="executeError" class="mt-3 text-xs text-red-400">{{ executeError }}</p>
        <p v-if="executeInfo" class="mt-3 text-xs text-emerald-400">{{ executeInfo }}</p>
        <div class="mt-5 flex justify-end gap-2">
          <button class="btn-ghost text-xs" @click="previewTargets">Preview targets</button>
          <button class="btn-ghost text-xs" @click="executing = null">Close</button>
          <button class="btn-primary text-xs" :disabled="!executeForm.program_id || submitting" @click="execute">
            {{ submitting ? 'Queuing…' : 'Queue run' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const router = useRouter()
const triggerFilter = ref('')
const enabledFilter = ref('')
const builtinFilter = ref('')
const page = ref(1)
const actionMessage = ref('')
const actionError = ref('')
const validationResults = reactive({})

const { data, error, loading, load } = useApi(() =>
  api.workflows({
    page: page.value,
    per_page: 20,
    trigger: triggerFilter.value || undefined,
    enabled: enabledFilter.value === '' ? undefined : enabledFilter.value,
    builtin: builtinFilter.value === '' ? undefined : builtinFilter.value,
  }),
)

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)

const executing = ref(null)
const executeForm = reactive({ program_id: '' })
const executeError = ref('')
const executeInfo = ref('')
const preview = ref(null)
const submitting = ref(false)

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

function clearMessages() {
  actionMessage.value = ''
  actionError.value = ''
}

async function toggleEnabled(workflow) {
  clearMessages()
  try {
    if (workflow.enabled) {
      await api.disableWorkflow(workflow.id)
      actionMessage.value = `“${workflow.name}” disabled.`
    } else {
      await api.enableWorkflow(workflow.id)
      actionMessage.value = `“${workflow.name}” enabled. Runs can now be queued.`
    }
    load()
  } catch (exception) {
    actionError.value = exception?.message || 'Could not toggle workflow'
  }
}

async function duplicate(workflow) {
  clearMessages()
  try {
    const copy = await api.duplicateWorkflow(workflow.id)
    actionMessage.value = `Duplicated as “${copy.data?.name ?? workflow.key + '-copy'}” (disabled until reviewed).`
    load()
  } catch (exception) {
    actionError.value = exception?.message || 'Could not duplicate workflow'
  }
}

async function validate(workflow) {
  clearMessages()
  try {
    const response = await api.validateWorkflow(workflow.id)
    validationResults[workflow.id] = response.data ?? response
  } catch (exception) {
    actionError.value = exception?.message || 'Validation request failed'
  }
}

function openExecute(workflow) {
  executing.value = workflow
  executeForm.program_id = ''
  executeError.value = ''
  executeInfo.value = ''
  preview.value = null
}

async function previewTargets() {
  executeError.value = ''
  preview.value = null
  if (!executing.value) return
  try {
    const response = await api.previewWorkflow(executing.value.id, {
      program_id: executeForm.program_id || undefined,
    })
    preview.value = response.data ?? response
  } catch (exception) {
    executeError.value = exception?.message || 'Preview failed'
  }
}

async function execute() {
  if (!executing.value || !executeForm.program_id) return
  submitting.value = true
  executeError.value = ''
  executeInfo.value = ''
  try {
    const response = await api.executeWorkflow(executing.value.id, {
      program_id: executeForm.program_id.trim(),
    })
    const result = response.data ?? response
    if (result.deduplicated) {
      executeInfo.value = 'An active run already exists for this workflow + program — not queueing a duplicate.'
    } else {
      executeInfo.value = 'Run queued.'
      setTimeout(() => {
        executing.value = null
        router.push(`/recon/runs/${result.run_id}`)
      }, 600)
    }
    load()
  } catch (exception) {
    executeError.value = exception?.message || 'Could not queue the run'
  } finally {
    submitting.value = false
  }
}
</script>
