<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Scope-gated fingerprinting job (Module 03). */
class FingerprintJob extends Model
{
    public const STATUSES = ['QUEUED', 'RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED'];

    public const TYPES = ['ASSET', 'PROGRAM'];

    protected $connection = 'mongodb';

    protected $collection = 'fingerprint_jobs';

    public $timestamps = false;

    protected $casts = [
        'priority' => 'integer',
        'attempts' => 'integer',
        'created_at' => 'datetime',
        'started_at' => 'datetime',
        'finished_at' => 'datetime',
    ];
}
