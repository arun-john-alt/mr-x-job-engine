import copy
import datetime as dt
import json
import unittest
from pathlib import Path
from scripts.engine import eligible, assess, reconcile, is_fresh, international_eligible, search_lane, role_alignment, experience_range
from scripts.build import validate
from scripts.watchdog import decide

CURRENT = json.loads((Path(__file__).resolve().parents[1] / 'config/profile.json').read_text())
# The rule tests run against the manager-only profile they were written for; the contributor tests use the current one.
PROFILE = dict(CURRENT, includeIndividualContributors=False, experienceYears=7, profileAsOf='2026-06', unconfirmedTools=CURRENT['unconfirmedTools'] + ['sql', 'python'],
               tools={name: terms for name, terms in CURRENT['tools'].items() if name not in ('SQL and BigQuery', 'Search Console', 'AI tools and agents', 'Python (AI-assisted)', 'Spreadsheet modelling', 'GitHub')})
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
        for title in ['Performance Marketing Analyst', 'Marketing Associate', 'Lead Generation Specialist', 'Assistant Marketing Manager', 'SEO Specialist']:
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
        self.assertTrue(international_eligible('Head of Marketing','Anywhere in the world (remote)',description(),True,PROFILE))
        # A city that merely contains "India" is not India.
        self.assertFalse(eligible('Growth Marketing Manager', 'Remote - United States; Indianapolis, IN', description(), PROFILE))
        for location in ['United States - Remote','Europe (remote)','Singapore (remote)','Worldwide Hybrid','Anywhere in France (remote)']:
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

    def test_experience_asks_are_read_in_the_ways_employers_write_them(self):
        cases = {'8+ years in B2B marketing or growth, including 3+ years leading a function': (8, 0), 'Minimum 5 years in B2B marketing': (5, 0),
                 '4–10 years of hands-on paid acquisition experience': (4, 10), 'You bring 8–12 years in B2B marketing, including 5+ in SaaS': (8, 12),
                 '6+ yrs in performance marketing': (6, 0), 'Founded 12 years ago, we serve 2,500 customers': (0, 0)}
        for text, expected in cases.items():
            self.assertEqual(experience_range(text), expected, text)
        fit = assess(dict(description=description('8+ years in B2B marketing or growth.'), title='Head of Marketing', location='Bengaluru'), PROFILE)
        self.assertTrue(any('Advertised 8+ years' in gap for gap in fit['gaps']))
        low = assess(dict(description=description('2–4 years of field marketing experience.'), title='Field Marketing Manager', location='Bengaluru'), PROFILE)
        self.assertTrue(any('tops out at 4 years' in gap for gap in low['gaps']))

    def test_named_eligibility_and_working_hours_exclude_global_roles(self):
        common = dict(title='Marketing Manager', location='Remote - Worldwide', remote=True)
        for text in ['Remote, open to candidates in the United States or Latin America.', 'You must be able to work US Eastern hours.']:
            self.assertIsNone(search_lane(dict(common, description=description(text)), PROFILE), text)
        self.assertEqual(search_lane(dict(common, description=description('Open to candidates in India, Europe and the Americas.')), PROFILE), 'international')

    def test_lead_titles_count_as_manager_level(self):
        for title in ['Lead - Product Marketing', 'SEO Lead', 'Growth Marketing Lead']:
            self.assertTrue(eligible(title, 'Chennai', description(), PROFILE), title)
        for title in ['Lead Generation Executive', 'Lead - Account Management - Paid Search', 'Tech Lead, Growth']:
            self.assertFalse(eligible(title, 'Chennai', description(), PROFILE), title)

    def test_time_zone_band_must_include_india(self):
        base = 'Lead marketing for a software company. ' * 30
        self.assertFalse(international_eligible('Marketing Manager', 'Global', base + 'This role requires you to be based within UTC−6 to UTC+3.', True, PROFILE))
        self.assertTrue(international_eligible('Marketing Manager', 'Global', base + 'This role requires you to be based within UTC+1 to UTC+8.', True, PROFILE))

    def test_listing_quality_checks(self):
        base = dict(title='Growth Marketing Manager', location='Bengaluru')
        posting = dict(base, description=description('Experience with the US market is required. Hands-on experience with Marketo and HubSpot is required.'), posted=(dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=500)).isoformat())
        fit = assess(posting, PROFILE)
        # The user confirmed international and US market work, so the ask is overlap rather than a caution.
        self.assertIn('US-market experience', fit['supported'])
        self.assertFalse(any('US-market' in gap for gap in fit['gaps']))
        unconfirmed = assess(posting, dict(PROFILE, marketsConfirmed=False))
        self.assertTrue(any('US-market experience' in gap for gap in unconfirmed['gaps']))
        self.assertTrue(any('months ago' in gap for gap in fit['gaps']))
        self.assertEqual(sum('not established by the CV' in gap for gap in fit['gaps']), 1)
        plain = 'Own demand generation and the pipeline for a software platform. ' * 30
        tools = next(c for c in assess(dict(base, description=plain), PROFILE)['categories'] if c['name'] == 'Tools and analysis')
        self.assertEqual((tools['points'], tools['evidence']), (6, 'The listing names no specific tools; neutral'))

    def test_sales_work_entry_level_asks_and_company_history_are_not_misread(self):
        from scripts.engine import marketing_work
        selling = 'Own sales targets within your territory and track your pipeline. ' * 30
        self.assertFalse(marketing_work('Growth Manager I', selling))
        self.assertTrue(marketing_work('Growth Manager', 'Lead marketing campaigns. Own the marketing budget and paid acquisition. ' * 20))
        self.assertTrue(marketing_work('Organic Growth Manager (Social Media)', selling))
        self.assertIsNone(assess(dict(title='Growth Marketing Manager', lane='primary', location='Chennai', remote=False, posted='', description=description('0-2 years in field roles is enough.')), PROFILE))
        self.assertEqual(experience_range('For more than 25 years, we have worked with hospitals. You bring 6+ years in marketing.'), (6, 0))
        self.assertEqual(experience_range('Founded 12 years later, the team asks for 5 years of experience.'), (5, 0))

    def test_brand_and_dual_level_titles_are_found_and_lookalikes_stay_out(self):
        for title in ['Manager - Branding', 'Assistant Manager/ Manager, Performance Marketing']:
            self.assertTrue(eligible(title, 'Bengaluru', description(), PROFILE), title)
        for title in ['Assistant Manager - Performance Marketing', 'Manager - Employer Branding & Communications', 'Community Growth Manager', 'Lead - Account Management - Paid Search', 'Assistant Program Manager - Growth']:
            self.assertFalse(eligible(title, 'Bengaluru', description(), PROFILE), title)
        self.assertIsNone(search_lane(dict(title='Growth Manager', department='product & growth', location='Bengaluru', description=description(), remote=False), PROFILE))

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
        self.assertIn('employer asks for: 4 to 7 years',scope['evidence'])

    def test_mandatory_unconfirmed_tool_remains_a_gap(self):
        fit = assess({'description':description('Hands-on experience with Marketo is required.'),'title':'Marketing Manager','location':'Chennai'}, PROFILE)
        self.assertIn('Asks for marketo; not established by the CV', fit['gaps'])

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


class TitleFunctionTests(unittest.TestCase):
    def test_the_function_beside_the_level_word_decides(self):
        from scripts.engine import title_function
        cases = {
            'marketing': ['Product Marketing Manager, Developer Tools', 'Marketing Manager - Partnerships', 'Community Marketing Manager', 'Developer Marketing Manager - APAC',
                          'VP Sales & Marketing', 'VP Marketing & Sales', 'Senior Manager, Growth Marketing', 'Lead, Demand Generation', 'Marketing Operations Manager',
                          'Technical Content Marketing Manager', 'Director of Marketing Analytics', 'Lifecycle Operations Manager', 'Chief Marketing Officer',
                          'Demand Generation Manager, Enterprise Sales', 'Program Manager, Influencer Marketing', 'Manager, Marketing Data and Technology (R14345)',
                          'Marketing Technology & Platform Lead', 'Performance Manager (Demand Gen) (Performance Marketing) (Canada)', 'Community & Brand Lead'],
            'weak': ['Growth Manager', 'Vice President, Growth, India', 'Product-led Growth Manager, D.OS (Cloud and Data Platform)_MPIN', 'Head of Growth & Partnerships'],
            'other': ['Customer Success Manager -Marketing Cloud', 'Director, Technical Consulting (Salesforce Data & Marketing Cloud)', 'Lead Software Engineer - Marketing Technology',
                      'Senior Account Manager - Digital Marketing & Project Delivery', 'Marketing Data Analyst Lead', 'Supply and Acquisition Lead',
                      'Sr. Product Strategy & Growth Manager (Expansion)', 'Data Center Acquisition Manager', 'Manager, Growth - Online Sales', 'Marketing Account Manager',
                      'Lead HRBP Sales and Marketing', 'Head of Content Design, Conversion & Growth', 'Salesforce Marketing Cloud Tech Lead', 'Talent Acquisition Manager'],
            None: ['Manager, Global Priority Campaigns', 'Senior Manager'],
        }
        for expected, titles in cases.items():
            for title in titles:
                self.assertEqual(title_function(title), expected, title)

    def test_a_marketing_word_as_a_product_or_team_name_does_not_admit_another_function(self):
        for title in ['Customer Success Manager -Marketing Cloud', 'Lead Software Engineer - Performance Marketing', 'Supply and Acquisition Lead', 'Sr. Product Strategy & Growth Manager (Expansion)']:
            self.assertFalse(eligible(title, 'Bengaluru, India', description(), PROFILE), title)
        for title in ['Growth Marketing Manager', 'Program Manager, Influencer Marketing', 'VP Sales & Marketing', 'Head of Growth']:
            self.assertTrue(eligible(title, 'Bengaluru, India', description(), PROFILE), title)


class EmployerNamedRoleTests(unittest.TestCase):
    def test_the_employers_own_role_name_can_supply_a_missing_level_or_marketing_word(self):
        from scripts.engine import named_role, title_eligible
        admitted = [
            ('Growth Management - Growth PML | Experience : 5 -12 yrs', 'We are looking for a Senior Growth Lead to own growth for wealth products.'),
            ('Organic Marketing', 'We are hiring an Organic Marketing Lead to own SEO and content.'),
            ('Campaign, Programs and Events Manager - GCC Programs', 'As the Field Marketing - Campaign, Programs and Events manager, you will plan regional programs.'),
            ('Media Planning Manager - Content & Creator Partnership', 'We are looking for an Influencer Marketing Manager to lead creator programs.'),
            ('Performance Marketing Specialist (Fully Remote)', 'The scope of this role is specialist or manager depending on experience.'),
        ]
        for title, text in admitted:
            self.assertFalse(title_eligible(title), title)
            self.assertTrue(named_role(title, text), title)
            self.assertTrue(eligible(title, 'Bengaluru, India', text, PROFILE), title)
        refused = [
            ('Performance Marketing Specialist', 'We are hiring a Performance Marketing Specialist to run campaigns.'),
            ('Financial Content Manager', 'We are looking for a chartered accountant to write market commentary.'),
            ('GTM Systems Manager', 'We are looking for a Salesforce administrator to manage systems.'),
            ('Senior Customer Support Agent - Social Media', 'We are hiring a Marketing Manager for another team.'),
            ('Marketing Account Manager', 'We are looking for a Marketing Manager to run client accounts.'),
        ]
        for title, text in refused:
            self.assertFalse(eligible(title, 'Bengaluru, India', text, PROFILE), title)

    def test_requisition_underscores_titles_above_vp_and_future_opening_notices(self):
        from scripts.engine import title_eligible
        for title in ['IN_Bosch Rexroth India_Assistant Manager / Deputy Manager_Marketing', 'SVP, Marketing', 'Regional Growth Marketing Leader, EMEA', 'Senior Paid Search Manager', 'Field Marketing - Campaign, Programs and Events Manager', 'Performance Marketing - Senior Manager']:
            self.assertTrue(title_eligible(title), title)
        for title in ['Paid Search & Social Manager (Remote Canada)- Future Opening', 'Join our Marketing Talent Community - Manager', 'Analytics Lead- User Growth', 'Data Director, Growth and Marketing']:
            self.assertFalse(title_eligible(title), title)


class ReadingTheDescriptionTests(unittest.TestCase):
    def assess(self, text, title='Growth Marketing Manager'):
        return assess(dict(description=description(text), title=title, location='Bengaluru'), PROFILE)

    def test_an_open_ended_range_has_no_ceiling(self):
        self.assertEqual(experience_range('3-5+ years of experience'), (3, 0))
        self.assertEqual(experience_range('3-5 years of experience'), (3, 5))
        self.assertFalse(any('tops out' in gap for gap in self.assess('3-5+ years in growth marketing.')['gaps']))

    def test_people_management_needs_a_team_to_manage_not_boilerplate(self):
        from scripts.engine import PEOPLE
        for text in ['Lead a team of five marketers', 'You will manage the performance marketing team', 'Hire, mentor and grow a team', 'three direct reports']:
            self.assertTrue(PEOPLE.search(text), text)
        for text in ['Work closely with the leadership team', 'mentorship programs and a learning budget', 'You are a team player', 'lead generation campaigns']:
            self.assertFalse(PEOPLE.search(text), text)
        fit = self.assess('This is an individual contributor role.')
        self.assertIn('The employer describes an individual-contributor role; no team to manage', fit['gaps'])

    def test_a_lower_level_name_in_the_text_is_a_caution(self):
        fit = self.assess('As a Performance Marketing Specialist, you will set up campaigns.', 'Performance Marketing Manager')
        self.assertTrue(any('specialist role' in gap for gap in fit['gaps']))
        self.assertFalse(any('specialist role' in gap for gap in self.assess('Work with the senior analyst on reports.')['gaps']))

    def test_stated_hours_and_overlap_are_a_caution(self):
        for text in ['The shift is 1:30 PM - 10:30 PM IST.', 'At least three hours of overlap with US Eastern Time is needed.']:
            self.assertTrue(any('Working hours' in gap for gap in self.assess(text)['gaps']), text)
        self.assertFalse(any('Working hours' in gap for gap in self.assess('Our teams overlap with product and sales.')['gaps']))

    def test_tools_under_a_nice_to_have_heading_or_given_as_examples_are_not_asks(self):
        self.assertTrue(any('hubspot' in gap.lower() for gap in self.assess('Requirements. Hands-on experience with HubSpot is required.')['gaps']))
        self.assertFalse(any('hubspot' in gap.lower() for gap in self.assess('Nice to have. Certifications. Hands-on experience with HubSpot.')['gaps']))
        self.assertFalse(any('hubspot' in gap.lower() for gap in self.assess('Requirements. Experience with automation tools such as HubSpot is required.')['gaps']))

    def test_growth_titles_need_marketing_evidence_and_sales_work_stays_out(self):
        from scripts.engine import marketing_work
        self.assertTrue(marketing_work('Head of Growth', 'Own marketing strategy. Run paid media campaigns and SEO. Lead marketing planning and the marketing budget.'))
        self.assertFalse(marketing_work('Vice President, Growth', 'Hunt, pitch and close new business. Respond to RFPs. Work with marketing. Partner with marketing on decks. Own revenue targets.'))
        self.assertFalse(marketing_work('Growth Manager', 'Own expansion revenue with the product team. Marketing is a partner team. Marketing reviews prompts.'))
        agency = 'We are a marketing group. Our marketing platform leads. Marketing matters. ' * 2 + 'Own business development, new business pitches, RFP responses, consultative selling and revenue targets.'
        self.assertFalse(marketing_work('Vice President, Growth, India', agency))


class ContributorTests(unittest.TestCase):
    def test_senior_individual_contributor_roles_are_listed_when_the_user_is_open_to_them(self):
        from scripts.engine import contributor_title, contributor_level
        for title in ['Senior Growth Marketer', 'Performance Marketing Specialist', 'SEO Specialist', 'Growth Strategist (Retention)', 'Staff Product Marketer']:
            self.assertTrue(contributor_title(title), title)
            self.assertTrue(eligible(title, 'Bengaluru, India', description(), CURRENT), title)
            self.assertFalse(eligible(title, 'Bengaluru, India', description(), PROFILE), title)
        for title in ['Assistant Manager - Performance Marketing', 'Marketing Executive', 'Marketing Associate', 'Marketing Intern', 'Marketing Designer', 'Senior Marketing Analyst', 'Talent Acquisition Specialist', 'Growth Marketing Manager']:
            self.assertFalse(contributor_title(title), title)
        self.assertTrue(contributor_level('Performance Marketing Specialist', 5))
        self.assertTrue(contributor_level('Senior Growth Marketer', 0))
        self.assertFalse(contributor_level('Performance Marketing Specialist', 2))
        self.assertFalse(contributor_level('Performance Marketing Specialist', 0))
        self.assertFalse(contributor_level('Senior Marketing Executive', 2))

    def test_a_contributor_role_is_scored_with_its_own_caution_and_whole_points(self):
        fit = assess(dict(description=description('5+ years in performance marketing.'), title='Performance Marketing Specialist', location='Bengaluru'), CURRENT)
        self.assertIn('Individual-contributor title, below manager level', fit['gaps'])
        self.assertTrue(all(isinstance(category['points'], int) for category in fit['categories']))
        self.assertEqual(sum(category['points'] for category in fit['categories']), fit['total'])
        self.assertIsNone(assess(dict(description=description('1-2 years of experience.'), title='Performance Marketing Specialist', location='Bengaluru'), CURRENT))
        eight = assess(dict(description=description('8+ years in growth marketing.'), title='Growth Marketing Manager', location='Bengaluru'), CURRENT)
        self.assertTrue(all(isinstance(category['points'], int) for category in eight['categories']))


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


class RuleChangeTests(unittest.TestCase):
    def test_rule_change_drops_unselected_roles_only_from_completely_read_feeds(self):
        import shutil, tempfile
        from unittest.mock import patch
        from scripts import engine
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / 'config').mkdir(); (root / 'site/data').mkdir(parents=True)
        (root / 'config/profile.json').write_text(json.dumps(PROFILE))
        (root / 'config/sources.json').write_text(json.dumps(dict(boards=[dict(kind='ashby', slug='a', company='Read'), dict(kind='ashby', slug='b', company='Failed')])))
        stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        old = lambda company: dict(id=company, url=f'https://jobs.ashbyhq.com/{company}/1', company=company, title='Growth Marketing Manager', location='Bengaluru', lane='primary', excerpt='', lastConfirmedOpenAt=stamp, fit=dict(total=50, categories=[], supported=[], gaps=[]))
        (root / 'site/data/jobs.json').write_text(json.dumps(dict(jobs=[old('Read'), old('Failed')], observations=[], configurationHash='older-rules', checkedAt=stamp)))
        results = {'Read': 'Complete', 'Failed': 'Partial: HTTP 503'}
        with patch.object(engine, 'collect', lambda board, profile: (board, [], [], results[board['company']])):
            report = engine.scan(root)
        self.assertEqual([job['company'] for job in report['jobs']], ['Failed'])
        self.assertTrue(report['jobs'][0]['refreshState'].startswith('Not returned'))


class ReviewFindingsTests(unittest.TestCase):
    """One case per finding of the matcher review, with the reviewer's own inputs."""
    WORLD = dict(title='Marketing Manager', location='Remote - Worldwide', remote=True)

    def fit(self, text, title='Marketing Manager'):
        return assess(dict(description=description(text), title=title, location='Bengaluru'), PROFILE)

    def gaps(self, text, title='Marketing Manager'):
        return self.fit(text, title)['gaps']

    def scope(self, text, title='Marketing Manager'):
        return next(c['points'] for c in self.fit(text, title)['categories'] if c['name'] == 'Experience and scope')

    def scan_with_failed_feed(self, jobs):
        import shutil, tempfile
        from unittest.mock import patch
        from scripts import engine
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / 'config').mkdir(); (root / 'site/data').mkdir(parents=True)
        (root / 'config/profile.json').write_text(json.dumps(PROFILE))
        (root / 'config/sources.json').write_text(json.dumps(dict(boards=[dict(kind='ashby', slug='b', company='Failed')])))
        stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        stored = [dict(dict(id=str(index), url=f'https://jobs.ashbyhq.com/failed/{index}', company='Failed', location='Bengaluru', lane='primary', excerpt='We build software for finance teams.', lastConfirmedOpenAt=stamp, fit=dict(total=50, categories=[], supported=[], gaps=[])), **job) for index, job in enumerate(jobs)]
        (root / 'site/data/jobs.json').write_text(json.dumps(dict(jobs=stored, observations=[], configurationHash='older-rules', checkedAt=stamp)))
        with patch.object(engine, 'collect', lambda board, profile: (board, [], [], 'Partial: HTTP 503')):
            return engine.scan(root)['jobs']

    def test_01_a_role_admitted_by_its_named_role_stays_listed_when_its_employer_is_not_read(self):
        from scripts.engine import named_role
        evidence = lambda text: dict(total=50, supported=[], gaps=[], categories=[dict(name='Role alignment', weight=15, points=5, evidence=text)])
        kept = self.scan_with_failed_feed([
            dict(title='Campaign, Programs and Events Manager - GCC Programs', roleName='Field Marketing - Campaign, Programs and Events manager'),
            dict(title='Organic Marketing', roleName='Organic Marketing Lead'),
            # Scope stated by the employer: the stored name is the posting title itself.
            dict(title='Performance Marketing Specialist (Fully Remote)', roleName='Performance Marketing Specialist (Fully Remote)'),
            # Records written before the name was stored carry it in their evidence line.
            dict(title='Growth Management - Growth PML | Experience : 5 -12 yrs', fit=evidence("Title names a core focus area (growth); the employer's text names the role: highly driven and analytical Senior Growth Lead")),
            dict(title='Performance Marketing Specialist', fit=evidence("Title names a core focus area; the employer's text names the role: Performance Marketing Specialist (manager scope stated)")),
            # No stored name and none in the text: out of scope, as before.
            dict(title='Organic Marketing Executive'),
            dict(title='Software Engineer', roleName='Marketing Manager'),
        ])
        self.assertEqual(sorted(job['title'] for job in kept), sorted(['Campaign, Programs and Events Manager - GCC Programs', 'Organic Marketing', 'Performance Marketing Specialist (Fully Remote)', 'Growth Management - Growth PML | Experience : 5 -12 yrs', 'Performance Marketing Specialist']))
        self.assertTrue(all(job['refreshState'].startswith('Not returned') and job['roleName'] for job in kept))
        self.assertEqual(named_role('Organic Marketing', 'We are hiring an Organic Marketing Lead to own SEO and content.'), 'Organic Marketing Lead')
        # A newly confirmed job records the name it was admitted under.
        import shutil, tempfile
        from unittest.mock import patch
        from scripts import engine
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / 'config').mkdir()
        (root / 'config/profile.json').write_text(json.dumps(PROFILE))
        (root / 'config/sources.json').write_text(json.dumps(dict(boards=[dict(kind='ashby', slug='a', company='Read')])))
        found = lambda number, title, text: dict(url=f'https://jobs.ashbyhq.com/read/{number}', api='https://api.ashbyhq.com/posting-api/job-board/read', company='Read', title=title, location='Bengaluru', remote=False, posted=dt.datetime.now(dt.timezone.utc).date().isoformat(), description=description(text))
        postings = [found(1, 'Organic Marketing', 'We are hiring an Organic Marketing Lead to own SEO and content.'), found(2, 'Growth Marketing Manager', ''),
                    found(3, 'Performance Marketing Specialist', 'The scope will flex as Specialist or Manager depending on experience.')]
        with patch.object(engine, 'collect', lambda board, profile: (board, postings, postings, 'Complete')):
            names = {job['title']: job.get('roleName') for job in engine.scan(root)['jobs']}
        self.assertEqual(names, {'Organic Marketing': 'Organic Marketing Lead', 'Growth Marketing Manager': None, 'Performance Marketing Specialist': 'Performance Marketing Specialist'})
        posting = dict(title='Organic Marketing', location='India', excerpt='Short.', description='Short.', remote=True)
        self.assertIsNone(search_lane(posting, PROFILE))
        self.assertEqual(search_lane(dict(posting, location='Chennai', roleName='Organic Marketing Lead'), PROFILE), 'primary')
        self.assertIsNone(search_lane(dict(posting, location='Mumbai', roleName='Organic Marketing Lead'), PROFILE))
        # The public data file may carry the stored name.
        validate(dict(schemaVersion=1, candidate='mr.x', profile={'name': 'mr.x'}, jobs=[dict(url='https://jobs.lever.co/example/1', roleName='Organic Marketing Lead', fit={'total': 0, 'categories': []})]))

    def test_02_a_marketing_role_named_in_another_functions_posting_is_a_different_opening(self):
        from scripts.engine import near_miss
        for title, text in [('Engineering Manager', 'We build things. We are also hiring a Head of Marketing.'), ('Office Manager', 'We are also hiring a Head of Marketing.'),
                            ('Finance Director', 'We are hiring a Marketing Director and you will support them.'), ('Engineering Manager', 'We are hiring a Head of Marketing.'),
                            ('Office Manager', 'We are hiring a Head of Marketing.')]:
            self.assertFalse(eligible(title, 'Chennai', text, PROFILE), title)
        for title in ['Engineering Manager', 'Office Manager', 'Finance Director', 'Sales Director']:
            self.assertFalse(near_miss(title), title)
        # The level word stands beside no other function, so the employer's sentence may still supply the marketing word.
        self.assertTrue(eligible('Media Planning Manager - Content & Creator Partnership', 'Chennai', 'We are looking for an Influencer Marketing Manager to lead creator programs.', PROFILE))

    def test_03_a_reporting_line_another_opening_or_a_negation_is_not_this_roles_name(self):
        from scripts.engine import named_role
        for title, text in [('Growth Marketer', 'As an integral part of the Growth Marketing team reporting to the Head of Marketing, you will run experiments.'),
                            ('Marketing Generalist', 'As the first marketing hire reporting to our Head of Growth, you will do everything.'),
                            ('Digital Marketing', 'Our recruiting team is also hiring a Marketing Director, a designer and two engineers.'),
                            ('Digital Marketing', 'We are hiring a Marketing Director, a designer and two engineers.'),
                            ('Digital Marketing', 'We are not looking for a Marketing Manager who only delegates; we want a doer.'),
                            ('Digital Marketing', "We aren't hiring a Marketing Manager this year.")]:
            self.assertIsNone(named_role(title, text), text)
            self.assertFalse(eligible(title, 'Chennai', text, PROFILE), text)
        for title, text, name in [('Digital Marketing', 'We are looking for a Director of Performance Marketing to own paid.', 'Director of Performance Marketing'),
                                  ('Demand Generation', 'We are hiring a Head of Demand Generation for our India team.', 'Head of Demand Generation'),
                                  ('Growth Management - Growth PML', 'We are looking for a highly driven and analytical Senior Growth Lead to own growth.', 'highly driven and analytical Senior Growth Lead'),
                                  ('Growth Management', 'We are looking for a strategic, hands-on, and data-driven Growth Manager to scale acquisition.', 'data-driven Growth Manager'),
                                  ('APAC Performance Marketer', 'We\u2019re hiring a Paid Media Manager to scale our paid acquisition across the full funnel.', 'Paid Media Manager'),
                                  ('Organic Marketing', 'As our Organic Marketing Lead, you will own SEO.', 'Organic Marketing Lead')]:
            self.assertEqual(named_role(title, text), name, text)

    def test_04_an_ordinary_sentence_does_not_state_manager_scope_and_the_level_is_read_from_the_title(self):
        from scripts.engine import named_role, DUAL_LEVEL
        for title, text in [('SEO Specialist', 'In this role you will work with our content strategist to lead keyword research.'),
                            ('Digital Marketing Executive', 'In this role you will support the senior marketing executive to lead campaigns.'),
                            ('Performance Marketing', 'The position reports to the marketing analyst to manager ratio committee.')]:
            self.assertIsNone(named_role(title, text), text)
            self.assertFalse(eligible(title, 'Chennai', description(text), PROFILE), text)
        for text in ['The scope will flex as Specialist or Manager depending on experience.', 'Designation: Executive / Manager', 'The scope of this role is specialist or manager depending on experience.']:
            self.assertTrue(DUAL_LEVEL.search(text), text)
        stated = 'The scope will flex as Specialist or Manager depending on experience.'
        name = named_role('Performance Marketing Specialist (Fully Remote)', stated)
        self.assertEqual(name, 'Performance Marketing Specialist (Fully Remote)')
        self.assertNotIn('manager scope stated', name)
        fit = self.fit(stated, 'Performance Marketing Specialist')
        self.assertTrue(any('below manager level' in gap for gap in fit['gaps']))
        self.assertEqual(self.scope(stated, 'Performance Marketing Specialist'), self.scope('', 'Performance Marketing Manager') - 5)
        self.assertFalse(any('manager scope stated' in category['evidence'] for category in fit['categories']))
        named = self.fit('We are hiring an Organic Marketing Lead to own SEO and content.', 'Organic Marketing')
        self.assertFalse(any('below' in gap for gap in named['gaps']))

    def test_05_lifecycle_brand_and_sem_yield_to_another_functions_word(self):
        from scripts.engine import title_eligible, title_function
        for title in ['Manager, Software Development Lifecycle', 'Product Lifecycle Manager', 'Asset Lifecycle Manager', 'Employee Lifecycle Manager', 'Contract Lifecycle Management Lead',
                      'Brand Protection Manager', 'Brand Store Manager', 'Scanning Electron Microscope (SEM) Lab Manager', 'Lifecycle Value Manager (Enterprise Customer Success/ Expansion), UK']:
            self.assertFalse(title_eligible(title), title)
            self.assertEqual(title_function(title), 'other', title)
            self.assertFalse(eligible(title, 'Chennai', description(), PROFILE), title)
        for title in ['Store Manager - Brand Outlet', 'Lifecycle Manager - Hardware', 'Brand Ambassador Lead']:
            self.assertFalse(title_eligible(title), title)
        for title in ['Product & Brand Manager', 'Brand and Partnerships Lead', 'Program Manager, Brand Programs (Contract)', 'Lifecycle Marketing Manager', 'Lifecycle Manager', 'Lifecycle Operations Manager', 'Senior Manager, CRM & Lifecycle', 'Brand Manager', 'Sr. Manager, Brand', 'Manager - Branding',
                      'Community & Brand Lead', 'Head of Brand', 'SEM Manager', 'Head of SEO & SEM', 'Product Marketing Manager, Lifecycle', 'Brand Marketing Manager - Stores']:
            self.assertTrue(title_eligible(title), title)

    def test_06_india_must_be_named_in_the_sentence_that_holds_the_limit(self):
        valid = description()
        self.assertTrue(international_eligible('Marketing Manager', 'Remote - Worldwide', valid, True, PROFILE))
        self.assertFalse(international_eligible('Marketing Manager', 'Remote - Worldwide', valid + 'You must reside in the United States. Our engineering hub is in India.', True, PROFILE))
        self.assertFalse(international_eligible('Marketing Manager', 'Remote - Worldwide', valid + 'Our engineering hub is in India. You must reside in the United States.', True, PROFILE))
        for text in ['You must reside in India or the United States.', 'Candidates must be located in the U.S. or India.', 'You must be based in APAC; India preferred.']:
            self.assertTrue(international_eligible('Marketing Manager', 'Remote - Worldwide', valid + text, True, PROFILE), text)

    def test_07_a_denied_or_past_individual_contributor_statement_is_not_one(self):
        ic = 'The employer describes an individual-contributor role; no team to manage'
        for text in ['This is not an individual contributor role; you will manage a team of five marketers.',
                     'Starting as a strategic individual contributor, you will lay the foundational groundwork before building a team.',
                     'You have grown from individual contributor to leading a team.']:
            gaps = self.gaps(text)
            self.assertNotIn(ic, gaps, text)
            self.assertFalse(any('People-management' in gap for gap in gaps), text)
        self.assertEqual(self.scope('This is not an individual contributor role; you will manage a team of five marketers.'), 18)
        for text in ['This is a hands-on individual contributor role.', 'In this Senior Staff individual contributor role you own paid.', 'We want a senior individual contributor who owns the funnel.',
                     'This role has no direct reports.', 'This is an individual contributor role.']:
            self.assertIn(ic, self.gaps(text), text)

    def test_08_grades_above_manager_count_whatever_their_spelling(self):
        from scripts.engine import title_eligible
        for title in ['Assistant Vice President - Marketing', 'Assistant General Manager - Marketing', 'GM - Marketing', 'AGM - Marketing', 'DGM - Marketing', 'President - Marketing',
                      'Vice-President Marketing', 'Chief Brand Officer', 'Chief Growth Officer', 'AVP - Marketing', 'Deputy General Manager Marketing', 'Vice President - Marketing',
                      'General Manager - Marketing', 'Asst. Vice President - Marketing', 'AGM / DGM - Digital Marketing']:
            self.assertTrue(title_eligible(title), title)
            self.assertTrue(eligible(title, 'Chennai', description(), PROFILE), title)
        fit = self.fit('', 'AGM - Marketing')
        self.assertFalse(any('below' in gap for gap in fit['gaps']))
        for title in ['AGM - Marketing', 'Assistant Vice President - Marketing', 'President - Marketing', 'Deputy General Manager Marketing']:
            self.assertEqual(role_alignment(title, PROFILE)[0], 12, title)
        self.assertEqual(role_alignment('DGM - Performance Marketing', PROFILE)[0], 15)
        for title in ['Assistant Manager - Marketing', 'Assistant Marketing Manager', 'Marketing Assistant to the Vice President', 'Assistant to the General Manager - Marketing', 'GM - Sales']:
            self.assertFalse(title_eligible(title), title)

    def test_09_demand_gen_abm_marketer_and_spelled_out_seo_titles_count(self):
        from scripts.engine import title_eligible, marketing_work
        for title in ['Head of Demand Gen', 'Demand Gen Lead', 'ABM Manager', 'Senior Manager, ABM', 'Lead Performance Marketer', 'Senior Manager - Search Engine Optimization',
                      'Account-Based Marketing Manager', 'Head of Account Based Marketing', 'Director, Demand Generation']:
            self.assertTrue(title_eligible(title), title)
            self.assertEqual(search_lane(dict(title=title, location='Chennai', description=description(), remote=False), PROFILE), 'primary', title)
            self.assertTrue(marketing_work(title, 'Own the number.'), title)
        for title in ['Performance Marketer', 'Demand Gen Specialist', 'ABM Analyst', 'Search Engine Optimization Executive', 'Account Manager', 'Enterprise Account Director']:
            self.assertFalse(title_eligible(title), title)

    def test_10_abbreviated_assistant_and_junior_managers_stay_out(self):
        from scripts.engine import title_eligible, near_miss
        for title in ['Asst. Manager - Marketing', 'Jr. Manager - Marketing', 'Asst Manager - Marketing', 'Jr Marketing Manager', 'Assistant Manager - Marketing', 'Junior Marketing Manager']:
            self.assertFalse(title_eligible(title), title)
            self.assertFalse(near_miss(title), title)
            self.assertFalse(eligible(title, 'Chennai', description('We are hiring a Marketing Manager to own paid.'), PROFILE), title)
        for title in ['Sr. Manager - Marketing', 'Sr Marketing Manager', 'Asst. Manager / Manager - Performance Marketing', 'Manager - Marketing']:
            self.assertTrue(title_eligible(title), title)
        self.assertFalse(title_eligible('Sr.Product Manager – Marketing OS, LeadGen'))

    def test_11_people_management_needs_people_as_the_object(self):
        from scripts.engine import PEOPLE
        for text in ['Proven experience leading teams of marketers.', 'lead cross-functional teams', 'Mentor junior marketers', 'managing teams of 5+', 'mentoring and coaching junior marketers',
                     'managing a group of performance marketers', 'Lead a team of five marketers']:
            self.assertTrue(PEOPLE.search(text), text)
        for text in ['You will be managing budgets and reporting to finance managers.', 'managing stakeholders, including senior managers', 'managing campaigns for account managers',
                     'Work with vertical leads and sales teams to identify audiences', 'partner with lead generation teams', 'manage relationships with teams',
                     'mentorship programs and a learning budget', 'lead generation campaigns', 'You are a team player']:
            self.assertFalse(PEOPLE.search(text), text)
        base = 'Own paid media, SEO, demand generation, pricing, analytics and budget for a B2B SaaS software platform. Use Google Ads, Meta Ads and Zoho CRM. ' * 6
        gap = lambda text: any('People-management' in g for g in assess(dict(description=base + text, title='Marketing Manager', location='Bengaluru'), PROFILE)['gaps'])
        self.assertFalse(gap('Proven experience leading teams of marketers.'))
        self.assertTrue(gap('You will be managing budgets and reporting to finance managers.'))

    def test_12_a_lower_level_name_must_be_the_roles_own(self):
        from scripts.engine import LOWER_LEVEL
        for text in ['Our team has a dedicated SEO analyst, a designer and a writer.', 'You will act as a mentor to the marketing associate.', 'Position: Marketing Manager\nReports to an executive.',
                     'Position: Marketing Manager Reports to an executive.']:
            self.assertIsNone(LOWER_LEVEL.search(text), text)
            self.assertFalse(any('it may sit below' in gap for gap in self.gaps(text)), text)
        self.assertEqual(self.scope('Our team has a dedicated SEO analyst, a designer and a writer.'), self.scope(''))
        self.assertTrue(any('calls this a specialist role' in gap for gap in self.gaps('As a Performance Marketing Specialist, you will set up campaigns.')))
        self.assertTrue(any('calls this an analyst role' in gap for gap in self.gaps('We are hiring a Marketing Analyst to report on spend.')))
        self.assertTrue(any('calls this an executive role' in gap for gap in self.gaps('Designation: Digital Marketing Executive.')))

    def test_13_the_pronoun_us_and_a_shift_in_budget_are_not_working_hours(self):
        from scripts.engine import HOURS
        for text in ['We need you to help us shift budget toward paid social.', 'Ensure no overlap between paid and organic for US campaigns', 'Our UK shift in strategy', 'Night shifts are not required',
                     'Our teams overlap with product and sales.']:
            self.assertIsNone(HOURS.search(text), text)
            self.assertFalse(any('Working hours' in gap for gap in self.gaps(text)), text)
        for text in ['Shift timings: 2PM -11PM IST', 'rotational shifts', 'overlap with US Eastern morning hours', 'overlap +/- 3 hours with US Eastern Time', 'This role works the US shift.',
                     'Night shift role.', 'The shift is 1:30 PM - 10:30 PM IST.', 'Some overlap with EST is expected.', 'At least three hours of overlap with US Eastern Time is needed.']:
            self.assertTrue(HOURS.search(text), text)

    def test_14_an_inline_preference_does_not_make_the_next_sentence_optional(self):
        tools = lambda text: next((gap for gap in self.gaps(text) if 'not established by the CV' in gap), '').lower()
        first = tools('Experience with Tableau would be a plus. Strong hands-on experience with HubSpot and Marketo is essential.')
        self.assertTrue('hubspot' in first and 'marketo' in first and 'tableau' not in first, first)
        self.assertIn('hubspot', tools('Preferred experience: fintech. Required skills: hands-on experience with HubSpot.'))
        third = tools('Must be proficient in tools including HubSpot and Marketo.')
        self.assertTrue('hubspot' in third and 'marketo' in third, third)
        self.assertEqual(tools('Nice to have. Certifications. Hands-on experience with HubSpot.'), '')
        self.assertEqual(tools('Nice to have: hands-on experience with HubSpot. Hands-on experience with Marketo.'), '')
        self.assertEqual(tools('Requirements. Experience with automation tools such as HubSpot is required.'), '')
        self.assertEqual(tools('Familiarity with marketing automation platforms, ideally including Marketo and HubSpot, and expertise in events.'), '')
        self.assertEqual(tools('Tools knowledge required: Salesforce, HubSpot, or similar CRM and marketing automation systems.'), '')
        run_on = 'Required: hands-on experience with HubSpot ' + 'and with planning field programs for enterprise buyers ' * 6 + 'ideally selling to enterprise accounts.'
        self.assertIn('hubspot', tools(run_on))
        self.assertEqual(tools('Preferred Qualifications. We encourage applicants who may not meet every preferred requirement. Experience using automation tools (preferably HubSpot).'), '')

    def test_15_a_role_name_may_hold_a_comma_or_an_abbreviation(self):
        from scripts.engine import named_role
        cases = [('We are looking for a hands-on, analytical Performance Marketing Manager to own paid.', 'analytical Performance Marketing Manager'),
                 ('We\u2019re looking for a Senior Manager, Performance Marketing to own paid.', 'Senior Manager, Performance Marketing'),
                 ('We are looking for a Sr. Manager - Performance Marketing to own paid.', 'Senior Manager - Performance Marketing'),
                 ('We are looking for a Performance Marketing Manager, based in Chennai, to own paid.', 'Performance Marketing Manager'),
                 ('We are hiring a Performance Marketing Manager.', 'Performance Marketing Manager')]
        for text, name in cases:
            self.assertEqual(named_role('Performance Marketing', text), name, text)
            self.assertTrue(eligible('Performance Marketing', 'Chennai', text, PROFILE), text)
        self.assertIsNone(named_role('Performance Marketing', 'We are looking for a hands-on, analytical Performance Marketing Specialist to own paid.'))

    def test_16_one_passing_mention_of_selling_does_not_outweigh_marketing_channels(self):
        from scripts.engine import marketing_work
        self.assertTrue(marketing_work('Head of Growth', 'Own growth marketing and the marketing budget. Lead marketing campaigns across paid media, SEO and email. Build the marketing team. Partner with sales on new business pipeline.'))
        self.assertTrue(marketing_work('Growth Manager', 'Own growth for the product. Run marketing campaigns across paid social, SEO and lifecycle to hit revenue targets. Report on marketing ROI and marketing attribution.'))
        self.assertFalse(marketing_work('Vice President, Growth', 'Hunt, pitch and close new business. Respond to RFPs. Work with marketing. Partner with marketing on decks. Own revenue targets.'))
        self.assertFalse(marketing_work('Growth Manager', 'Own sales targets in your territory. Marketing sends leads. Marketing runs events. Marketing owns the brand.'))

    def test_17_evergreen_as_a_product_or_team_name_is_not_a_future_opening(self):
        from scripts.engine import title_eligible
        for title in ['SEO Manager - Evergreen Content', 'Head of Marketing, Evergreen', 'Evergreen Content Marketing Manager']:
            self.assertTrue(title_eligible(title), title)
        for title in ['Marketing Manager (Evergreen)', 'Marketing Manager - Evergreen', 'Marketing Manager - Evergreen Requisition', 'Evergreen: Marketing Manager', 'Paid Media Manager (Remote US) - Future Opening',
                      'Join our Marketing Talent Community - Manager', 'Marketing Manager - General Application']:
            self.assertFalse(title_eligible(title), title)

    def test_18_a_level_word_attached_to_another_function_or_a_product_name_is_not_marketing(self):
        from scripts.engine import title_eligible
        for title in ['Lead - Salesforce Marketing Cloud', 'Salesforce Marketing Cloud Lead', 'Delivery Manager - Digital Marketing', 'Process Lead - Digital Marketing Operations', 'Professor & Head - Marketing',
                      'Chief of Staff to CMO', 'FP&A Senior Manager, Marketing', 'Medical Director - Market Access Marketing', 'Industry Principal, Office of the CMO (Regulated Industries)', 'Creative Director, Growth']:
            self.assertFalse(title_eligible(title), title)
            self.assertFalse(eligible(title, 'Chennai', description(), PROFILE), title)
        # A project manager whose only marketing word is 'acquisition' runs customer projects; a shared remit still counts.
        self.assertFalse(title_eligible('IN_RBAI_EMS Acquisition & Customer Project Manager_IN'))
        self.assertTrue(title_eligible('Pre-Sales and Marketing Manager'))
        # 'Marketing Project Manager' left this list in December 2026: the listing review found it is project management (tests/test_listing_review.py, A4).
        for title in ['Marketing Cloud Marketing Manager', 'Medical Marketing Manager', 'Creative Marketing Manager', 'Head of Marketing', 'CMO', 'Director of Marketing Operations', 'Cluster Marketing Manager']:
            self.assertTrue(title_eligible(title), title)

    def test_19_only_a_residency_requirement_restricts_where_the_person_may_live(self):
        from scripts.engine import restricted_elsewhere
        for text in ['You must be comfortable with account-based marketing.', 'You must have experience marketing to buyers in the United States.', 'You are required to travel; team is based in Singapore.']:
            self.assertFalse(restricted_elsewhere(text), text)
            self.assertEqual(search_lane(dict(self.WORLD, description=description(text)), PROFILE), 'international', text)
        for text in ['Must reside in the United States.', 'You must be based in the United States.', 'Candidates must be located in Canada.', 'Only candidates in the United States will be considered.',
                     'You must be authorized to work in the United States.', 'This role is based in Singapore.', 'Applicants need to live in Europe.']:
            self.assertTrue(restricted_elsewhere(text), text)
            self.assertIsNone(search_lane(dict(self.WORLD, description=description(text)), PROFILE), text)

    def test_20_people_from_all_backgrounds_names_no_place(self):
        for text in ['We are looking for people from all backgrounds.', 'We are hiring talent across marketing and sales.', "We're accepting applicants from diverse industries."]:
            self.assertEqual(search_lane(dict(self.WORLD, description=description(text)), PROFILE), 'international', text)
        for text in ['Remote, open to candidates in the United States or Latin America.', 'We are hiring talent across Nigeria and Kenya.', 'Open to applicants within the following countries only.']:
            self.assertIsNone(search_lane(dict(self.WORLD, description=description(text)), PROFILE), text)
        self.assertEqual(search_lane(dict(self.WORLD, description=description('Open to candidates in India, Europe and the Americas.')), PROFILE), 'international')

    def test_21_company_age_and_minimum_age_are_not_experience_asks(self):
        self.assertEqual(experience_range('We have 120 years of heritage. 5+ years of experience.'), (5, 0))
        self.assertEqual(experience_range('Employees must be 18+ years of age. 5+ years of experience.'), (5, 0))
        self.assertEqual(experience_range('20 years of heritage. 5+ years of experience.'), (5, 0))
        self.assertEqual(experience_range('12+ years of experience in marketing.'), (12, 0))
        self.assertEqual(experience_range('Founded 15 years back; requires 6 yrs'), (6, 0))
        self.assertFalse(any('exceeds' in gap for gap in self.gaps('We have 120 years of heritage. 5+ years of experience.')))

    def test_22_the_years_pattern_stays_linear_on_long_whitespace(self):
        import time
        from scripts.engine import YEARS, ENTRY_LEVEL
        started = time.perf_counter()
        self.assertEqual(experience_range('We need 5' + ' \n' * 750 + 'things'), (0, 0))
        self.assertEqual(list(YEARS.finditer('5' + ' ' * 20000 + 'x')), [])
        self.assertIsNone(ENTRY_LEVEL.search('0' + ' ' * 20000 + 'x'))
        self.assertIsNone(ENTRY_LEVEL.search(('1 - ' + ' ' * 200) * 200))
        self.assertLess(time.perf_counter() - started, 1.0)
        for text, expected in {'3-5+ years': (3, 0), '8 to 10 yrs': (8, 10), '5 + years': (5, 0), '4 – 10 years': (4, 10), '6+yrs': (6, 0)}.items():
            self.assertEqual(experience_range(text), expected, text)
        self.assertTrue(ENTRY_LEVEL.search('0 - 2 years'))
