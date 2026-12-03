<?php

use App\Http\Controllers\Api\AssetEventsController;
use App\Http\Controllers\Api\AssetsController;
use App\Http\Controllers\Api\CertificatesController;
use App\Http\Controllers\Api\ChangesController;
use App\Http\Controllers\Api\DiscoveryJobsController;
use App\Http\Controllers\Api\DnsRecordsController;
use App\Http\Controllers\Api\HealthController;
use App\Http\Controllers\Api\ProgramAssetsController;
use App\Http\Controllers\Api\ProgramsController;
use App\Http\Controllers\Api\RelationshipsController;
use App\Http\Controllers\Api\StatsController;
use App\Http\Controllers\Api\SubdomainsController;
use App\Http\Controllers\Api\TechnologiesController;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Route;

Route::get('/health', [HealthController::class, 'index']);

Route::get('/user', function (Request $request) {
    return $request->user();
})->middleware('auth:sanctum');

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
});
