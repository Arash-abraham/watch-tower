<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingResource extends JsonResource
{
    public function toArray($request): array
    {
        $scope = (array) ($this->scope ?? []);

        return [
            'id' => (string) $this->_id,
            'program_id' => (string) ($this->program_id ?? ''),
            'asset_id' => ($this->asset_id !== null && $this->asset_id !== '') ? (string) $this->asset_id : null,
            'endpoint' => (string) ($this->endpoint ?? ''),
            'category' => (string) ($this->category ?? 'OTHER'),
            'title' => (string) ($this->title ?? ''),
            'status' => (string) ($this->status ?? 'NEW'),
            'validation_status' => (string) ($this->validation_status ?? 'UNREVIEWED'),
            'severity' => $this->severity ?? null,
            'severity_rationale' => $this->severity_rationale ?? null,
            'researcher_severity' => $this->researcher_severity ?? null,
            'cwe' => $this->cwe ?? null,
            'raw_severity' => $this->raw_severity ?? null,
            'confidence' => $this->confidence ?? null,
            'scope' => [
                'scope_status' => $scope['scope_status'] ?? 'UNKNOWN',
                'reason' => $scope['reason'] ?? null,
                'evaluated_at' => $scope['evaluated_at'] ?? null,
            ],
            'fingerprint' => $this->fingerprint ?? null,
            'assigned_to' => $this->assigned_to ?? null,
            'assigned_at' => $this->assigned_at ?? null,
            'merged_into' => $this->merged_into ?? null,
            'first_observed_at' => $this->first_observed_at ?? null,
            'last_observed_at' => $this->last_observed_at ?? null,
            'created_at' => $this->created_at ?? null,
            'updated_at' => $this->updated_at ?? null,
        ];
    }
}
