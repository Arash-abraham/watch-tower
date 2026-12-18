<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Immutable, versioned report draft; PATCH creates version+1 (optimistic locking). */
class FindingReport extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'vulnerability_reports';

    protected $guarded = ['*'];

    public $timestamps = false;
}
