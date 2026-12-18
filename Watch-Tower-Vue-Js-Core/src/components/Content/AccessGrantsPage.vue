<template>
  <div class="pt-24 pb-16 text-white">
    <div class="container-page">
      <PageHeader
        badge="ACCESS"
        title="Access grants"
        subtitle="Per-program roles decided by operators — no implicit administrator bypass exists"
      >
        <template #actions>
          <button class="btn-ghost text-xs" @click="load">Refresh</button>
        </template>
      </PageHeader>

      <div class="grid gap-6 lg:grid-cols-3">
        <!-- Create / update grant -->
        <div class="panel p-5">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">
            Grant access
          </h2>

          <label class="mb-3 block">
            <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">
              Grantee e-mail
            </span>
            <input
              v-model.trim="form.email"
              type="email"
              class="field font-mono"
              placeholder="researcher@example.com"
            />
          </label>

          <label class="mb-3 block">
            <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">
              Program
            </span>
            <select v-model="form.program_id" class="field cursor-pointer">
              <option value="" disabled>Select program…</option>
              <option v-for="program in programs" :key="program.id" :value="program.id">
                {{ program.program_name || program.slug || program.id }}
              </option>
            </select>
          </label>

          <label class="mb-4 block">
            <span class="mb-1.5 block text-[11px] uppercase tracking-wider text-gray-600">Role</span>
            <select v-model="form.role" class="field cursor-pointer">
              <option value="viewer">viewer — read only</option>
              <option value="researcher">researcher — read + review + evidence</option>
              <option value="admin">admin — full program administration</option>
            </select>
          </label>

          <button
            class="btn-primary w-full text-xs"
            :disabled="busy || !form.email || !form.program_id"
            @click="createGrant"
          >
            {{ busy ? 'Saving…' : 'Grant access' }}
          </button>

          <p v-if="actionError" role="alert" class="mt-3 text-[12px] text-red-300">
            {{ actionError }}
          </p>
          <p v-if="actionOk" class="mt-3 text-[12px] text-emerald-300">{{ actionOk }}</p>

          <p class="mt-4 text-[11px] leading-relaxed text-gray-600">
            Re-granting an e-mail that was revoked revives the grant. Roles map to abilities:
            viewer → read; researcher → read + review + evidence; admin → all.
          </p>
        </div>

        <!-- Live grants -->
        <div class="panel p-5 lg:col-span-2">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-widest text-gray-500">
            Live grants
          </h2>

          <AsyncState
            :loading="loading"
            :error="error"
            :empty="!loading && !error && grants.length === 0"
            empty-text="No active grants yet."
            empty-hint="Grants appear here after an operator assigns a role to a program."
            @retry="load"
          >
            <ul class="divide-y divide-white/[0.06]">
              <li
                v-for="grant in grants"
                :key="grant.id"
                class="flex flex-wrap items-center gap-3 py-3"
              >
                <div class="min-w-0 flex-1">
                  <p class="truncate font-mono text-[13px] text-gray-200">
                    {{ grant.user_email || grant.user_id }}
                  </p>
                  <p class="truncate font-mono text-[10px] text-gray-600">
                    {{ grant.program_id }}
                  </p>
                </div>
                <span
                  class="rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
                  :class="roleClass(grant.role)"
                >
                  {{ grant.role }}
                </span>
                <span class="font-mono text-[10px] text-gray-700">
                  {{ formatDateTime(grant.created_at) }}
                </span>
                <button
                  class="rounded-lg border border-red-400/30 px-2.5 py-1.5 text-[10px] uppercase tracking-wider text-red-300/80 transition-colors hover:bg-red-500/10"
                  :disabled="busy"
                  @click="revoke(grant)"
                >
                  Revoke
                </button>
              </li>
            </ul>
          </AsyncState>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api, ApiError } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { formatDateTime } from '../../utils/format'
import PageHeader from '../ui/PageHeader.vue'
import AsyncState from '../ui/AsyncState.vue'

const busy = ref(false)
const actionError = ref(null)
const actionOk = ref(null)
const form = reactive({ email: '', program_id: '', role: 'researcher' })

const { data, loading, error, load } = useApi(
  () => api.accessGrants({ per_page: 50 }),
  { immediate: true }
)

const grants = computed(() => data.value?.data ?? [])
const programs = ref([])

api
  .programs({ per_page: 100 })
  .then((result) => {
    programs.value = result.data ?? []
  })
  .catch(() => {
    programs.value = []
  })

async function createGrant() {
  busy.value = true
  actionError.value = null
  actionOk.value = null
  try {
    const result = await api.createAccessGrant({
      email: form.email,
      program_id: form.program_id,
      role: form.role,
    })
    actionOk.value = `Granted ${result.data?.role ?? form.role} on ${form.program_id}.`
    form.email = ''
    await load()
  } catch (exception) {
    actionError.value = exception instanceof ApiError ? exception.message : 'Grant failed.'
  } finally {
    busy.value = false
  }
}

async function revoke(grant) {
  busy.value = true
  actionError.value = null
  actionOk.value = null
  try {
    await api.revokeAccessGrant(grant.id)
    actionOk.value = `Revoked ${grant.role} grant.`
    await load()
  } catch (exception) {
    actionError.value = exception instanceof ApiError ? exception.message : 'Revoke failed.'
  } finally {
    busy.value = false
  }
}

function roleClass(role) {
  if (role === 'admin') return 'border-purple-400/40 bg-purple-500/10 text-purple-300'
  if (role === 'researcher') return 'border-cyan-400/40 bg-cyan-500/10 text-cyan-300'
  return 'border-white/15 bg-white/[0.04] text-gray-400'
}
</script>
