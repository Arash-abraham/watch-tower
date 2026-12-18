<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingValidationResource extends JsonResource
{
    public function toArray($request): array
    {
        // Python passive records store the state under `status`; API records
        // under `validation_status`. Normalise for the client.
        $status = $this->validation_status ?? $this->status ?? 'UNREVIEWED';

        return [
            'id' => isset($this->_id) ? (string) $this->_id : null,
            'finding_id' => isset($this->finding_id) ? (string) $this->finding_id : null,
            'program_id' => isset($this->program_id) ? (string) $this->program_id : null,
            'validation_status' => (string) $status,
            'method' => (string) ($this->method ?? 'PASSIVE_METADATA'),
            'confidence' => $this->confidence ?? null,
            'breakdown' => $this->breakdown ?? null,
            'missing_evidence' => $this->missing_evidence ?? null,
            'explanation' => (string) ($this->explanation ?? ''),
            'evidence_ids' => array_values((array) ($this->evidence_ids ?? [])),
            'actor' => $this->actor ?? $this->validator ?? null,
            'scope' => $this->scope ?? null,
            'created_at' => $this->created_at ?? $this->validated_at ?? null,
        ];
    }
}
