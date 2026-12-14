<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Stored program comparison — strictly stored facts (Module 06). */
class ProgramComparison extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'program_comparisons';

    public $timestamps = false;

    protected $guarded = [];

    protected $casts = [
        'program_ids' => 'array',
        'rows' => 'array',
        'created_at' => 'datetime',
    ];
}
