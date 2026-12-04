<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      title="Technology Changes"
      subtitle="Append-only change history: first sightings, version changes, confidence shifts, conflicts and provider failures — noise separated from real change."
    >
      <template #actions>
        <RouterLink to="/technology" class="btn-ghost text-xs">Overview</RouterLink>
        <RouterLink to="/technology/jobs" class="btn-ghost text-xs">Fingerprint jobs</RouterLink>
      </template>
    </PageHeader>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-56">
        <span>Event type</span>
        <select v-model="filters.event_type" @change="applyFilters">
          <option value="">All events</option>
          <option v-for="(label, key) in TECH_EVENT_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-36">
        <span>Priority</span>
        <select v-model="filters.priority" @change="applyFilters">
          <option value="">Any</option>
          <option v-for="level in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']" :key="level" :value="level">{{ level }}</option>
        </select>
      </label>
      <label class="field grow">
        <span>Technology</span>
        <input v-model.trim="filters.technology" type="search" placeholder="nginx, wordpress…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No technology events match these filters." @retry="load">
      <ul class="space-y-3">
        <li v-for="event in rows" :key="event.id" class="panel p-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-3">
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">
                {{ event.priority }}
              </span>
              <div class="min-w-0">
                <p class="truncate text-sm text-gray-200">
                  {{ techEventLabel(event.event_type) }}
                  <span class="text-gray-500">— {{ event.technology || '?' }}</span>
                </p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  <RouterLink v-if="event.asset_id" :to="`/assets/${event.asset_id}`" class="hover:text-cyan-300">{{ event.hostname || event.asset_id }}</RouterLink>
                  <span v-else>{{ event.hostname || 'engine' }}</span>
                  <span v-if="event.provider"> · provider {{ event.provider }}</span>
                </p>
              </div>
            </div>
            <span class="font-mono text-[11px] text-gray-600">{{ timeAgo(event.created_at) }}</span>
          </div>
          <div v-if="changeSummary(event)" class="mt-2 rounded-lg border border-white/[0.05] bg-white/[0.02] px-3 py-2 font-mono text-[11px] text-gray-400">
            {{ changeSummary(event) }}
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
  SCOPE_PRIORITY_CLASSES,
  TECH_EVENT_LABELS,
  techEventLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const filters = ref({ event_type: '', priority: '', technology: '' })

const { data, error, loading, load } = useApi(() =>
  api.technologyEvents({
    page: page.value,
    per_page: 25,
    event_type: filters.value.event_type || undefined,
    priority: filters.value.priority || undefined,
    technology: filters.value.technology || undefined,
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

function changeSummary(event) {
  const oldValue = event.old || {}
  const newValue = event.new || {}
  if (event.event_type === 'TECHNOLOGY_VERSION_CHANGED') {
    return `version ${oldValue.version ?? '?'} → ${newValue.version ?? '?'}`
  }
  if (event.event_type === 'TECHNOLOGY_CONFIDENCE_CHANGED') {
    return `confidence ${Math.round((oldValue.confidence ?? 0) * 100)}% → ${Math.round((newValue.confidence ?? 0) * 100)}%`
  }
  if (event.event_type === 'TECHNOLOGY_CATEGORY_CHANGED') {
    return `category ${oldValue.category ?? '?'} → ${newValue.category ?? '?'}`
  }
  if (event.event_type === 'TECHNOLOGY_REMOVED_FROM_OBSERVATION') {
    return `no longer observed after ${event.detail?.miss_count ?? '?'} misses — absence is not proof of removal`
  }
  if (event.event_type === 'TECHNOLOGY_PROVIDER_FAILED') {
    return event.detail?.error || 'provider failure (observation noise, not a technology change)'
  }
  if (event.event_type === 'TECHNOLOGY_CONFLICT_DETECTED') {
    return `conflicting categories: ${(newValue.categories || []).join(', ')} — preserved for manual review`
  }
  return ''
}
</script>
