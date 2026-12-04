<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class ReconToolResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'tool' => $this->tool,
            'installed' => (bool) ($this->installed ?? false),
            'version' => $this->version,
            'operation_type' => $this->operation_type,
            'internal' => (bool) ($this->internal ?? false),
            'detail' => $this->detail,
            'last_health_check' => $this->last_health_check,
        ];
    }
}
