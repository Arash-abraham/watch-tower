<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      title="Technology Inventory"
      subtitle="Every technology observation with category, version precision, confidence and evidence trail."
    >
      <template #actions>
        <button class="btn-ghost text-xs" :disabled="!rows.length" @click="exportCsv">Export CSV</button>
        <RouterLink to="/technology" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <!-- Filters -->
    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-44">
        <span>Category</span>
        <select v-model="filters.category" @change="applyFilters">
          <option value="">All categories</option>
          <option v-for="(label, key) in TECH_CATEGORY_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-36">
        <span>Status</span>
        <select v-model="filters.status" @change="applyFilters">
          <option value="">All</option>
          <option value="ACTIVE">Active</option>
          <option value="STALE">Stale</option>
          <option value="REMOVED">Removed</option>
        </select>
      </label>
      <label class="field w-44">
        <span>Exposure label</span>
        <select v-model="filters.label" @change="applyFilters">
          <option value="">Any</option>
          <option v-for="(label, key) in TECH_EXPOSURE_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-32">
        <span>Min confidence</span>
        <select v-model="filters.min_confidence" @change="applyFilters">
          <option value="">Any</option>
          <option value="0.5">≥ 50%</option>
          <option value="0.7">≥ 70%</option>
          <option value="0.9">≥ 90%</option>
        </select>
      </label>
      <label class="field grow">
        <span>Search</span>
        <input v-model.trim="filters.q" type="search" placeholder="technology or hostname…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No technology observations match these filters." @retry="load">
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[920px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Technology</th>
              <th class="px-4 py-3">Category</th>
              <th class="px-4 py-3">Host</th>
              <th class="px-4 py-3">Version</th>
              <th class="px-4 py-3">Confidence</th>
              <th class="px-4 py-3">Status</th>
              <th class="px-4 py-3">Labels</th>
              <th class="px-4 py-3">Last seen</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id" class="row-hover border-b border-white/[0.04]">
              <td class="px-4 py-3">
                <RouterLink :to="`/technology/catalog/${encodeURIComponent(row.technology)}`" class="text-gray-200 hover:text-cyan-300">
                  {{ row.display_name || row.technology }}
                </RouterLink>
                <p v-if="row.conflict" class="font-mono text-[10px] text-amber-400/80">signal conflict — review</p>
              </td>
              <td class="px-4 py-3 text-gray-400">{{ techCategoryLabel(row.category) }}</td>
              <td class="px-4 py-3">
                <RouterLink v-if="row.asset_id" :to="`/assets/${row.asset_id}`" class="font-mono text-[12px] text-gray-300 hover:text-cyan-300">
                  {{ row.hostname || '—' }}
                </RouterLink>
                <span v-else class="font-mono text-[12px] text-gray-300">{{ row.hostname || '—' }}</span>
              </td>
              <td class="px-4 py-3 font-mono text-[12px] text-gray-300">
                {{ row.version || '—' }}
                <span v-if="row.version" class="text-[10px] text-gray-600">({{ row.version_precision }})</span>
              </td>
              <td class="px-4 py-3 font-mono text-[12px] text-gray-400">{{ Math.round((row.confidence || 0) * 100) }}%</td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', TECH_STATUS_CLASSES[row.status] || '']">
                  {{ row.status }}
                </span>
              </td>
              <td class="px-4 py-3">
                <div class="flex flex-wrap gap-1">
                  <span v-for="label in row.exposure?.labels || []" :key="label"
                        :class="['rounded-full border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider', TECH_EXPOSURE_CLASSES[label] || '']">
                    {{ techExposureLabel(label) }}
                  </span>
                </div>
              </td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-600">{{ timeAgo(row.last_seen) }}</td>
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
import {
  TECH_CATEGORY_LABELS,
  TECH_EXPOSURE_CLASSES,
  TECH_EXPOSURE_LABELS,
  TECH_STATUS_CLASSES,
  techCategoryLabel,
  techExposureLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const filters = ref({ category: '', status: '', label: '', q: '', min_confidence: '' })

const { data, error, loading, load } = useApi(() =>
  api.technologyObservations({
    page: page.value,
    per_page: 25,
    category: filters.value.category || undefined,
    status: filters.value.status || undefined,
    label: filters.value.label || undefined,
    q: filters.value.q || undefined,
    min_confidence: filters.value.min_confidence || undefined,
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

function exportCsv() {
  const header = ['technology', 'category', 'hostname', 'version', 'version_precision',
    'confidence', 'status', 'detection_method', 'exposure_labels', 'first_seen', 'last_seen']
  const lines = [header.join(',')]
  rows.value.forEach((row) => {
    const cells = [
      row.technology, row.category, row.hostname, row.version ?? '', row.version_precision ?? '',
      row.confidence ?? '', row.status ?? '', row.detection_method ?? '',
      (row.exposure?.labels || []).join('|'), row.first_seen ?? '', row.last_seen ?? '',
    ].map((value) => `"${String(value ?? '').replaceAll('"', '""')}"`)
    lines.push(cells.join(','))
  })
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = 'technology-inventory.csv'
  link.click()
  URL.revokeObjectURL(link.href)
}
</script>
