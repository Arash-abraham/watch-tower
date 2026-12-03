import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

// Mock the API client before importing the components under test.
vi.mock('../src/services/api', () => {
  const observation = (overrides = {}) => ({
    id: 'o1',
    asset_id: 'a1',
    program_id: 'p1',
    hostname: 'app.example.com',
    technology: 'nginx',
    display_name: 'nginx',
    category: 'WEB_SERVER',
    version: '1.18.0',
    version_precision: 'EXACT',
    confidence: 0.92,
    conflict: false,
    evidence: [{ provider: 'http-headers', signal: 'header:server', value: 'nginx/1.18.0' }],
    providers: ['http-headers'],
    detection_method: 'ACTIVE',
    scope_status_at_observation: 'IN_SCOPE',
    status: 'ACTIVE',
    miss_count: 0,
    exposure: {
      labels: ['END_OF_LIFE'],
      matches: [],
      notes: ['nginx 1.18 reached end of life'],
      evaluated_at: '2026-12-02T00:00:00Z',
      disclaimer: 'Review signals, NOT confirmed vulnerabilities.',
    },
    first_seen: '2026-11-01T00:00:00Z',
    last_seen: '2026-12-02T00:00:00Z',
    ...overrides,
  })

  const event = (overrides = {}) => ({
    id: 'e1',
    event_type: 'TECHNOLOGY_VERSION_CHANGED',
    asset_id: 'a1',
    program_id: 'p1',
    technology: 'nginx',
    hostname: 'app.example.com',
    old: { version: '1.18.0' },
    new: { version: '1.25.3' },
    detail: {},
    provider: 'http-headers',
    priority: 'HIGH',
    notified: false,
    created_at: '2026-12-02T00:00:00Z',
    ...overrides,
  })

  return {
    ApiError: class ApiError extends Error {},
    api: {
      technologyStatistics: vi.fn().mockResolvedValue({
        data: {
          catalog_total: 12,
          observations_total: 48,
          with_version: 30,
          signatures_enabled: 62,
          by_category: { WEB_SERVER: 10, CMS: 4 },
          by_status: { ACTIVE: 40, STALE: 6, REMOVED: 2 },
          by_exposure_label: { END_OF_LIFE: 3, POSSIBLE_EXPOSURE: 1 },
          top_technologies: [{ technology: 'nginx', observations: 10 }],
        },
      }),
      technologyEventStatistics: vi.fn().mockResolvedValue({
        data: { total: 9, last_24h: 2, last_7d: 6, by_type: { TECHNOLOGY_VERSION_CHANGED: 4 }, by_priority: { HIGH: 3 } },
      }),
      technologyProviders: vi.fn().mockResolvedValue({
        data: [{
          id: 'pr1', provider: 'http-headers', version: '1.0', configured: true, available: true,
          detail: 'ok', consecutive_failures: 0, last_run_at: '2026-12-02T00:00:00Z', last_success_at: '2026-12-02T00:00:00Z',
        }],
      }),
      technologyEvents: vi.fn().mockResolvedValue({
        data: [event(), event({ id: 'e2', event_type: 'TECHNOLOGY_FIRST_SEEN', technology: 'wordpress', priority: 'MEDIUM', old: null, new: { version: null } })],
        meta: { last_page: 2, total: 9 },
      }),
      technologyObservations: vi.fn().mockResolvedValue({
        data: [observation(), observation({ id: 'o2', technology: 'wordpress', display_name: 'WordPress', category: 'CMS', version: null, version_precision: 'UNKNOWN', status: 'STALE', exposure: { labels: [], matches: [], notes: [] } })],
        meta: { last_page: 2, total: 48 },
      }),
      technologyCatalogEntry: vi.fn().mockResolvedValue({
        data: {
          id: 'c1', name: 'nginx', display_name: 'nginx', category: 'WEB_SERVER',
          versions_seen: ['1.18.0', '1.25.3'], first_observed: '2026-11-01T00:00:00Z', last_observed: '2026-12-02T00:00:00Z',
        },
      }),
      technologyCatalogAdvisories: vi.fn().mockResolvedValue({
        data: [{
          id: 'adv1', source: 'osv', advisory_id: 'CVE-2026-0001', technology: 'nginx',
          summary: 'Example advisory', severity: 'HIGH', affected: [], url: 'https://example.com/adv',
          published_at: '2026-11-20T00:00:00Z', fetched_at: '2026-12-01T00:00:00Z',
        }],
      }),
      fingerprintJobs: vi.fn().mockResolvedValue({
        data: [{
          id: 'j1', job_type: 'PROGRAM', asset_id: null, program_id: 'p1', status: 'QUEUED',
          priority: 40, requested_by: 'api', attempts: 0, max_attempts: 3, error: null,
          result_summary: null, created_at: '2026-12-02T00:00:00Z', started_at: null, finished_at: null,
        }],
        meta: { last_page: 1, total: 1 },
      }),
      fingerprintJobStatistics: vi.fn().mockResolvedValue({
        data: { total: 5, queued: 1, last_24h: 2, by_status: { QUEUED: 1, SUCCESS: 3, FAILED: 1 }, by_type: { PROGRAM: 2, ASSET: 3 } },
      }),
      fingerprintProgram: vi.fn().mockResolvedValue({ data: { id: 'j2' }, meta: { created: true } }),
      cancelFingerprintJob: vi.fn().mockResolvedValue({ data: { id: 'j1', status: 'CANCELLED' } }),
      programs: vi.fn().mockResolvedValue({ data: [{ id: 'p1', slug: 'acme', program_name: 'Acme', source: 'hackerone' }] }),
    },
  }
})

import { api } from '../src/services/api'
import TechnologyOverviewPage from '../src/components/Content/TechnologyOverviewPage.vue'
import TechnologyInventoryPage from '../src/components/Content/TechnologyInventoryPage.vue'
import TechnologyChangesPage from '../src/components/Content/TechnologyChangesPage.vue'
import TechnologyExposurePage from '../src/components/Content/TechnologyExposurePage.vue'
import TechnologyDetailPage from '../src/components/Content/TechnologyDetailPage.vue'
import FingerprintJobsPage from '../src/components/Content/FingerprintJobsPage.vue'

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
    useRoute: () => ({ query: {}, params: { id: 'nginx' } }),
  }
})

describe('TechnologyOverviewPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders statistics, provider health and recent events', async () => {
    const wrapper = mount(TechnologyOverviewPage, globalStubs)
    await flushPromises()

    expect(api.technologyStatistics).toHaveBeenCalled()
    expect(api.technologyProviders).toHaveBeenCalled()
    expect(wrapper.text()).toContain('nginx')
    expect(wrapper.text()).toContain('http-headers')
    expect(wrapper.text()).toContain('Version changed')
  })
})

describe('TechnologyInventoryPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lists observations with category, precision and exposure labels', async () => {
    const wrapper = mount(TechnologyInventoryPage, globalStubs)
    await flushPromises()

    expect(api.technologyObservations).toHaveBeenCalled()
    expect(wrapper.text()).toContain('nginx')
    expect(wrapper.text()).toContain('WordPress')
    expect(wrapper.text()).toContain('1.18.0')
    expect(wrapper.text()).toContain('EXACT')
    expect(wrapper.text()).toContain('End of life')
  })
})

describe('TechnologyChangesPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders the event timeline with change summaries', async () => {
    const wrapper = mount(TechnologyChangesPage, globalStubs)
    await flushPromises()

    expect(api.technologyEvents).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Version changed')
    expect(wrapper.text()).toContain('1.18.0')
    expect(wrapper.text()).toContain('1.25.3')
    expect(wrapper.text()).toContain('First seen')
  })
})

describe('TechnologyExposurePage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the not-confirmed disclaimer and labelled observations', async () => {
    const wrapper = mount(TechnologyExposurePage, globalStubs)
    await flushPromises()

    expect(api.technologyObservations).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Not vulnerability findings')
    expect(wrapper.text()).toContain('End of life')
    expect(wrapper.text()).toContain('nginx')
  })
})

describe('TechnologyDetailPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders catalog entry, observations and advisories', async () => {
    const wrapper = mount(TechnologyDetailPage, globalStubs)
    await flushPromises()

    expect(api.technologyCatalogEntry).toHaveBeenCalledWith('nginx')
    expect(api.technologyCatalogAdvisories).toHaveBeenCalledWith('nginx')
    expect(wrapper.text()).toContain('1.25.3')
    expect(wrapper.text()).toContain('CVE-2026-0001')
    expect(wrapper.text()).toContain('app.example.com')
  })
})

describe('FingerprintJobsPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lists jobs with statistics and allows queueing a program job', async () => {
    const wrapper = mount(FingerprintJobsPage, globalStubs)
    await flushPromises()

    expect(api.fingerprintJobStatistics).toHaveBeenCalled()
    expect(api.fingerprintJobs).toHaveBeenCalled()
    expect(wrapper.text()).toContain('QUEUED')
    expect(wrapper.text()).toContain('Acme')
    expect(wrapper.text()).toContain('scope authorization')
  })
})
