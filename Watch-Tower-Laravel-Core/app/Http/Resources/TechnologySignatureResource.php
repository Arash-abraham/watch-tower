<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologySignatureResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'signature_id' => $this->signature_id,
            'technology' => $this->technology,
            'category' => $this->category,
            'match_type' => $this->match_type,
            'pattern' => $this->pattern,
            'confidence_weight' => (float) ($this->confidence_weight ?? 0),
            'version_extraction' => $this->version_extraction,
            'evidence_description' => $this->evidence_description,
            'false_positive_notes' => $this->false_positive_notes,
            'enabled' => (bool) ($this->enabled ?? false),
            'version' => $this->version,
        ];
    }
}
