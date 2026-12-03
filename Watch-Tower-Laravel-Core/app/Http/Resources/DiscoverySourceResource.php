<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class DiscoverySourceResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'provider' => $this->provider,
            'success_count' => (int) ($this->success_count ?? 0),
            'failure_count' => (int) ($this->failure_count ?? 0),
            'last_error' => $this->last_error,
            'last_success_at' => optional($this->last_success_at)->toIso8601String(),
            'last_failure_at' => optional($this->last_failure_at)->toIso8601String(),
        ];
    }
}
