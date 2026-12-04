<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Program-level intelligence event (Module 06). */
class ProgramIntelligenceEvent extends Model
{
    public const TYPES = [
        'PROGRAM_PROFILE_CREATED',
        'PROGRAM_PROFILE_UPDATED',
        'PROGRAM_POLICY_CHANGED',
        'PROGRAM_REWARD_CHANGED',
        'PROGRAM_STATUS_CHANGED',
        'PROGRAM_SCOPE_CHANGED',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'program_intelligence_events';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'occurred_at' => 'datetime',
        'observed_at' => 'datetime',
        'notified_at' => 'datetime',
        'evidence' => 'array',
    ];
}
