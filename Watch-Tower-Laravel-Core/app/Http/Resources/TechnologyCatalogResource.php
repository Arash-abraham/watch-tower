<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyCatalogResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'name' => $this->name,
            'display_name' => $this->display_name,
            'category' => $this->category,
            'versions_seen' => $this->versions_seen ?? [],
            'first_observed' => optional($this->first_observed)->toIso8601String(),
            'last_observed' => optional($this->last_observed)->toIso8601String(),
        ];
    }
}
