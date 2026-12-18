<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Allowlisted, redacted evidence attached to a finding. */
class FindingEvidence extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_evidence';

    protected $guarded = ['*'];

    public $timestamps = false;
}
