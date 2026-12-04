<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Change Timeline"
      subtitle="Chronological feed of every detected scope change across all monitored programs."
    >
      <template #actions>
        <RouterLink to="/scope" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <!-- Filters -->
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <select v-model="filters.event_type" class="field max-w-[230px]" @change="applyFilters">
        <option value="">All event types</option>
        <option v-for="(label, type) in SCOPE_EVENT_LABELS" :key="type" :value="type">{{ label }}</option>
      </select>
      <select v-model="filters.priority" class="field max-w-[160px]" @change="applyFilters">
        <option value="">All priorities</option>
        <option v-for="p in PRIORITIES" :key="p" :value="p">{{ p }}</option>
      </select>
      <select v-model="filters.impact" class="field max-w-[170px]" @change="applyFilters">
        <option value="">All impacts</option>
        <option value="EXPANSION">Expansion</option>
        <option value="RESTRICTION">Restriction</option>
        <option value="NEUTRAL">Neutral</option>
      </select>
      <select v-model="filters.source" class="field max-w-[160px]" @change="applyFilters">
        <option value="">All sources</option>
        <option v-for="s in SOURCES" :key="s" :value="s">{{ s }}</option>
      </select>
      <select v-model="sort" class="field max-w-[170px]" @change="applyFilters">
        <option value="">Newest first</option>
        <option value="priority">Highest priority</option>
      </select>
      <button class="btn-ghost text-xs" @click="load">Refresh</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No scope change events match these filters."
      empty-hint="Events appear after the collector detects a scope change."
      @retry="load"
    >
      <ol class="relative space-y-3 border-l border-white/[0.07] pl-6">
        <li v-for="event in rows" :key="event.id" class="relative">
          <span class="absolute -left-[1.85rem] top-2 h-2.5 w-2.5 rounded-full border" :class="dotClass(event)"></span>
          <div class="panel row-hover p-4">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div class="min-w-0">
                <RouterLink :to="`/scope/changes/${event.id}`" class="text-sm text-gray-200 hover:text-cyan-300">
                  {{ scopeEventLabel(event.event_type) }}
                  <span class="text-gray-500">— {{ event.program_name || event.slug || event.source || 'collection' }}</span>
                </RouterLink>
                <p class="mt-0.5 truncate font-mono text-[11px] text-gray-600">{{ eventDetail(event) }}</p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_IMPACT_CLASSES[event.impact] || '']">{{ event.impact }}</span>
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">{{ event.priority }}</span>
                <span class="whitespace-nowrap font-mono text-[11px] text-gray-600">{{ timeAgo(event.detected_at) }}</span>
              </div>
            </div>
            <p v-if="event.old_version || event.new_version" class="mt-1.5 font-mono text-[11px] text-gray-600">
              v{{ event.old_version ?? '—' }} → v{{ event.new_version ?? '—' }} · score {{ event.priority_score }}
            </p>
          </div>
        </li>
      </ol>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  SCOPE_EVENT_LABELS,
  SCOPE_IMPACT_CLASSES,
  SCOPE_PRIORITY_CLASSES,
  scopeEventLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']
const SOURCES = ['hackerone', 'bugcrowd', 'yeswehack', 'intigriti', 'local']

const route = useRoute()
const page = ref(1)
const sort = ref('')
const filters = reactive({
  event_type: '',
  priority: '',
  impact: '',
  source: '',
  program: String(route.query.program || ''),
})

const { data, error, loading, load } = useApi(
  () =>
    api.scopeChanges({
      page: page.value,
      per_page: 25,
      event_type: filters.event_type || undefined,
      priority: filters.priority || undefined,
      impact: filters.impact || undefined,
      source: filters.source || undefined,
      program: filters.program || undefined,
      sort: sort.value || undefined,
    }),
  { refreshInterval: 30000 },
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

function dotClass(event) {
  if (event.impact === 'EXPANSION') return 'border-emerald-400/60 bg-emerald-400/30'
  if (event.impact === 'RESTRICTION') return 'border-red-400/60 bg-red-400/30'
  return 'border-white/20 bg-white/10'
}

function eventDetail(event) {
  const detail = event.detail || {}
  if (detail.note) return detail.note
  if (detail.rule) return `${detail.rule.inclusion} ${detail.rule.value} (${detail.rule.rule_type})`
  if (detail.asset) return `${detail.asset}: ${detail.old_status} → ${detail.new_status}`
  if (detail.message) return detail.message
  if (detail.value) return detail.value
  return ''
}
</script>
