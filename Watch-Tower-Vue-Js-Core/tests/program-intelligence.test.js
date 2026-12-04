import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

vi.mock('vue-router', () => ({ useRoute: () => ({ params: { id: 'p1' } }) }))
vi.mock('../src/services/api', () => ({
  ApiError: class ApiError extends Error {},
  api: {
    programIntelligenceProgram: vi.fn().mockResolvedValue({ data: { profile: { program_name: 'Acme' } } }),
    programIntelligenceCoverage: vi.fn().mockResolvedValue({ data: { available: true, coverage: { total_in_scope_entries: 4, covered_entries: 2, coverage_pct: 0.5, gap_count: 2 } } }),
    programIntelligencePriority: vi.fn().mockResolvedValue({ data: null, message: 'No score' }),
    recommendations: vi.fn().mockResolvedValue({ data: [] }),
  },
}))
import ProgramAnalysisPage from '../src/components/Content/ProgramAnalysisPage.vue'

describe('program intelligence', () => {
  it('renders the real coverage schema and handles a missing score', async () => {
    const wrapper = mount(ProgramAnalysisPage, { global: { stubs: { RouterLink: RouterLinkStub } } })
    await flushPromises()
    expect(wrapper.text()).toContain('Acme')
    expect(wrapper.text()).toContain('50%')
    expect(wrapper.text()).toContain('covered: 2')
    expect(wrapper.text()).toContain('No priority score computed yet')
    expect(wrapper.text()).not.toContain('NaN')
  })
})
