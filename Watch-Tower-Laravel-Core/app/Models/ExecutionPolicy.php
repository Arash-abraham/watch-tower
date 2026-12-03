<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Execution & safety policy document (policy_id=default). */
class ExecutionPolicy extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'execution_policies';

    public $timestamps = false;

    protected $casts = [
        'allowed_tools' => 'array',
        'allowed_active_tools' => 'array',
        'active_recon_enabled' => 'boolean',
        'nuclei_enabled' => 'boolean',
        'permitted_template_categories' => 'array',
        'permitted_template_ids' => 'array',
        'allowed_ports' => 'array',
        'excluded_targets' => 'array',
        'scheduling_restrictions' => 'array',
        'max_requests_per_second' => 'float',
        'updated_at' => 'datetime',
    ];
}
