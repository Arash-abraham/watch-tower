"""Severity metadata is independent of observation confidence.

CVSS vectors are validated and scored only through a compatible library
(``cvss``). A vector that the library rejects raises ValueError here; callers
that must tolerate untrusted input should use :func:`parse_cvss`, which
returns ``score=None`` plus an error string instead of raising — never invent
a score from an incomplete or wrong-version vector.
"""
import re

LEVELS = {'INFORMATIONAL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'}
CWE = re.compile(r'^CWE-[1-9][0-9]{0,6}$')


def parse_cvss(vector):
    """Validate and score a CVSS vector with the ``cvss`` library.

    Returns ``{'vector', 'version', 'score', 'error'}`` where exactly one of
    ``score`` (float) or ``error`` (str) is set. Supported: CVSS v2, v3.x
    and v4.0 as implemented by the installed library version.
    """
    if not isinstance(vector, str) or not vector.strip():
        return {'vector': vector, 'version': None, 'score': None,
                'error': 'vector must be a non-empty string'}
    vector = vector.strip()
    try:
        from cvss import CVSS2, CVSS3, CVSS4
    except ImportError:  # pragma: no cover - dependency is declared in requirements
        return {'vector': vector, 'version': None, 'score': None,
                'error': 'cvss library is not installed'}

    try:
        if vector.startswith('CVSS:4'):
            version, score = '4.0', CVSS4(vector).base_score
        elif vector.startswith('CVSS:3'):
            version, score = '3.x', CVSS3(vector).base_score
        elif vector.startswith('CVSS:2'):
            version, score = '2.0', CVSS2(vector).base_score
        else:
            return {'vector': vector, 'version': None, 'score': None,
                    'error': 'vector is missing a CVSS version prefix'}
    except Exception as exc:  # library raises several exception types
        return {'vector': vector, 'version': None, 'score': None,
                'error': f'invalid CVSS vector: {exc}'}

    return {'vector': vector, 'version': version, 'score': float(score), 'error': None}


def assessment(*, raw_severity=None, researcher_severity=None, rationale='', cwe=None,
               cvss_vector=None, cvss_score=None):
    if researcher_severity is not None and researcher_severity not in LEVELS:
        raise ValueError('invalid researcher severity')
    if not isinstance(rationale, str) or len(rationale) > 2000:
        raise ValueError('invalid severity rationale')
    if researcher_severity and not rationale.strip():
        raise ValueError('researcher severity requires rationale')
    if cwe is not None and (not isinstance(cwe, str) or not CWE.fullmatch(cwe)):
        raise ValueError('invalid CWE identifier')
    # A score supplied without (or alongside an invalid) vector is refused:
    # scores are computed, never accepted from untrusted input.
    if cvss_score is not None:
        raise ValueError('cvss_score must be computed from a validated vector')
    cvss = {'vector': None, 'version': None, 'score': None}
    if cvss_vector is not None:
        parsed = parse_cvss(cvss_vector)
        if parsed['error'] is not None:
            raise ValueError(parsed['error'])
        cvss = {'vector': parsed['vector'], 'version': parsed['version'],
                'score': parsed['score']}
    return {'raw_severity': raw_severity, 'researcher_severity': researcher_severity,
            'rationale': rationale, 'cwe': cwe,
            'cvss_vector': cvss['vector'], 'cvss_version': cvss['version'],
            'cvss_score': cvss['score']}
