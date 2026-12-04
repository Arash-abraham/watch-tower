<template>
  <div class="container-page py-10">
    <PageHeader
      badge="MODEL SETTINGS"
      title="Priority Scoring Weights"
      subtitle="Relative factor weights for the research-priority model. Totals are normalized to 0–100; missing weight (unmeasurable signals) forces INSUFFICIENT_INTELLIGENCE at 50%."
    >
      <template #actions>
        <RouterLink to="/strategy" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <form v-if="settings" class="grid gap-6 lg:grid-cols-3" @submit.prevent="save">
        <section class="panel p-6 lg:col-span-2">
          <div class="mb-4 flex items-center justify-between gap-3">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Factors</h2>
            <p class="font-mono text-[11px]" :class="totalIsDefault ? 'text-gray-500' : totalWeight < 20 ? 'text-red-300' : 'text-cyan-300'">
              total weight: {{ totalWeight.toFixed(0) }}
            </p>
          </div>
          <div class="space-y-3">
            <div v-for="factor in factors" :key="factor" class="flex items-center gap-4">
              <div class="min-w-0 grow">
                <label :for="`w-${factor}`" class="block text-[12px] text-gray-300">{{ labels[factor] }}</label>
                <p v-if="details[factor]" class="text-[10px] text-gray-600">{{ details[factor] }}</p>
              </div>
              <input :id="`w-${factor}`" v-model.number="weights[factor]" type="number" min="0" max="100" step="1"
                     class="w-20 rounded-lg border border-white/[0.08] bg-white/[0.04] px-3 py-1.5 text-right font-mono text-xs text-gray-100 outline-none focus:border-cyan-400/40" />
              <div class="h-1.5 w-40 overflow-hidden rounded-full bg-white/5">
                <div class="h-1.5 rounded-full bg-cyan-400/70" :style="{ width: `${Math.min(100, Number(weights[factor]) || 0)}%` }" />
              </div>
            </div>
          </div>
          <p class="mt-5 rounded-lg border border-white/[0.06] bg-white/[0.02] px-4 py-2 text-[11px] text-gray-500">
            Weights are relative — the model normalizes by the configured total, so 15/15/15/15/15/10/5/10 behaves exactly like 3/3/3/3/3/2/1/2. Changing weights affects future scoring passes only; stored scores keep the weights they were computed with.
          </p>
          <div class="mt-4 flex items-center justify-between gap-3">
            <p class="font-mono text-[10px] text-gray-600">Defaults: new scope 15 · attack surface 15 · technology 15 · changes 15 · coverage 15 · reward 10 · policy 5 · freshness 10</p>
            <div class="flex gap-2">
              <button type="button" class="btn-ghost text-xs" @click="resetToDefaults">Reset defaults</button>
              <button type="submit" class="btn-primary text-xs" :disabled="saving || totalWeight < 20">{{ saving ? 'Saving…' : 'Save weights' }}</button>
            </div>
          </div>
          <p v-if="saveError" class="mt-3 rounded-lg border border-red-400/25 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ saveError }}</p>
          <p v-if="saveMessage" class="mt-3 rounded-lg border border-emerald-400/25 bg-emerald-500/5 px-3 py-2 text-xs text-emerald-300">{{ saveMessage }}</p>
        </section>

        <aside class="space-y-6">
          <section class="panel p-6">
            <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Audit trail</h2>
            <dl class="space-y-2 text-[12px]">
              <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Last updated by</dt><dd class="text-gray-200">{{ settings.updated_by || '—' }}</dd></div>
              <div class="flex items-baseline justify-between gap-3"><dt class="text-gray-500">Last updated</dt><dd class="text-gray-200">{{ formatDateTime(settings.updated_at) }}</dd></div>
            </dl>
            <div v-if="settings.previous_weights" class="mt-4">
              <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">Previous weights</p>
              <ul class="mt-1.5 space-y-1 font-mono text-[10px] text-gray-500">
                <li v-for="(value, key) in settings.previous_weights" :key="key" class="flex justify-between gap-3">
                  <span>{{ labels[key] || key }}</span><span>{{ value }}</span>
                </li>
              </ul>
            </div>
          </section>
          <section class="panel p-6 text-[11px] leading-relaxed text-gray-600">
            <p class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">Reading the model</p>
            <p class="mt-2">INSUFFICIENT_INTELLIGENCE is returned whenever ≥50% of configured weight cannot be measured for a program — unknown inputs never silently produce a ranked score.</p>
            <p class="mt-2">Authorization is a hard gate: an out-of-scope or unknown-scope asset scores INELIGIBLE regardless of weights.</p>
          </section>
        </aside>
      </form>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { formatDateTime } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const DEFAULT_WEIGHTS = {
  new_asset_scope: 15,
  attack_surface: 15,
  technology_intelligence: 15,
  historical_change: 15,
  coverage_gap: 15,
  reward_attractiveness: 10,
  policy_compatibility: 5,
  freshness_confidence: 10,
}

const labels = {
  new_asset_scope: 'New scope assets',
  attack_surface: 'Attack surface',
  technology_intelligence: 'Technology intelligence',
  historical_change: 'Historical change',
  coverage_gap: 'Coverage gap',
  reward_attractiveness: 'Reward attractiveness',
  policy_compatibility: 'Policy compatibility',
  freshness_confidence: 'Freshness & confidence',
}

const details = {
  new_asset_scope: 'recently added or changed in-scope entries',
  attack_surface: 'quantity/variety of observable in-scope assets',
  technology_intelligence: 'fresh findings from tech fingerprinting',
  historical_change: 'meaningful changes since last evaluation',
  coverage_gap: 'in-scope assets without stored observations',
  reward_attractiveness: 'advertised bounty range (relative)',
  policy_compatibility: 'explicit bounty/safe-harbor policy fit',
  freshness_confidence: 'data recency and provenance confidence',
}

const factors = Object.keys(DEFAULT_WEIGHTS)

const { data, error, loading, load } = useApi(() => api.prioritySettings())
const settings = computed(() => data.value?.data ?? data.value ?? null)

const weights = ref({ ...DEFAULT_WEIGHTS })
const saving = ref(false)
const saveError = ref('')
const saveMessage = ref('')

watch(settings, (value) => {
  const incoming = value?.weights
  if (incoming) {
    weights.value = { ...DEFAULT_WEIGHTS, ...incoming }
  }
}, { immediate: true })

const totalWeight = computed(() => Object.values(weights.value).reduce((sum, v) => sum + (Number(v) || 0), 0))
const totalIsDefault = computed(() => factors.every((f) => Number(weights.value[f]) === DEFAULT_WEIGHTS[f]))

function resetToDefaults() {
  weights.value = { ...DEFAULT_WEIGHTS }
}

async function save() {
  saving.value = true
  saveError.value = ''
  saveMessage.value = ''
  try {
    const payload = Object.fromEntries(factors.map((f) => [f, Number(weights.value[f]) || 0]))
    await api.updatePrioritySettings({ weights: payload })
    saveMessage.value = 'Weights saved. New scoring passes will use the updated configuration.'
    await load()
  } catch (exception) {
    saveError.value = exception?.message || 'Could not save weights.'
  } finally {
    saving.value = false
  }
}
</script>
