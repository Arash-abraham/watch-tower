<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class ReconAuditLogResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'action' => $this->action,
            'run_id' => $this->run_id ? (string) $this->run_id : null,
            'step_id' => $this->step_id,
            'workflow_id' => $this->workflow_id ? (string) $this->workflow_id : null,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'actor' => $this->actor,
            'target' => $this->target,
            'decision' => $this->decision,
            'details' => $this->details ?? new \stdClass(),
            'timestamp' => $this->timestamp,
        ];
    }
}
