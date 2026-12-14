<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Server-managed grants; never mass assign from an API request. */
class ProgramAccessGrant extends Model
{
    protected $connection = 'mongodb';
    protected $collection = 'program_access_grants';
    protected $guarded = ['*'];
    public $timestamps = false;
}
