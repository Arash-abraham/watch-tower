<?php

namespace App\Support;

use App\Models\FindingAuditLog;
use App\Security\ProgramAccess;
use Illuminate\Http\Request;

/**
 * Shared Module 7 rules: lifecycle table, normalization, redaction and
 * program authorization. The lifecycle table mirrors the authoritative
 * Python implementation (core/findings/manager.py::TRANSITIONS); any
 * change must be made there first and mirrored here.
 */
final class Findings
{
    /** @var array<int, string> */
    public const CATEGORIES = [
        'ACCESS_CONTROL', 'AUTHENTICATION', 'SESSION', 'MISCONFIGURATION',
        'INFORMATION_DISCLOSURE', 'INJECTION', 'XSS', 'CSRF', 'SSRF',
        'FILE_HANDLING', 'BUSINESS_LOGIC', 'API_AUTHORIZATION', 'DATA_EXPOSURE',
        'RATE_LIMIT', 'API_INVENTORY', 'EXPOSED_SERVICE', 'TLS', 'STORAGE',
        'MOBILE', 'CRYPTOGRAPHY', 'COMPONENT', 'OTHER',
    ];

    /** @var array<int, string> */
    public const SEVERITIES = ['INFORMATIONAL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'];

    /** @var array<string, array<int, string>> status => allowed next statuses */
    public const TRANSITIONS = [
        'NEW' => ['NEEDS_TRIAGE', 'ARCHIVED'],
        'NEEDS_TRIAGE' => ['UNDER_REVIEW', 'FALSE_POSITIVE', 'DUPLICATE', 'ARCHIVED'],
        'UNDER_REVIEW' => ['AWAITING_EVIDENCE', 'REQUIRES_MANUAL_VALIDATION', 'VALIDATED', 'FALSE_POSITIVE', 'DUPLICATE', 'INFORMATIVE'],
        'AWAITING_EVIDENCE' => ['UNDER_REVIEW', 'ARCHIVED'],
        'REQUIRES_MANUAL_VALIDATION' => ['UNDER_REVIEW', 'VALIDATED', 'FALSE_POSITIVE'],
        'VALIDATED' => ['REPORT_READY', 'UNDER_REVIEW', 'FALSE_POSITIVE'],
        'REPORT_READY' => ['SUBMITTED', 'UNDER_REVIEW'],
        'SUBMITTED' => ['ACCEPTED', 'DUPLICATE', 'INFORMATIVE', 'REJECTED'],
        'ACCEPTED' => ['RESOLVED'],
        'RESOLVED' => ['REOPENED', 'ARCHIVED'],
        'REOPENED' => ['UNDER_REVIEW', 'RESOLVED'],
        'DUPLICATE' => ['UNDER_REVIEW', 'ARCHIVED'],
        'INFORMATIVE' => ['UNDER_REVIEW', 'ARCHIVED'],
        'REJECTED' => ['UNDER_REVIEW', 'ARCHIVED'],
        'FALSE_POSITIVE' => ['UNDER_REVIEW', 'ARCHIVED'],
        'ARCHIVED' => ['REOPENED'],
    ];

    /** @var array<int, string> */
    public const VALIDATION_STATUSES = [
        'UNREVIEWED', 'EVIDENCE_RECEIVED', 'PRELIMINARY_VALIDATION',
        'REQUIRES_MANUAL_VALIDATION', 'STRONG_EVIDENCE',
        'CONFIRMED_BY_RESEARCHER', 'FALSE_POSITIVE', 'INCONCLUSIVE',
    ];

    /** Validation states that cannot be recorded without evidence attached. */
    public const EVIDENCE_REQUIRED_VALIDATIONS = [
        'EVIDENCE_RECEIVED', 'PRELIMINARY_VALIDATION', 'STRONG_EVIDENCE', 'CONFIRMED_BY_RESEARCHER',
    ];

    /** @var array<int, string> */
    public const EVIDENCE_TYPES = [
        'status_code', 'header_names', 'dns', 'fingerprint', 'scanner_output',
        'researcher_note', 'steps', 'screenshot_ref', 'event',
    ];

    /** Sections that must be present (and researcher-verified) before REPORT_READY. */
    public const REPORT_READY_SECTIONS = [
        'title', 'summary', 'description', 'reproduction_steps',
        'expected_behavior', 'actual_behavior', 'impact',
    ];

    /** Upper bound on documents moved during a merge (keeps separate exact). */
    public const MAX_MERGE_MOVES = 5000;

    /**
     * Accept only HTTP(S); strip userinfo, query and fragment so secrets in
     * the query string are never stored. Mirrors core/findings/normalizer.py.
     *
     * @throws \InvalidArgumentException
     */
    public static function normalizeEndpoint(string $value): string
    {
        $value = trim($value);
        if ($value === '' || strlen($value) > 2048) {
            throw new \InvalidArgumentException('invalid HTTP(S) endpoint');
        }
        $parts = parse_url($value);
        if ($parts === false || isset($parts['user']) || isset($parts['pass'])) {
            throw new \InvalidArgumentException('invalid HTTP(S) endpoint');
        }
        $scheme = strtolower($parts['scheme'] ?? '');
        if (! in_array($scheme, ['http', 'https'], true)) {
            throw new \InvalidArgumentException('invalid HTTP(S) endpoint');
        }
        $host = strtolower($parts['host'] ?? '');
        $isIp = filter_var($host, FILTER_VALIDATE_IP) !== false;
        $isHost = preg_match('/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/', $host) === 1;
        if ($host === '' || (! $isIp && ! $isHost)) {
            throw new \InvalidArgumentException('invalid HTTP(S) endpoint');
        }
        $port = $parts['port'] ?? null;
        $default = $scheme === 'https' ? 443 : 80;
        $authority = $host . ($port !== null && $port !== $default ? ':'.$port : '');
        $path = ($parts['path'] ?? '') !== '' ? $parts['path'] : '/';

        return $scheme.'://'.$authority.$path;
    }

    /**
     * Deterministic observation fingerprint; identical semantics to
     * core/findings/normalizer.py::normalize (identity list + sha256).
     */
    public static function fingerprint(
        string $programId,
        string $assetId,
        string $rawEndpoint,
        string $category,
        ?string $ruleId,
        string $sourceType,
        string $sourceId,
        string $parameter = '',
        string $securityBoundary = '',
    ): string {
        $url = self::normalizeEndpoint($rawEndpoint);
        $query = '';
        $qPos = strpos($rawEndpoint, '?');
        if ($qPos !== false) {
            $query = explode('#', substr($rawEndpoint, $qPos + 1), 2)[0];
        }
        $queryDigest = $query !== '' ? hash('sha256', $query) : '';
        $discriminator = ($ruleId !== null && $ruleId !== '') ? $ruleId : 'source:'.$sourceType.':'.$sourceId;
        $identity = [
            $programId,
            $assetId,
            $url,
            $category,
            $discriminator,
            mb_substr($parameter, 0, 200),
            mb_substr($securityBoundary, 0, 200),
            $queryDigest,
        ];

        // Matches Python json.dumps(identity, ensure_ascii=False, separators=(',', ':')).
        $json = json_encode($identity, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if ($json === false) {
            throw new \InvalidArgumentException('fingerprint input could not be encoded');
        }

        return hash('sha256', $json);
    }

    /**
     * Program authorization for one resource.
     *
     *  - no read grant for the program        -> 404 (do not leak existence)
     *  - read grant, missing target ability   -> 403
     *  - read ability with no grants at all   -> 404 (same as unknown program)
     */
    public static function gate(Request $request, string $programId, string $ability, string $message = ''): void
    {
        $access = app(ProgramAccess::class);
        $user = $request->user();

        if ($ability !== 'read' && ! $access->allows($user, $programId, 'read')) {
            abort(404);
        }
        if (! $access->allows($user, $programId, $ability)) {
            if ($ability === 'read') {
                abort(404);
            }
            abort(403, $message !== '' ? $message : 'Your program role does not allow this operation.');
        }
    }

    /** Best-effort audit entry; never blocks the business operation. */
    public static function audit(?string $actor, string $action, array $context): void
    {
        try {
            $log = new FindingAuditLog();
            $log->forceFill([
                'finding_id' => $context['finding_id'] ?? null,
                'program_id' => $context['program_id'] ?? null,
                'actor' => mb_substr((string) ($actor ?? 'system'), 0, 128),
                'action' => $action,
                'context' => $context,
                'created_at' => now()->toIso8601String(),
            ]);
            $log->save();
        } catch (\Throwable) {
            // Audit is best effort (same policy as the Recon module).
        }
    }

    /** Remove C0/C1 control characters (keeps tab/newline) from untrusted text. */
    public static function stripControl(string $value): string
    {
        return (string) preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/u', '', $value);
    }

    /**
     * Recursively redact secrets from evidence data.
     *
     * @return array{data: array<string, mixed>, redactions: int}
     *
     * @throws \InvalidArgumentException when the payload is oversized
     */
    public static function sanitizeEvidenceData(array $data): array
    {
        $redactions = 0;
        $encoded = json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if ($encoded === false || strlen($encoded) > 8000) {
            throw new \InvalidArgumentException('evidence data exceeds the 8000 byte limit');
        }
        $clean = self::sanitizeNode($data, $redactions, 0);

        return ['data' => $clean, 'redactions' => $redactions];
    }

    private static function sanitizeNode(mixed $node, int &$redactions, int $depth): mixed
    {
        if ($depth > 6) {
            throw new \InvalidArgumentException('evidence data nested too deeply');
        }
        if (is_string($node)) {
            return self::sanitizeString($node, $redactions);
        }
        if (is_array($node)) {
            $out = [];
            $count = 0;
            foreach ($node as $key => $value) {
                if (++$count > 100) {
                    throw new \InvalidArgumentException('evidence data has too many fields');
                }
                if (is_string($key) && preg_match(self::SECRET_KEY_RE, $key) === 1 && ! is_array($value) && ! is_object($value)) {
                    $out[$key] = '[REDACTED]';
                    $redactions++;

                    continue;
                }
                $out[$key] = self::sanitizeNode($value, $redactions, $depth + 1);
            }

            return $out;
        }

        return $node;
    }

    private const SECRET_KEY_RE = '/^(authorization|proxy-authorization|cookie|set-cookie|password|passwd|secret|token|api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|private[_-]?key|session)$/i';

    private const SECRET_VALUE_RE = '/\b(bearer\s+[A-Za-z0-9._~+\/=-]{8,}|basic\s+[A-Za-z0-9+\/=]{8,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S{4,})/i';

    private static function sanitizeString(string $value, int &$redactions): string
    {
        if (strlen($value) > 4000) {
            throw new \InvalidArgumentException('evidence string field exceeds 4000 characters');
        }
        $replaced = preg_replace(self::SECRET_VALUE_RE, '[REDACTED]', $value);
        if (is_string($replaced) && $replaced !== $value) {
            $redactions++;
            $value = $replaced;
        }
        // Strip query/fragment from embedded URLs (tokens live in queries).
        $value = (string) preg_replace_callback(
            '/\bhttps?:\/\/[^\s"\'<>]+/i',
            function (array $m) use (&$redactions): string {
                $stripped = preg_replace('/[?#].*$/', '', $m[0]);
                if ($stripped !== $m[0]) {
                    $redactions++;
                }

                return (string) $stripped;
            },
            $value
        );

        return self::stripControl($value);
    }

    /** Deterministic JSON (recursive key sort) used for evidence digests. */
    public static function canonicalJson(mixed $value): string
    {
        if (is_array($value)) {
            $isList = array_keys($value) === range(0, count($value) - 1);
            if (! $isList) {
                ksort($value);
            }
            $value = array_map([self::class, 'canonicalJson'], $value);
            // Re-encode each element so nested structures serialize identically.
            $parts = [];
            foreach ($value as $key => $item) {
                $parts[] = $isList ? $item : json_encode((string) $key, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES).':'.$item;
            }

            return '['.implode(',', $parts).']';
        }
        if (is_string($value)) {
            return json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) ?: '""';
        }
        if (is_bool($value)) {
            return $value ? 'true' : 'false';
        }
        if ($value === null) {
            return 'null';
        }

        return (string) json_encode($value);
    }

    /** @return array<int, string> */
    public static function allowedNextStatuses(string $status): array
    {
        return self::TRANSITIONS[$status] ?? [];
    }

    /**
     * Report readiness check shared by the transition guard and the UI.
     *
     * @return array{complete: bool, missing: array<int, string>}
     */
    public static function reportCompleteness(array $fields, bool $reproductionVerified): array
    {
        $missing = [];
        foreach (self::REPORT_READY_SECTIONS as $section) {
            if (trim((string) ($fields[$section] ?? '')) === '') {
                $missing[] = $section;
            }
        }
        if (! $reproductionVerified) {
            $missing[] = 'reproduction_verified';
        }

        return ['complete' => $missing === [], 'missing' => $missing];
    }

    /** @return array<int, string> all known statuses */
    public static function statuses(): array
    {
        return array_keys(self::TRANSITIONS);
    }
}
