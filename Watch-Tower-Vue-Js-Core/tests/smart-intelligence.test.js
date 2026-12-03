import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

// Mock the API client before importing the components under test.
vi.mock('../src/services/api', () => {
  const incident = (overrides = {}) => ({
    id: 'i1',
    title: 'Multi Signal Change: api.example.com',
    summary: '3 correlated event(s) across 1 asset(s).',
    category: 'MULTI_SIGNAL_CHANGE',
    categories: ['ASSET_DISCOVERY', 'TECHNOLOGY_CHANGE'],
    correlation_key: 'asset:a1',
    correlation_evidence: [
      { dimension: 'asset', detail: '3 event(s) share 1 correlated asset(s)' },
      { dimension: 'temporal', detail: 'events fall inside one 48h correlation window' },
    ],
    program_id: 'p1',
    primary_asset_id: 'a1',
    related_asset_ids: ['a1'],
    related_event_ids: ['e1', 'e2'],
    event_count: 3,
    status: 'OPEN',
    status_history: [{ status: 'OPEN', actor: 'engine', note: null, at: '2026-12-03T10:00:00Z' }],
    assigned_to: null,
    notes: [],
    tags: [],
    impact: { assets: { scope_statuses_observed: ['IN_SCOPE'] } },
    priority: 'HIGH',
    priority_score: 64.3,
    score_explanation: {
      score: 64.3,
      priority: 'HIGH',
      model_version: 'intel-scoring-1.0',
      disclaimer: 'Priority ranks investigation effort. It is not exploitability.',
      factors: [
        { factor: 'scope_expansion', weight: 20, raw_fraction: 0.5, points: 10, detail: '1 scope expansion event(s)' },
        { factor: 'new_asset_significance', weight: 15, raw_fraction: 1, points: 15, detail: '1 discovery event(s)' },
      ],
    },
    confidence: 0.82,
    notified: false,
    first_seen: '2026-12-02T10:00:00Z',
    last_seen: '2026-12-03T09:00:00Z',
    ...overrides,
  })

  const event = (overrides = {}) => ({
    id: 'e1',
    event_type: 'ASSET_DISCOVERED',
    event_category: 'ASSET_DISCOVERY',
    source_module: 'asset_intelligence',
    source_collection: 'asset_events',
    source_provider: 'crtsh',
    program_id: 'p1',
    asset_id: 'a1',
    incident_id: 'i1',
    previous_value: null,
    new_value: { value: 'api.example.com' },
    confidence: 0.8,
    scope_status_at_event: 'IN_SCOPE',
    noise: false,
    noise_reason: null,
    occurrences: 1,
    processing_status: 'CORRELATED',
    occurred_at: '2026-12-03T08:00:00Z',
    last_occurred_at: '2026-12-03T08:00:00Z',
    ...overrides,
  })

  return {
    ApiError: class ApiError extends Error {},
    api: {
      intelligenceOverview: vi.fn().mockResolvedValue({
        data: {
          events_total: 120, events_24h: 14, noise_filtered: 30, dead_letters: 2,
          incidents_total: 9, incidents_open: 4, incidents_critical: 1, incidents_high: 2,
          open_by_priority: { CRITICAL: 1, HIGH: 2, MEDIUM: 1 },
          events_7d_by_category: { ASSET_DISCOVERY: 8, TECHNOLOGY_CHANGE: 4 },
          recent_incidents: [{
            id: 'i1', title: 'Multi Signal Change: api.example.com',
            category: 'MULTI_SIGNAL_CHANGE', priority: 'HIGH', priority_score: 64.3,
            status: 'OPEN', event_count: 3, last_seen: '2026-12-03T09:00:00Z',
          }],
        },
      }),
      intelligenceEvents: vi.fn().mockResolvedValue({
        data: [
          event(),
          event({
            id: 'e2', event_type: 'TECHNOLOGY_PROVIDER_FAILED',
            event_category: 'PROVIDER_HEALTH', source_module: 'technology_intelligence',
            noise: true, noise_reason: 'provider_failure_is_not_a_change',
            occurrences: 4, incident_id: null,
          }),
        ],
        meta: { last_page: 2, total: 30 },
      }),
      intelligenceIncidents: vi.fn().mockResolvedValue({
        data: [incident(), incident({ id: 'i2', title: 'Scope Change: Acme', category: 'SCOPE_CHANGE', priority: 'CRITICAL', priority_score: 82, status: 'REOPENED' })],
        meta: { last_page: 1, total: 2 },
      }),
      intelligenceIncident: vi.fn().mockResolvedValue({ data: incident() }),
      incidentRelatedEvents: vi.fn().mockResolvedValue({ data: [event()], meta: { last_page: 1, total: 1 } }),
      incidentRecommendations: vi.fn().mockResolvedValue({
        data: [
          { category: 'ASSET_DISCOVERY', text: 'Review the newly observed hostname and confirm it belongs to the program.', kind: 'passive_review' },
          { category: 'SCOPE', text: 'The observed scope status was IN_SCOPE at event time; re-check current scope before any authorized active assessment.', kind: 'authorization_note' },
          { category: 'GENERAL', text: 'No recommendation implies a vulnerability exists; prioritize, verify evidence, and respect the program policy.', kind: 'disclaimer' },
        ],
        meta: { disclaimer: 'Recommendations are safe review steps. They are NOT exploitation guidance.' },
      }),
      acknowledgeIncident: vi.fn().mockResolvedValue({ data: incident({ status: 'ACKNOWLEDGED' }) }),
      resolveIncident: vi.fn().mockResolvedValue({ data: incident({ status: 'RESOLVED' }) }),
      dismissIncident: vi.fn().mockResolvedValue({ data: incident({ status: 'DISMISSED' }) }),
      assignIncident: vi.fn().mockResolvedValue({ data: incident({ assigned_to: 'bob' }) }),
      updateIntelligenceIncident: vi.fn().mockResolvedValue({ data: incident() }),
      submitIncidentFeedback: vi.fn().mockResolvedValue({ data: { id: 'f1', feedback_type: 'USEFUL' } }),
      intelligenceScoringModel: vi.fn().mockResolvedValue({
        data: {
          model_version: 'intel-scoring-1.0',
          factors: [{ factor: 'scope_expansion', default_weight: 20, definition: 'Scope expansion events.' }],
          principles: ['A score ranks investigation priority — it is not exploitability.'],
        },
      }),
      intelligencePreferences: vi.fn().mockResolvedValue({
        data: {
          user_id: 'dashboard', min_priority: 'HIGH', digest_frequency: 'daily',
          mutes: { 'PROVIDER_HEALTH:p1': { category: 'PROVIDER_HEALTH', program_id: 'p1', reason: '3 negative feedback votes', auto: true } },
        },
      }),
      updateIntelligencePreferences: vi.fn().mockResolvedValue({ data: { mutes: {} } }),
    },
  }
})

import { api } from '../src/services/api'
import IntelligenceOverviewPage from '../src/components/Content/IntelligenceOverviewPage.vue'
import IntelligenceFeedPage from '../src/components/Content/IntelligenceFeedPage.vue'
import IntelligenceIncidentsPage from '../src/components/Content/IntelligenceIncidentsPage.vue'
import IntelligenceIncidentDetailPage from '../src/components/Content/IntelligenceIncidentDetailPage.vue'
import IntelligenceSettingsPage from '../src/components/Content/IntelligenceSettingsPage.vue'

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
    useRoute: () => ({ query: {}, params: { id: 'i1' } }),
  }
})

describe('IntelligenceOverviewPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders KPIs, category bars and top incidents with disclaimer', async () => {
    const wrapper = mount(IntelligenceOverviewPage, globalStubs)
    await flushPromises()

    expect(api.intelligenceOverview).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Open incidents')
    expect(wrapper.text()).toContain('Multi Signal Change: api.example.com')
    expect(wrapper.text()).toContain('Asset discovery')
    expect(wrapper.text()).toContain('not exploitability')
  })
})

describe('IntelligenceFeedPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows events with noise flags and occurrence counters', async () => {
    const wrapper = mount(IntelligenceFeedPage, globalStubs)
    await flushPromises()

    expect(api.intelligenceEvents).toHaveBeenCalled()
    expect(wrapper.text()).toContain('ASSET_DISCOVERED')
    expect(wrapper.text()).toContain('provider_failure_is_not_a_change')
    expect(wrapper.text()).toContain('×4')
    expect(wrapper.text()).toContain('IN_SCOPE')
  })
})

describe('IntelligenceIncidentsPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lists incidents with priority, status and quick actions', async () => {
    const wrapper = mount(IntelligenceIncidentsPage, globalStubs)
    await flushPromises()

    expect(api.intelligenceIncidents).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Multi Signal Change: api.example.com')
    expect(wrapper.text()).toContain('Scope Change: Acme')
    expect(wrapper.text()).toContain('Reopened')
    expect(wrapper.text()).toContain('64/100')
  })
})

describe('IntelligenceIncidentDetailPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders score breakdown, correlation evidence and recommendations', async () => {
    const wrapper = mount(IntelligenceIncidentDetailPage, globalStubs)
    await flushPromises()

    expect(api.intelligenceIncident).toHaveBeenCalledWith('i1')
    expect(api.incidentRecommendations).toHaveBeenCalledWith('i1')
    expect(wrapper.text()).toContain('scope_expansion')
    expect(wrapper.text()).toContain('+10 / 20')
    expect(wrapper.text()).toContain('intel-scoring-1.0')
    expect(wrapper.text()).toContain('Why these events were grouped')
    expect(wrapper.text()).toContain('No recommendation implies a vulnerability')
  })

  it('submits feedback through the API', async () => {
    const wrapper = mount(IntelligenceIncidentDetailPage, globalStubs)
    await flushPromises()

    const usefulButton = wrapper.findAll('button').find((b) => b.text() === 'Useful')
    await usefulButton.trigger('click')
    await flushPromises()

    expect(api.submitIncidentFeedback).toHaveBeenCalledWith('i1',
      expect.objectContaining({ feedback_type: 'USEFUL' }))
    expect(wrapper.text()).toContain('Feedback recorded')
  })
})

describe('IntelligenceSettingsPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the scoring model and reversible mutes', async () => {
    const wrapper = mount(IntelligenceSettingsPage, globalStubs)
    await flushPromises()

    expect(api.intelligenceScoringModel).toHaveBeenCalled()
    expect(api.intelligencePreferences).toHaveBeenCalled()
    expect(wrapper.text()).toContain('intel-scoring-1.0')
    expect(wrapper.text()).toContain('Provider health')
    expect(wrapper.text()).toContain('Unmute')
    expect(wrapper.text()).toContain('not exploitability')
  })
})
