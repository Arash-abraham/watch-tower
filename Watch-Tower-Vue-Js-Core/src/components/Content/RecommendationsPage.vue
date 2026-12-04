<template>
  <div class="container-page py-10">
    <PageHeader
      badge="PROGRAM INTELLIGENCE"
      title="Research Recommendations"
      subtitle="Evidence-backed leads ranked by research priority. Authorization is never derived from score — every recommendation is a review lead until a human confirms scope."
    >
      <template #actions>
        <RouterLink to="/strategy" class="btn-ghost text-xs">Overview</RouterLink>
        <RouterLink to="/strategy/plans" class="btn-ghost text-xs">Plans</RouterLink>
      </template>
    </PageHeader>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-44">
        <span>Status</span>
        <select v-model="filters.status" @change="applyFilters">
          <option value="">All</option>
          <option v-for="(label, key) in REC_STATUS_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-56">
        <span>Category</span>
        <select v-model="filters.category" @change="applyFilters">
          <option value="">All</option>
          <option v-for="(label, key) in REC_CATEGORY_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-44">
        <span>Min priority</span>
        <input v-model.number="filters.min_priority" type="number" min="0" max="100" step="5" placeholder="0" @change="applyFilters" />
      </label>
      <label class="field grow">
        <span>Program ID</span>
        <input v-model.trim="filters.program_id" type="search" placeholder="filter by program_id…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No recommendations match these filters."
                empty-hint="Recommendations are created by the Python engine when meaningful change is detected on a monitored program."
                @retry="load">
      <ul class="space-y-3">
        <li v-for="rec in rows" :key="rec.id" class="panel p-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <RouterLink :to="`/strategy/recommendations/${rec.id}`" class="flex min-w-0 grow items-center gap-3">
              <span class="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-amber-400/20 bg-amber-400/5 font-mono text-xs text-amber-300">
                {{ formatScore(rec.priority_score) }}
              </span>
              <div class="min-w-0">
                <p class="truncate text-sm text-gray-200 hover:text-cyan-300">{{ rec.title }}</p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ recCategoryLabel(rec.category) }} · {{ rec.authorization || 'PROGRAM_LEVEL' }}
                  <span v-if="rec.seen_count > 1">· seen {{ rec.seen_count }}×</span>
                  · {{ timeAgo(rec.updated_at || rec.created_at) }}
                </p>
              </div>
            </RouterLink>
            <div class="flex shrink-0 items-center gap-3">
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', REC_STATUS_CLASSES[rec.status] || '']">{{ REC_STATUS_LABELS[rec.status] || rec.status }}</span>
              <div class="text-right">
                <p class="font-mono text-[10px] text-gray-600">confidence</p>
                <p class="font-mono text-xs text-gray-300">{{ formatConfidence(rec.confidence) }}</p>
              </div>
            </div>
          </div>
        </li>
      </ul>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>

    <p class="mt-6 font-mono text-[10px] leading-relaxed text-gray-600">
      Every recommendation carries its evidence chain. Scores are relative research ordering — accepting a recommendation never authorizes touching the target.
    </p>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  REC_CATEGORY_LABELS, REC_STATUS_CLASSES, REC_STATUS_LABELS,
  recCategoryLabel, timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const filters = ref({ status: '', category: '', min_priority: null, program_id: '' })

const { data, error, loading, load } = useApi(() =>
  api.recommendations({
    page: page.value,
    per_page: 25,
    status: filters.value.status || undefined,
    category: filters.value.category || undefined,
    min_priority: filters.value.min_priority ?? undefined,
    program_id: filters.value.program_id || undefined,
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

function formatScore(value) {
  return value === null || value === undefined ? '—' : String(Math.round(Number(value)))
}

function formatConfidence(value) {
  return value === null || value === undefined ? '—' : `${Math.round(Number(value) * 100)}%`
}
</script>
