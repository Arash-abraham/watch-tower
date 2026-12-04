<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Collection Health"
      subtitle="Collection runs per source and per program. A failed collection never changes stored scope — it only raises an alert."
    >
      <template #actions>
        <RouterLink to="/scope" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="stats">
        <!-- KPIs -->
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Jobs recorded" :value="stats.total" accent="cyan" hint="all time" />
          <StatCard label="Runs (24h)" :value="stats.last_24h" accent="green" hint="last day" />
          <StatCard label="Failures (24h)" :value="stats.failed_24h" :accent="stats.failed_24h > 0 ? 'red' : 'green'" hint="never destructive" />
          <StatCard label="Queued refreshes" :value="stats.by_status?.QUEUED ?? 0" accent="yellow" hint="waiting for the collector" />
        </div>

        <!-- Source health -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Source health</h2>
          <div v-if="sourceRows.length" class="grid gap-2 sm:grid-cols-2">
            <div v-for="row in sourceRows" :key="row.source" class="flex items-center justify-between rounded-lg border border-white/[0.06] px-3 py-2.5 text-xs">
              <div>
                <p class="font-mono text-[12px] text-gray-200">{{ row.source }}</p>
                <p class="mt-0.5 text-[11px] text-gray-600">last run {{ row.last_run ? timeAgo(row.last_run) : 'never' }}</p>
              </div>
              <div class="text-right">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', COLLECTION_STATUS_CLASSES[row.last_status] || '']">
                  {{ row.last_status || '—' }}
                </span>
                <p class="mt-1 font-mono text-[10px]" :class="row.failures_24h > 0 ? 'text-red-400' : 'text-gray-600'">
                  {{ row.failures_24h }} failure(s) / 24h
                </p>
              </div>
            </div>
          </div>
          <p v-else class="text-sm text-gray-500">No source-level runs recorded yet. Run <code class="text-gray-400">python monitor.py --once</code>.</p>
        </section>
      </div>

      <!-- Job history -->
      <div class="mb-4 mt-8 flex items-center gap-3">
        <select v-model="statusFilter" class="field max-w-[180px]" @change="applyFilters">
          <option value="">All statuses</option>
          <option v-for="s in STATUSES" :key="s" :value="s">{{ s }}</option>
        </select>
        <select v-model="scopeFilter" class="field max-w-[200px]" @change="applyFilters">
          <option value="">All job kinds</option>
          <option value="source">Source runs</option>
          <option value="program">Program snapshots</option>
          <option value="refresh_request">API refresh requests</option>
        </select>
        <button class="btn-ghost text-xs" @click="load">Refresh</button>
      </div>

      <AsyncState
        :loading="jobsLoading"
        :error="jobsError"
        :empty="!rows.length"
        empty-text="No collection jobs match these filters."
        @retry="loadJobs"
      >
        <div class="panel overflow-x-auto">
          <table class="w-full min-w-[760px] text-left text-sm">
            <thead>
              <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
                <th class="px-4 py-3">Kind</th>
                <th class="px-4 py-3">Target</th>
                <th class="px-4 py-3">Status</th>
                <th class="px-4 py-3">Detail</th>
                <th class="px-4 py-3">Finished</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-white/[0.04]">
              <tr v-for="job in rows" :key="job.id" class="row-hover">
                <td class="px-4 py-3 font-mono text-[11px] uppercase text-gray-500">{{ job.scope }}</td>
                <td class="px-4 py-3 font-mono text-[12px] text-gray-200">{{ job.slug || job.source || '—' }}</td>
                <td class="px-4 py-3">
                  <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', COLLECTION_STATUS_CLASSES[job.status] || '']">
                    {{ job.status }}
                  </span>
                </td>
                <td class="max-w-[320px] truncate px-4 py-3 font-mono text-[11px]" :class="job.error ? 'text-red-400/90' : 'text-gray-500'" :title="job.error || ''">
                  {{ job.error || jobDetail(job) }}
                </td>
                <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">
                  {{ job.finished_at ? timeAgo(job.finished_at) : (job.queued_at ? 'queued ' + timeAgo(job.queued_at) : '—') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
      </AsyncState>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { COLLECTION_STATUS_CLASSES, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'
import StatCard from '../ui/StatCard.vue'

const STATUSES = ['QUEUED', 'RUNNING', 'SUCCESS', 'UNCHANGED', 'FAILED']

const page = ref(1)
const statusFilter = ref('')
const scopeFilter = ref('')

const { data, error, loading, load } = useApi(() => api.scopeCollectionJobStatistics(), {
  refreshInterval: 30000,
})

const jobsRequest = useApi(
  () =>
    api.scopeCollectionJobs({
      page: page.value,
      per_page: 25,
      status: statusFilter.value || undefined,
      scope: scopeFilter.value || undefined,
    }),
  { refreshInterval: 30000 },
)

const stats = computed(() => data.value?.data ?? null)
const sourceRows = computed(() =>
  Object.entries(stats.value?.sources || {}).map(([source, info]) => ({ source, ...info })),
)

const rows = computed(() => jobsRequest.data.value?.data ?? [])
const lastPage = computed(() => jobsRequest.data.value?.meta?.last_page ?? 1)
const total = computed(() => jobsRequest.data.value?.meta?.total ?? null)
const jobsLoading = jobsRequest.loading
const jobsError = jobsRequest.error
const loadJobs = jobsRequest.load

function applyFilters() {
  page.value = 1
  loadJobs()
}

function goPage(target) {
  page.value = target
  loadJobs()
}

function jobDetail(job) {
  const detail = job.detail || {}
  if (detail.version) return `snapshot v${detail.version} · ${detail.events ?? 0} event(s)`
  if (job.programs != null) return `${job.programs} program(s) processed`
  if (job.requested_via) return `requested via ${job.requested_via}`
  return '—'
}
</script>
