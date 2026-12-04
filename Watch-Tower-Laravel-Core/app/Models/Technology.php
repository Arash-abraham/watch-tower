<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Passive technology observation attached to one asset. */
class Technology extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'technologies';

    public $timestamps = false;

    protected $casts = [
        'confidence' => 'float',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
