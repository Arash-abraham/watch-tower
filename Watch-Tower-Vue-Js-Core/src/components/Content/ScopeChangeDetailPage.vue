<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      :title="event ? scopeEventLabel(event.event_type) : 'Scope change'"
      :subtitle="event ? `${event.program_name || event.slug || event.source || 'collection'} · detected ${timeAgo(event.detected_at)}` : 'Full detail of one scope change event.'"
    >
      <template #actions>
        <RouterLink to="/scope/timeline" class="btn-ghost text-xs">← Timeline</RouterLink>
        <RouterLink
          v-if="event && event.program_id && event.old_version && event.new_version"
          :to="`/scope/diff?program=${event.program_id}&from=${event.old_version}&to=${event.new_version}`"
          class="btn-ghost text-xs"
        >
          View diff
        </RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" :empty="!event" empty-text="Change event not found." @retry="load">
      <div v-if="event" class="grid gap-6 lg:grid-cols-3">
        <!-- Main -->
        <div class="space-y-6 lg:col-span-2">
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Event</h2>
            <div class="flex flex-wrap items-center gap-2">
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_IMPACT_CLASSES[event.impact] || '']">{{ event.impact }}</span>
              <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', SCOPE_PRIORITY_CLASSES[event.priority] || '']">{{ event.priority }} · {{ event.priority_score }}</span>
              <span class="rounded-full border border-white/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">confidence {{ event.confidence }}</span>
              <span v-if="event.old_version || event.new_version" class="rounded-full border border-white/10 px-2 py-0.5 font-mono text-[10px] text-gray-400">
                v{{ event.old_version ?? '—' }} → v{{ event.new_version ?? '—' }}
              </span>
            </div>
            <pre class="mt-4 overflow-x-auto rounded-lg border border-white/[0.06] bg-black/30 p-4 font-mono text-[12px] leading-relaxed text-gray-300">{{ prettyDetail }}</pre>
          </section>

          <!-- Priority factors -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Why this priority?</h2>
            <p class="mb-3 text-[11px] text-gray-600">
              Attention-priority score (0–100) built from explainable factors. It is not a probability of vulnerability.
            </p>
            <ul v-if="(event.priority_factors || []).length" class="divide-y divide-white/[0.05]">
              <li v-for="factor in event.priority_factors" :key="factor.factor" class="flex items-center justify-between gap-4 py-2">
                <div class="min-w-0">
                  <p class="text-sm text-gray-200">{{ factor.factor }}</p>
                  <p class="truncate text-[11px] text-gray-600">{{ factor.detail }}</p>
                </div>
                <span class="shrink-0 font-mono text-[12px]" :class="factor.points >= 0 ? 'text-emerald-400' : 'text-red-400'">
                  {{ factor.points >= 0 ? '+' : '' }}{{ factor.points }}
                </span>
              </li>
            </ul>
            <p v-else class="text-sm text-gray-500">No scoring factors stored for this event.</p>
          </section>
        </div>

        <!-- Sidebar -->
        <div class="space-y-6">
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Asset impact</h2>
            <div v-if="impact">
              <div class="grid grid-cols-2 gap-3">
                <StatCard label="Newly in scope" :value="impact.counts?.newly_in_scope ?? 0" accent="green" />
                <StatCard label="Newly out" :value="impact.counts?.newly_out_of_scope ?? 0" accent="red" />
                <StatCard label="Newly unknown" :value="impact.counts?.newly_unknown ?? 0" accent="blue" />
                <StatCard label="Conflicts" :value="impact.counts?.newly_conflict ?? 0" accent="yellow" />
              </div>
              <p class="mt-3 font-mono text-[11px] text-gray-600">
                {{ impact.counts?.affected_assets ?? 0 }} of {{ impact.counts?.total_assets ?? 0 }} known asset(s) affected · {{ impact.status }}
              </p>
            </div>
            <p v-else-if="impactMessage" class="text-sm text-gray-500">{{ impactMessage }}</p>
            <p v-else class="text-sm text-gray-500">Loading impact…</p>
          </section>

          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Metadata</h2>
            <dl class="space-y-2 text-sm">
              <div class="flex justify-between gap-3"><dt class="text-gray-500">Source</dt><dd class="font-mono text-[12px] text-gray-300">{{ event.source || '—' }}</dd></div>
              <div class="flex justify-between gap-3"><dt class="text-gray-500">Program</dt><dd class="truncate font-mono text-[12px] text-gray-300">{{ event.slug || '—' }}</dd></div>
              <div class="flex justify-between gap-3"><dt class="text-gray-500">Detected</dt><dd class="font-mono text-[12px] text-gray-300">{{ formatDateTime(event.detected_at) }}</dd></div>
              <div class="flex justify-between gap-3"><dt class="text-gray-500">Notified</dt><dd class="font-mono text-[12px] text-gray-300">{{ event.notified ? 'yes' : 'pending' }}</dd></div>
              <div class="flex justify-between gap-3"><dt class="text-gray-500">Snapshot</dt><dd class="truncate font-mono text-[11px] text-gray-500">{{ event.snapshot_id || '—' }}</dd></div>
            </dl>
          </section>
        </div>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref, watchEffect } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  SCOPE_IMPACT_CLASSES,
  SCOPE_PRIORITY_CLASSES,
  formatDateTime,
  scopeEventLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const props = defineProps({ id: { type: String, required: true } })

const { data, error, loading, load } = useApi(() => api.scopeChange(props.id))
const event = computed(() => data.value?.data ?? null)

const impact = ref(null)
const impactMessage = ref('')

watchEffect(async () => {
  if (!event.value) return
  try {
    const response = await api.scopeChangeImpact(props.id)
    if (response.data) {
      impact.value = response.data
    } else {
      impactMessage.value = response.message || 'No impact report for this change.'
    }
  } catch (exception) {
    impactMessage.value = exception?.message || 'Could not load the impact report.'
  }
})

const prettyDetail = computed(() => JSON.stringify(event.value?.detail ?? {}, null, 2))
</script>
