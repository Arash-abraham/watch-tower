<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class WorkflowRunResource extends JsonResource
{
    public function toArray($request): array
    {
        $context = (array) ($this->notification_context ?? []);

        return [
            'id' => (string) $this->_id,
            'workflow_id' => $this->workflow_id ? (string) $this->workflow_id : null,
            'workflow_key' => $this->workflow_key,
            'workflow_name' => $this->workflow_name,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'owner' => $this->owner,
            'trigger' => $this->trigger,
            'status' => $this->status,
            'current_step' => $this->current_step,
            'progress' => (float) ($this->progress ?? 0),
            'target_count' => (int) ($this->target_count ?? 0),
            'succeeded_targets' => (int) ($this->succeeded_targets ?? 0),
            'failed_targets' => (int) ($this->failed_targets ?? 0),
            'discovered_assets' => (int) ($this->discovered_assets ?? 0),
            'artifact_count' => (int) ($this->artifact_count ?? 0),
            'duration_seconds' => $this->duration_seconds,
            'error_summary' => $this->error_summary,
            'errors' => $this->errors ?? [],
            'warnings' => $this->warnings ?? [],
            'counters' => $context,
            'scheduled_for' => $this->scheduled_for,
            'cancel_requested' => (bool) ($this->cancel_requested ?? false),
            'pause_requested' => (bool) ($this->pause_requested ?? false),
            'recovery_count' => (int) ($this->recovery_count ?? 0),
            'created_at' => $this->created_at,
            'started_at' => $this->started_at,
            'finished_at' => $this->finished_at,
            'updated_at' => $this->updated_at,
        ];
    }
}
