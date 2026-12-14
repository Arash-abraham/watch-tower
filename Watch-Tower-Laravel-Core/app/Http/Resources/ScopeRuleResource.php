<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeRuleResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => (string) $this->program_id,
            'rule_id' => $this->rule_id,
            'value' => $this->value,
            'normalized_value' => $this->normalized_value,
            'rule_type' => $this->rule_type,
            'inclusion' => $this->inclusion,
            'category' => $this->category,
            'originals' => array_values((array) ($this->originals ?? [])),
            'description' => $this->description,
            'restrictions' => (object) ($this->restrictions ?? []),
            'eligibility' => (object) ($this->eligibility ?? []),
            'valid' => (bool) $this->valid,
            'active' => (bool) $this->active,
            'source' => $this->source,
            'first_version' => $this->first_version !== null ? (int) $this->first_version : null,
            'last_version' => $this->last_version !== null ? (int) $this->last_version : null,
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
