<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class IntelligenceAuditLogResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'incident_id' => $this->incident_id ? (string) $this->incident_id : null,
            'action' => $this->action,
            'actor' => $this->actor,
            'detail' => $this->detail ?? [],
            'created_at' => optional($this->created_at)->toIso8601String(),
        ];
    }
}
