<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FindingEvidenceResource;
use App\Models\Finding;
use App\Models\FindingEvidence;
use App\Support\Findings;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Evidence API (Module 7 §8): explicit type allowlist, secret redaction
 * before persistence, sha256 integrity digest, soft archive on delete.
 * Free-form uploads are not accepted; content stays structured metadata.
 */
class FindingEvidenceController extends Controller
{
    public function index(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'evidence', 'Your program role cannot read evidence.');

        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $page = FindingEvidence::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->whereNull('archived_at')
            ->orderByDesc('created_at')
            ->paginate($perPage)
            ->withQueryString();

        return FindingEvidenceResource::collection($page);
    }

    public function store(Request $request, string $id)
    {
        $data = $request->validate([
            'type' => ['required', Rule::in(Findings::EVIDENCE_TYPES)],
            'content' => ['required', 'array'],
            'summary' => ['nullable', 'string', 'max:500'],
            'sensitivity' => ['nullable', Rule::in(['normal', 'sensitive'])],
            'expires_at' => ['nullable', 'date'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'evidence', 'Your program role cannot add evidence.');

        $content = $this->validateContent($data['type'], $data['content']);
        $summary = $data['summary'] ?? null;

        try {
            $sanitized = Findings::sanitizeEvidenceData($content);
        } catch (\InvalidArgumentException $e) {
            abort(422, $e->getMessage());
        }

        $digest = hash('sha256', Findings::canonicalJson($sanitized['data']));
        $now = now()->toIso8601String();
        $userId = (string) $request->user()->getAuthIdentifier();

        $row = new FindingEvidence();
        $row->forceFill([
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'type' => $data['type'],
            'source' => 'api',
            'content' => $sanitized['data'],
            'summary' => $summary !== null
                ? mb_substr(Findings::stripControl(trim($summary)), 0, 500) : null,
            'sha256' => $digest,
            'sensitivity' => $data['sensitivity'] ?? 'normal',
            'redaction_status' => $sanitized['redactions'] > 0 ? 'APPLIED' : 'NOT_NEEDED',
            'redaction_count' => $sanitized['redactions'],
            'actor' => mb_substr($userId, 0, 128),
            'collected_at' => $now,
            'created_at' => $now,
            'expires_at' => $data['expires_at'] ?? null,
        ]);
        $row->save();

        Findings::audit($userId, 'EVIDENCE_ADDED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'type' => $data['type'],
            'redaction_count' => $sanitized['redactions'],
        ]);

        return response()->json(['data' => new FindingEvidenceResource($row)], 201);
    }

    public function show(Request $request, string $id, string $evidenceId)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'evidence', 'Your program role cannot read evidence.');

        $row = $this->loadEvidence($finding, $evidenceId);

        return response()->json(['data' => new FindingEvidenceResource($row)]);
    }

    /** Soft archive: history-bearing evidence is never physically deleted. */
    public function destroy(Request $request, string $id, string $evidenceId)
    {
        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'evidence', 'Your program role cannot remove evidence.');

        $row = $this->loadEvidence($finding, $evidenceId);
        if ($row->archived_at !== null) {
            return response()->json(['data' => ['id' => (string) $row->_id, 'archived_at' => $row->archived_at]]);
        }

        $now = now()->toIso8601String();
        FindingEvidence::query()->whereIn('_id', Mongo::idVariants((string) $row->_id))->update([
            '$set' => ['archived_at' => $now],
        ]);

        Findings::audit((string) $request->user()->getAuthIdentifier(), 'EVIDENCE_ARCHIVED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'evidence_id' => (string) $row->_id,
        ]);

        return response()->json(['data' => ['id' => (string) $row->_id, 'archived_at' => $now]]);
    }

    private function loadFinding(string $id): Finding
    {
        $finding = Finding::query()->whereIn('_id', Mongo::idVariants($id))->first();
        if ($finding === null) {
            abort(404);
        }

        return $finding;
    }

    private function loadEvidence(Finding $finding, string $evidenceId): FindingEvidence
    {
        $row = FindingEvidence::query()
            ->whereIn('_id', Mongo::idVariants($evidenceId))
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->first();
        if ($row === null) {
            abort(404, 'Evidence not found for this finding.');
        }

        return $row;
    }

    /**
     * Per-type structure validation before redaction.
     *
     * @return array<string, mixed>
     */
    private function validateContent(string $type, array $content): array
    {
        switch ($type) {
            case 'status_code':
                $code = $content['status_code'] ?? null;
                if (! is_int($code) || $code < 100 || $code > 599) {
                    abort(422, 'content.status_code must be an integer between 100 and 599.');
                }

                return ['status_code' => $code];

            case 'header_names':
                $names = $content['header_names'] ?? null;
                if (! is_array($names) || count($names) > 100) {
                    abort(422, 'content.header_names must be a list of at most 100 names.');
                }
                foreach ($names as $name) {
                    if (! is_string($name) || preg_match('/^[A-Za-z0-9-]{1,100}$/', $name) !== 1) {
                        abort(422, 'Header names only; header values are prohibited.');
                    }
                }

                return ['header_names' => array_values(array_unique(array_map('strtolower', $names)))];

            case 'dns':
                $records = $content['records'] ?? null;
                if (! is_array($records) || count($records) > 50) {
                    abort(422, 'content.records must be a list of at most 50 DNS records.');
                }
                foreach ($records as $record) {
                    if (! is_array($record) || ! isset($record['type'], $record['name'], $record['value'])) {
                        abort(422, 'Each DNS record needs type, name and value.');
                    }
                }

                return ['records' => $records];

            case 'fingerprint':
                foreach (array_keys($content) as $key) {
                    if (! in_array($key, ['server', 'technology', 'framework', 'language', 'headers'], true)) {
                        abort(422, 'Unsupported fingerprint field: '.$key.'.');
                    }
                }

                return $content;

            case 'scanner_output':
                foreach (array_keys($content) as $key) {
                    if (! in_array($key, ['tool', 'template_id', 'matched_at', 'matcher_name'], true)) {
                        abort(422, 'Raw scanner payloads are not accepted; reference fields only.');
                    }
                }
                if (! isset($content['tool']) || ! is_string($content['tool'])) {
                    abort(422, 'content.tool is required.');
                }

                return $content;

            case 'researcher_note':
            case 'steps':
                $text = $content['text'] ?? null;
                if (! is_string($text) || trim($text) === '' || strlen($text) > 4000) {
                    abort(422, 'content.text must be a non-empty string of at most 4000 characters.');
                }

                return ['text' => $text];

            case 'screenshot_ref':
                $filename = $content['filename'] ?? null;
                if (! is_string($filename) || preg_match('/^[A-Za-z0-9._-]{1,120}$/', $filename) !== 1) {
                    abort(422, 'content.filename must be a plain server-side name.');
                }
                $sha = $content['sha256'] ?? null;
                if ($sha !== null && (! is_string($sha) || preg_match('/^[0-9a-f]{64}$/', $sha) !== 1)) {
                    abort(422, 'content.sha256 must be a lowercase hex digest.');
                }

                return array_filter(['filename' => $filename, 'sha256' => $sha], fn ($v) => $v !== null);

            case 'event':
                if (! isset($content['name']) || ! is_string($content['name'])) {
                    abort(422, 'content.name is required.');
                }

                return $content;
        }

        abort(422, 'Unsupported evidence type.');
    }
}
