<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyAdvisoryResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'source' => $this->source,
            'advisory_id' => $this->advisory_id,
            'technology' => $this->technology,
            'summary' => $this->summary,
            'severity' => $this->severity,
            'affected' => $this->affected ?? [],
            'url' => $this->url,
            'published_at' => $this->published_at,
            'fetched_at' => optional($this->fetched_at)->toIso8601String(),
        ];
    }
}
