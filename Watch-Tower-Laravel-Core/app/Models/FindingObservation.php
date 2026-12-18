<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** One source observation of a finding; provenance reference, never a raw payload copy. */
class FindingObservation extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_observations';

    protected $guarded = ['*'];

    public $timestamps = false;
}
