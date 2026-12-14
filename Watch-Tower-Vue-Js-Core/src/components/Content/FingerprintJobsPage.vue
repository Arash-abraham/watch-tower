<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      title="Fingerprint Jobs"
      subtitle="Scope-gated fingerprinting queue. Jobs only ever touch assets the scope evaluator confirms as IN_SCOPE at run time."
    >
      <template #actions>
        <RouterLink to="/technology" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="stats" class="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total jobs" :value="stats.total" accent="cyan" hint="all time" />
        <StatCard label="Queued" :value="stats.queued" accent="yellow" hint="waiting for the collector" />
        <StatCard label="Created (24h)" :value="stats.last_24h" accent="green" hint="last day" />
        <StatCard label="Failed" :value="stats.by_status?.FAILED ?? 0" accent="red" hint="after retries" />
      </div>

      <!-- Create -->
      <section class="panel mt-6 p-6">
        <h2 class="mb-1 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Queue a program fingerprint</h2>
        <p class="mb-4 text-[12px] text-gray-600">
          Queues one job that fingerprints the program's IN_SCOPE subdomains. Arbitrary URLs are
          not accepted — only inventoried assets are ever contacted, after scope authorization.
        </p>
        <div class="flex flex-wrap items-end gap-3">
          <label class="field w-72">
            <span>Program</span>
            <select v-model="newJobProgram">
              <option value="" disabled>Select a program…</option>
              <option v-for="program in programs" :key="program.id" :value="program.id">
                {{ program.program_name || program.slug }} ({{ program.source }})
              </option>
            </select>
          </label>
          <label class="field w-32">
            <span>Priority</span>
            <select v-model.number="newJobPriority">
              <option :value="20">Low (20)</option>
              <option :value="40">Normal (40)</option>
              <option :value="70">High (70)</option>
              <option :value="90">Urgent (90)</option>
            </select>
          </label>
          <button class="btn-primary text-xs" :disabled="!newJobProgram || creating" @click="createJob">
            {{ creating ? 'Queuing…' : 'Queue job' }}
          </button>
          <p v-if="createMessage" class="font-mono text-[11px]" :class="createError ? 'text-red-400' : 'text-emerald-300'">
            {{ createMessage }}
          </p>
        </div>
      </section>

      <!-- Filters + list -->
      <div class="panel mt-6 mb-0 flex flex-wrap items-end gap-3 p-4">
        <label class="field w-40">
          <span>Status</span>
          <select v-model="statusFilter" @change="applyFilters">
            <option value="">All</option>
            <option v-for="status in ['QUEUED', 'RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED']" :key="status" :value="status">{{ status }}</option>
          </select>
        </label>
        <label class="field w-40">
          <span>Type</span>
          <select v-model="typeFilter" @change="applyFilters">
            <option value="">All</option>
            <option value="ASSET">Asset</option>
            <option value="PROGRAM">Program</option>
          </select>
        </label>
      </div>

      <div class="panel mt-4 overflow-x-auto">
        <table class="w-full min-w-[840px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Job</th>
              <th class="px-4 py-3">Status</th>
              <th class="px-4 py-3">Priority</th>
              <th class="px-4 py-3">Attempts</th>
              <th class="px-4 py-3">Result / Error</th>
              <th class="px-4 py-3">Created</th>
              <th class="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id" class="row-hover border-b border-white/[0.04]">
              <td class="px-4 py-3">
                <p class="font-mono text-[12px] text-gray-200">{{ job.job_type }}</p>
                <p class="font-mono text-[11px] text-gray-600">
                  <RouterLink v-if="job.asset_id" :to="`/assets/${job.asset_id}`" class="hover:text-cyan-300">asset {{ job.asset_id.slice(0, 10) }}…</RouterLink>
                  <RouterLink v-else-if="job.program_id" :to="`/programs/${job.program_id}`" class="hover:text-cyan-300">program {{ job.program_id.slice(0, 10) }}…</RouterLink>
                </p>
              </td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', JOB_STATUS_CLASSES[job.status] || COLLECTION_STATUS_CLASSES[job.status] || '']">
                  {{ job.status }}
                </span>
              </td>
              <td class="px-4 py-3 font-mono text-[12px] text-gray-400">{{ job.priority }}</td>
              <td class="px-4 py-3 font-mono text-[12px] text-gray-400">{{ job.attempts }}/{{ job.max_attempts }}</td>
              <td class="px-4 py-3 max-w-72">
                <p v-if="job.error" class="truncate font-mono text-[11px] text-red-400/90">{{ job.error }}</p>
                <p v-else-if="job.result_summary" class="truncate font-mono text-[11px] text-gray-500">{{ summarize(job.result_summary) }}</p>
                <p v-else class="font-mono text-[11px] text-gray-600">—</p>
              </td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-600">{{ timeAgo(job.created_at) }}</td>
              <td class="px-4 py-3 text-right">
                <button
                  v-if="['QUEUED', 'RUNNING'].includes(job.status)"
                  class="btn-ghost text-[11px]"
                  :disabled="cancelling === job.id"
                  @click="cancelJob(job)"
                >
                  {{ cancelling === job.id ? '…' : 'Cancel' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="!jobs.length" class="px-4 py-6 text-sm text-gray-500">No fingerprint jobs yet.</p>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { COLLECTION_STATUS_CLASSES, JOB_STATUS_CLASSES, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'
import StatCard from '../ui/StatCard.vue'

const page = ref(1)
const statusFilter = ref('')
const typeFilter = ref('')
const newJobProgram = ref('')
const newJobPriority = ref(40)
const creating = ref(false)
const createMessage = ref('')
const createError = ref(false)
const cancelling = ref(null)

const { data, error, loading, load } = useApi(
  () =>
    Promise.all([
      api.fingerprintJobStatistics(),
      api.fingerprintJobs({
        page: page.value,
        per_page: 25,
        status: statusFilter.value || undefined,
        job_type: typeFilter.value || undefined,
      }),
      api.programs({ per_page: 100 }),
    ]),
  { refreshInterval: 15000 },
)

const stats = computed(() => data.value?.[0]?.data ?? null)
const jobs = computed(() => data.value?.[1]?.data ?? [])
const lastPage = computed(() => data.value?.[1]?.meta?.last_page ?? 1)
const total = computed(() => data.value?.[1]?.meta?.total ?? null)
const programs = computed(() => data.value?.[2]?.data ?? [])

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

function summarize(summary) {
  if (typeof summary !== 'object' || summary === null) return String(summary)
  return Object.entries(summary)
    .filter(([, value]) => typeof value !== 'object')
    .map(([key, value]) => `${key}: ${value}`)
    .join(' · ')
}

async function createJob() {
  creating.value = true
  createMessage.value = ''
  createError.value = false
  try {
    const response = await api.fingerprintProgram(newJobProgram.value, { priority: newJobPriority.value })
    const created = response?.meta?.created !== false
    createMessage.value = created ? 'Job queued.' : 'An identical job is already queued.'
    await load()
  } catch (err) {
    createError.value = true
    createMessage.value = err?.message || 'Failed to queue the job.'
  } finally {
    creating.value = false
  }
}

async function cancelJob(job) {
  cancelling.value = job.id
  try {
    await api.cancelFingerprintJob(job.id)
    await load()
  } catch (err) {
    createError.value = true
    createMessage.value = err?.message || 'Failed to cancel the job.'
  } finally {
    cancelling.value = null
  }
}
</script>
