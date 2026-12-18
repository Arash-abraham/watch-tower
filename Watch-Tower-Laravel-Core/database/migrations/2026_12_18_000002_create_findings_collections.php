<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Module 7 findings collections.
 *
 * Collections owned by the Laravel API are created here. Collections the
 * Python collector also writes (vulnerability_findings, finding_observations,
 * finding_evidence, finding_validation_history, finding_audit_logs,
 * finding_status_history) may already exist with data — only their indexes
 * are ensured, mirroring Watch-Tower-Python-Core/core/findings/store.py.
 * Index creation is best effort: createIndex is idempotent, and a failure
 * must not block a deployment (the collector re-ensures the shared ones).
 */
return new class extends Migration
{
    /** @var array<string, array<int, array<string, mixed>>> */
    private const SHARED_INDEXES = [
        'vulnerability_findings' => [
            ['keys' => ['fingerprint' => 1], 'unique' => true],
            ['keys' => ['program_id' => 1]],
            ['keys' => ['program_id' => 1, 'status' => 1]],
            ['keys' => ['status' => 1]],
            ['keys' => ['severity' => 1]],
            ['keys' => ['category' => 1]],
            ['keys' => ['last_observed_at' => -1]],
        ],
        'finding_observations' => [
            ['keys' => ['source_type' => 1, 'source_id' => 1], 'unique' => true],
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_evidence' => [
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_validation_history' => [
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_audit_logs' => [
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_status_history' => [
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
        ],
    ];

    /** @var array<string, array<int, array<string, mixed>>> */
    private const OWNED_INDEXES = [
        'finding_relationships' => [
            ['keys' => ['program_id' => 1, 'pair_key' => 1], 'unique' => true],
            ['keys' => ['program_id' => 1, 'status' => 1]],
            ['keys' => ['left_id' => 1]],
            ['keys' => ['right_id' => 1]],
        ],
        'vulnerability_reports' => [
            ['keys' => ['finding_id' => 1, 'version' => -1], 'unique' => true],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_notes' => [
            ['keys' => ['finding_id' => 1, 'created_at' => -1]],
            ['keys' => ['program_id' => 1]],
        ],
        'finding_recommendations' => [
            ['keys' => ['finding_id' => 1, 'status' => 1]],
            ['keys' => ['program_id' => 1]],
        ],
    ];

    public function up(): void
    {
        $schema = Schema::connection('mongodb');

        foreach (self::OWNED_INDEXES as $name => $indexes) {
            if (! $schema->hasCollection($name)) {
                $schema->create($name, function (Blueprint $collection) use ($indexes) {
                    foreach ($indexes as $index) {
                        $this->addIndex($collection, $index);
                    }
                });
            }
        }

        foreach (self::SHARED_INDEXES as $name => $indexes) {
            if (! $schema->hasCollection($name)) {
                $schema->create($name, function (Blueprint $collection) use ($indexes) {
                    foreach ($indexes as $index) {
                        $this->addIndex($collection, $index);
                    }
                });
            }
        }

        $this->ensureSharedIndexes();
    }

    public function down(): void
    {
        $schema = Schema::connection('mongodb');
        foreach (array_keys(self::OWNED_INDEXES) as $name) {
            $schema->dropIfExists($name);
        }
        // Shared collections belong to the collector lifecycle; leave them.
    }

    private function addIndex(Blueprint $collection, array $index): void
    {
        $keys = $index['keys'];
        $columns = array_keys($keys);
        if (count($columns) === 1) {
            $first = reset($columns);
            if (! empty($index['unique'])) {
                $collection->unique($first);
            } else {
                $collection->index($first);
            }

            return;
        }
        if (! empty($index['unique'])) {
            $collection->unique($columns);
        } else {
            $collection->index($columns);
        }
    }

    /**
     * createIndex is idempotent: re-running the same specification is a no-op,
     * so this is safe on collections the collector already maintains.
     */
    private function ensureSharedIndexes(): void
    {
        try {
            $connection = \Illuminate\Support\Facades\DB::connection('mongodb');
            if (! method_exists($connection, 'getDatabase')) {
                return;
            }
            $database = $connection->getDatabase();
            foreach (self::SHARED_INDEXES as $name => $indexes) {
                $collection = $database->selectCollection($name);
                foreach ($indexes as $index) {
                    $options = [];
                    if (! empty($index['unique'])) {
                        $options['unique'] = true;
                    }
                    $collection->createIndex($index['keys'], $options);
                }
            }
        } catch (\Throwable $e) {
            // Best effort: the Python collector ensures these on every ingest.
            \Illuminate\Support\Facades\Log::warning('findings index ensure failed: '.$e->getMessage());
        }
    }
};
