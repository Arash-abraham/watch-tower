<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Certificate Intelligence"
      subtitle="Certificates observed through Certificate Transparency, deduplicated by identity and tracked across replacements."
    />

    <div class="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <input v-model.trim="filters.q" class="field lg:col-span-2" placeholder="Search CN, SAN or fingerprint…" @keyup.enter="applyFilters" />
      <select v-model="filters.expiring_days" class="field" @change="applyFilters">
        <option value="">Any expiry</option>
        <option value="7">Expiring in 7 days</option>
        <option value="30">Expiring in 30 days</option>
        <option value="90">Expiring in 90 days</option>
      </select>
      <button class="btn-ghost text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No certificates collected yet."
      empty-hint="Run a discovery job with the crtsh-certificates provider."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[860px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Common name</th>
              <th class="px-4 py-3">SANs</th>
              <th class="px-4 py-3">Issuer</th>
              <th class="px-4 py-3">Valid to</th>
              <th class="px-4 py-3">Identity</th>
              <th class="px-4 py-3">Last seen</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="cert in rows" :key="cert.id" class="row-hover">
              <td class="max-w-[220px] truncate px-4 py-3 font-mono text-[12px] text-gray-200">{{ cert.common_name || '—' }}</td>
              <td class="max-w-[220px] truncate px-4 py-3 font-mono text-[11px] text-gray-400">
                {{ (cert.sans || []).slice(0, 3).join(', ') }}<span v-if="(cert.sans || []).length > 3" class="text-gray-600"> +{{ cert.sans.length - 3 }}</span>
              </td>
              <td class="max-w-[200px] truncate px-4 py-3 text-xs text-gray-400">{{ cert.issuer || '—' }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs" :class="expiryClass(cert)">{{ formatDateTime(cert.valid_to) }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-600">{{ (cert.fingerprint || '').slice(0, 16) }}…</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(cert.last_seen) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { formatDateTime, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const filters = reactive({ q: '', expiring_days: '' })
const page = ref(1)

const { data, error, loading, load } = useApi(() =>
  api.certificates({
    page: page.value,
    per_page: 25,
    q: filters.q || undefined,
    expiring_days: filters.expiring_days || undefined,
  }),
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

function expiryClass(cert) {
  if (!cert.valid_to) return 'text-gray-500'
  const days = (new Date(cert.valid_to).getTime() - Date.now()) / 86400000
  if (days < 0) return 'text-red-400'
  if (days < 30) return 'text-amber-300'
  return 'text-gray-400'
}
</script>
