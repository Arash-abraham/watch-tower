<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingNoteResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'finding_id' => (string) ($this->finding_id ?? ''),
            'note' => (string) ($this->note ?? ''),
            'actor' => $this->actor ?? null,
            'actor_name' => $this->actor_name ?? null,
            'created_at' => $this->created_at ?? null,
        ];
    }
}
