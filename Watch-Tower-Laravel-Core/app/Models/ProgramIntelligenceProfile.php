<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Normalized program profile produced by the Python collector (Module 06). */
class ProgramIntelligenceProfile extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'program_intelligence_profiles';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'active' => 'boolean',
        'offers_bounties' => 'boolean',
        'managed' => 'boolean',
        'scope_summary' => 'array',
        'asset_type_counts' => 'array',
        'reward' => 'array',
        'policy' => 'array',
        'analysis' => 'array',
        'provenance' => 'array',
        'conflicts' => 'array',
        'last_observed_at' => 'datetime',
        'first_seen_at' => 'datetime',
        'last_synced_at' => 'datetime',
        'updated_at' => 'datetime',
        'analysis_computed_at' => 'datetime',
    ];
}
