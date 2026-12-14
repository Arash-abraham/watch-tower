<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART RECONNAISSANCE"
      title="Recon Overview"
      subtitle="Authorized, scope-gated reconnaissance automation. Every run is authorized per target, bounded by policy, and auditable."
    >
      <template #actions>
        <RouterLink to="/recon/workflows" class="btn-ghost text-xs">Workflows</RouterLink>
        <RouterLink to="/recon/runs" class="btn-ghost text-xs">Runs</RouterLink>
        <RouterLink to="/recon/settings" class="btn-ghost text-xs">Settings</RouterLink>
      </template>
    </PageHeader>

    <!-- Kill switch banner -->
    <div v-if="overview?.kill_switch" class="mb-6 flex items-center gap-3 rounded-xl border border-red-500/40 bg-red-500/10 px-5 py-4">
      <span class="h-2.5 w-2.5 rounded-full bg-red-500" />
      <div class="text-sm">
        <p class="font-semibold text-red-300">The recon kill switch is ENGAGED</p>
        <p class="text-red-300/80">New runs cannot be created or claimed. Disengage it under Recon → Settings when it is safe to resume.</p>
      </div>
    </div>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="overview">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Workflows" :value="overview.totals.workflows" accent="cyan" hint="enabled catalog" />
          <StatCard label="Active runs" :value="overview.totals.active_runs" accent="yellow" hint="pending · queued · running" />
          <StatCard label="Success rate" :value="successRate" accent="green" hint="finished runs" />
          <StatCard label="Discovered assets" :value="formatNumber(overview.totals.discovered_assets)" accent="cyan" hint="all workflow runs" />
        </div>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <!-- Runs by status -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Runs by status</h2>
            <div class="space-y-2.5">
              <div v-for="(count, status) in overview.by_status" :key="status" class="flex items-center gap-3">
                <span :class="['w-44 shrink-0 truncate rounded-full border px-2 py-0.5 text-center font-mono text-[10px] uppercase tracking-wider', RUN_STATUS_CLASSES[status] || '']">{{ status }}</span>
                <div class="h-2 grow rounded-full bg-white/5">
                  <div class="h-2 rounded-full bg-cyan-400/60" :style="{ width: barWidth(count, overview.by_status) }" />
                </div>
                <span class="w-10 shrink-0 text-right font-mono text-xs text-gray-400">{{ count }}</span>
              </div>
            </div>
            <div class="mt-4 grid grid-cols-2 gap-3 text-[11px] text-gray-500">
              <p>Tools installed: <span class="font-mono text-gray-300">{{ overview.totals.tools_installed }} / {{ overview.totals.tools_tracked }}</span></p>
              <p>Discovered endpoints: <span class="font-mono text-gray-300">{{ formatNumber(overview.totals.discovered_endpoints) }}</span></p>
            </div>
          </section>

          <!-- Recent discoveries -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent discovery events</h2>
            <ul v-if="(overview.recent_discoveries || []).length" class="divide-y divide-white/[0.05]">
              <li v-for="event in overview.recent_discoveries" :key="event.id" class="py-2.5 text-sm">
                <p class="truncate text-gray-200">{{ event.event_type }}</p>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ event.target || '—' }} · {{ timeAgo(event.occurred_at) }}
                </p>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No recon-published events yet. Discoveries appear here once a workflow executes.</p>
          </section>
        </div>

        <!-- Recent runs -->
        <section class="panel mt-6 p-6">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent runs</h2>
            <RouterLink to="/recon/runs" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">all runs →</RouterLink>
          </div>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[720px] text-left text-sm">
              <thead>
                <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
                  <th class="px-3 py-2">Workflow</th>
                  <th class="px-3 py-2">Status</th>
                  <th class="px-3 py-2">Targets</th>
                  <th class="px-3 py-2">Discovered</th>
                  <th class="px-3 py-2">Created</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-white/[0.04]">
                <tr v-for="run in overview.recent_runs" :key="run.id" class="row-hover">
                  <td class="max-w-[260px] truncate px-3 py-2.5 text-gray-200">
                    <RouterLink :to="`/recon/runs/${run.id}`" class="hover:text-cyan-300">{{ run.workflow_name || run.workflow_key }}</RouterLink>
                  </td>
                  <td class="px-3 py-2.5">
                    <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', RUN_STATUS_CLASSES[run.status] || '']">{{ run.status }}</span>
                  </td>
                  <td class="px-3 py-2.5 font-mono text-xs text-gray-400">{{ run.succeeded_targets }}/{{ run.target_count }}</td>
                  <td class="px-3 py-2.5 font-mono text-xs text-gray-400">{{ run.discovered_assets }}</td>
                  <td class="whitespace-nowrap px-3 py-2.5 text-xs text-gray-500">{{ timeAgo(run.created_at) }}</td>
                </tr>
                <tr v-if="!overview.recent_runs?.length">
                  <td colspan="5" class="px-3 py-6 text-center text-sm text-gray-500">No runs yet. Enqueue one from the workflow catalog.</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <p class="mt-6 font-mono text-[10px] leading-relaxed text-gray-600">
          Recon only ever touches IN_SCOPE assets, every hop is scope-authorized, template-based checks require an explicit policy opt-in,
          and every decision is written to the audit log. Nothing here grants authorization — scope rules do.
        </p>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { RUN_STATUS_CLASSES, formatNumber, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() => api.reconOverview(),
  { refreshInterval: 30000 })

const overview = computed(() => data.value?.data ?? data.value ?? null)
const successRate = computed(() => {
  const rate = overview.value?.totals?.success_rate
  return rate == null ? '—' : `${Math.round(rate * 100)}%`
})

function barWidth(count, map) {
  const max = Math.max(...Object.values(map || {}), 1)
  return `${Math.max(4, Math.round((count / max) * 100))}%`
}
</script>
