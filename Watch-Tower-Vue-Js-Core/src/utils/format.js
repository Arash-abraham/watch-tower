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

export const JOB_STATUS_CLASSES = {
  QUEUED: 'border-white/15 bg-white/5 text-gray-300',
  RUNNING: 'border-cyan-400/30 bg-cyan-400/10 text-cyan-300',
  COMPLETED: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  PARTIAL: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  FAILED: 'border-red-400/30 bg-red-400/10 text-red-300',
  CANCELLED: 'border-white/15 bg-white/5 text-gray-500',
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
