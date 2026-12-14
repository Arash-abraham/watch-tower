<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyProviderStatusResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'provider' => $this->provider,
            'version' => $this->version,
            'configured' => (bool) ($this->configured ?? false),
            'available' => (bool) ($this->available ?? false),
            'detail' => $this->detail,
            'consecutive_failures' => (int) ($this->consecutive_failures ?? 0),
            'last_run_at' => optional($this->last_run_at)->toIso8601String(),
            'last_success_at' => optional($this->last_success_at)->toIso8601String(),
        ];
    }
}
