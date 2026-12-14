<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Grouped intelligence incident with explainable scoring (Module 04). */
class IntelligenceIncident extends Model
{
    public const STATUSES = [
        'OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'DISMISSED', 'REOPENED',
    ];

    /** Allowed manual transitions — must mirror the Python engine. */
    public const TRANSITIONS = [
        'OPEN' => ['ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'DISMISSED'],
        'ACKNOWLEDGED' => ['INVESTIGATING', 'RESOLVED', 'DISMISSED'],
        'INVESTIGATING' => ['RESOLVED', 'DISMISSED', 'ACKNOWLEDGED'],
        'RESOLVED' => ['REOPENED'],
        'DISMISSED' => ['REOPENED'],
        'REOPENED' => ['ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'DISMISSED'],
    ];

    public const PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'];

    protected $connection = 'mongodb';

    protected $collection = 'intelligence_incidents';

    public $timestamps = false;

    protected $casts = [
        'notified' => 'boolean',
        'priority_score' => 'float',
        'confidence' => 'float',
        'event_count' => 'integer',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
    ];
}
