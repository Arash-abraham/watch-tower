<?php

namespace App\Support;

use App\Models\ReconAuditLog;
use Carbon\CarbonImmutable;

/** Shared helpers for the Recon Automation API (Module 05). */
final class Recon
{
    /** Conservative built-in defaults — mirrors core/recon/policy_engine.py. */
    public const DEFAULT_POLICY = [
        'policy_id' => 'default',
        'allowed_tools' => ['crtsh', 'subfinder', 'amass', 'findomain', 'gau', 'waybackurls', 'dnsx', 'httpx', 'katana'],
        'allowed_active_tools' => ['dnsx', 'httpx', 'katana'],
        'active_recon_enabled' => true,
        'nuclei_enabled' => false,
        'permitted_template_categories' => ['info-disclosure', 'misconfig', 'tech'],
        'permitted_template_ids' => [],
        'max_requests_per_second' => 2.0,
        'max_concurrency' => 4,
        'max_workflow_duration_seconds' => 1800,
        'max_targets_per_execution' => 200,
        'max_response_bytes' => 1000000,
        'connect_timeout_seconds' => 5,
        'read_timeout_seconds' => 10,
        'redirect_limit' => 5,
        'allowed_ports' => [80, 443, 8080, 8443],
        'excluded_targets' => [],
        'max_retries' => 2,
        'max_runs_per_program_per_hour' => 10,
        'scheduling_restrictions' => ['min_interval_minutes' => 15],
    ];

    /** Reviewed, versioned Nuclei template allowlist (mirrors the Python adapter). */
    public const NUCLEI_APPROVED_TEMPLATES = [
        'tech-detect' => ['category' => 'tech', 'severity' => 'info'],
        'http-missing-security-headers' => ['category' => 'misconfig', 'severity' => 'info'],
        'exposed-git-config' => ['category' => 'info-disclosure', 'severity' => 'low'],
        'exposed-env-file' => ['category' => 'info-disclosure', 'severity' => 'low'],
        'tls-version-deprecated' => ['category' => 'misconfig', 'severity' => 'low'],
    ];

    /** Effective policy: stored document merged over conservative defaults. */
    public static function effectivePolicy(): array
    {
        $stored = \App\Models\ExecutionPolicy::query()->where('policy_id', 'default')->first();
        if (! $stored) {
            return self::DEFAULT_POLICY;
        }
        $policy = self::DEFAULT_POLICY;
        foreach (array_keys(self::DEFAULT_POLICY) as $key) {
            $value = $stored->{$key} ?? null;
            if ($value !== null) {
                $policy[$key] = $value;
            }
        }
        return $policy;
    }

    public static function audit(string $action, ?string $actor, array $fields = []): void
    {
        try {
            $entry = new ReconAuditLog;
            $entry->action = $action;
            $entry->run_id = $fields['run_id'] ?? null;
            $entry->step_id = $fields['step_id'] ?? null;
            $entry->workflow_id = $fields['workflow_id'] ?? null;
            $entry->program_id = $fields['program_id'] ?? null;
            $entry->actor = $actor ?? 'api';
            $entry->target = $fields['target'] ?? null;
            $entry->decision = $fields['decision'] ?? null;
            $entry->details = $fields['details'] ?? new \stdClass();
            $entry->timestamp = CarbonImmutable::now();
            $entry->save();
        } catch (\Throwable $e) {
            // Audit must never break the request.
            \Log::warning('recon audit log failed: '.$e->getMessage());
        }
    }
}
