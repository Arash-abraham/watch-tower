<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Conflict Center"
      subtitle="Rules listed both in and out of scope. Conflicted assets stay CONFLICT — never silently promoted to in scope. Resolution is an audited, manual decision."
    >
      <template #actions>
        <select v-model="resolvedFilter" class="field max-w-[180px] text-xs" @change="applyFilters">
          <option value="false">Unresolved</option>
          <option value="true">Resolved</option>
        </select>
      </template>
    </PageHeader>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      :empty-text="resolvedFilter === 'false' ? 'No unresolved scope conflicts. Good.' : 'No resolved conflicts yet.'"
      @retry="load"
    >
      <div class="space-y-4">
        <section v-for="conflict in rows" :key="conflict.id" class="panel p-6">
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="min-w-0">
              <p class="font-mono text-[14px] text-gray-100">{{ conflict.value }}</p>
              <p class="mt-1 text-xs text-gray-500">
                {{ conflict.program_name || conflict.slug }} ({{ conflict.source }}) ·
                first seen v{{ conflict.first_version }} · {{ timeAgo(conflict.first_seen) }}
              </p>
              <div class="mt-3 grid gap-2 sm:grid-cols-2">
                <div class="rounded-lg border border-emerald-400/20 bg-emerald-400/5 px-3 py-2">
                  <p class="font-mono text-[10px] uppercase tracking-wider text-emerald-300/80">Listed in scope</p>
                  <p class="mt-1 font-mono text-[12px] text-gray-300">{{ conflict.in_rule?.value }} ({{ conflict.in_rule?.rule_type }})</p>
                </div>
                <div class="rounded-lg border border-red-400/20 bg-red-400/5 px-3 py-2">
                  <p class="font-mono text-[10px] uppercase tracking-wider text-red-300/80">Listed out of scope</p>
                  <p class="mt-1 font-mono text-[12px] text-gray-300">{{ conflict.out_rule?.value }} ({{ conflict.out_rule?.rule_type }})</p>
                </div>
              </div>
            </div>
            <div class="shrink-0">
              <span v-if="conflict.resolved" class="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 font-mono text-[10px] uppercase text-emerald-300">resolved</span>
              <span v-else class="rounded-full border border-fuchsia-400/30 bg-fuchsia-400/10 px-2 py-0.5 font-mono text-[10px] uppercase text-fuchsia-300">needs review</span>
            </div>
          </div>

          <!-- Resolution -->
          <div v-if="conflict.resolved" class="mt-4 rounded-lg border border-white/[0.06] px-3 py-2 text-xs text-gray-400">
            Resolved by <span class="font-mono text-gray-300">{{ conflict.resolved_by }}</span>
            {{ timeAgo(conflict.resolved_at) }}: {{ conflict.resolution }}
          </div>
          <div v-else class="mt-4">
            <button v-if="resolvingId !== conflict.id" class="btn-ghost text-xs" @click="startResolve(conflict)">Resolve…</button>
            <div v-else class="grid gap-2 lg:grid-cols-[1fr_200px_auto_auto]">
              <input v-model.trim="resolveForm.resolution" class="field" placeholder="Decision + evidence (min 5 chars), e.g. program owner confirmed the exclusion wins" />
              <input v-model.trim="resolveForm.actor" class="field" placeholder="Your name / handle" />
              <button class="btn-primary text-xs" :disabled="!canResolve || submitting" @click="submitResolve(conflict)">
                {{ submitting ? 'Saving…' : 'Confirm (audited)' }}
              </button>
              <button class="btn-ghost text-xs" @click="resolvingId = ''">Cancel</button>
            </div>
            <p v-if="resolveError && resolvingId === conflict.id" class="mt-2 text-xs text-red-400">{{ resolveError }}</p>
          </div>
        </section>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const resolvedFilter = ref('false')

const { data, error, loading, load } = useApi(() =>
  api.scopeConflicts({ page: page.value, per_page: 10, resolved: resolvedFilter.value }),
)

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

// --- resolution ------------------------------------------------------------
const resolvingId = ref('')
const resolveForm = reactive({ resolution: '', actor: '' })
const resolveError = ref('')
const submitting = ref(false)

const canResolve = computed(() => resolveForm.resolution.length >= 5 && resolveForm.actor.length >= 2)

function startResolve(conflict) {
  resolvingId.value = conflict.id
  resolveForm.resolution = ''
  resolveForm.actor = ''
  resolveError.value = ''
}

async function submitResolve(conflict) {
  if (!canResolve.value) return
  submitting.value = true
  resolveError.value = ''
  try {
    await api.resolveScopeConflict(conflict.id, { resolution: resolveForm.resolution, actor: resolveForm.actor })
    resolvingId.value = ''
    load()
  } catch (exception) {
    resolveError.value = exception?.message || 'Could not resolve the conflict'
  } finally {
    submitting.value = false
  }
}
</script>
