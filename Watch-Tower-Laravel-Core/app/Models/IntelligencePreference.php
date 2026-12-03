<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Per-user intelligence tuning: mutes, priority floor, digest (Module 04). */
class IntelligencePreference extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'intelligence_preferences';

    public $timestamps = false;

    protected $casts = [
        'updated_at' => 'datetime',
    ];
}
