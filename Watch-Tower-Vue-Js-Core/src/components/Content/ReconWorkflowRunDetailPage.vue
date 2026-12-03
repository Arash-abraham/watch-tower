<template>
  <div class="container-page py-10">
    <PageHeader
      :badge="`RUN · ${run?.trigger || ''}`"
      title="Workflow Run"
      :subtitle="run ? `${run.workflow_name || run.workflow_key} · created ${timeAgo(run.created_at)}` : ''"
    >
      <template #actions>
        <RouterLink to="/recon/runs" class="btn-ghost text-xs">← All runs</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="loadAll">
      <div v-if="run">
        <!-- Status strip -->
        <section class="panel p-6">
          <div class="flex flex-wrap items-center gap-4">
            <span :class="['rounded-full border px-3 py-1 font-mono text-[11px] uppercase tracking-wider', RUN_STATUS_CLASSES[run.status] || '']">{{ run.status }}</span>
            <div class="h-2 w-48 overflow-hidden rounded-full bg-white/5">
              <div class="h-2 rounded-full bg-cyan-400/70 transition-all" :style="{ width: `${Math.round((run.progress || 0) * 100)}%` }" />
            </div>
            <span class="font-mono text-xs text-gray-500">{{ Math.round((run.progress || 0) * 100) }}% · {{ run.succeeded_targets }} ok / {{ run.failed_targets }} failed / {{ run.target_count }} targets</span>
            <div class="ml-auto flex gap-2">
              <button v-if="run.status === 'RUNNING'" class="rounded-lg border border-amber-400/30 px-2.5 py-1 text-[11px] text-amber-300 hover:bg-amber-400/10" @click="pause">Pause</button>
              <button v-if="run.status === 'PAUSED'" class="rounded-lg border border-cyan-400/30 px-2.5 py-1 text-[11px] text-cyan-300 hover:bg-cyan-400/10" @click="resume">Resume</button>
              <button v-if="!isTerminal" class="rounded-lg border border-red-400/30 px-2.5 py-1 text-[11px] text-red-300 hover:bg-red-500/10" @click="cancel">Cancel</button>
            </div>
          </div>
          <p v-if="run.error_summary" class="mt-3 rounded-lg border border-red-400/20 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ run.error_summary }}</p>
          <div v-if="(run.warnings || []).length" class="mt-3">
            <p class="font-mono text-[10px] uppercase tracking-wider text-amber-400/80">Warnings</p>
            <ul class="mt-1 list-inside list-disc text-xs text-amber-300/80">
              <li v-for="(warning, index) in run.warnings" :key="index">{{ warning }}</li>
            </ul>
          </div>
        </section>

        <div class="mt-6 grid gap-6 lg:grid-cols-5">
          <!-- Steps -->
          <section class="panel p-6 lg:col-span-3">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Steps</h2>
            <ol v-if="steps.length" class="relative space-y-4 border-l border-white/10 pl-6">
              <li v-for="step in steps" :key="step.id" class="relative">
                <span :class="['absolute -left-[31px] top-1 h-3 w-3 rounded-full border', stepDot(step.status)]" />
                <div class="flex flex-wrap items-baseline justify-between gap-2">
                  <p class="text-sm text-gray-200">{{ step.index }}. {{ step.name }}</p>
                  <p class="font-mono text-[10px] uppercase tracking-wider text-gray-500">
                    {{ step.status }}{{ step.duration_ms != null ? ` · ${step.duration_ms} ms` : '' }}{{ step.retry_count ? ` · retry ${step.retry_count}` : '' }}
                  </p>
                </div>
                <p class="font-mono text-[10px] text-gray-600">{{ step.step_type }}{{ step.depends_on?.length ? ` · depends on ${step.depends_on.join(', ')}` : '' }}</p>
                <p v-if="step.error" class="mt-1 font-mono text-[10px] text-red-400/90">{{ step.error }}</p>
              </li>
            </ol>
            <p v-else class="text-sm text-gray-500">Steps appear once the engine starts the run.</p>
          </section>

          <!-- Meta + artifacts -->
          <div class="space-y-6 lg:col-span-2">
            <section class="panel p-6">
              <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Execution metadata</h2>
              <dl class="space-y-1.5 text-xs text-gray-400">
                <div class="flex justify-between gap-2"><dt>run id</dt><dd class="truncate font-mono text-gray-500">{{ run.id }}</dd></div>
                <div class="flex justify-between gap-2"><dt>program</dt><dd class="truncate font-mono text-gray-500">{{ run.program_id || '—' }}</dd></div>
                <div class="flex justify-between gap-2"><dt>current step</dt><dd class="font-mono text-gray-500">{{ run.current_step || '—' }}</dd></div>
                <div class="flex justify-between gap-2"><dt>started</dt><dd>{{ formatDateTime(run.started_at) }}</dd></div>
                <div class="flex justify-between gap-2"><dt>finished</dt><dd>{{ formatDateTime(run.finished_at) }}</dd></div>
                <div class="flex justify-between gap-2"><dt>artifacts</dt><dd class="font-mono text-gray-500">{{ run.artifact_count }}</dd></div>
                <div class="flex justify-between gap-2"><dt>discovered assets</dt><dd class="font-mono text-gray-500">{{ run.discovered_assets }}</dd></div>
                <div class="flex justify-between gap-2"><dt>recovery attempts</dt><dd class="font-mono text-gray-500">{{ run.recovery_count }}</dd></div>
              </dl>
            </section>

            <section class="panel p-6">
              <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Artifacts</h2>
              <ul v-if="artifacts.length" class="space-y-2">
                <li v-for="artifact in artifacts" :key="artifact.id" class="rounded-lg border border-white/[0.06] px-3 py-2">
                  <div class="flex items-center justify-between gap-2">
                    <p class="truncate font-mono text-[11px] text-gray-300">{{ artifact.name }}</p>
                    <span class="shrink-0 font-mono text-[10px] text-gray-500">{{ artifact.record_count }} rec{{ artifact.truncated ? ' · truncated' : '' }}</span>
                  </div>
                  <p class="font-mono text-[10px] text-gray-600">{{ artifact.artifact_type }} · {{ formatDateTime(artifact.created_at) }}</p>
                </li>
              </ul>
              <p v-else class="text-sm text-gray-500">No artifacts recorded yet.</p>
            </section>
          </div>
        </div>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { RUN_STATUS_CLASSES, formatDateTime, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const props = defineProps({ id: { type: String, required: true } })

const route = useRoute()
const runId = computed(() => props.id || route.params.id)
const run = ref(null)
const steps = ref([])
const artifacts = ref([])
const loading = ref(true)
const error = ref(null)
let timer = null

const TERMINAL = ['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED']
const isTerminal = computed(() => TERMINAL.includes(run.value?.status))

async function loadAll() {
  error.value = null
  try {
    const [runResponse, stepsResponse, artifactsResponse] = await Promise.all([
      api.workflowRun(runId.value),
      api.workflowRunSteps(runId.value),
      api.workflowRunArtifacts(runId.value),
    ])
    run.value = runResponse.data ?? runResponse
    steps.value = stepsResponse.data ?? stepsResponse ?? []
    artifacts.value = artifactsResponse.data ?? artifactsResponse ?? []
  } catch (exception) {
    error.value = exception?.message || 'Could not load the run'
  } finally {
    loading.value = false
  }
}

async function cancel() { await api.cancelWorkflowRun(runId.value); loadAll() }
async function pause() { await api.pauseWorkflowRun(runId.value); loadAll() }
async function resume() { await api.resumeWorkflowRun(runId.value); loadAll() }

function stepDot(status) {
  if (status === 'COMPLETED') return 'border-emerald-400/60 bg-emerald-400/30'
  if (status === 'FAILED') return 'border-red-400/60 bg-red-400/30'
  if (status === 'RUNNING') return 'border-cyan-400/60 bg-cyan-400/30 animate-pulse'
  return 'border-white/20 bg-white/5'
}

onMounted(() => {
  loadAll()
  timer = setInterval(() => { if (!isTerminal.value) loadAll() }, 10000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>
