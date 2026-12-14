"""Unit tests: every scenario in scenarios.py plus structural checks.

  python -B -X utf8 tests/test_rules.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scenarios as sc   # noqa: E402
import report_unit       # noqa: E402


def scenario(sid):
    return next(x for x in sc.SCENARIOS if x['id'] == sid)


class ScenarioTests(unittest.TestCase):
    def test_all_scenarios(self):
        for s in sc.SCENARIOS:
            for r in sc.run_scenario(s):
                with self.subTest(scenario=s['id'], variant=r['variant']):
                    self.assertTrue(r['pass'], (s['id'], r['actual'], s['expect']))

    def test_referral_and_termination(self):
        for r in report_unit.referral_checks():
            with self.subTest(case=r['id']):
                self.assertTrue(r['pass'], (r['id'], r['actual'], r['expect']))

    def test_number_of_cases(self):
        n = sum(len(s.get('variants') or [None]) for s in sc.SCENARIOS) + len(report_unit.referral_checks())
        self.assertEqual(n, 38)

    def test_identity_gate_keeps_original_claims(self):
        r = sc.run_scenario(scenario('X1'))[0]
        self.assertEqual(r['C']['negative']['P1'], ['W1'])
        self.assertEqual(r['C']['positive']['P2'], ['W1'])
        self.assertFalse(r['response']['relation_conflicts'])
        self.assertEqual(r['response']['judgment'], 'withheld_identity_unresolved')

    def test_validity_reasons(self):
        reasons = {}
        for sid in ['X2', 'X4']:
            reasons[sid] = [i['reason'] for i in sc.run_scenario(scenario(sid))[0]['response']['ignored_closed_lists']]
        self.assertEqual(reasons, {'X2': ['expired'], 'X4': ['validity_unverifiable']})

    def test_scope_mismatch_reasons(self):
        for r in sc.run_scenario(scenario('S8-a')):
            self.assertTrue(r['response']['ignored_closed_lists'])

    def test_failure_reasons_in_S(self):
        got = {sid: sc.run_scenario(scenario(sid))[0]['S_reasons'] for sid in ['X12', 'X13', 'X14']}
        self.assertEqual(got, {'X12': ['upstream_unavailable'], 'X13': ['access_denied'], 'X14': ['no_route']})

    def test_forwarding_counts_claimant_once(self):
        r = sc.run_scenario(scenario('X8'))[0]['response']
        self.assertEqual(r['work_sources']['W1']['positive'], ['P1', 'P2'])   # two lookup points
        self.assertEqual(r['works']['W1'], 'single_source')                   # one original claimant


if __name__ == '__main__':
    unittest.main(verbosity=2)
