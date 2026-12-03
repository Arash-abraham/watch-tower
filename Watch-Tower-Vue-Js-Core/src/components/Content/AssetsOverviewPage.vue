<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Asset Overview"
      subtitle="Unified inventory of domains, subdomains, IPs, ASNs, certificates and technologies discovered for authorized programs."
    >
      <template #actions>
        <RouterLink to="/assets/inventory" class="btn-ghost text-xs">Inventory</RouterLink>
        <RouterLink to="/assets/jobs" class="btn-ghost text-xs">Discovery jobs</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="stats">
        <!-- KPIs -->
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
          <StatCard label="Total assets" :value="stats.total_assets" accent="cyan" hint="all types" />
          <StatCard label="Active" :value="stats.active_assets" accent="green" hint="currently observed" />
          <StatCard label="New (24h)" :value="stats.new_24h" accent="yellow" hint="first seen last day" />
          <StatCard label="In scope" :value="stats.in_scope" accent="green" hint="direct rule match" />
          <StatCard label="Out of scope" :value="stats.out_of_scope" accent="red" hint="excluded by rules" />
          <StatCard label="Unknown" :value="stats.unknown" accent="blue" hint="no rule matched" />
        </div>

        <div class="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">
          <StatCard label="Domains" :value="stats.unique_domains" accent="cyan" hint="domains + subdomains" />
          <StatCard label="IP addresses" :value="stats.unique_ips" accent="cyan" hint="IPv4 + IPv6" />
          <StatCard label="ASNs" :value="stats.unique_asns" accent="cyan" hint="autonomous systems" />
          <StatCard label="Certificates" :value="stats.certificates" accent="cyan" hint="deduplicated by identity" />
          <StatCard label="Technologies" :value="stats.technologies" accent="cyan" hint="passive observations" />
        </div>

        <div class="mt-8 grid gap-6 lg:grid-cols-2">
          <!-- Type distribution -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Asset type distribution</h2>
            <div v-if="typeRows.length" class="space-y-3">
              <div v-for="row in typeRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span class="text-gray-300">{{ row.label }}</span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full bg-cyan-400/60" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No assets yet. Run a discovery job to populate the inventory.</p>
          </section>

          <!-- Scope distribution -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Scope distribution</h2>
            <div v-if="scopeRows.length" class="space-y-3">
              <div v-for="row in scopeRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span :class="['rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', SCOPE_STATUS_CLASSES[row.key] || '']">
                    {{ row.label }}
                  </span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full" :class="scopeBar(row.key)" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No classified assets yet.</p>
          </section>
        </div>

        <!-- Recent events -->
        <section class="panel mt-6 p-6">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent asset events</h2>
            <span v-if="eventStats" class="font-mono text-[11px] text-gray-600">
              {{ formatNumber(eventStats.last_24h) }} events in 24h · {{ formatNumber(eventStats.last_7d) }} in 7d
            </span>
          </div>
          <ul v-if="recentEvents.length" class="divide-y divide-white/[0.05]">
            <li v-for="event in recentEvents" :key="event.id" class="flex items-center justify-between gap-4 py-2.5">
              <div class="min-w-0">
                <p class="truncate text-sm text-gray-200">{{ assetEventLabel(event.event_type) }}</p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ event.source || 'engine' }}
                  <RouterLink v-if="event.asset_id" :to="`/assets/${event.asset_id}`" class="text-cyan-400/80 hover:text-cyan-300">
                    · view asset
                  </RouterLink>
                </p>
              </div>
              <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ timeAgo(event.timestamp) }}</span>
            </li>
          </ul>
          <p v-else class="text-sm text-gray-500">No events recorded yet.</p>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  ASSET_TYPE_LABELS,
  SCOPE_STATUS_CLASSES,
  SCOPE_STATUS_LABELS,
  assetEventLabel,
  formatNumber,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() =>
  Promise.all([api.assetStatistics(), api.assetEventStatistics()]),
)

const stats = computed(() => data.value?.[0]?.data ?? null)
const eventStats = computed(() => data.value?.[1]?.data ?? null)
const recentEvents = computed(() => stats.value?.recent_events ?? [])

function toRows(map, labels) {
  const entries = Object.entries(map || {})
  const max = Math.max(1, ...entries.map(([, count]) => count))
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([key, count]) => ({
      key,
      count,
      label: labels[key] || key,
      percent: Math.max(2, Math.round((count / max) * 100)),
    }))
}

const typeRows = computed(() => toRows(stats.value?.by_type, ASSET_TYPE_LABELS))
const scopeRows = computed(() => toRows(stats.value?.by_scope, SCOPE_STATUS_LABELS))

function scopeBar(key) {
  return {
    IN_SCOPE: 'bg-emerald-400/70',
    OUT_OF_SCOPE: 'bg-red-400/70',
    UNKNOWN: 'bg-gray-400/50',
    PENDING_REVIEW: 'bg-amber-400/70',
    CONFLICT: 'bg-fuchsia-400/70',
  }[key] || 'bg-cyan-400/60'
}
</script>
