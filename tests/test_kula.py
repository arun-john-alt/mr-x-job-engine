import json
import unittest
from scripts import connectors, network


class KulaTests(unittest.TestCase):
    def collect(self, identifier='123', direct=True, description='Employer description'):
        board = dict(kind='kula', slug='example', company='Example')
        row = {'@type':'JobPosting', 'identifier':{'value':identifier}, 'title':'Marketing Manager',
               'description':description, 'directApply':direct, 'jobLocation':[{'address':{'addressLocality':'Chennai'}}]}
        class Fetcher:
            def page(self, url):
                if url.endswith('/example'):
                    return '<a href="/example/123-marketing-manager">Apply Now</a>', 'HTTP 200'
                return '<script type="application/ld+json">'+json.dumps(row)+'</script><button>Apply Now</button>', 'HTTP 200'
        original = connectors.relevant
        try:
            connectors.relevant = lambda posting, scan: posting['location'].startswith('Chennai')
            return connectors.collect_kula(board, Fetcher(), network)
        finally:
            connectors.relevant = original

    def test_exact_employer_description_and_chennai_location(self):
        result = self.collect(description='<h2>Responsibilities</h2><p>Own demand generation.</p>')
        self.assertEqual(result[3], 'Complete')
        self.assertEqual(len(result[2]), 1)
        self.assertIn('Own demand generation.', result[2][0]['description'])
        self.assertIn('<h2>', result[2][0]['employerDescription']['html'])

    def test_wrong_identity_and_missing_application_are_not_confirmed(self):
        for options in ({'identifier':'999'}, {'direct':False}):
            result = self.collect(**options)
            self.assertEqual(result[2], [])
            self.assertTrue(result[3].startswith('Partial:'))
