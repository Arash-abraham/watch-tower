<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class WorkflowScheduleResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'workflow_id' => $this->workflow_id ? (string) $this->workflow_id : null,
            'workflow_key' => $this->workflow_key,
            'workflow_name' => $this->workflow_name,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'owner' => $this->owner,
            'schedule_type' => $this->schedule_type,
            'timezone' => $this->timezone,
            'hour' => $this->hour,
            'minute' => $this->minute,
            'day_of_week' => $this->day_of_week,
            'cron' => $this->cron,
            'enabled' => (bool) $this->enabled,
            'next_run_at' => $this->next_run_at,
            'last_due_at' => $this->last_due_at,
            'last_enqueued_at' => $this->last_enqueued_at,
            'last_run_id' => $this->last_run_id ? (string) $this->last_run_id : null,
            'created_at' => $this->created_at,
            'updated_at' => $this->updated_at,
        ];
    }
}
