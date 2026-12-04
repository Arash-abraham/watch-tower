<template>
  <div class="container-page py-10">
    <PageHeader
      badge="PROGRAM COMPARISON"
      title="Compare Programs"
      subtitle="Side-by-side stored facts: advertised rewards, scope statistics, coverage and priority rank. No win/loss prediction is asserted anywhere in this view."
    >
      <template #actions>
        <RouterLink to="/strategy" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <div class="grid gap-6 xl:grid-cols-5">
      <!-- Picker -->
      <section class="panel p-5 xl:col-span-2">
        <div class="mb-3 flex items-center justify-between gap-3">
          <h2 class="font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Pick 2–6 programs</h2>
          <input v-model.trim="search" type="search" class="w-40 rounded-lg border border-white/[0.08] bg-white/[0.04] px-3 py-1.5 text-xs text-gray-200 outline-none focus:border-cyan-400/40" placeholder="Filter programs…" />
        </div>
        <div class="max-h-[520px] space-y-1.5 overflow-y-auto pr-1">
          <label v-for="program in filteredPrograms" :key="program.id"
                 class="flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 transition-colors"
                 :class="selected.includes(program.id) ? 'border-cyan-400/30 bg-cyan-400/[0.06]' : 'border-white/[0.05] hover:border-white/10'">
            <input type="checkbox" class="accent-cyan-400" :value="program.id" :checked="selected.includes(program.id)"
                   @change="toggle(program.id)" />
            <span class="min-w-0">
              <span class="block truncate text-sm text-gray-200">{{ program.name || program.slug }}</span>
              <span class="block font-mono text-[10px] text-gray-600">{{ sourceLabel(program.source) }} · {{ program.slug }}</span>
            </span>
          </label>
          <p v-if="!filteredPrograms.length" class="py-4 text-center text-xs text-gray-500">No programs match.</p>
        </div>
        <div class="mt-4 flex items-center justify-between gap-3 border-t border-white/[0.06] pt-4">
          <p class="text-[11px] text-gray-600">{{ selected.length }}/6 selected</p>
          <div class="flex gap-2">
            <button class="btn-ghost text-xs" :disabled="selected.length < 2 || busy" @click="runComparison(false)">Compare</button>
            <button class="btn-primary text-xs" :disabled="selected.length < 2 || busy" @click="runComparison(true)">Compare &amp; save</button>
          </div>
        </div>
        <p v-if="error" class="mt-3 rounded-lg border border-red-400/25 bg-red-500/5 px-3 py-2 text-xs text-red-300">{{ error }}</p>
      </section>

      <!-- Result table -->
      <section class="panel p-5 xl:col-span-3">
        <h2 class="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-gray-500">Side-by-side</h2>
        <div v-if="comparison" class="overflow-x-auto">
          <table class="w-full min-w-[560px] text-left text-xs">
            <thead>
              <tr class="border-b border-white/[0.08]">
                <th class="px-2 py-2 font-mono text-[10px] uppercase tracking-[0.12em] text-gray-600">Attribute</th>
                <th v-for="row in comparison.rows" :key="row.program_id" class="px-2 py-2">
                  <RouterLink :to="`/strategy/programs/${row.program_id}`" class="text-[11px] text-gray-200 hover:text-cyan-300">{{ row.program_name }}</RouterLink>
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-white/[0.05]">
              <tr v-for="attr in attributes" :key="attr.key">
                <td class="px-2 py-2 font-mono text-[10px] uppercase tracking-[0.12em] text-gray-600">{{ attr.label }}</td>
                <td v-for="row in comparison.rows" :key="row.program_id" class="px-2 py-2 text-gray-300">{{ formatCell(attr, row) }}</td>
              </tr>
            </tbody>
          </table>
          <p class="mt-4 font-mono text-[10px] leading-relaxed text-gray-600">
            {{ comparison.disclaimer || 'Stored facts and evidence only. No win/loss prediction, payout probability, or expected value is asserted.' }}
          </p>
        </div>
        <p v-else class="py-16 text-center text-sm text-gray-500">Select programs and run a comparison.</p>

        <!-- Saved comparisons -->
        <div class="mt-6 border-t border-white/[0.06] pt-5">
          <div class="mb-2 flex items-center justify-between">
            <h3 class="font-mono text-[10px] uppercase tracking-[0.14em] text-gray-600">Saved comparisons</h3>
            <button class="font-mono text-[10px] text-cyan-400/70 hover:text-cyan-300" @click="loadSaved">refresh</button>
          </div>
          <ul v-if="saved.length" class="space-y-1.5">
            <li v-for="item in saved" :key="item.id" class="flex items-center justify-between gap-3 rounded-lg border border-white/[0.05] px-3 py-2">
              <button class="min-w-0 truncate text-left text-[11px] text-gray-400 hover:text-gray-200" @click="loadSavedInto(item)">
                {{ (item.rows || []).map((r) => r.program_name).join(' vs ') }}
                <span class="ml-2 font-mono text-[10px] text-gray-600">{{ timeAgo(item.created_at) }}</span>
              </button>
              <button class="shrink-0 font-mono text-[10px] text-red-400/70 hover:text-red-300" @click="removeSaved(item.id)">delete</button>
            </li>
          </ul>
          <p v-else class="text-[11px] text-gray-600">Nothing saved yet.</p>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../../services/api'
import { formatMoney, sourceLabel, timeAgo } from '../../utils/format'
import PageHeader from '../ui/PageHeader.vue'

const search = ref('')
const programs = ref([])
const selected = ref([])
const comparison = ref(null)
const saved = ref([])
const busy = ref(false)
const error = ref('')

const attributes = [
  { key: 'active', label: 'Active' },
  { key: 'offers_bounties', label: 'Offers bounties' },
  { key: 'max_bounty', label: 'Advertised max' },
  { key: 'scope_entry_count', label: 'Scope entries' },
  { key: 'technology_count', label: 'Technologies' },
  { key: 'total_in_scope_assets', label: 'In-scope assets' },
  { key: 'coverage_pct', label: 'Coverage' },
  { key: 'open_recommendations', label: 'Open recommendations' },
  { key: 'priority_total', label: 'Priority score' },
  { key: 'priority_category', label: 'Priority band' },
  { key: 'confidence', label: 'Confidence' },
  { key: 'data_quality', label: 'Data quality' },
]

const filteredPrograms = computed(() => {
  const term = search.value.toLowerCase()
  if (!term) return programs.value
  return programs.value.filter((p) =>
    `${p.name} ${p.slug} ${p.source}`.toLowerCase().includes(term))
})

onMounted(async () => {
  try {
    const response = await api.programs({ per_page: 100 })
    programs.value = response?.data ?? []
  } catch (exception) {
    error.value = exception?.message || 'Could not load programs.'
  }
  await loadSaved()
})

function toggle(id) {
  const index = selected.value.indexOf(id)
  if (index >= 0) {
    selected.value.splice(index, 1)
    return
  }
  if (selected.value.length >= 6) return
  selected.value.push(id)
}

async function runComparison(persist) {
  busy.value = true
  error.value = ''
  try {
    const response = persist
      ? await api.storeComparison(selected.value)
      : await api.comparePrograms(selected.value)
    comparison.value = response?.data ?? response
    await loadSaved()
  } catch (exception) {
    error.value = exception?.message || 'Comparison failed.'
  } finally {
    busy.value = false
  }
}

async function loadSaved() {
  try {
    const response = await api.comparisons({ per_page: 10 })
    saved.value = response?.data ?? []
  } catch {
    saved.value = []
  }
}

function loadSavedInto(item) {
  comparison.value = { rows: item.rows || [], disclaimer: item.disclaimer, generated_at: item.created_at }
}

async function removeSaved(id) {
  try {
    await api.deleteComparison(id)
    saved.value = saved.value.filter((item) => item.id !== id)
  } catch {
    /* keep the list; next refresh reconciles */
  }
}

function formatCell(attr, row) {
  const value = row[attr.key]
  switch (attr.key) {
    case 'active':
    case 'offers_bounties':
      return value == null ? '—' : value ? 'yes' : 'no'
    case 'max_bounty':
      return formatMoney(value, row.currency) || 'not advertised'
    case 'coverage_pct':
      return value == null ? '—' : `${Math.round(Number(value) * 100)}%`
    case 'confidence':
      return value == null ? '—' : `${Math.round(Number(value) * 100)}%`
    case 'priority_total':
      return value == null ? '—' : Number(value).toFixed(1)
    case 'priority_category':
      return value ? String(value).replace(/_/g, ' ').toLowerCase() : '—'
    default:
      return value === null || value === undefined ? '—' : String(value)
  }
}
</script>
