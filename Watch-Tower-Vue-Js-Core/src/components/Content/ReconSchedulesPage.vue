<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SMART RECONNAISSANCE"
      title="Execution Schedules"
      subtitle="Recurring workflow executions per program. Claims are atomic — a restart never double-enqueues, and missed schedules fire at most once."
    >
      <template #actions>
        <RouterLink to="/recon/workflows" class="btn-ghost text-xs">Catalog</RouterLink>
        <RouterLink to="/recon/runs" class="btn-ghost text-xs">Runs</RouterLink>
      </template>
    </PageHeader>

    <!-- Create schedule -->
    <section class="panel mb-8 p-6">
      <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">New schedule</h2>
      <div class="grid gap-3 lg:grid-cols-4">
        <select v-model="form.workflow_id" class="field">
          <option value="">Select workflow…</option>
          <option v-for="workflow in workflows" :key="workflow.id" :value="workflow.id" :disabled="!workflow.enabled">
            {{ workflow.name }}{{ workflow.enabled ? '' : ' (disabled)' }}
          </option>
        </select>
        <input v-model="form.program_id" class="field" placeholder="Program ID (24-hex)…" autocomplete="off" />
        <select v-model="form.schedule_type" class="field">
          <option value="hourly">hourly</option>
          <option value="daily">daily</option>
          <option value="weekly">weekly</option>
          <option value="cron">cron</option>
        </select>
        <select v-model="form.timezone" class="field">
          <option v-for="tz in TIMEZONES" :key="tz" :value="tz">{{ tz }}</option>
        </select>
      </div>
      <div class="mt-3 grid gap-3 lg:grid-cols-4">
        <input v-if="form.schedule_type !== 'cron'" v-model.number="form.hour" type="number" min="0" max="23" class="field" placeholder="hour (UTC / timezone)" :disabled="form.schedule_type === 'hourly'" />
        <input v-model.number="form.minute" type="number" min="0" max="59" class="field" placeholder="minute" />
        <select v-if="form.schedule_type === 'weekly'" v-model.number="form.day_of_week" class="field">
          <option v-for="(day, index) in WEEKDAYS" :key="day" :value="index">{{ day }}</option>
        </select>
        <input v-if="form.schedule_type === 'cron'" v-model="form.cron" class="field lg:col-span-2" placeholder="cron (minute hour day month weekday, e.g. 30 6 * * 1)" autocomplete="off" />
        <button class="btn-primary text-xs" :disabled="!canSubmit || submitting" @click="create">
          {{ submitting ? 'Creating…' : 'Create schedule' }}
        </button>
      </div>
      <p v-if="formError" class="mt-3 text-xs text-red-400">{{ formError }}</p>
      <p v-if="formInfo" class="mt-3 text-xs text-emerald-400">{{ formInfo }}</p>
    </section>

    <!-- Schedules table -->
    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No schedules yet."
      empty-hint="Create one above; the Python scheduler claims due runs atomically."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[860px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Workflow</th>
              <th class="px-4 py-3">Program</th>
              <th class="px-4 py-3">Cadence</th>
              <th class="px-4 py-3">Timezone</th>
              <th class="px-4 py-3">Next run</th>
              <th class="px-4 py-3">Enabled</th>
              <th class="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="schedule in rows" :key="schedule.id" class="row-hover">
              <td class="max-w-[220px] truncate px-4 py-3 text-gray-200">{{ schedule.workflow_name || schedule.workflow_key }}</td>
              <td class="max-w-[160px] truncate px-4 py-3 font-mono text-[11px] text-gray-500">{{ schedule.program_id || 'all' }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-400">{{ cadence(schedule) }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-500">{{ schedule.timezone }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-400">{{ schedule.enabled ? formatDateTime(schedule.next_run_at) : 'paused' }}</td>
              <td class="px-4 py-3">
                <button class="relative h-6 w-11 rounded-full border transition-colors" :class="schedule.enabled ? 'border-emerald-400/40 bg-emerald-400/20' : 'border-white/15 bg-white/5'" @click="toggle(schedule)">
                  <span class="absolute top-0.5 h-4 w-4 rounded-full bg-gray-300 transition-all" :class="schedule.enabled ? 'left-6' : 'left-1'" />
                </button>
              </td>
              <td class="px-4 py-3 text-right">
                <button class="rounded-lg border border-red-400/30 px-2.5 py-1 text-[11px] text-red-300 hover:bg-red-500/10" @click="remove(schedule)">Delete</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { formatDateTime } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const TIMEZONES = ['UTC', 'Europe/Berlin', 'Europe/London', 'America/New_York', 'America/Chicago', 'America/Los_Angeles', 'Asia/Singapore', 'Asia/Tokyo', 'Australia/Sydney']

const form = reactive({
  workflow_id: '',
  program_id: '',
  schedule_type: 'daily',
  timezone: 'UTC',
  hour: 6,
  minute: 0,
  day_of_week: 0,
  cron: '',
})
const submitting = ref(false)
const formError = ref('')
const formInfo = ref('')

const { data, error, loading, load } = useApi(() => api.workflowSchedules(), { refreshInterval: 30000 })
const workflowsRequest = useApi(() => api.workflows({ per_page: 100 }))

const rows = computed(() => data.value?.data ?? data.value ?? [])
const workflows = computed(() => workflowsRequest.data.value?.data ?? [])

const canSubmit = computed(() => {
  if (!form.workflow_id || !form.program_id) return false
  if (form.schedule_type === 'cron') return form.cron.trim().split(/\s+/).length === 5
  return true
})

function cadence(schedule) {
  if (schedule.schedule_type === 'cron') return `cron: ${schedule.cron}`
  if (schedule.schedule_type === 'hourly') return `hourly at :${String(schedule.minute).padStart(2, '0')}`
  if (schedule.schedule_type === 'daily') return `daily at ${String(schedule.hour).padStart(2, '0')}:${String(schedule.minute).padStart(2, '0')}`
  return `weekly on ${WEEKDAYS[schedule.day_of_week] ?? schedule.day_of_week} at ${String(schedule.hour).padStart(2, '0')}:${String(schedule.minute).padStart(2, '0')}`
}

async function create() {
  if (!canSubmit.value) return
  submitting.value = true
  formError.value = ''
  formInfo.value = ''
  try {
    const payload = {
      workflow_id: form.workflow_id,
      program_id: form.program_id.trim(),
      schedule_type: form.schedule_type,
      timezone: form.timezone,
      minute: Number(form.minute) || 0,
    }
    if (form.schedule_type !== 'hourly') payload.hour = Number(form.hour) || 0
    if (form.schedule_type === 'weekly') payload.day_of_week = Number(form.day_of_week) || 0
    if (form.schedule_type === 'cron') payload.cron = form.cron.trim()
    await api.createWorkflowSchedule(payload)
    formInfo.value = 'Schedule created. The Python scheduler claims due runs atomically.'
    load()
  } catch (exception) {
    formError.value = exception?.message || 'Could not create the schedule'
  } finally {
    submitting.value = false
  }
}

async function toggle(schedule) {
  try {
    await api.updateWorkflowSchedule(schedule.id, { enabled: !schedule.enabled })
    load()
  } catch (exception) {
    formError.value = exception?.message || 'Could not toggle the schedule'
  }
}

async function remove(schedule) {
  try {
    await api.deleteWorkflowSchedule(schedule.id)
    load()
  } catch (exception) {
    formError.value = exception?.message || 'Could not delete the schedule'
  }
}
</script>
