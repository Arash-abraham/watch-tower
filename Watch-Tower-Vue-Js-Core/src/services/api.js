/**
 * Thin API client for the Watch Tower Laravel API.
 *
 * In development Vite proxies `/api` to Laravel (see vite.config.js), so the
 * default relative base works both behind nginx and behind the dev server.
 */

import { clearToken, getToken } from './tokenStore'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v2.1').replace(/\/+$/, '')
const API_ROOT = BASE_URL.replace(/\/v2\.1$/, '')

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** Raised on 401 so pages can distinguish auth expiry from other errors. */
export class UnauthorizedError extends ApiError {
  constructor(message) {
    super(message, 401)
    this.name = 'UnauthorizedError'
  }
}

function buildQuery(params = {}) {
  const search = new URLSearchParams()

  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    search.append(key, value)
  })

  const query = search.toString()
  return query ? `?${query}` : ''
}

async function request(path, params, options = {}) {
  const url = `${BASE_URL}${path}${buildQuery(params)}`

  const init = { headers: { Accept: 'application/json' } }
  const token = getToken()
  if (token) init.headers.Authorization = `Bearer ${token}`
  if (options.method) init.method = options.method
  if (options.body !== undefined) {
    init.headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(options.body)
  }

  let response
  try {
    response = await fetch(url, init)
  } catch (error) {
    throw new ApiError('Cannot reach the API. Is the backend running?', 0)
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`
    try {
      const body = await response.json()
      message = body.message || message
    } catch {
      /* the body was not JSON */
    }
    // A dead token is dropped immediately; the router reacts to the event
    // only when the current page actually needs authentication.
    if (response.status === 401 && !options.skipAuthExpiry) {
      clearToken()
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('wt:unauthorized'))
      }
    }
    throw response.status === 401 && options.skipAuthExpiry
      ? new ApiError(message, 401)
      : new ApiError(message, response.status)
  }

  return response.json()
}

export const api = {
  baseUrl: BASE_URL,

  programs: (params = {}) => request('/programs', params),
  program: (id) => request(`/programs/${encodeURIComponent(id)}`),
  subdomains: (params = {}) => request('/subdomains', params),
  changes: (params = {}) => request('/changes', params),
  changeCounts: () => request('/changes/count'),
  stats: () => request('/stats'),
  sources: () => request('/sources'),

  // --- Asset Intelligence --------------------------------------------------
  assets: (params = {}) => request('/assets', params),
  asset: (id) => request(`/assets/${encodeURIComponent(id)}`),
  assetStatistics: () => request('/assets/statistics'),
  assetHistory: (id, params = {}) => request(`/assets/${encodeURIComponent(id)}/history`, params),
  assetRelationships: (id, params = {}) => request(`/assets/${encodeURIComponent(id)}/relationships`, params),
  assetObservations: (id, params = {}) => request(`/assets/${encodeURIComponent(id)}/observations`, params),
  assetTechnologies: (id) => request(`/assets/${encodeURIComponent(id)}/technologies`),
  assetCertificates: (id) => request(`/assets/${encodeURIComponent(id)}/certificates`),
  assetDns: (id, params = {}) => request(`/assets/${encodeURIComponent(id)}/dns`, params),

  programAssets: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/assets`, params),
  programAssetStatistics: (id) => request(`/programs/${encodeURIComponent(id)}/assets/statistics`),

  discoveryJobs: (params = {}) => request('/discovery/jobs', params),
  discoveryJob: (id) => request(`/discovery/jobs/${encodeURIComponent(id)}`),
  discoverySources: () => request('/discovery/sources'),
  createDiscoveryJob: (payload) => request('/discovery/jobs', undefined, { method: 'POST', body: payload }),
  cancelDiscoveryJob: (id) =>
    request(`/discovery/jobs/${encodeURIComponent(id)}/cancel`, undefined, { method: 'POST' }),

  relationships: (params = {}) => request('/relationships', params),
  relationshipGraph: (params = {}) => request('/relationships/graph', params),

  assetEvents: (params = {}) => request('/asset-events', params),
  assetEventStatistics: () => request('/asset-events/statistics'),

  certificates: (params = {}) => request('/certificates', params),
  dnsRecords: (params = {}) => request('/dns-records', params),
  technologies: (params = {}) => request('/technologies', params),

  // --- Scope & Change Intelligence ----------------------------------------
  programScope: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/scope/current`, params),
  programScopeRules: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/scope/rules`, params),
  programScopeVersions: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/scope/versions`, params),
  programScopeVersion: (id, version, params = {}) =>
    request(`/programs/${encodeURIComponent(id)}/scope/versions/${encodeURIComponent(version)}`, params),
  programScopeCompare: (id, from, to) =>
    request(`/programs/${encodeURIComponent(id)}/scope/compare`, { from, to }),
  programScopeImpact: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/scope/impact`, params),
  requestScopeRefresh: (id) =>
    request(`/programs/${encodeURIComponent(id)}/scope/refresh`, undefined, { method: 'POST' }),

  scopeChanges: (params = {}) => request('/scope-changes', params),
  scopeChange: (id) => request(`/scope-changes/${encodeURIComponent(id)}`),
  scopeChangeStatistics: () => request('/scope-changes/statistics'),
  scopeChangeImpact: (id) => request(`/scope-changes/${encodeURIComponent(id)}/impact`),

  evaluateScope: (payload) => request('/scope/evaluate', undefined, { method: 'POST', body: payload }),
  evaluateScopeBatch: (payload) => request('/scope/evaluate/batch', undefined, { method: 'POST', body: payload }),

  scopeCollectionJobs: (params = {}) => request('/scope-collection/jobs', params),
  scopeCollectionJobStatistics: () => request('/scope-collection/jobs/statistics'),

  scopeRules: (params = {}) => request('/scope-rules', params),
  scopeRuleStatistics: () => request('/scope-rules/statistics'),

  scopeConflicts: (params = {}) => request('/scope-conflicts', params),
  resolveScopeConflict: (id, payload) =>
    request(`/scope-conflicts/${encodeURIComponent(id)}/resolve`, undefined, { method: 'POST', body: payload }),

  // --- Technology Intelligence ---------------------------------------------
  technologyCatalog: (params = {}) => request('/technologies/catalog', params),
  technologyCatalogEntry: (id) => request(`/technologies/${encodeURIComponent(id)}`),
  technologyCategories: () => request('/technologies/categories'),
  technologyStatistics: () => request('/technologies/statistics'),
  technologyObservations: (params = {}) => request('/technologies/observations', params),
  technologySignatures: (params = {}) => request('/technologies/signatures', params),
  technologyProviders: () => request('/technologies/providers'),
  technologyCatalogAdvisories: (id) => request(`/technologies/${encodeURIComponent(id)}/advisories`),

  assetTechnologyObservations: (id) => request(`/assets/${encodeURIComponent(id)}/technology-observations`),
  assetTechnologyHistory: (id) => request(`/assets/${encodeURIComponent(id)}/technology-history`),
  assetTechnologyEvents: (id, params = {}) => request(`/assets/${encodeURIComponent(id)}/technology-events`, params),
  assetTechnologyExposure: (id) => request(`/assets/${encodeURIComponent(id)}/technology-exposure`),
  fingerprintAsset: (id, payload = {}) =>
    request(`/assets/${encodeURIComponent(id)}/fingerprint`, undefined, { method: 'POST', body: payload }),

  programTechnologies: (id, params = {}) => request(`/programs/${encodeURIComponent(id)}/technologies`, params),
  programTechnologyStatistics: (id) => request(`/programs/${encodeURIComponent(id)}/technology-statistics`),
  fingerprintProgram: (id, payload = {}) =>
    request(`/programs/${encodeURIComponent(id)}/fingerprint`, undefined, { method: 'POST', body: payload }),

  fingerprintJobs: (params = {}) => request('/fingerprinting/jobs', params),
  fingerprintJob: (id) => request(`/fingerprinting/jobs/${encodeURIComponent(id)}`),
  fingerprintJobStatistics: () => request('/fingerprinting/jobs/statistics'),
  cancelFingerprintJob: (id) =>
    request(`/fingerprinting/jobs/${encodeURIComponent(id)}/cancel`, undefined, { method: 'POST' }),

  technologyEvents: (params = {}) => request('/technology-events', params),
  technologyEvent: (id) => request(`/technology-events/${encodeURIComponent(id)}`),
  technologyEventStatistics: () => request('/technology-events/statistics'),
  technologyAdvisories: (params = {}) => request('/technology-advisories', params),

  // --- Smart Intelligence (Module 04) ---------------------------------------
  intelligenceOverview: () => request('/intelligence/overview'),
  intelligenceStatistics: () => request('/intelligence/statistics'),

  intelligenceEvents: (params = {}) => request('/intelligence/events', params),
  intelligenceEvent: (id) => request(`/intelligence/events/${encodeURIComponent(id)}`),
  intelligenceEventStatistics: () => request('/intelligence/events/statistics'),

  intelligenceIncidents: (params = {}) => request('/intelligence/incidents', params),
  intelligenceIncident: (id) => request(`/intelligence/incidents/${encodeURIComponent(id)}`),
  createIntelligenceIncident: (payload) =>
    request('/intelligence/incidents', undefined, { method: 'POST', body: payload }),
  updateIntelligenceIncident: (id, payload) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}`, undefined, { method: 'PATCH', body: payload }),
  acknowledgeIncident: (id, payload = {}) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/acknowledge`, undefined, { method: 'POST', body: payload }),
  resolveIncident: (id, payload = {}) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/resolve`, undefined, { method: 'POST', body: payload }),
  dismissIncident: (id, payload = {}) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/dismiss`, undefined, { method: 'POST', body: payload }),
  assignIncident: (id, payload = {}) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/assign`, undefined, { method: 'POST', body: payload }),
  incidentHistory: (id) => request(`/intelligence/incidents/${encodeURIComponent(id)}/history`),
  incidentRelatedEvents: (id, params = {}) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/related-events`, params),
  incidentRecommendations: (id) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/recommendations`),
  submitIncidentFeedback: (id, payload) =>
    request(`/intelligence/incidents/${encodeURIComponent(id)}/feedback`, undefined, { method: 'POST', body: payload }),

  intelligenceCorrelations: (params = {}) => request('/intelligence/correlations', params),
  intelligenceScoringModel: () => request('/intelligence/scoring-model'),
  intelligenceScoringRules: () => request('/intelligence/scoring-rules'),
  intelligencePreferences: (params = {}) => request('/intelligence/preferences', params),
  updateIntelligencePreferences: (payload) =>
    request('/intelligence/preferences', undefined, { method: 'PATCH', body: payload }),

  // --- Smart Reconnaissance (Module 05) ------------------------------------
  reconOverview: () => request('/recon/overview'),
  reconStatistics: () => request('/recon/statistics'),

  workflows: (params = {}) => request('/workflows', params),
  workflow: (id) => request(`/workflows/${encodeURIComponent(id)}`),
  workflowStatistics: () => request('/workflows/statistics'),
  createWorkflow: (payload) => request('/workflows', undefined, { method: 'POST', body: payload }),
  updateWorkflow: (id, payload) =>
    request(`/workflows/${encodeURIComponent(id)}`, undefined, { method: 'PATCH', body: payload }),
  deleteWorkflow: (id) =>
    request(`/workflows/${encodeURIComponent(id)}`, undefined, { method: 'DELETE' }),
  duplicateWorkflow: (id) =>
    request(`/workflows/${encodeURIComponent(id)}/duplicate`, undefined, { method: 'POST', body: {} }),
  enableWorkflow: (id) =>
    request(`/workflows/${encodeURIComponent(id)}/enable`, undefined, { method: 'POST', body: {} }),
  disableWorkflow: (id) =>
    request(`/workflows/${encodeURIComponent(id)}/disable`, undefined, { method: 'POST', body: {} }),
  validateWorkflow: (id) =>
    request(`/workflows/${encodeURIComponent(id)}/validate`, undefined, { method: 'POST', body: {} }),
  previewWorkflow: (id, payload = {}) =>
    request(`/workflows/${encodeURIComponent(id)}/preview`, undefined, { method: 'POST', body: payload }),
  executeWorkflow: (id, payload) =>
    request(`/workflows/${encodeURIComponent(id)}/execute`, undefined, { method: 'POST', body: payload }),

  workflowRuns: (params = {}) => request('/workflow-runs', params),
  workflowRun: (id) => request(`/workflow-runs/${encodeURIComponent(id)}`),
  cancelWorkflowRun: (id) =>
    request(`/workflow-runs/${encodeURIComponent(id)}/cancel`, undefined, { method: 'POST', body: {} }),
  pauseWorkflowRun: (id) =>
    request(`/workflow-runs/${encodeURIComponent(id)}/pause`, undefined, { method: 'POST', body: {} }),
  resumeWorkflowRun: (id) =>
    request(`/workflow-runs/${encodeURIComponent(id)}/resume`, undefined, { method: 'POST', body: {} }),
  workflowRunSteps: (id) => request(`/workflow-runs/${encodeURIComponent(id)}/steps`),
  workflowRunArtifacts: (id, params = {}) =>
    request(`/workflow-runs/${encodeURIComponent(id)}/artifacts`, params),

  workflowSchedules: (params = {}) => request('/workflow-schedules', params),
  createWorkflowSchedule: (payload) =>
    request('/workflow-schedules', undefined, { method: 'POST', body: payload }),
  updateWorkflowSchedule: (id, payload) =>
    request(`/workflow-schedules/${encodeURIComponent(id)}`, undefined, { method: 'PATCH', body: payload }),
  deleteWorkflowSchedule: (id) =>
    request(`/workflow-schedules/${encodeURIComponent(id)}`, undefined, { method: 'DELETE' }),

  reconPolicy: () => request('/recon/policy'),
  updateReconPolicy: (payload) =>
    request('/recon/policy', undefined, { method: 'PATCH', body: payload }),

  reconTools: () => request('/recon/tools'),
  reconToolsHealth: () => request('/recon/tools/health'),

  reconAuditLogs: (params = {}) => request('/recon/audit-logs', params),
  reconArtifacts: (params = {}) => request('/recon/artifacts', params),

  // --- Program Intelligence & Bounty Strategy (Module 06) -----------------
  programIntelligenceOverview: () => request('/program-intelligence/overview'),
  programIntelligencePrograms: (params = {}) => request('/program-intelligence/programs', params),
  programIntelligenceProgram: (id) => request(`/program-intelligence/programs/${encodeURIComponent(id)}`),
  programIntelligencePriority: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/priority`),
  programIntelligencePriorityHistory: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/priority-history`),
  programIntelligenceSync: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/sync`, undefined, { method: 'POST', body: {} }),
  programIntelligenceScopeAnalysis: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/scope-analysis`),
  programIntelligenceScopeHistory: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/scope-history`),
  programIntelligenceCoverage: (id) =>
    request(`/program-intelligence/programs/${encodeURIComponent(id)}/coverage`),
  programIntelligencePriorities: (params = {}) => request('/program-intelligence/priorities', params),
  assetPriorities: (params = {}) => request('/program-intelligence/asset-priorities', params),
  assetPriority: (assetId) =>
    request(`/program-intelligence/assets/${encodeURIComponent(assetId)}/priority`),

  recommendations: (params = {}) => request('/recommendations', params),
  recommendation: (id) => request(`/recommendations/${encodeURIComponent(id)}`),
  createRecommendation: (payload) =>
    request('/recommendations', undefined, { method: 'POST', body: payload }),
  acceptRecommendation: (id, note) =>
    request(`/recommendations/${encodeURIComponent(id)}/accept`, undefined, { method: 'POST', body: { note } }),
  dismissRecommendation: (id, note) =>
    request(`/recommendations/${encodeURIComponent(id)}/dismiss`, undefined, { method: 'POST', body: { note } }),
  reassessRecommendation: (id, note) =>
    request(`/recommendations/${encodeURIComponent(id)}/reassess`, undefined, { method: 'POST', body: { note } }),
  convertRecommendationToPlan: (id, payload = {}) =>
    request(`/recommendations/${encodeURIComponent(id)}/convert-to-plan`, undefined, { method: 'POST', body: payload }),

  researchPlans: (params = {}) => request('/research-plans', params),
  researchPlan: (id) => request(`/research-plans/${encodeURIComponent(id)}`),
  createResearchPlan: (payload) =>
    request('/research-plans', undefined, { method: 'POST', body: payload }),
  updateResearchPlan: (id, payload) =>
    request(`/research-plans/${encodeURIComponent(id)}`, undefined, { method: 'PATCH', body: payload }),
  setResearchPlanStatus: (id, status, note) =>
    request(`/research-plans/${encodeURIComponent(id)}/status`, undefined, { method: 'PATCH', body: { status, note } }),
  archiveResearchPlan: (id) =>
    request(`/research-plans/${encodeURIComponent(id)}`, undefined, { method: 'DELETE' }),

  advisories: (params = {}) => request('/advisories', params),
  advisory: (id) => request(`/advisories/${encodeURIComponent(id)}`),
  refreshAdvisories: () => request('/advisories/refresh', undefined, { method: 'POST', body: {} }),
  assetAdvisories: (assetId) => request(`/assets/${encodeURIComponent(assetId)}/advisories`),

  comparisons: (params = {}) => request('/comparisons', params),
  comparePrograms: (programIds) =>
    request('/comparisons', undefined, { method: 'POST', body: { program_ids: programIds } }),
  storeComparison: (programIds, note) =>
    request('/comparisons/store', undefined, { method: 'POST', body: { program_ids: programIds, note } }),
  deleteComparison: (id) =>
    request(`/comparisons/${encodeURIComponent(id)}`, undefined, { method: 'DELETE' }),

  prioritySettings: () => request('/priority-settings'),
  updatePrioritySettings: (payload) =>
    request('/priority-settings', undefined, { method: 'PATCH', body: payload }),

  reconKillSwitch: () => request('/recon/kill-switch'),
  engageKillSwitch: (payload = {}) =>
    request('/recon/kill-switch', undefined, { method: 'POST', body: payload }),
  disengageKillSwitch: () =>
    request('/recon/kill-switch', undefined, { method: 'DELETE', body: {} }),

  // --- Authentication (Module 07) ------------------------------------------
  login: (email, password) =>
    request('/auth/login', undefined, {
      method: 'POST',
      body: { email, password },
      skipAuthExpiry: true,
    }),
  logout: () => request('/auth/logout', undefined, { method: 'POST', body: {} }),
  me: () => request('/auth/me'),

  // --- Access grants (admin/operator only) ---------------------------------
  accessGrants: (params = {}) => request('/admin/access-grants', params),
  createAccessGrant: (payload) =>
    request('/admin/access-grants', undefined, { method: 'POST', body: payload }),
  revokeAccessGrant: (id) =>
    request(`/admin/access-grants/${encodeURIComponent(id)}`, undefined, { method: 'DELETE' }),

  // --- Findings (Module 07) ------------------------------------------------
  findings: (params = {}) => request('/findings', params),
  finding: (id) => request(`/findings/${encodeURIComponent(id)}`),
  createFinding: (payload) => request('/findings', undefined, { method: 'POST', body: payload }),
  updateFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}`, undefined, { method: 'PATCH', body: payload }),
  transitionFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/transition`, undefined, { method: 'POST', body: payload }),
  findingHistory: (id) => request(`/findings/${encodeURIComponent(id)}/history`),
  validateFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/validate`, undefined, { method: 'POST', body: payload }),
  findingValidationHistory: (id) => request(`/findings/${encodeURIComponent(id)}/validation-history`),
  findingDuplicates: (id) => request(`/findings/${encodeURIComponent(id)}/duplicates`),
  mergeFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/merge`, undefined, { method: 'POST', body: payload }),
  separateFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/separate`, undefined, { method: 'POST', body: payload }),
  markFindingsRelated: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/mark-related`, undefined, { method: 'POST', body: payload }),
  findingNotes: (id) => request(`/findings/${encodeURIComponent(id)}/notes`),
  addFindingNote: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/notes`, undefined, { method: 'POST', body: payload }),
  assignFinding: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/assign`, undefined, { method: 'POST', body: payload }),
  findingEvidence: (id) => request(`/findings/${encodeURIComponent(id)}/evidence`),
  addFindingEvidence: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/evidence`, undefined, { method: 'POST', body: payload }),
  archiveFindingEvidence: (id, evidenceId) =>
    request(`/findings/${encodeURIComponent(id)}/evidence/${encodeURIComponent(evidenceId)}`, undefined, {
      method: 'DELETE',
    }),
  findingReports: (id) => request(`/findings/${encodeURIComponent(id)}/reports`),
  createFindingReport: (id, payload) =>
    request(`/findings/${encodeURIComponent(id)}/reports`, undefined, { method: 'POST', body: payload }),
  findingReport: (reportId) => request(`/reports/${encodeURIComponent(reportId)}`),
  updateFindingReport: (reportId, payload) =>
    request(`/reports/${encodeURIComponent(reportId)}`, undefined, { method: 'PATCH', body: payload }),
  findingRecommendations: (id) => request(`/findings/${encodeURIComponent(id)}/recommendations`),
  dismissFindingRecommendation: (id, recommendationId, payload) =>
    request(
      `/findings/${encodeURIComponent(id)}/recommendations/${encodeURIComponent(recommendationId)}/dismiss`,
      undefined,
      { method: 'POST', body: payload }
    ),

  /**
   * Authenticated export download: the endpoint requires a Bearer token,
   * so this fetches the file as a blob instead of using a plain link.
   *
   * @returns {Promise<{blob: Blob, filename: string}>}
   */
  async exportFindingReport(reportId, format = 'markdown') {
    const url = `${BASE_URL}/reports/${encodeURIComponent(reportId)}/export?format=${encodeURIComponent(format)}`
    const headers = { Accept: '*/*' }
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`

    let response
    try {
      response = await fetch(url, { headers })
    } catch {
      throw new ApiError('Cannot reach the API. Is the backend running?', 0)
    }
    if (!response.ok) {
      let message = `Export failed with status ${response.status}`
      try {
        const body = await response.json()
        message = body.message || message
      } catch {
        /* not JSON */
      }
      throw new ApiError(message, response.status)
    }

    const disposition = response.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename="?([^";]+)"?/i)
    const filename = match ? match[1] : `watchtower-report-${reportId}.${format === 'html' ? 'html' : format === 'json' ? 'json' : 'md'}`

    return { blob: await response.blob(), filename }
  },

  async health() {
    const response = await fetch(`${API_ROOT}/health`, { headers: { Accept: 'application/json' } })
    const body = await response.json().catch(() => ({}))
    return { ok: response.ok, status: response.status, ...body }
  },
}
