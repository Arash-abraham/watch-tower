<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class FindingEvidenceResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'finding_id' => (string) ($this->finding_id ?? ''),
            'program_id' => (string) ($this->program_id ?? ''),
            'type' => (string) ($this->type ?? ''),
            'source' => (string) ($this->source ?? 'api'),
            'content' => $this->content ?? null,
            'summary' => $this->summary ?? null,
            'sha256' => $this->sha256 ?? null,
            'sensitivity' => (string) ($this->sensitivity ?? 'normal'),
            'redaction_status' => (string) ($this->redaction_status ?? 'NOT_NEEDED'),
            'redaction_count' => (int) ($this->redaction_count ?? 0),
            'actor' => $this->actor ?? null,
            'collected_at' => $this->collected_at ?? null,
            'created_at' => $this->created_at ?? null,
            'archived_at' => $this->archived_at ?? null,
        ];
    }
}
