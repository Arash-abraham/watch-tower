<?php

namespace App\Support;

/**
 * Conservative scope evaluation over the normalized rules of one
 * snapshot — a faithful PHP mirror of the authoritative Python
 * evaluator (core/scope_intelligence/evaluator.py):
 *
 *  - EXACT_DOMAIN matches that hostname only, never subdomains;
 *  - WILDCARD_DOMAIN (*.example.com) matches strict subdomains only,
 *    never the apex;
 *  - IP_ADDRESS exact match, CIDR_RANGE network membership;
 *  - URL: host match for hostname assets, host + path prefix for URLs;
 *  - exclusions win by specificity; equal specificity => CONFLICT;
 *  - no match at all => UNKNOWN. Never IN_SCOPE on ambiguity.
 *
 * Any change to the matching semantics must be made in the Python
 * evaluator first and mirrored here.
 */
final class ScopeMatcher
{
    /** @param array<int, array<string, mixed>> $rules */
    public function __construct(
        private readonly array $rules,
        private readonly ?int $versionNumber = null,
    ) {
    }

    /** @param array<string, mixed> $snapshot */
    public static function fromSnapshot(array $snapshot): self
    {
        return new self(
            array_values((array) ($snapshot['normalized_scope'] ?? [])),
            isset($snapshot['version_number']) ? (int) $snapshot['version_number'] : null,
        );
    }

    /** @return array<string, mixed> */
    public function evaluate(string $asset, string $assetType = 'SUBDOMAIN'): array
    {
        $result = [
            'asset' => $asset,
            'asset_type' => $assetType,
            'scope_status' => 'UNKNOWN',
            'matching_rule' => null,
            'excluding_rule' => null,
            'reason' => 'no scope rule matches this asset',
            'scope_version' => $this->versionNumber,
        ];

        $normalized = $this->normalizeAsset($asset, $assetType);
        if ($normalized === null) {
            $result['reason'] = 'asset value could not be normalized';

            return $result;
        }

        $inHit = null;
        $outHit = null;
        foreach ($this->rules as $rule) {
            $rule = (array) $rule;
            if (! ($rule['valid'] ?? true)) {
                continue;
            }
            if (! $this->ruleMatches($rule, $assetType, $normalized)) {
                continue;
            }
            if (($rule['inclusion'] ?? '') === 'INCLUDE') {
                if ($inHit === null || $this->specificity($rule) > $this->specificity($inHit)) {
                    $inHit = $rule;
                }
            } elseif (($rule['inclusion'] ?? '') === 'EXCLUDE') {
                if ($outHit === null || $this->specificity($rule) > $this->specificity($outHit)) {
                    $outHit = $rule;
                }
            }
        }

        if ($inHit !== null) {
            $result['matching_rule'] = $this->summary($inHit);
        }
        if ($outHit !== null) {
            $result['excluding_rule'] = $this->summary($outHit);
        }

        if ($inHit !== null && $outHit !== null) {
            $inSpec = $this->specificity($inHit);
            $outSpec = $this->specificity($outHit);
            if ($inSpec > $outSpec) {
                $result['scope_status'] = 'IN_SCOPE';
                $result['reason'] = sprintf('inclusion rule %s is more specific than exclusion %s', $inHit['value'], $outHit['value']);
            } elseif ($outSpec > $inSpec) {
                $result['scope_status'] = 'OUT_OF_SCOPE';
                $result['reason'] = sprintf('exclusion rule %s is more specific than inclusion %s', $outHit['value'], $inHit['value']);
            } else {
                $result['scope_status'] = 'CONFLICT';
                $result['reason'] = sprintf('inclusion %s and exclusion %s match with equal specificity — manual review required', $inHit['value'], $outHit['value']);
            }
        } elseif ($inHit !== null) {
            $result['scope_status'] = 'IN_SCOPE';
            $result['reason'] = sprintf('matches inclusion rule %s (%s)', $inHit['value'], $inHit['rule_type']);
        } elseif ($outHit !== null) {
            $result['scope_status'] = 'OUT_OF_SCOPE';
            $result['reason'] = sprintf('matches exclusion rule %s (%s)', $outHit['value'], $outHit['rule_type']);
        }

        return $result;
    }

    private function normalizeAsset(string $asset, string $assetType): ?string
    {
        $value = strtolower(trim($asset));
        if ($value === '') {
            return null;
        }

        if ($assetType === 'IP') {
            return filter_var($value, FILTER_VALIDATE_IP) !== false ? $value : null;
        }

        if ($assetType === 'URL') {
            return str_contains($value, '://') ? $value : null;
        }

        // Hostname types.
        $value = rtrim($value, '.');
        $bare = str_starts_with($value, '*.') ? substr($value, 2) : $value;
        if (! preg_match('/\A([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z0-9-]{2,63}\z/', $bare)) {
            return null;
        }

        return $value;
    }

    /** @param array<string, mixed> $rule */
    private function ruleMatches(array $rule, string $assetType, string $normalized): bool
    {
        $value = (string) ($rule['normalized_value'] ?? '');
        if ($value === '') {
            return false;
        }
        $isHost = in_array($assetType, ['DOMAIN', 'SUBDOMAIN', 'HOSTNAME'], true);

        switch ($rule['rule_type'] ?? '') {
            case 'EXACT_DOMAIN':
                return $isHost && $normalized === $value;

            case 'WILDCARD_DOMAIN':
                if (! $isHost) {
                    return false;
                }
                $base = str_starts_with($value, '*.') ? substr($value, 2) : $value;
                $bare = str_starts_with($normalized, '*.') ? substr($normalized, 2) : $normalized;

                return $bare !== $base && str_ends_with($bare, '.'.$base);

            case 'IP_ADDRESS':
                return $assetType === 'IP' && $normalized === $value;

            case 'CIDR_RANGE':
                return $assetType === 'IP' && self::cidrContains($value, $normalized);

            case 'URL':
            case 'URL_PATTERN':
                if (! str_contains($value, '://')) {
                    return false;
                }
                $ruleParts = parse_url($value);
                if ($ruleParts === false || empty($ruleParts['host'])) {
                    return false;
                }
                $ruleHost = strtolower($ruleParts['host']);
                $rulePath = $ruleParts['path'] ?? '/';
                if ($isHost) {
                    return $normalized === $ruleHost;
                }
                if ($assetType === 'URL') {
                    $assetParts = parse_url($normalized);
                    if ($assetParts === false || empty($assetParts['host'])) {
                        return false;
                    }

                    return strtolower($assetParts['host']) === $ruleHost
                        && str_starts_with($assetParts['path'] ?? '/', $rulePath);
                }

                return false;

            default:
                // Mobile/repo/other rules only match identical strings.
                return $normalized === $value;
        }
    }

    /** @param array<string, mixed> $rule */
    private function specificity(array $rule): array
    {
        $value = (string) ($rule['normalized_value'] ?? '');

        switch ($rule['rule_type'] ?? '') {
            case 'EXACT_DOMAIN':
            case 'IP_ADDRESS':
            case 'URL':
                return [3, strlen($value)];
            case 'CIDR_RANGE':
                $prefix = (int) (explode('/', $value)[1] ?? 0);

                return [2, $prefix];
            case 'WILDCARD_DOMAIN':
                $base = str_starts_with($value, '*.') ? substr($value, 2) : $value;

                return [1, substr_count($base, '.') + 1];
            default:
                return [0, strlen($value)];
        }
    }

    /**
     * @param array<string, mixed> $rule
     * @return array<string, mixed>
     */
    private function summary(array $rule): array
    {
        return [
            'rule_id' => $rule['rule_id'] ?? null,
            'value' => $rule['value'] ?? null,
            'rule_type' => $rule['rule_type'] ?? null,
            'inclusion' => $rule['inclusion'] ?? null,
        ];
    }

    public static function cidrContains(string $cidr, string $ip): bool
    {
        [$network, $prefix] = array_pad(explode('/', $cidr, 2), 2, null);
        if ($network === null || $prefix === null) {
            return false;
        }
        $prefix = (int) $prefix;
        $ipBin = @inet_pton($ip);
        $netBin = @inet_pton($network);
        if ($ipBin === false || $netBin === false || strlen($ipBin) !== strlen($netBin)) {
            return false;
        }

        $bytes = intdiv($prefix, 8);
        $bits = $prefix % 8;
        if ($bytes > 0 && substr($ipBin, 0, $bytes) !== substr($netBin, 0, $bytes)) {
            return false;
        }
        if ($bits === 0) {
            return true;
        }
        $mask = ~((1 << (8 - $bits)) - 1) & 0xFF;

        return ((ord($ipBin[$bytes]) ^ ord($netBin[$bytes])) & $mask) === 0;
    }
}
