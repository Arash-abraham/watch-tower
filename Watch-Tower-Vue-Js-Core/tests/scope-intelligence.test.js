import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

// Mock the API client before importing the components under test.
vi.mock('../src/services/api', () => {
  const event = (overrides = {}) => ({
    id: 'e1',
    program_id: 'p1',
    source: 'hackerone',
    slug: 'acme',
    program_name: 'Acme',
    event_type: 'SCOPE_EXPANDED',
    impact: 'EXPANSION',
    confidence: 'HIGH',
    priority: 'HIGH',
    priority_score: 60,
    priority_factors: [{ factor: 'expansion', points: 30, detail: 'scope expanded' }],
    detail: { kind: 'wildcard_broadened', note: 'api.example.com -> *.api.example.com' },
    old_version: 1,
    new_version: 2,
    notified: false,
    detected_at: '2026-12-02T00:00:00Z',
    ...overrides,
  })

  return {
    ApiError: class ApiError extends Error {},
    api: {
      scopeChanges: vi.fn().mockResolvedValue({
        data: [event(), event({ id: 'e2', event_type: 'SCOPE_RULE_ADDED', impact: 'RESTRICTION', priority: 'MEDIUM' })],
        meta: { last_page: 2, total: 30 },
      }),
      scopeChange: vi.fn().mockResolvedValue({ data: event() }),
      scopeChangeStatistics: vi.fn().mockResolvedValue({
        data: {
          total: 12,
          last_24h: 3,
          last_7d: 9,
          by_type: { SCOPE_EXPANDED: { total: 5, last_24h: 1, last_7d: 4 } },
          by_priority: { HIGH: 5, MEDIUM: 7 },
          by_impact: { EXPANSION: 6, RESTRICTION: 4, NEUTRAL: 2 },
        },
      }),
      scopeChangeImpact: vi.fn().mockResolvedValue({
        data: {
          status: 'DONE',
          counts: {
            total_assets: 10, affected_assets: 2, newly_in_scope: 1,
            newly_out_of_scope: 1, newly_unknown: 0, newly_conflict: 0, unchanged: 8,
          },
        },
      }),
      scopeRuleStatistics: vi.fn().mockResolvedValue({
        data: { total: 40, active: 35, inactive: 5, invalid: 1, include: 30, exclude: 5, by_type: { WILDCARD_DOMAIN: 20 } },
      }),
      scopeRules: vi.fn().mockResolvedValue({
        data: [{
          id: 'r1', program_id: 'p1', rule_id: 'hash1', value: '*.example.com',
          normalized_value: '*.example.com', rule_type: 'WILDCARD_DOMAIN', inclusion: 'INCLUDE',
          originals: ['*.Example.com', '*.example.com'], valid: true, active: true,
          source: 'hackerone', first_version: 1, last_version: 3, last_seen: '2026-12-02T00:00:00Z',
        }],
        meta: { last_page: 1, total: 1 },
      }),
      scopeConflicts: vi.fn().mockResolvedValue({ data: [], meta: { last_page: 1, total: 0 } }),
      scopeCollectionJobs: vi.fn().mockResolvedValue({ data: [], meta: { last_page: 1, total: 0 } }),
      scopeCollectionJobStatistics: vi.fn().mockResolvedValue({
        data: { total: 4, last_24h: 4, failed_24h: 1, by_status: { SUCCESS: 3, FAILED: 1 }, sources: { hackerone: { last_status: 'SUCCESS', last_run: '2026-12-02T00:00:00Z', failures_24h: 0 } } },
      }),
      programs: vi.fn().mockResolvedValue({ data: [] }),
    },
  }
})

import { api } from '../src/services/api'
import ScopeOverviewPage from '../src/components/Content/ScopeOverviewPage.vue'
import ScopeTimelinePage from '../src/components/Content/ScopeTimelinePage.vue'
import ScopeRulesExplorerPage from '../src/components/Content/ScopeRulesExplorerPage.vue'
import ScopeCollectionHealthPage from '../src/components/Content/ScopeCollectionHealthPage.vue'

const globalStubs = {
  global: {
    stubs: { RouterLink: RouterLinkStub },
    mocks: {
      $router: { push: vi.fn() },
      $route: { query: {}, params: {} },
    },
  },
}

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useRoute: () => ({ query: {}, params: {} }),
  }
})

describe('ScopeOverviewPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders statistics and recent high-priority changes', async () => {
    const wrapper = mount(ScopeOverviewPage, globalStubs)
    await flushPromises()

    expect(api.scopeChangeStatistics).toHaveBeenCalled()
    expect(api.scopeRuleStatistics).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Scope events')
    expect(wrapper.text()).toContain('Scope expanded')
    expect(wrapper.text()).toContain('EXPANSION')
  })
})

describe('ScopeTimelinePage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lists events with priority badges and pagination meta', async () => {
    const wrapper = mount(ScopeTimelinePage, globalStubs)
    await flushPromises()

    expect(api.scopeChanges).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Scope expanded')
    expect(wrapper.text()).toContain('Rule added')
    expect(wrapper.text()).toContain('HIGH')
  })
})

describe('ScopeRulesExplorerPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows normalized rules with merged raw variants', async () => {
    const wrapper = mount(ScopeRulesExplorerPage, globalStubs)
    await flushPromises()

    expect(api.scopeRules).toHaveBeenCalled()
    expect(wrapper.text()).toContain('*.example.com')
    expect(wrapper.text()).toContain('2 raw variants merged')
    expect(wrapper.text()).toContain('Wildcard domain')
  })
})

describe('ScopeCollectionHealthPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows source health and never-destructive messaging', async () => {
    const wrapper = mount(ScopeCollectionHealthPage, globalStubs)
    await flushPromises()

    expect(api.scopeCollectionJobStatistics).toHaveBeenCalled()
    expect(wrapper.text()).toContain('hackerone')
    expect(wrapper.text()).toContain('never changes stored scope')
  })
})
