<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class WorkflowArtifactResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'run_id' => $this->run_id ? (string) $this->run_id : null,
            'step_id' => $this->step_id,
            'workflow_id' => $this->workflow_id ? (string) $this->workflow_id : null,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'artifact_type' => $this->artifact_type,
            'name' => $this->name,
            'record_count' => (int) ($this->record_count ?? 0),
            'stored_records' => (int) ($this->stored_records ?? 0),
            'truncated' => (bool) ($this->truncated ?? false),
            'records' => $this->records ?? [],
            'created_at' => $this->created_at,
        ];
    }
}
