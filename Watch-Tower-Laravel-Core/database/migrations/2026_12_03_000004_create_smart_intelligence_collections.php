<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Smart Intelligence collections (Module 04). Mirrors the indexes
 * created by the Python engine (core/intelligence/store.py); index
 * creation is additive and safe to run against existing data.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::connection('mongodb')->table('intelligence_events', function (Blueprint $collection) {
            $collection->index(['deduplication_key', 'last_occurred_at']);
            $collection->index(['source_collection', 'source_id']);
            $collection->index(['event_type', 'occurred_at']);
            $collection->index(['event_category', 'occurred_at']);
            $collection->index(['source_module', 'occurred_at']);
            $collection->index(['program_id', 'occurred_at']);
            $collection->index(['asset_id', 'occurred_at']);
            $collection->index('processing_status');
            $collection->index('incident_id');
            $collection->index(['noise', 'occurred_at']);
        });

        Schema::connection('mongodb')->table('intelligence_incidents', function (Blueprint $collection) {
            $collection->index(['status', 'last_seen']);
            $collection->index(['priority', 'priority_score']);
            $collection->index(['program_id', 'last_seen']);
            $collection->index('primary_asset_id');
            $collection->index(['category', 'last_seen']);
            $collection->index(['correlation_key', 'status']);
        });

        Schema::connection('mongodb')->table('intelligence_scores', function (Blueprint $collection) {
            $collection->index(['incident_id', 'calculated_at']);
            $collection->index('model_version');
        });

        Schema::connection('mongodb')->table('intelligence_feedback', function (Blueprint $collection) {
            $collection->index(['incident_id', 'created_at']);
            $collection->index(['user_id', 'feedback_type']);
        });

        Schema::connection('mongodb')->table('intelligence_preferences', function (Blueprint $collection) {
            $collection->index('user_id');
        });

        Schema::connection('mongodb')->table('intelligence_audit_logs', function (Blueprint $collection) {
            $collection->index(['incident_id', 'created_at']);
        });
    }

    /**
     * Intelligence data is historical evidence — never dropped by a
     * migration rollback.
     */
    public function down(): void
    {
        // Intentionally a no-op.
    }
};
