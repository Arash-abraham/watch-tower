<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Explicit user feedback on an intelligence incident (Module 04). */
class IntelligenceFeedback extends Model
{
    public const TYPES = [
        'USEFUL', 'NOT_USEFUL', 'DUPLICATE', 'INCORRECT_CORRELATION',
        'INCORRECT_PRIORITY', 'FALSE_POSITIVE', 'NEEDS_INVESTIGATION',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'intelligence_feedback';

    public $timestamps = false;

    protected $casts = [
        'created_at' => 'datetime',
    ];
}
