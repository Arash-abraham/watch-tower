"""Conservative normalization of untrusted observations, without copying secrets."""
import hashlib
import json
from urllib.parse import urlsplit, urlunsplit

from core.asset_intelligence.normalizer import normalize_hostname

SOURCES = {'manual', 'nuclei', 'module4', 'module5', 'module6'}
CATEGORIES = {'ACCESS_CONTROL', 'AUTHENTICATION', 'SESSION', 'MISCONFIGURATION',
              'INFORMATION_DISCLOSURE', 'INJECTION', 'XSS', 'CSRF', 'SSRF',
              'FILE_HANDLING', 'BUSINESS_LOGIC', 'API_AUTHORIZATION', 'DATA_EXPOSURE',
              'RATE_LIMIT', 'API_INVENTORY', 'EXPOSED_SERVICE', 'TLS', 'STORAGE',
              'MOBILE', 'CRYPTOGRAPHY', 'COMPONENT', 'OTHER'}


def endpoint(value):
    """Accept only HTTP(S); remove userinfo, query and fragment to minimize secrets."""
    try:
        p = urlsplit(str(value))
        host = normalize_hostname(p.hostname or '', allow_url=False)
        if p.scheme.lower() not in ('http', 'https') or not host or p.username or p.password:
            raise ValueError('invalid endpoint')
        port = p.port
        authority = host + (f':{port}' if port and port != (443 if p.scheme.lower() == 'https' else 80) else '')
        return urlunsplit((p.scheme.lower(), authority, p.path or '/', '', ''))
    except (ValueError, TypeError):
        raise ValueError('invalid HTTP(S) endpoint') from None


def normalize(raw):
    if not isinstance(raw, dict):
        raise ValueError('observation must be an object')
    source = raw.get('source_type')
    if source not in SOURCES:
        raise ValueError('unknown source')
    for key in ('source_id', 'program_id', 'target', 'title'):
        if not isinstance(raw.get(key), str) or not raw[key].strip() or len(raw[key]) > 512:
            raise ValueError(f'{key} is required and limited to 512 characters')
    category = str(raw.get('category') or 'OTHER').upper()
    if category not in CATEGORIES:
        raise ValueError('unknown category')
    url = endpoint(raw.get('endpoint') or raw['target'])
    # Scanner-provided scope labels are untrusted. Only the evaluator can decide.
    if raw.get('scope_status') not in (None, 'IN_SCOPE', 'OUT_OF_SCOPE', 'UNKNOWN', 'CONFLICT'):
        raise ValueError('invalid scope metadata')
    rule = str(raw.get('rule_id') or '')[:200]
    # Without a rule, never merge independent observations merely on title/category.
    discriminator = rule or f"source:{source}:{raw['source_id']}"
    # Distinguish query variants without retaining query values in plaintext.
    query = urlsplit(str(raw.get('endpoint') or raw['target'])).query
    query_digest = hashlib.sha256(query.encode()).hexdigest() if query else ''
    identity = [raw['program_id'], str(raw.get('asset_id') or ''), url, category,
                discriminator, str(raw.get('parameter') or '')[:200], str(raw.get('security_boundary') or '')[:200], query_digest]
    fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return {'source_type': source, 'source_id': raw['source_id'], 'program_id': raw['program_id'],
            'asset_id': str(raw.get('asset_id') or '') or None, 'target': url, 'endpoint': url,
            'category': category, 'title': str(raw['title'])[:200], 'rule_id': rule or None,
            'raw_severity': str(raw.get('raw_severity') or '')[:30], 'fingerprint': fingerprint,
            'source_scope_claim': raw.get('scope_status'), 'parameter': identity[5],
            'security_boundary': identity[6]}
