"""Additive MongoDB collections; unique source identity and finding fingerprints."""
from pymongo import ASCENDING, DESCENDING

OBSERVATIONS = 'finding_observations'
FINDINGS = 'vulnerability_findings'
EVIDENCE = 'finding_evidence'
HISTORY = 'finding_status_history'
VALIDATIONS = 'finding_validation_history'
AUDIT = 'finding_audit_logs'


def ensure_indexes(db):
    db[OBSERVATIONS].create_index([('source_type', ASCENDING), ('source_id', ASCENDING)], unique=True)
    db[FINDINGS].create_index([('fingerprint', ASCENDING)], unique=True)
    for field in ('program_id', 'asset_id', 'endpoint', 'status', 'category', 'severity', 'first_observed_at', 'last_observed_at'):
        db[FINDINGS].create_index([(field, ASCENDING)])
    for collection in (OBSERVATIONS, EVIDENCE, HISTORY, VALIDATIONS, AUDIT):
        db[collection].create_index([('finding_id', ASCENDING), ('created_at', DESCENDING)])
