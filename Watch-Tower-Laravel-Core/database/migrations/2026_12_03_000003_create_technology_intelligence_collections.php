<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Technology Intelligence collections. Mirrors the indexes created by
 * the Python engine (core/technology_intelligence/store.py); index
 * creation is additive and safe to run against existing data.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::connection('mongodb')->table('technology_catalog', function (Blueprint $collection) {
            $collection->unique('name');
            $collection->index('category');
        });

        Schema::connection('mongodb')->table('technology_signatures', function (Blueprint $collection) {
            $collection->unique('signature_id');
            $collection->index(['technology', 'enabled']);
        });

        Schema::connection('mongodb')->table('technology_observations', function (Blueprint $collection) {
            $collection->unique(['asset_id', 'technology']);
            $collection->index(['technology', 'category']);
            $collection->index(['program_id', 'last_seen']);
            $collection->index(['status', 'last_seen']);
            $collection->index('exposure.labels');
        });

        Schema::connection('mongodb')->table('technology_versions', function (Blueprint $collection) {
            $collection->unique(['asset_id', 'technology', 'version']);
            $collection->index(['technology', 'version']);
        });

        Schema::connection('mongodb')->table('technology_events', function (Blueprint $collection) {
            $collection->index(['asset_id', 'created_at']);
            $collection->index(['event_type', 'created_at']);
            $collection->index(['notified', 'priority']);
            $collection->index(['program_id', 'created_at']);
        });

        Schema::connection('mongodb')->table('technology_advisories', function (Blueprint $collection) {
            $collection->unique(['source', 'advisory_id', 'technology']);
            $collection->index('technology');
        });

        Schema::connection('mongodb')->table('fingerprint_jobs', function (Blueprint $collection) {
            $collection->index(['status', 'priority', 'created_at']);
            $collection->index(['asset_id', 'created_at']);
            $collection->index(['program_id', 'created_at']);
        });

        Schema::connection('mongodb')->table('technology_provider_status', function (Blueprint $collection) {
            $collection->unique('provider');
        });
    }

    public function down(): void
    {
        // Indexes are additive and shared with the Python engine;
        // dropping them here could break an active collector.
    }
};
