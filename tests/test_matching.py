import copy
import datetime as dt
import json
import unittest
from pathlib import Path
from scripts.engine import eligible, assess, reconcile, is_fresh, international_eligible, search_lane, role_alignment
from scripts.build import validate
from scripts.watchdog import decide

PROFILE = json.loads((Path(__file__).resolve().parents[1] / 'config/profile.json').read_text())
NOW = dt.datetime(2026, 12, 7, 10, tzinfo=dt.timezone.utc)


def description(requirement=''):
    return ('Lead a team in a B2B SaaS software company. Own paid media, SEO, demand generation, pricing, analytics, budget and cross-functional sales alignment. Use Google Ads, Meta Ads and Zoho CRM. ' * 5) + requirement


class MatchingTests(unittest.TestCase):
    def test_confirmed_geography_including_city_alias(self):
        for location in ['Chennai, India', 'Bangalore, India', 'Bengaluru, India', 'India (fully remote)']:
            self.assertTrue(eligible('Growth Marketing Manager', location, description(), PROFILE))
        for location in ['Mumbai, India', 'US Remote', 'India Hybrid', 'Berlin, Germany']:
            self.assertFalse(eligible('Growth Marketing Manager', location, description(), PROFILE))

    def test_rejects_junior_and_unrelated_jobs(self):
        self.assertFalse(eligible('Marketing Intern', 'Chennai', description(), PROFILE))
        self.assertFalse(eligible('Senior Software Engineer', 'Bengaluru', description(), PROFILE))

    def test_manager_and_higher_scope(self):
        for title in ['Digital Marketing Manager', 'Senior Marketing Manager', 'Head of Marketing', 'Head of Growth', 'Marketing Director', 'VP Marketing', 'Chief Marketing Officer', 'Organic Growth Manager']:
            self.assertTrue(eligible(title, 'Bengaluru', description(), PROFILE), title)
        for title in ['Performance Marketing Analyst', 'Marketing Associate', 'Lead - Product Marketing', 'Assistant Marketing Manager', 'SEO Specialist']:
            self.assertFalse(eligible(title, 'Bengaluru', description(), PROFILE), title)

    def test_marketing_titles_do_not_admit_product_management(self):
        for title in ['Sr.Product Manager – Marketing OS, LeadGen','Senior Product Manager, User Acquisition','Graduate Marketing Manager','Talent Acquisition Manager']:
            self.assertFalse(eligible(title,'Bengaluru',description(),PROFILE),title)
        for title in ['Manager - Content Marketing','Head of PPC','Senior Product Marketing Manager']:
            self.assertTrue(eligible(title,'Bengaluru',description(),PROFILE),title)

    def test_remote_office_requirement_not_hidden(self):
        self.assertFalse(eligible('Growth Marketing Manager', 'Remote India', 'Must relocate to our office.', PROFILE))

    def test_international_remote_is_separate_and_not_us_only(self):
        for location in ['Worldwide (remote)', 'Global (Remote)', 'APAC (remote)']:
            self.assertTrue(international_eligible('Head of Marketing',location,description(),True,PROFILE))
        for location in ['United States - Remote','Europe (remote)','Singapore (remote)','Worldwide Hybrid']:
            self.assertFalse(international_eligible('Head of Marketing',location,description(),True,PROFILE))
        self.assertFalse(international_eligible('Head of Marketing','Global (remote)','Must reside in the United States.',True,PROFILE))
        self.assertFalse(international_eligible('Head of Marketing','Global (remote)','Role is not open to India.',True,PROFILE))
        self.assertFalse(international_eligible('Head of Marketing','Worldwide (remote)','This role will be located remotely within the U.S.',True,PROFILE))
        self.assertFalse(international_eligible('Marketing Analyst','Global (remote)',description(),True,PROFILE))
        self.assertFalse(international_eligible('Head of Marketing','Global',description(),False,PROFILE))

    def test_sales_growth_titles_are_not_marketing(self):
        for title,department in [('Regional Director, Enterprise, Growth','Sales'),('Head of Growth','Sales')]:
            posting=dict(title=title,department=department,description=description(),location='Bengaluru',remote=False)
            self.assertIsNone(search_lane(posting,PROFILE))
        posting.update(title='Head of Growth',department='Marketing')
        self.assertEqual(search_lane(posting,PROFILE),'primary')

    def test_primary_location_wins_without_duplicating_remote(self):
        posting=dict(title='Marketing Manager',location='Bangalore, India (remote)',description=description(),remote=True)
        self.assertEqual(search_lane(posting,PROFILE),'primary')
        posting['location']='Worldwide (remote)'
        self.assertEqual(search_lane(posting,PROFILE),'international')
        fit=assess(dict(posting,lane='international'),PROFILE)
        self.assertTrue(any('India engagement' in gap for gap in fit['gaps']))

    def test_customer_success_and_client_growth_titles_are_not_marketing(self):
        for title in ['Customer Success Manager, SME & Growth (ANZ)', 'Lead Client Growth Manager - Tokyo, Japan', 'Growth Partnerships Manager', 'Business Development Manager, Growth']:
            self.assertFalse(eligible(title, 'Bengaluru', description(), PROFILE), title)
        self.assertTrue(eligible('Senior Partner Marketing Manager', 'Bengaluru', description(), PROFILE))

    def test_role_alignment_downranks_off_focus_titles_without_excluding_them(self):
        points = lambda title: role_alignment(title, PROFILE)[0]
        for title in ['Growth Marketing Manager', 'Director, Demand Generation', 'Performance Marketing Manager', 'Senior PPC Manager', 'Head of SEO', 'Head of Growth']:
            self.assertEqual(points(title), 15, title)
        for title in ['Head of Marketing - India', 'Marketing Director', 'VP Marketing', 'Chief Marketing Officer', 'Senior Regional Marketing Manager, India']:
            self.assertEqual(points(title), 12, title)
        self.assertEqual(points('E-mail Marketing Manager'), 9)
        self.assertEqual(points('Product Marketing Manager - India'), 5)
        common = dict(description=description(), location='Bengaluru')
        core = assess(dict(common, title='Performance Marketing Manager'), PROFILE)
        product = assess(dict(common, title='Product Marketing Manager'), PROFILE)
        self.assertIsNotNone(product)
        self.assertGreater(core['total'], product['total'])
        self.assertTrue(all(0 <= c['points'] <= c['weight'] for c in product['categories']))
        self.assertEqual(sum(c['weight'] for c in product['categories']), 100)

    def test_full_evidence_required(self):
        self.assertIsNone(assess({'description':'Marketing manager wanted','title':'Marketing Manager','location':'Chennai'}, PROFILE))

    def test_unknown_salary_does_not_reject(self):
        fit = assess({'description':description(),'title':'Growth Marketing Manager','location':'Bengaluru'}, PROFILE)
        self.assertEqual(sum(category['points'] for category in fit['categories']), fit['total'])
        self.assertEqual(fit['salary'], 'Not verified; target not set')
        self.assertEqual(fit['total'], 95)

    def test_experience_range_written_with_to_is_recognized(self):
        fit=assess(dict(description=description('4 to 7 years in inbound, demand generation, or growth marketing.'),title='Growth Marketing Manager',location='Bengaluru'),PROFILE)
        scope=next(category for category in fit['categories'] if category['name']=='Experience and scope')
        self.assertIn('employer minimum: 4',scope['evidence'])

    def test_mandatory_unconfirmed_tool_remains_a_gap(self):
        fit = assess({'description':description('Hands-on experience with Marketo is required.'),'title':'Marketing Manager','location':'Chennai'}, PROFILE)
        self.assertIn('marketo experience is not established by the CV', fit['gaps'])

    def test_accepted_tool_alternative_does_not_invent_gap(self):
        fit = assess({'description':description('Experience with HubSpot or Zoho CRM is required.'),'title':'Marketing Manager','location':'Chennai'}, PROFILE)
        self.assertFalse(any('hubspot' in gap for gap in fit['gaps']))

    def test_preferred_tool_not_treated_as_mandatory(self):
        fit = assess({'description':description('Marketo experience is preferred.'),'title':'Marketing Manager','location':'Chennai'}, PROFILE)
        self.assertFalse(any('marketo' in gap for gap in fit['gaps']))

    def test_scope_and_contractor_terms_are_not_hidden(self):
        fit = assess({'description':description('Independent contractor engagement.'),'title':'Performance Marketing Analyst','location':'Chennai'}, PROFILE)
        self.assertTrue(any('below' in gap for gap in fit['gaps']))
        self.assertTrue(any('contractor' in gap for gap in fit['gaps']))

    def test_clock_boundary_and_failed_source_preserve_evidence(self):
        job = dict(url='https://jobs.lever.co/example/123', lastConfirmedOpenAt=(NOW-dt.timedelta(hours=47)).isoformat(), fit={'total':70}, company='Example', title='Marketing Manager')
        current = reconcile([job], [], NOW)[0]
        self.assertEqual(current['availability'], 'confirmed')
        self.assertIn('closure unconfirmed', current['refreshState'])
        expired = reconcile([job], [], NOW+dt.timedelta(hours=1))[0]
        self.assertEqual(expired['availability'], 'unconfirmed')
        self.assertNotEqual(expired['availability'], 'closed')
        job['lastConfirmedOpenAt'] = (NOW+dt.timedelta(seconds=1)).isoformat()
        self.assertFalse(is_fresh(job, NOW))

    def test_private_fields_cannot_be_published(self):
        payload = dict(schemaVersion=1,candidate='mr.x',profile={'name':'mr.x'},jobs=[])
        validate(payload)
        payload['profile']['email'] = 'redacted'
        with self.assertRaises(ValueError):
            validate(payload)

    def test_application_url_cannot_target_arbitrary_host(self):
        payload = dict(schemaVersion=1,candidate='mr.x',profile={'name':'mr.x'},jobs=[dict(url='https://jobs.lever.co.evil.example/x',fit={'total':0,'categories':[]})])
        with self.assertRaises(ValueError):
            validate(payload)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.research = {'checkedAt':(NOW-dt.timedelta(hours=3)).isoformat()}

    def run_record(self, minutes, recovery=True, status='completed'):
        return dict(status=status, display_title='Recovery · mr.x engine' if recovery else 'mr.x engine', created_at=(NOW-dt.timedelta(minutes=minutes)).isoformat())

    def test_active_run_prevents_duplicate(self):
        self.assertEqual(decide(self.research, None, [self.run_record(2,status='queued')], NOW)[0], 'wait')

    def test_operator_dispatches_do_not_consume_recovery_budget(self):
        runs = [self.run_record(30+i,recovery=False) for i in range(10)]
        self.assertEqual(decide(self.research, None, runs, NOW)[0], 'scan')

    def test_three_per_24_hours_and_cooldown(self):
        self.assertEqual(decide(self.research,None,[self.run_record(30),self.run_record(60),self.run_record(90)],NOW)[0], 'alert')
        self.assertEqual(decide(self.research,None,[self.run_record(24)],NOW)[0], 'wait')
        self.assertEqual(decide(self.research,None,[self.run_record(25)],NOW)[0], 'scan')
        self.assertEqual(decide(self.research,None,[self.run_record(1440),self.run_record(60),self.run_record(90)],NOW)[0], 'scan')

    def test_fresh_committed_research_only_needs_publication(self):
        fresh = {'checkedAt':NOW.isoformat()}
        self.assertEqual(decide(fresh,None,[],NOW)[0], 'publish')
        self.assertEqual(decide(fresh,copy.deepcopy(fresh),[],NOW)[0], 'healthy')
