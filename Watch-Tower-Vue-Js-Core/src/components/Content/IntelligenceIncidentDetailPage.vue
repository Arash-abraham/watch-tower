<template>
  <div class="container-page py-10">
    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="incident">
        <PageHeader
          badge="INTELLIGENCE INCIDENT"
          :title="incident.title"
          :subtitle="`${intelCategoryLabel(incident.category)} · first seen ${timeAgo(incident.first_seen)} · last activity ${timeAgo(incident.last_seen)}`"
        >
          <template #actions>
            <span :class="['rounded-full border px-3 py-1 font-mono text-[11px] uppercase tracking-wider', INCIDENT_STATUS_CLASSES[incident.status] || '']">
              {{ incidentStatusLabel(incident.status) }}
            </span>
            <RouterLink to="/intel/incidents" class="btn-ghost text-xs">All incidents</RouterLink>
          </template>
        </PageHeader>

        <!-- Action bar -->
        <div class="panel mb-6 flex flex-wrap items-center gap-2 p-4">
          <button v-for="action in availableActions" :key="action.key"
                  class="btn-ghost text-xs" :disabled="acting"
                  @click="runAction(action.key)">{{ action.label }}</button>
          <label class="field ml-auto w-44">
            <span>Assign to</span>
            <input v-model.trim="assignee" type="text" placeholder="researcher id" @keyup.enter="runAction('assign')" />
          </label>
          <button class="btn-primary text-xs" :disabled="acting" @click="runAction('assign')">Assign</button>
          <p v-if="actionError" class="w-full font-mono text-[11px] text-red-400">{{ actionError }}</p>
        </div>

        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Priority" :value="`${Math.round(incident.priority_score)}/100`" accent="red" :hint="incident.priority" />
          <StatCard label="Events" :value="incident.event_count" accent="cyan" hint="correlated signals" />
          <StatCard label="Assets" :value="(incident.related_asset_ids || []).length" accent="green" hint="unique, counted once" />
          <StatCard label="Confidence" :value="Math.round((incident.confidence || 0) * 100) + '%'" accent="yellow" hint="mean of unique events" />
        </div>

        <!-- Score explanation -->
        <section class="panel mt-6 p-6">
          <div class="mb-1 flex items-center justify-between">
            <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Why this score</h2>
            <span class="font-mono text-[10px] text-gray-600">model {{ incident.score_explanation?.model_version }}</span>
          </div>
          <p class="mb-4 text-[11px] text-gray-600">{{ incident.score_explanation?.disclaimer }}</p>
          <div class="space-y-2.5">
            <div v-for="factor in incident.score_explanation?.factors || []" :key="factor.factor" class="flex items-center gap-3">
              <span class="w-52 shrink-0 truncate font-mono text-xs text-gray-400" :title="factor.detail">{{ factor.factor }}</span>
              <div class="h-2 grow rounded-full bg-white/5">
                <div class="h-2 rounded-full bg-cyan-400/60" :style="{ width: `${factor.weight ? Math.round((factor.points / factor.weight) * 100) : 0}%` }" />
              </div>
              <span class="w-24 shrink-0 text-right font-mono text-xs text-gray-400">+{{ factor.points }} / {{ factor.weight }}</span>
            </div>
          </div>
          <p class="mt-3 font-mono text-[11px] text-gray-500">
            Σ {{ incident.priority_score }}/100 → {{ incident.priority }}
          </p>
        </section>

        <!-- Correlation evidence -->
        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Why these events were grouped</h2>
          <ul class="space-y-2">
            <li v-for="(evidence, index) in incident.correlation_evidence || []" :key="index" class="flex items-start gap-3 text-sm">
              <span class="shrink-0 rounded-full border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-gray-400">{{ evidence.dimension }}</span>
              <p class="text-gray-400">{{ evidence.detail }}</p>
            </li>
          </ul>
        </section>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <!-- Related events -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Related events</h2>
            <AsyncState :loading="events.loading.value" :error="events.error.value" :empty="!eventRows.length"
                        empty-text="No events attached." @retry="events.load">
              <ul class="divide-y divide-white/[0.05]">
                <li v-for="event in eventRows" :key="event.id" class="py-2.5 text-sm">
                  <p class="font-mono text-[12px] text-gray-200">
                    {{ event.event_type }}
                    <span v-if="event.occurrences > 1" class="text-amber-400/80">×{{ event.occurrences }}</span>
                  </p>
                  <p class="font-mono text-[11px] text-gray-600">
                    {{ intelCategoryLabel(event.event_category) }} · {{ event.source_module }}
                    · {{ Math.round((event.confidence || 0) * 100) }}% · {{ timeAgo(event.occurred_at) }}
                  </p>
                </li>
              </ul>
            </AsyncState>
          </section>

          <!-- Recommendations -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recommended review steps</h2>
            <AsyncState :loading="recommendations.loading.value" :error="recommendations.error.value"
                        :empty="!recommendationRows.length" empty-text="No recommendations."
                        @retry="recommendations.load">
              <ul class="space-y-2.5">
                <li v-for="(step, index) in recommendationRows" :key="index" class="flex items-start gap-3 text-sm">
                  <span :class="['mt-0.5 shrink-0 rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider',
                                 step.kind === 'authorization_note' ? 'border-amber-400/30 bg-amber-400/10 text-amber-300'
                                 : step.kind === 'disclaimer' ? 'border-white/15 bg-white/5 text-gray-500'
                                 : 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300']">
                    {{ step.kind === 'authorization_note' ? 'scope' : step.kind === 'disclaimer' ? 'note' : 'review' }}
                  </span>
                  <p class="text-gray-300">{{ step.text }}</p>
                </li>
              </ul>
            </AsyncState>
          </section>
        </div>

        <!-- Feedback + timeline -->
        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <section class="panel p-6">
            <h2 class="mb-2 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Your feedback</h2>
            <p class="mb-4 text-[11px] text-gray-600">Feedback tunes your personal feed only — it never silently changes global scoring.</p>
            <div class="flex flex-wrap gap-2">
              <button v-for="(label, type) in FEEDBACK_TYPE_LABELS" :key="type"
                      class="btn-ghost text-[11px]" :disabled="sendingFeedback"
                      @click="sendFeedback(type)">{{ label }}</button>
            </div>
            <p v-if="feedbackMessage" class="mt-3 font-mono text-[11px] text-emerald-300">{{ feedbackMessage }}</p>
          </section>

          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Timeline & audit</h2>
            <ul class="space-y-2">
              <li v-for="(entry, index) in incident.status_history || []" :key="index" class="flex items-center justify-between gap-3 text-sm">
                <div class="flex items-center gap-2">
                  <span :class="['rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider', INCIDENT_STATUS_CLASSES[entry.status] || '']">{{ entry.status }}</span>
                  <span class="font-mono text-[11px] text-gray-500">{{ entry.actor }}</span>
                  <span v-if="entry.note" class="truncate text-[11px] text-gray-600">— {{ entry.note }}</span>
                </div>
                <span class="shrink-0 font-mono text-[10px] text-gray-600">{{ timeAgo(entry.at) }}</span>
              </li>
            </ul>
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
  FEEDBACK_TYPE_LABELS, INCIDENT_STATUS_CLASSES, incidentStatusLabel,
  intelCategoryLabel, timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const route = useRoute()
const incidentId = computed(() => route.params.id)

const { data, error, loading, load } = useApi(() => api.intelligenceIncident(incidentId.value))
const incident = computed(() => data.value?.data ?? null)

const events = useApi(() => api.incidentRelatedEvents(incidentId.value, { per_page: 50 }))
const recommendations = useApi(() => api.incidentRecommendations(incidentId.value))
const eventRows = computed(() => events.data.value?.data ?? [])
const recommendationRows = computed(() => recommendations.data.value?.data ?? [])

const acting = ref(false)
const actionError = ref('')
const assignee = ref('')
const sendingFeedback = ref(false)
const feedbackMessage = ref('')

const TRANSITIONS = {
  OPEN: ['acknowledge', 'resolve', 'dismiss'],
  ACKNOWLEDGED: ['investigate', 'resolve', 'dismiss'],
  INVESTIGATING: ['resolve', 'dismiss'],
  RESOLVED: ['reopen'],
  DISMISSED: ['reopen'],
  REOPENED: ['acknowledge', 'resolve', 'dismiss'],
}
const LABELS = {
  acknowledge: 'Acknowledge', investigate: 'Investigate', resolve: 'Resolve',
  dismiss: 'Dismiss', reopen: 'Reopen',
}

const availableActions = computed(() =>
  (TRANSITIONS[incident.value?.status] || []).map((key) => ({ key, label: LABELS[key] })))

async function runAction(action) {
  acting.value = true
  actionError.value = ''
  try {
    const actor = { actor: 'dashboard' }
    if (action === 'acknowledge') await api.acknowledgeIncident(incidentId.value, actor)
    else if (action === 'resolve') await api.resolveIncident(incidentId.value, actor)
    else if (action === 'dismiss') await api.dismissIncident(incidentId.value, actor)
    else if (action === 'investigate') await api.updateIntelligenceIncident(incidentId.value, { status: 'INVESTIGATING', actor: 'dashboard' })
    else if (action === 'reopen') await api.updateIntelligenceIncident(incidentId.value, { status: 'REOPENED', actor: 'dashboard' })
    else if (action === 'assign') await api.assignIncident(incidentId.value, { assignee: assignee.value || null, actor: 'dashboard' })
    await load()
  } catch (err) {
    actionError.value = err?.message || 'Action failed.'
  } finally {
    acting.value = false
  }
}

async function sendFeedback(type) {
  sendingFeedback.value = true
  feedbackMessage.value = ''
  try {
    await api.submitIncidentFeedback(incidentId.value, {
      feedback_type: type, user_id: 'dashboard',
    })
    feedbackMessage.value = 'Feedback recorded — thank you.'
  } catch (err) {
    feedbackMessage.value = err?.message || 'Failed to record feedback.'
  } finally {
    sendingFeedback.value = false
  }
}
</script>
