<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      title="Exposure Review"
      subtitle="Observations flagged by conservative advisory and end-of-life matching. Everything on this page is a review signal — nothing here is a confirmed vulnerability."
    >
      <template #actions>
        <RouterLink to="/technology/inventory" class="btn-ghost text-xs">Inventory</RouterLink>
        <RouterLink to="/technology" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <div class="mb-6 rounded-xl border border-amber-400/20 bg-amber-400/5 px-4 py-3 text-[12px] text-amber-200/90">
      <strong class="font-semibold">Not vulnerability findings.</strong>
      Labels are derived from version comparison against advisory (OSV/GHSA/NVD) and end-of-life
      reference data. Version detection is conservative and advisories may not apply to this
      deployment. Verify manually before reporting anything.
    </div>

    <div class="panel mb-6 flex flex-wrap items-end gap-3 p-4">
      <label class="field w-48">
        <span>Label</span>
        <select v-model="label" @change="applyFilters">
          <option v-for="(text, key) in TECH_EXPOSURE_LABELS" :key="key" :value="key">{{ text }}</option>
        </select>
      </label>
      <label class="field grow">
        <span>Search</span>
        <input v-model.trim="q" type="search" placeholder="technology or hostname…" @keyup.enter="applyFilters" />
      </label>
      <button class="btn-primary text-xs" @click="applyFilters">Apply</button>
    </div>

    <AsyncState :loading="loading" :error="error" :empty="!rows.length"
                empty-text="No observations carry exposure labels right now." @retry="load">
      <ul class="space-y-3">
        <li v-for="row in rows" :key="row.id" class="panel p-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="min-w-0">
              <p class="truncate text-sm text-gray-200">
                <RouterLink :to="`/technology/catalog/${encodeURIComponent(row.technology)}`" class="hover:text-cyan-300">
                  {{ row.display_name || row.technology }}
                </RouterLink>
                <span v-if="row.version" class="font-mono text-[12px] text-gray-500">v{{ row.version }} ({{ row.version_precision }})</span>
                <span v-else class="font-mono text-[12px] text-gray-500">version unknown</span>
              </p>
              <p class="truncate font-mono text-[11px] text-gray-600">
                <RouterLink v-if="row.asset_id" :to="`/assets/${row.asset_id}`" class="hover:text-cyan-300">{{ row.hostname }}</RouterLink>
                <span v-else>{{ row.hostname }}</span>
                · evaluated {{ timeAgo(row.exposure?.evaluated_at) }}
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-1.5">
              <span v-for="item in row.exposure?.labels || []" :key="item"
                    :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', TECH_EXPOSURE_CLASSES[item] || '']">
                {{ techExposureLabel(item) }}
              </span>
            </div>
          </div>

          <ul v-if="(row.exposure?.matches || []).length" class="mt-3 space-y-1.5 border-t border-white/[0.05] pt-3">
            <li v-for="match in row.exposure.matches.slice(0, 5)" :key="match.advisory_id" class="flex items-center justify-between gap-3 text-[12px]">
              <a :href="match.url" target="_blank" rel="noopener noreferrer" class="truncate font-mono text-cyan-400/90 hover:text-cyan-300">
                {{ match.advisory_id }}
              </a>
              <span class="shrink-0 font-mono text-[10px] text-gray-600">{{ match.source }} · {{ match.match }}</span>
            </li>
          </ul>
          <p v-if="(row.exposure?.notes || []).length" class="mt-2 font-mono text-[11px] text-gray-500">
            {{ row.exposure.notes.join(' · ') }}
          </p>
        </li>
      </ul>

      <Pagination :page="page" :last-page="lastPage" :total="total" @update:page="goPage" />
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  TECH_EXPOSURE_CLASSES,
  TECH_EXPOSURE_LABELS,
  techExposureLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const route = useRoute()
const page = ref(1)
const label = ref(typeof route.query.label === 'string' && route.query.label
  ? route.query.label
  : 'POSSIBLE_EXPOSURE')
const q = ref('')

const { data, error, loading, load } = useApi(() =>
  api.technologyObservations({
    page: page.value,
    per_page: 25,
    label: label.value,
    q: q.value || undefined,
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
