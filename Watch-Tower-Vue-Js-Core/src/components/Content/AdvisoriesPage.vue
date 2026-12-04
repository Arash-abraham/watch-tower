<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ADVISORY INTELLIGENCE"
      title="Public Advisory Feeds"
      subtitle="CISA Known Exploited Vulnerabilities and NVD records, stored with provenance. Listing here is a feed fact — never proof a tracked asset is exploitable."
    >
      <template #actions>
        <RouterLink to="/strategy" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-44">
        <span>Source</span>
        <select v-model="filters.source" @change="applyFilters">
          <option value="">All</option>
          <option value="cisa-kev">CISA KEV</option>
          <option value="nvd">NVD</option>
        </select>
      </label>
      <label class="field w-44">
        <span>Product</span>
        <input v-model.trim="filters.product" type="search" placeholder="e.g. nginx" @keyup.enter="applyFilters" />
      </label>
      <label class="field w-44">
        <span>CVE</span>
        <input v-model.trim="filters.q" type="search" placeholder="CVE-2024-…" @keyup.enter="applyFilters" />
      </label>
      <label class="flex items-center gap-2 pb-2 text-xs text-gray-400">
        <input v-model="kevOnly" type="checkbox" @change="applyFilters" /> KEV only
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No advisories stored yet."
                empty-hint="The Python collector ingests CISA KEV and NVD on its advisory sync pass."
                @retry="load">
      <ul class="space-y-3">
        <li v-for="adv in rows" :key="adv.id" class="panel p-4">
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="min-w-0 grow">
              <div class="flex flex-wrap items-center gap-2">
                <a :href="adv.source_url" target="_blank" rel="noopener" class="font-mono text-sm text-cyan-300/90 hover:text-cyan-300">{{ adv.cve_id }}</a>
                <span v-if="adv.kev_listed" class="rounded-full border border-red-400/30 bg-red-400/10 px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-red-300">KEV</span>
                <span v-if="adv.severity" class="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-gray-400">{{ adv.severity }}</span>
                <span class="font-mono text-[9px] uppercase tracking-wider text-gray-600">{{ adv.source }}</span>
              </div>
              <p class="mt-1.5 line-clamp-2 text-xs leading-relaxed text-gray-400">{{ adv.summary || adv.vulnerability_name }}</p>
              <p class="mt-1.5 font-mono text-[10px] text-gray-600">
                <span v-if="adv.product">product: <span class="text-gray-400">{{ adv.product }}</span> · </span>
                retrieved {{ timeAgo(adv.retrieved_at) }}
              </p>
            </div>
          </div>
        </li>
      </ul>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>

    <p class="mt-6 font-mono text-[10px] leading-relaxed text-gray-600">
      Advisory relevance is a review lead. Confirm applicability from version evidence and confirm scope authorization before any manual testing; exploitation is never attempted by this system.
    </p>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const page = ref(1)
const kevOnly = ref(false)
const filters = ref({ source: '', product: '', q: '' })

const { data, error, loading, load } = useApi(() =>
  api.advisories({
    page: page.value,
    per_page: 25,
    source: filters.value.source || undefined,
    product: filters.value.product || undefined,
    q: filters.value.q || undefined,
    kev_only: kevOnly.value ? 'true' : undefined,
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
</script>
