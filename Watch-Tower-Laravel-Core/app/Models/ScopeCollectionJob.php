<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Scope collection job/health record (Python engine + API refresh requests). */
class ScopeCollectionJob extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_collection_jobs';

    public $timestamps = false;

    protected $guarded = [];

    public const STATUSES = ['QUEUED', 'RUNNING', 'SUCCESS', 'UNCHANGED', 'FAILED'];

    protected $casts = [
        'detail' => 'array',
        'programs' => 'integer',
        'queued_at' => 'datetime',
        'finished_at' => 'datetime',
    ];
}
