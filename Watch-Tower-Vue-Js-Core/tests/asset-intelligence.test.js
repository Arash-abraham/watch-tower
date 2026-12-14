import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

// Mock the API client before importing the components under test.
vi.mock('../src/services/api', () => {
  const asset = (overrides = {}) => ({
    id: 'a1',
    asset_type: 'SUBDOMAIN',
    canonical_value: 'api.example.com',
    display_value: 'api.example.com',
    status: 'ACTIVE',
    scope_status: 'IN_SCOPE',
    confidence: 0.9,
    providers: ['crtsh'],
    program_ids: [],
    metadata: {},
    first_seen: '2026-12-01T00:00:00Z',
    last_seen: '2026-12-02T00:00:00Z',
    ...overrides,
  })

  return {
    ApiError: class ApiError extends Error {},
    api: {
      assets: vi.fn().mockResolvedValue({
        data: [asset(), asset({ id: 'a2', canonical_value: 'www.example.com', display_value: 'www.example.com', scope_status: 'UNKNOWN' })],
        meta: { last_page: 3, total: 55 },
      }),
      programs: vi.fn().mockResolvedValue({ data: [] }),
      assetStatistics: vi.fn().mockResolvedValue({
        data: {
          total_assets: 10, active_assets: 8, new_24h: 2, in_scope: 4, out_of_scope: 1,
          unknown: 5, unique_ips: 3, unique_domains: 6, unique_asns: 1, certificates: 2,
          technologies: 2, by_type: { SUBDOMAIN: 6, IP: 3 }, by_scope: { IN_SCOPE: 4, UNKNOWN: 5 },
          recent_events: [],
        },
      }),
      assetEventStatistics: vi.fn().mockResolvedValue({ data: { total: 0, last_24h: 0, last_7d: 0, by_type: {} } }),
      dnsRecords: vi.fn().mockResolvedValue({ data: [], meta: { last_page: 1, total: 0 } }),
      assetEvents: vi.fn().mockResolvedValue({ data: [] }),
    },
  }
})

import { api } from '../src/services/api'
import AssetInventoryPage from '../src/components/Content/AssetInventoryPage.vue'
import AssetsOverviewPage from '../src/components/Content/AssetsOverviewPage.vue'
import DnsIntelligencePage from '../src/components/Content/DnsIntelligencePage.vue'
import AsyncState from '../src/components/ui/AsyncState.vue'
import Pagination from '../src/components/ui/Pagination.vue'

const globalStubs = {
  global: {
    stubs: { RouterLink: RouterLinkStub },
    mocks: { $router: { push: vi.fn() } },
  },
}

describe('AssetInventoryPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders assets from the API', async () => {
    const wrapper = mount(AssetInventoryPage, globalStubs)
    await flushPromises()
    expect(api.assets).toHaveBeenCalled()
    expect(wrapper.text()).toContain('api.example.com')
    expect(wrapper.text()).toContain('www.example.com')
    expect(wrapper.text()).toContain('In scope')
  })

  it('passes filters to the API and resets the page', async () => {
    const wrapper = mount(AssetInventoryPage, globalStubs)
    await flushPromises()
    const select = wrapper.findAll('select')[0]
    await select.setValue('SUBDOMAIN')
    await flushPromises()
    const lastCall = api.assets.mock.calls.at(-1)[0]
    expect(lastCall.type).toBe('SUBDOMAIN')
    expect(lastCall.page).toBe(1)
  })

  it('shows pagination metadata from the API response', async () => {
    const wrapper = mount(AssetInventoryPage, globalStubs)
    await flushPromises()
    expect(wrapper.text()).toContain('page 1 of 3')
    expect(wrapper.text()).toContain('55 records')
  })

  it('renders the error state when the API fails', async () => {
    api.assets.mockRejectedValueOnce(new Error('boom'))
    const wrapper = mount(AssetInventoryPage, globalStubs)
    await flushPromises()
    expect(wrapper.text()).toContain('Could not load data')
  })

  it('renders the empty state when no assets match', async () => {
    api.assets.mockResolvedValueOnce({ data: [], meta: { last_page: 1, total: 0 } })
    const wrapper = mount(AssetInventoryPage, globalStubs)
    await flushPromises()
    expect(wrapper.text()).toContain('No assets match the current filters.')
  })
})

describe('AssetsOverviewPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders KPI values from the statistics API', async () => {
    const wrapper = mount(AssetsOverviewPage, globalStubs)
    await flushPromises()
    expect(api.assetStatistics).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Total assets')
    expect(wrapper.text()).toContain('10')
    expect(wrapper.text()).toContain('Scope distribution')
  })
})

describe('DnsIntelligencePage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the DNS empty state with the authorization hint', async () => {
    const wrapper = mount(DnsIntelligencePage, globalStubs)
    await flushPromises()
    expect(wrapper.text()).toContain('No DNS observations yet.')
    expect(wrapper.text()).toContain('IN_SCOPE')
  })
})

describe('ui components', () => {
  it('AsyncState renders loading, error and empty states', () => {
    expect(mount(AsyncState, { props: { loading: true } }).text()).toContain('LOADING')
    expect(mount(AsyncState, { props: { error: 'nope' } }).text()).toContain('nope')
    expect(mount(AsyncState, { props: { empty: true, emptyText: 'void' } }).text()).toContain('void')
  })

  it('Pagination emits page changes within bounds', async () => {
    const wrapper = mount(Pagination, { props: { page: 2, lastPage: 4, total: 100 } })
    await wrapper.find('button[aria-label="Next page"]').trigger('click')
    expect(wrapper.emitted('update:page')[0]).toEqual([3])
  })
})
