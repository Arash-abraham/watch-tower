<template>
  <div class="container-page py-10">
    <PageHeader
      badge="SCOPE INTELLIGENCE"
      title="Scope Rules Explorer"
      subtitle="Search every normalized scope rule across all monitored programs. Inactive rules are kept for history, invalid rules never participate in matching."
    >
      <template #actions>
        <RouterLink to="/scope" class="btn-ghost text-xs">Overview</RouterLink>
      </template>
    </PageHeader>

    <!-- Filters -->
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <input v-model.trim="filters.q" class="field max-w-xs" placeholder="Search value… (e.g. example.com)" @keyup.enter="applyFilters" />
      <select v-model="filters.rule_type" class="field max-w-[200px]" @change="applyFilters">
        <option value="">All rule types</option>
        <option v-for="(label, type) in SCOPE_RULE_TYPE_LABELS" :key="type" :value="type">{{ label }}</option>
      </select>
      <select v-model="filters.inclusion" class="field max-w-[160px]" @change="applyFilters">
        <option value="">In + out</option>
        <option value="INCLUDE">In scope</option>
        <option value="EXCLUDE">Out of scope</option>
      </select>
      <select v-model="filters.source" class="field max-w-[160px]" @change="applyFilters">
        <option value="">All sources</option>
        <option v-for="s in SOURCES" :key="s" :value="s">{{ s }}</option>
      </select>
      <select v-model="filters.active" class="field max-w-[150px]" @change="applyFilters">
        <option value="">Any state</option>
        <option value="true">Active</option>
        <option value="false">Inactive</option>
      </select>
      <button class="btn-primary text-xs" @click="applyFilters">Search</button>
    </div>

    <AsyncState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="No scope rules match this search."
      empty-hint="Rules are populated when the collector snapshots program scopes."
      @retry="load"
    >
      <div class="panel overflow-x-auto">
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead>
            <tr class="border-b border-white/[0.06] font-mono text-[10px] uppercase tracking-[0.14em] text-gray-500">
              <th class="px-4 py-3">Rule</th>
              <th class="px-4 py-3">Type</th>
              <th class="px-4 py-3">Inclusion</th>
              <th class="px-4 py-3">Program</th>
              <th class="px-4 py-3">State</th>
              <th class="px-4 py-3">Versions</th>
              <th class="px-4 py-3">Last seen</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-white/[0.04]">
            <tr v-for="rule in rows" :key="rule.id" class="row-hover">
              <td class="max-w-[280px] px-4 py-3">
                <p class="truncate font-mono text-[12px] text-gray-200" :title="rule.normalized_value || rule.value">
                  {{ rule.normalized_value || rule.value }}
                </p>
                <p v-if="(rule.originals || []).length > 1" class="truncate font-mono text-[10px] text-gray-600">
                  {{ rule.originals.length }} raw variants merged
                </p>
              </td>
              <td class="px-4 py-3 text-xs text-gray-400">{{ scopeRuleTypeLabel(rule.rule_type) }}</td>
              <td class="px-4 py-3">
                <span :class="['rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', rule.inclusion === 'INCLUDE' ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300' : 'border-red-400/30 bg-red-400/10 text-red-300']">
                  {{ rule.inclusion === 'INCLUDE' ? 'IN' : 'OUT' }}
                </span>
              </td>
              <td class="px-4 py-3">
                <RouterLink :to="`/programs/${rule.program_id}/scope`" class="font-mono text-[12px] text-cyan-400/80 hover:text-cyan-300">
                  {{ rule.source }}
                </RouterLink>
              </td>
              <td class="px-4 py-3">
                <span v-if="!rule.valid" class="rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 font-mono text-[10px] uppercase text-amber-300">invalid</span>
                <span v-else-if="rule.active" class="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 font-mono text-[10px] uppercase text-emerald-300">active</span>
                <span v-else class="rounded-full border border-white/15 bg-white/5 px-2 py-0.5 font-mono text-[10px] uppercase text-gray-500">inactive</span>
              </td>
              <td class="px-4 py-3 font-mono text-[11px] text-gray-500">v{{ rule.first_version }} → v{{ rule.last_version }}</td>
              <td class="whitespace-nowrap px-4 py-3 text-xs text-gray-500">{{ timeAgo(rule.last_seen) }}</td>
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
import { SCOPE_RULE_TYPE_LABELS, scopeRuleTypeLabel, timeAgo } from '../../utils/format'
import AsyncState from '../ui/AsyncState.vue'
import PageHeader from '../ui/PageHeader.vue'
import Pagination from '../ui/Pagination.vue'

const SOURCES = ['hackerone', 'bugcrowd', 'yeswehack', 'intigriti', 'local']

const page = ref(1)
const filters = reactive({ q: '', rule_type: '', inclusion: '', source: '', active: '' })

const { data, error, loading, load } = useApi(() =>
  api.scopeRules({
    page: page.value,
    per_page: 25,
    q: filters.q || undefined,
    rule_type: filters.rule_type || undefined,
    inclusion: filters.inclusion || undefined,
    source: filters.source || undefined,
    active: filters.active || undefined,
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
