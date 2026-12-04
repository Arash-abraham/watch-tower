<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\WorkflowRun;
use App\Support\Recon;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/**
 * Global emergency stop. Mirrors the Python engine semantics:
 * engaging flips recon_control._id=global and cancels queued/running
 * runs; the engine's own claim path refuses new work while engaged and
 * sends SIGTERM to tracked tool processes (best effort, Python side).
 */
class ReconKillSwitchController extends Controller
{
    private const COLLECTION = 'recon_control';

    /** Normalize BSON UTCDateTime / DateTimeInterface / scalars to ISO strings. */
    private function isoOrNull($value): ?string
    {
        if ($value === null) {
            return null;
        }
        if ($value instanceof \DateTimeInterface) {
            return $value->format(\DateTimeInterface::ATOM);
        }
        if (is_object($value) && method_exists($value, 'toDateTime')) {
            try {
                return $value->toDateTime()->format(\DateTimeInterface::ATOM);
            } catch (\Throwable) {
                return null;
            }
        }
        if (is_object($value) && method_exists($value, 'toDateTimeImmutable')) {
            try {
                return $value->toDateTimeImmutable()->format(\DateTimeInterface::ATOM);
            } catch (\Throwable) {
                return null;
            }
        }

        return is_scalar($value) ? (string) $value : null;
    }

    public function show()
    {
        $doc = DB::connection('mongodb')->getMongoDB()->selectCollection(self::COLLECTION)->findOne(['_id' => 'global']) ?: [];

        return response()->json(['data' => [
            'kill_switch' => (bool) ($doc['kill_switch'] ?? false),
            'engaged_at' => $this->isoOrNull($doc['engaged_at'] ?? null),
            'engaged_by' => $doc['engaged_by'] ?? null,
            'reason' => $doc['reason'] ?? null,
            'disengaged_at' => $this->isoOrNull($doc['disengaged_at'] ?? null),
            'disengaged_by' => $doc['disengaged_by'] ?? null,
        ]]);
    }

    public function engage(Request $request)
    {
        $payload = $request->validate([
            'reason' => ['nullable', 'string', 'max:500'],
            'actor' => ['nullable', 'string', 'max:64'],
        ]);
        $reason = $payload['reason'] ?? 'emergency stop via API';
        $actor = $payload['actor'] ?? 'api';
        $now = CarbonImmutable::now();

        DB::connection('mongodb')->getMongoDB()->selectCollection(self::COLLECTION)->updateOne(
            ['_id' => 'global'],
            ['$set' => ['kill_switch' => true, 'engaged_at' => $now, 'engaged_by' => $actor,
                        'reason' => mb_substr($reason, 0, 500)]],
            ['upsert' => true]
        );

        $cancelled = WorkflowRun::query()
            ->whereIn('status', ['PENDING', 'QUEUED', 'RUNNING'])
            ->update([
                'status' => 'CANCELLED',
                'cancel_requested' => true,
                'finished_at' => $now,
                'updated_at' => $now,
                'error_summary' => 'cancelled by kill switch: '.mb_substr($reason, 0, 200),
            ]);

        Recon::audit('KILL_SWITCH', $actor,
            ['decision' => 'ENGAGED', 'details' => ['reason' => $reason, 'runs_cancelled' => $cancelled]]);

        return response()->json(['data' => ['kill_switch' => true, 'runs_cancelled' => $cancelled,
                                              'pids_signalled' => 'pending python engine pass (best effort)']]);
    }

    public function disengage(Request $request)
    {
        $actor = $request->input('actor', 'api');
        DB::connection('mongodb')->getMongoDB()->selectCollection(self::COLLECTION)->updateOne(
            ['_id' => 'global'],
            ['$set' => ['kill_switch' => false,
                        'disengaged_at' => CarbonImmutable::now(),
                        'disengaged_by' => mb_substr((string) $actor, 0, 64)]],
            ['upsert' => true]
        );
        Recon::audit('KILL_SWITCH', $actor, ['decision' => 'DISENGAGED']);

        return response()->json(['data' => ['kill_switch' => false]]);
    }
}
