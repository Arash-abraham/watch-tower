<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART INTELLIGENCE"
      title="Intelligence Overview"
      subtitle="Cross-module change detection: every asset, scope and technology event normalized, correlated and ranked by explainable investigation priority."
    >
      <template #actions>
        <RouterLink to="/intel/feed" class="btn-ghost text-xs">Event feed</RouterLink>
        <RouterLink to="/intel/incidents" class="btn-ghost text-xs">Incidents</RouterLink>
        <RouterLink to="/intel/settings" class="btn-ghost text-xs">Settings</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="overview">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Open incidents" :value="overview.incidents_open" accent="cyan" hint="need review" />
          <StatCard label="Critical" :value="overview.incidents_critical" accent="red" hint="open, score ≥ 80" />
          <StatCard label="High" :value="overview.incidents_high" accent="yellow" hint="open, score ≥ 60" />
          <StatCard label="Events (24h)" :value="overview.events_24h" accent="green" hint="normalized signals" />
        </div>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <!-- Open incidents by priority -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Open incidents by priority</h2>
            <div v-if="Object.keys(overview.open_by_priority || {}).length" class="space-y-2.5">
              <div v-for="(count, priority) in overview.open_by_priority" :key="priority" class="flex items-center gap-3">
                <span :class="['w-24 shrink-0 rounded-full border px-2 py-0.5 text-center font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[priority] || '']">{{ priority }}</span>
                <div class="h-2 grow rounded-full bg-white/5">
                  <div class="h-2 rounded-full bg-cyan-400/60" :style="{ width: barWidth(count, overview.open_by_priority) }" />
                </div>
                <span class="w-10 shrink-0 text-right font-mono text-xs text-gray-400">{{ count }}</span>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No open incidents. Quiet is also intelligence.</p>
          </section>

          <!-- Events by category -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Events by category (7 days)</h2>
            <div v-if="Object.keys(overview.events_7d_by_category || {}).length" class="space-y-2.5">
              <div v-for="(count, category) in overview.events_7d_by_category" :key="category" class="flex items-center gap-3">
                <span class="w-44 shrink-0 truncate text-xs text-gray-400">{{ intelCategoryLabel(category) }}</span>
                <div class="h-2 grow rounded-full bg-white/5">
                  <div class="h-2 rounded-full bg-emerald-400/60" :style="{ width: barWidth(count, overview.events_7d_by_category) }" />
                </div>
                <span class="w-10 shrink-0 text-right font-mono text-xs text-gray-400">{{ count }}</span>
              </div>
            </div>
            <p v-else class="text-sm text-gray-500">No normalized events in the last 7 days.</p>
          </section>
        </div>

        <!-- Pipeline health -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Pipeline</h2>
          <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div><p class="font-mono text-2xl text-gray-200">{{ overview.events_total }}</p><p class="text-[11px] text-gray-500">canonical events</p></div>
            <div><p class="font-mono text-2xl text-gray-200">{{ overview.noise_filtered }}</p><p class="text-[11px] text-gray-500">noise-filtered (auditable, reversible)</p></div>
            <div><p class="font-mono text-2xl text-gray-200">{{ overview.dead_letters }}</p><p class="text-[11px] text-gray-500">dead letters</p></div>
            <div><p class="font-mono text-2xl text-gray-200">{{ overview.incidents_total }}</p><p class="text-[11px] text-gray-500">incidents all time</p></div>
          </div>
        </section>

        <!-- Top incidents -->
        <section class="panel mt-6 p-6">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Highest-priority open incidents</h2>
            <RouterLink to="/intel/incidents" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">all incidents →</RouterLink>
          </div>
          <ul v-if="(overview.recent_incidents || []).length" class="divide-y divide-white/[0.05]">
            <li v-for="incident in overview.recent_incidents" :key="incident.id" class="py-2.5">
              <RouterLink :to="`/intel/incidents/${incident.id}`" class="flex items-center justify-between gap-3 text-sm row-hover rounded-lg px-2 py-1">
                <div class="flex min-w-0 items-center gap-3">
                  <span :class="['shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[incident.priority] || '']">{{ incident.priority }}</span>
                  <div class="min-w-0">
                    <p class="truncate text-gray-200">{{ incident.title }}</p>
                    <p class="truncate font-mono text-[11px] text-gray-600">{{ intelCategoryLabel(incident.category) }} · {{ incident.event_count }} event(s) · {{ incidentStatusLabel(incident.status) }}</p>
                  </div>
                </div>
                <div class="shrink-0 text-right">
                  <p class="font-mono text-sm text-gray-300">{{ Math.round(incident.priority_score) }}/100</p>
                  <p class="font-mono text-[10px] text-gray-600">{{ timeAgo(incident.last_seen) }}</p>
                </div>
              </RouterLink>
            </li>
          </ul>
          <p v-else class="text-sm text-gray-500">No open incidents right now.</p>
          <p class="mt-4 font-mono text-[10px] text-gray-600">Scores rank investigation effort — they are not exploitability and never grant authorization.</p>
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
  SCOPE_PRIORITY_CLASSES,
  incidentStatusLabel,
  intelCategoryLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() => api.intelligenceOverview(),
  { refreshInterval: 30000 })
const overview = computed(() => data.value?.data ?? null)

function barWidth(count, map) {
  const max = Math.max(...Object.values(map || {}), 1)
  return `${Math.max(4, Math.round((count / max) * 100))}%`
}
</script>
