<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Discovery Jobs"
      subtitle="Queue passive discovery jobs for authorized wildcard roots. The collector executes queued jobs and honours cancellation."
    />

    <!-- Create job -->
    <section class="panel mb-8 p-6">
      <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Start authorized discovery</h2>
      <div class="grid gap-3 lg:grid-cols-4">
        <select v-model="form.program_id" class="field" @change="form.target = ''">
          <option value="">Select program…</option>
          <option v-for="program in programs" :key="program.id" :value="program.id">
            {{ program.program_name || program.slug }} ({{ program.source }})
          </option>
        </select>
        <select v-model="form.target" class="field" :disabled="!wildcardRoots.length">
          <option value="">{{ wildcardRoots.length ? 'Select wildcard root…' : 'No wildcard in-scope roots' }}</option>
          <option v-for="root in wildcardRoots" :key="root" :value="root">{{ root }}</option>
        </select>
        <div class="flex flex-wrap items-center gap-2">
          <label v-for="provider in PROVIDERS" :key="provider" class="flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-gray-400 transition-colors has-[:checked]:border-cyan-400/40 has-[:checked]:text-cyan-300">
            <input v-model="form.providers" type="checkbox" :value="provider" class="accent-cyan-400" />
            {{ provider }}
          </label>
        </div>
        <button class="btn-primary text-xs" :disabled="!canSubmit || submitting" @click="createJob">
          {{ submitting ? 'Queuing…' : 'Queue job' }}
        </button>
      </div>
      <p v-if="submitError" class="mt-3 text-xs text-red-400">{{ submitError }}</p>
      <p v-if="submitInfo" class="mt-3 text-xs text-emerald-400">{{ submitInfo }}</p>
      <p class="mt-3 text-[11px] text-gray-600">
        Only explicit wildcard in-scope roots of the selected program are accepted. Queued jobs are executed by the
        collector: <code class="text-gray-500">python asset_intel.py discover -s SOURCE -p SLUG</code>
      </p>
    </section>

    <!-- Provider health -->
    <section v-if="sourceRows.length" class="panel mb-8 p-6">
      <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Provider health</h2>
      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        <div v-for="source in sourceRows" :key="source.id" class="flex items-center justify-between rounded-lg border border-white/[0.06] px-3 py-2 text-xs">
          <span class="font-mono text-gray-300">{{ source.provider }}</span>
          <span class="font-mono text-[11px]" :class="source.last_error ? 'text-amber-400' : 'text-emerald-400'">
            {{ source.success_count }} ok · {{ source.failure_count }} failed
          </span>
        </div>
      </div>
    </section>

    <!-- Jobs table -->
    <div class="mb-4 flex items-center gap-3">
      <select v-model="statusFilter" class="field max-w-[200px]" @change="applyFilters">
        <option value="">All statuses</option>
        <option v-for="status in STATUSES" :key="status" :value="status">{{ status }}</option>
      </select>
      <button class="btn-ghost text-xs" @click="load">Refresh</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No discovery jobs yet."
      empty-hint="Queue one above, or run asset_intel.py discover in the collector."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[860px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Target</th>
              <th class="px-4 py-3">Program</th>
              <th class="px-4 py-3">Providers</th>
              <th class="px-4 py-3">Status</th>
              <th class="px-4 py-3">Assets</th>
              <th class="px-4 py-3">Created</th>
              <th class="px-4 py-3">Finished</th>
              <th class="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="job in rows" :key="job.id" class="row-hover">
              <td class="max-w-[200px] truncate px-4 py-3 font-mono text-[12px] text-gray-200">{{ job.target }}</td>
              <td class="px-4 py-3 text-xs text-gray-400">{{ job.slug || job.program_id }}</td>
              <td class="max-w-[180px] truncate px-4 py-3 font-mono text-[11px] text-gray-500">{{ (job.providers || []).join(', ') }}</td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', JOB_STATUS_CLASSES[job.status] || '']">
                  {{ job.status }}
                </span>
              </td>
              <td class="px-4 py-3 font-mono text-[12px] text-gray-300">{{ formatNumber(job.discovered_count) }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(job.created_at) }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ job.finished_at ? timeAgo(job.finished_at) : '—' }}</td>
              <td class="px-4 py-3 text-right">
                <button
                  v-if="['QUEUED', 'RUNNING'].includes(job.status)"
                  class="rounded-lg border border-red-400/30 px-2.5 py-1 text-[11px] text-red-300 transition-colors hover:bg-red-500/10"
                  @click="cancelJob(job)"
                >
                  Cancel
                </button>
                <span v-else-if="job.errors && job.errors.length" class="font-mono text-[10px] text-amber-400/80" :title="job.errors.join('\n')">
                  {{ job.errors.length }} error(s)
                </span>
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
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { JOB_STATUS_CLASSES, formatNumber, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const PROVIDERS = ['crtsh', 'crtsh-certificates', 'subfinder', 'amass', 'findomain', 'commoncrawl']
const STATUSES = ['QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED']

const statusFilter = ref('')
const page = ref(1)
const form = reactive({ program_id: '', target: '', providers: ['crtsh'] })
const submitting = ref(false)
const submitError = ref('')
const submitInfo = ref('')

const { data, error, loading, load } = useApi(
  () =>
    api.discoveryJobs({
      page: page.value,
      per_page: 25,
      status: statusFilter.value || undefined,
    }),
  { refreshInterval: 15000 },
)

const programsRequest = useApi(() => api.programs({ per_page: 100, active: true }))
const sourcesRequest = useApi(() => api.discoverySources())

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)
const programs = computed(() => programsRequest.data.value?.data ?? [])
const sourceRows = computed(() => sourcesRequest.data.value?.data ?? [])

const wildcardRoots = computed(() => {
  const program = programs.value.find((item) => item.id === form.program_id)
  if (!program) return []
  const scopes = program.scopes || program.in_scope || []
  return [...new Set(
    scopes
      .filter((entry) => typeof entry === 'string' && entry.startsWith('*.'))
      .map((entry) => entry.slice(2).toLowerCase().replace(/\.$/, '')),
  )]
})

const canSubmit = computed(() => form.program_id && form.target && form.providers.length > 0)

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

async function createJob() {
  if (!canSubmit.value) return
  submitting.value = true
  submitError.value = ''
  submitInfo.value = ''
  try {
    await api.createDiscoveryJob({
      program_id: form.program_id,
      target: form.target,
      providers: form.providers,
    })
    submitInfo.value = 'Job queued. The collector will pick it up on its next run.'
    load()
  } catch (exception) {
    submitError.value = exception?.message || 'Could not queue the job'
  } finally {
    submitting.value = false
  }
}

async function cancelJob(job) {
  try {
    await api.cancelDiscoveryJob(job.id)
    load()
  } catch (exception) {
    submitError.value = exception?.message || 'Could not cancel the job'
  }
}
</script>
