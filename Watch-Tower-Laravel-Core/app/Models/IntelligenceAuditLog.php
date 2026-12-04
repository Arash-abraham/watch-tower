<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Audit trail for manual intelligence incident actions (Module 04). */
class IntelligenceAuditLog extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'intelligence_audit_logs';

    public $timestamps = false;

    protected $casts = [
        'created_at' => 'datetime',
    ];
}
