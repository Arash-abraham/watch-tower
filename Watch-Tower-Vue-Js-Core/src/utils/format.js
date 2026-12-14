const dateFormatter = new Intl.DateTimeFormat(undefined, {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
})

export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return dateFormatter.format(date)
}

export function timeAgo(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'

  const seconds = Math.round((date.getTime() - Date.now()) / 1000)
  const units = [
    { limit: 60, divisor: 1, unit: 'second' },
    { limit: 3600, divisor: 60, unit: 'minute' },
    { limit: 86400, divisor: 3600, unit: 'hour' },
    { limit: 604800, divisor: 86400, unit: 'day' },
    { limit: 2629800, divisor: 604800, unit: 'week' },
    { limit: Infinity, divisor: 2629800, unit: 'month' },
  ]

  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })

  for (const { limit, divisor, unit } of units) {
    if (Math.abs(seconds) < limit) {
      return formatter.format(Math.round(seconds / divisor), unit)
    }
  }

  return formatDateTime(value)
}

export function formatNumber(value) {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat().format(value)
}

export function formatMoney(value, currency) {
  if (value === null || value === undefined || value === 0) return null
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: currency || 'USD',
      maximumFractionDigits: 0,
    }).format(value)
  } catch {
    return `${value}`
  }
}

export const SOURCE_LABELS = {
  bugcrowd: 'Bugcrowd',
  hackerone: 'HackerOne',
  yeswehack: 'YesWeHack',
  intigriti: 'Intigriti',
  local: 'Local',
}

export const CHANGE_LABELS = {
  program_added: 'New program',
  program_removed: 'Program closed',
  scope_added: 'Scope added',
  scope_removed: 'Scope removed',
  out_scope_added: 'Out-of-scope added',
  out_scope_removed: 'Out-of-scope removed',
  conflict: 'Conflict',
}

export function sourceLabel(source) {
  return SOURCE_LABELS[source] || source
}

// --- Asset Intelligence ----------------------------------------------------

export const ASSET_TYPE_LABELS = {
  DOMAIN: 'Domain',
  SUBDOMAIN: 'Subdomain',
  IP: 'IP address',
  ASN: 'ASN',
  CERTIFICATE: 'Certificate',
  SERVICE: 'Service',
  TECHNOLOGY: 'Technology',
  CLOUD_PROVIDER: 'Cloud provider',
  URL: 'URL',
  DISCOVERY_SOURCE: 'Discovery source',
}

export const SCOPE_STATUS_LABELS = {
  IN_SCOPE: 'In scope',
  OUT_OF_SCOPE: 'Out of scope',
  UNKNOWN: 'Unknown',
  PENDING_REVIEW: 'Pending review',
  CONFLICT: 'Conflict',
}

/** Tailwind classes for scope badges (same palette as the rest of the UI). */
export const SCOPE_STATUS_CLASSES = {
  IN_SCOPE: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  OUT_OF_SCOPE: 'border-red-400/30 bg-red-400/10 text-red-300',
  UNKNOWN: 'border-white/15 bg-white/5 text-gray-400',
  PENDING_REVIEW: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  CONFLICT: 'border-fuchsia-400/30 bg-fuchsia-400/10 text-fuchsia-300',
}

export const ASSET_EVENT_LABELS = {
  ASSET_DISCOVERED: 'Asset discovered',
  ASSET_REDISCOVERED: 'Asset re-observed',
  ASSET_REMOVED_FROM_OBSERVATION: 'No longer observed',
  DNS_RECORD_ADDED: 'DNS record added',
  DNS_RECORD_REMOVED: 'DNS record removed',
  DNS_RECORD_CHANGED: 'DNS record changed',
  IP_CHANGED: 'IP changed',
  CERTIFICATE_DISCOVERED: 'Certificate discovered',
  CERTIFICATE_EXPIRING: 'Certificate expiring',
  CERTIFICATE_REPLACED: 'Certificate replaced',
  TECHNOLOGY_CHANGED: 'Technology changed',
  SCOPE_CLASSIFICATION_CHANGED: 'Scope classification changed',
  ASSET_ASSOCIATION_CHANGED: 'Program association changed',
}

export const RUN_STATUS_CLASSES = {
  PENDING: 'border-white/15 bg-white/5 text-gray-300',
  QUEUED: 'border-white/15 bg-white/5 text-gray-300',
  RUNNING: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  PAUSED: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  COMPLETED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  COMPLETED_WITH_WARNINGS: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  FAILED: 'border-red-400/30 bg-red-400/10 text-red-300',
  CANCELLED: 'border-white/15 bg-white/5 text-gray-500',
}

export const JOB_STATUS_CLASSES = {
  QUEUED: 'border-white/15 bg-white/5 text-gray-300',
  RUNNING: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  COMPLETED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  PARTIAL: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  FAILED: 'border-red-400/30 bg-red-400/10 text-red-300',
  CANCELLED: 'border-white/15 bg-white/5 text-gray-500',
}

// --- Scope & Change Intelligence -------------------------------------------

export const SCOPE_EVENT_LABELS = {
  SCOPE_RULE_ADDED: 'Rule added',
  SCOPE_RULE_REMOVED: 'Rule removed',
  SCOPE_RULE_MODIFIED: 'Rule modified',
  SCOPE_EXPANDED: 'Scope expanded',
  SCOPE_RESTRICTED: 'Scope restricted',
  SCOPE_CATEGORY_CHANGED: 'Category changed',
  SCOPE_RESTRICTION_CHANGED: 'Restrictions changed',
  SCOPE_SOURCE_CHANGED: 'Source changed',
  SCOPE_COLLECTION_FAILED: 'Collection failed',
  SCOPE_COLLECTION_RECOVERED: 'Collection recovered',
  SCOPE_CONFLICT_DETECTED: 'Rule conflict',
  ASSET_SCOPE_RECLASSIFIED: 'Asset reclassified',
}

export const SCOPE_PRIORITY_CLASSES = {
  CRITICAL: 'border-red-400/40 bg-red-400/15 text-red-300',
  HIGH: 'border-orange-400/30 bg-orange-400/10 text-orange-300',
  MEDIUM: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  LOW: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  INFO: 'border-white/15 bg-white/5 text-gray-400',
}

export const SCOPE_IMPACT_CLASSES = {
  EXPANSION: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  RESTRICTION: 'border-red-400/30 bg-red-400/10 text-red-300',
  NEUTRAL: 'border-white/15 bg-white/5 text-gray-400',
}

export const SCOPE_RULE_TYPE_LABELS = {
  EXACT_DOMAIN: 'Exact domain',
  WILDCARD_DOMAIN: 'Wildcard domain',
  IP_ADDRESS: 'IP address',
  CIDR_RANGE: 'CIDR range',
  URL: 'URL',
  URL_PATTERN: 'URL pattern',
  MOBILE_APPLICATION: 'Mobile app',
  ANDROID_PACKAGE: 'Android package',
  IOS_APPLICATION: 'iOS application',
  SOURCE_CODE_REPOSITORY: 'Source repository',
  OTHER: 'Other',
}

export const COLLECTION_STATUS_CLASSES = {
  QUEUED: 'border-white/15 bg-white/5 text-gray-300',
  RUNNING: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  SUCCESS: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  UNCHANGED: 'border-white/15 bg-white/5 text-gray-400',
  FAILED: 'border-red-400/30 bg-red-400/10 text-red-300',
}

export const TECH_CATEGORY_LABELS = {
  WEB_SERVER: 'Web server',
  BACKEND_FRAMEWORK: 'Backend framework',
  FRONTEND_FRAMEWORK: 'Frontend framework',
  JAVASCRIPT_LIBRARY: 'JavaScript library',
  CMS: 'CMS',
  CDN_EDGE: 'CDN / Edge',
  WAF: 'WAF',
  CLOUD_PLATFORM: 'Cloud platform',
  DATABASE: 'Database',
  API_TECHNOLOGY: 'API technology',
  AUTHENTICATION: 'Authentication',
  LANGUAGE_RUNTIME: 'Language / Runtime',
}

export const INTEL_CATEGORY_LABELS = {
  ASSET_DISCOVERY: 'Asset discovery',
  SCOPE_CHANGE: 'Scope change',
  INFRASTRUCTURE_CHANGE: 'Infrastructure change',
  DNS_CHANGE: 'DNS change',
  CERTIFICATE_CHANGE: 'Certificate change',
  TECHNOLOGY_CHANGE: 'Technology change',
  TECHNOLOGY_EXPOSURE: 'Technology exposure',
  PROGRAM_CHANGE: 'Program change',
  PROVIDER_HEALTH: 'Provider health',
  ASSET_RELATIONSHIP_CHANGE: 'Relationship change',
  MULTI_SIGNAL_CHANGE: 'Multi-signal change',
}

export const INCIDENT_STATUS_LABELS = {
  OPEN: 'Open',
  ACKNOWLEDGED: 'Acknowledged',
  INVESTIGATING: 'Investigating',
  RESOLVED: 'Resolved',
  DISMISSED: 'Dismissed',
  REOPENED: 'Reopened',
}

export const INCIDENT_STATUS_CLASSES = {
  OPEN: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  ACKNOWLEDGED: 'border-blue-400/30 bg-blue-400/10 text-blue-300',
  INVESTIGATING: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  RESOLVED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  DISMISSED: 'border-white/15 bg-white/5 text-gray-500',
  REOPENED: 'border-orange-400/30 bg-orange-400/10 text-orange-300',
}

export const FEEDBACK_TYPE_LABELS = {
  USEFUL: 'Useful',
  NOT_USEFUL: 'Not useful',
  DUPLICATE: 'Duplicate',
  INCORRECT_CORRELATION: 'Wrong correlation',
  INCORRECT_PRIORITY: 'Wrong priority',
  FALSE_POSITIVE: 'False positive',
  NEEDS_INVESTIGATION: 'Needs investigation',
}

export function intelCategoryLabel(category) {
  return INTEL_CATEGORY_LABELS[category] || category
}

export function incidentStatusLabel(status) {
  return INCIDENT_STATUS_LABELS[status] || status
}

export const TECH_EVENT_LABELS = {
  TECHNOLOGY_FIRST_SEEN: 'First seen',
  TECHNOLOGY_REDISCOVERED: 'Rediscovered',
  TECHNOLOGY_REMOVED_FROM_OBSERVATION: 'No longer observed',
  TECHNOLOGY_VERSION_CHANGED: 'Version changed',
  TECHNOLOGY_CONFIDENCE_CHANGED: 'Confidence changed',
  TECHNOLOGY_CATEGORY_CHANGED: 'Category changed',
  TECHNOLOGY_CONFLICT_DETECTED: 'Signal conflict',
  TECHNOLOGY_PROVIDER_FAILED: 'Provider failed',
}

export const TECH_STATUS_CLASSES = {
  ACTIVE: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  STALE: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  REMOVED: 'border-white/15 bg-white/5 text-gray-400',
}

export const TECH_EXPOSURE_LABELS = {
  POSSIBLE_EXPOSURE: 'Possible exposure',
  OUTDATED_TECHNOLOGY: 'Outdated',
  END_OF_LIFE: 'End of life',
  ADVISORY_MATCH: 'Advisory match',
  NEEDS_MANUAL_REVIEW: 'Needs review',
}

export const TECH_EXPOSURE_CLASSES = {
  POSSIBLE_EXPOSURE: 'border-orange-400/30 bg-orange-400/10 text-orange-300',
  OUTDATED_TECHNOLOGY: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  END_OF_LIFE: 'border-red-400/40 bg-red-400/15 text-red-300',
  ADVISORY_MATCH: 'border-fuchsia-400/30 bg-fuchsia-400/10 text-fuchsia-300',
  NEEDS_MANUAL_REVIEW: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
}

export function techCategoryLabel(category) {
  return TECH_CATEGORY_LABELS[category] || category
}

export function techEventLabel(type) {
  return TECH_EVENT_LABELS[type] || type
}

export function techExposureLabel(label) {
  return TECH_EXPOSURE_LABELS[label] || label
}

export function scopeEventLabel(type) {
  return SCOPE_EVENT_LABELS[type] || type
}

export function scopeRuleTypeLabel(type) {
  return SCOPE_RULE_TYPE_LABELS[type] || type
}

export function assetTypeLabel(type) {
  return ASSET_TYPE_LABELS[type] || type
}

export function scopeStatusLabel(status) {
  return SCOPE_STATUS_LABELS[status] || status
}

export function assetEventLabel(type) {
  return ASSET_EVENT_LABELS[type] || type
}

// --- Program Intelligence & Bounty Strategy (Module 06) --------------------

export const REC_CATEGORY_LABELS = {
  NEW_SCOPE: 'New scope',
  NEW_APPLICATION_SURFACE: 'New application surface',
  API_RESEARCH_OPPORTUNITY: 'API research opportunity',
  TECHNOLOGY_CHANGE: 'Technology change',
  AUTHENTICATION_SURFACE_CHANGE: 'Auth surface change',
  COVERAGE_GAP: 'Coverage gap',
  PROGRAM_POLICY_CHANGE: 'Program policy change',
  HISTORICAL_CHANGE_REASSESSMENT: 'Reassessment',
}

export const REC_STATUS_LABELS = {
  OPEN: 'Open',
  ACCEPTED: 'Accepted',
  DISMISSED: 'Dismissed',
  CONVERTED_TO_PLAN: 'Converted to plan',
  EXPIRED: 'Expired',
}

export const REC_STATUS_CLASSES = {
  OPEN: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  ACCEPTED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  DISMISSED: 'border-white/15 bg-white/5 text-gray-400',
  CONVERTED_TO_PLAN: 'border-violet-400/30 bg-violet-400/10 text-violet-300',
  EXPIRED: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
}

export const PLAN_STATUS_LABELS = {
  DRAFT: 'Draft',
  READY: 'Ready',
  IN_PROGRESS: 'In progress',
  PAUSED: 'Paused',
  COMPLETED: 'Completed',
  ARCHIVED: 'Archived',
}

export const PLAN_STATUS_CLASSES = {
  DRAFT: 'border-white/15 bg-white/5 text-gray-300',
  READY: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  IN_PROGRESS: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  PAUSED: 'border-orange-400/30 bg-orange-400/10 text-orange-300',
  COMPLETED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  ARCHIVED: 'border-white/10 bg-white/[0.03] text-gray-500',
}

export const PRIORITY_BAND_LABELS = {
  CRITICAL_RESEARCH_PRIORITY: 'Critical',
  HIGH_RESEARCH_PRIORITY: 'High',
  MEDIUM_RESEARCH_PRIORITY: 'Medium',
  LOW_RESEARCH_PRIORITY: 'Low',
  INSUFFICIENT_INTELLIGENCE: 'Insufficient intelligence',
}

export const PRIORITY_BAND_CLASSES = {
  CRITICAL_RESEARCH_PRIORITY: 'border-red-400/30 bg-red-400/10 text-red-300',
  HIGH_RESEARCH_PRIORITY: 'border-orange-400/30 bg-orange-400/10 text-orange-300',
  MEDIUM_RESEARCH_PRIORITY: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  LOW_RESEARCH_PRIORITY: 'border-white/15 bg-white/5 text-gray-300',
  INSUFFICIENT_INTELLIGENCE: 'border-fuchsia-400/30 bg-fuchsia-400/10 text-fuchsia-300',
}

export function recCategoryLabel(category) {
  return REC_CATEGORY_LABELS[category] || category
}

export function priorityBandLabel(band) {
  return PRIORITY_BAND_LABELS[band] || band || '—'
}
