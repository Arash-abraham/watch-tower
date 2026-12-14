<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Version history record per asset + technology (Module 03). */
class TechnologyVersion extends Model
{
    public const PRECISIONS = ['EXACT', 'FAMILY', 'RANGE', 'UNKNOWN'];

    protected $connection = 'mongodb';

    protected $collection = 'technology_versions';

    public $timestamps = false;

    protected $casts = [
        'confidence' => 'float',
        'active' => 'boolean',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
