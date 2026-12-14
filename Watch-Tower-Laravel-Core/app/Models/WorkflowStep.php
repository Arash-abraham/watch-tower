<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Per-step execution record for one run. */
class WorkflowStep extends Model
{
    public const STATUSES = [
        'PENDING', 'RUNNING', 'COMPLETED', 'COMPLETED_WITH_WARNINGS',
        'FAILED', 'SKIPPED', 'CANCELLED',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'workflow_steps';

    public $timestamps = false;

    protected $casts = [
        'depends_on' => 'array',
        'input_summary' => 'array',
        'output_summary' => 'array',
        'retry_count' => 'integer',
        'duration_ms' => 'integer',
        'index' => 'integer',
        'started_at' => 'datetime',
        'finished_at' => 'datetime',
        'created_at' => 'datetime',
    ];
}
