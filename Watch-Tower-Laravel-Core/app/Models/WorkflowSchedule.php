<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Recurring schedule for a workflow (hourly/daily/weekly/cron). */
class WorkflowSchedule extends Model
{
    public const TYPES = ['hourly', 'daily', 'weekly', 'cron'];

    protected $connection = 'mongodb';

    protected $collection = 'workflow_schedules';

    public $timestamps = false;

    protected $casts = [
        'enabled' => 'boolean',
        'hour' => 'integer',
        'minute' => 'integer',
        'day_of_week' => 'integer',
        'next_run_at' => 'datetime',
        'last_due_at' => 'datetime',
        'last_enqueued_at' => 'datetime',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
    ];
}
