<template>
  <div class="container-page py-10">
    <PageHeader
      badge="PROGRAM INTELLIGENCE"
      title="Research Plans"
      subtitle="Structured, evidence-linked plans for authorized research windows. A plan is guidance — it never grants authorization and never launches anything by itself."
    >
      <template #actions>
        <RouterLink to="/strategy" class="btn-ghost text-xs">Overview</RouterLink>
        <RouterLink to="/strategy/recommendations" class="btn-ghost text-xs">Recommendations</RouterLink>
      </template>
    </PageHeader>

    <!-- Create plan -->
    <section class="panel mb-6 p-5">
      <button class="flex w-full items-center justify-between gap-3 text-left" @click="createOpen = !createOpen">
        <span class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">New research plan</span>
        <span class="font-mono text-xs text-cyan-400/80">{{ createOpen ? '−' : '+' }}</span>
      </button>
      <form v-if="createOpen" class="mt-4 grid gap-3 sm:grid-cols-2" @submit.prevent="submitPlan">
        <label class="field sm:col-span-2">
          <span>Program</span>
          <select v-model="draft.program_id" required @change="loadProgramAssets">
            <option value="" disabled>Select a program…</option>
            <option v-for="program in programOptions" :key="program.id" :value="program.id">
              {{ program.name || program.slug || program.id }} · {{ sourceLabel(program.source) }}
            </option>
          </select>
        </label>
        <label class="field">
          <span>Title (optional)</span>
          <input v-model.trim="draft.title" type="text" placeholder="e.g. Triage new API surface" maxlength="200" />
        </label>
        <label class="field">
          <span>Priority (0-100)</span>
          <input v-model.number="draft.priority_score" type="number" min="0" max="100" step="1" placeholder="50" />
        </label>
        <label class="field sm:col-span-2">
          <span>Objective</span>
          <textarea v-model.trim="draft.objective" required rows="2" maxlength="1000" placeholder="What should be investigated, and why — written from evidence, not from effort."></textarea>
        </label>
        <div class="sm:col-span-2 flex flex-wrap items-center justify-between gap-3">
          <p class="text-[11px] text-gray-600">Drafts start as DRAFT. Marking READY re-checks every linked asset against stored scope authorization.</p>
          <button type="submit" class="btn-primary text-xs" :disabled="creating || !draft.program_id || !draft.objective">
            {{ creating ? 'Creating…' : 'Create draft plan' }}
          </button>
        </div>
      </form>
      <p v-if="createError" class="mt-3 rounded-lg border border-red-400/25 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ createError }}</p>
    </section>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-44">
        <span>Status</span>
        <select v-model="filters.status" @change="applyFilters">
          <option value="">All</option>
          <option v-for="(label, key) in PLAN_STATUS_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field w-52">
        <span>Program ID</span>
        <input v-model.trim="filters.program_id" type="search" placeholder="filter by program_id…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
      <p v-if="actionError" class="w-full rounded-lg border border-red-400/25 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ actionError }}</p>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No research plans yet."
                empty-hint="Convert an accepted recommendation or create a draft plan above."
                @retry="load">
      <ul class="space-y-3">
        <li v-for="plan in rows" :key="plan.id" class="panel p-5">
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="min-w-0 grow">
              <div class="flex flex-wrap items-center gap-2">
                <span :class="['rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider', PLAN_STATUS_CLASSES[plan.status] || '']">{{ PLAN_STATUS_LABELS[plan.status] || plan.status }}</span>
                <span v-if="plan.owner" class="font-mono text-[10px] uppercase tracking-wider text-gray-600">owner: {{ plan.owner }}</span>
              </div>
              <p class="mt-2 text-sm font-semibold text-gray-100">{{ plan.title }}</p>
              <p class="mt-1 max-w-2xl text-xs leading-relaxed text-gray-500">{{ plan.objective }}</p>
              <div class="mt-2 flex flex-wrap gap-3 font-mono text-[10px] text-gray-600">
                <span><span class="text-gray-500">priority</span> {{ plan.priority_score ?? '—' }}</span>
                <span><span class="text-gray-500">confidence</span> {{ plan.confidence != null ? `${Math.round(plan.confidence * 100)}%` : '—' }}</span>
                <span><span class="text-gray-500">assets</span> {{ (plan.asset_ids || []).length }}</span>
                <span v-if="plan.permissions"><span class="text-gray-500">all in scope</span> {{ plan.permissions.all_assets_authorized === null ? 'n/a (program-level)' : plan.permissions.all_assets_authorized ? 'yes' : 'NO' }}</span>
                <span><span class="text-gray-500">updated</span> {{ timeAgo(plan.updated_at) }}</span>
              </div>
            </div>
            <div class="flex shrink-0 flex-col items-end gap-1.5">
              <div class="flex flex-wrap justify-end gap-1.5">
                <button v-if="plan.status === 'DRAFT'" class="btn-ghost text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'READY')">Mark READY</button>
                <button v-if="plan.status === 'READY'" class="btn-primary text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'IN_PROGRESS')">Start</button>
                <button v-if="['READY', 'IN_PROGRESS'].includes(plan.status)" class="btn-ghost text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'PAUSED')">Pause</button>
                <button v-if="['IN_PROGRESS', 'PAUSED'].includes(plan.status)" class="btn-primary text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'COMPLETED')">Complete</button>
                <button v-if="plan.status === 'PAUSED'" class="btn-ghost text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'IN_PROGRESS')">Resume</button>
                <button v-if="plan.status !== 'ARCHIVED'" class="btn-ghost text-[11px]" :disabled="busy === plan.id" @click="setStatus(plan, 'ARCHIVED')">Archive</button>
              </div>
              <RouterLink v-if="plan.program_id" :to="`/strategy/programs/${plan.program_id}`" class="font-mono text-[10px] text-cyan-400/70 hover:text-cyan-300">open program →</RouterLink>
            </div>
          </div>
        </li>
      </ul>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>

    <p class="mt-6 font-mono text-[10px] leading-relaxed text-gray-600">
      Plans never launch automation and never grant authorization. READY requires every linked asset to hold stored IN_SCOPE authorization at the moment of activation.
    </p>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  PLAN_STATUS_CLASSES, PLAN_STATUS_LABELS, sourceLabel, timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const filters = ref({ status: '', program_id: '' })
const busy = ref(null)
const actionError = ref('')
const createOpen = ref(false)
const creating = ref(false)
const createError = ref('')
const draft = ref({ program_id: '', title: '', objective: '', priority_score: 50 })
const programOptions = ref([])

const { data, error, loading, load } = useApi(() =>
  api.researchPlans({
    page: page.value,
    per_page: 25,
    status: filters.value.status || undefined,
    program_id: filters.value.program_id || undefined,
  }),
)

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)

onMounted(async () => {
  try {
    const response = await api.programs({ per_page: 100 })
    programOptions.value = response?.data ?? []
  } catch {
    programOptions.value = []
  }
})

function loadProgramAssets() {
  // Assets are optional for plans; drafting at program level is allowed.
}

async function submitPlan() {
  creating.value = true
  createError.value = ''
  try {
    await api.createResearchPlan({
      program_id: draft.value.program_id,
      title: draft.value.title || undefined,
      objective: draft.value.objective,
      priority_score: draft.value.priority_score ?? 50,
      asset_ids: [],
    })
    draft.value = { program_id: '', title: '', objective: '', priority_score: 50 }
    createOpen.value = false
    page.value = 1
    await load()
  } catch (exception) {
    createError.value = exception?.message || 'Could not create the plan.'
  } finally {
    creating.value = false
  }
}

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

async function setStatus(plan, status) {
  busy.value = plan.id
  actionError.value = ''
  try {
    await api.setResearchPlanStatus(plan.id, status, `set via dashboard`)
    await load()
  } catch (exception) {
    actionError.value = exception?.message || 'Status change failed.'
  } finally {
    busy.value = null
  }
}
</script>
