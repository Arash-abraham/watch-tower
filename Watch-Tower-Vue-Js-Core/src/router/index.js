import { createRouter, createWebHistory } from 'vue-router'
import { evaluateRoute } from '../services/authGuard'
import HomePage from '../components/Content/HomePage.vue'
import TargetsPage from '../components/Content/TargetsPage.vue'
import AppsPage from '../components/Content/AppsPage.vue'
import DashboardPage from '../components/Content/DashboardPage.vue'
import MonitorsPage from '../components/Content/MonitorsPage.vue'
import AlertsPage from '../components/Content/AlertsPage.vue'
import setting from '../components/Content/setting.vue'

const routes = [
  { 
    path: '/',
    name: 'home',
    component: HomePage
  },
  {
    path: '/dashboard',
    name: 'dashboard',
    component: DashboardPage
  },
  {
    path: '/apps',
    name: 'apps',
    component: AppsPage
  },
  {
    path: '/targets',
    name: 'targets',
    component: TargetsPage
  },
  {
    // Full dossier for a single program: complete in-scope and
    // out-of-scope lists with client-side pagination (no truncation).
    path: '/programs/:id',
    name: 'program-detail',
    component: () => import('../components/Content/ProgramDetailPage.vue'),
    props: true
  },
  {
    path: '/monitors',
    name: 'monitors',
    component: MonitorsPage
  },
  {
    // Advanced Asset Intelligence: unified inventory overview.
    path: '/assets',
    name: 'assets-overview',
    component: () => import('../components/Content/AssetsOverviewPage.vue')
  },
  {
    path: '/assets/inventory',
    name: 'asset-inventory',
    component: () => import('../components/Content/AssetInventoryPage.vue')
  },
  {
    path: '/assets/graph',
    name: 'asset-graph',
    component: () => import('../components/Content/AssetGraphPage.vue')
  },
  {
    path: '/assets/dns',
    name: 'asset-dns',
    component: () => import('../components/Content/DnsIntelligencePage.vue')
  },
  {
    path: '/assets/certificates',
    name: 'asset-certificates',
    component: () => import('../components/Content/CertificatesPage.vue')
  },
  {
    path: '/assets/technologies',
    name: 'asset-technologies',
    component: () => import('../components/Content/TechnologiesPage.vue')
  },
  {
    path: '/assets/jobs',
    name: 'asset-discovery-jobs',
    component: () => import('../components/Content/DiscoveryJobsPage.vue')
  },
  {
    path: '/assets/:id',
    name: 'asset-detail',
    component: () => import('../components/Content/AssetDetailPage.vue'),
    props: true
  },
  {
    // Scope & Change Intelligence: dashboard with change statistics.
    path: '/scope',
    name: 'scope-overview',
    component: () => import('../components/Content/ScopeOverviewPage.vue')
  },
  {
    path: '/scope/timeline',
    name: 'scope-timeline',
    component: () => import('../components/Content/ScopeTimelinePage.vue')
  },
  {
    path: '/scope/diff',
    name: 'scope-diff',
    component: () => import('../components/Content/ScopeDiffPage.vue')
  },
  {
    path: '/scope/rules',
    name: 'scope-rules',
    component: () => import('../components/Content/ScopeRulesExplorerPage.vue')
  },
  {
    path: '/scope/conflicts',
    name: 'scope-conflicts',
    component: () => import('../components/Content/ScopeConflictsPage.vue')
  },
  {
    path: '/scope/collection',
    name: 'scope-collection-health',
    component: () => import('../components/Content/ScopeCollectionHealthPage.vue')
  },
  {
    path: '/scope/changes/:id',
    name: 'scope-change-detail',
    component: () => import('../components/Content/ScopeChangeDetailPage.vue'),
    props: true
  },
  {
    path: '/programs/:id/scope',
    name: 'program-scope',
    component: () => import('../components/Content/ProgramScopePage.vue'),
    props: true
  },
  {
    // Technology Intelligence: fingerprinting dashboard.
    path: '/technology',
    name: 'technology-overview',
    component: () => import('../components/Content/TechnologyOverviewPage.vue')
  },
  {
    path: '/technology/inventory',
    name: 'technology-inventory',
    component: () => import('../components/Content/TechnologyInventoryPage.vue')
  },
  {
    path: '/technology/changes',
    name: 'technology-changes',
    component: () => import('../components/Content/TechnologyChangesPage.vue')
  },
  {
    path: '/technology/exposure',
    name: 'technology-exposure',
    component: () => import('../components/Content/TechnologyExposurePage.vue')
  },
  {
    path: '/technology/jobs',
    name: 'technology-fingerprint-jobs',
    component: () => import('../components/Content/FingerprintJobsPage.vue')
  },
  {
    path: '/technology/catalog/:id',
    name: 'technology-detail',
    component: () => import('../components/Content/TechnologyDetailPage.vue')
  },
  {
    // Smart Intelligence: cross-module change detection and prioritization.
    path: '/intel',
    name: 'intelligence-overview',
    component: () => import('../components/Content/IntelligenceOverviewPage.vue')
  },
  {
    path: '/intel/feed',
    name: 'intelligence-feed',
    component: () => import('../components/Content/IntelligenceFeedPage.vue')
  },
  {
    path: '/intel/incidents',
    name: 'intelligence-incidents',
    component: () => import('../components/Content/IntelligenceIncidentsPage.vue')
  },
  {
    path: '/intel/incidents/:id',
    name: 'intelligence-incident-detail',
    component: () => import('../components/Content/IntelligenceIncidentDetailPage.vue')
  },
  {
    path: '/intel/settings',
    name: 'intelligence-settings',
    component: () => import('../components/Content/IntelligenceSettingsPage.vue')
  },
  {
    // Smart Reconnaissance (Module 05): authorized, scope-gated automation.
    path: '/recon',
    name: 'recon-overview',
    component: () => import('../components/Content/ReconOverviewPage.vue')
  },
  {
    path: '/recon/workflows',
    name: 'recon-workflows',
    component: () => import('../components/Content/ReconWorkflowsPage.vue')
  },
  {
    path: '/recon/runs',
    name: 'recon-runs',
    component: () => import('../components/Content/ReconWorkflowRunsPage.vue')
  },
  {
    path: '/recon/runs/:id',
    name: 'recon-run-detail',
    component: () => import('../components/Content/ReconWorkflowRunDetailPage.vue'),
    props: true
  },
  {
    path: '/recon/schedules',
    name: 'recon-schedules',
    component: () => import('../components/Content/ReconSchedulesPage.vue')
  },
  {
    path: '/recon/settings',
    name: 'recon-settings',
    component: () => import('../components/Content/ReconSettingsPage.vue')
  },
  {
    // Program Intelligence & Bounty Strategy (Module 06).
    path: '/strategy',
    name: 'strategy-overview',
    component: () => import('../components/Content/StrategyOverviewPage.vue')
  },
  {
    path: '/strategy/programs/:id',
    name: 'program-analysis',
    component: () => import('../components/Content/ProgramAnalysisPage.vue'),
    props: true
  },
  {
    path: '/strategy/recommendations',
    name: 'recommendations',
    component: () => import('../components/Content/RecommendationsPage.vue')
  },
  {
    path: '/strategy/recommendations/:id',
    name: 'recommendation-detail',
    component: () => import('../components/Content/RecommendationDetailPage.vue'),
    props: true
  },
  {
    path: '/strategy/plans',
    name: 'research-plans',
    component: () => import('../components/Content/ResearchPlansPage.vue')
  },
  {
    path: '/strategy/advisories',
    name: 'advisories',
    component: () => import('../components/Content/AdvisoriesPage.vue')
  },
  {
    path: '/strategy/compare',
    name: 'compare-programs',
    component: () => import('../components/Content/CompareProgramsPage.vue')
  },
  {
    path: '/strategy/settings',
    name: 'priority-settings',
    component: () => import('../components/Content/PrioritySettingsPage.vue')
  },
  {
    path: '/alerts',
    name: 'alerts',
    component: AlertsPage
  },
  {
    // Authentication (Module 07): bearer token login; no self-registration.
    path: '/login',
    name: 'login',
    component: () => import('../components/Content/LoginPage.vue'),
    meta: { guestOnly: true }
  },
  {
    // Findings workspace (Module 07): requires a valid session.
    path: '/findings',
    name: 'findings',
    component: () => import('../components/Content/FindingsPage.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/findings/:id',
    name: 'finding-detail',
    component: () => import('../components/Content/FindingDetailPage.vue'),
    props: true,
    meta: { requiresAuth: true }
  },
  {
    // Access grant administration — operators only (server enforces 403).
    path: '/grants',
    name: 'grants',
    component: () => import('../components/Content/AccessGrantsPage.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/setting',
    name: 'setting',
    component: setting
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/'
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.hash) return { el: to.hash, top: 96, behavior: 'smooth' }
    return { top: 0 }
  }
})

// Client-side gate only: the server re-checks every request. Other pages
// stay public because their API routes are still unauthenticated.
router.beforeEach((to) => evaluateRoute(to))

// A 401 mid-session returns the user to login (only on protected pages).
if (typeof window !== 'undefined') {
  window.addEventListener('wt:unauthorized', () => {
    const current = router.currentRoute.value
    if (current.meta.requiresAuth) {
      router.replace({ path: '/login', query: { redirect: current.fullPath } })
    }
  })
}

export default router