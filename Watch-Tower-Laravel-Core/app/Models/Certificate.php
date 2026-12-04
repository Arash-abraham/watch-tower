<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Certificate inventory, deduplicated on fingerprint. */
class Certificate extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'certificates';

    public $timestamps = false;

    protected $casts = [
        'sans' => 'array',
        'asset_ids' => 'array',
        'valid_from' => 'datetime',
        'valid_to' => 'datetime',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
