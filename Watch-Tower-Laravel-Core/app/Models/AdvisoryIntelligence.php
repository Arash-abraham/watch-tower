<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Public advisory record with provenance (Module 06). */
class AdvisoryIntelligence extends Model
{
    public const SOURCES = ['cisa-kev', 'nvd'];

    protected $connection = 'mongodb';

    protected $collection = 'advisory_intelligence';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'affected' => 'array',
        'kev_listed' => 'boolean',
        'published_at' => 'datetime',
        'retrieved_at' => 'datetime',
        'created_at' => 'datetime',
        'date_added' => 'datetime',
    ];
}
