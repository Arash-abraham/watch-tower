<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Signature database snapshot written by the Python engine. */
class TechnologySignature extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'technology_signatures';

    public $timestamps = false;

    protected $casts = [
        'confidence_weight' => 'float',
        'enabled' => 'boolean',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
    ];
}
