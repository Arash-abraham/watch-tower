<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Research lead attached to a finding; a recommendation is never proof. */
class FindingRecommendation extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_recommendations';

    protected $guarded = ['*'];

    public $timestamps = false;
}
