<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only provider observation history for one asset. */
class AssetObservation extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'asset_observations';

    public $timestamps = false;

    protected $casts = [
        'metadata' => 'array',
        'confidence' => 'float',
        'observed_at' => 'datetime',
    ];
}
