<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeSnapshotResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => (string) $this->program_id,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_name' => $this->program_name,
            'version_number' => (int) $this->version_number,
            'normalized_scope_hash' => $this->normalized_scope_hash,
            'source_hash' => $this->source_hash,
            'rule_count' => (int) ($this->rule_count ?? 0),
            'collection_status' => $this->collection_status,
            'raw_scope' => $this->when($request->boolean('include_raw'), fn () => (object) ($this->raw_scope ?? [])),
            'normalized_scope' => array_values((array) ($this->normalized_scope ?? [])),
            'collected_at' => optional($this->collected_at)->toIso8601String(),
            'created_at' => optional($this->created_at)->toIso8601String(),
        ];
    }
}
