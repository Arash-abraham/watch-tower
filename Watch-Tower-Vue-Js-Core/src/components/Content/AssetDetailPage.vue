<template>
  <div class="container-page py-10">
    <AsyncState :loading="loading" :error="error" @retry="load">
      <div v-if="asset">
        <PageHeader
          badge="ASSET DETAIL"
          :title="asset.display_value || asset.canonical_value"
          :subtitle="`${assetTypeLabel(asset.asset_type)} · first seen ${formatDateTime(asset.first_seen)} · last seen ${timeAgo(asset.last_seen)}`"
        >
          <template #actions>
            <span :class="['rounded-full border px-3 py-1 text-[11px] uppercase tracking-wider', SCOPE_STATUS_CLASSES[asset.scope_status] || '']">
              {{ scopeStatusLabel(asset.scope_status) }}
            </span>
            <RouterLink :to="`/assets/graph?asset=${asset.id}`" class="btn-ghost text-xs">View graph</RouterLink>
          </template>
        </PageHeader>

        <!-- Overview -->
        <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="Status" :value="asset.status" accent="green" hint="observation state" />
          <StatCard label="Confidence" :value="Math.round((asset.confidence || 0) * 100) + '%'" accent="cyan" hint="aggregated across providers" />
          <StatCard label="Providers" :value="(asset.providers || []).length" accent="blue" hint="independent discovery paths" />
          <StatCard label="Programs" :value="(asset.program_ids || []).length" accent="yellow" hint="associated programs" />
        </div>

        <!-- Metadata -->
        <section v-if="metadataRows.length" class="panel mt-6 p-6">
          <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Metadata</h2>
          <dl class="grid gap-x-8 gap-y-2 sm:grid-cols-2">
            <div v-for="row in metadataRows" :key="row.key" class="flex justify-between gap-4 border-b border-white/[0.04] py-1.5 text-sm">
              <dt class="shrink-0 font-mono text-[11px] uppercase tracking-wider text-gray-500">{{ row.key }}</dt>
              <dd class="truncate text-right text-gray-300">{{ row.value }}</dd>
            </div>
          </dl>
        </section>

        <div class="mt-6 grid gap-6 lg:grid-cols-2">
          <!-- Relationships -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Relationships</h2>
            <AsyncState :loading="relationships.loading.value" :error="relationships.error.value" :empty="!edges.length"
                        empty-text="No relationships recorded." @retry="relationships.load">
              <ul class="divide-y divide-white/[0.05]">
                <li v-for="edge in edges" :key="edge.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div class="min-w-0">
                    <p class="truncate text-gray-200">
                      <span class="font-mono text-[11px] text-cyan-400/80">{{ edge.relationship_type }}</span>
                      <RouterLink :to="`/assets/${otherEnd(edge)}`" class="ml-2 text-gray-300 hover:text-cyan-300">
                        {{ nodeLabel(otherEnd(edge)) }}
                      </RouterLink>
                    </p>
                    <p class="truncate font-mono text-[11px] text-gray-600">{{ edge.evidence || edge.provider || '—' }}</p>
                  </div>
                  <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ Math.round((edge.confidence || 0) * 100) }}%</span>
                </li>
              </ul>
            </AsyncState>
          </section>

          <!-- Event timeline -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Event timeline</h2>
            <AsyncState :loading="history.loading.value" :error="history.error.value" :empty="!events.length"
                        empty-text="No events recorded." @retry="history.load">
              <ul class="divide-y divide-white/[0.05]">
                <li v-for="event in events" :key="event.id" class="py-2.5 text-sm">
                  <div class="flex items-center justify-between gap-3">
                    <span class="text-gray-200">{{ assetEventLabel(event.event_type) }}</span>
                    <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ formatDateTime(event.timestamp) }}</span>
                  </div>
                  <p v-if="eventDetail(event)" class="mt-0.5 truncate font-mono text-[11px] text-gray-500">{{ eventDetail(event) }}</p>
                </li>
              </ul>
            </AsyncState>
          </section>

          <!-- DNS records -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">DNS records</h2>
            <AsyncState :loading="dns.loading.value" :error="dns.error.value" :empty="!dnsRows.length"
                        empty-text="No DNS observations." empty-hint="DNS resolution only runs for IN_SCOPE assets." @retry="dns.load">
              <table class="w-full text-left text-sm">
                <tbody class="divide-y divide-white/[0.04]">
                  <tr v-for="record in dnsRows" :key="record.id">
                    <td class="py-2 pr-3 font-mono text-[11px] text-cyan-400/80">{{ record.record_type }}</td>
                    <td class="max-w-[220px] truncate py-2 pr-3 font-mono text-[12px] text-gray-300">{{ record.value }}</td>
                    <td class="whitespace-nowrap py-2 text-right font-mono text-[11px] text-gray-600">{{ timeAgo(record.observed_at) }}</td>
                  </tr>
                </tbody>
              </table>
            </AsyncState>
          </section>

          <!-- Certificates -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Certificates</h2>
            <AsyncState :loading="certificates.loading.value" :error="certificates.error.value" :empty="!certRows.length"
                        empty-text="No certificates linked." @retry="certificates.load">
              <ul class="divide-y divide-white/[0.05]">
                <li v-for="cert in certRows" :key="cert.id" class="py-2.5 text-sm">
                  <p class="truncate text-gray-200">{{ cert.common_name || cert.fingerprint.slice(0, 24) + '…' }}</p>
                  <p class="truncate font-mono text-[11px] text-gray-600">
                    {{ cert.issuer || 'unknown issuer' }} · expires {{ formatDateTime(cert.valid_to) }}
                  </p>
                </li>
              </ul>
            </AsyncState>
          </section>

          <!-- Technology intelligence -->
          <section class="panel p-6">
            <div class="mb-4 flex items-center justify-between gap-2">
              <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Technology</h2>
              <button
                v-if="asset.asset_type === 'SUBDOMAIN'"
                class="btn-ghost text-[11px]"
                :disabled="fingerprinting"
                title="Queues a scope-gated fingerprint job; only IN_SCOPE assets are ever contacted."
                @click="requestFingerprint"
              >
                {{ fingerprinting ? 'Queuing…' : 'Fingerprint' }}
              </button>
            </div>
            <p v-if="fingerprintMessage" class="mb-3 font-mono text-[11px]" :class="fingerprintFailed ? 'text-red-400' : 'text-emerald-300'">
              {{ fingerprintMessage }}
            </p>
            <AsyncState :loading="techIntel.loading.value" :error="techIntel.error.value" :empty="!techIntelRows.length && !techRows.length"
                        empty-text="No technology observations yet." @retry="techIntel.load">
              <ul v-if="techIntelRows.length" class="divide-y divide-white/[0.05]">
                <li v-for="tech in techIntelRows" :key="tech.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div class="min-w-0">
                    <p class="truncate text-gray-200">
                      <RouterLink :to="`/technology/catalog/${encodeURIComponent(tech.technology)}`" class="hover:text-cyan-300">
                        {{ tech.display_name || tech.technology }}
                      </RouterLink>
                      <span v-if="tech.version" class="text-gray-500">v{{ tech.version }} ({{ tech.version_precision }})</span>
                    </p>
                    <p class="truncate font-mono text-[11px] text-gray-600">
                      {{ techCategoryLabel(tech.category) }} · {{ tech.detection_method || 'PASSIVE' }}
                      <span v-if="(tech.exposure?.labels || []).length" class="text-amber-400/80"> · {{ tech.exposure.labels.map(techExposureLabel).join(', ') }}</span>
                    </p>
                  </div>
                  <div class="flex shrink-0 items-center gap-2">
                    <span :class="['rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider', TECH_STATUS_CLASSES[tech.status] || '']">{{ tech.status }}</span>
                    <span class="font-mono text-[11px] text-gray-600">{{ Math.round((tech.confidence || 0) * 100) }}%</span>
                  </div>
                </li>
              </ul>
              <ul v-else class="divide-y divide-white/[0.05]">
                <li v-for="tech in techRows" :key="tech.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div class="min-w-0">
                    <p class="truncate text-gray-200">{{ tech.name }} <span v-if="tech.version" class="text-gray-500">v{{ tech.version }}</span></p>
                    <p class="truncate font-mono text-[11px] text-gray-600">{{ tech.category || 'Other' }} · {{ tech.detection_method || 'passive' }}</p>
                  </div>
                  <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ Math.round((tech.confidence || 0) * 100) }}%</span>
                </li>
              </ul>
            </AsyncState>
          </section>

          <!-- Observations -->
          <section class="panel p-6">
            <h2 class="mb-4 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Observation history</h2>
            <AsyncState :loading="observations.loading.value" :error="observations.error.value" :empty="!observationRows.length"
                        empty-text="No observations recorded." @retry="observations.load">
              <ul class="divide-y divide-white/[0.05]">
                <li v-for="observation in observationRows" :key="observation.id" class="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div class="min-w-0">
                    <p class="truncate font-mono text-[12px] text-gray-300">{{ observation.provider }}</p>
                    <p class="truncate font-mono text-[11px] text-gray-600">{{ observation.observed_value }}</p>
                  </div>
                  <span class="shrink-0 font-mono text-[11px] text-gray-600">{{ formatDateTime(observation.observed_at) }}</span>
                </li>
              </ul>
            </AsyncState>
          </section>
        </div>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../../services/api'
import { useApi } from '../../composables/useApi'
import {
  SCOPE_STATUS_CLASSES,
  TECH_STATUS_CLASSES,
  assetEventLabel,
  assetTypeLabel,
  formatDateTime,
  scopeStatusLabel,
  techCategoryLabel,
  techExposureLabel,
  timeAgo,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import StatCard from '../ui/StatCard.vue'

const props = defineProps({ id: { type: String, required: true } })

const { data, error, loading, load } = useApi(() => api.asset(props.id))
const asset = computed(() => data.value?.data ?? null)

const relationships = useApi(() => api.assetRelationships(props.id, { limit: 50 }))
const history = useApi(() => api.assetHistory(props.id, { per_page: 25 }))
const dns = useApi(() => api.assetDns(props.id, { per_page: 25 }))
const certificates = useApi(() => api.assetCertificates(props.id))
const technologies = useApi(() => api.assetTechnologies(props.id))
const techIntel = useApi(() => api.assetTechnologyObservations(props.id))
const observations = useApi(() => api.assetObservations(props.id, { per_page: 25 }))

const fingerprinting = ref(false)
const fingerprintMessage = ref('')
const fingerprintFailed = ref(false)

async function requestFingerprint() {
  fingerprinting.value = true
  fingerprintMessage.value = ''
  fingerprintFailed.value = false
  try {
    const response = await api.fingerprintAsset(props.id)
    fingerprintMessage.value = response?.meta?.created === false
      ? 'A fingerprint job is already queued for this asset.'
      : 'Fingerprint job queued — the collector runs it after scope authorization.'
  } catch (err) {
    fingerprintFailed.value = true
    fingerprintMessage.value = err?.message || 'Failed to queue the fingerprint job.'
  } finally {
    fingerprinting.value = false
  }
}

const edges = computed(() => relationships.data.value?.data?.relationships ?? [])
const relatedAssets = computed(() => relationships.data.value?.data?.assets ?? [])
const events = computed(() => history.data.value?.data ?? [])
const dnsRows = computed(() => dns.data.value?.data ?? [])
const certRows = computed(() => certificates.data.value?.data ?? [])
const techRows = computed(() => technologies.data.value?.data ?? [])
const techIntelRows = computed(() => techIntel.data.value?.data ?? [])
const observationRows = computed(() => observations.data.value?.data ?? [])

const metadataRows = computed(() => {
  const metadata = asset.value?.metadata || {}
  return Object.entries(metadata)
    .filter(([, value]) => value !== null && value !== undefined && value !== '' && typeof value !== 'object')
    .slice(0, 20)
    .map(([key, value]) => ({ key, value: String(value) }))
})

function otherEnd(edge) {
  return edge.source_asset_id === props.id ? edge.target_asset_id : edge.source_asset_id
}

function nodeLabel(id) {
  const node = relatedAssets.value.find((item) => item.id === id)
  return node ? node.display_value || node.canonical_value : id.slice(0, 12) + '…'
}

function eventDetail(event) {
  const payload = event.new_value || event.previous_value
  if (!payload || typeof payload !== 'object') return ''
  return Object.entries(payload)
    .filter(([, value]) => typeof value !== 'object')
    .map(([key, value]) => `${key}: ${value}`)
    .join(' · ')
}
</script>
