"""Explicit, opt-in import of Module 5's bounded safe-check artifact records."""
from core.findings.manager import ingest
from core.recon.models import ARTIFACT_SAFE_CHECK_FINDINGS


def import_recon_artifact(db, artifact_id):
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
