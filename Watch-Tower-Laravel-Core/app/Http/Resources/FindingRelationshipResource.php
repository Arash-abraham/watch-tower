<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingRelationshipResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_id' => (string) ($this->program_id ?? ''),
            'left_id' => (string) ($this->left_id ?? ''),
            'right_id' => (string) ($this->right_id ?? ''),
            'kind' => (string) ($this->kind ?? ''),
            'status' => (string) ($this->status ?? ''),
            'actor' => $this->actor ?? null,
            'reason' => $this->reason ?? null,
            'history' => array_values((array) ($this->history ?? [])),
            'created_at' => $this->created_at ?? null,
            'updated_at' => $this->updated_at ?? null,
        ];
    }
}
