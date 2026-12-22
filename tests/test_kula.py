import json
import unittest
from unittest.mock import patch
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


class WorkableTests(unittest.TestCase):
    def test_workable_feed_requires_matching_posting_and_apply_links(self):
        from scripts import connectors, network
        long_text = '<p>' + 'Lead paid media, SEO and demand generation for a software platform. ' * 30 + '</p>'
        job = lambda code, **extra: dict(title='Growth Marketing Manager', shortcode=code, url=f'https://apply.workable.com/j/{code}', application_url=f'https://apply.workable.com/j/{code}/apply', published_on='2026-12-01', telecommuting=False, locations=[dict(city='Bengaluru', region='Karnataka', country='India', hidden=False)], description=long_text, **extra)
        feed = dict(name='Example', jobs=[job('ABC123DEF4'), dict(job('ZZZ999YYY8'), application_url='https://example.com/apply')])
        class Fetcher:
            def request(self, url, headers=None):
                return __import__('json').dumps(feed), 'HTTP 200'
        with patch.object(connectors, 'relevant', lambda posting, scan: True):
            board, raw, selected, status = connectors.collect_workable(dict(kind='workable', slug='example', company='Example'), Fetcher(), network)
        self.assertEqual((status, len(raw), [item['url'] for item in selected]), ('Complete', 2, ['https://apply.workable.com/j/ABC123DEF4']))
        self.assertEqual(selected[0]['location'], 'Bengaluru, Karnataka, India')
        self.assertEqual(selected[0]['api'], selected[0]['url'])

class IndiaCodeTests(unittest.TestCase):
    def test_a_posting_without_a_location_does_not_break_the_feed(self):
        row = {'id': 7, 'title': 'Marketing Manager', 'location': None, 'content': 'Lead campaigns.', 'absolute_url': 'https://job-boards.greenhouse.io/acme/jobs/7'}
        item = connectors.normalize({'kind': 'greenhouse', 'slug': 'acme', 'company': 'Acme'}, row, network)
        self.assertTrue(item is None or item['location'] is not None)

    def test_country_code_is_india_but_indiana_and_the_word_in_are_not(self):
        self.assertEqual(connectors.india_code('Bengaluru, IN'), 'Bengaluru, India')
        self.assertEqual(connectors.india_code('Chennai, TN, IN'), 'Chennai, TN, India')
        self.assertEqual(connectors.india_code('Detroit, MI; Indianapolis, IN; Chicago, IL'), 'Detroit, MI; Indianapolis, IN; Chicago, IL')
        self.assertEqual(connectors.india_code('Anywhere in France'), 'Anywhere in France')
        for raw, read in [('IN - Bangalore', 'India - Bangalore'), ('IN-Pune', 'India-Pune'), ('IN Bangalore', 'India Bangalore'), ('IN-Bangalore-MSO; IN-Mumbai-MSO', 'India-Bangalore-MSO; India-Mumbai-MSO'),
                          ('MY - Kuala Lumpur; SG - Singapore; IN - Bangalore', 'MY - Kuala Lumpur; SG - Singapore; India - Bangalore'), ('IN - Remote', 'India - Remote'),
                          ('CA - Remote; IN - Remote; TX - Remote', 'CA - Remote; IN - Remote; TX - Remote'), ('In-Office', 'In-Office'), ('In Office - San Jose, California', 'In Office - San Jose, California'), ('Evansville, IN', 'Evansville, IN'), ('United States - Indianapolis, IN', 'United States - Indianapolis, IN')]:
            self.assertEqual(connectors.india_code(raw), read)

    def test_a_bare_remote_location_takes_its_country_from_the_feed(self):
        ashby = {'id': 'a1', 'title': 'Growth Marketing Manager', 'location': 'Remote', 'isRemote': True, 'jobUrl': 'https://jobs.ashbyhq.com/acme/a1',
                 'descriptionPlain': 'Lead campaigns.', 'address': {'postalAddress': {'addressCountry': 'India'}}}
        item = connectors.normalize({'kind': 'ashby', 'slug': 'acme', 'company': 'Acme'}, ashby, network)
        self.assertEqual(item['location'], 'Remote (India) (fully remote India)')
        lever = {'id': 'l1', 'text': 'Growth Marketing Manager', 'categories': {'location': 'Remote'}, 'country': 'US', 'workplaceType': 'remote', 'hostedUrl': 'https://jobs.lever.co/acme/l1', 'description': 'Lead campaigns.'}
        item = connectors.normalize({'kind': 'lever', 'slug': 'acme', 'company': 'Acme'}, lever, network)
        self.assertEqual(item['location'], 'Remote (US)')
        item = connectors.normalize({'kind': 'lever', 'slug': 'acme', 'company': 'Acme'}, dict(lever, country='IN'), network)
        self.assertEqual(item['location'], 'Remote (India) (fully remote India)')

    def test_greenhouse_descriptions_lose_their_escaped_markup(self):
        row = {'id': 7, 'title': 'Brand Manager', 'location': {'name': 'Bengaluru, India'}, 'absolute_url': 'https://job-boards.greenhouse.io/acme/jobs/7',
               'content': '&lt;p&gt;&lt;strong&gt;9&lt;/strong&gt;&lt;span&gt; to 12 years&lt;/span&gt; in marketing &amp;amp; communications&lt;/p&gt;'}
        item = connectors.normalize({'kind': 'greenhouse', 'slug': 'acme', 'company': 'Acme'}, row, network)
        self.assertNotIn('<', item['description'])
        self.assertIn('9 to 12 years in marketing & communications', ' '.join(item['description'].split()))

