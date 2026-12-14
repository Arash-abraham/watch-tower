<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class ProgramIntelligenceProfileResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_name' => $this->program_name,
            'organization' => $this->organization,
            'program_url' => $this->program_url,
            'status' => $this->status,
            'active' => (bool) ($this->active ?? false),
            'visibility' => $this->visibility,
            'min_bounty' => $this->min_bounty,
            'max_bounty' => $this->max_bounty,
            'max_is_advertised_not_expected' => true,
            'currency' => $this->currency,
            'offers_bounties' => $this->offers_bounties,
            'managed' => $this->managed,
            'scope_summary' => (array) ($this->scope_summary ?? []),
            'asset_type_counts' => (array) ($this->asset_type_counts ?? []),
            'reward' => (array) ($this->reward ?? []),
            'policy' => (array) ($this->policy ?? []),
            'conflicts' => (array) ($this->conflicts ?? []),
            'provenance' => (array) ($this->provenance ?? []),
            'last_observed_at' => $this->last_observed_at,
            'analysis_computed_at' => $this->analysis_computed_at,
            'updated_at' => $this->updated_at,
        ];
    }
}
