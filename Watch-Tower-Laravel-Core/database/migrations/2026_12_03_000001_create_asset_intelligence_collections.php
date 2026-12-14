<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Asset Intelligence collections. Mirrors the indexes created by the
 * Python engine (core/asset_intelligence/store.py); index creation is
 * additive and safe to run against existing data.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::connection('mongodb')->table('assets', function (Blueprint $collection) {
            $collection->unique(['asset_type', 'canonical_value']);
            $collection->index(['scope_status', 'last_seen']);
            $collection->index(['status', 'last_seen']);
            $collection->index('first_seen');
            $collection->index('program_ids');
            $collection->index('normalized_value');
        });

        Schema::connection('mongodb')->table('asset_programs', function (Blueprint $collection) {
            $collection->unique(['asset_id', 'program_id']);
            $collection->index(['program_id', 'scope_status']);
        });

        Schema::connection('mongodb')->table('asset_observations', function (Blueprint $collection) {
            $collection->index(['asset_id', 'observed_at']);
            $collection->index(['provider', 'observed_at']);
        });

        Schema::connection('mongodb')->table('asset_relationships', function (Blueprint $collection) {
            $collection->unique(['source_asset_id', 'target_asset_id', 'relationship_type']);
            $collection->index(['target_asset_id', 'relationship_type']);
            $collection->index(['relationship_type', 'status']);
        });

        Schema::connection('mongodb')->table('dns_records', function (Blueprint $collection) {
            $collection->index(['hostname', 'record_type', 'value', 'observed_at']);
            $collection->index(['asset_id', 'observed_at']);
        });

        Schema::connection('mongodb')->table('certificates', function (Blueprint $collection) {
            $collection->unique('fingerprint');
            $collection->index('valid_to');
            $collection->index('common_name');
        });

        Schema::connection('mongodb')->table('technologies', function (Blueprint $collection) {
            $collection->unique(['asset_id', 'name', 'version']);
            $collection->index(['name', 'category']);
        });

        Schema::connection('mongodb')->table('discovery_jobs', function (Blueprint $collection) {
            $collection->unique('idempotency_key');
            $collection->index(['status', 'created_at']);
            $collection->index(['program_id', 'created_at']);
        });

        Schema::connection('mongodb')->table('discovery_sources', function (Blueprint $collection) {
            $collection->unique('provider');
        });

        Schema::connection('mongodb')->table('asset_events', function (Blueprint $collection) {
            $collection->index(['asset_id', 'timestamp']);
            $collection->index(['event_type', 'timestamp']);
            $collection->index(['program_id', 'timestamp']);
            $collection->index(['notification_pending', 'timestamp']);
        });
    }

    public function down(): void
    {
        // Collections hold historical intelligence; dropping them on
        // rollback would destroy data the Python engine also owns.
        // Indexes are left in place intentionally.
    }
};
