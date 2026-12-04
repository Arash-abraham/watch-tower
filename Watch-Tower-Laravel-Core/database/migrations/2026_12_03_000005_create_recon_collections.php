<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Recon Automation collections (Module 05). Mirrors the indexes
 * created by the Python engine (core/recon/store.py); index creation
 * is additive and safe to run against existing data.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::connection('mongodb')->table('workflow_definitions', function (Blueprint $collection) {
            $collection->unique(['key', 'version']);
            $collection->index('builtin_key');
            $collection->index(['enabled', 'trigger']);
        });

        Schema::connection('mongodb')->table('workflow_runs', function (Blueprint $collection) {
            $collection->index(['workflow_id', 'created_at']);
            $collection->index(['program_id', 'created_at']);
            $collection->index(['status', 'created_at']);
            // Python creates the partial-unique variant (idempotency_key_1).
            // Named distinctly here to avoid an index-spec name clash.
            $collection->index('idempotency_key', 'idempotency_key_lookup');
            $collection->index(['trigger', 'status']);
        });

        Schema::connection('mongodb')->table('workflow_steps', function (Blueprint $collection) {
            $collection->unique(['run_id', 'index']);
            $collection->index(['run_id', 'step_id']);
            $collection->index('status');
        });

        Schema::connection('mongodb')->table('workflow_artifacts', function (Blueprint $collection) {
            $collection->index(['run_id', 'artifact_type']);
            $collection->index(['program_id', 'created_at']);
            $collection->index(['artifact_type', 'created_at']);
            $collection->index(['asset_id', 'created_at']);
        });

        Schema::connection('mongodb')->table('recon_tool_registry', function (Blueprint $collection) {
            $collection->unique('tool');
        });

        Schema::connection('mongodb')->table('execution_policies', function (Blueprint $collection) {
            $collection->unique('policy_id');
        });

        Schema::connection('mongodb')->table('workflow_schedules', function (Blueprint $collection) {
            $collection->index(['enabled', 'next_run_at']);
            $collection->unique(['workflow_id', 'program_id']);
        });

        Schema::connection('mongodb')->table('execution_audit_logs', function (Blueprint $collection) {
            $collection->index('timestamp');
            $collection->index(['program_id', 'timestamp']);
            $collection->index(['run_id', 'timestamp']);
            $collection->index(['action', 'timestamp']);
        });
    }

    /**
     * Recon execution data is historical evidence — never dropped
     * by a migration rollback.
     */
    public function down(): void
    {
        // intentionally empty
    }
};
