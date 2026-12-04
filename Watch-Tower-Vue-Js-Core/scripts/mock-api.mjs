/**
 * DEV-ONLY demo API for working on the Vue frontend without the backend.
 *
 * The real API is the Laravel core (Watch-Tower-Laravel-Core). This script
 * mimics its documented endpoints (docs/API.md) with deterministic fake data
 * so `npm run dev` has something to talk to in environments where PHP/MongoDB
 * are not available (e.g. UI sandboxes). It is NEVER used in production:
 * Vite proxies /api to VITE_PROXY_TARGET (default http://127.0.0.1:8000), and
 * this script simply listens on that port when you start it manually:
 *
 *   npm run mock-api      # terminal 1  (demo data on :8000)
 *   npm run dev           # terminal 2  (Vite on :5173, proxies /api)
 *
 * No Laravel or Python code is touched by this file.
 */

import http from 'node:http'

const PORT = Number(process.env.MOCK_API_PORT || 8000)
const HOST = '0.0.0.0'
const API = '/api/v2.1'

/* ── deterministic PRNG so the dataset is stable between restarts ── */
function mulberry32(seed) {
  return function () {
    seed |= 0
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const rand = mulberry32(20261105)
const pick = (list) => list[Math.floor(rand() * list.length)]
const hexId = (n) => (BigInt('0x6712f0c1a1b2c3d4e5f60718') + BigInt(n)).toString(16).padStart(24, '0')

const NOW = Date.now()
const HOUR = 3600_000
const DAY = 24 * HOUR
const iso = (ms) => new Date(ms).toISOString()
const hashCode = (s) => { let h = 0; for (let i = 0; i < s.length; i += 1) { h = (Math.imul(31, h) + s.charCodeAt(i)) | 0 } return h }

/* ── dataset ─────────────────────────────────────────────────────── */
const NAMES = [
  'Tesla', 'Shopify', 'GitLab', 'Nextcloud', 'Automattic', 'Slack', 'Uber', 'Airbnb',
  'Dropbox', 'GitHub', 'Mozilla', 'Cloudflare', 'Discord', 'Spotify', 'Netflix', 'Adobe',
  'Intel', 'Sony', 'PlayStation', 'Nintendo', 'Valve', 'Steam', 'Epic Games', 'Riot Games',
  'Roblox', 'TikTok', 'ByteDance', 'Snapchat', 'Reddit', 'Pinterest', 'LinkedIn', 'Microsoft',
  'Google', 'Amazon', 'AWS', 'Oracle', 'SAP', 'Salesforce', 'Atlassian', 'Trello',
  'Bitbucket', 'Zoom', 'Twilio', 'Stripe', 'PayPal', 'Coinbase', 'Binance', 'Kraken',
]
const SOURCES = ['bugcrowd', 'hackerone', 'yeswehack', 'intigriti', 'local']
const SEVERITIES = ['critical', 'high', 'medium', 'low']
const PAYOUTS = [500, 1000, 2500, 5000, 10000, 15000, 25000, 50000, 100000]
const CHANGE_TYPES = [
  'program_added', 'program_removed', 'scope_added', 'scope_removed',
  'out_scope_added', 'out_scope_removed', 'conflict',
]

const slugify = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '')

function programUrl(source, slug) {
  switch (source) {
    case 'bugcrowd': return `https://bugcrowd.com/engagements/${slug}`
    case 'hackerone': return `https://hackerone.com/${slug}`
    case 'yeswehack': return `https://yeswehack.com/programs/${slug}`
    case 'intigriti': return `https://app.intigriti.com/programs/${slug}-org/${slug}/detail`
    default: return `https://security.${slug.replace(/-/g, '')}.example.com/vulnerability-disclosure`
  }
}

function buildAssets(domain, slug, count, kind) {
  const clean = slug.replace(/-/g, '')
  const longPath = '/en-US/enterprise/account-management/self-service/v3/dashboard/overview/settings/notifications'
  const patterns = kind === 'in'
    ? [
        (i) => ({ target: i === 0 ? `*.${domain}` : `*.${['api', 'staging', 'dev', 'cloud', 'app', 'cdn', 'edge'][i % 7]}${i > 7 ? Math.floor(i / 7) : ''}.${domain}`, type: 'wildcard' }),
        (i) => ({ target: `https://${['app', 'api', 'www', 'go', 'my', 'portal'][i % 6]}${i > 6 ? i : ''}.${domain}/`, type: 'url' }),
        (i) => ({ target: `https://partner-portal.staging.${domain}${longPath}?tenant=${slug}-${i}`, type: 'url' }),
        (i) => ({ target: `https://checkout.${domain}/payments/callback/oauth2/authorize/step-${i}`, type: 'url' }),
        (i) => ({ target: `com.${clean}${i > 0 ? `.module${i}` : ''}.android`, type: 'android' }),
        (i) => ({ target: `com.${clean}${i > 0 ? `.module${i}` : ''}.ios`, type: 'ios' }),
        (i) => ({ target: `https://github.com/${slug}/${['core', 'api', 'web', 'mobile', 'sdk'][i % 5]}${i > 5 ? `-${i}` : ''}`, type: 'source_code' }),
        (i) => ({ target: `203.0.${113 + (i % 10)}.${(i * 17) % 256}/32`, type: 'ip_address' }),
      ]
    : [
        (i) => ({ target: `https://${['status', 'blog', 'careers', 'shop', 'community', 'docs'][i % 6]}${i > 6 ? i : ''}.${domain}/`, type: 'url' }),
        (i) => ({ target: `https://shop.${domain}/checkout/billing/subscription-management${longPath}?ref=${slug}-${i}`, type: 'url' }),
        (i) => ({ target: `*.${['thirdparty', 'sandbox', 'legacy', 'corp'][i % 4]}${i > 4 ? i : ''}.${domain}`, type: 'wildcard' }),
        (i) => ({ target: `https://mail.${domain}/owa/auth/logon.aspx?replaceCurrent=${i}&url=https%3A%2F%2Fmail.${domain}%2Fowa%2F`, type: 'url' }),
        (i) => ({ target: `198.51.100.${(i * 23) % 256}/28`, type: 'ip_address' }),
      ]

  const assets = []
  const seen = new Set()
  let i = 0
  while (assets.length < count) {
    const pattern = patterns[i % patterns.length]
    const round = Math.floor(i / patterns.length)
    const asset = pattern(round)
    i += 1
    if (seen.has(asset.target)) continue
    seen.add(asset.target)

    if (kind === 'in') {
      asset.max_severity = pick(SEVERITIES)
      asset.eligible_for_bounty = rand() > 0.25
      asset.eligible_for_submission = true
      if (assets.length % 9 === 4) {
        asset.instruction = `Only test against your own tenant. Accounts can be provisioned at https://signup.${domain}/researcher — attacks that degrade production services, physical attacks and social engineering are excluded.`
      }
    } else if (assets.length % 7 === 3) {
      asset.instruction = 'Owned by a third-party vendor; report issues to the vendor directly.'
    }
    assets.push(asset)
  }
  return assets
}

const programs = NAMES.map((name, index) => {
  const slug = slugify(name)
  const domain = `${slug.replace(/-/g, '')}.com`
  const source = SOURCES[index % SOURCES.length]
  const active = index % 11 !== 10

  // A couple of programs deliberately have very large scopes so the
  // detail page pagination is easy to exercise in the demo.
  const inCount = name === 'Shopify' ? 68 : name === 'GitLab' ? 44 : 5 + ((index * 13) % 46)
  const outCount = name === 'Shopify' ? 47 : 2 + ((index * 7) % 34)

  const inDetails = buildAssets(domain, slug, inCount, 'in')
  const outDetails = buildAssets(domain, slug, outCount, 'out')

  const conflicts = []
  if (index % 17 === 3) {
    const target = outDetails[0].target
    inDetails.push({ target, type: outDetails[0].type, max_severity: 'low', eligible_for_bounty: false })
    conflicts.push(target)
  }

  const offersBounties = index % 3 !== 2
  const meta = {
    offers_bounties: offersBounties,
    max_payout: offersBounties ? PAYOUTS[index % PAYOUTS.length] : null,
    min_bounty: offersBounties ? 100 : null,
    currency: index % 5 === 4 ? 'EUR' : 'USD',
    allows_disclosure: index % 4 !== 1,
    managed: index % 6 === 0,
    status: active ? 'open' : 'closed',
  }

  return {
    id: hexId(index + 1),
    source,
    slug,
    name: name === 'AWS'
      ? 'Amazon Web Services — International Vulnerability Disclosure & Bug Bounty Programme'
      : name,
    url: programUrl(source, slug),
    active,
    scopes: inDetails.map((a) => a.target),
    out_of_scope: outDetails.map((a) => a.target),
    scope_details: { in: inDetails, out: outDetails },
    conflicts,
    meta,
    first_seen_at: iso(NOW - (30 + index * 3) * DAY),
    last_synced_at: iso(NOW - (index % 24) * HOUR - (index * 7 % 60) * 60_000),
  }
})

// Synthetic subdomain history covers pagination, overlapping provenance and partial runs.
const subdomains = programs.slice(1, 4).flatMap((program, index) => {
  const count = [31, 8, 0][index]
  const finished = iso(NOW - 2 * HOUR)
  const rows = Array.from({ length: count }, (_, i) => ({
    id: hexId(2000 + index * 100 + i),
    host: `${['api', 'docs', 'status', 'portal', 'cdn'][i % 5]}-${i + 1}.${program.slug}.demo.example`,
    program: program.slug,
    source: program.source,
    observations: i % 3 === 0 ? { crtsh: finished, certspotter: finished }
      : i % 3 === 1 ? { crtsh: finished } : { subfinder: finished },
    first_seen_at: iso(NOW - (i + 1) * DAY),
    last_seen_at: finished,
    resolved: false,
    ip: null,
  }))
  const extra = ['commoncrawl', 'securitytrails', 'dnsdb', 'urlscan', 'chaos', 'certspotter', 'virustotal']
  if (index === 1) {
    extra.forEach((name, i) => { rows[i].observations[name] = finished })
  }
  const subfinderOnly = rows.filter((row) => row.observations.subfinder).length
  const ctOnly = rows.filter((row) => row.observations.crtsh && !row.observations.certspotter).length
  program.discovery = {
    status: ['complete', 'partial', 'failed'][index],
    finished_at: finished, roots: 2, hosts: count, failures: [0, 1, 4][index], limited: index === 1 ? 1 : 0,
    providers: {
      subfinder: { hosts: count - ctOnly, exclusive_hosts: subfinderOnly, succeeded: index === 2 ? 0 : 2, failures: index === 2 ? 2 : 0 },
      crtsh: { hosts: count - subfinderOnly, exclusive_hosts: ctOnly, succeeded: 2 - index, failures: index },
      ...(index === 1 ? Object.fromEntries(extra.map(name => [name, {
        hosts: 1, exclusive_hosts: 0, succeeded: 2, failures: 0, limited: Number(name === 'commoncrawl'),
      }])) : {}),
    },
  }
  return rows
})

const changes = Array.from({ length: 90 }, (_, j) => {
  const program = programs[(j * 5) % programs.length]
  const type = CHANGE_TYPES[j % CHANGE_TYPES.length]
  const pool = type.startsWith('out_scope') ? program.out_of_scope : program.scopes
  return {
    id: hexId(1000 + j),
    source: program.source,
    program: { slug: program.slug, name: program.name },
    type,
    scope: type.startsWith('out_scope') ? 'out' : 'in',
    target: type.startsWith('program_') ? null : pool[j % pool.length],
    asset_type: type.startsWith('program_') ? null : 'url',
    detected_at: iso(NOW - Math.round(j * 2.2 * HOUR)),
    notified: j % 4 !== 0,
  }
})

const syncRuns = SOURCES.map((source, i) => ({
  id: hexId(2000 + i),
  source,
  status: 'success',
  started_at: iso(NOW - 25 * 60_000 - i * 60_000),
  finished_at: iso(NOW - 25 * 60_000 - i * 60_000 + 45_000),
  duration_ms: 45_000 + i * 1200,
  stats: { inserted: i, updated: 8 + i * 3, changes: changes.filter((c) => c.source === source && NOW - Date.parse(c.detected_at) < DAY).length },
  error: null,
}))


/* ── Module 06 demo dataset (deterministic) ─────────────────────────── */
const PI_FACTORS = [
  ['new_asset_scope', 'New scope assets', 15],
  ['attack_surface', 'Attack surface', 15],
  ['technology_intelligence', 'Technology intelligence', 15],
  ['historical_change', 'Historical change', 15],
  ['coverage_gap', 'Coverage gap', 15],
  ['reward_attractiveness', 'Reward attractiveness', 10],
  ['policy_compatibility', 'Policy compatibility', 5],
  ['freshness_confidence', 'Freshness & confidence', 10],
]
const demoPrograms = programs

const piScores = new Map()
const piRecommendations = []
const piBreakdown = (seed) => PI_FACTORS.map(([factor, label, weight], i) => {
  const raw = Math.min(1, Math.max(0, ((seed + i * 37) % 100) / 100 * 0.9 + 0.05))
  return { factor, weight, raw: Number(raw.toFixed(2)), points: Number((raw * weight).toFixed(1)),
    confidence: Number((0.55 + raw * 0.4).toFixed(2)), missing: raw < 0.15, stale: false,
    detail: '', increased: [], decreased: [] }
})
const piTotal = (bd) => Number(bd.reduce((sum, f) => sum + f.points, 0).toFixed(1))
const piBand = (total) => total >= 75 ? 'CRITICAL_RESEARCH_PRIORITY'
  : total >= 60 ? 'HIGH_RESEARCH_PRIORITY'
  : total >= 40 ? 'MEDIUM_RESEARCH_PRIORITY'
  : total >= 20 ? 'LOW_RESEARCH_PRIORITY' : 'INSUFFICIENT_INTELLIGENCE'

demoPrograms.forEach((program, i) => {
  const breakdown = piBreakdown(i * 17 + 5)
  const total = piTotal(breakdown)
  const authorized = i % 7 !== 6
  const doc = {
    program_id: program.id,
    total: authorized ? total : 0,
    category: authorized ? piBand(total) : 'INSUFFICIENT_INTELLIGENCE',
    confidence: authorized ? Number((0.6 + (i % 5) * 0.08).toFixed(2)) : 0,
    gate: authorized
      ? { status: 'ELIGIBLE', reason: 'stored scope authorization (module02)' }
      : { status: 'INELIGIBLE', reason: 'asset scope authorization is UNKNOWN — research priority cannot be assigned to unauthorized scope' },
    breakdown,
    missing_info: breakdown.filter((f) => f.missing).map((f) => f.factor),
    increased: [], decreased: [],
    weights: Object.fromEntries(PI_FACTORS.map(([f, , w]) => [f, w])),
    computed_at: iso(NOW - i * 6 * HOUR),
  }
  piScores.set(program.id, doc)
})

const REC_DEMO_TITLES = [
  ['NEW_SCOPE', 'New in-scope asset added: *.demo.example.com'],
  ['TECHNOLOGY_CHANGE', 'Technology change detected: edge CDN signature drift'],
  ['COVERAGE_GAP', 'In-scope assets with no stored observations'],
  ['API_RESEARCH_OPPORTUNITY', 'API endpoint family exposed in in-scope URL'],
  ['NEW_APPLICATION_SURFACE', 'New application surface observed (auth portal)'],
  ['PROGRAM_POLICY_CHANGE', 'Program policy updated: reward range changed'],
]
for (let i = 0; i < 24; i += 1) {
  const program = demoPrograms[i % demoPrograms.length]
  const [category, title] = REC_DEMO_TITLES[i % REC_DEMO_TITLES.length]
  const score = piScores.get(program.id)
  piRecommendations.push({
    id: hexId(5000 + i),
    program_id: program.id,
    asset_id: null,
    category,
    title,
    explanation: 'Deterministic demo recommendation generated from the demo dataset. A real deployment surfaces this from stored scope, technology and coverage analysis.',
    recommended_next_action: 'Review the evidence chain; confirm scope authorization; decide accept or dismiss.',
    evidence: [
      { source: 'demo-provider-dataset', detail: 'synced program dataset diff' },
      { source: 'demo-coverage-analysis', detail: '1 in-scope asset without stored observations' },
    ],
    authorization: i % 5 === 4 ? 'UNKNOWN' : 'IN_SCOPE',
    priority_score: Number((score?.total ?? 40) - (i % 3) * 6).toFixed(1),
    confidence: Number((0.5 + (i % 4) * 0.12).toFixed(2)),
    gate: { status: 'ELIGIBLE', reason: 'demo' },
    status: ['OPEN', 'OPEN', 'OPEN', 'ACCEPTED', 'DISMISSED'][i % 5],
    seen_count: (i % 3) + 1,
    created_at: iso(NOW - (i + 1) * 9 * HOUR),
    updated_at: iso(NOW - i * 5 * HOUR),
    expires_at: iso(NOW + 14 * DAY),
    last_seen: iso(NOW - i * 3 * HOUR),
    reviewed_by: i % 5 === 3 ? 'demo-admin' : null,
    reviewed_at: i % 5 === 3 ? iso(NOW - 2 * HOUR) : null,
    lifecycle: [],
  })
}

const piPlans = Array.from({ length: 6 }, (_, i) => {
  const program = demoPrograms[(i * 3) % demoPrograms.length]
  const score = piScores.get(program.id)
  const status = ['DRAFT', 'READY', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'ARCHIVED'][i]
  return {
    id: hexId(6000 + i),
    program_id: program.id,
    title: ['Triage new scope', 'Coverage sprint', 'API surface review'][i % 3] + ` — ${program.slug}`,
    objective: 'Verify the highest-signal lead from stored program intelligence against authorized scope only.',
    asset_ids: [],
    recommendation_ids: [piRecommendations[i % piRecommendations.length].id],
    evidence: [{ source: 'demo-provider-dataset', detail: 'linked from demo recommendation' }],
    technologies: ['nginx'],
    suggested_workflows: [],
    manual_review_areas: ['Confirm authorization before testing'],
    priority_score: score?.total ?? 40,
    confidence: score?.confidence ?? 0.6,
    permissions: { program_level: true, asset_count: 0, by_scope_status: { IN_SCOPE: 0, OUT_OF_SCOPE: 0, UNKNOWN: 0, OTHER: 0 }, all_assets_authorized: true, authorization_source: 'module02-scope-intelligence', note: 'program-level plan; authorization re-checked at READY' },
    status,
    owner: i % 2 === 0 ? 'demo-admin' : 'collector',
    created_at: iso(NOW - (i + 2) * 2 * DAY),
    updated_at: iso(NOW - i * 12 * HOUR),
    completed_at: status === 'COMPLETED' ? iso(NOW - 6 * HOUR) : null,
    history: [{ from: null, to: status, actor: 'demo-admin', at: iso(NOW - i * 12 * HOUR), note: 'demo' }],
  }
})

const piAdvisories = Array.from({ length: 14 }, (_, i) => ({
  id: hexId(7000 + i),
  cve_id: `CVE-2026-${String(41000 + i * 137).slice(-5)}`,
  source: i % 3 === 0 ? 'cisa-kev' : 'nvd',
  source_url: `https://nvd.nist.gov/vuln/detail/CVE-2026-${String(41000 + i * 137).slice(-5)}`,
  vendor_project: ['nginx', 'jenkins', 'gitlab', 'grafana'][i % 4],
  product: ['nginx', 'jenkins', 'gitlab', 'grafana'][i % 4],
  vulnerability_name: 'Demo advisory record (public feed fact)',
  summary: 'Deterministic demo advisory. A real deployment stores this from CISA KEV / NVD with full provenance; applicability must be established from version evidence.',
  severity: ['CRITICAL', 'HIGH', 'MEDIUM'][i % 3],
  kev_listed: i % 3 === 0,
  date_added: i % 3 === 0 ? iso(NOW - (i + 1) * 30 * DAY) : null,
  required_action: i % 3 === 0 ? 'Apply vendor remediation per vendor instructions.' : null,
  known_ransomware_use: i % 5 === 0 ? 'Known' : 'Unknown',
  affected: [{ introduced: '0', fixed: null, product: ['nginx', 'jenkins', 'gitlab', 'grafana'][i % 4] }],
  published_at: iso(NOW - (i + 3) * 14 * DAY),
  retrieved_at: iso(NOW - i * 8 * HOUR),
  created_at: iso(NOW - i * 8 * HOUR),
}))

const piComparisons = []
let piComparisonSequence = 0
const piSettings = {
  settings_id: 'default',
  weights: Object.fromEntries(PI_FACTORS.map(([f, , w]) => [f, w])),
  previous_weights: null,
  updated_at: null,
  updated_by: null,
}

const piProfile = (program) => ({
  program_id: program.id,
  source: program.source,
  slug: program.slug,
  program_name: program.name,
  organization: program.name,
  program_url: program.url,
  status: program.active ? 'open' : 'closed',
  active: program.active,
  visibility: 'public',
  min_bounty: program.meta?.min_bounty ?? null,
  max_bounty: program.meta?.max_payout ?? null,
  currency: program.meta?.currency ?? 'USD',
  offers_bounties: program.meta?.offers_bounties ?? false,
  managed: program.meta?.managed ?? false,
  reward: { offers_bounties: program.meta?.offers_bounties ?? false, max_advertised_bounty: program.meta?.max_payout ?? null, currency: program.meta?.currency ?? 'USD' },
  policy: { offers_bounties: program.meta?.offers_bounties ?? false, safe_harbor: true, managed: program.meta?.managed ?? false, allows_disclosure: program.meta?.allows_disclosure ?? true },
  asset_type_counts: { url: 4, wildcard: 2 },
  scope_summary: { scopes: program.scopes.length, out_scopes: program.out_of_scope.length, asset_types: ['url', 'wildcard'] },
  conflicts: program.conflicts,
  data_quality: 'demo',
  first_seen_at: program.first_seen_at,
  last_synced_at: program.last_synced_at,
  updated_at: iso(NOW - 3 * HOUR),
  analysis: {
    coverage: { total_in_scope_entries: program.scopes.length, covered_entries: Math.floor(program.scopes.length / 2), coverage_pct: 0.5, gap_count: Math.ceil(program.scopes.length / 2), scan_state: 'NOT_YET_SCANNED' },
    scope_analysis: { total_in_scope_entries: program.scopes.length, new_entries_30d: 3, asset_types: ['url', 'wildcard'] },
    technology_analysis: { unique_technologies: 6, findings: [] },
    asset_analysis: { observed_assets: Math.floor(program.scopes.length / 2) },
    activity: { changes_30d: 5 },
  },
  analysis_computed_at: iso(NOW - 3 * HOUR),
})

function piOverview() {
  const byCategory = {}
  piRecommendations.filter((r) => r.status === 'OPEN').forEach((r) => {
    byCategory[r.category] = (byCategory[r.category] || 0) + 1
  })
  const top = [...piScores.values()]
    .map((score) => {
      const program = demoPrograms.find((p) => p.id === score.program_id)
      return { program_id: score.program_id, program_name: program?.name ?? score.program_id,
        source: program?.source, slug: program?.slug,
        total: score.total, category: score.category, confidence: score.confidence,
        computed_at: score.computed_at }
    })
    .sort((a, b) => b.total - a.total)
    .slice(0, 5)
  return {
    profiles: demoPrograms.length,
    recommendation_summary: {
      open: piRecommendations.filter((r) => r.status === 'OPEN').length,
      accepted: piRecommendations.filter((r) => r.status === 'ACCEPTED').length,
      by_category: byCategory,
    },
    active_plans: piPlans.filter((p) => ['DRAFT', 'READY', 'IN_PROGRESS', 'PAUSED'].includes(p.status)).length,
    completed_plans: piPlans.filter((p) => p.status === 'COMPLETED').length,
    advisories_tracked: piAdvisories.length,
    kev_advisories: piAdvisories.filter((a) => a.kev_listed).length,
    top_priority_programs: top,
  }
}

function findDemoProgram(id) {
  return demoPrograms.find((p) => p.id === id || p.slug === id) || null
}

/* ── helpers ─────────────────────────────────────────────────────── */
function paginate(items, url, defaultPerPage = 15) {
  const perPage = Math.min(Math.max(parseInt(url.searchParams.get('per_page') || defaultPerPage, 10) || defaultPerPage, 1), 100)
  const lastPage = Math.max(1, Math.ceil(items.length / perPage))
  const page = Math.min(Math.max(parseInt(url.searchParams.get('page') || '1', 10) || 1, 1), lastPage)
  const slice = items.slice((page - 1) * perPage, page * perPage)
  const pageUrl = (p) => `${url.pathname}?page=${p}&per_page=${perPage}`

  return {
    data: slice,
    links: {
      first: pageUrl(1),
      last: pageUrl(lastPage),
      prev: page > 1 ? pageUrl(page - 1) : null,
      next: page < lastPage ? pageUrl(page + 1) : null,
    },
    meta: {
      current_page: page,
      from: items.length ? (page - 1) * perPage + 1 : null,
      last_page: lastPage,
      path: url.pathname,
      per_page: perPage,
      to: items.length ? (page - 1) * perPage + slice.length : null,
      total: items.length,
    },
  }
}

function sourceBreakdown() {
  return SOURCES.map((source, i) => {
    const own = programs.filter((p) => p.source === source)
    return {
      source,
      programs: own.length,
      active_programs: own.filter((p) => p.active).length,
      changes_24h: changes.filter((c) => c.source === source && NOW - Date.parse(c.detected_at) < DAY).length,
      last_run: syncRuns[i],
    }
  })
}

function stats() {
  return {
    programs: programs.length,
    active_programs: programs.filter((p) => p.active).length,
    scopes: programs.filter((p) => p.active).reduce((sum, p) => sum + p.scopes.length, 0),
    changes: changes.length,
    changes_24h: changes.filter((c) => NOW - Date.parse(c.detected_at) < DAY).length,
    changes_7d: changes.filter((c) => NOW - Date.parse(c.detected_at) < 7 * DAY).length,
    conflicts: programs.filter((p) => p.conflicts.length).length,
    last_run: syncRuns[0],
    sources: sourceBreakdown(),
    schedule_interval: 1800,
    notifications: { telegram: false, discord: false },
    generated_at: iso(Date.now()),
  }
}

function listPrograms(url) {
  let items = [...programs]
  const q = (url.searchParams.get('q') || '').trim().toLowerCase()
  const source = url.searchParams.get('source')
  const active = url.searchParams.get('active')
  const sort = url.searchParams.get('sort') || 'name'
  const direction = url.searchParams.get('direction') === 'desc' ? -1 : 1

  if (q) items = items.filter((p) => `${p.name} ${p.slug} ${p.url}`.toLowerCase().includes(q))
  if (source) items = items.filter((p) => p.source === source)
  if (active === '1' || active === '0') items = items.filter((p) => p.active === (active === '1'))

  const key = sort === 'updated' ? 'last_synced_at' : sort === 'source' ? 'source' : 'name'
  items.sort((a, b) => direction * String(a[key]).localeCompare(String(b[key])))
  return paginate(items, url, 15)
}

function listSubdomains(url) {
  const source = url.searchParams.get('source')
  const program = url.searchParams.get('program')
  const provider = url.searchParams.get('provider')
  const q = (url.searchParams.get('q') || '').trim().toLowerCase()
  const rows = subdomains.filter((row) => (!source || row.source === source)
    && (!program || row.program === program) && (!provider || Object.hasOwn(row.observations, provider))
    && (!q || row.host.includes(q)))
  rows.sort((a, b) => b.last_seen_at.localeCompare(a.last_seen_at) || a.host.localeCompare(b.host))
  return paginate(rows, url, 25)
}

function listChanges(url) {
  let items = [...changes]
  const source = url.searchParams.get('source')
  const type = url.searchParams.get('type')
  const program = url.searchParams.get('program')
  const q = (url.searchParams.get('q') || '').trim().toLowerCase()

  if (source) items = items.filter((c) => c.source === source)
  if (type) items = items.filter((c) => c.type === type)
  if (program) items = items.filter((c) => c.program.slug === program)
  if (q) items = items.filter((c) => `${c.target || ''} ${c.program.name}`.toLowerCase().includes(q))
  return paginate(items, url, 25)
}

/* ── server ──────────────────────────────────────────────────────── */
const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`)
  const path = url.pathname.replace(/\/+$/, '')

  const send = (status, body) => {
    const json = JSON.stringify(body)
    res.writeHead(status, {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
      'X-Watch-Tower-Demo': 'true',
    })
    res.end(json)
  }

  const readJsonBody = () => new Promise((resolve) => {
    let raw = ''
    req.on('data', (chunk) => { raw += chunk })
    req.on('end', () => {
      try { resolve(raw ? JSON.parse(raw) : {}) } catch { resolve({}) }
    })
    req.on('error', () => resolve({}))
  })

  // Small delay so loading states are visible, like a real network.
  setTimeout(async () => {
    const isGet = req.method === 'GET'

    /* ── Module 06 demo routes (deterministic; actions mutate memory only) ── */
    if (path === `${API}/program-intelligence/overview` && isGet) {
      return send(200, { data: piOverview() })
    }
    if (path === `${API}/program-intelligence/programs` && isGet) {
      let rows = demoPrograms.map((p) => piProfile(p))
      const source = url.searchParams.get('source')
      const q = (url.searchParams.get('q') || '').trim().toLowerCase()
      const active = url.searchParams.get('active')
      if (source) rows = rows.filter((r) => r.source === source)
      if (active === 'true' || active === 'false') rows = rows.filter((r) => String(r.active) === active)
      if (q) rows = rows.filter((r) => `${r.program_name} ${r.slug}`.toLowerCase().includes(q))
      rows.sort((a, b) => String(a.program_name).localeCompare(String(b.program_name)))
      const paged = paginate(rows, url, 15)
      return send(200, paged)
    }
    const piMatch = path.match(new RegExp(`^${API}/program-intelligence/programs/([^/]+)(/(priority|coverage|sync))?$`))
    if (piMatch) {
      const id = decodeURIComponent(piMatch[1])
      const suffix = piMatch[3]
      const program = findDemoProgram(id)
      if (!program) return send(404, { message: 'Program not found.' })
      if (!suffix && isGet) {
        return send(200, { data: { profile: piProfile(program), analysis: piProfile(program).analysis, analysis_computed_at: piProfile(program).analysis_computed_at } })
      }
      if (suffix === 'coverage' && isGet) {
        const profile = piProfile(program)
        return send(200, { data: { program_id: program.id, available: true, coverage: profile.analysis.coverage, computed_at: profile.analysis_computed_at } })
      }
      if (suffix === 'priority' && isGet) {
        const score = piScores.get(program.id)
        return send(200, { data: score ?? null, message: score ? undefined : 'No priority score yet.' })
      }
      if (suffix === 'sync' && req.method === 'POST') {
        return send(202, { data: { status: 'QUEUED' }, message: 'Sync queued; the collector computes profiles on its next pass. (demo)' })
      }
      return send(405, { message: 'Unsupported demo route.' })
    }
    if (path === `${API}/program-intelligence/priorities` && isGet) {
      const items = [...piScores.values()].sort((a, b) => b.total - a.total).map((s) => ({
        ...s, id: hexId(Math.abs(hashCode(s.program_id)) % 100000 + 8000),
      }))
      return send(200, { data: items, meta: { current_page: 1, per_page: items.length, total: items.length, disclaimer: 'Research priority is a relative ranking from public evidence.' } })
    }
    if (path === `${API}/program-intelligence/asset-priorities` && isGet) {
      return send(200, { data: [], meta: { current_page: 1, per_page: 25, total: 0, last_page: 1, disclaimer: 'Asset research priority is relative research ordering.' } })
    }
    if (path === `${API}/recommendations` && isGet) {
      let rows = [...piRecommendations]
      const status = url.searchParams.get('status')
      const category = url.searchParams.get('category')
      const programId = url.searchParams.get('program_id')
      const minPriority = parseFloat(url.searchParams.get('min_priority') || '0')
      if (status) rows = rows.filter((r) => r.status === status)
      if (category) rows = rows.filter((r) => r.category === category)
      if (programId) rows = rows.filter((r) => r.program_id === programId)
      if (minPriority) rows = rows.filter((r) => Number(r.priority_score) >= minPriority)
      rows.sort((a, b) => Number(b.priority_score) - Number(a.priority_score))
      return send(200, paginate(rows, url, 25))
    }
    const recMatch = path.match(new RegExp(`^${API}/recommendations/([^/]+)(/(accept|dismiss|reassess|convert-to-plan))?$`))
    if (recMatch) {
      const id = decodeURIComponent(recMatch[1])
      const action = recMatch[3]
      const rec = piRecommendations.find((r) => r.id === id)
      if (!rec) return send(404, { message: 'Recommendation not found.' })
      if (!action && isGet) return send(200, { data: rec })
      if (action === 'accept' && req.method === 'POST') { rec.status = 'ACCEPTED'; rec.reviewed_by = 'demo'; return send(200, { data: rec }) }
      if (action === 'dismiss' && req.method === 'POST') { rec.status = 'DISMISSED'; rec.reviewed_by = 'demo'; return send(200, { data: rec }) }
      if (action === 'reassess' && req.method === 'POST') { rec.status = 'OPEN'; rec.reviewed_by = null; return send(200, { data: rec }) }
      if (action === 'convert-to-plan' && req.method === 'POST') {
        rec.status = 'CONVERTED_TO_PLAN'
        const plan = { ...piPlans[0], id: hexId(8600 + piPlans.length), recommendation_ids: [rec.id], program_id: rec.program_id, title: `Plan: ${rec.title.slice(0, 80)}`, status: 'DRAFT' }
        piPlans.push(plan)
        return send(201, { data: { plan_id: plan.id, recommendation: rec } })
      }
      return send(405, { message: 'Unsupported demo action.' })
    }
    if (path === `${API}/research-plans` && isGet) {
      let rows = [...piPlans]
      const status = url.searchParams.get('status')
      const programId = url.searchParams.get('program_id')
      if (status) rows = rows.filter((p) => p.status === status)
      if (programId) rows = rows.filter((p) => p.program_id === programId)
      return send(200, paginate(rows, url, 25))
    }
    if (path === `${API}/research-plans` && req.method === 'POST') {
      const body = await readJsonBody()
      const plan = {
        id: hexId(8700 + piPlans.length), program_id: body.program_id ?? null,
        title: body.title || 'Research plan (demo)', objective: body.objective || '',
        asset_ids: body.asset_ids ?? [], recommendation_ids: [], evidence: body.evidence ?? [],
        technologies: body.technologies ?? [], suggested_workflows: [], manual_review_areas: [],
        priority_score: body.priority_score ?? 50, confidence: 0.5,
        permissions: { program_level: true, asset_count: 0, by_scope_status: {}, all_assets_authorized: true, authorization_source: 'module02-scope-intelligence', note: 'demo' },
        status: 'DRAFT', owner: 'demo', created_at: iso(Date.now()), updated_at: iso(Date.now()),
        completed_at: null, history: [{ from: null, to: 'DRAFT', actor: 'demo', at: iso(Date.now()), note: 'demo' }],
      }
      piPlans.push(plan)
      return send(201, { data: plan })
    }
    const planStatusMatch = path.match(new RegExp(`^${API}/research-plans/([^/]+)/status$`))
    if (planStatusMatch && req.method === 'PATCH') {
      const id = decodeURIComponent(planStatusMatch[1])
      const body = await readJsonBody()
      const plan = piPlans.find((p) => p.id === id)
      if (!plan) return send(404, { message: 'Plan not found.' })
      plan.status = String(body.status || plan.status).toUpperCase()
      plan.updated_at = iso(Date.now())
      return send(200, { data: plan })
    }
    if (path === `${API}/advisories` && isGet) {
      let rows = [...piAdvisories]
      const source = url.searchParams.get('source')
      const q = (url.searchParams.get('q') || '').trim().toLowerCase()
      const product = (url.searchParams.get('product') || '').trim().toLowerCase()
      if (source) rows = rows.filter((a) => a.source === source)
      if (product) rows = rows.filter((a) => a.product === product)
      if (q) rows = rows.filter((a) => a.cve_id.toLowerCase().includes(q))
      if (url.searchParams.get('kev_only') === 'true') rows = rows.filter((a) => a.kev_listed)
      return send(200, paginate(rows, url, 25))
    }
    if (path === `${API}/comparisons` && isGet) {
      return send(200, { data: piComparisons })
    }
    if ((path === `${API}/comparisons` || path === `${API}/comparisons/store`) && req.method === 'POST') {
      const body = await readJsonBody()
      const ids = Array.isArray(body.program_ids) ? body.program_ids.slice(0, 6) : []
      const picked = ids.map(findDemoProgram).filter(Boolean)
      const rows = picked.map((program) => {
        const score = piScores.get(program.id)
        const profile = piProfile(program)
        return {
          program_id: program.id, program_name: program.name, source: program.source, slug: program.slug,
          active: program.active, offers_bounties: profile.offers_bounties,
          max_bounty: profile.max_bounty, currency: profile.currency,
          scope_entry_count: program.scopes.length, technology_count: 6,
          total_in_scope_assets: program.scopes.length, covered: Math.floor(program.scopes.length / 2),
          coverage_pct: 0.5, open_recommendations: piRecommendations.filter((r) => r.program_id === program.id && r.status === 'OPEN').length,
          priority_total: score?.total ?? null, priority_category: score?.category ?? null,
          confidence: score?.confidence ?? null, data_quality: 'demo',
        }
      })
      const persist = path.endsWith('/store')
      const comparison = {
        rows,
        generated_at: iso(Date.now()),
        disclaimer: 'Comparison rows contain stored facts and evidence only. No win/loss prediction, payout probability, or expected value is asserted.',
      }
      if (persist) {
        comparison.id = hexId(8800 + piComparisonSequence++)
        comparison.created_at = iso(Date.now())
        piComparisons.unshift(comparison)
        return send(201, { data: comparison })
      }
      return send(200, { data: comparison })
    }
    if (path.startsWith(`${API}/comparisons/`) && req.method === 'DELETE') {
      const id = decodeURIComponent(path.slice(`${API}/comparisons/`.length))
      const index = piComparisons.findIndex((item) => item.id === id)
      if (index < 0) return send(404, { message: 'Comparison not found.' })
      piComparisons.splice(index, 1)
      return send(200, { data: { deleted: true } })
    }
    if (path === `${API}/priority-settings` && isGet) {
      return send(200, { data: piSettings })
    }
    if (path === `${API}/priority-settings` && req.method === 'PATCH') {
      const body = await readJsonBody()
      const weights = body.weights && typeof body.weights === 'object' ? body.weights : {}
      piSettings.previous_weights = { ...piSettings.weights }
      piSettings.weights = { ...piSettings.weights, ...weights }
      piSettings.updated_at = iso(Date.now())
      piSettings.updated_by = 'demo-admin'
      return send(200, { data: piSettings })
    }

    if (!isGet) return send(405, { message: 'The demo API is read-only beyond the demo actions.' })

    if (path === '/api/health') {
      return send(200, { ok: true, service: 'watch-tower-api (demo data)', version: '2.1.0-demo', mongo: true })
    }
    if (path === `${API}/stats`) return send(200, { data: stats() })
    if (path === `${API}/sources`) return send(200, { data: sourceBreakdown() })
    if (path === `${API}/changes/count`) {
      return send(200, {
        data: {
          total: changes.length,
          last_24h: changes.filter((c) => NOW - Date.parse(c.detected_at) < DAY).length,
          last_7d: changes.filter((c) => NOW - Date.parse(c.detected_at) < 7 * DAY).length,
          unnotified: changes.filter((c) => !c.notified).length,
        },
      })
    }
    if (path === `${API}/changes`) return send(200, listChanges(url))
    if (path === `${API}/programs`) return send(200, listPrograms(url))
    if (path === `${API}/subdomains`) return send(200, listSubdomains(url))
    if (path.startsWith(`${API}/subdomains/`)) {
      const asset = subdomains.find((row) => row.id === path.split('/').at(-1))
      return asset ? send(200, { data: asset }) : send(404, { message: 'Subdomain not found.' })
    }

    const match = path.match(new RegExp(`^${API}/programs/([^/]+)$`))
    if (match) {
      const id = decodeURIComponent(match[1])
      const program = programs.find((p) => p.id === id || p.slug === id)
      return program ? send(200, { data: program }) : send(404, { message: 'Program not found.' })
    }

    return send(404, { message: `No demo route for ${path}` })
  }, 120)
})

server.listen(PORT, HOST, () => {
  console.log(`[watch-tower] DEV-ONLY demo API listening on http://${HOST}:${PORT}`)
  console.log(`[watch-tower] ${programs.length} fake programs, ${changes.length} fake changes — deterministic demo data`)
  console.log('[watch-tower] The real backend is the Laravel core; this script is only for frontend development.')
})
