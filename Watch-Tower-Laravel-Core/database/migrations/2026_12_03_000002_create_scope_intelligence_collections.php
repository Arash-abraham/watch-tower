<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Scope & Change Intelligence collections. Mirrors the indexes created
 * by the Python engine (core/scope_intelligence/store.py); index
 * creation is additive and safe to run against existing data.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::connection('mongodb')->table('scope_snapshots', function (Blueprint $collection) {
            $collection->unique(['program_id', 'version_number']);
            $collection->index(['program_id', 'normalized_scope_hash']);
            $collection->index('collected_at');
        });

        Schema::connection('mongodb')->table('scope_rules', function (Blueprint $collection) {
            $collection->unique(['program_id', 'rule_id']);
            $collection->index(['rule_type', 'inclusion']);
            $collection->index('normalized_value');
            $collection->index('last_seen');
        });

        Schema::connection('mongodb')->table('scope_change_events', function (Blueprint $collection) {
            $collection->index(['program_id', 'detected_at']);
            $collection->index(['event_type', 'detected_at']);
            $collection->index(['priority', 'detected_at']);
            $collection->index(['notified', 'detected_at']);
        });

        Schema::connection('mongodb')->table('scope_collection_jobs', function (Blueprint $collection) {
            $collection->index(['program_id', 'finished_at']);
            $collection->index(['status', 'finished_at']);
            $collection->index(['scope', 'source', 'finished_at']);
        });

        Schema::connection('mongodb')->table('scope_conflicts', function (Blueprint $collection) {
            $collection->index(['program_id', 'rule_id', 'resolved']);
            $collection->index(['resolved', 'last_seen']);
        });

        Schema::connection('mongodb')->table('scope_impact_reports', function (Blueprint $collection) {
            $collection->unique(['program_id', 'new_version', 'old_version']);
            $collection->index('status');
        });

        Schema::connection('mongodb')->table('scope_audit_logs', function (Blueprint $collection) {
            $collection->index('timestamp');
            $collection->index(['program_id', 'timestamp']);
        });
    }

    public function down(): void
    {
        // Indexes are additive and shared with the Python engine;
        // dropping them on rollback is unnecessary and unsafe.
    }
};
