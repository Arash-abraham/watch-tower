"""Editable, evidence-driven report drafts. Export does not imply readiness."""
import html
import json

SECTIONS = (
    ('summary', 'Summary'), ('affected_asset', 'Affected asset'),
    ('classification', 'Vulnerability classification'), ('description', 'Description'),
    ('preconditions', 'Preconditions'), ('reproduction_steps', 'Reproduction steps'),
    ('expected_behavior', 'Expected behavior'), ('actual_behavior', 'Actual behavior'),
    ('impact', 'Security impact'), ('evidence', 'Evidence'),
    ('remediation', 'Remediation'), ('references', 'References'),
)
MAX_FIELD = 10000


def draft(fields, *, reproduction_verified=False):
    if not isinstance(fields, dict):
        raise ValueError('report fields must be an object')
    names = {'title'} | {key for key, _ in SECTIONS}
    if set(fields) - names:
        raise ValueError('unknown report field')
    if not isinstance(reproduction_verified, bool):
        raise ValueError('verification flag must be boolean')
    clean = {}
    for key in names:
        value = fields.get(key, '')
        if not isinstance(value, str) or len(value) > MAX_FIELD:
            raise ValueError('invalid or oversized report field')
        clean[key] = value.strip()
    return {'fields': clean, 'reproduction_verified': reproduction_verified,
            'warnings': [label for key, label in SECTIONS if not clean[key]] +
                        ([] if reproduction_verified else ['Reproduction steps are not researcher-verified']),
            'status': 'DRAFT'}


def export(report, format):
    data = draft(report.get('fields'), reproduction_verified=report.get('reproduction_verified', False))
    fields = data['fields']
    title = fields['title'] or '[Title not provided]'
    if format == 'json':
        return json.dumps(data, ensure_ascii=False, indent=2)
    if format not in ('markdown', 'html'):
        raise ValueError('unsupported report format')
    sections = []
    for key, label in SECTIONS:
        text = fields[key] or '[Not provided — unverified]'
        if key == 'reproduction_steps' and not data['reproduction_verified']:
            text = '[Not researcher-verified] ' + text
        sections.append((label, text))
    if format == 'html':
        # Escaping all content, including title, avoids rendering untrusted HTML.
        return '<!doctype html><meta charset="utf-8"><title>' + html.escape(title) + '</title><h1>' + html.escape(title) + '</h1>' + ''.join(
            '<h2>' + html.escape(label) + '</h2><pre>' + html.escape(text) + '</pre>' for label, text in sections)
    # Escape embedded HTML in Markdown; no raw HTML should survive export.
    return '# ' + html.escape(title) + '\n\n' + ''.join('## ' + label + '\n\n' + html.escape(text) + '\n\n' for label, text in sections)
