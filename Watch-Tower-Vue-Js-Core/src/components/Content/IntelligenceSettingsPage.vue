<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART INTELLIGENCE"
      title="Intelligence Settings"
      subtitle="Scoring model transparency and your personal feed preferences. Global scoring weights are configured on the collector (INTEL_WEIGHT_* environment variables)."
    >
      <template #actions>
        <RouterLink to="/intel" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="model">
        <!-- Scoring model -->
        <section class="panel p-6">
          <div class="mb-1 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Scoring model</h2>
            <span class="font-mono text-[10px] text-gray-600">{{ model.model_version }}</span>
          </div>
          <div class="mt-4 overflow-x-auto">
            <table class="w-full min-w-[640px] text-left text-sm">
              <thead>
                <tr class="border-b border-white/[0.06] font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">
                  <th class="px-3 py-2">Factor</th>
                  <th class="px-3 py-2">Weight</th>
                  <th class="px-3 py-2">Definition</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="factor in model.factors" :key="factor.factor" class="border-b border-white/[0.04]">
                  <td class="px-3 py-2 font-mono text-[12px] text-gray-300">{{ factor.factor }}</td>
                  <td class="px-3 py-2 font-mono text-[12px] text-gray-400">{{ factor.default_weight }}</td>
                  <td class="px-3 py-2 text-[12px] text-gray-500">{{ factor.definition }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <ul class="mt-4 space-y-1">
            <li v-for="(principle, index) in model.principles" :key="index" class="font-mono text-[11px] text-gray-500">— {{ principle }}</li>
          </ul>
        </section>

        <!-- Personal preferences -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Your preferences</h2>
          <div class="flex flex-wrap items-end gap-3">
            <label class="field w-48">
              <span>Minimum feed priority</span>
              <select v-model="form.min_priority">
                <option value="">No floor</option>
                <option v-for="level in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']" :key="level" :value="level">{{ level }}</option>
              </select>
            </label>
            <label class="field w-44">
              <span>Digest frequency</span>
              <select v-model="form.digest_frequency">
                <option value="">Default</option>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="off">Off</option>
              </select>
            </label>
            <button class="btn-primary text-xs" :disabled="saving" @click="save">
              {{ saving ? 'Saving…' : 'Save preferences' }}
            </button>
            <p v-if="saveMessage" class="font-mono text-[11px] text-emerald-300">{{ saveMessage }}</p>
          </div>

          <div class="mt-6">
            <h3 class="mb-2 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Active mutes</h3>
            <p class="mb-3 text-[11px] text-gray-600">Created automatically by repeated negative feedback — fully reversible here.</p>
            <ul v-if="muteEntries.length" class="space-y-2">
              <li v-for="mute in muteEntries" :key="mute.key" class="flex items-center justify-between gap-3 rounded-lg border border-white/[0.05] bg-white/[0.02] px-3 py-2 text-sm">
                <div class="min-w-0">
                  <p class="font-mono text-[12px] text-gray-300">{{ intelCategoryLabel(mute.value.category) }}</p>
                  <p class="font-mono text-[11px] text-gray-600">{{ mute.value.reason }}</p>
                </div>
                <button class="btn-ghost text-[11px]" :disabled="saving" @click="clearMute(mute.key)">Unmute</button>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No mutes — you see everything.</p>
          </div>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { intelCategoryLabel } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const USER_ID = 'dashboard'

const { data, error, loading, load } = useApi(() =>
  Promise.all([
    api.intelligenceScoringModel(),
    api.intelligencePreferences({ user_id: USER_ID }),
  ]),
)

const model = computed(() => data.value?.[0]?.data ?? null)
const preferences = computed(() => data.value?.[1]?.data ?? null)

const form = ref({ min_priority: '', digest_frequency: '' })
const saving = ref(false)
const saveMessage = ref('')

watch(preferences, (value) => {
  if (!value) return
  form.value.min_priority = value.min_priority || ''
  form.value.digest_frequency = value.digest_frequency || ''
}, { immediate: true })

const muteEntries = computed(() =>
  Object.entries(preferences.value?.mutes || {}).map(([key, value]) => ({ key, value })))

async function save() {
  saving.value = true
  saveMessage.value = ''
  try {
    await api.updateIntelligencePreferences({
      user_id: USER_ID,
      min_priority: form.value.min_priority || null,
      digest_frequency: form.value.digest_frequency || null,
    })
    saveMessage.value = 'Preferences saved.'
    await load()
  } catch (err) {
    saveMessage.value = err?.message || 'Failed to save.'
  } finally {
    saving.value = false
  }
}

async function clearMute(key) {
  saving.value = true
  try {
    await api.updateIntelligencePreferences({ user_id: USER_ID, clear_mutes: [key] })
    await load()
  } finally {
    saving.value = false
  }
}
</script>
