import copy
import datetime as dt
import json
import unittest
from pathlib import Path
from scripts.engine import eligible, assess, reconcile, is_fresh, international_eligible, search_lane, role_alignment, experience_range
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
        posting = dict(base, description=description('Experience with the US market is required. Hands-on experience with Marketo and HubSpot is required.'), posted='2025-08-04')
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
