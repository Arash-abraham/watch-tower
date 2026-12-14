<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      :title="snapshot ? `${snapshot.program_name || snapshot.slug} — scope` : 'Program scope'"
      :subtitle="snapshot ? `Version ${snapshot.version_number} · ${snapshot.rule_count} normalized rule(s) · collected ${timeAgo(snapshot.collected_at)}` : 'Current normalized scope of one program.'"
    >
      <template #actions>
        <RouterLink v-if="snapshot" :to="`/scope/timeline?program=${id}`" class="btn-ghost text-xs">History</RouterLink>
        <RouterLink v-if="snapshot && snapshot.version_number > 1" :to="`/scope/diff?program=${id}&from=${snapshot.version_number - 1}&to=${snapshot.version_number}`" class="btn-ghost text-xs">
          Latest diff
        </RouterLink>
        <button class="btn-primary text-xs" :disabled="refreshing" @click="requestRefresh">
          {{ refreshing ? 'Queuing…' : 'Request refresh' }}
        </button>
      </template>
    </PageHeader>

    <p v-if="refreshInfo" class="mb-4 text-xs text-emerald-400">{{ refreshInfo }}</p>
    <p v-if="refreshError" class="mb-4 text-xs text-red-400">{{ refreshError }}</p>

    <AsyncState :loading="loading" :error="error" :empty="!snapshot" empty-text="No scope snapshot for this program yet." empty-hint="The collector creates one on its next run (python monitor.py --once)." @retry="load">
      <div v-if="snapshot">
        <!-- Evaluate widget -->
        <section class="panel mb-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Evaluate an asset against this scope</h2>
          <div class="flex flex-wrap items-center gap-3">
            <input v-model.trim="evalForm.asset" class="field max-w-xs" placeholder="e.g. api.example.com" @keyup.enter="runEvaluate" />
            <select v-model="evalForm.asset_type" class="field max-w-[160px]">
              <option v-for="type in ASSET_TYPES" :key="type" :value="type">{{ type }}</option>
            </select>
            <button class="btn-primary text-xs" :disabled="!evalForm.asset || evaluating" @click="runEvaluate">
              {{ evaluating ? 'Evaluating…' : 'Evaluate' }}
            </button>
          </div>
          <div v-if="evalResult" class="mt-4 rounded-lg border border-white/[0.06] p-4 text-sm">
            <div class="flex flex-wrap items-center gap-3">
              <span class="font-mono text-gray-200">{{ evalResult.asset }}</span>
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_STATUS_CLASSES[evalResult.scope_status] || '']">
                {{ evalResult.scope_status }}
              </span>
              <span class="font-mono text-[11px] text-gray-600">against v{{ evalResult.scope_version }}</span>
            </div>
            <p class="mt-2 text-xs text-gray-400">{{ evalResult.reason }}</p>
          </div>
          <p v-if="evalError" class="mt-3 text-xs text-red-400">{{ evalError }}</p>
        </section>

        <div class="grid gap-6 lg:grid-cols-2">
          <!-- In scope -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-emerald-300/80">
              In scope ({{ inRules.length }})
            </h2>
            <ul v-if="inRules.length" class="divide-y divide-white/[0.04]">
              <li v-for="rule in inRules" :key="rule.rule_id" class="py-2.5">
                <div class="flex items-center justify-between gap-3">
                  <span class="truncate font-mono text-[13px] text-gray-200">{{ rule.normalized_value || rule.value }}</span>
                  <span class="shrink-0 rounded-full border border-white/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">
                    {{ scopeRuleTypeLabel(rule.rule_type) }}
                  </span>
                </div>
                <p v-if="!rule.valid" class="mt-1 text-[11px] text-amber-400/80">unparseable — kept for audit, never matched</p>
                <p v-if="restrictionText(rule)" class="mt-1 truncate text-[11px] text-gray-600" :title="restrictionText(rule)">
                  {{ restrictionText(rule) }}
                </p>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No in-scope rules in this snapshot.</p>
          </section>

          <!-- Out of scope -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-red-300/80">
              Out of scope ({{ outRules.length }})
            </h2>
            <ul v-if="outRules.length" class="divide-y divide-white/[0.04]">
              <li v-for="rule in outRules" :key="rule.rule_id" class="py-2.5">
                <div class="flex items-center justify-between gap-3">
                  <span class="truncate font-mono text-[13px] text-gray-200">{{ rule.normalized_value || rule.value }}</span>
                  <span class="shrink-0 rounded-full border border-white/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">
                    {{ scopeRuleTypeLabel(rule.rule_type) }}
                  </span>
                </div>
                <p v-if="!rule.valid" class="mt-1 text-[11px] text-amber-400/80">unparseable — kept for audit, never matched</p>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No explicit exclusions. Unmatched assets stay UNKNOWN — never assumed in scope.</p>
          </section>
        </div>

        <!-- Version history -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Version history</h2>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[640px] text-left text-sm">
              <thead>
                <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
                  <th class="px-4 py-3">Version</th>
                  <th class="px-4 py-3">Rules</th>
                  <th class="px-4 py-3">Hash</th>
                  <th class="px-4 py-3">Collected</th>
                  <th class="px-4 py-3"></th>
                </tr>
              </thead>
              <tbody class="divide-y divide-white/[0.04]">
                <tr v-for="version in versions" :key="version.id" class="row-hover">
                  <td class="px-4 py-3 font-mono text-[12px] text-gray-200">v{{ version.version_number }}</td>
                  <td class="px-4 py-3 font-mono text-[12px] text-gray-400">{{ version.rule_count }}</td>
                  <td class="px-4 py-3 font-mono text-[11px] text-gray-600">{{ (version.normalized_scope_hash || '').slice(0, 16) }}</td>
                  <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ formatDateTime(version.collected_at) }}</td>
                  <td class="px-4 py-3 text-right">
                    <RouterLink
                      v-if="version.version_number > 1"
                      :to="`/scope/diff?program=${id}&from=${version.version_number - 1}&to=${version.version_number}`"
                      class="font-mono text-[11px] text-cyan-400/80 hover:text-cyan-300"
                    >
                      diff vs v{{ version.version_number - 1 }}
                    </RouterLink>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { SCOPE_STATUS_CLASSES, formatDateTime, scopeRuleTypeLabel, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const props = defineProps({ id: { type: String, required: true } })
const id = props.id

const ASSET_TYPES = ['SUBDOMAIN', 'DOMAIN', 'HOSTNAME', 'IP', 'URL']

const { data, error, loading, load } = useApi(() =>
  Promise.all([api.programScope(id), api.programScopeVersions(id, { per_page: 50 })]),
)

const snapshot = computed(() => data.value?.[0]?.data ?? null)
const versions = computed(() => data.value?.[1]?.data ?? [])

const rules = computed(() => snapshot.value?.normalized_scope ?? [])
const inRules = computed(() => rules.value.filter((rule) => rule.inclusion === 'INCLUDE'))
const outRules = computed(() => rules.value.filter((rule) => rule.inclusion === 'EXCLUDE'))

function restrictionText(rule) {
  const restrictions = rule.restrictions || {}
  return Object.values(restrictions).filter(Boolean).join(' · ')
}

// --- evaluation ------------------------------------------------------------
const evalForm = reactive({ asset: '', asset_type: 'SUBDOMAIN' })
const evalResult = ref(null)
const evalError = ref('')
const evaluating = ref(false)

async function runEvaluate() {
  if (!evalForm.asset) return
  evaluating.value = true
  evalError.value = ''
  evalResult.value = null
  try {
    const response = await api.evaluateScope({ program_id: id, asset: evalForm.asset, asset_type: evalForm.asset_type })
    evalResult.value = response.data
  } catch (exception) {
    evalError.value = exception?.message || 'Evaluation failed'
  } finally {
    evaluating.value = false
  }
}

// --- refresh ---------------------------------------------------------------
const refreshing = ref(false)
const refreshInfo = ref('')
const refreshError = ref('')

async function requestRefresh() {
  refreshing.value = true
  refreshInfo.value = ''
  refreshError.value = ''
  try {
    await api.requestScopeRefresh(id)
    refreshInfo.value = 'Refresh queued. The collector processes it on its next run.'
  } catch (exception) {
    refreshError.value = exception?.message || 'Could not queue the refresh'
  } finally {
    refreshing.value = false
  }
}
</script>
