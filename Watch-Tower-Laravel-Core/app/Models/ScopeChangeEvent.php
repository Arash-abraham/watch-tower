<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Structured scope change event written by the Python engine. */
class ScopeChangeEvent extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_change_events';

    public $timestamps = false;

    public const EVENT_TYPES = [
        'SCOPE_RULE_ADDED', 'SCOPE_RULE_REMOVED', 'SCOPE_RULE_MODIFIED',
        'SCOPE_EXPANDED', 'SCOPE_RESTRICTED', 'SCOPE_CATEGORY_CHANGED',
        'SCOPE_RESTRICTION_CHANGED', 'SCOPE_SOURCE_CHANGED',
        'SCOPE_COLLECTION_FAILED', 'SCOPE_COLLECTION_RECOVERED',
        'SCOPE_CONFLICT_DETECTED', 'ASSET_SCOPE_RECLASSIFIED',
    ];

    public const PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'];

    public const IMPACTS = ['EXPANSION', 'RESTRICTION', 'NEUTRAL'];

    protected $casts = [
        'detail' => 'array',
        'priority_factors' => 'array',
        'priority_score' => 'float',
        'old_version' => 'integer',
        'new_version' => 'integer',
        'notified' => 'boolean',
        'detected_at' => 'datetime',
        'notified_at' => 'datetime',
    ];
}
