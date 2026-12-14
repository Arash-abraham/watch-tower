<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Evidence-backed research recommendation (Module 06). */
class ResearchRecommendation extends Model
{
    public const CATEGORIES = [
        'NEW_SCOPE',
        'NEW_APPLICATION_SURFACE',
        'API_RESEARCH_OPPORTUNITY',
        'TECHNOLOGY_CHANGE',
        'AUTHENTICATION_SURFACE_CHANGE',
        'COVERAGE_GAP',
        'PROGRAM_POLICY_CHANGE',
        'HISTORICAL_CHANGE_REASSESSMENT',
    ];

    public const STATUSES = ['OPEN', 'ACCEPTED', 'DISMISSED', 'CONVERTED_TO_PLAN', 'EXPIRED'];

    public const ACTIVE_STATUSES = ['OPEN', 'ACCEPTED'];

    /** Allowed lifecycle transitions — mirrors the Python engine. */
    public const TRANSITIONS = [
        'OPEN' => ['ACCEPTED', 'DISMISSED', 'CONVERTED_TO_PLAN', 'EXPIRED'],
        'ACCEPTED' => ['DISMISSED', 'CONVERTED_TO_PLAN', 'EXPIRED'],
        'DISMISSED' => ['OPEN'],
        'CONVERTED_TO_PLAN' => ['EXPIRED'],
        'EXPIRED' => ['OPEN'],
    ];

    protected $connection = 'mongodb';

    protected $collection = 'research_recommendations';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'priority_score' => 'float',
        'confidence' => 'float',
        'seen_count' => 'integer',
        'evidence' => 'array',
        'lifecycle' => 'array',
        'gate' => 'array',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
        'expires_at' => 'datetime',
        'last_seen' => 'datetime',
        'reviewed_at' => 'datetime',
        'notified_at' => 'datetime',
    ];
}
