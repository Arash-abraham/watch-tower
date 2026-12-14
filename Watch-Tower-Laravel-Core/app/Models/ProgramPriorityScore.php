<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Deterministic research-priority score for a program (Module 06). */
class ProgramPriorityScore extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'program_priority_scores';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'total' => 'float',
        'confidence' => 'float',
        'breakdown' => 'array',
        'missing_info' => 'array',
        'increased' => 'array',
        'decreased' => 'array',
        'weights' => 'array',
        'gate' => 'array',
        'computed_at' => 'datetime',
    ];
}
