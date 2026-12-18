import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

// ---------------------------------------------------------------------------
// Module mocks (hoisted): api client + vue-router composition helpers.
// ---------------------------------------------------------------------------
const routerReplace = vi.hoisted(() => vi.fn())
const routerPush = vi.hoisted(() => vi.fn())

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useRoute: () => ({ query: { redirect: '/findings' }, params: {}, fullPath: '/findings' }),
    useRouter: () => ({ replace: routerReplace, push: routerPush }),
  }
})

vi.mock('../src/services/api', () => {
  class ApiError extends Error {
    constructor(message, status) {
      super(message)
      this.name = 'ApiError'
      this.status = status
    }
  }

  const api = {
    login: vi.fn(),
    logout: vi.fn(),
    me: vi.fn(),
    accessGrants: vi.fn(),
    createAccessGrant: vi.fn(),
    revokeAccessGrant: vi.fn(),
    findings: vi.fn(),
    finding: vi.fn(),
    programs: vi.fn(),
    findingHistory: vi.fn(),
    findingValidationHistory: vi.fn(),
    findingEvidence: vi.fn(),
    findingReports: vi.fn(),
    findingNotes: vi.fn(),
    findingDuplicates: vi.fn(),
    transitionFinding: vi.fn(),
    validateFinding: vi.fn(),
    addFindingEvidence: vi.fn(),
    archiveFindingEvidence: vi.fn(),
    createFindingReport: vi.fn(),
    updateFindingReport: vi.fn(),
    exportFindingReport: vi.fn(),
    addFindingNote: vi.fn(),
    mergeFinding: vi.fn(),
    separateFinding: vi.fn(),
    markFindingsRelated: vi.fn(),
    dismissFindingRecommendation: vi.fn(),
  }

  return { ApiError, api }
})

import { ApiError, api } from '../src/services/api'
import { evaluateRoute } from '../src/services/authGuard'
import { clearToken, getToken, setToken } from '../src/services/tokenStore'
import LoginPage from '../src/components/Content/LoginPage.vue'
import FindingsPage from '../src/components/Content/FindingsPage.vue'
import FindingDetailPage from '../src/components/Content/FindingDetailPage.vue'
import AccessGrantsPage from '../src/components/Content/AccessGrantsPage.vue'

const globalStubs = {
  global: {
    stubs: { RouterLink: RouterLinkStub },
    mocks: {
      $router: { push: vi.fn(), replace: vi.fn() },
      $route: { query: {}, params: {}, fullPath: '/findings' },
    },
  },
}

beforeEach(() => {
  clearToken()
  routerReplace.mockClear()
  routerPush.mockClear()
  vi.clearAllMocks()
})

afterEach(() => {
  clearToken()
  vi.unstubAllGlobals()
})

// ---------------------------------------------------------------------------
// Token store & route guard
// ---------------------------------------------------------------------------
describe('token store and auth guard', () => {
  it('persists and clears the bearer token', () => {
    expect(getToken()).toBe('')
    setToken('token-abc')
    expect(getToken()).toBe('token-abc')
    clearToken()
    expect(getToken()).toBe('')
  })

  it('redirects protected routes to login and guest routes away from login', () => {
    expect(evaluateRoute({ meta: { requiresAuth: true }, fullPath: '/findings/x' })).toEqual({
      path: '/login',
      query: { redirect: '/findings/x' },
    })
    expect(evaluateRoute({ meta: {}, fullPath: '/dashboard' })).toBe(true)

    setToken('t')
    expect(evaluateRoute({ meta: { requiresAuth: true }, fullPath: '/findings' })).toBe(true)
    expect(evaluateRoute({ meta: { guestOnly: true }, fullPath: '/login' })).toEqual({
      path: '/findings',
    })
  })
})

// ---------------------------------------------------------------------------
// Login page
// ---------------------------------------------------------------------------
describe('LoginPage', () => {
  it('submits credentials, stores the token and redirects', async () => {
    api.login.mockResolvedValue({
      data: { token: 'fresh-token', user: { id: 'u1', email: 'a@b.c', system_role: null, programs: {} } },
    })

    const wrapper = mount(LoginPage, globalStubs)
    await wrapper.find('input[type="email"]').setValue('a@b.c')
    await wrapper.find('input[type="password"]').setValue('password-123')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(api.login).toHaveBeenCalledWith('a@b.c', 'password-123')
    expect(getToken()).toBe('fresh-token')
    expect(routerReplace).toHaveBeenCalledWith('/findings')
  })

  it('shows an error on invalid credentials without storing a token', async () => {
    api.login.mockRejectedValue(new ApiError('Invalid credentials.', 401))

    const wrapper = mount(LoginPage, globalStubs)
    await wrapper.find('input[type="email"]').setValue('a@b.c')
    await wrapper.find('input[type="password"]').setValue('wrong')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.text()).toContain('Invalid e-mail or password.')
    expect(getToken()).toBe('')
    expect(routerReplace).not.toHaveBeenCalled()
  })
})

// ---------------------------------------------------------------------------
// Findings list page
// ---------------------------------------------------------------------------
describe('FindingsPage', () => {
  it('renders findings from the API', async () => {
    setToken('session-token')
    api.findings.mockResolvedValue({
      data: [
        {
          id: 'f1',
          title: 'Open admin panel',
          endpoint: 'https://example.com/admin',
          status: 'NEW',
          severity: null,
          category: 'ACCESS_CONTROL',
          validation_status: 'UNREVIEWED',
          scope: { scope_status: 'IN_SCOPE' },
          last_observed_at: '2026-12-18T00:00:00Z',
        },
      ],
      meta: { last_page: 1, total: 1 },
    })
    api.programs.mockResolvedValue({ data: [{ id: 'p1', program_name: 'Acme' }] })

    const wrapper = mount(FindingsPage, globalStubs)
    await flushPromises()

    expect(api.findings).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Open admin panel')
    expect(wrapper.text()).toContain('https://example.com/admin')
    expect(wrapper.text()).toContain('UNSCORED')
  })

  it('surfaces authorization errors instead of silent empty state', async () => {
    setToken('session-token')
    api.findings.mockRejectedValue(new ApiError('No program read access.', 403))
    api.programs.mockResolvedValue({ data: [] })

    const wrapper = mount(FindingsPage, globalStubs)
    await flushPromises()

    expect(wrapper.text()).toContain('Could not load data')
    expect(wrapper.text()).toContain('No program read access.')
  })
})

// ---------------------------------------------------------------------------
// Finding detail: lifecycle + conflict handling
// ---------------------------------------------------------------------------
describe('FindingDetailPage', () => {
  const finding = {
    data: {
      id: 'f1',
      program_id: 'p1',
      endpoint: 'https://example.com/admin',
      title: 'Open admin panel',
      status: 'NEW',
      validation_status: 'UNREVIEWED',
      severity: null,
      category: 'ACCESS_CONTROL',
      scope: { scope_status: 'IN_SCOPE', reason: 'matches inclusion rule' },
      relationships: [],
      evidence_count: 0,
      first_observed_at: '2026-12-18T00:00:00Z',
      last_observed_at: '2026-12-18T00:00:00Z',
    },
  }

  beforeEach(() => {
    setToken('session-token')
    api.finding.mockResolvedValue(finding)
    api.findingHistory.mockResolvedValue({ data: [] })
    api.findingValidationHistory.mockResolvedValue({ data: [] })
  })

  it('renders details and offers the allowed next states', async () => {
    const wrapper = mount(FindingDetailPage, {
      ...globalStubs,
      props: { id: 'f1' },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('Open admin panel')
    expect(wrapper.text()).toContain('NEEDS_TRIAGE')
    expect(wrapper.text()).toContain('ARCHIVED')
  })

  it('shows a reload hint when the server rejects with 409', async () => {
    api.transitionFinding.mockRejectedValue(
      new ApiError('Finding changed concurrently; reload and retry.', 409)
    )

    const wrapper = mount(FindingDetailPage, {
      ...globalStubs,
      props: { id: 'f1' },
    })
    await flushPromises()

    await wrapper.find('textarea').setValue('triaging this now')
    const select = wrapper.find('select')
    await select.setValue('NEEDS_TRIAGE')
    const apply = wrapper
      .findAll('button')
      .find((button) => button.text().includes('Apply transition'))
    expect(apply).toBeTruthy()
    await apply.trigger('click')
    await flushPromises()

    expect(api.transitionFinding).toHaveBeenCalledWith('f1', {
      to_status: 'NEEDS_TRIAGE',
      reason: 'triaging this now',
    })
    expect(wrapper.text()).toContain('Finding changed concurrently')
    expect(wrapper.text()).toContain('use Refresh to reload')
  })

  it('requires a reason before enabling the transition button', async () => {
    const wrapper = mount(FindingDetailPage, {
      ...globalStubs,
      props: { id: 'f1' },
    })
    await flushPromises()

    const apply = wrapper
      .findAll('button')
      .find((button) => button.text().includes('Apply transition'))
    expect(apply.attributes('disabled')).toBeDefined()

    await wrapper.find('textarea').setValue('a valid reason')
    const select = wrapper.find('select')
    await select.setValue('NEEDS_TRIAGE')
    await flushPromises()
    expect(apply.attributes('disabled')).toBeUndefined()
  })
})

// ---------------------------------------------------------------------------
// Access grants administration (operators)
// ---------------------------------------------------------------------------
describe('AccessGrantsPage', () => {
  beforeEach(() => {
    setToken('operator-token')
    api.accessGrants.mockResolvedValue({
      data: [
        {
          id: 'g1',
          user_id: 'u1',
          user_email: 'researcher@example.com',
          program_id: 'p1',
          role: 'researcher',
          created_at: '2026-12-18T00:00:00Z',
        },
      ],
      meta: { last_page: 1, total: 1 },
    })
    api.programs.mockResolvedValue({ data: [{ id: 'p1', program_name: 'Acme' }] })
  })

  it('lists live grants with e-mail and role', async () => {
    const wrapper = mount(AccessGrantsPage, globalStubs)
    await flushPromises()

    expect(api.accessGrants).toHaveBeenCalled()
    expect(wrapper.text()).toContain('researcher@example.com')
    expect(wrapper.text()).toContain('researcher')
    expect(wrapper.text()).toContain('p1')
  })

  it('creates a grant from e-mail, program and role', async () => {
    api.createAccessGrant.mockResolvedValue({
      data: { id: 'g2', role: 'viewer', program_id: 'p1' },
    })

    const wrapper = mount(AccessGrantsPage, globalStubs)
    await flushPromises()

    await wrapper.find('input[type="email"]').setValue('viewer@example.com')
    const selects = wrapper.findAll('select')
    // First select is the program picker, second is the role.
    await selects[0].setValue('p1')
    await selects[1].setValue('viewer')
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('Grant access'))
      .trigger('click')
    await flushPromises()

    expect(api.createAccessGrant).toHaveBeenCalledWith({
      email: 'viewer@example.com',
      program_id: 'p1',
      role: 'viewer',
    })
    expect(wrapper.text()).toContain('Granted viewer on p1.')
  })

  it('revokes a grant and surfaces API errors', async () => {
    api.revokeAccessGrant.mockRejectedValue(new ApiError('Only administrators manage access.', 403))

    const wrapper = mount(AccessGrantsPage, globalStubs)
    await flushPromises()

    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('Revoke'))
      .trigger('click')
    await flushPromises()

    expect(api.revokeAccessGrant).toHaveBeenCalledWith('g1')
    expect(wrapper.text()).toContain('Only administrators manage access.')
  })
})
