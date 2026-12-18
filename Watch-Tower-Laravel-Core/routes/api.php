<?php

use App\Http\Controllers\Api\AccessGrantsController;
use App\Http\Controllers\Api\AuthController;
use App\Http\Controllers\Api\AssetEventsController;
use App\Http\Controllers\Api\AssetsController;
use App\Http\Controllers\Api\CertificatesController;
use App\Http\Controllers\Api\ChangesController;
use App\Http\Controllers\Api\DiscoveryJobsController;
use App\Http\Controllers\Api\DnsRecordsController;
use App\Http\Controllers\Api\FindingEvidenceController;
use App\Http\Controllers\Api\FindingRelationshipsController;
use App\Http\Controllers\Api\FindingReportsController;
use App\Http\Controllers\Api\FindingsController;
use App\Http\Controllers\Api\HealthController;
use App\Http\Controllers\Api\ProgramAssetsController;
use App\Http\Controllers\Api\ProgramScopeController;
use App\Http\Controllers\Api\ProgramsController;
use App\Http\Controllers\Api\RelationshipsController;
use App\Http\Controllers\Api\ScopeChangesController;
use App\Http\Controllers\Api\ScopeCollectionJobsController;
use App\Http\Controllers\Api\ScopeConflictsController;
use App\Http\Controllers\Api\ScopeEvaluationController;
use App\Http\Controllers\Api\ScopeRulesController;
use App\Http\Controllers\Api\AssetTechnologyController;
use App\Http\Controllers\Api\FingerprintJobsController;
use App\Http\Controllers\Api\IntelligenceEventsController;
use App\Http\Controllers\Api\IntelligenceIncidentsController;
use App\Http\Controllers\Api\IntelligenceOverviewController;
use App\Http\Controllers\Api\IntelligencePreferencesController;
use App\Http\Controllers\Api\IntelligenceScoringController;
use App\Http\Controllers\Api\ProgramTechnologyController;
use App\Http\Controllers\Api\ReconArtifactsController;
use App\Http\Controllers\Api\ReconAuditLogsController;
use App\Http\Controllers\Api\ReconKillSwitchController;
use App\Http\Controllers\Api\ReconOverviewController;
use App\Http\Controllers\Api\ReconPoliciesController;
use App\Http\Controllers\Api\ReconToolsController;
use App\Http\Controllers\Api\WorkflowRunsController;
use App\Http\Controllers\Api\WorkflowSchedulesController;
use App\Http\Controllers\Api\WorkflowsController;
use App\Http\Controllers\Api\StatsController;
use App\Http\Controllers\Api\SubdomainsController;
use App\Http\Controllers\Api\TechnologiesController;
use App\Http\Controllers\Api\TechnologyAdvisoriesController;
use App\Http\Controllers\Api\TechnologyCatalogController;
use App\Http\Controllers\Api\TechnologyEventsController;
use App\Http\Controllers\Api\ProgramIntelligenceController;
use App\Http\Controllers\Api\RecommendationsController;
use App\Http\Controllers\Api\ResearchPlansController;
use App\Http\Controllers\Api\AdvisoriesController;
use App\Http\Controllers\Api\ComparisonsController;
use App\Http\Controllers\Api\PriorityController;
use App\Http\Controllers\Api\PrioritySettingsController;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Route;

Route::get('/health', [HealthController::class, 'index']);

Route::get('/user', function (Request $request) {
    return $request->user();
})->middleware('auth:sanctum');

// --- Authentication (Module 7) ---------------------------------------------
// Login mints a personal access token with the 'api' ability; logout and /me
// require both the token and that ability (see EnsureTokenAbility).
Route::prefix('v2.1')->group(function () {
    Route::post('auth/login', [AuthController::class, 'login'])->middleware('throttle:10,1');

    Route::middleware(['throttle:120,1', 'auth:sanctum', 'token.ability:api'])->group(function () {
        Route::post('auth/logout', [AuthController::class, 'logout']);
        Route::get('auth/me', [AuthController::class, 'me']);
    });
});

Route::prefix('v2.1')->middleware('throttle:120,1')->group(function () {
    Route::get('stats', [StatsController::class, 'index']);
    Route::get('sources', [StatsController::class, 'sources']);

    Route::get('changes/count', [ChangesController::class, 'count']);
    Route::get('changes', [ChangesController::class, 'index']);

    Route::apiResource('programs', ProgramsController::class)
        ->only(['index', 'show', 'store', 'update', 'destroy']);

    Route::apiResource('subdomains', SubdomainsController::class)
        ->only(['index', 'show']);

    // --- Asset Intelligence ------------------------------------------------
    Route::get('assets/statistics', [AssetsController::class, 'statistics']);
    Route::get('assets', [AssetsController::class, 'index']);
    Route::get('assets/{id}', [AssetsController::class, 'show']);
    Route::get('assets/{id}/history', [AssetsController::class, 'history']);
    Route::get('assets/{id}/relationships', [AssetsController::class, 'relationships']);
    Route::get('assets/{id}/observations', [AssetsController::class, 'observations']);
    Route::get('assets/{id}/technologies', [AssetsController::class, 'technologies']);
    Route::get('assets/{id}/certificates', [AssetsController::class, 'certificates']);
    Route::get('assets/{id}/dns', [AssetsController::class, 'dns']);

    Route::get('programs/{id}/assets/statistics', [ProgramAssetsController::class, 'statistics']);
    Route::get('programs/{id}/assets', [ProgramAssetsController::class, 'index']);

    Route::get('discovery/sources', [DiscoveryJobsController::class, 'sources']);
    Route::get('discovery/jobs', [DiscoveryJobsController::class, 'index']);
    Route::get('discovery/jobs/{id}', [DiscoveryJobsController::class, 'show']);
    Route::post('discovery/jobs', [DiscoveryJobsController::class, 'store']);
    Route::post('discovery/jobs/{id}/cancel', [DiscoveryJobsController::class, 'cancel']);

    Route::get('relationships/graph', [RelationshipsController::class, 'graph']);
    Route::get('relationships', [RelationshipsController::class, 'index']);

    Route::get('asset-events/statistics', [AssetEventsController::class, 'statistics']);
    Route::get('asset-events', [AssetEventsController::class, 'index']);

    Route::get('certificates', [CertificatesController::class, 'index']);
    Route::get('certificates/{id}', [CertificatesController::class, 'show']);
    Route::get('dns-records', [DnsRecordsController::class, 'index']);
    Route::get('technologies', [TechnologiesController::class, 'index']);

    // --- Scope & Change Intelligence ---------------------------------------
    Route::get('programs/{id}/scope/current', [ProgramScopeController::class, 'current']);
    Route::get('programs/{id}/scope/versions', [ProgramScopeController::class, 'versions']);
    Route::get('programs/{id}/scope/versions/{versionNumber}', [ProgramScopeController::class, 'version'])
        ->whereNumber('versionNumber');
    Route::get('programs/{id}/scope/compare', [ProgramScopeController::class, 'compare']);
    Route::get('programs/{id}/scope/rules', [ProgramScopeController::class, 'rules']);
    Route::get('programs/{id}/scope/impact', [ProgramScopeController::class, 'impact']);
    Route::post('programs/{id}/scope/refresh', [ProgramScopeController::class, 'refresh']);
    Route::get('programs/{id}/scope', [ProgramScopeController::class, 'current']);

    Route::get('scope-changes/statistics', [ScopeChangesController::class, 'statistics']);
    Route::get('scope-changes', [ScopeChangesController::class, 'index']);
    Route::get('scope-changes/{id}', [ScopeChangesController::class, 'show']);
    Route::get('scope-changes/{id}/impact', [ScopeChangesController::class, 'impact']);

    Route::post('scope/evaluate/batch', [ScopeEvaluationController::class, 'evaluateBatch']);
    Route::post('scope/evaluate', [ScopeEvaluationController::class, 'evaluate']);

    Route::get('scope-collection/jobs/statistics', [ScopeCollectionJobsController::class, 'statistics']);
    Route::get('scope-collection/jobs', [ScopeCollectionJobsController::class, 'index']);
    Route::get('scope-collection/jobs/{id}', [ScopeCollectionJobsController::class, 'show']);

    Route::get('scope-rules/statistics', [ScopeRulesController::class, 'statistics']);
    Route::get('scope-rules', [ScopeRulesController::class, 'index']);

    Route::get('scope-conflicts', [ScopeConflictsController::class, 'index']);
    Route::post('scope-conflicts/{id}/resolve', [ScopeConflictsController::class, 'resolve']);

    // --- Technology Intelligence -------------------------------------------
    Route::get('technologies/catalog', [TechnologyCatalogController::class, 'catalog']);
    Route::get('technologies/categories', [TechnologyCatalogController::class, 'categories']);
    Route::get('technologies/statistics', [TechnologyCatalogController::class, 'statistics']);
    Route::get('technologies/observations', [TechnologyCatalogController::class, 'observations']);
    Route::get('technologies/signatures', [TechnologyCatalogController::class, 'signatures']);
    Route::get('technologies/providers', [TechnologyCatalogController::class, 'providers']);
    Route::get('technologies/{id}/advisories', [TechnologyCatalogController::class, 'advisories']);
    Route::get('technologies/{id}', [TechnologyCatalogController::class, 'show']);

    Route::get('assets/{id}/technology-history', [AssetTechnologyController::class, 'history']);
    Route::get('assets/{id}/technology-events', [AssetTechnologyController::class, 'events']);
    Route::get('assets/{id}/technology-exposure', [AssetTechnologyController::class, 'exposure']);
    Route::get('assets/{id}/technology-observations', [AssetTechnologyController::class, 'technologies']);
    Route::post('assets/{id}/fingerprint', [AssetTechnologyController::class, 'fingerprint']);

    Route::get('programs/{id}/technologies', [ProgramTechnologyController::class, 'index']);
    Route::get('programs/{id}/technology-statistics', [ProgramTechnologyController::class, 'statistics']);
    Route::post('programs/{id}/fingerprint', [ProgramTechnologyController::class, 'fingerprint']);

    Route::get('fingerprinting/jobs/statistics', [FingerprintJobsController::class, 'statistics']);
    Route::get('fingerprinting/jobs', [FingerprintJobsController::class, 'index']);
    Route::get('fingerprinting/jobs/{id}', [FingerprintJobsController::class, 'show']);
    Route::post('fingerprinting/jobs/{id}/cancel', [FingerprintJobsController::class, 'cancel']);

    Route::get('technology-events/statistics', [TechnologyEventsController::class, 'statistics']);
    Route::get('technology-events', [TechnologyEventsController::class, 'index']);
    Route::get('technology-events/{id}', [TechnologyEventsController::class, 'show']);

    Route::get('technology-advisories', [TechnologyAdvisoriesController::class, 'index']);

    // --- Smart Intelligence (Module 04) ----------------------------------
    Route::get('intelligence/overview', [IntelligenceOverviewController::class, 'overview']);
    Route::get('intelligence/statistics', [IntelligenceOverviewController::class, 'statistics']);

    Route::get('intelligence/events/statistics', [IntelligenceEventsController::class, 'statistics']);
    Route::get('intelligence/events', [IntelligenceEventsController::class, 'index']);
    Route::get('intelligence/events/{id}', [IntelligenceEventsController::class, 'show']);

    Route::get('intelligence/correlations', [IntelligenceIncidentsController::class, 'correlations']);
    Route::get('intelligence/scoring-rules', [IntelligenceScoringController::class, 'rules']);
    Route::get('intelligence/scoring-model', [IntelligenceScoringController::class, 'model']);
    Route::get('intelligence/preferences', [IntelligencePreferencesController::class, 'show']);
    Route::patch('intelligence/preferences', [IntelligencePreferencesController::class, 'update']);

    Route::get('intelligence/incidents', [IntelligenceIncidentsController::class, 'index']);
    Route::post('intelligence/incidents', [IntelligenceIncidentsController::class, 'store']);
    Route::get('intelligence/incidents/{id}', [IntelligenceIncidentsController::class, 'show']);
    Route::patch('intelligence/incidents/{id}', [IntelligenceIncidentsController::class, 'update']);
    Route::post('intelligence/incidents/{id}/acknowledge', [IntelligenceIncidentsController::class, 'acknowledge']);
    Route::post('intelligence/incidents/{id}/resolve', [IntelligenceIncidentsController::class, 'resolve']);
    Route::post('intelligence/incidents/{id}/dismiss', [IntelligenceIncidentsController::class, 'dismiss']);
    Route::post('intelligence/incidents/{id}/assign', [IntelligenceIncidentsController::class, 'assign']);
    Route::get('intelligence/incidents/{id}/history', [IntelligenceIncidentsController::class, 'history']);
    Route::get('intelligence/incidents/{id}/related-events', [IntelligenceIncidentsController::class, 'relatedEvents']);
    Route::get('intelligence/incidents/{id}/recommendations', [IntelligenceIncidentsController::class, 'recommendations']);
    Route::post('intelligence/incidents/{id}/feedback', [IntelligenceIncidentsController::class, 'feedback']);

    // --- Smart Reconnaissance (Module 05) ---------------------------------
    Route::get('recon/overview', [ReconOverviewController::class, 'overview']);
    Route::get('recon/statistics', [ReconOverviewController::class, 'statistics']);

    Route::get('workflows/statistics', [WorkflowsController::class, 'statistics']);
    Route::get('workflows', [WorkflowsController::class, 'index']);
    Route::post('workflows', [WorkflowsController::class, 'store']);
    Route::get('workflows/{id}', [WorkflowsController::class, 'show']);
    Route::patch('workflows/{id}', [WorkflowsController::class, 'update']);
    Route::delete('workflows/{id}', [WorkflowsController::class, 'destroy']);
    Route::post('workflows/{id}/duplicate', [WorkflowsController::class, 'duplicate']);
    Route::post('workflows/{id}/enable', [WorkflowsController::class, 'enable']);
    Route::post('workflows/{id}/disable', [WorkflowsController::class, 'disable']);
    Route::post('workflows/{id}/validate', [WorkflowsController::class, 'validateDefinition']);
    Route::post('workflows/{id}/preview', [WorkflowsController::class, 'preview']);
    Route::post('workflows/{id}/execute', [WorkflowsController::class, 'execute']);

    Route::get('workflow-runs', [WorkflowRunsController::class, 'index']);
    Route::get('workflow-runs/{id}', [WorkflowRunsController::class, 'show']);
    Route::post('workflow-runs/{id}/cancel', [WorkflowRunsController::class, 'cancel']);
    Route::post('workflow-runs/{id}/pause', [WorkflowRunsController::class, 'pause']);
    Route::post('workflow-runs/{id}/resume', [WorkflowRunsController::class, 'resume']);
    Route::get('workflow-runs/{id}/steps', [WorkflowRunsController::class, 'steps']);
    Route::get('workflow-runs/{id}/artifacts', [WorkflowRunsController::class, 'artifacts'])->middleware('auth:sanctum');

    Route::get('workflow-schedules', [WorkflowSchedulesController::class, 'index']);
    Route::post('workflow-schedules', [WorkflowSchedulesController::class, 'store']);
    Route::patch('workflow-schedules/{id}', [WorkflowSchedulesController::class, 'update']);
    Route::delete('workflow-schedules/{id}', [WorkflowSchedulesController::class, 'destroy']);

    Route::get('recon/policy', [ReconPoliciesController::class, 'show']);
    Route::patch('recon/policy', [ReconPoliciesController::class, 'update']);

    Route::get('recon/tools', [ReconToolsController::class, 'index']);
    Route::get('recon/tools/health', [ReconToolsController::class, 'health']);

    Route::get('recon/audit-logs', [ReconAuditLogsController::class, 'index']);
    Route::get('recon/artifacts', [ReconArtifactsController::class, 'index'])->middleware('auth:sanctum');

    Route::get('recon/kill-switch', [ReconKillSwitchController::class, 'show']);
    Route::post('recon/kill-switch', [ReconKillSwitchController::class, 'engage']);
    Route::delete('recon/kill-switch', [ReconKillSwitchController::class, 'disengage']);

    // --- Program Intelligence & Bounty Strategy (Module 06) ----------------
    Route::get('program-intelligence/overview', [ProgramIntelligenceController::class, 'overview']);
    Route::get('program-intelligence/programs', [ProgramIntelligenceController::class, 'index']);
    Route::get('program-intelligence/programs/{programId}', [ProgramIntelligenceController::class, 'show']);
    Route::get('program-intelligence/programs/{programId}/profile', [ProgramIntelligenceController::class, 'profile']);
    Route::post('program-intelligence/programs/{programId}/sync', [ProgramIntelligenceController::class, 'sync']);
    Route::get('program-intelligence/programs/{programId}/scope-analysis', [ProgramIntelligenceController::class, 'scopeAnalysis']);
    Route::get('program-intelligence/programs/{programId}/scope-history', [ProgramIntelligenceController::class, 'scopeHistory']);
    Route::get('program-intelligence/programs/{programId}/coverage', [ProgramIntelligenceController::class, 'coverage']);
    Route::get('program-intelligence/programs/{programId}/priority', [ProgramIntelligenceController::class, 'priority']);
    Route::get('program-intelligence/programs/{programId}/priority-history', [PriorityController::class, 'programHistory']);
    Route::get('program-intelligence/asset-priorities', [PriorityController::class, 'assetIndex']);
    Route::get('program-intelligence/assets/{assetId}/priority', [PriorityController::class, 'assetShow']);
    Route::get('program-intelligence/priorities', [PriorityController::class, 'programIndex']);

    Route::get('recommendations', [RecommendationsController::class, 'index']);
    Route::get('recommendations/{id}', [RecommendationsController::class, 'show']);
    Route::post('recommendations', [RecommendationsController::class, 'store']);
    Route::post('recommendations/{id}/accept', [RecommendationsController::class, 'accept']);
    Route::post('recommendations/{id}/dismiss', [RecommendationsController::class, 'dismiss']);
    Route::post('recommendations/{id}/reassess', [RecommendationsController::class, 'reassess']);
    Route::post('recommendations/{id}/convert-to-plan', [RecommendationsController::class, 'convertToPlan']);

    Route::get('research-plans', [ResearchPlansController::class, 'index']);
    Route::get('research-plans/{id}', [ResearchPlansController::class, 'show']);
    Route::post('research-plans', [ResearchPlansController::class, 'store']);
    Route::patch('research-plans/{id}', [ResearchPlansController::class, 'update']);
    Route::delete('research-plans/{id}', [ResearchPlansController::class, 'destroy']);
    Route::patch('research-plans/{id}/status', [ResearchPlansController::class, 'status']);

    Route::get('advisories', [AdvisoriesController::class, 'index']);
    Route::get('advisories/{id}', [AdvisoriesController::class, 'show']);
    Route::post('advisories/refresh', [AdvisoriesController::class, 'refresh']);
    Route::get('assets/{assetId}/advisories', [AdvisoriesController::class, 'forAsset']);

    Route::post('comparisons', [ComparisonsController::class, 'compare']);
    Route::get('comparisons', [ComparisonsController::class, 'index']);
    Route::post('comparisons/store', [ComparisonsController::class, 'store']);
    Route::get('comparisons/{id}', [ComparisonsController::class, 'show']);
    Route::delete('comparisons/{id}', [ComparisonsController::class, 'destroy']);

    Route::get('priority-settings', [PrioritySettingsController::class, 'show']);
    Route::patch('priority-settings', [PrioritySettingsController::class, 'update']);

    // --- Findings, evidence & reports (Module 07) ---------------------------
    // Authenticated and additionally gated on the token 'api' ability;
    // per-program grant checks happen inside each controller (deny by default).
    Route::middleware(['auth:sanctum', 'token.ability:api'])->group(function () {
        // Program access grant administration — system operator only.
        Route::get('admin/access-grants', [AccessGrantsController::class, 'index']);
        Route::post('admin/access-grants', [AccessGrantsController::class, 'store']);
        Route::delete('admin/access-grants/{id}', [AccessGrantsController::class, 'revoke'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');

        Route::get('findings', [FindingsController::class, 'index']);
        Route::post('findings', [FindingsController::class, 'store']);
        Route::get('findings/{id}', [FindingsController::class, 'show'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::patch('findings/{id}', [FindingsController::class, 'update'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/transition', [FindingsController::class, 'transition'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('findings/{id}/history', [FindingsController::class, 'history'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/validate', [FindingsController::class, 'recordValidation'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('findings/{id}/validation-history', [FindingsController::class, 'validationHistory'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('findings/{id}/notes', [FindingsController::class, 'notesIndex'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/notes', [FindingsController::class, 'notesStore'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/assign', [FindingsController::class, 'assign'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('findings/{id}/recommendations', [FindingsController::class, 'recommendationsIndex'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/recommendations/{recommendationId}/dismiss', [FindingsController::class, 'dismissRecommendation'])
            ->where('id', '[A-Za-z0-9_-]{1,64}')->where('recommendationId', '[A-Za-z0-9_-]{1,64}');

        Route::get('findings/{id}/evidence', [FindingEvidenceController::class, 'index'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/evidence', [FindingEvidenceController::class, 'store'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('findings/{id}/evidence/{evidenceId}', [FindingEvidenceController::class, 'show'])
            ->where('id', '[A-Za-z0-9_-]{1,64}')->where('evidenceId', '[A-Za-z0-9_-]{1,64}');
        Route::delete('findings/{id}/evidence/{evidenceId}', [FindingEvidenceController::class, 'destroy'])
            ->where('id', '[A-Za-z0-9_-]{1,64}')->where('evidenceId', '[A-Za-z0-9_-]{1,64}');

        Route::get('findings/{id}/duplicates', [FindingRelationshipsController::class, 'duplicates'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/merge', [FindingRelationshipsController::class, 'merge'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/separate', [FindingRelationshipsController::class, 'separate'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/mark-related', [FindingRelationshipsController::class, 'markRelated'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');

        Route::get('findings/{id}/reports', [FindingReportsController::class, 'index'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::post('findings/{id}/reports', [FindingReportsController::class, 'store'])
            ->where('id', '[A-Za-z0-9_-]{1,64}');
        Route::get('reports/{reportId}', [FindingReportsController::class, 'show'])
            ->where('reportId', '[A-Za-z0-9_-]{1,64}');
        Route::patch('reports/{reportId}', [FindingReportsController::class, 'update'])
            ->where('reportId', '[A-Za-z0-9_-]{1,64}');
        Route::get('reports/{reportId}/export', [FindingReportsController::class, 'export'])
            ->where('reportId', '[A-Za-z0-9_-]{1,64}');
    });
});
