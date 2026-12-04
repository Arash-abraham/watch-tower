<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Admin-configurable scoring weights with audit trail (Module 06). */
class PrioritySetting extends Model
{
    public const SETTINGS_ID = 'default';

    public const FACTORS = [
        'new_asset_scope' => 15.0,
        'attack_surface' => 15.0,
        'technology_intelligence' => 15.0,
        'historical_change' => 15.0,
        'coverage_gap' => 15.0,
        'reward_attractiveness' => 10.0,
        'policy_compatibility' => 5.0,
        'freshness_confidence' => 10.0,
    ];

    protected $connection = 'mongodb';

    protected $collection = 'priority_settings';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'weights' => 'array',
        'previous_weights' => 'array',
        'updated_at' => 'datetime',
    ];
}
