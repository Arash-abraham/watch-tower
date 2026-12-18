<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FindingRelationshipResource;
use App\Models\Finding;
use App\Models\FindingEvidence;
use App\Models\FindingObservation;
use App\Models\FindingRelationship;
use App\Support\Findings;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Duplicate review: candidates, merge, separate and mark-related.
 *
 * Relationships always reference a canonical pair inside one program, carry
 * actor/reason/timestamp and an append-only history. Merge moves observations
 * and evidence to the canonical finding while recording exactly which ids
 * moved, so separate can restore them without losing provenance.
 */
class FindingRelationshipsController extends Controller
{
    public function duplicates(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'read');

        $variants = Mongo::idVariants((string) $finding->_id);
        $candidates = [];

        $byEndpoint = Finding::query()
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->whereNotIn('_id', $variants)
            ->whereNotIn('status', ['DUPLICATE', 'ARCHIVED'])
            ->where('endpoint', (string) $finding->endpoint)
            ->limit(20)
            ->get();
        foreach ($byEndpoint as $match) {
            $candidates[(string) $match->_id] = ['finding' => $match, 'reason' => 'same_endpoint'];
        }

        $title = (string) $finding->title;
        if ($title !== '') {
            $regex = '/^'.Mongo::regexSafe($title).'$/i';
            $byTitle = Finding::query()
                ->whereIn('program_id', Mongo::idVariants($programId))
                ->whereNotIn('_id', $variants)
                ->whereNotIn('status', ['DUPLICATE', 'ARCHIVED'])
                ->where('title', 'regex', $regex)
                ->limit(20)
                ->get();
            foreach ($byTitle as $match) {
                $key = (string) $match->_id;
                if (! isset($candidates[$key])) {
                    $candidates[$key] = ['finding' => $match, 'reason' => 'same_title'];
                } else {
                    $candidates[$key]['reason'] = 'same_endpoint_and_title';
                }
            }
        }

        $payload = [];
        foreach (array_slice(array_values($candidates), 0, 20) as $candidate) {
            $payload[] = [
                'id' => (string) $candidate['finding']->_id,
                'title' => (string) $candidate['finding']->title,
                'endpoint' => (string) $candidate['finding']->endpoint,
                'status' => (string) $candidate['finding']->status,
                'severity' => $candidate['finding']->severity ?? null,
                'last_observed_at' => $candidate['finding']->last_observed_at ?? null,
                'similarity' => $candidate['reason'],
            ];
        }

        return response()->json(['data' => $payload]);
    }

    public function merge(Request $request, string $id)
    {
        $data = $request->validate([
            'target_id' => ['required', 'string', 'max:64'],
            'reason' => ['required', 'string', 'min:3', 'max:500'],
        ]);

        $duplicate = $this->loadFinding($id);
        $programId = (string) $duplicate->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot merge findings.');

        $canonical = $this->loadFinding($data['target_id']);
        if ((string) $canonical->program_id !== $programId) {
            abort(404, 'Both findings must belong to the same program.');
        }
        $dupId = (string) $duplicate->_id;
        $canonId = (string) $canonical->_id;
        if ($dupId === $canonId) {
            abort(422, 'A finding cannot be merged with itself.');
        }
        if (in_array((string) $duplicate->status, ['DUPLICATE', 'ARCHIVED'], true)
            || $duplicate->merged_into !== null) {
            abort(422, 'Finding is already merged or archived.');
        }
        if ((string) $canonical->status === 'DUPLICATE' || $canonical->merged_into !== null) {
            abort(422, 'Target is itself a duplicate; merge into a canonical finding.');
        }

        $pairKey = $this->pairKey($dupId, $canonId);
        if (FindingRelationship::query()
            ->where('program_id', $programId)->where('pair_key', $pairKey)
            ->where('status', 'ACTIVE')->exists()) {
            abort(409, 'An active relationship already exists for this pair.');
        }

        $dupVariants = Mongo::idVariants($dupId);
        $canonVariants = Mongo::idVariants($canonId);

        $movedObservations = FindingObservation::query()->whereIn('finding_id', $dupVariants)->pluck('_id')
            ->map(fn ($oid) => (string) $oid)->values()->all();
        $movedEvidence = FindingEvidence::query()->whereIn('finding_id', $dupVariants)->pluck('_id')
            ->map(fn ($oid) => (string) $oid)->values()->all();
        if (count($movedObservations) + count($movedEvidence) > Findings::MAX_MERGE_MOVES) {
            abort(422, 'Too many linked documents to merge safely; split the work manually.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        $reason = Findings::stripControl(trim($data['reason']));
        $now = now()->toIso8601String();
        $fromStatus = (string) $duplicate->status;

        $relationship = new FindingRelationship();
        $relationship->forceFill([
            'program_id' => $programId,
            'left_id' => $dupId,
            'right_id' => $canonId,
            'pair_key' => $pairKey,
            'kind' => 'MERGED_INTO',
            'status' => 'ACTIVE',
            'actor' => mb_substr($userId, 0, 128),
            'reason' => mb_substr($reason, 0, 500),
            'history' => [[
                'action' => 'MERGE',
                'actor' => mb_substr($userId, 0, 128),
                'reason' => mb_substr($reason, 0, 500),
                'status_before_merge' => $fromStatus,
                'moved_observation_ids' => $movedObservations,
                'moved_evidence_ids' => $movedEvidence,
                'at' => $now,
            ]],
            'created_at' => $now,
            'updated_at' => $now,
        ]);
        try {
            $relationship->save();
        } catch (\Throwable) {
            abort(409, 'An active relationship already exists for this pair.');
        }

        if ($movedObservations !== []) {
            FindingObservation::query()
                ->whereIn('_id', collect($movedObservations)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                ->update(['$set' => ['finding_id' => $canonId]]);
        }
        if ($movedEvidence !== []) {
            FindingEvidence::query()
                ->whereIn('_id', collect($movedEvidence)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                ->update(['$set' => ['finding_id' => $canonId]]);
        }

        $event = [
            'finding_id' => $dupId,
            'from' => $fromStatus,
            'to' => 'DUPLICATE',
            'actor' => mb_substr($userId, 0, 128),
            'reason' => mb_substr($reason, 0, 500),
            'evidence_ids' => [],
            'created_at' => $now,
        ];
        $affected = Finding::query()
            ->whereIn('_id', $dupVariants)
            ->where('status', $fromStatus)
            ->update([
                '$set' => ['status' => 'DUPLICATE', 'merged_into' => $canonId, 'updated_at' => $now],
                '$push' => ['status_history' => $event],
            ]);
        if (! $affected) {
            // Compensate: undo the document moves and abort the merge.
            if ($movedObservations !== []) {
                FindingObservation::query()
                    ->whereIn('_id', collect($movedObservations)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                    ->update(['$set' => ['finding_id' => $dupId]]);
            }
            if ($movedEvidence !== []) {
                FindingEvidence::query()
                    ->whereIn('_id', collect($movedEvidence)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                    ->update(['$set' => ['finding_id' => $dupId]]);
            }
            FindingRelationship::query()->whereIn('_id', Mongo::idVariants((string) $relationship->_id))->update([
                '$set' => ['status' => 'ABORTED', 'updated_at' => now()->toIso8601String()],
            ]);
            abort(409, 'Finding changed concurrently; reload and retry.');
        }

        Findings::audit($userId, 'FINDING_MERGE', [
            'finding_id' => $dupId,
            'program_id' => $programId,
            'canonical_id' => $canonId,
            'reason' => mb_substr($reason, 0, 500),
            'moved_observations' => count($movedObservations),
            'moved_evidence' => count($movedEvidence),
        ]);

        $fresh = Finding::query()->whereIn('_id', $dupVariants)->first();

        return response()->json([
            'data' => new FindingRelationshipResource($relationship),
            'finding' => new \App\Http\Resources\FindingResource($fresh),
        ], 201);
    }

    public function separate(Request $request, string $id)
    {
        $data = $request->validate([
            'relationship_id' => ['required', 'string', 'max:64'],
            'reason' => ['required', 'string', 'min:3', 'max:500'],
        ]);

        $duplicate = $this->loadFinding($id);
        $programId = (string) $duplicate->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot separate findings.');

        $relationship = FindingRelationship::query()
            ->whereIn('_id', Mongo::idVariants($data['relationship_id']))
            ->where('program_id', $programId)
            ->first();
        if ($relationship === null) {
            abort(404, 'Relationship not found for this program.');
        }
        if ((string) $relationship->kind !== 'MERGED_INTO' || (string) $relationship->status !== 'ACTIVE') {
            abort(422, 'Only an active MERGED_INTO relationship can be separated.');
        }
        $dupId = (string) $duplicate->_id;
        if ((string) $relationship->left_id !== $dupId) {
            abort(422, 'Call separate on the duplicate (left) side of the relationship.');
        }
        $canonId = (string) $relationship->right_id;

        $history = array_values((array) ($relationship->history ?? []));
        $lastMerge = null;
        foreach (array_reverse($history) as $entry) {
            if (($entry['action'] ?? '') === 'MERGE') {
                $lastMerge = $entry;
                break;
            }
        }
        if ($lastMerge === null) {
            abort(422, 'Relationship has no merge record to restore.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        $reason = Findings::stripControl(trim($data['reason']));
        $now = now()->toIso8601String();
        $dupVariants = Mongo::idVariants($dupId);
        $canonVariants = Mongo::idVariants($canonId);

        // Move only what the merge moved, and only if it still sits canonical.
        $movedObs = array_map('strval', (array) ($lastMerge['moved_observation_ids'] ?? []));
        if ($movedObs !== []) {
            FindingObservation::query()
                ->whereIn('_id', collect($movedObs)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                ->whereIn('finding_id', $canonVariants)
                ->update(['$set' => ['finding_id' => $dupId]]);
        }
        $movedEvi = array_map('strval', (array) ($lastMerge['moved_evidence_ids'] ?? []));
        if ($movedEvi !== []) {
            FindingEvidence::query()
                ->whereIn('_id', collect($movedEvi)->flatMap(fn ($v) => Mongo::idVariants($v))->all())
                ->whereIn('finding_id', $canonVariants)
                ->update(['$set' => ['finding_id' => $dupId]]);
        }

        $restoreTo = (string) ($lastMerge['status_before_merge'] ?? 'UNDER_REVIEW');
        if (! array_key_exists($restoreTo, Findings::TRANSITIONS)) {
            $restoreTo = 'UNDER_REVIEW';
        }
        $event = [
            'finding_id' => $dupId,
            'from' => 'DUPLICATE',
            'to' => $restoreTo,
            'actor' => mb_substr($userId, 0, 128),
            'reason' => mb_substr($reason, 0, 500),
            'evidence_ids' => [],
            'created_at' => $now,
        ];
        $affected = Finding::query()
            ->whereIn('_id', $dupVariants)
            ->where('status', 'DUPLICATE')
            ->update([
                '$set' => ['status' => $restoreTo, 'merged_into' => null, 'updated_at' => $now],
                '$push' => ['status_history' => $event],
            ]);
        if (! $affected) {
            abort(409, 'Finding changed concurrently; reload and retry.');
        }

        FindingRelationship::query()->whereIn('_id', Mongo::idVariants((string) $relationship->_id))->update([
            '$set' => ['status' => 'SEPARATED', 'updated_at' => $now],
            '$push' => ['history' => [
                'action' => 'SEPARATE',
                'actor' => mb_substr($userId, 0, 128),
                'reason' => mb_substr($reason, 0, 500),
                'restored_status' => $restoreTo,
                'at' => $now,
            ]],
        ]);

        Findings::audit($userId, 'FINDING_SEPARATE', [
            'finding_id' => $dupId,
            'program_id' => $programId,
            'canonical_id' => $canonId,
            'reason' => mb_substr($reason, 0, 500),
            'restored_observations' => count($movedObs),
            'restored_evidence' => count($movedEvi),
        ]);

        $fresh = Finding::query()->whereIn('_id', $dupVariants)->first();
        $rel = FindingRelationship::query()->whereIn('_id', Mongo::idVariants((string) $relationship->_id))->first();

        return response()->json([
            'data' => new FindingRelationshipResource($rel),
            'finding' => new \App\Http\Resources\FindingResource($fresh),
        ]);
    }

    public function markRelated(Request $request, string $id)
    {
        $data = $request->validate([
            'target_id' => ['required', 'string', 'max:64'],
            'reason' => ['required', 'string', 'min:3', 'max:500'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot relate findings.');

        $other = $this->loadFinding($data['target_id']);
        if ((string) $other->program_id !== $programId) {
            abort(404, 'Both findings must belong to the same program.');
        }
        $leftId = (string) $finding->_id;
        $rightId = (string) $other->_id;
        if ($leftId === $rightId) {
            abort(422, 'A finding cannot be related to itself.');
        }

        $pairKey = $this->pairKey($leftId, $rightId);
        if (FindingRelationship::query()
            ->where('program_id', $programId)->where('pair_key', $pairKey)
            ->where('status', 'ACTIVE')->exists()) {
            abort(409, 'An active relationship already exists for this pair.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        $reason = Findings::stripControl(trim($data['reason']));
        $now = now()->toIso8601String();

        $relationship = new FindingRelationship();
        $relationship->forceFill([
            'program_id' => $programId,
            'left_id' => $leftId,
            'right_id' => $rightId,
            'pair_key' => $pairKey,
            'kind' => 'RELATED',
            'status' => 'ACTIVE',
            'actor' => mb_substr($userId, 0, 128),
            'reason' => mb_substr($reason, 0, 500),
            'history' => [[
                'action' => 'MARK_RELATED',
                'actor' => mb_substr($userId, 0, 128),
                'reason' => mb_substr($reason, 0, 500),
                'at' => $now,
            ]],
            'created_at' => $now,
            'updated_at' => $now,
        ]);
        try {
            $relationship->save();
        } catch (\Throwable) {
            abort(409, 'An active relationship already exists for this pair.');
        }

        Findings::audit($userId, 'FINDING_MARK_RELATED', [
            'finding_id' => $leftId,
            'program_id' => $programId,
            'related_id' => $rightId,
            'reason' => mb_substr($reason, 0, 500),
        ]);

        return response()->json(['data' => new FindingRelationshipResource($relationship)], 201);
    }

    private function loadFinding(string $id): Finding
    {
        $finding = Finding::query()->whereIn('_id', Mongo::idVariants($id))->first();
        if ($finding === null) {
            abort(404);
        }

        return $finding;
    }

    private function pairKey(string $a, string $b): string
    {
        $pair = [$a, $b];
        sort($pair);

        return $pair[0].'|'.$pair[1];
    }
}
