import json
import re
import unittest
from unittest.mock import patch

from scripts import connectors, engine, network

workday = connectors.workday
HOST = 'acme.wd5.myworkdayjobs.com'
BASE = f'https://{HOST}/wday/cxs/acme/Careers'
BOARD = dict(kind='workday', slug='acme', host=HOST, site='Careers', company='Acme')
FACETS = [
    {'facetParameter': 'jobFamilyGroup', 'descriptor': 'Job Category', 'values': [
        {'descriptor': 'Engineering', 'id': 'eng', 'count': 300}, {'descriptor': 'Marketing & Communications', 'id': 'mkt', 'count': 40}]},
    {'facetParameter': 'locationMainGroup', 'values': [
        {'facetParameter': 'locationHierarchy1', 'descriptor': 'Locations', 'values': [
            {'descriptor': 'India', 'id': 'in', 'count': 60}, {'descriptor': 'United States of America', 'id': 'us', 'count': 500}]},
        {'facetParameter': 'locations', 'descriptor': 'Sites', 'values': [
            {'descriptor': 'India - Bangalore', 'id': 'blr', 'count': 40}, {'descriptor': 'Indiana - Indianapolis', 'id': 'ind', 'count': 90}]}]},
]


def posting(path, title, place):
    return {'title': title, 'externalPath': path, 'locationsText': place}


def detail(path, title, place, **extra):
    info = {'title': title, 'jobReqId': 'R' + path[-3:], 'location': place, 'canApply': True, 'posted': True, 'startDate': '2026-12-01',
            'externalUrl': f'https://{HOST}/Careers{path}', 'jobDescription': '<p>Own demand generation and paid media.</p>', 'timeType': 'Full time'}
    info.update(extra)
    return {'jobPostingInfo': info}


class Fetcher:
    """Answers Workday requests from a script; records what was asked."""

    def __init__(self, answers):
        self.answers, self.asked, self.robot_cache = answers, [], {}

    def allowed(self, url):
        return self.robot_cache.get('https://' + HOST, True) is not False

    def request(self, url, headers=None, payload=None):
        self.asked.append((url, payload))
        answer = self.answers(url, payload, len(self.asked))
        if isinstance(answer, str):
            return None, answer
        return json.dumps(answer), 'HTTP 200'


class WorkdayTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(workday, 'PACE', 0), patch.object(workday.time, 'sleep', lambda seconds: None),
                        patch.object(network, 'is_relevant', lambda title, location, description: bool(re.search(r'manager|head|director', title, re.I)), create=True)]
        for item in self.patches:
            item.start()
        workday.budget(None)

    def tearDown(self):
        for item in self.patches:
            item.stop()
        workday.budget(None)

    def test_filters_use_the_country_value_and_never_indiana(self):
        india, marketing = workday.site_filters({'facets': FACETS})
        self.assertEqual(india, {'locationHierarchy1': ['in']})
        self.assertEqual(marketing, {'jobFamilyGroup': ['mkt']})
        india, _ = workday.site_filters({'facets': [FACETS[1]['values'][1]]})
        self.assertEqual(india, {'locations': ['blr']})

    def test_reads_india_marketing_roles_and_keeps_only_applicable_postings(self):
        path = '/job/India---Bangalore/Growth-Marketing-Manager_R101'
        closed = '/job/India---Bangalore/Marketing-Director_R102'

        def answers(url, payload, count):
            if url.endswith('/robots.txt'):
                return 'HTTP 404'
            if url.endswith('/jobs') and not payload['appliedFacets']:
                return {'total': 900, 'jobPostings': [posting('/job/US/Engineer_R1', 'Engineer', 'US')] * 20, 'facets': FACETS}
            if url.endswith('/jobs') and payload['searchText']:
                # The text search inside India catches growth roles filed under another family.
                self.assertEqual(payload['appliedFacets'], {'locationHierarchy1': ['in']})
                return {'total': 1, 'jobPostings': [posting(path, 'Growth Marketing Manager', 'India - Bangalore')]}
            if url.endswith('/jobs'):
                self.assertEqual(payload['appliedFacets'], {'locationHierarchy1': ['in'], 'jobFamilyGroup': ['mkt']})
                return {'total': 3, 'jobPostings': [posting(path, 'Growth Marketing Manager', 'India - Bangalore'), posting(closed, 'Marketing Director', 'India - Bangalore'),
                                                      posting('/job/India---Bangalore/Marketing-Intern_R103', 'Marketing Intern', 'India - Bangalore')]}
            if url.endswith(path):
                return detail(path, 'Growth Marketing Manager', 'India - Bangalore')
            return detail(closed, 'Marketing Director', 'India - Bangalore', canApply=False)

        fetcher = Fetcher(answers)
        rows, complete, status = workday.read_board(BOARD, fetcher, network)
        self.assertEqual((complete, status), (True, 'Search complete'))
        self.assertEqual([row['title'] for row in rows], ['Growth Marketing Manager'])
        self.assertEqual(rows[0]['url'], f'https://{HOST}/Careers{path}')
        self.assertIn('demand generation', rows[0]['description'])
        self.assertIn('<p>', rows[0]['employerDescription']['html'])
        # The intern title never costs a detail request.
        self.assertFalse(any('Intern' in url for url, _ in fetcher.asked))

    def test_total_is_stated_on_the_first_page_only(self):
        pages = {0: {'total': 45, 'jobPostings': [posting(f'/job/x/a_{n}', 'Analyst', 'India') for n in range(20)]},
                 20: {'total': 0, 'jobPostings': [posting(f'/job/x/b_{n}', 'Analyst', 'India') for n in range(20)]},
                 40: {'total': 0, 'jobPostings': [posting(f'/job/x/c_{n}', 'Analyst', 'India') for n in range(5)]}}
        fetcher = Fetcher(lambda url, payload, count: 'HTTP 404' if url.endswith('robots.txt') else pages[payload['offset']])
        rows, whole, _ = workday.search(fetcher, BASE, 'marketing', {})
        self.assertEqual((len(rows), whole), (45, True))

    def test_rate_limit_is_retried_and_then_reported_without_implying_closure(self):
        def flaky(url, payload, count):
            if url.endswith('robots.txt'):
                return 'HTTP 404'
            return 'HTTP 429' if count < 4 else {'total': 0, 'jobPostings': [], 'facets': []}
        rows, complete, status = workday.read_board(BOARD, Fetcher(flaky), network)
        self.assertEqual((rows, complete, status), ([], True, 'Search complete'))
        rows, complete, status = workday.read_board(BOARD, Fetcher(lambda url, payload, count: 'HTTP 404' if url.endswith('robots.txt') else 'HTTP 429'), network)
        self.assertEqual((rows, complete, status), ([], False, workday.LIMITED))

    def test_throttled_robots_file_is_not_treated_as_a_refusal(self):
        fetcher = Fetcher(lambda url, payload, count: 'HTTP 429')
        self.assertEqual(workday.read_board(BOARD, fetcher, network)[2], workday.LIMITED)
        self.assertEqual(fetcher.robot_cache, {})

    def test_boards_past_the_time_budget_wait_for_the_next_scan(self):
        workday.budget(-1)
        fetcher = Fetcher(lambda url, payload, count: self.fail('no request expected'))
        self.assertEqual(workday.read_board(BOARD, fetcher, network), ([], False, workday.DEFERRED))

    def test_invalid_configuration_is_refused(self):
        fetcher = Fetcher(lambda url, payload, count: self.fail('no request expected'))
        self.assertEqual(workday.read_board(dict(BOARD, host='evil.example.com'), fetcher, network)[2], 'Invalid career-site configuration')


class UnreadEmployerTests(unittest.TestCase):
    def test_a_role_from_an_employer_not_read_this_scan_keeps_its_state(self):
        now = engine.dt.datetime(2026, 12, 22, 12, tzinfo=engine.dt.timezone.utc)
        seen = (now - engine.dt.timedelta(hours=5)).isoformat()
        job = lambda company: dict(url=f'https://example.com/{company}', company=company, title='Marketing Manager', fit=dict(total=70), lastConfirmedOpenAt=seen, refreshState='Exact employer application evidence checked')
        jobs = engine.reconcile([job('Read'), job('Waiting')], [], now, unread={'Waiting'})
        states = {item['company']: (item['refreshState'], item['availability']) for item in jobs}
        self.assertEqual(states['Waiting'], ('Exact employer application evidence checked', 'confirmed'))
        self.assertEqual(states['Read'], ('Not returned in this scan; closure unconfirmed', 'confirmed'))


if __name__ == '__main__':
    unittest.main()
