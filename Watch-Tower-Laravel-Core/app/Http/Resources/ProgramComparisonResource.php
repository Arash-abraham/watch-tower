<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class ProgramComparisonResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_ids' => array_map('strval', (array) ($this->program_ids ?? [])),
            'rows' => (array) ($this->rows ?? []),
            'created_at' => $this->created_at,
            'created_by' => $this->created_by,
            'disclaimer' => $this->disclaimer,
        ];
    }
}
