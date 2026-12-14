<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Per-asset technology observation (Module 03). */
class TechnologyObservation extends Model
{
    public const STATUSES = ['ACTIVE', 'STALE', 'REMOVED'];

    public const EXPOSURE_LABELS = [
        'POSSIBLE_EXPOSURE', 'OUTDATED_TECHNOLOGY', 'END_OF_LIFE',
        'ADVISORY_MATCH', 'NEEDS_MANUAL_REVIEW',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'technology_observations';

    public $timestamps = false;

    protected $casts = [
        'confidence' => 'float',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
