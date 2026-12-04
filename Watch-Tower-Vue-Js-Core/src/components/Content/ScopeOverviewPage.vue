<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Overview"
      subtitle="Versioned program scope monitoring: rule changes, expansions, restrictions and conflicts detected by the collector."
    >
      <template #actions>
        <RouterLink to="/scope/timeline" class="btn-ghost text-xs">Timeline</RouterLink>
        <RouterLink to="/scope/rules" class="btn-ghost text-xs">Rules explorer</RouterLink>
        <RouterLink to="/scope/conflicts" class="btn-ghost text-xs">Conflicts</RouterLink>
        <RouterLink to="/scope/collection" class="btn-ghost text-xs">Collection health</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="changeStats">
        <!-- KPIs -->
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
          <StatCard label="Scope events" :value="changeStats.total" accent="cyan" hint="all time" />
          <StatCard label="Events (24h)" :value="changeStats.last_24h" accent="yellow" hint="last day" />
          <StatCard label="Events (7d)" :value="changeStats.last_7d" accent="yellow" hint="last week" />
          <StatCard label="Active rules" :value="ruleStats?.active ?? 0" accent="green" hint="across all programs" />
          <StatCard label="Exclusions" :value="ruleStats?.exclude ?? 0" accent="red" hint="active out-of-scope rules" />
          <StatCard label="Invalid rules" :value="ruleStats?.invalid ?? 0" accent="red" hint="kept, never matched" />
        </div>

        <div class="mt-8 grid gap-6 lg:grid-cols-3">
          <!-- Events by priority -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Events by priority</h2>
            <div v-if="priorityRows.length" class="space-y-3">
              <div v-for="row in priorityRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span :class="['rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[row.key] || '']">
                    {{ row.key }}
                  </span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full bg-cyan-400/60" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No scope events yet.</p>
          </section>

          <!-- Events by impact -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Expansion vs restriction</h2>
            <div v-if="impactRows.length" class="space-y-3">
              <div v-for="row in impactRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span :class="['rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', SCOPE_IMPACT_CLASSES[row.key] || '']">
                    {{ row.key }}
                  </span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full" :class="impactBar(row.key)" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No classified changes yet.</p>
          </section>

          <!-- Rule types -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Active rules by type</h2>
            <div v-if="ruleTypeRows.length" class="space-y-3">
              <div v-for="row in ruleTypeRows" :key="row.key">
                <div class="mb-1 flex items-center justify-between text-xs">
                  <span class="text-gray-300">{{ scopeRuleTypeLabel(row.key) }}</span>
                  <span class="font-mono text-gray-500">{{ formatNumber(row.count) }}</span>
                </div>
                <div class="h-1.5 overflow-hidden rounded-full bg-white/5">
                  <div class="h-full rounded-full bg-emerald-400/60" :style="{ width: row.percent + '%' }"></div>
                </div>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No normalized rules yet. Run the collector first.</p>
          </section>
        </div>

        <!-- Event types -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Event types</h2>
          <div v-if="typeRows.length" class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            <div v-for="row in typeRows" :key="row.key" class="flex items-center justify-between rounded-lg border border-white/[0.06] px-3 py-2 text-xs">
              <span class="text-gray-300">{{ scopeEventLabel(row.key) }}</span>
              <span class="font-mono text-gray-500">
                {{ formatNumber(row.total) }} <span class="text-gray-600">· {{ formatNumber(row.last_24h) }} / 24h</span>
              </span>
            </div>
          </div>
          <p v-else class="text-sm text-gray-500">No events recorded yet.</p>
        </section>

        <!-- Recent high-priority changes -->
        <section class="panel mt-6 p-6">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Highest-priority recent changes</h2>
            <RouterLink to="/scope/timeline" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">full timeline →</RouterLink>
          </div>
          <ul v-if="recentChanges.length" class="divide-y divide-white/[0.05]">
            <li v-for="event in recentChanges" :key="event.id" class="flex items-center justify-between gap-4 py-2.5">
              <div class="min-w-0">
                <RouterLink :to="`/scope/changes/${event.id}`" class="truncate text-sm text-gray-200 hover:text-cyan-300">
                  {{ scopeEventLabel(event.event_type) }}
                  <span class="text-gray-500">— {{ event.program_name || event.slug || event.source }}</span>
                </RouterLink>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  score {{ event.priority_score }} · v{{ event.old_version ?? '—' }} → v{{ event.new_version ?? '—' }}
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">
                  {{ event.priority }}
                </span>
                <span class="font-mono text-[11px] text-gray-600">{{ timeAgo(event.detected_at) }}</span>
              </div>
            </li>
          </ul>
          <p v-else class="text-sm text-gray-500">No scope changes detected yet. The collector records one event per detected rule change.</p>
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
  SCOPE_IMPACT_CLASSES,
  SCOPE_PRIORITY_CLASSES,
  formatNumber,
  scopeEventLabel,
  scopeRuleTypeLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() =>
  Promise.all([
    api.scopeChangeStatistics(),
    api.scopeRuleStatistics(),
    api.scopeChanges({ per_page: 8, sort: 'priority' }),
  ]),
)

const changeStats = computed(() => data.value?.[0]?.data ?? null)
const ruleStats = computed(() => data.value?.[1]?.data ?? null)
const recentChanges = computed(() => data.value?.[2]?.data ?? [])

function toRows(map) {
  const entries = Object.entries(map || {})
  const max = Math.max(1, ...entries.map(([, count]) => (typeof count === 'object' ? count.total : count)))
  return entries
    .map(([key, count]) => {
      const value = typeof count === 'object' ? count.total : count
      return { key, count: value, percent: Math.round((value / max) * 100), ...(typeof count === 'object' ? count : {}) }
    })
    .sort((a, b) => b.count - a.count)
}

const priorityRows = computed(() => toRows(changeStats.value?.by_priority))
const impactRows = computed(() => toRows(changeStats.value?.by_impact))
const ruleTypeRows = computed(() => toRows(ruleStats.value?.by_type))
const typeRows = computed(() =>
  Object.entries(changeStats.value?.by_type || {})
    .map(([key, value]) => ({ key, ...value }))
    .sort((a, b) => b.total - a.total),
)

function impactBar(key) {
  if (key === 'EXPANSION') return 'bg-emerald-400/60'
  if (key === 'RESTRICTION') return 'bg-red-400/60'
  return 'bg-gray-400/40'
}
</script>
