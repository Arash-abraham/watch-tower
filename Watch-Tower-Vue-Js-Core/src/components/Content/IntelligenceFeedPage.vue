<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART INTELLIGENCE"
      title="Intelligence Feed"
      subtitle="The unified, deduplicated event stream across asset, scope, technology and platform signals — noise is flagged, never deleted."
    >
      <template #actions>
        <RouterLink to="/intel" class="btn-ghost text-xs">Overview</RouterLink>
        <RouterLink to="/intel/incidents" class="btn-ghost text-xs">Incidents</RouterLink>
      </template>
    </PageHeader>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-52">
        <span>Category</span>
        <select v-model="filters.event_category" @change="applyFilters">
          <option value="">All categories</option>
          <option v-for="(label, key) in INTEL_CATEGORY_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-52">
        <span>Source module</span>
        <select v-model="filters.source_module" @change="applyFilters">
          <option value="">All modules</option>
          <option value="asset_intelligence">Asset Intelligence</option>
          <option value="scope_intelligence">Scope Intelligence</option>
          <option value="technology_intelligence">Technology Intelligence</option>
          <option value="platform">Platform</option>
        </select>
      </label>
      <label class="field w-44">
        <span>Window</span>
        <select v-model="filters.since_hours" @change="applyFilters">
          <option value="">All time</option>
          <option value="24">Last 24 hours</option>
          <option value="168">Last 7 days</option>
          <option value="720">Last 30 days</option>
        </select>
      </label>
      <label class="field w-44">
        <span>View</span>
        <select v-model="view" @change="applyFilters">
          <option value="signal">Signal only</option>
          <option value="noise">Filtered noise</option>
          <option value="dead">Dead letters</option>
          <option value="all">Everything</option>
        </select>
      </label>
      <label class="field grow">
        <span>Search event type</span>
        <input v-model.trim="filters.q" type="search" placeholder="DNS_RECORD_CHANGED…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No events match these filters." @retry="load">
      <ul class="space-y-2.5">
        <li v-for="event in rows" :key="event.id" class="panel p-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-3">
              <span class="shrink-0 rounded-full border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-300">
                {{ intelCategoryLabel(event.event_category) || 'DEAD LETTER' }}
              </span>
              <div class="min-w-0">
                <p class="truncate font-mono text-[13px] text-gray-200">
                  {{ event.event_type }}
                  <span v-if="event.occurrences > 1" class="text-amber-400/80">×{{ event.occurrences }}</span>
                </p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ event.source_module }} · confidence {{ Math.round((event.confidence || 0) * 100) }}%
                  <span v-if="event.scope_status_at_event"> · scope {{ event.scope_status_at_event }}</span>
                  <RouterLink v-if="event.incident_id" :to="`/intel/incidents/${event.incident_id}`" class="text-cyan-400/80 hover:text-cyan-300"> · incident →</RouterLink>
                </p>
              </div>
            </div>
            <div class="flex shrink-0 items-center gap-2">
              <span v-if="event.noise" class="rounded-full border border-amber-400/25 bg-amber-400/5 px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-amber-300/80"
                    :title="event.noise_reason">noise: {{ event.noise_reason }}</span>
              <span v-if="event.processing_status === 'DEAD_LETTER'" class="rounded-full border border-red-400/25 bg-red-400/5 px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-red-300/80"
                    :title="event.error">dead letter</span>
              <span class="font-mono text-[11px] text-gray-600">{{ timeAgo(event.occurred_at) }}</span>
            </div>
          </div>
          <div v-if="changeDetail(event)" class="mt-2 rounded-lg border border-white/[0.05] bg-white/[0.02] px-3 py-2 font-mono text-[11px] text-gray-400">
            {{ changeDetail(event) }}
          </div>
        </li>
      </ul>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { INTEL_CATEGORY_LABELS, intelCategoryLabel, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const view = ref('signal')
const filters = ref({ event_category: '', source_module: '', since_hours: '', q: '' })

const { data, error, loading, load } = useApi(() => {
  const params = {
    page: page.value,
    per_page: 25,
    event_category: filters.value.event_category || undefined,
    source_module: filters.value.source_module || undefined,
    since_hours: filters.value.since_hours || undefined,
    q: filters.value.q || undefined,
  }
  if (view.value === 'signal') params.noise = 0
  else if (view.value === 'noise') params.noise = 1
  else if (view.value === 'dead') params.dead_letters = 1
  return api.intelligenceEvents(params)
})

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

function shortValue(value) {
  if (value === null || value === undefined) return null
  if (typeof value !== 'object') return String(value)
  return Object.entries(value)
    .filter(([, v]) => v !== null && typeof v !== 'object')
    .slice(0, 4)
    .map(([k, v]) => `${k}: ${v}`)
    .join(', ')
}

function changeDetail(event) {
  const prev = shortValue(event.previous_value)
  const next = shortValue(event.new_value)
  if (prev && next) return `${prev}  →  ${next}`
  return next || prev || ''
}
</script>
