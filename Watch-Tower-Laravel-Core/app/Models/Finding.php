<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** A normalized vulnerability finding (Module 7); written by both the API and the Python collector. */
class Finding extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'vulnerability_findings';

    /** Mass assignment stays closed; controllers build documents explicitly. */
    protected $guarded = ['*'];

    public $timestamps = false;
}
