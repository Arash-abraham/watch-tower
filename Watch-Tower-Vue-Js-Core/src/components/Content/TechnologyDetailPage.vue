<template>
  <div class="container-page py-10">
    <PageHeader
      badge="TECHNOLOGY INTELLIGENCE"
      :title="entry?.display_name || entry?.name || 'Technology'"
      :subtitle="entry ? `${techCategoryLabel(entry.category)} · first observed ${timeAgo(entry.first_observed)} · last observed ${timeAgo(entry.last_observed)}` : 'Catalog detail'"
    >
      <template #actions>
        <RouterLink to="/technology/inventory" class="btn-ghost text-xs">Inventory</RouterLink>
        <RouterLink to="/technology" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="entry">
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard label="Category" :value="techCategoryLabel(entry.category)" accent="cyan" hint="taxonomy" />
          <StatCard label="Observations" :value="observations.length" accent="cyan" hint="loaded (max 100)" />
          <StatCard label="Versions seen" :value="(entry.versions_seen || []).length" accent="green" hint="with explicit evidence" />
          <StatCard label="Advisories" :value="advisories.length" accent="red" hint="review signals" />
        </div>

        <section v-if="(entry.versions_seen || []).length" class="panel mt-6 p-6">
          <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Versions observed</h2>
          <div class="flex flex-wrap gap-2">
            <span v-for="version in entry.versions_seen" :key="version"
                  class="rounded-full border border-white/10 bg-white/5 px-2.5 py-1 font-mono text-xs text-gray-300">
              {{ version }}
            </span>
          </div>
        </section>

        <section class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Where it was observed</h2>
          <ul v-if="observations.length" class="divide-y divide-white/[0.05]">
            <li v-for="row in observations" :key="row.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
              <div class="min-w-0">
                <RouterLink v-if="row.asset_id" :to="`/assets/${row.asset_id}`" class="truncate font-mono text-[12px] text-gray-200 hover:text-cyan-300">
                  {{ row.hostname || row.asset_id }}
                </RouterLink>
                <p class="truncate font-mono text-[11px] text-gray-600">
                  {{ row.version ? `v${row.version} (${row.version_precision})` : 'version unknown' }}
                  · {{ row.detection_method || 'PASSIVE' }} · scope {{ row.scope_status_at_observation || 'UNKNOWN' }}
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', TECH_STATUS_CLASSES[row.status] || '']">{{ row.status }}</span>
                <span class="font-mono text-[11px] text-gray-600">{{ Math.round((row.confidence || 0) * 100) }}%</span>
              </div>
            </li>
          </ul>
          <p v-else class="text-sm text-gray-500">No observations loaded for this technology.</p>
        </section>

        <section class="panel mt-6 p-6">
          <h2 class="mb-2 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Advisories</h2>
          <p class="mb-4 text-[11px] text-gray-600">
            Reference data from OSV / GHSA / NVD. Matches are conservative review signals — never confirmed vulnerabilities.
          </p>
          <ul v-if="advisories.length" class="divide-y divide-white/[0.05]">
            <li v-for="advisory in advisories" :key="advisory.id" class="py-2.5 text-sm">
              <div class="flex items-center justify-between gap-3">
                <a :href="advisory.url" target="_blank" rel="noopener noreferrer" class="truncate font-mono text-[12px] text-cyan-400/90 hover:text-cyan-300">
                  {{ advisory.advisory_id }}
                </a>
                <span class="shrink-0 font-mono text-[10px] uppercase text-gray-600">{{ advisory.source }} · fetched {{ timeAgo(advisory.fetched_at) }}</span>
              </div>
              <p class="mt-1 truncate text-[12px] text-gray-400">{{ advisory.summary || 'no summary' }}</p>
            </li>
          </ul>
          <p v-else class="text-sm text-gray-500">No advisories recorded for this technology.</p>
        </section>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import { TECH_STATUS_CLASSES, techCategoryLabel, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const route = useRoute()

const { data, error, loading, load } = useApi(() => {
  const id = route.params.id
  return Promise.all([
    api.technologyCatalogEntry(id),
    api.technologyObservations({ technology: id, per_page: 100 }),
    api.technologyCatalogAdvisories(id),
  ])
})

const entry = computed(() => data.value?.[0]?.data ?? null)
const observations = computed(() => data.value?.[1]?.data ?? [])
const advisories = computed(() => data.value?.[2]?.data ?? [])
</script>
