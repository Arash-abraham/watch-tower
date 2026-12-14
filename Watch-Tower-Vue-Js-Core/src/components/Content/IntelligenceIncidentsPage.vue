<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART INTELLIGENCE"
      title="Intelligence Incidents"
      subtitle="Correlated change groups that deserve to be investigated together, ranked by explainable priority."
    >
      <template #actions>
        <RouterLink to="/intel" class="btn-ghost text-xs">Overview</RouterLink>
        <RouterLink to="/intel/feed" class="btn-ghost text-xs">Event feed</RouterLink>
      </template>
    </PageHeader>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-44">
        <span>Status</span>
        <select v-model="filters.status" @change="applyFilters">
          <option value="">All</option>
          <option v-for="(label, key) in INCIDENT_STATUS_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-40">
        <span>Priority</span>
        <select v-model="filters.priority" @change="applyFilters">
          <option value="">Any</option>
          <option v-for="level in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']" :key="level" :value="level">{{ level }}</option>
        </select>
      </label>
      <label class="field w-52">
        <span>Category</span>
        <select v-model="filters.category" @change="applyFilters">
          <option value="">All</option>
          <option v-for="(label, key) in INTEL_CATEGORY_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field grow">
        <span>Search title</span>
        <input v-model.trim="filters.q" type="search" placeholder="api.example.com…" @keyup.enter="applyFilters" />
      </label>
      <label class="flex items-center gap-2 pb-2 text-xs text-gray-400">
        <input v-model="openOnly" type="checkbox" @change="applyFilters" /> open only
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No incidents match these filters." @retry="load">
      <ul class="space-y-3">
        <li v-for="incident in rows" :key="incident.id" class="panel p-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <RouterLink :to="`/intel/incidents/${incident.id}`" class="flex min-w-0 grow items-center gap-3">
              <span :class="['shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[incident.priority] || '']">{{ incident.priority }}</span>
              <div class="min-w-0">
                <p class="truncate text-sm text-gray-200 hover:text-cyan-300">{{ incident.title }}</p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ intelCategoryLabel(incident.category) }} · {{ incident.event_count }} event(s)
                  · {{ (incident.related_asset_ids || []).length }} asset(s)
                  <span v-if="incident.assigned_to"> · assigned to {{ incident.assigned_to }}</span>
                </p>
              </div>
            </RouterLink>
            <div class="flex shrink-0 items-center gap-3">
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', INCIDENT_STATUS_CLASSES[incident.status] || '']">{{ incidentStatusLabel(incident.status) }}</span>
              <div class="text-right">
                <p class="font-mono text-sm text-gray-300">{{ Math.round(incident.priority_score) }}/100</p>
                <p class="font-mono text-[10px] text-gray-600">{{ timeAgo(incident.last_seen) }}</p>
              </div>
              <div class="flex gap-1.5">
                <button v-if="incident.status === 'OPEN' || incident.status === 'REOPENED'"
                        class="btn-ghost text-[11px]" :disabled="acting === incident.id"
                        @click="act(incident, 'acknowledge')">Ack</button>
                <button v-if="['OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'REOPENED'].includes(incident.status)"
                        class="btn-ghost text-[11px]" :disabled="acting === incident.id"
                        @click="act(incident, 'resolve')">Resolve</button>
              </div>
            </div>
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
import {
  INCIDENT_STATUS_CLASSES, INCIDENT_STATUS_LABELS, INTEL_CATEGORY_LABELS,
  SCOPE_PRIORITY_CLASSES, incidentStatusLabel, intelCategoryLabel, timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const openOnly = ref(true)
const acting = ref(null)
const filters = ref({ status: '', priority: '', category: '', q: '' })

const { data, error, loading, load } = useApi(() =>
  api.intelligenceIncidents({
    page: page.value,
    per_page: 25,
    status: filters.value.status || undefined,
    priority: filters.value.priority || undefined,
    category: filters.value.category || undefined,
    q: filters.value.q || undefined,
    open_only: openOnly.value && !filters.value.status ? 1 : undefined,
  }),
)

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

async function act(incident, action) {
  acting.value = incident.id
  try {
    if (action === 'acknowledge') await api.acknowledgeIncident(incident.id, { actor: 'dashboard' })
    else if (action === 'resolve') await api.resolveIncident(incident.id, { actor: 'dashboard' })
    await load()
  } catch {
    /* surfaced on next load */
  } finally {
    acting.value = null
  }
}
</script>
