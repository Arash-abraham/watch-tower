<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Researcher workspace note (sanitized plain text, role-restricted). */
class FindingNote extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_notes';

    protected $guarded = ['*'];

    public $timestamps = false;
}
