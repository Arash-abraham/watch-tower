<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Fingerprint provider health written by the Python engine. */
class TechnologyProviderStatus extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'technology_provider_status';

    public $timestamps = false;

    protected $casts = [
        'configured' => 'boolean',
        'available' => 'boolean',
        'consecutive_failures' => 'integer',
        'last_run_at' => 'datetime',
        'last_success_at' => 'datetime',
    ];
}
