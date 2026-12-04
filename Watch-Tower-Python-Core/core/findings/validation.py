"""Passive evidence assessment, not a vulnerability verdict."""
from datetime import datetime, timezone

DEFAULT_WEIGHTS = {'evidence': 30, 'reproducibility': 20, 'source': 15,
                   'validation': 20, 'scope': 10, 'freshness': 5}


def assess(observation, evidence, scope, *, weights=None, now=None):
    weights = dict(DEFAULT_WEIGHTS if weights is None else weights)
    if set(weights) != set(DEFAULT_WEIGHTS) or any(not isinstance(v, (float, int)) or isinstance(v, bool) or not 0 <= v <= 100 for v in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError('invalid confidence weights')
    now = now or datetime.now(timezone.utc)
    factors = {'evidence': min(len(evidence), 2) / 2, 'reproducibility': 0,
               'source': 0.5 if observation.get('source_type') == 'nuclei' else 0.25,
               'validation': 0, 'scope': 1 if scope.get('scope_status') == 'IN_SCOPE' else 0,
               'freshness': 0}
    observed = observation.get('observed_at')
    if isinstance(observed, datetime):
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=timezone.utc)
        age = (now - observed).total_seconds()
        factors['freshness'] = 1 if 0 <= age <= 30 * 86400 else 0
    points = {k: round(factors[k] * weights[k] * 100 / sum(weights.values()), 2) for k in factors}
    total = round(sum(points.values()), 2)
    missing = ['researcher-verified reproduction', 'validation by researcher']
    if not evidence:
        missing.append('supporting evidence')
    if scope.get('scope_status') != 'IN_SCOPE':
        missing.append('program-specific scope authorization')
    return {'status': 'EVIDENCE_RECEIVED' if evidence else 'INCONCLUSIVE',
            'method': 'PASSIVE_METADATA', 'confidence': total, 'breakdown': points,
            'missing_evidence': missing, 'explanation': 'Metadata and correlation are not proof of a vulnerability.',
            'validator': 'findings.passive', 'validated_at': now}
