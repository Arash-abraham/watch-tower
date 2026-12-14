<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Technology Intelligence"
      subtitle="Passive technology observations with category, version evidence and confidence. Never based on active fingerprinting."
    />

    <div class="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <input v-model.trim="filters.q" class="field lg:col-span-2" placeholder="Search technology name…" @keyup.enter="applyFilters" />
      <select v-model="filters.category" class="field" @change="applyFilters">
        <option value="">All categories</option>
        <option v-for="category in CATEGORIES" :key="category" :value="category">{{ category }}</option>
      </select>
      <button class="btn-ghost text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No technology observations yet."
      empty-hint="Technology intelligence is derived from authorized passive observations only."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[760px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Technology</th>
              <th class="px-4 py-3">Category</th>
              <th class="px-4 py-3">Version</th>
              <th class="px-4 py-3">Detection</th>
              <th class="px-4 py-3">Confidence</th>
              <th class="px-4 py-3">Asset</th>
              <th class="px-4 py-3">Last seen</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="tech in rows" :key="tech.id" class="row-hover">
              <td class="px-4 py-3 font-mono text-[12px] text-gray-200">{{ tech.name }}</td>
              <td class="px-4 py-3 text-xs text-gray-400">{{ tech.category || 'Other' }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-400">{{ tech.version || '—' }}</td>
              <td class="max-w-[200px] truncate px-4 py-3 font-mono text-[11px] text-gray-500">{{ tech.detection_method || 'passive' }}</td>
              <td class="px-4 py-3">
                <div class="flex items-center gap-2">
                  <div class="h-1.5 w-16 overflow-hidden rounded-full bg-white/5">
                    <div class="h-full rounded-full bg-cyan-400/70" :style="{ width: Math.round((tech.confidence || 0) * 100) + '%' }"></div>
                  </div>
                  <span class="font-mono text-[11px] text-gray-500">{{ Math.round((tech.confidence || 0) * 100) }}%</span>
                </div>
              </td>
              <td class="px-4 py-3">
                <RouterLink v-if="tech.asset_id" :to="`/assets/${tech.asset_id}`" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">
                  view asset
                </RouterLink>
                <span v-else class="text-gray-600">—</span>
              </td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(tech.last_seen) }}</td>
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
import { timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const CATEGORIES = [
  'Web Server', 'Backend Framework', 'Frontend Framework', 'CMS', 'JavaScript Library',
  'CDN', 'WAF', 'Cloud Provider', 'API Technology', 'Authentication Technology', 'Other',
]

const filters = reactive({ q: '', category: '' })
const page = ref(1)

const { data, error, loading, load } = useApi(() =>
  api.technologies({
    page: page.value,
    per_page: 25,
    q: filters.q || undefined,
    category: filters.category || undefined,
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
</script>
