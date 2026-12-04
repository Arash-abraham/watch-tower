<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Research strategy plan — guidance only, never execution (Module 06). */
class ResearchPlan extends Model
{
    public const STATUSES = ['DRAFT', 'READY', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'ARCHIVED'];

    public const TRANSITIONS = [
        'DRAFT' => ['READY', 'ARCHIVED'],
        'READY' => ['IN_PROGRESS', 'PAUSED', 'ARCHIVED'],
        'IN_PROGRESS' => ['PAUSED', 'COMPLETED', 'ARCHIVED'],
        'PAUSED' => ['IN_PROGRESS', 'COMPLETED', 'ARCHIVED'],
        'COMPLETED' => ['ARCHIVED', 'IN_PROGRESS'],
        'ARCHIVED' => ['DRAFT'],
    ];

    protected $connection = 'mongodb';

    protected $collection = 'research_plans';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'asset_ids' => 'array',
        'recommendation_ids' => 'array',
        'evidence' => 'array',
        'technologies' => 'array',
        'suggested_workflows' => 'array',
        'manual_review_areas' => 'array',
        'permissions' => 'array',
        'history' => 'array',
        'priority_score' => 'float',
        'confidence' => 'float',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
        'completed_at' => 'datetime',
    ];
}
