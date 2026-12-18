<?php

namespace App\Support;

/**
 * Escaping report export (Module 7 §11). Mirrors core/findings/report.py:
 * every field is escaped, missing sections are labelled, export never
 * implies readiness and no content is fetched or executed.
 */
final class ReportRenderer
{
    /** @var array<string, string> field => display label (order matters) */
    public const SECTIONS = [
        'summary' => 'Summary',
        'affected_asset' => 'Affected asset',
        'classification' => 'Vulnerability classification',
        'description' => 'Description',
        'preconditions' => 'Preconditions',
        'reproduction_steps' => 'Reproduction steps',
        'expected_behavior' => 'Expected behavior',
        'actual_behavior' => 'Actual behavior',
        'impact' => 'Security impact',
        'evidence' => 'Evidence',
        'remediation' => 'Remediation',
        'references' => 'References',
    ];

    public const MAX_FIELD = 10000;

    public const MISSING_LABEL = '[Not provided — unverified]';

    /** @var array<int, string> */
    public const FIELD_NAMES = ['title', 'affected_asset', 'classification', 'description', 'preconditions',
        'reproduction_steps', 'expected_behavior', 'actual_behavior', 'impact', 'evidence', 'remediation',
        'references', 'summary'];

    /**
     * @param array<string, mixed> $fields
     * @return array<string, string> cleaned fields (all known names, strings)
     */
    public static function cleanFields(array $fields): array
    {
        $clean = [];
        foreach (self::FIELD_NAMES as $name) {
            $value = $fields[$name] ?? '';
            $clean[$name] = is_string($value) ? mb_substr(trim($value), 0, self::MAX_FIELD) : '';
        }

        return $clean;
    }

    /** @param array<string, string> $fields */
    public static function warnings(array $fields, bool $reproductionVerified): array
    {
        $warnings = [];
        foreach (self::SECTIONS as $key => $label) {
            if ($fields[$key] === '') {
                $warnings[] = $label;
            }
        }
        if (! $reproductionVerified) {
            $warnings[] = 'Reproduction steps are not researcher-verified';
        }

        return $warnings;
    }

    /** @param array<string, string> $fields */
    public static function markdown(array $fields, bool $reproductionVerified, array $context = []): string
    {
        $title = $fields['title'] !== '' ? $fields['title'] : '[Title not provided]';
        $out = '# '.self::e($title)."\n\n";
        foreach ($context as $label => $value) {
            $out .= '> '.self::e((string) $label).': '.self::e((string) $value)."\n";
        }
        if ($context !== []) {
            $out .= "\n";
        }
        foreach (self::SECTIONS as $key => $label) {
            $text = $fields[$key] !== '' ? $fields[$key] : self::MISSING_LABEL;
            if ($key === 'reproduction_steps' && ! $reproductionVerified) {
                $text = '[Not researcher-verified] '.$text;
            }
            $out .= '## '.self::e($label)."\n\n".self::e($text)."\n\n";
        }

        return $out;
    }

    /** @param array<string, string> $fields */
    public static function html(array $fields, bool $reproductionVerified, array $context = []): string
    {
        $title = $fields['title'] !== '' ? $fields['title'] : '[Title not provided]';
        $out = '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            .'<title>'.self::e($title).'</title></head><body>'
            .'<h1>'.self::e($title).'</h1>';
        foreach ($context as $label => $value) {
            $out .= '<p><strong>'.self::e((string) $label).':</strong> '.self::e((string) $value).'</p>';
        }
        foreach (self::SECTIONS as $key => $label) {
            $text = $fields[$key] !== '' ? $fields[$key] : self::MISSING_LABEL;
            if ($key === 'reproduction_steps' && ! $reproductionVerified) {
                $text = '[Not researcher-verified] '.$text;
            }
            $out .= '<h2>'.self::e($label).'</h2><pre>'.self::e($text).'</pre>';
        }
        $out .= '</body></html>';

        return $out;
    }

    private static function e(string $value): string
    {
        return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    }
}
