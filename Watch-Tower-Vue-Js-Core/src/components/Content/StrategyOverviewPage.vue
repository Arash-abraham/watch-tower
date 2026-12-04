<template>
  <div class="container-page py-10">
    <PageHeader
      badge="PROGRAM INTELLIGENCE"
      title="Bounty Strategy"
      subtitle="Evidence-backed research prioritization for bug bounty programs. Recommendations are review leads, authorization always comes from Module 02 scope rules, and scores rank research value — never vulnerability probability."
    >
      <template #actions>
        <RouterLink to="/strategy/recommendations" class="btn-ghost text-xs">Recommendations</RouterLink>
        <RouterLink to="/strategy/plans" class="btn-ghost text-xs">Research plans</RouterLink>
        <RouterLink to="/strategy/compare" class="btn-ghost text-xs">Compare</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="overview">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Profiles" :value="overview.profiles" accent="cyan" hint="programs analyzed" />
          <StatCard label="Open recommendations" :value="overview.recommendation_summary?.open" accent="yellow" hint="awaiting review" />
          <StatCard label="Active plans" :value="overview.active_plans" accent="green" hint="draft · ready · in progress" />
          <StatCard label="KEV advisories" :value="overview.kev_advisories" accent="red" hint="CISA known-exploited feeds" />
        </div>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <!-- Open recommendations by category -->
          <section class="panel p-6">
            <div class="mb-4 flex items-center justify-between">
              <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Open recommendations by category</h2>
              <RouterLink to="/strategy/recommendations" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">all →</RouterLink>
            </div>
            <div class="space-y-2.5">
              <div v-for="(count, category) in overview.recommendation_summary?.by_category || {}" :key="category" class="flex items-center gap-3">
                <span class="w-48 shrink-0 truncate rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 text-center font-mono text-[10px] uppercase tracking-wider text-gray-300">{{ recCategoryLabel(category) }}</span>
                <div class="h-2 grow rounded-full bg-white/5">
                  <div class="h-2 rounded-full bg-amber-400/60" :style="{ width: barWidth(count, overview.recommendation_summary?.by_category) }" />
                </div>
                <span class="w-8 shrink-0 text-right font-mono text-xs text-gray-400">{{ count }}</span>
              </div>
              <p v-if="!Object.keys(overview.recommendation_summary?.by_category || {}).length" class="text-sm text-gray-500">
                No open recommendations. Recommendations appear after a program intelligence sync detects meaningful change.
              </p>
            </div>
          </section>

          <!-- Advisory intelligence -->
          <section class="panel p-6">
            <div class="mb-4 flex items-center justify-between">
              <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Advisory intelligence</h2>
              <RouterLink to="/strategy/advisories" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">all →</RouterLink>
            </div>
            <div class="grid grid-cols-2 gap-4 text-sm">
              <div class="rounded-xl border border-white/[0.06] bg-white/[0.02] p-4">
                <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">Advisories tracked</p>
                <p class="kpi mt-2 text-2xl text-gray-100">{{ formatNumber(overview.advisories_tracked) }}</p>
              </div>
              <div class="rounded-xl border border-red-400/10 bg-red-400/[0.03] p-4">
                <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-red-400/70">CISA KEV listed</p>
                <p class="kpi mt-2 text-2xl text-red-300">{{ formatNumber(overview.kev_advisories) }}</p>
              </div>
            </div>
            <p class="mt-4 text-[11px] leading-relaxed text-gray-600">
              Advisory records are signals for manual review. Applicability requires version evidence; exploitability is never asserted.
            </p>
            <div class="mt-3 font-mono text-[11px] text-gray-500">
              Completed plans: <span class="text-gray-300">{{ formatNumber(overview.completed_plans) }}</span> · Accepted recommendations: <span class="text-gray-300">{{ formatNumber(overview.recommendation_summary?.accepted) }}</span>
            </div>
          </section>
        </div>

        <!-- Top research priorities -->
        <section class="panel mt-6 p-6">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Top research priorities</h2>
            <RouterLink to="/strategy/compare" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">compare →</RouterLink>
          </div>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[720px] text-left text-sm">
              <thead>
                <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
                  <th class="px-3 py-2">Program</th>
                  <th class="px-3 py-2">Source</th>
                  <th class="px-3 py-2">Band</th>
                  <th class="px-3 py-2 text-right">Priority</th>
                  <th class="px-3 py-2 text-right">Confidence</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-white/[0.04]">
                <tr v-for="row in overview.top_priority_programs || []" :key="row.program_id" class="row-hover">
                  <td class="max-w-[280px] truncate px-3 py-2.5">
                    <RouterLink :to="`/strategy/programs/${row.program_id}`" class="text-gray-200 hover:text-cyan-300">{{ row.program_name }}</RouterLink>
                  </td>
                  <td class="px-3 py-2.5 font-mono text-xs text-gray-400">{{ sourceLabel(row.source) }}</td>
                  <td class="px-3 py-2.5">
                    <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', PRIORITY_BAND_CLASSES[row.category] || '']">{{ priorityBandLabel(row.category) }}</span>
                  </td>
                  <td class="px-3 py-2.5 text-right font-mono text-xs text-gray-300">{{ formatScore(row.total) }}</td>
                  <td class="px-3 py-2.5 text-right font-mono text-xs text-gray-400">{{ formatConfidence(row.confidence) }}</td>
                </tr>
                <tr v-if="!(overview.top_priority_programs || []).length">
                  <td colspan="5" class="px-3 py-6 text-center text-sm text-gray-500">
                    No priority scores yet. Run a program intelligence sync to compute them.
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <p class="mt-6 font-mono text-[10px] leading-relaxed text-gray-600">
          Research priority is a relative ranking built from stored, public evidence — scope changes, technology intelligence, coverage gaps, advertised rewards. It is not a probability of finding, qualifying, or being paid for a vulnerability, and it never grants scope authorization.
        </p>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  PRIORITY_BAND_CLASSES, formatNumber, priorityBandLabel, recCategoryLabel, sourceLabel,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const { data, error, loading, load } = useApi(() => api.programIntelligenceOverview(),
  { refreshInterval: 60000 })

const overview = computed(() => data.value?.data ?? data.value ?? null)

function barWidth(count, map) {
  const max = Math.max(...Object.values(map || {}), 1)
  return `${Math.max(4, Math.round((Number(count) / max) * 100))}%`
}

function formatScore(value) {
  return value === null || value === undefined ? '—' : Number(value).toFixed(1)
}

function formatConfidence(value) {
  return value === null || value === undefined ? '—' : `${Math.round(Number(value) * 100)}%`
}
</script>
