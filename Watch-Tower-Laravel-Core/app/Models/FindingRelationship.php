<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Canonical-pair relationships: MERGED_INTO and RELATED, with append-only history. */
class FindingRelationship extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_relationships';

    protected $guarded = ['*'];

    public $timestamps = false;
}
