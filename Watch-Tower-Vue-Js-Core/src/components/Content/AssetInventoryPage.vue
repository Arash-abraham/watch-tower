<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Asset Inventory"
      subtitle="Search, filter and export every asset in the unified inventory."
    >
      <template #actions>
        <button class="btn-ghost text-xs" :disabled="!rows.length" @click="exportData('csv')">Export CSV</button>
        <button class="btn-ghost text-xs" :disabled="!rows.length" @click="exportData('json')">Export JSON</button>
      </template>
    </PageHeader>

    <!-- Filters -->
    <div class="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
      <input v-model.trim="filters.q" class="field lg:col-span-2" placeholder="Search canonical value…" @keyup.enter="applyFilters" />
      <select v-model="filters.type" class="field" @change="applyFilters">
        <option value="">All types</option>
        <option v-for="(label, key) in ASSET_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
      </select>
      <select v-model="filters.scope" class="field" @change="applyFilters">
        <option value="">All scope states</option>
        <option v-for="(label, key) in SCOPE_STATUS_LABELS" :key="key" :value="key">{{ label }}</option>
      </select>
      <select v-model="filters.status" class="field" @change="applyFilters">
        <option value="">All statuses</option>
        <option v-for="status in ['ACTIVE', 'INACTIVE', 'UNREACHABLE', 'UNKNOWN']" :key="status" :value="status">
          {{ status }}
        </option>
      </select>
      <select v-model="filters.program" class="field" @change="applyFilters">
        <option value="">All programs</option>
        <option v-for="program in programs" :key="program.id" :value="program.id">
          {{ program.program_name || program.slug }}
        </option>
      </select>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No assets match the current filters."
      empty-hint="Run a discovery job or ingest program scopes with asset_intel.py."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="cursor-pointer px-4 py-3 hover:text-cyan-300" @click="sortBy('value')">Asset {{ sortIcon('value') }}</th>
              <th class="cursor-pointer px-4 py-3 hover:text-cyan-300" @click="sortBy('type')">Type {{ sortIcon('type') }}</th>
              <th class="cursor-pointer px-4 py-3 hover:text-cyan-300" @click="sortBy('scope')">Scope {{ sortIcon('scope') }}</th>
              <th class="px-4 py-3">Providers</th>
              <th class="cursor-pointer px-4 py-3 hover:text-cyan-300" @click="sortBy('first_seen')">First seen {{ sortIcon('first_seen') }}</th>
              <th class="cursor-pointer px-4 py-3 hover:text-cyan-300" @click="sortBy('last_seen')">Last seen {{ sortIcon('last_seen') }}</th>
              <th class="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr
              v-for="asset in rows"
              :key="asset.id"
              class="row-hover cursor-pointer"
              @click="$router.push(`/assets/${asset.id}`)"
            >
              <td class="max-w-[280px] truncate px-4 py-3 font-mono text-[13px] text-gray-200">{{ asset.display_value || asset.canonical_value }}</td>
              <td class="px-4 py-3 text-xs text-gray-400">{{ assetTypeLabel(asset.asset_type) }}</td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', SCOPE_STATUS_CLASSES[asset.scope_status] || '']">
                  {{ scopeStatusLabel(asset.scope_status) }}
                </span>
              </td>
              <td class="max-w-[160px] truncate px-4 py-3 font-mono text-[11px] text-gray-500">{{ (asset.providers || []).join(', ') || '—' }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ formatDateTime(asset.first_seen) }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(asset.last_seen) }}</td>
              <td class="px-4 py-3 font-mono text-[11px]" :class="asset.status === 'ACTIVE' ? 'text-emerald-400' : 'text-gray-500'">
                {{ asset.status }}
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
import {
  ASSET_TYPE_LABELS,
  SCOPE_STATUS_CLASSES,
  SCOPE_STATUS_LABELS,
  assetTypeLabel,
  formatDateTime,
  scopeStatusLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const filters = reactive({ q: '', type: '', scope: '', status: '', program: '' })
const page = ref(1)
const sort = ref('last_seen')
const direction = ref('desc')

const { data, error, loading, load } = useApi(() =>
  api.assets({
    page: page.value,
    per_page: 25,
    sort: sort.value,
    direction: direction.value,
    q: filters.q || undefined,
    type: filters.type || undefined,
    scope: filters.scope || undefined,
    status: filters.status || undefined,
    program: filters.program || undefined,
  }),
)

const programsRequest = useApi(() => api.programs({ per_page: 100 }))
const programs = computed(() => programsRequest.data.value?.data ?? [])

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

function sortBy(key) {
  if (sort.value === key) {
    direction.value = direction.value === 'asc' ? 'desc' : 'asc'
  } else {
    sort.value = key
    direction.value = 'desc'
  }
  load()
}

function sortIcon(key) {
  if (sort.value !== key) return ''
  return direction.value === 'asc' ? '↑' : '↓'
}

function exportData(kind) {
  const items = rows.value
  if (!items.length) return

  let blob
  if (kind === 'json') {
    blob = new Blob([JSON.stringify(items, null, 2)], { type: 'application/json' })
  } else {
    const columns = ['id', 'asset_type', 'canonical_value', 'scope_status', 'status', 'confidence', 'first_seen', 'last_seen']
    const escape = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`
    const lines = [columns.join(',')]
    for (const item of items) {
      lines.push(columns.map((column) => escape(column === 'providers' ? (item[column] || []).join(';') : item[column])).join(','))
    }
    blob = new Blob([lines.join('\n')], { type: 'text/csv' })
  }

  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `watch-tower-assets-page${page.value}.${kind}`
  anchor.click()
  URL.revokeObjectURL(url)
}
</script>
