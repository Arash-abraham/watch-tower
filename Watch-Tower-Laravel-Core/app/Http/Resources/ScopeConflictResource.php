<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeConflictResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => (string) $this->program_id,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_name' => $this->program_name,
            'rule_id' => $this->rule_id,
            'value' => $this->value,
            'in_rule' => (object) ($this->in_rule ?? []),
            'out_rule' => (object) ($this->out_rule ?? []),
            'resolved' => (bool) $this->resolved,
            'resolution' => $this->resolution,
            'resolved_by' => $this->resolved_by,
            'first_version' => $this->first_version !== null ? (int) $this->first_version : null,
            'last_version' => $this->last_version !== null ? (int) $this->last_version : null,
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
            'resolved_at' => optional($this->resolved_at)->toIso8601String(),
        ];
    }
}
