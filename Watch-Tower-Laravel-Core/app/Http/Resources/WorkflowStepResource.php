<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class WorkflowStepResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'run_id' => $this->run_id ? (string) $this->run_id : null,
            'step_id' => $this->step_id,
            'step_type' => $this->step_type,
            'name' => $this->name,
            'index' => (int) ($this->index ?? 0),
            'depends_on' => $this->depends_on ?? [],
            'status' => $this->status,
            'input_summary' => $this->input_summary ?? new \stdClass(),
            'output_summary' => $this->output_summary ?? new \stdClass(),
            'retry_count' => (int) ($this->retry_count ?? 0),
            'error' => $this->error,
            'duration_ms' => $this->duration_ms,
            'started_at' => $this->started_at,
            'finished_at' => $this->finished_at,
        ];
    }
}
