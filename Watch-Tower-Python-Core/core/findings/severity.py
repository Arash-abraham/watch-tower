"""Severity metadata is independent of observation confidence."""
import re

LEVELS = {'INFORMATIONAL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'}
CWE = re.compile(r'^CWE-[1-9][0-9]{0,6}$')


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
    # Do not claim a CVSS score until the complete version-specific vector has
    # been validated and computed by a compatible CVSS implementation.
    if cvss_vector is not None or cvss_score is not None:
        raise ValueError('CVSS validation and calculation are not available')
    return {'raw_severity': raw_severity, 'researcher_severity': researcher_severity,
            'rationale': rationale, 'cwe': cwe, 'cvss_vector': None, 'cvss_score': None}
