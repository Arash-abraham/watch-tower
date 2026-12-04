<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Provider health counters written by the Python collector. */
class DiscoverySource extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'discovery_sources';

    public $timestamps = false;

    protected $casts = [
        'success_count' => 'integer',
        'failure_count' => 'integer',
        'last_success_at' => 'datetime',
        'last_failure_at' => 'datetime',
    ];
}
