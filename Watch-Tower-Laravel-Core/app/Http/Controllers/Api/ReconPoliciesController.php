<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\ExecutionPolicy;
use App\Support\Recon;
use Illuminate\Http\Request;

/**
 * Execution & safety policy review/override. Administrators may narrow
 * limits but may never widen the built-in hard limits enforced by the
 * Python engine (the engine clamps as well — defense in depth).
 */
class ReconPoliciesController extends Controller
{
    private const EDITABLE_KEYS = [
        'active_recon_enabled' => 'boolean',
        'nuclei_enabled' => 'boolean',
        'permitted_template_ids' => 'list',
        'permitted_template_categories' => 'list',
        'allowed_tools' => 'list',
        'allowed_active_tools' => 'list',
        'max_requests_per_second' => 'number',
        'max_concurrency' => 'integer',
        'max_workflow_duration_seconds' => 'integer',
        'max_targets_per_execution' => 'integer',
        'max_response_bytes' => 'integer',
        'connect_timeout_seconds' => 'integer',
        'read_timeout_seconds' => 'integer',
        'redirect_limit' => 'integer',
        'allowed_ports' => 'ports',
        'excluded_targets' => 'list',
        'max_retries' => 'integer',
        'max_runs_per_program_per_hour' => 'integer',
    ];

    private const NUCLEI_TEMPLATE_IDS = ['tech-detect', 'http-missing-security-headers',
        'exposed-git-config', 'exposed-env-file', 'tls-version-deprecated'];

    public function show()
    {
        $policy = Recon::effectivePolicy();
        $stored = ExecutionPolicy::query()->where('policy_id', 'default')->first();

        return response()->json(['data' => [
            'policy' => $policy,
            'overrides_stored' => (bool) $stored,
            'nuclei_approved_templates' => Recon::NUCLEI_APPROVED_TEMPLATES,
            'warnings' => $this->warnings($policy),
            'updated_at' => $stored?->updated_at,
            'updated_by' => $stored?->updated_by,
        ]]);
    }

    public function update(Request $request)
    {
        $input = $request->all();
        $nucleiBefore = Recon::effectivePolicy()['nuclei_enabled'];
        $updates = [];
        $errors = [];
        foreach ($input as $key => $value) {
            if (! array_key_exists($key, self::EDITABLE_KEYS)) {
                continue; // unknown keys are dropped silently
            }
            $validated = $this->coerce($key, $value);
            if ($validated === null) {
                $errors[] = "invalid value for {$key}";
                continue;
            }
            $updates[$key] = $validated;
        }
        if ($errors) {
            return response()->json(['message' => implode('; ', $errors)], 422);
        }

        $current = Recon::effectivePolicy();
        $merged = array_merge($current, $updates);

        $doc = ExecutionPolicy::query()->firstOrNew(['policy_id' => 'default']);
        foreach (array_keys(self::EDITABLE_KEYS) as $key) {
            $doc->{$key} = $merged[$key];
        }
        $doc->policy_id = 'default';
        $doc->updated_at = now();
        $doc->updated_by = $request->input('actor', 'api');
        $doc->save();

        Recon::audit('POLICY_CHANGED', $request->input('actor', 'api'),
            ['decision' => 'UPDATED', 'details' => ['changed_keys' => array_keys($updates)]]);

        if (! $nucleiBefore && ($merged['nuclei_enabled'] ?? false)) {
            Recon::audit('POLICY_CHANGED', $request->input('actor', 'api'),
                ['decision' => 'NUCLEI_ENABLED',
                 'details' => ['warning' => 'Active template-based checks were enabled explicitly. '
                     .'Only reviewed allowlisted templates can run.']]);
        }

        return response()->json(['data' => ['policy' => Recon::effectivePolicy(),
                                             'warnings' => $this->warnings(Recon::effectivePolicy())]]);
    }

    private function coerce(string $key, $value)
    {
        $type = self::EDITABLE_KEYS[$key];
        switch ($type) {
            case 'boolean':
                return filter_var($value, FILTER_VALIDATE_BOOLEAN, FILTER_NULL_ON_FAILURE);
            case 'integer':
                $int = filter_var($value, FILTER_VALIDATE_INT);
                return ($int === false || $int <= 0) ? null : $int;
            case 'number':
                $num = filter_var($value, FILTER_VALIDATE_FLOAT);
                return ($num === false || $num <= 0) ? null : $num;
            case 'ports':
                if (! is_array($value)) {
                    return null;
                }
                $ports = [];
                foreach ($value as $item) {
                    $port = filter_var($item, FILTER_VALIDATE_INT);
                    if ($port !== false && $port >= 1 && $port <= 65535) {
                        $ports[] = $port;
                    }
                }
                return $ports ?: null;
            case 'list':
                if (! is_array($value)) {
                    return null;
                }
                $list = array_values(array_unique(array_map(
                    fn ($item) => mb_substr((string) $item, 0, 128), $value
                )));
                if ($key === 'permitted_template_ids') {
                    $list = array_values(array_intersect($list, self::NUCLEI_TEMPLATE_IDS));
                }

                return array_slice($list, 0, 500);
        }

        return null;
    }

    private function warnings(array $policy): array
    {
        $warnings = [];
        if (! empty($policy['nuclei_enabled'])) {
            $warnings[] = 'Nuclei is ENABLED. Only reviewed, allowlisted templates may run — '
                .'never intrusive, destructive, DoS, brute-force or state-changing templates.';
            if (empty($policy['permitted_template_ids'])) {
                $warnings[] = 'Nuclei is enabled but no template IDs are permitted — safe_checks will refuse to run.';
            }
        } else {
            $warnings[] = 'Nuclei is disabled (default) — template-based checks cannot run.';
        }
        if (! empty($policy['active_recon_enabled'])) {
            $warnings[] = 'Active reconnaissance is enabled for IN_SCOPE assets only, '
                .'under the configured rate, concurrency and target limits.';
        }

        return $warnings;
    }
}
