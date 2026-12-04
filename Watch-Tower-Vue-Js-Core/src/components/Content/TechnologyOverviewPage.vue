<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      title="Technology Overview"
      subtitle="Fingerprinted technologies across authorized assets: categories, versions, confidence and conservative exposure signals."
    >
      <template #actions>
        <RouterLink to="/technology/inventory" class="btn-ghost text-xs">Inventory</RouterLink>
        <RouterLink to="/technology/changes" class="btn-ghost text-xs">Changes</RouterLink>
        <RouterLink to="/technology/exposure" class="btn-ghost text-xs">Exposure</RouterLink>
        <RouterLink to="/technology/jobs" class="btn-ghost text-xs">Fingerprint jobs</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="stats">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
          <StatCard label="Catalog entries" :value="stats.catalog_total" accent="cyan" hint="distinct technologies" />
          <StatCard label="Observations" :value="stats.observations_total" accent="cyan" hint="asset × technology" />
          <StatCard label="With version" :value="stats.with_version" accent="green" hint="explicit evidence only" />
          <StatCard label="Signatures" :value="stats.signatures_enabled" accent="yellow" hint="enabled rules" />
          <StatCard label="Events" :value="eventStats?.total ?? 0" accent="yellow" hint="all time" />
          <StatCard label="Events (24h)" :value="eventStats?.last_24h ?? 0" accent="red" hint="last day" />
        </div>

        <div class="mt-8 grid gap-6 lg:grid-cols-3">
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Observations by category</h2>
            <div v-if="categoryRows.length" class="space-y-3">
              <div v-for="row in categoryRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span class="text-gray-300">{{ techCategoryLabel(row.key) }}</span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full bg-cyan-400/60" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No observations yet. Run the collector or queue a fingerprint job.</p>
          </section>

          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Top technologies</h2>
            <div v-if="topRows.length" class="space-y-3">
              <div v-for="row in topRows" :key="row.technology">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <RouterLink :to="`/technology/catalog/${encodeURIComponent(row.technology)}`" class="text-gray-300 hover:text-cyan-300">
                    {{ row.technology }}
                  </RouterLink>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.observations) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full bg-emerald-400/60" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">Nothing fingerprinted yet.</p>
          </section>

          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Exposure labels</h2>
            <p class="mb-3 text-[11px] text-gray-600">
              Conservative review signals — never confirmed vulnerabilities.
            </p>
            <div v-if="exposureRows.length" class="space-y-2">
              <RouterLink
                v-for="row in exposureRows" :key="row.key" :to="`/technology/exposure?label=${row.key}`"
                class="flex items-center justify-between rounded-lg border border-white/[0.06] px-3 py-2 text-xs hover:border-cyan-400/30"
              >
                <span :class="['rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', TECH_EXPOSURE_CLASSES[row.key] || '']">
                  {{ techExposureLabel(row.key) }}
                </span>
                <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
              </RouterLink>
            </div>
            <p v-else class="text-sm text-gray-500">No exposure labels assigned.</p>
          </section>
        </div>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Provider health</h2>
            <ul v-if="providerRows.length" class="divide-y divide-white/[0.05]">
              <li v-for="provider in providerRows" :key="provider.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
                <div class="min-w-0">
                  <p class="truncate font-mono text-[12px] text-gray-300">{{ provider.provider }} <span class="text-gray-600">v{{ provider.version }}</span></p>
                  <p class="truncate font-mono text-[11px] text-gray-600">{{ provider.detail || 'operational' }}</p>
                </div>
                <span
                  class="shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
                  :class="provider.available ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300' : 'border-red-400/30 bg-red-400/10 text-red-300'"
                >
                  {{ provider.available ? 'healthy' : `failing ×${provider.consecutive_failures}` }}
                </span>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No provider runs recorded yet.</p>
          </section>

          <section class="panel p-6">
            <div class="mb-4 flex items-center justify-between">
              <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent changes</h2>
              <RouterLink to="/technology/changes" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">full timeline →</RouterLink>
            </div>
            <ul v-if="recentEvents.length" class="divide-y divide-white/[0.05]">
              <li v-for="event in recentEvents" :key="event.id" class="flex items-center justify-between gap-4 py-2.5">
                <div class="min-w-0">
                  <p class="truncate text-sm text-gray-200">
                    {{ techEventLabel(event.event_type) }}
                    <span class="text-gray-500">— {{ event.technology }}</span>
                  </p>
                  <p class="truncate font-mono text-[11px] text-gray-600">{{ event.hostname || '—' }}</p>
                </div>
                <div class="flex shrink-0 items-center gap-2">
                  <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">
                    {{ event.priority }}
                  </span>
                  <span class="font-mono text-[11px] text-gray-600">{{ timeAgo(event.created_at) }}</span>
                </div>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No technology events yet.</p>
          </section>
        </div>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  SCOPE_PRIORITY_CLASSES,
  TECH_EXPOSURE_CLASSES,
  formatNumber,
  techCategoryLabel,
  techEventLabel,
  techExposureLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() =>
  Promise.all([
    api.technologyStatistics(),
    api.technologyEventStatistics(),
    api.technologyProviders(),
    api.technologyEvents({ per_page: 8 }),
  ]),
)

const stats = computed(() => data.value?.[0]?.data ?? null)
const eventStats = computed(() => data.value?.[1]?.data ?? null)
const providerRows = computed(() => data.value?.[2]?.data ?? [])
const recentEvents = computed(() => data.value?.[3]?.data ?? [])

function toRows(map) {
  const entries = Object.entries(map || {})
  const max = Math.max(1, ...entries.map(([, count]) => count))
  return entries
    .map(([key, count]) => ({ key, count, percent: Math.round((count / max) * 100) }))
    .sort((a, b) => b.count - a.count)
}

const categoryRows = computed(() => toRows(stats.value?.by_category))
const exposureRows = computed(() => toRows(stats.value?.by_exposure_label))
const topRows = computed(() => {
  const rows = stats.value?.top_technologies ?? []
  const max = Math.max(1, ...rows.map((row) => row.observations))
  return rows.map((row) => ({ ...row, percent: Math.round((row.observations / max) * 100) }))
})
</script>
