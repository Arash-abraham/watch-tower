"""Idempotent ingestion and explicit lifecycle for passive observations."""
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from urllib.parse import unquote, urlsplit

from core.diff import utcnow
from core.findings import normalizer, store, validation
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.rules import parse_program_rules


def _id_variants(value):
    out = [value]
    if isinstance(value, str) and ObjectId.is_valid(value):
        out.append(ObjectId(value))
    return out


def scope_for(db, program_id, url):
    program = db['programs'].find_one({'_id': {'$in': _id_variants(program_id)}})
    if not program or not program.get('active', False):
        return {'scope_status': 'UNKNOWN', 'reason': 'program missing or inactive'}
    try:
        result = ScopeEvaluator(parse_program_rules(program), program_id=program['_id']).evaluate(url, 'URL')
        if result['scope_status'] == 'IN_SCOPE' and result.get('rule_type') == 'URL':
            # The shared evaluator matches URL host/path but not scheme or port,
            # and its raw prefix matching is broader than path segment boundaries.
            target = urlsplit(url)
            rule = urlsplit(result['matching_rule']['value'])
            target_path, rule_path = target.path or '/', rule.path or '/'
            unsafe_path = unquote(target_path) != target_path or any(
                part in ('.', '..') for part in target_path.split('/'))
            target_port = target.port or (443 if target.scheme == 'https' else 80)
            rule_port = rule.port or (443 if rule.scheme == 'https' else 80)
            path_ok = rule_path.endswith('/') and target_path.startswith(rule_path) or \
                target_path == rule_path or target_path.startswith(rule_path + '/')
            if unsafe_path or target.scheme != rule.scheme or target_port != rule_port or not path_ok:
                return {'scope_status': 'UNKNOWN', 'reason': 'URL scheme, port or path requires manual scope review',
                        'evaluated_at': result['evaluated_at']}
        return {'scope_status': result['scope_status'], 'reason': result['reason'],
                'evaluated_at': result['evaluated_at']}
    except (KeyError, TypeError, ValueError):
        return {'scope_status': 'UNKNOWN', 'reason': 'scope could not be evaluated'}


def ingest(db, raw, *, source_collection=None, source_record_id=None):
    """Reference original records, never copy raw payloads. Same source ID is idempotent."""
    row = normalizer.normalize(raw)
    store.ensure_indexes(db)
    old = db[store.OBSERVATIONS].find_one({'source_type': row['source_type'], 'source_id': row['source_id']})
    if old:
        if old['fingerprint'] != row['fingerprint']:
            raise ValueError('source identity reused for a different observation')
        return {'finding_id': old['finding_id'], 'created': False}
    if row['asset_id']:
        asset = db['assets'].find_one({'_id': {'$in': _id_variants(row['asset_id'])}})
        if not asset or not any(str(pid) == row['program_id'] for pid in asset.get('program_ids', [])):
            raise ValueError('asset is not associated with this program')
    scope = scope_for(db, row['program_id'], row['endpoint'])
    now = utcnow()
    finding = {'fingerprint': row['fingerprint'], 'program_id': row['program_id'], 'asset_id': row['asset_id'],
               'endpoint': row['endpoint'], 'category': row['category'], 'title': row['title'],
               'status': 'NEW', 'severity': None, 'validation_status': 'UNREVIEWED',
               'scope': scope, 'first_observed_at': now}
    try:
        result = db[store.FINDINGS].update_one({'fingerprint': row['fingerprint']},
            {'$setOnInsert': finding, '$max': {'last_observed_at': now}}, upsert=True)
    except DuplicateKeyError:
        result = None
    existing = db[store.FINDINGS].find_one({'fingerprint': row['fingerprint']})
    row.update({'finding_id': existing['_id'], 'observed_at': now, 'created_at': now,
                'source_collection': source_collection, 'source_record_id': source_record_id, 'scope': scope})
    try:
        db[store.OBSERVATIONS].insert_one(row)
    except DuplicateKeyError:
        old = db[store.OBSERVATIONS].find_one({'source_type': row['source_type'], 'source_id': row['source_id']})
        if old is None or old['fingerprint'] != row['fingerprint']:
            raise ValueError('source identity reused for a different observation') from None
        return {'finding_id': old['finding_id'], 'created': False}
    created = bool(result and result.upserted_id)
    if created:
        # Best-effort outbox write; a notification problem never fails ingest.
        try:
            from core.findings import notifications
            notifications.queue_finding_event(db, 'finding_created', existing)
        except Exception:  # noqa: BLE001
            pass
    return {'finding_id': existing['_id'], 'created': created}


TRANSITIONS = {
    'NEW': {'NEEDS_TRIAGE', 'ARCHIVED'},
    'NEEDS_TRIAGE': {'UNDER_REVIEW', 'FALSE_POSITIVE', 'DUPLICATE', 'ARCHIVED'},
    'UNDER_REVIEW': {'AWAITING_EVIDENCE', 'REQUIRES_MANUAL_VALIDATION', 'VALIDATED', 'FALSE_POSITIVE', 'DUPLICATE', 'INFORMATIVE'},
    'AWAITING_EVIDENCE': {'UNDER_REVIEW', 'ARCHIVED'},
    'REQUIRES_MANUAL_VALIDATION': {'UNDER_REVIEW', 'VALIDATED', 'FALSE_POSITIVE'},
    'VALIDATED': {'REPORT_READY', 'UNDER_REVIEW', 'FALSE_POSITIVE'},
    'REPORT_READY': {'SUBMITTED', 'UNDER_REVIEW'},
    'SUBMITTED': {'ACCEPTED', 'DUPLICATE', 'INFORMATIVE', 'REJECTED'},
    'ACCEPTED': {'RESOLVED'}, 'RESOLVED': {'REOPENED', 'ARCHIVED'},
    'REOPENED': {'UNDER_REVIEW', 'RESOLVED'}, 'DUPLICATE': {'UNDER_REVIEW', 'ARCHIVED'},
    'INFORMATIVE': {'UNDER_REVIEW', 'ARCHIVED'}, 'REJECTED': {'UNDER_REVIEW', 'ARCHIVED'},
    'FALSE_POSITIVE': {'UNDER_REVIEW', 'ARCHIVED'}, 'ARCHIVED': {'REOPENED'},
}


def transition(db, finding_id, to_status, *, actor, reason, evidence_ids=()):
    if not actor or not reason or not isinstance(actor, str) or not isinstance(reason, str):
        raise ValueError('actor and reason are required')
    finding = db[store.FINDINGS].find_one({'_id': finding_id})
    if not finding:
        raise ValueError('finding not found')
    previous = finding['status']
    if to_status not in TRANSITIONS.get(previous, set()):
        raise ValueError('invalid transition')
    # This foundation does not yet implement authorized researcher confirmation.
    if to_status in {'VALIDATED', 'REPORT_READY', 'SUBMITTED', 'ACCEPTED'}:
        raise ValueError('researcher confirmation and authorized report workflow not yet implemented')
    now = utcnow()
    event = {'finding_id': finding_id, 'from': previous, 'to': to_status, 'actor': actor[:128],
             'reason': reason[:500], 'evidence_ids': list(evidence_ids), 'created_at': now}
    # Atomic status+embedded history ensures the authoritative history cannot be lost.
    update = db[store.FINDINGS].update_one({'_id': finding_id, 'status': previous},
        {'$set': {'status': to_status}, '$push': {'status_history': event}})
    if not update.modified_count:
        raise ValueError('concurrent transition; reload and retry')
    return event


def passive_validation(db, finding_id):
    finding = db[store.FINDINGS].find_one({'_id': finding_id})
    if not finding:
        raise ValueError('finding not found')
    observation = db[store.OBSERVATIONS].find_one({'finding_id': finding_id}) or {}
    evidence = list(db[store.EVIDENCE].find({'finding_id': finding_id}))
    scope = scope_for(db, finding['program_id'], finding['endpoint'])
    result = validation.assess(observation, evidence, scope, now=utcnow())
    result.update({'finding_id': finding_id, 'created_at': utcnow(), 'scope': scope})
    db[store.VALIDATIONS].insert_one(result)
    return result


def add_metadata_evidence(db, finding_id, *, kind, content, actor):
    from core.findings.evidence import prepare
    if not actor or not isinstance(actor, str):
        raise ValueError('actor required')
    if not db[store.FINDINGS].find_one({'_id': finding_id}):
        raise ValueError('finding not found')
    item = prepare(kind, content)
    item.update({'finding_id': finding_id, 'source': 'researcher', 'actor': actor[:128],
                 'collected_at': utcnow(), 'created_at': utcnow()})
    result = db[store.EVIDENCE].insert_one(item)
    item['_id'] = result.inserted_id
    return item
