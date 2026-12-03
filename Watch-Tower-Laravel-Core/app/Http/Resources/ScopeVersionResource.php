<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** Lightweight snapshot listing (no rule payload). */
class ScopeVersionResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => (string) $this->program_id,
            'version_number' => (int) $this->version_number,
            'normalized_scope_hash' => $this->normalized_scope_hash,
            'rule_count' => (int) ($this->rule_count ?? 0),
            'collection_status' => $this->collection_status,
            'collected_at' => optional($this->collected_at)->toIso8601String(),
        ];
    }
}
