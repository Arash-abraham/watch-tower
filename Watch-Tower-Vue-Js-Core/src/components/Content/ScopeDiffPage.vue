<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Diff Viewer"
      subtitle="Compare any two scope versions of a program: additions, removals, modifications and semantic changes."
    />

    <!-- Selection -->
    <section class="panel mb-6 p-6">
      <div class="grid gap-3 lg:grid-cols-4">
        <select v-model="programId" class="field" @change="onProgramChange">
          <option value="">Select program…</option>
          <option v-for="program in programs" :key="program.id" :value="program.id">
            {{ program.program_name || program.slug }} ({{ program.source }})
          </option>
        </select>
        <select v-model.number="fromVersion" class="field" :disabled="!versionNumbers.length">
          <option :value="0">From version…</option>
          <option v-for="v in versionNumbers" :key="'from-' + v" :value="v">v{{ v }}</option>
        </select>
        <select v-model.number="toVersion" class="field" :disabled="!versionNumbers.length">
          <option :value="0">To version…</option>
          <option v-for="v in versionNumbers" :key="'to-' + v" :value="v">v{{ v }}</option>
        </select>
        <button class="btn-primary text-xs" :disabled="!canCompare || loading" @click="load">
          {{ loading ? 'Comparing…' : 'Compare' }}
        </button>
      </div>
      <p v-if="versionsError" class="mt-3 text-xs text-red-400">{{ versionsError }}</p>
    </section>

    <AsyncState :loading="loading" :error="error" :empty="!diff" empty-text="Pick a program and two versions to compare." empty-hint="Versions exist once the collector has recorded scope snapshots." @retry="load">
      <div v-if="diff">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Added" :value="diff.added.length" accent="green" :hint="`rules new in v${diff.to}`" />
          <StatCard label="Removed" :value="diff.removed.length" accent="red" :hint="`rules gone since v${diff.from}`" />
          <StatCard label="Modified" :value="diff.modified.length" accent="yellow" hint="metadata / restrictions" />
          <StatCard label="Unchanged" :value="diff.unchanged_count" accent="cyan" hint="identical rules" />
        </div>

        <!-- Semantic events -->
        <section v-if="diff.events.length" class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">
            Detected change events (v{{ diff.from }} → v{{ diff.to }})
          </h2>
          <ul class="divide-y divide-white/[0.05]">
            <li v-for="event in diff.events" :key="event.id" class="flex items-center justify-between gap-4 py-2.5">
              <div class="min-w-0">
                <RouterLink :to="`/scope/changes/${event.id}`" class="text-sm text-gray-200 hover:text-cyan-300">
                  {{ scopeEventLabel(event.event_type) }}
                </RouterLink>
                <p class="truncate font-mono text-[11px] text-gray-600">{{ eventDetail(event) }}</p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_IMPACT_CLASSES[event.impact] || '']">{{ event.impact }}</span>
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">{{ event.priority }}</span>
              </div>
            </li>
          </ul>
        </section>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-emerald-300/80">Added in v{{ diff.to }}</h2>
            <ul v-if="diff.added.length" class="space-y-1.5">
              <li v-for="rule in diff.added" :key="rule.rule_id" class="flex items-center gap-2 font-mono text-[13px]">
                <span class="text-emerald-400">+</span>
                <span class="truncate text-gray-200">{{ rule.normalized_value || rule.value }}</span>
                <span class="shrink-0 text-[10px] uppercase text-gray-600">{{ rule.inclusion }} · {{ rule.rule_type }}</span>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No added rules.</p>
          </section>

          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-red-300/80">Removed since v{{ diff.from }}</h2>
            <ul v-if="diff.removed.length" class="space-y-1.5">
              <li v-for="rule in diff.removed" :key="rule.rule_id" class="flex items-center gap-2 font-mono text-[13px]">
                <span class="text-red-400">−</span>
                <span class="truncate text-gray-200">{{ rule.normalized_value || rule.value }}</span>
                <span class="shrink-0 text-[10px] uppercase text-gray-600">{{ rule.inclusion }} · {{ rule.rule_type }}</span>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No removed rules.</p>
          </section>
        </div>

        <section v-if="diff.modified.length" class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-amber-300/80">Modified rules</h2>
          <ul class="divide-y divide-white/[0.05]">
            <li v-for="mod in diff.modified" :key="mod.rule.rule_id" class="py-2.5">
              <p class="font-mono text-[13px] text-gray-200">{{ mod.rule.normalized_value || mod.rule.value }}</p>
              <p class="mt-1 font-mono text-[11px] text-gray-500">changed: {{ Object.keys(mod.changes).join(', ') }}</p>
            </li>
          </ul>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { SCOPE_IMPACT_CLASSES, SCOPE_PRIORITY_CLASSES, scopeEventLabel } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const route = useRoute()

const programId = ref(String(route.query.program || ''))
const fromVersion = ref(Number(route.query.from || 0))
const toVersion = ref(Number(route.query.to || 0))

const programsRequest = useApi(() => api.programs({ per_page: 100, active: true }))
const programs = computed(() => programsRequest.data.value?.data ?? [])

const versionNumbers = ref([])
const versionsError = ref('')

async function loadVersions() {
  versionNumbers.value = []
  versionsError.value = ''
  if (!programId.value) return
  try {
    const response = await api.programScopeVersions(programId.value, { per_page: 100 })
    versionNumbers.value = (response.data || []).map((v) => v.version_number)
  } catch (exception) {
    versionsError.value = exception?.message || 'Could not load versions'
  }
}

function onProgramChange() {
  fromVersion.value = 0
  toVersion.value = 0
  loadVersions()
}

const canCompare = computed(
  () => programId.value && fromVersion.value > 0 && toVersion.value > 0 && fromVersion.value !== toVersion.value,
)

const { data, error, loading, load } = useApi(
  async () => {
    if (!canCompare.value) return null
    return api.programScopeCompare(programId.value, fromVersion.value, toVersion.value)
  },
  { immediate: false },
)

const diff = computed(() => data.value?.data ?? null)

function eventDetail(event) {
  const detail = event.detail || {}
  if (detail.note) return detail.note
  if (detail.rule) return `${detail.rule.inclusion} ${detail.rule.value}`
  if (detail.new_rule) return `${detail.old_rule?.value} → ${detail.new_rule.value}`
  return ''
}

onMounted(async () => {
  await loadVersions()
  if (canCompare.value) load()
})
</script>
