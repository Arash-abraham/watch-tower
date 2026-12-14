<template>
  <div class="container-page py-10">
    <PageHeader
      badge="PROGRAM ANALYSIS"
      :title="programName"
      :subtitle="subtitle"
    >
      <template #actions>
        <RouterLink to="/strategy/recommendations" class="btn-ghost text-xs">Recommendations</RouterLink>
        <RouterLink :to="`/programs/${programId}`" class="btn-ghost text-xs">Program detail</RouterLink>
        <button class="btn-primary text-xs" :disabled="syncing" @click="requestSync">
          {{ syncing ? 'Requesting…' : 'Request intel sync' }}
        </button>
      </template>
    </PageHeader>

    <p v-if="syncMessage" class="mb-4 rounded-lg border border-cyan-400/25 bg-cyan-400/5 px-4 py-2 text-xs text-cyan-200">{{ syncMessage }}</p>
    <p v-if="syncError" class="mb-4 rounded-lg border border-red-400/25 bg-red-500/5 px-4 py-2 text-xs text-red-300">{{ syncError }}</p>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div class="grid gap-6 xl:grid-cols-3">
        <!-- Priority score -->
        <section class="panel p-6 xl:col-span-2">
          <div class="mb-4 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Research priority</h2>
            <span v-if="score" :class="['rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider', PRIORITY_BAND_CLASSES[score.category] || '']">
              {{ priorityBandLabel(score.category) }}
            </span>
          </div>

          <div v-if="score" class="flex flex-wrap items-end gap-8">
            <div>
              <p class="kpi text-5xl text-gray-100">{{ Number(score.total).toFixed(1) }}</p>
              <p class="mt-1 font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">/ 100 · relative research rank</p>
            </div>
            <div class="flex gap-6">
              <div>
                <p class="kpi text-xl text-gray-200">{{ score.confidence != null ? `${Math.round(score.confidence * 100)}%` : '—' }}</p>
                <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">confidence</p>
              </div>
              <div>
                <p class="font-mono text-xs text-gray-400" :class="score.gate?.status === 'INELIGIBLE' ? 'text-red-300' : 'text-emerald-300'">{{ score.gate?.status || '—' }}</p>
                <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">scope gate</p>
              </div>
            </div>
          </div>
          <p v-if="score?.gate?.status === 'INELIGIBLE'" class="mt-3 rounded-lg border border-fuchsia-400/20 bg-fuchsia-400/5 px-3 py-2 text-[11px] text-fuchsia-200/80">
            {{ score.gate?.reason }}
          </p>

          <div v-if="score" class="mt-6 space-y-2">
            <h3 class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">Factor breakdown</h3>
            <div v-for="factor in score.breakdown || []" :key="factor.factor" class="flex items-center gap-3" :title="factor.detail || factor.factor">
              <span class="w-44 shrink-0 truncate text-[11px]" :class="factor.missing ? 'text-amber-400/80' : 'text-gray-400'">{{ factorLabel(factor.factor) }}</span>
              <div class="h-1.5 grow rounded-full bg-white/5">
                <div :class="['h-1.5 rounded-full', factor.missing ? 'bg-amber-400/50' : 'bg-cyan-400/70']" :style="{ width: factorWidth(factor) }" />
              </div>
              <span class="w-16 shrink-0 text-right font-mono text-[10px] text-gray-500">{{ formatFactorPoints(factor) }}</span>
            </div>
            <p v-if="(score.missing_info || []).length" class="pt-2 font-mono text-[10px] text-amber-400/80">
              insufficient data: {{ score.missing_info.join(', ') }}
            </p>
          </div>
          <p v-if="!score" class="text-sm text-gray-500">No priority score computed yet. Request a sync — the collector persists scores on its next pass.</p>
        </section>

        <!-- Profile facts -->
        <section class="panel p-6">
          <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Profile</h2>
          <dl class="space-y-2 text-[12px]">
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Status</dt><dd class="text-gray-200">{{ profile?.status || '—' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Active</dt><dd class="text-gray-200">{{ profile?.active == null ? '—' : profile.active ? 'yes' : 'no' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Offers bounties</dt><dd class="text-gray-200">{{ profile?.offers_bounties == null ? '—' : profile.offers_bounties ? 'yes' : 'no' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Advertised max</dt><dd class="text-gray-200">{{ formatMoney(profile?.max_bounty, profile?.currency) || 'not advertised' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Min bounty</dt><dd class="text-gray-200">{{ formatMoney(profile?.min_bounty, profile?.currency) || '—' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Scope entries</dt><dd class="text-gray-200">{{ profile?.scope_summary?.scopes ?? '—' }} in · {{ profile?.scope_summary?.out_scopes ?? '—' }} out</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Data quality</dt><dd class="text-gray-200">{{ profile?.data_quality ?? '—' }}</dd></div>
            <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Updated</dt><dd class="text-gray-200">{{ formatDateTime(profile?.updated_at) }}</dd></div>
          </dl>
          <a v-if="profile?.program_url" :href="profile.program_url" target="_blank" rel="noopener" class="mt-4 inline-flex items-center gap-1.5 font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">
            open program page ↗
          </a>
        </section>
      </div>

      <div class="mt-6 grid gap-6 lg:grid-cols-2">
        <!-- Coverage -->
        <section class="panel p-6">
          <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Coverage (stored analysis)</h2>
          <div v-if="coverage?.available && coverage.coverage">
            <div class="flex items-end gap-6">
              <div>
                <p class="kpi text-3xl text-gray-100">{{ coveragePct }}</p>
                <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">assets observed</p>
              </div>
              <div class="font-mono text-[11px] text-gray-500">
                <p>total in-scope entries: <span class="text-gray-300">{{ coverage.coverage.total_in_scope_entries ?? '—' }}</span></p>
                <p>covered: <span class="text-gray-300">{{ coverage.coverage.covered_entries ?? '—' }}</span></p>
                <p>gap: <span class="text-gray-300">{{ coverage.coverage.gap_count ?? '—' }}</span></p>
                <p>scan state: <span class="text-gray-300">{{ coverage.coverage.scan_state ?? '—' }}</span></p>
              </div>
            </div>
          </div>
          <p v-else class="text-sm text-gray-500">Coverage analysis is computed during program intelligence sync. It has not run for this program yet.</p>
        </section>

        <!-- Open recommendations -->
        <section class="panel p-6">
          <div class="mb-3 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Open recommendations</h2>
            <RouterLink to="/strategy/recommendations" class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300">all →</RouterLink>
          </div>
          <ul class="divide-y divide-white/[0.05]">
            <li v-for="rec in recommendations" :key="rec.id" class="py-2.5">
              <RouterLink :to="`/strategy/recommendations/${rec.id}`" class="flex items-center justify-between gap-3">
                <span class="min-w-0 truncate text-sm text-gray-300 hover:text-cyan-300">{{ rec.title }}</span>
                <span class="shrink-0 font-mono text-xs text-amber-300">{{ Math.round(rec.priority_score ?? 0) }}</span>
              </RouterLink>
            </li>
            <li v-if="!recommendations.length" class="py-2.5 text-sm text-gray-500">No open recommendations for this program.</li>
          </ul>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  PRIORITY_BAND_CLASSES, formatDateTime, formatMoney, priorityBandLabel,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const route = useRoute()
const programId = computed(() => route.params.id)

const { data, error, loading, load } = useApi(async () => {
  const [program, coverage, recommendations] = await Promise.all([
    api.programIntelligenceProgram(programId.value),
    api.programIntelligenceCoverage(programId.value).catch(() => null),
    api.recommendations({ program_id: programId.value, status: 'OPEN', per_page: 8 }).catch(() => null),
  ])
  let priority = null
  try {
    priority = await api.programIntelligencePriority(programId.value)
  } catch {
    priority = null
  }
  return { program, coverage, recommendations, priority }
})

const profile = computed(() => data.value?.program?.data?.profile ?? data.value?.program?.data ?? null)
const score = computed(() => data.value?.priority?.data ?? null)
const coverage = computed(() => data.value?.coverage?.data ?? null)
const recommendations = computed(() => data.value?.recommendations?.data ?? [])

const programName = computed(() => profile.value?.program_name || 'Program analysis')
const subtitle = computed(() => {
  const p = profile.value
  if (!p) return 'Evidence-backed program intelligence: profile, priority score and coverage.'
  return `${p.source || 'unknown source'} · ${p.slug || ''}`.trim()
})

const coveragePct = computed(() => {
  const pct = coverage.value?.coverage?.coverage_pct
  return pct === null || pct === undefined ? '—' : `${Math.round(Number(pct) * 100)}%`
})

const syncing = ref(false)
const syncMessage = ref('')
const syncError = ref('')

async function requestSync() {
  syncing.value = true
  syncMessage.value = ''
  syncError.value = ''
  try {
    const response = await api.programIntelligenceSync(programId.value)
    syncMessage.value = response?.message || 'Sync queued; the collector computes profiles on its next pass.'
  } catch (exception) {
    syncError.value = exception?.message || 'Could not queue the sync.'
  } finally {
    syncing.value = false
  }
}

const FACTOR_LABELS = {
  new_asset_scope: 'New scope assets',
  attack_surface: 'Attack surface',
  technology_intelligence: 'Technology intel',
  historical_change: 'Historical change',
  coverage_gap: 'Coverage gap',
  reward_attractiveness: 'Reward attractiveness',
  policy_compatibility: 'Policy compatibility',
  freshness_confidence: 'Freshness & confidence',
}

function factorLabel(factor) {
  return FACTOR_LABELS[factor] || factor
}

function factorWidth(factor) {
  const points = Number(factor?.points ?? 0)
  const weight = Number(factor?.weight ?? 15) || 15
  return `${Math.min(100, Math.max(2, (points / weight) * 100))}%`
}

function formatFactorPoints(factor) {
  const points = Number(factor?.points ?? 0)
  const weight = Number(factor?.weight ?? 0)
  return `${points.toFixed(1)} / ${weight.toFixed(0)}`
}
</script>
