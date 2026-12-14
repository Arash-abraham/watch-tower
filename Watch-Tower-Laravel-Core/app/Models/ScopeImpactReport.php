<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Impact analysis of one scope change on the known asset inventory. */
class ScopeImpactReport extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_impact_reports';

    public $timestamps = false;

    public const STATUSES = ['QUEUED', 'RUNNING', 'DONE', 'FAILED'];

    protected $casts = [
        'counts' => 'array',
        'samples' => 'array',
        'old_version' => 'integer',
        'new_version' => 'integer',
        'queued_at' => 'datetime',
        'computed_at' => 'datetime',
    ];
}
