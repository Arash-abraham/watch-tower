"""Fail-closed metadata evidence; raw artifacts remain in their source collection."""
import hashlib
import json

ALLOWED_TYPES = {'status_code', 'header_names', 'researcher_note', 'scanner_reference'}


def prepare(kind, content):
    if kind not in ALLOWED_TYPES:
        raise ValueError('unsupported evidence type')
    # Free text cannot be reliably scrubbed: retain a reference, not a copy.
    if kind in ('researcher_note', 'scanner_reference'):
        raise ValueError('free-text evidence storage is not enabled')
    if kind == 'status_code':
        if isinstance(content, bool) or not isinstance(content, int) or not 100 <= content <= 599:
            raise ValueError('invalid status code')
        safe = content
    else:
        if not isinstance(content, list) or len(content) > 100:
            raise ValueError('invalid header names')
        import re
        if any(not isinstance(h, str) or not re.fullmatch(r'[A-Za-z0-9-]{1,100}', h) for h in content):
            raise ValueError('header names only; values are prohibited')
        safe = sorted(set(h.lower() for h in content))
    digest = hashlib.sha256(json.dumps(safe, sort_keys=True).encode()).hexdigest()
    return {'type': kind, 'content': safe, 'sha256': digest, 'sensitivity': 'RESTRICTED',
            'redaction_status': 'METADATA_ONLY'}
