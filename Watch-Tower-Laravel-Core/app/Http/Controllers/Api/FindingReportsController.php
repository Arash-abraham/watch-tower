<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FindingReportResource;
use App\Models\Finding;
use App\Models\FindingEvidence;
use App\Models\FindingReport;
use App\Support\Findings;
use App\Support\Mongo;
use App\Support\ReportRenderer;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Versioned report drafts and safe export (Module 7 §11).
 *
 * Versions are immutable: PATCH creates version+1 and rejects a stale
 * `version` with 409 (optimistic locking). Export requires the reviewer
 * role, escapes every field and downloads as an attachment with nosniff.
 * Nothing here submits a report to any platform.
 */
class FindingReportsController extends Controller
{
    public function index(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'read');

        $page = FindingReport::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->orderByDesc('version')
            ->paginate(min(max((int) $request->query('per_page', 25), 1), 100))
            ->withQueryString();

        return FindingReportResource::collection($page);
    }

    public function store(Request $request, string $id)
    {
        $data = $request->validate($this->rules());

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot write reports.');

        $findingVariants = Mongo::idVariants((string) $finding->_id);
        $highest = (int) FindingReport::query()->whereIn('finding_id', $findingVariants)->max('version');
        if ($highest > 0) {
            abort(409, 'A report draft already exists; PATCH the latest version instead.');
        }

        $fields = $this->cleanInput($data['fields'] ?? []);
        $evidenceIds = $this->evidenceIds($findingVariants, $data['evidence_ids'] ?? []);
        $now = now()->toIso8601String();
        $userId = (string) $request->user()->getAuthIdentifier();

        $report = new FindingReport();
        $report->forceFill([
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'version' => 1,
            'fields' => $fields,
            'evidence_ids' => $evidenceIds,
            'reproduction_verified' => (bool) ($data['reproduction_verified'] ?? false),
            'created_by' => $userId,
            'created_at' => $now,
            'updated_at' => $now,
        ]);
        try {
            $report->save();
        } catch (\Throwable) {
            abort(409, 'A report draft already exists; PATCH the latest version instead.');
        }

        Findings::audit($userId, 'REPORT_CREATED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'version' => 1,
        ]);

        return response()->json(['data' => new FindingReportResource($report)], 201);
    }

    public function show(Request $request, string $reportId)
    {
        $report = $this->loadReport($reportId);
        Findings::gate($request, (string) $report->program_id, 'read');

        return response()->json(['data' => new FindingReportResource($report)]);
    }

    public function update(Request $request, string $reportId)
    {
        $data = $request->validate([
            'version' => ['required', 'integer', 'min:1'],
            'fields' => ['sometimes', 'array'],
            'evidence_ids' => ['sometimes', 'array', 'max:50'],
            'evidence_ids.*' => ['string', 'max:64'],
            'reproduction_verified' => ['sometimes', 'boolean'],
        ]);

        $report = $this->loadReport($reportId);
        // Versions are immutable rows; the optimistic-lock check must run
        // against the newest row for this finding, which may be ahead of the
        // id the client first received.
        $latest = FindingReport::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $report->finding_id))
            ->orderByDesc('version')
            ->first();
        if ($latest !== null) {
            $report = $latest;
        }
        $programId = (string) $report->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot write reports.');

        $expected = (int) $data['version'];
        $current = (int) $report->version;
        if ($expected !== $current) {
            return response()->json([
                'message' => 'Report version conflict.',
                'current_version' => $current,
            ], 409);
        }

        $findingVariants = Mongo::idVariants((string) $report->finding_id);
        $oldFields = (array) ($report->fields ?? []);
        $fields = array_key_exists('fields', $data)
            ? $this->cleanInput(array_merge($oldFields, $data['fields']))
            : ReportRenderer::cleanFields($oldFields);
        $evidenceIds = array_key_exists('evidence_ids', $data)
            ? $this->evidenceIds($findingVariants, $data['evidence_ids'])
            : array_values((array) ($report->evidence_ids ?? []));
        $verified = array_key_exists('reproduction_verified', $data)
            ? (bool) $data['reproduction_verified']
            : (bool) ($report->reproduction_verified ?? false);

        $now = now()->toIso8601String();
        $userId = (string) $request->user()->getAuthIdentifier();

        $next = new FindingReport();
        $next->forceFill([
            'finding_id' => (string) $report->finding_id,
            'program_id' => $programId,
            'version' => $current + 1,
            'fields' => $fields,
            'evidence_ids' => $evidenceIds,
            'reproduction_verified' => $verified,
            'created_by' => $userId,
            'created_at' => $now,
            'updated_at' => $now,
        ]);
        try {
            $next->save();
        } catch (\Throwable) {
            // Unique (finding_id, version): another editor won the race.
            $latest = FindingReport::query()->whereIn('finding_id', $findingVariants)->orderByDesc('version')->first();
            abort(409, 'Report version conflict; latest is '.($latest->version ?? '?').' — reload and retry.');
        }

        Findings::audit($userId, 'REPORT_UPDATED', [
            'finding_id' => (string) $report->finding_id,
            'program_id' => $programId,
            'version' => $current + 1,
            'based_on' => $current,
        ]);

        return response()->json(['data' => new FindingReportResource($next)], 201);
    }

    public function export(Request $request, string $reportId)
    {
        $format = (string) $request->query('format', 'markdown');
        if (! in_array($format, ['markdown', 'html', 'json'], true)) {
            abort(422, 'Unsupported export format.');
        }

        $report = $this->loadReport($reportId);
        // Export the newest immutable version for this finding.
        $latest = FindingReport::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $report->finding_id))
            ->orderByDesc('version')
            ->first();
        if ($latest !== null) {
            $report = $latest;
        }
        $programId = (string) $report->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot export reports.');

        $finding = Finding::query()
            ->whereIn('_id', Mongo::idVariants((string) $report->finding_id))
            ->first();
        $fields = ReportRenderer::cleanFields((array) ($report->fields ?? []));
        $verified = (bool) ($report->reproduction_verified ?? false);
        $version = (int) $report->version;

        $context = [];
        if ($finding !== null) {
            $context = [
                'Program' => (string) $finding->program_id,
                'Endpoint' => (string) $finding->endpoint,
                'Finding' => (string) $finding->_id,
                'Status' => (string) $finding->status,
                'Validation' => (string) $finding->validation_status,
            ];
        }

        $exportedAt = now()->toIso8601String();
        $filename = 'watchtower-report-'.(string) $report->_id.'-v'.$version;

        Findings::audit((string) $request->user()->getAuthIdentifier(), 'REPORT_EXPORTED', [
            'finding_id' => (string) $report->finding_id,
            'program_id' => $programId,
            'version' => $version,
            'format' => $format,
        ]);

        if ($format === 'json') {
            $payload = [
                'report' => [
                    'finding_id' => (string) $report->finding_id,
                    'program_id' => $programId,
                    'version' => $version,
                    'fields' => $fields,
                    'evidence_ids' => array_values((array) ($report->evidence_ids ?? [])),
                    'reproduction_verified' => $verified,
                    'warnings' => ReportRenderer::warnings($fields, $verified),
                    'missing_sections' => array_values(array_filter(
                        array_keys(ReportRenderer::SECTIONS),
                        fn ($key) => $fields[$key] === ''
                    )),
                ],
                'finding' => $context,
                'exported_at' => $exportedAt,
                'note' => 'Draft export only. This file is not a submission.',
            ];

            return response()
                ->json($payload, 200, $this->downloadHeaders($filename.'.json', 'application/json; charset=utf-8'));
        }

        $body = $format === 'html'
            ? ReportRenderer::html($fields, $verified, $context)
            : ReportRenderer::markdown($fields, $verified, $context);

        $ext = $format === 'html' ? 'html' : 'md';
        $mime = $format === 'html' ? 'text/html; charset=utf-8' : 'text/markdown; charset=utf-8';

        return response($body, 200, $this->downloadHeaders($filename.'.'.$ext, $mime));
    }

    /** @return array<string, array<int, string>> */
    private function rules(): array
    {
        return [
            'fields' => ['sometimes', 'array'],
            'fields.title' => ['nullable', 'string', 'max:300'],
            'evidence_ids' => ['sometimes', 'array', 'max:50'],
            'evidence_ids.*' => ['string', 'max:64'],
            'reproduction_verified' => ['sometimes', 'boolean'],
        ];
    }

    /**
     * Merge client fields over nothing; unknown names are rejected.
     *
     * @return array<string, string>
     */
    private function cleanInput(array $fields): array
    {
        $known = array_flip(ReportRenderer::FIELD_NAMES);
        foreach ($fields as $key => $value) {
            if (! isset($known[$key])) {
                abort(422, 'Unknown report field: '.$key.'.');
            }
            if (is_string($value) && strlen($value) > ReportRenderer::MAX_FIELD) {
                abort(422, 'Report field '.$key.' exceeds '.ReportRenderer::MAX_FIELD.' bytes.');
            }
            if ($value !== null && ! is_string($value) && ! is_numeric($value) && ! is_bool($value)) {
                abort(422, 'Report field '.$key.' must be a string.');
            }
        }

        return ReportRenderer::cleanFields($fields);
    }

    /**
     * @param array<int, mixed> $findingVariants
     * @param array<int, mixed> $ids
     * @return array<int, string>
     */
    private function evidenceIds(array $findingVariants, array $ids): array
    {
        $ids = array_values(array_unique(array_map('strval', $ids)));
        if ($ids === []) {
            return [];
        }
        $found = FindingEvidence::query()
            ->whereIn('finding_id', $findingVariants)
            ->whereIn('_id', collect($ids)->flatMap(fn ($v) => Mongo::idVariants($v))->unique()->values()->all())
            ->count();
        if ($found !== count($ids)) {
            abort(422, 'Every evidence id must belong to this finding.');
        }

        return $ids;
    }

    private function loadFinding(string $id): Finding
    {
        $finding = Finding::query()->whereIn('_id', Mongo::idVariants($id))->first();
        if ($finding === null) {
            abort(404);
        }

        return $finding;
    }

    private function loadReport(string $reportId): FindingReport
    {
        $report = FindingReport::query()->whereIn('_id', Mongo::idVariants($reportId))->first();
        if ($report === null) {
            abort(404, 'Report not found.');
        }

        return $report;
    }

    /** @return array<string, string> */
    private function downloadHeaders(string $filename, string $mime): array
    {
        return [
            'Content-Type' => $mime,
            'Content-Disposition' => 'attachment; filename="'.$filename.'"',
            'X-Content-Type-Options' => 'nosniff',
            'Cache-Control' => 'no-store',
        ];
    }
}
