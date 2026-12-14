<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Versioned workflow definition (built-in or custom). */
class WorkflowDefinition extends Model
{
    public const TRIGGERS = ['MANUAL', 'SCHEDULED', 'EVENT'];

    public const TARGET_POLICIES = ['program_in_scope', 'asset_ids', 'custom_targets'];

    protected $connection = 'mongodb';

    protected $collection = 'workflow_definitions';

    public $timestamps = false;

    protected $casts = [
        'enabled' => 'boolean',
        'steps' => 'array',
        'target_selection' => 'array',
        'execution_policy' => 'array',
        'notifications' => 'array',
        'tags' => 'array',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
    ];
}
