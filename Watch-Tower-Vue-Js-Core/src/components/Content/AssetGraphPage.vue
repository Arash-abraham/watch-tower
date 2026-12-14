<template>
  <div class="container-page py-10">
    <PageHeader
      badge="ASSET INTELLIGENCE"
      title="Relationship Graph"
      subtitle="Interactive graph around one asset. The server bounds depth and edge counts; relationships are intelligence, not authorization."
    />

    <!-- Controls -->
    <div class="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <div class="relative lg:col-span-2">
        <input
          v-model.trim="search"
          class="field"
          placeholder="Search an asset to start from…"
          @input="debouncedSearch"
        />
        <div v-if="suggestions.length" class="absolute z-20 mt-1 w-full overflow-hidden rounded-xl border border-white/10 bg-[#0a0f16] shadow-xl">
          <button
            v-for="item in suggestions"
            :key="item.id"
            class="block w-full truncate px-3 py-2 text-left font-mono text-xs text-gray-300 hover:bg-cyan-400/10 hover:text-cyan-300"
            @click="selectRoot(item)"
          >
            {{ item.display_value || item.canonical_value }}
            <span class="ml-2 text-gray-600">{{ item.asset_type }}</span>
          </button>
        </div>
      </div>
      <select v-model.number="depth" class="field" @change="loadGraph">
        <option :value="1">Depth 1</option>
        <option :value="2">Depth 2</option>
        <option :value="3">Depth 3</option>
      </select>
      <select v-model="typeFilter" class="field" @change="loadGraph">
        <option value="">All relationship types</option>
        <option v-for="type in REL_TYPES" :key="type" :value="type">{{ type }}</option>
      </select>
      <button class="btn-primary text-xs" :disabled="!rootId" @click="loadGraph">Render</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!graph"
      empty-text="Pick an asset to render its relationship graph."
      @retry="loadGraph"
    >
      <div v-if="graph" class="grid gap-6 lg:grid-cols-[1fr,320px]">
        <!-- SVG canvas -->
        <div class="panel relative h-[560px] overflow-hidden">
          <p v-if="graph.truncated" class="absolute left-3 top-3 z-10 rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 font-mono text-[10px] text-amber-300">
            graph truncated at server limit
          </p>
          <svg
            ref="svgEl"
            class="h-full w-full cursor-grab active:cursor-grabbing"
            @wheel.prevent="onWheel"
            @mousedown="startPan"
            @mousemove="onPan"
            @mouseup="stopPan"
            @mouseleave="stopPan"
          >
            <g :transform="`translate(${pan.x},${pan.y}) scale(${zoom})`">
              <line
                v-for="edge in layout.edges"
                :key="edge.id"
                :x1="edge.x1" :y1="edge.y1" :x2="edge.x2" :y2="edge.y2"
                :class="edge.highlighted ? 'stroke-cyan-300/70' : 'stroke-white/15'"
                stroke-width="1.2"
              />
              <g
                v-for="node in layout.nodes"
                :key="node.id"
                :transform="`translate(${node.x},${node.y})`"
                class="cursor-pointer"
                @click.stop="selectNode(node)"
              >
                <circle
                  :r="node.id === rootId ? 11 : 7"
                  :class="[nodeColor(node), selected?.id === node.id ? 'stroke-cyan-300' : 'stroke-transparent']"
                  stroke-width="2.5"
                />
                <text
                  :y="node.id === rootId ? 24 : 18"
                  text-anchor="middle"
                  class="fill-gray-400 font-mono"
                  :font-size="10 / Math.sqrt(zoom)"
                >{{ shortLabel(node) }}</text>
              </g>
            </g>
          </svg>
        </div>

        <!-- Details panel -->
        <aside class="panel h-[560px] overflow-y-auto p-5">
          <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">
            {{ selected ? 'Node details' : 'Legend' }}
          </h2>

          <div v-if="selected">
            <p class="break-all font-mono text-sm text-gray-200">{{ selected.display_value || selected.canonical_value }}</p>
            <p class="mt-1 text-xs text-gray-500">{{ assetTypeLabel(selected.asset_type) }}</p>
            <span :class="['mt-3 inline-block rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider', SCOPE_STATUS_CLASSES[selected.scope_status] || '']">
              {{ scopeStatusLabel(selected.scope_status) }}
            </span>
            <dl class="mt-4 space-y-2 text-xs">
              <div class="flex justify-between"><dt class="text-gray-500">Status</dt><dd class="text-gray-300">{{ selected.status }}</dd></div>
              <div class="flex justify-between"><dt class="text-gray-500">Confidence</dt><dd class="text-gray-300">{{ Math.round((selected.confidence || 0) * 100) }}%</dd></div>
              <div class="flex justify-between"><dt class="text-gray-500">First seen</dt><dd class="text-gray-300">{{ formatDateTime(selected.first_seen) }}</dd></div>
              <div class="flex justify-between"><dt class="text-gray-500">Last seen</dt><dd class="text-gray-300">{{ formatDateTime(selected.last_seen) }}</dd></div>
            </dl>

            <h3 class="mb-2 mt-5 font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">Edges</h3>
            <ul class="space-y-1.5">
              <li v-for="edge in selectedEdges" :key="edge.id" class="truncate font-mono text-[11px] text-gray-400">
                <span class="text-cyan-400/80">{{ edge.relationship_type }}</span>
                · {{ edge.evidence || edge.provider || '' }}
              </li>
            </ul>

            <div class="mt-5 flex gap-2">
              <RouterLink :to="`/assets/${selected.id}`" class="btn-ghost text-xs">Open detail</RouterLink>
              <button class="btn-ghost text-xs" @click="expandFrom(selected)">Expand from here</button>
            </div>
          </div>

          <ul v-else class="space-y-2 text-xs text-gray-400">
            <li v-for="(color, type) in LEGEND" :key="type" class="flex items-center gap-2">
              <span class="h-2.5 w-2.5 rounded-full" :class="color"></span>{{ assetTypeLabel(type) }}
            </li>
            <li class="pt-3 text-gray-600">Click a node for details. Scroll to zoom, drag to pan. Double-click “Expand from here” to recentre.</li>
          </ul>
        </aside>
      </div>
    </AsyncState>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import {
  SCOPE_STATUS_CLASSES,
  assetTypeLabel,
  formatDateTime,
  scopeStatusLabel,
} from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'

const REL_TYPES = [
  'HAS_SUBDOMAIN', 'RESOLVES_TO', 'HOSTED_ON', 'ANNOUNCED_BY_ASN', 'USES_CERTIFICATE',
  'USES_TECHNOLOGY', 'DISCOVERED_BY', 'ASSOCIATED_WITH_PROGRAM', 'REDIRECTS_TO',
]

const LEGEND = {
  DOMAIN: 'bg-cyan-400', SUBDOMAIN: 'bg-blue-400', IP: 'bg-emerald-400', ASN: 'bg-amber-400',
  CERTIFICATE: 'bg-fuchsia-400', TECHNOLOGY: 'bg-violet-400', DISCOVERY_SOURCE: 'bg-gray-500',
}

const route = useRoute()
const search = ref('')
const suggestions = ref([])
const rootId = ref('')
const depth = ref(2)
const typeFilter = ref('')
const graph = ref(null)
const loading = ref(false)
const error = ref(null)
const selected = ref(null)

const zoom = ref(1)
const pan = reactive({ x: 0, y: 0 })
const svgEl = ref(null)
let panning = null
let searchTimer = null

onMounted(() => {
  if (route.query.asset) {
    rootId.value = String(route.query.asset)
    loadGraph()
  }
})

function debouncedSearch() {
  clearTimeout(searchTimer)
  if (!search.value) {
    suggestions.value = []
    return
  }
  searchTimer = setTimeout(async () => {
    try {
      const response = await api.assets({ q: search.value, per_page: 8 })
      suggestions.value = response.data || []
    } catch {
      suggestions.value = []
    }
  }, 300)
}

function selectRoot(item) {
  rootId.value = item.id
  search.value = item.display_value || item.canonical_value
  suggestions.value = []
  loadGraph()
}

async function loadGraph() {
  if (!rootId.value) return
  loading.value = true
  error.value = null
  selected.value = null
  try {
    const response = await api.relationshipGraph({
      asset_id: rootId.value,
      depth: depth.value,
      limit: 150,
      type: typeFilter.value || undefined,
    })
    graph.value = response.data
    zoom.value = 1
    pan.x = 0
    pan.y = 0
  } catch (exception) {
    error.value = exception?.message || 'Could not load the graph'
    graph.value = null
  } finally {
    loading.value = false
  }
}

function expandFrom(node) {
  rootId.value = node.id
  loadGraph()
}

/**
 * Deterministic radial layout: root in the centre, neighbours on
 * rings by BFS distance. Cheap, dependency-free and stable.
 */
const layout = computed(() => {
  if (!graph.value) return { nodes: [], edges: [] }
  const width = 760
  const height = 540
  const cx = width / 2
  const cy = height / 2

  const nodes = graph.value.nodes || []
  const edges = graph.value.edges || []

  // BFS distances from the root.
  const adjacency = new Map()
  for (const edge of edges) {
    if (!adjacency.has(edge.source_asset_id)) adjacency.set(edge.source_asset_id, [])
    if (!adjacency.has(edge.target_asset_id)) adjacency.set(edge.target_asset_id, [])
    adjacency.get(edge.source_asset_id).push(edge.target_asset_id)
    adjacency.get(edge.target_asset_id).push(edge.source_asset_id)
  }
  const distance = new Map([[graph.value.root_id, 0]])
  const queue = [graph.value.root_id]
  while (queue.length) {
    const current = queue.shift()
    for (const next of adjacency.get(current) || []) {
      if (!distance.has(next)) {
        distance.set(next, distance.get(current) + 1)
        queue.push(next)
      }
    }
  }

  const rings = new Map()
  for (const node of nodes) {
    const ring = distance.get(node.id) ?? 3
    if (!rings.has(ring)) rings.set(ring, [])
    rings.get(ring).push(node)
  }

  const positioned = new Map()
  const laidOut = []
  for (const [ring, ringNodes] of [...rings.entries()].sort((a, b) => a[0] - b[0])) {
    const radius = ring === 0 ? 0 : 90 + (ring - 1) * 120
    ringNodes.forEach((node, index) => {
      const angle = (index / ringNodes.length) * Math.PI * 2 + ring * 0.5
      const x = cx + radius * Math.cos(angle)
      const y = cy + radius * Math.sin(angle)
      positioned.set(node.id, { x, y })
      laidOut.push({ ...node, x, y })
    })
  }

  const laidOutEdges = edges
    .filter((edge) => positioned.has(edge.source_asset_id) && positioned.has(edge.target_asset_id))
    .map((edge) => ({
      ...edge,
      x1: positioned.get(edge.source_asset_id).x,
      y1: positioned.get(edge.source_asset_id).y,
      x2: positioned.get(edge.target_asset_id).x,
      y2: positioned.get(edge.target_asset_id).y,
      highlighted: selected.value
        ? edge.source_asset_id === selected.value.id || edge.target_asset_id === selected.value.id
        : false,
    }))

  return { nodes: laidOut, edges: laidOutEdges }
})

const selectedEdges = computed(() => {
  if (!selected.value || !graph.value) return []
  return (graph.value.edges || []).filter(
    (edge) => edge.source_asset_id === selected.value.id || edge.target_asset_id === selected.value.id,
  )
})

function selectNode(node) {
  selected.value = selected.value?.id === node.id ? null : node
}

function nodeColor(node) {
  const map = {
    DOMAIN: 'fill-cyan-400', SUBDOMAIN: 'fill-blue-400', IP: 'fill-emerald-400', ASN: 'fill-amber-400',
    CERTIFICATE: 'fill-fuchsia-400', TECHNOLOGY: 'fill-violet-400', DISCOVERY_SOURCE: 'fill-gray-500',
  }
  return map[node.asset_type] || 'fill-gray-400'
}

function shortLabel(node) {
  const label = node.display_value || node.canonical_value || ''
  return label.length > 24 ? label.slice(0, 22) + '…' : label
}

function onWheel(event) {
  const factor = event.deltaY < 0 ? 1.12 : 0.89
  zoom.value = Math.min(4, Math.max(0.3, zoom.value * factor))
}

function startPan(event) {
  panning = { x: event.clientX - pan.x, y: event.clientY - pan.y }
}

function onPan(event) {
  if (!panning) return
  pan.x = event.clientX - panning.x
  pan.y = event.clientY - panning.y
}

function stopPan() {
  panning = null
}
</script>
