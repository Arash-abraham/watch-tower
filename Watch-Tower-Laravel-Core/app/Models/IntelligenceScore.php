<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only score calculation record (reproducibility, Module 04). */
class IntelligenceScore extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'intelligence_scores';

    public $timestamps = false;

    protected $casts = [
        'score' => 'float',
        'calculated_at' => 'datetime',
    ];
}
