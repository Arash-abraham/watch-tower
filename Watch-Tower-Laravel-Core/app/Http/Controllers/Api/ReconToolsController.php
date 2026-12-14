<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\ReconTool;
use App\Http\Resources\ReconToolResource;

/**
 * Tool adapter health. The actual probing is performed by the Python
 * engine (`recon.py tools --check`, or each health snapshot the engine
 * persists); this endpoint reports the last recorded snapshot and never
 * fakes a probe.
 */
class ReconToolsController extends Controller
{
    private const EXPECTED = [
        ['tool' => 'crtsh', 'operation_type' => 'passive', 'internal' => true],
        ['tool' => 'subfinder', 'operation_type' => 'passive', 'internal' => false],
        ['tool' => 'amass', 'operation_type' => 'passive', 'internal' => false],
        ['tool' => 'findomain', 'operation_type' => 'passive', 'internal' => false],
        ['tool' => 'gau', 'operation_type' => 'passive', 'internal' => false],
        ['tool' => 'waybackurls', 'operation_type' => 'passive', 'internal' => false],
        ['tool' => 'dnsx', 'operation_type' => 'active', 'internal' => false],
        ['tool' => 'httpx', 'operation_type' => 'active', 'internal' => false],
        ['tool' => 'katana', 'operation_type' => 'active', 'internal' => false],
        ['tool' => 'nuclei', 'operation_type' => 'active', 'internal' => false],
    ];

    public function index()
    {
        $snapshots = ReconTool::query()->get()->keyBy('tool');
        $tools = [];
        foreach (self::EXPECTED as $expected) {
            $snapshot = $snapshots->get($expected['tool']);
            $tools[] = [
                'tool' => $expected['tool'],
                'operation_type' => $expected['operation_type'],
                'internal' => $expected['internal'],
                'installed' => $snapshot?->installed ?? false,
                'version' => $snapshot?->version,
                'detail' => $snapshot?->detail ?? 'no health snapshot recorded yet — run recon.py tools --check',
                'last_health_check' => $snapshot?->last_health_check,
            ];
        }

        return response()->json(['data' => ['tools' => $tools]]);
    }

    public function health()
    {
        $snapshots = ReconTool::query()->get();
        $installed = $snapshots->where('installed', true)->count();
        $stale = $snapshots->filter(fn ($tool) => optional($tool->last_health_check)?->lt(now()->subHours(24)) ?? true)->count();

        return response()->json(['data' => [
            'tracked' => $snapshots->count(),
            'installed' => $installed,
            'unavailable' => $snapshots->count() - $installed,
            'stale_snapshots' => $stale,
            'checked_at' => now()->toISOString(),
        ]]);
    }
}
