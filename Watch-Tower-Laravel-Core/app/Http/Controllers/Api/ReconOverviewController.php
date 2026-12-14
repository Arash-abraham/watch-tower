<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\ReconAuditLog;
use App\Models\ReconTool;
use App\Models\WorkflowArtifact;
use App\Models\WorkflowDefinition;
use App\Models\WorkflowRun;
use App\Models\IntelligenceEvent;
use Illuminate\Support\Facades\DB;
use App\Http\Resources\WorkflowRunResource;

/** Recon overview: counters for the dashboard header (Module 05). */
class ReconOverviewController extends Controller
{
    public function overview()
    {
        $byStatus = [];
        foreach (WorkflowRun::STATUSES as $status) {
            $byStatus[$status] = WorkflowRun::query()->where('status', $status)->count();
        }

        $completed = ($byStatus['COMPLETED'] ?? 0) + ($byStatus['COMPLETED_WITH_WARNINGS'] ?? 0);
        $failed = $byStatus['FAILED'] ?? 0;
        $finished = $completed + $failed;

        $discovered = WorkflowRun::query()->sum('discovered_assets');
        $endpoints = WorkflowArtifact::query()->where('artifact_type', 'endpoints')->sum('record_count');
        $toolsInstalled = ReconTool::query()->where('installed', true)->count();
        $toolsTotal = max(ReconTool::query()->count(), $toolsInstalled);

        $recentRuns = WorkflowRun::query()->orderByDesc('created_at')->limit(10)->get();
        $recentDiscoveries = IntelligenceEvent::query()
            ->where('source_collection', 'workflow_runs')
            ->orderByDesc('occurred_at')
            ->limit(10)
            ->get()
            ->map(fn ($event) => [
                'id' => (string) $event->_id,
                'event_type' => $event->event_type,
                'target' => $event->evidence['target'] ?? null,
                'occurred_at' => $event->occurred_at,
                'program_id' => $event->program_id ? (string) $event->program_id : null,
            ]);

        $killSwitch = DB::connection('mongodb')
            ->getMongoDB()->selectCollection('recon_control')->findOne(['_id' => 'global']);

        return response()->json(['data' => [
            'totals' => [
                'workflows' => WorkflowDefinition::query()->count(),
                'runs' => array_sum($byStatus),
                'active_runs' => ($byStatus['PENDING'] ?? 0) + ($byStatus['QUEUED'] ?? 0)
                    + ($byStatus['RUNNING'] ?? 0) + ($byStatus['PAUSED'] ?? 0),
                'successful_runs' => $completed,
                'failed_runs' => $failed,
                'success_rate' => $finished > 0 ? round($completed / $finished, 4) : null,
                'discovered_assets' => (int) $discovered,
                'discovered_endpoints' => (int) $endpoints,
                'tools_installed' => $toolsInstalled,
                'tools_tracked' => $toolsTotal,
            ],
            'by_status' => $byStatus,
            'kill_switch' => (bool) ($killSwitch['kill_switch'] ?? false),
            'recent_runs' => WorkflowRunResource::collection($recentRuns)->resolve(),
            'recent_discoveries' => $recentDiscoveries,
        ]]);
    }

    public function statistics()
    {
        $byTrigger = [];
        foreach (['MANUAL', 'SCHEDULED', 'EVENT'] as $trigger) {
            $byTrigger[$trigger] = WorkflowRun::query()->where('trigger', $trigger)->count();
        }
        $artifacts = [];
        foreach (WorkflowArtifact::TYPES as $type) {
            $artifacts[$type] = WorkflowArtifact::query()->where('artifact_type', $type)->count();
        }

        return response()->json(['data' => [
            'runs_by_trigger' => $byTrigger,
            'artifacts_by_type' => $artifacts,
            'audit_actions' => ReconAuditLog::query()->count(),
        ]]);
    }
}
