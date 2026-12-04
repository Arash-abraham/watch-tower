<template>
  <div class="container-page py-10">
    <PageHeader
      badge="RECOMMENDATION"
      :title="rec?.title || 'Recommendation'"
      subtitle="Inspect the evidence chain, then accept, dismiss, re-assess, or convert this lead into a research plan."
    >
      <template #actions>
        <RouterLink to="/strategy/recommendations" class="btn-ghost text-xs">Back to recommendations</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="rec" class="grid gap-6 lg:grid-cols-3">
        <!-- Main column -->
        <div class="space-y-6 lg:col-span-2">
          <section class="panel p-6">
            <div class="mb-3 flex flex-wrap items-center gap-2">
              <span :class="['rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider', REC_STATUS_CLASSES[rec.status] || '']">{{ REC_STATUS_LABELS[rec.status] || rec.status }}</span>
              <span class="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">{{ recCategoryLabel(rec.category) }}</span>
              <span class="rounded-full border border-cyan-400/20 bg-cyan-400/5 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-cyan-300">{{ rec.authorization || 'PROGRAM_LEVEL' }}</span>
            </div>
            <p class="text-sm leading-relaxed text-gray-300">{{ rec.explanation }}</p>
            <div v-if="rec.recommended_next_action" class="mt-4 rounded-xl border border-amber-400/15 bg-amber-400/[0.04] p-4">
              <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-amber-400/70">Suggested next step (review required)</p>
              <p class="mt-1.5 text-sm text-amber-100/90">{{ rec.recommended_next_action }}</p>
            </div>
          </section>

          <section class="panel p-6">
            <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Evidence chain ({{ (rec.evidence || []).length }})</h2>
            <ul class="divide-y divide-white/[0.05]">
              <li v-for="(item, index) in rec.evidence || []" :key="index" class="flex flex-wrap items-baseline gap-3 py-2.5 text-sm">
                <span class="shrink-0 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">{{ item.source || 'evidence' }}</span>
                <span class="min-w-0 flex-1 text-gray-300">{{ item.detail || item.summary || JSON.stringify(item) }}</span>
              </li>
              <li v-if="!(rec.evidence || []).length" class="py-2.5 text-sm text-gray-500">No evidence items recorded.</li>
            </ul>
          </section>

          <section v-if="(rec.gate || []).status || rec.confidence != null" class="panel p-6">
            <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Scoring gate</h2>
            <p class="text-sm text-gray-300"><span class="font-mono text-gray-500">gate status:</span> {{ rec.gate?.status || '—' }}</p>
            <p v-if="rec.gate?.reason" class="mt-1 text-xs text-gray-500">{{ rec.gate.reason }}</p>
          </section>
        </div>

        <!-- Side column: actions -->
        <div class="space-y-6">
          <section class="panel p-6">
            <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Review decision</h2>
            <div class="space-y-2 text-[11px] text-gray-500">
              <p><span class="font-mono text-gray-400">priority:</span> <span class="text-gray-200">{{ rec.priority_score != null ? Number(rec.priority_score).toFixed(1) : '—' }}/100</span></p>
              <p><span class="font-mono text-gray-400">confidence:</span> {{ rec.confidence != null ? `${Math.round(rec.confidence * 100)}%` : '—' }}</p>
              <p><span class="font-mono text-gray-400">program:</span>
                <RouterLink v-if="rec.program_id" :to="`/strategy/programs/${rec.program_id}`" class="text-cyan-300/90 hover:text-cyan-300">{{ rec.program_id }}</RouterLink>
                <span v-else>—</span>
              </p>
              <p v-if="rec.asset_id"><span class="font-mono text-gray-400">asset:</span> {{ rec.asset_id }}</p>
              <p><span class="font-mono text-gray-400">seen:</span> {{ rec.seen_count ?? 1 }}× · first stored {{ formatDateTime(rec.created_at) }}</p>
            </div>

            <div class="mt-5 space-y-2 border-t border-white/[0.06] pt-5">
              <p v-if="actionError" class="rounded-lg border border-red-400/25 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ actionError }}</p>
              <p v-if="actionMessage" class="rounded-lg border border-emerald-400/25 bg-emerald-500/5 px-3 py-2 text-xs text-emerald-300">{{ actionMessage }}</p>

              <template v-if="rec.status === 'OPEN'">
                <button class="btn-primary w-full justify-center text-xs" :disabled="busy" @click="act('accept')">Accept → review into plan</button>
                <button class="btn-ghost w-full justify-center text-xs" :disabled="busy" @click="act('dismiss')">Dismiss</button>
              </template>
              <template v-else-if="rec.status === 'ACCEPTED'">
                <button class="btn-primary w-full justify-center text-xs" :disabled="busy" @click="act('convert')">Convert to research plan</button>
                <button class="btn-ghost w-full justify-center text-xs" :disabled="busy" @click="act('dismiss')">Dismiss</button>
              </template>
              <template v-else-if="rec.status === 'DISMISSED' || rec.status === 'EXPIRED'">
                <button class="btn-primary w-full justify-center text-xs" :disabled="busy" @click="act('reassess')">Re-assess (re-open)</button>
              </template>
              <template v-else-if="rec.status === 'CONVERTED_TO_PLAN'">
                <RouterLink to="/strategy/plans" class="btn-primary block w-full text-center text-xs">View research plans</RouterLink>
              </template>
            </div>
          </section>

          <section class="panel p-6 text-[11px] leading-relaxed text-gray-600">
            <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">What accepting means</p>
            <p class="mt-2">Accepting records your review decision. It never authorizes testing, never modifies scope, and never launches automation. Authorization remains a scope-rules decision (Module 02).</p>
          </section>
        </div>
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
  REC_STATUS_CLASSES, REC_STATUS_LABELS, formatDateTime, recCategoryLabel,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const route = useRoute()
const id = computed(() => route.params.id)
const busy = ref(false)
const actionError = ref('')
const actionMessage = ref('')

const { data, error, loading, load } = useApi(() => api.recommendation(id.value))

const rec = computed(() => data.value?.data ?? data.value ?? null)

async function act(action) {
  busy.value = true
  actionError.value = ''
  actionMessage.value = ''
  try {
    if (action === 'accept') await api.acceptRecommendation(id.value, 'accepted via dashboard')
    else if (action === 'dismiss') await api.dismissRecommendation(id.value, 'dismissed via dashboard')
    else if (action === 'reassess') await api.reassessRecommendation(id.value, 're-opened via dashboard')
    else if (action === 'convert') {
      const result = await api.convertRecommendationToPlan(id.value, {})
      actionMessage.value = `Converted to research plan ${result?.data?.plan_id ?? ''}.`
    }
    await load()
    if (action !== 'convert') actionMessage.value = 'Saved.'
  } catch (exception) {
    actionError.value = exception?.message || 'Action failed.'
  } finally {
    busy.value = false
  }
}
</script>
