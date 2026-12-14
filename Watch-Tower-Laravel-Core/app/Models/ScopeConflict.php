<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Contradictory scope rule (same value both included and excluded). */
class ScopeConflict extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_conflicts';

    public $timestamps = false;

    protected $casts = [
        'in_rule' => 'array',
        'out_rule' => 'array',
        'resolved' => 'boolean',
        'first_version' => 'integer',
        'last_version' => 'integer',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
        'resolved_at' => 'datetime',
    ];
}
