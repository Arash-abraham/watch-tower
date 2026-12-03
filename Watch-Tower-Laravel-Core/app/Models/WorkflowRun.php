<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Execution-level state for one workflow run. */
class WorkflowRun extends Model
{
    public const STATUSES = [
        'PENDING', 'QUEUED', 'RUNNING', 'PAUSED',
        'COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED',
    ];

    public const ACTIVE_STATUSES = ['PENDING', 'QUEUED', 'RUNNING', 'PAUSED'];

    public const TERMINAL_STATUSES = ['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED'];

    protected $connection = 'mongodb';

    protected $collection = 'workflow_runs';

    public $timestamps = false;

    protected $casts = [
        'progress' => 'float',
        'target_count' => 'integer',
        'succeeded_targets' => 'integer',
        'failed_targets' => 'integer',
        'discovered_assets' => 'integer',
        'artifact_count' => 'integer',
        'cancel_requested' => 'boolean',
        'pause_requested' => 'boolean',
        'recovery_count' => 'integer',
        'errors' => 'array',
        'warnings' => 'array',
        'active_pids' => 'array',
        'notification_context' => 'array',
        'created_at' => 'datetime',
        'started_at' => 'datetime',
        'finished_at' => 'datetime',
        'updated_at' => 'datetime',
        'scheduled_for' => 'datetime',
    ];
}
