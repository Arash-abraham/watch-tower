<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Best-effort audit trail for sensitive finding operations. */
class FindingAuditLog extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'finding_audit_logs';

    protected $guarded = ['*'];

    public $timestamps = false;
}
