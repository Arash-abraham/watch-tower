<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only technology change event (Module 03). */
class TechnologyEvent extends Model
{
    public const TYPES = [
        'TECHNOLOGY_FIRST_SEEN', 'TECHNOLOGY_REDISCOVERED',
        'TECHNOLOGY_REMOVED_FROM_OBSERVATION', 'TECHNOLOGY_VERSION_CHANGED',
        'TECHNOLOGY_CONFIDENCE_CHANGED', 'TECHNOLOGY_CATEGORY_CHANGED',
        'TECHNOLOGY_CONFLICT_DETECTED', 'TECHNOLOGY_PROVIDER_FAILED',
    ];

    public const PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'];

    protected $connection = 'mongodb';

    protected $collection = 'technology_events';

    public $timestamps = false;

    protected $casts = [
        'notified' => 'boolean',
        'created_at' => 'datetime',
    ];
}
