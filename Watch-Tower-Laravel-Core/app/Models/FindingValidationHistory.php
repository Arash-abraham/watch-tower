<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only validation evaluations (passive or researcher-recorded). */
class FindingValidationHistory extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_validation_history';

    protected $guarded = ['*'];

    public $timestamps = false;
}
