"""Explicit, opt-in imports of other modules' records into findings.

Every import is explicit (one id at a time), idempotent on the source id and
conservative: a change or recommendation is an observation, never a verdict.
The raw source document stays in its own collection; only provenance
references and normalized metadata are stored.
"""
import re

from core.findings.manager import ingest
from core.recon.models import ARTIFACT_SAFE_CHECK_FINDINGS

_HTTP_URL = re.compile(r'https?://[^\s"\'<>]+', re.I)


def _first_http_url(*values):
    """Find the first http(s) URL anywhere inside nested strings/dicts/lists."""
    for value in values:
        if isinstance(value, str):
            match = _HTTP_URL.search(value)
            if match:
                return match.group(0)
        elif isinstance(value, dict):
            found = _first_http_url(*value.values())
            if found:
                return found
        elif isinstance(value, (list, tuple)):
            found = _first_http_url(*value)
            if found:
                return found
    return None


def import_recon_artifact(db, artifact_id):
    """Module 5 ``safe_check_findings`` artifact -> passive observations."""
    artifact = db['workflow_artifacts'].find_one({'_id': artifact_id})
    if not artifact or artifact.get('artifact_type') != ARTIFACT_SAFE_CHECK_FINDINGS:
        raise ValueError('not a safe-check findings artifact')
    if not artifact.get('program_id'):
        raise ValueError('artifact has no program')
    results, errors = [], []
    for index, record in enumerate(artifact.get('records') or []):
        if not isinstance(record, dict):
            errors.append({'index': index, 'error': 'invalid record'})
            continue
        try:
            results.append(ingest(db, {
                'source_type': 'module5', 'source_id': f'{artifact_id}:{index}',
                'program_id': str(artifact['program_id']), 'target': record.get('url'),
                'category': 'OTHER', 'title': record.get('name') or 'Scanner observation',
                'rule_id': record.get('template_id') or record.get('id'),
                'raw_severity': record.get('severity'),
            }, source_collection='workflow_artifacts', source_record_id=str(artifact_id)))
        except ValueError as exc:
            errors.append({'index': index, 'error': str(exc)})
    return {'results': results, 'errors': errors, 'source_truncated': bool(artifact.get('truncated'))}


def import_intelligence_event(db, event_id):
    """Module 4 canonical intelligence event -> one passive observation.

    Only events that carry an HTTP(S) endpoint can be observed; everything
    else is rejected. The observation lands as category OTHER / status NEW /
    UNREVIEWED — correlation is never a vulnerability claim.
    """
    event = db['intelligence_events'].find_one({'_id': event_id})
    if not event:
        raise ValueError('intelligence event not found')
    program_id = str(event.get('program_id') or '')
    if not program_id:
        raise ValueError('event has no program')
    endpoint = _first_http_url(
        event.get('evidence'), event.get('new_value'),
        event.get('previous_value'), event.get('metadata'),
    )
    if not endpoint:
        raise ValueError('event has no HTTP endpoint to observe')

    claim = event.get('scope_status_at_event')
    if claim not in (None, 'IN_SCOPE', 'OUT_OF_SCOPE', 'UNKNOWN', 'CONFLICT'):
        claim = None

    result = ingest(db, {
        'source_type': 'module4',
        'source_id': str(event['_id']),
        'program_id': program_id,
        'asset_id': str(event.get('asset_id') or '') or None,
        'target': endpoint,
        'category': 'OTHER',
        'title': str(event.get('event_type') or 'Intelligence event')[:200],
        'rule_id': None,
        'scope_status': claim,
    }, source_collection='intelligence_events', source_record_id=str(event['_id']))
    return result


def import_research_recommendation(db, recommendation_id):
    """Module 6 research recommendation -> one passive observation.

    Recommendations are research leads: the import only records where the
    lead points (first HTTP endpoint found in its evidence), with no
    severity and no confirmation.
    """
    rec = db['research_recommendations'].find_one({'_id': recommendation_id})
    if not rec:
        raise ValueError('recommendation not found')
    program_id = str(rec.get('program_id') or '')
    if not program_id:
        raise ValueError('recommendation has no program')
    endpoint = _first_http_url(
        rec.get('url'), rec.get('target'), rec.get('evidence'),
        rec.get('explanation'), rec.get('recommended_next_action'),
    )
    if not endpoint:
        raise ValueError('recommendation has no HTTP endpoint to observe')

    result = ingest(db, {
        'source_type': 'module6',
        'source_id': str(rec['_id']),
        'program_id': program_id,
        'asset_id': str(rec.get('asset_id') or '') or None,
        'target': endpoint,
        'category': 'OTHER',
        'title': str(rec.get('title') or 'Research recommendation')[:200],
        'rule_id': None,
    }, source_collection='research_recommendations', source_record_id=str(rec['_id']))
    return result
