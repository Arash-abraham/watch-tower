"""CVSS: vectors are scored only through the cvss library, never invented."""
import unittest

from core.findings import severity


class CvssTests(unittest.TestCase):
    def test_valid_vector_is_scored_by_the_library(self):
        result = severity.assessment(
            raw_severity='high',
            cvss_vector='CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',
        )
        self.assertEqual(result['cvss_vector'],
                         'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H')
        self.assertEqual(result['cvss_version'], '3.x')
        self.assertAlmostEqual(result['cvss_score'], 9.8, places=1)

    def test_cvss4_vector_is_supported_when_the_library_allows_it(self):
        result = severity.assessment(
            cvss_vector='CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N',
        )
        self.assertEqual(result['cvss_version'], '4.0')
        self.assertIsInstance(result['cvss_score'], float)

    def test_incomplete_vector_raises(self):
        with self.assertRaises(ValueError):
            severity.assessment(cvss_vector='CVSS:3.1/AV:N')

    def test_missing_version_prefix_raises(self):
        with self.assertRaises(ValueError):
            severity.assessment(cvss_vector='AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H')

    def test_caller_supplied_score_is_always_rejected(self):
        with self.assertRaises(ValueError):
            severity.assessment(
                researcher_severity='HIGH', rationale='confirmed',
                cvss_vector='CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',
                cvss_score=7.5,
            )
        with self.assertRaises(ValueError):
            severity.assessment(cvss_score=4.0)

    def test_parse_cvss_returns_errors_instead_of_raising(self):
        parsed = severity.parse_cvss('nonsense')
        self.assertIsNone(parsed['score'])
        self.assertIsNotNone(parsed['error'])
        parsed = severity.parse_cvss('CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H')
        self.assertAlmostEqual(parsed['score'], 9.8, places=1)
        self.assertIsNone(parsed['error'])


if __name__ == '__main__':
    unittest.main()
