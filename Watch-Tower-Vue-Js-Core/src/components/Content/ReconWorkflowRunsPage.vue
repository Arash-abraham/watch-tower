<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART RECONNAISSANCE"
      title="Workflow Runs"
      subtitle="Live view of queued, running and finished executions. Cancellation is honored between steps; the kill switch stops everything."
    >
      <template #actions>
        <RouterLink to="/recon/workflows" class="btn-ghost text-xs">Catalog</RouterLink>
        <RouterLink to="/recon" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-3">
      <select v-model="statusFilter" class="field max-w-[220px]" @change="applyFilters">
        <option value="">All statuses</option>
        <option v-for="status in STATUSES" :key="status" :value="status">{{ status }}</option>
      </select>
      <select v-model="triggerFilter" class="field max-w-[180px]" @change="applyFilters">
        <option value="">All triggers</option>
        <option value="MANUAL">MANUAL</option>
        <option value="SCHEDULED">SCHEDULED</option>
        <option value="EVENT">EVENT</option>
      </select>
      <button class="btn-ghost text-xs" @click="load">Refresh</button>
    </div>

    <p v-if="actionMessage" class="mb-3 text-xs text-emerald-400">{{ actionMessage }}</p>
    <p v-if="actionError" class="mb-3 text-xs text-red-400">{{ actionError }}</p>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No runs yet."
      empty-hint="Execute an enabled workflow from the catalog."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Workflow</th>
              <th class="px-4 py-3">Status</th>
              <th class="px-4 py-3">Progress</th>
              <th class="px-4 py-3">Targets</th>
              <th class="px-4 py-3">Trigger</th>
              <th class="px-4 py-3">Created</th>
              <th class="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="run in rows" :key="run.id" class="row-hover">
              <td class="max-w-[240px] truncate px-4 py-3 text-gray-200">
                <RouterLink :to="`/recon/runs/${run.id}`" class="hover:text-cyan-300">{{ run.workflow_name || run.workflow_key }}</RouterLink>
              </td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', RUN_STATUS_CLASSES[run.status] || '']">{{ run.status }}</span>
              </td>
              <td class="px-4 py-3">
                <div class="flex w-36 items-center gap-2">
                  <div class="h-1.5 grow rounded-full bg-white/5">
                    <div class="h-1.5 rounded-full bg-cyan-400/70" :style="{ width: `${Math.round((run.progress || 0) * 100)}%` }" />
                  </div>
                  <span class="font-mono text-[10px] text-gray-500">{{ Math.round((run.progress || 0) * 100) }}%</span>
                </div>
              </td>
              <td class="px-4 py-3 font-mono text-xs text-gray-400">{{ run.succeeded_targets }}/{{ run.target_count }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-500">{{ run.trigger }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(run.created_at) }}</td>
              <td class="px-4 py-3">
                <div class="flex justify-end gap-2">
                  <button v-if="run.status === 'RUNNING'" class="rounded-lg border border-amber-400/30 px-2 py-1 text-[11px] text-amber-300 hover:bg-amber-400/10" @click="pause(run)">Pause</button>
                  <button v-if="run.status === 'PAUSED'" class="rounded-lg border border-cyan-400/30 px-2 py-1 text-[11px] text-cyan-300 hover:bg-cyan-400/10" @click="resume(run)">Resume</button>
                  <button v-if="!isTerminal(run)" class="rounded-lg border border-red-400/30 px-2 py-1 text-[11px] text-red-300 hover:bg-red-500/10" @click="cancel(run)">Cancel</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { RUN_STATUS_CLASSES, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const STATUSES = ['PENDING', 'QUEUED', 'RUNNING', 'PAUSED', 'COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED']
const TERMINAL = ['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED']

const statusFilter = ref('')
const triggerFilter = ref('')
const page = ref(1)
const actionMessage = ref('')
const actionError = ref('')

const { data, error, loading, load } = useApi(
  () => api.workflowRuns({
    page: page.value,
    per_page: 20,
    status: statusFilter.value || undefined,
    trigger: triggerFilter.value || undefined,
  }),
  { refreshInterval: 15000 },
)

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)

const isTerminal = (run) => TERMINAL.includes(run.status)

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

async function cancel(run) {
  clearMessages()
  try {
    await api.cancelWorkflowRun(run.id)
    actionMessage.value = 'Cancellation requested — the engine stops at the next step boundary.'
    load()
  } catch (exception) {
    actionError.value = exception?.message || 'Could not cancel the run'
  }
}

async function pause(run) {
  clearMessages()
  try {
    await api.pauseWorkflowRun(run.id)
    actionMessage.value = 'Pause requested — the run pauses at the next step boundary.'
    load()
  } catch (exception) {
    actionError.value = exception?.message || 'Could not pause the run'
  }
}

async function resume(run) {
  clearMessages()
  try {
    await api.resumeWorkflowRun(run.id)
    actionMessage.value = 'Run re-queued. Completed steps are not re-executed.'
    load()
  } catch (exception) {
    actionError.value = exception?.message || 'Could not resume the run'
  }
}
</script>
