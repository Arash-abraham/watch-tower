<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Asset-to-program association with per-program scope evidence. */
class AssetProgram extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'asset_programs';

    public $timestamps = false;

    protected $casts = [
        'evidence' => 'array',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
