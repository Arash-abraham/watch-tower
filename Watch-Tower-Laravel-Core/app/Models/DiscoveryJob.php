<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/**
 * Discovery job document. The API creates QUEUED jobs and can cancel
 * them; execution happens in the Python collector (asset_intel.py),
 * which honours cancellation between providers.
 */
class DiscoveryJob extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'discovery_jobs';

    public $timestamps = false;

    public const STATUSES = ['QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED'];

    protected $fillable = [
        'idempotency_key', 'program_id', 'source', 'slug', 'target', 'providers',
        'status', 'progress', 'discovered_count', 'errors',
        'created_at', 'updated_at', 'started_at', 'finished_at', 'requested_via',
    ];

    protected $casts = [
        'providers' => 'array',
        'progress' => 'array',
        'errors' => 'array',
        'discovered_count' => 'integer',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
        'started_at' => 'datetime',
        'finished_at' => 'datetime',
    ];
}
