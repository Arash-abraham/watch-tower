<template>
  <div class="pt-24 pb-16 text-white">
    <div class="container-page">
      <PageHeader
        badge="FINDINGS"
        title="Findings"
        subtitle="Reviewed observations with provenance, evidence and lifecycle — access is granted per program"
      >
        <template #actions>
          <div class="text-[11px] font-mono text-gray-600">
            updated {{ lastUpdated ? timeAgo(lastUpdated) : '—' }}
          </div>
        </template>
      </PageHeader>

      <!-- Session banner: 401 handling is done by the router guard. -->
      <div
        v-if="sessionExpired"
        class="mb-6 rounded-xl border border-yellow-400/30 bg-yellow-500/10 px-4 py-3 text-[13px] text-yellow-200"
      >
        Your session ended. <RouterLink to="/login" class="underline hover:text-yellow-100">Sign in again</RouterLink>
        to continue.
      </div>

      <div class="panel mb-6 flex flex-col gap-3 p-3 lg:flex-row">
        <div class="relative flex-1">
          <input
            v-model="filters.q"
            type="search"
            placeholder="Search title or endpoint…"
            class="field font-mono"
          />
        </div>

        <select v-model="filters.program" class="field w-auto min-w-[11rem] cursor-pointer">
          <option value="">All programs</option>
          <option v-for="program in programs" :key="program.id" :value="program.id">
            {{ program.program_name || program.slug || program.id }}
          </option>
        </select>

        <select v-model="filters.status" class="field w-auto min-w-[10rem] cursor-pointer">
          <option value="">All statuses</option>
          <option v-for="status in STATUSES" :key="status" :value="status">{{ status }}</option>
        </select>

        <select v-model="filters.severity" class="field w-auto min-w-[9rem] cursor-pointer">
          <option value="">All severities</option>
          <option v-for="severity in SEVERITIES" :key="severity" :value="severity">{{ severity }}</option>
        </select>

        <select v-model="filters.category" class="field w-auto min-w-[11rem] cursor-pointer">
          <option value="">All categories</option>
          <option v-for="category in CATEGORIES" :key="category" :value="category">{{ category }}</option>
        </select>
      </div>

      <AsyncState
        :loading="loading"
        :error="error"
        :empty="!loading && !error && findings.length === 0"
        empty-text="No findings match this view."
        empty-hint="Findings appear from scoped manual reports or explicit Module 5 imports."
        @retry="load"
      >
        <div class="panel overflow-hidden">
          <div class="divide-y divide-white/[0.06]">
            <RouterLink
              v-for="finding in findings"
              :key="finding.id"
              :to="`/findings/${finding.id}`"
              class="flex items-start gap-4 px-5 py-4 row-hover transition-colors"
            >
              <div class="min-w-0 flex-1">
                <div class="mb-1 flex flex-wrap items-center gap-2">
                  <span
                    class="rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
                    :class="statusClass(finding.status)"
                  >
                    {{ finding.status }}
                  </span>
                  <span
                    class="rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
                    :class="severityClass(finding.severity)"
                  >
                    {{ finding.severity || 'UNSCORED' }}
                  </span>
                  <span class="font-mono text-[10px] uppercase tracking-wider text-cyan-400/70">
                    {{ finding.category }}
                  </span>
                  <span class="font-mono text-[10px] text-gray-600">
                    {{ finding.validation_status }}
                  </span>
                </div>

                <div class="truncate text-sm font-semibold text-gray-100">
                  {{ finding.title }}
                </div>
                <div class="mt-0.5 truncate font-mono text-[11px] text-gray-500">
                  {{ finding.endpoint }}
                </div>
              </div>

              <div class="shrink-0 text-right">
                <div class="font-mono text-[10px] text-gray-500">
                  {{ finding.scope?.scope_status || 'UNKNOWN' }}
                </div>
                <div class="mt-1 font-mono text-[11px] text-gray-600">
                  {{ timeAgo(finding.last_observed_at || finding.created_at) }}
                </div>
              </div>
            </RouterLink>
          </div>
        </div>

        <Pagination v-model:page="page" :last-page="meta.last_page || 1" :total="meta.total ?? null" />
      </AsyncState>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { getToken } from '../../services/tokenStore'
import { timeAgo } from '../../utils/format'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'
import AsyncState from '../ui/AsyncState.vue'

const STATUSES = [
  'NEW', 'NEEDS_TRIAGE', 'UNDER_REVIEW', 'AWAITING_EVIDENCE',
  'REQUIRES_MANUAL_VALIDATION', 'VALIDATED', 'REPORT_READY', 'SUBMITTED',
  'ACCEPTED', 'DUPLICATE', 'INFORMATIVE', 'REJECTED', 'FALSE_POSITIVE',
  'RESOLVED', 'REOPENED', 'ARCHIVED',
]
const SEVERITIES = ['INFORMATIONAL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']
const CATEGORIES = [
  'ACCESS_CONTROL', 'AUTHENTICATION', 'SESSION', 'MISCONFIGURATION',
  'INFORMATION_DISCLOSURE', 'INJECTION', 'XSS', 'CSRF', 'SSRF',
  'FILE_HANDLING', 'BUSINESS_LOGIC', 'API_AUTHORIZATION', 'DATA_EXPOSURE',
  'RATE_LIMIT', 'API_INVENTORY', 'EXPOSED_SERVICE', 'TLS', 'STORAGE',
  'MOBILE', 'CRYPTOGRAPHY', 'COMPONENT', 'OTHER',
]

const filters = reactive({ q: '', program: '', status: '', severity: '', category: '' })
const page = ref(1)
const programs = ref([])
const sessionExpired = ref(false)

const params = computed(() => ({
  page: page.value,
  q: filters.q || undefined,
  program: filters.program || undefined,
  status: filters.status || undefined,
  severity: filters.severity || undefined,
  category: filters.category || undefined,
  per_page: 25,
}))

const { data, loading, error, load, lastUpdated } = useApi(
  () => api.findings(params.value),
  { immediate: getToken() !== '' }
)

const findings = computed(() => data.value?.data ?? [])
const meta = computed(() => data.value?.meta ?? {})

// Load the program filter options once (public endpoint).
api
  .programs({ per_page: 100 })
  .then((result) => {
    programs.value = result.data ?? []
  })
  .catch(() => {
    programs.value = []
  })

watch(
  () => [filters.q, filters.program, filters.status, filters.severity, filters.category],
  () => {
    page.value = 1
    if (getToken() !== '') load()
  }
)
watch(page, () => {
  if (getToken() !== '') load()
})
watch(error, (value) => {
  sessionExpired.value = value !== null && getToken() === ''
})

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
    case 'INFORMATIONAL':
      return 'border-white/15 bg-white/[0.04] text-gray-400'
    default:
      return 'border-white/10 bg-white/[0.03] text-gray-600'
  }
}
</script>
