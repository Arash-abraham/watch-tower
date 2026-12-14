<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/**
 * Immutable versioned scope snapshot written by the Python Scope
 * Intelligence Engine. The API never mutates snapshots.
 */
class ScopeSnapshot extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_snapshots';

    public $timestamps = false;

    protected $casts = [
        'raw_scope' => 'array',
        'normalized_scope' => 'array',
        'raw_hashes' => 'array',
        'version_number' => 'integer',
        'rule_count' => 'integer',
        'collected_at' => 'datetime',
        'created_at' => 'datetime',
    ];
}
