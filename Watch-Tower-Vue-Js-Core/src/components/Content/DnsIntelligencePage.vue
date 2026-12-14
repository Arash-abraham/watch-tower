<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="DNS Intelligence"
      subtitle="Historical DNS observations. Snapshots are append-only; changes raise DNS_RECORD_* events."
    />

    <div class="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <input v-model.trim="filters.hostname" class="field lg:col-span-2" placeholder="Hostname (exact, e.g. api.example.com)" @keyup.enter="applyFilters" />
      <select v-model="filters.record_type" class="field" @change="applyFilters">
        <option value="">All record types</option>
        <option v-for="type in RECORD_TYPES" :key="type" :value="type">{{ type }}</option>
      </select>
      <input v-model.trim="filters.q" class="field" placeholder="Search value…" @keyup.enter="applyFilters" />
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No DNS observations yet."
      empty-hint="DNS resolution is an active operation and only runs for explicitly IN_SCOPE assets."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[760px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Hostname</th>
              <th class="px-4 py-3">Type</th>
              <th class="px-4 py-3">Value</th>
              <th class="px-4 py-3">TTL</th>
              <th class="px-4 py-3">Provider</th>
              <th class="px-4 py-3">Observed</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="record in rows" :key="record.id" class="row-hover">
              <td class="max-w-[220px] truncate px-4 py-3 font-mono text-[12px] text-gray-200">{{ record.hostname }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-cyan-400/80">{{ record.record_type }}</td>
              <td class="max-w-[260px] truncate px-4 py-3 font-mono text-[12px] text-gray-300">{{ record.value }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-500">{{ record.ttl ?? '—' }}</td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-500">{{ record.provider || '—' }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ formatDateTime(record.observed_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>

    <!-- Recent DNS change events -->
    <section class="panel mt-8 p-6">
      <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Recent DNS changes</h2>
      <AsyncState :loading="changes.loading.value" :error="changes.error.value" :empty="!changeRows.length"
                  empty-text="No DNS change events recorded." @retry="changes.load">
        <ul class="divide-y divide-white/[0.05]">
          <li v-for="event in changeRows" :key="event.id" class="flex items-center justify-between gap-4 py-2.5 text-sm">
            <div class="min-w-0">
              <p class="text-gray-200">{{ assetEventLabel(event.event_type) }}</p>
              <p class="truncate font-mono text-[11px] text-gray-600">{{ changeDetail(event) }}</p>
            </div>
            <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ timeAgo(event.timestamp) }}</span>
          </li>
        </ul>
      </AsyncState>
    </section>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { assetEventLabel, formatDateTime, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const RECORD_TYPES = ['A', 'AAAA', 'CNAME', 'MX', 'NS', 'TXT', 'SOA', 'CAA']

const filters = reactive({ hostname: '', record_type: '', q: '' })
const page = ref(1)

const { data, error, loading, load } = useApi(() =>
  api.dnsRecords({
    page: page.value,
    per_page: 25,
    hostname: filters.hostname || undefined,
    record_type: filters.record_type || undefined,
    q: filters.q || undefined,
  }),
)

const changes = useApi(() => api.assetEvents({ event_type: 'DNS_RECORD_ADDED', per_page: 10 }))

const rows = computed(() => data.value?.data ?? [])
const lastPage = computed(() => data.value?.meta?.last_page ?? 1)
const total = computed(() => data.value?.meta?.total ?? null)
const changeRows = computed(() => changes.data.value?.data ?? [])

function applyFilters() {
  page.value = 1
  load()
}

function goPage(target) {
  page.value = target
  load()
}

function changeDetail(event) {
  const payload = event.new_value || event.previous_value
  if (!payload || typeof payload !== 'object') return event.source || ''
  return [payload.record_type, payload.value].filter(Boolean).join(' ')
}
</script>
