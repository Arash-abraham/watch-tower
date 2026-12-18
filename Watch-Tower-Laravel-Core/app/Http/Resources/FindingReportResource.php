<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingReportResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'finding_id' => (string) ($this->finding_id ?? ''),
            'program_id' => (string) ($this->program_id ?? ''),
            'version' => (int) ($this->version ?? 1),
            'fields' => (array) ($this->fields ?? []),
            'evidence_ids' => array_values((array) ($this->evidence_ids ?? [])),
            'reproduction_verified' => (bool) ($this->reproduction_verified ?? false),
            'created_by' => $this->created_by ?? null,
            'created_at' => $this->created_at ?? null,
            'updated_at' => $this->updated_at ?? null,
        ];
    }
}
