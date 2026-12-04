"""Module 7 passive foundation; no live targets or platform connections."""
import unittest
from datetime import datetime, timedelta, timezone

import mongomock
from bson import ObjectId
from core.findings import manager, normalizer, validation
from core.findings.integrations import import_recon_artifact


class FindingsFoundationTest(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().watchtower
        self.pid = ObjectId()
        self.db.programs.insert_one({'_id': self.pid, 'source': 'hackerone', 'active': True,
            'scopes': ['https://example.com/'], 'outScopes': [], 'scope_details': {'in': [], 'out': []}})
        self.raw = {'source_type': 'nuclei', 'source_id': 'scan-1', 'program_id': str(self.pid),
                    'target': 'https://example.com/api?token=secret', 'title': 'Observation',
                    'category': 'MISCONFIGURATION', 'rule_id': 'rule-1'}

    def test_idempotence_provenance_and_secret_minimization(self):
        a = manager.ingest(self.db, self.raw, source_collection='workflow_artifacts', source_record_id='artifact')
        b = manager.ingest(self.db, self.raw)
        self.assertEqual(a['finding_id'], b['finding_id'])
        self.assertEqual(self.db.finding_observations.count_documents({}), 1)
        stored = self.db.finding_observations.find_one()
        self.assertEqual(stored['source_record_id'], 'artifact')
        self.assertNotIn('secret', str(stored))
        self.assertEqual(stored['endpoint'], 'https://example.com/api')
        self.assertEqual(self.db.vulnerability_findings.find_one()['status'], 'NEW')

    def test_distinct_endpoints_and_ruleless_sources_not_merged(self):
        a = manager.ingest(self.db, self.raw)
        b = manager.ingest(self.db, {**self.raw, 'source_id': 'scan-2', 'target': 'https://example.com/other'})
        c = manager.ingest(self.db, {**self.raw, 'source_id': 'scan-3', 'rule_id': None})
        d = manager.ingest(self.db, {**self.raw, 'source_id': 'scan-4', 'rule_id': None})
        self.assertEqual(len({str(x['finding_id']) for x in [a,b,c,d]}), 4)
        e = manager.ingest(self.db, {**self.raw, 'source_id': 'scan-5', 'target': 'https://example.com/api?token=another'})
        self.assertNotEqual(a['finding_id'], e['finding_id'])

    def test_bad_sources_targets_claims_and_asset_association_rejected(self):
        for changes in ({'source_type': 'unknown'}, {'target': ''}, {'scope_status': 'MAYBE'},
                        {'target': 'https://user:password@example.com/'}, {'asset_id': 'missing'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                manager.ingest(self.db, {**self.raw, **changes})

    def test_passive_validation_and_scope_are_not_confirmation(self):
        finding_id = manager.ingest(self.db, self.raw)['finding_id']
        result = manager.passive_validation(self.db, finding_id)
        self.assertEqual(result['status'], 'INCONCLUSIVE')
        self.assertIn('researcher-verified reproduction', result['missing_evidence'])
        self.assertEqual(self.db.vulnerability_findings.find_one()['validation_status'], 'UNREVIEWED')
        manager.add_metadata_evidence(self.db, finding_id, kind='status_code', content=200, actor='test')
        self.assertEqual(manager.passive_validation(self.db, finding_id)['status'], 'EVIDENCE_RECEIVED')
        with self.assertRaises(ValueError):
            manager.add_metadata_evidence(self.db, finding_id, kind='header_names', content=['Authorization: secret'], actor='test')

    def test_manual_lifecycle_and_confirmation_blocked(self):
        fid = manager.ingest(self.db, self.raw)['finding_id']
        with self.assertRaises(ValueError):
            manager.transition(self.db, fid, 'ACCEPTED', actor='tester', reason='invalid')
        manager.transition(self.db, fid, 'NEEDS_TRIAGE', actor='tester', reason='review')
        manager.transition(self.db, fid, 'UNDER_REVIEW', actor='tester', reason='review')
        with self.assertRaises(ValueError):
            manager.transition(self.db, fid, 'VALIDATED', actor='tester', reason='unimplemented')
        self.assertEqual(len(self.db.vulnerability_findings.find_one()['status_history']), 2)

    def test_artifact_import_is_explicit_and_idempotent(self):
        artifact_id = self.db.workflow_artifacts.insert_one({'artifact_type': 'safe_check_findings',
            'program_id': self.pid, 'records': [{'url': 'https://example.com/', 'id': 'x', 'name': 'test'}],
            'truncated': False}).inserted_id
        self.assertEqual(len(import_recon_artifact(self.db, artifact_id)['results']), 1)
        import_recon_artifact(self.db, artifact_id)
        self.assertEqual(self.db.finding_observations.count_documents({}), 1)

    def test_stale_freshness_and_config(self):
        now = datetime.now(timezone.utc)
        result = validation.assess({'source_type': 'nuclei', 'observed_at': now - timedelta(days=90)}, [], {'scope_status': 'UNKNOWN'}, now=now)
        self.assertEqual(result['breakdown']['freshness'], 0)
        with self.assertRaises(ValueError):
            validation.assess({}, [], {}, weights={'bad': 1})


class ConservativeScopeTest(unittest.TestCase):
    def test_url_scheme_port_and_path_are_fail_closed(self):
        db = mongomock.MongoClient().db
        pid = db.programs.insert_one({'active': True, 'source': 'hackerone',
            'scopes': ['https://example.com/api'], 'outScopes': [],
            'scope_details': {'in': [], 'out': []}}).inserted_id
        check = lambda url: manager.scope_for(db, str(pid), url)['scope_status']
        self.assertEqual(check('https://example.com/api/v1'), 'IN_SCOPE')
        self.assertEqual(check('http://example.com/api/v1'), 'UNKNOWN')
        self.assertEqual(check('https://example.com:8443/api/v1'), 'UNKNOWN')
        self.assertEqual(check('https://example.com/apievil'), 'UNKNOWN')
        self.assertEqual(check('https://example.com/api/%2e%2e/private'), 'UNKNOWN')


class ReportAndSeverityTest(unittest.TestCase):
    def test_unverified_draft_exports_without_inventing_content_or_html(self):
        from core.findings import report
        draft = report.draft({'title': '<script>alert(1)</script>', 'reproduction_steps': 'Supplied by user'})
        self.assertEqual(draft['status'], 'DRAFT')
        self.assertIn('Reproduction steps are not researcher-verified', draft['warnings'])
        for kind in ('html', 'markdown'):
            content = report.export(draft, kind)
            self.assertNotIn('<script>', content)
            self.assertIn('[Not researcher-verified]', content)
            self.assertIn('[Not provided — unverified]', content)
        self.assertIn('Supplied by user', report.export(draft, 'json'))
        with self.assertRaises(ValueError):
            report.export(draft, 'pdf')

    def test_severity_is_independent_and_cvss_is_not_invented(self):
        from core.findings import severity
        result = severity.assessment(raw_severity='critical', researcher_severity='LOW', rationale='limited impact', cwe='CWE-200')
        self.assertEqual(result['researcher_severity'], 'LOW')
        self.assertIsNone(result['cvss_score'])
        with self.assertRaises(ValueError):
            severity.assessment(researcher_severity='HIGH')
        with self.assertRaises(ValueError):
            severity.assessment(cvss_vector='CVSS:3.1/AV:N')
