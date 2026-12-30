"""Rules added after the engine itself was reviewed (December 2026)."""
import datetime as dt
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import connectors, engine, network
from scripts.compensation import extract
from scripts.engine import assess, clean_title, contributor_title, eligible, experience_range, international_eligible, reconcile, restricted_elsewhere, role_alignment, search_lane, title_eligible
from scripts.research_gaps import gaps as research_gaps

CURRENT = json.loads((Path(__file__).resolve().parents[1] / 'config/profile.json').read_text())
BASE = 'Own demand generation and the pipeline for a software platform. ' * 30


def description(requirement=''):
    return ('Lead a team in a B2B SaaS software company. Own paid media, SEO, demand generation, pricing, analytics, budget and cross-functional sales alignment. Use Google Ads, Meta Ads and Zoho CRM. ' * 5) + requirement


def fit(text, title='Marketing Manager', **extra):
    return assess(dict(dict(description=text, title=title, location='Bengaluru'), **extra), CURRENT)


def part(result, name):
    return next(category for category in result['categories'] if category['name'] == name)


def today():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


class ScanTests(unittest.TestCase):
    def project(self, companies, stored=None):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / 'config').mkdir()
        (root / 'site/data').mkdir(parents=True)
        (root / 'config/profile.json').write_text(json.dumps(CURRENT))
        (root / 'config/sources.json').write_text(json.dumps(dict(boards=[dict(kind='ashby', slug=name.lower(), company=name) for name in companies])))
        if stored:
            (root / 'site/data/jobs.json').write_text(json.dumps(stored))
        return root

    def test_f2_a_scan_that_reads_too_few_feeds_writes_nothing_and_fails(self):
        stored = dict(jobs=[], observations=[], checkedAt='2026-01-01T00:00:00+00:00')
        companies = ['A', 'B', 'C', 'D', 'E']

        def reading(good):
            return lambda board, profile: (board, [], [], 'Complete' if board['company'] in good else 'HTTP 503')
        root = self.project(companies, stored)
        path = root / 'site/data/jobs.json'
        before = path.read_bytes()
        with patch.object(engine, 'collect', reading('ABC')):
            with self.assertRaises(SystemExit) as stopped:
                engine.scan(root, 0.8)
        self.assertIn('Only 3 of 5 employer feeds could be read', str(stopped.exception.code))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((root / 'site/data/descriptions.json').exists())
        with patch.object(engine, 'collect', reading('ABCD')):
            self.assertEqual(engine.scan(root, 0.8)['observations'][-1]['sourceFailures'], 1)
        self.assertNotEqual(path.read_bytes(), before)

    def test_e24_one_greenhouse_vacancy_under_two_addresses_is_listed_once(self):
        now = dt.datetime(2026, 12, 30, 12, tzinfo=dt.timezone.utc)
        job = lambda host, hours, number=123: dict(url=f'https://{host}/acme/jobs/{number}', company='Acme', title='Growth Marketing Manager', fit=dict(total=70), lastConfirmedOpenAt=(now - dt.timedelta(hours=hours)).isoformat())
        merged = reconcile([job('boards.greenhouse.io', 6)], [job('job-boards.greenhouse.io', 0)], now)
        self.assertEqual([entry['url'] for entry in merged], ['https://job-boards.greenhouse.io/acme/jobs/123'])
        # Two addresses already stored collapse to the newer one; another posting id is another vacancy.
        merged = reconcile([job('job-boards.greenhouse.io', 1), job('boards.greenhouse.io', 6), job('boards.greenhouse.io', 6, 124)], [], now)
        self.assertEqual(sorted(entry['url'] for entry in merged), ['https://boards.greenhouse.io/acme/jobs/124', 'https://job-boards.greenhouse.io/acme/jobs/123'])

    def test_e27_the_excerpt_keeps_text_after_a_less_than_sign(self):
        root = self.project(['Read'])
        posting = dict(url='https://jobs.ashbyhq.com/read/1', api='https://api.ashbyhq.com/posting-api/job-board/read', company='Read', title='Growth Marketing Manager', location='Bengaluru', remote=False, posted=today(),
                       description='We keep CAC <LTV and grow fast. ' + description())
        with patch.object(engine, 'collect', lambda board, profile: (board, [posting], [posting], 'Complete')):
            job = engine.scan(root)['jobs'][0]
        self.assertTrue(job['excerpt'].startswith('We keep CAC <LTV and grow fast.'))

    def test_e31_a_review_or_news_date_in_the_future_is_reported_not_trusted(self):
        found = research_gaps(dict(jobs=[dict(company='A', availability='confirmed')]), dict(newsWindowDays=90, companies={'A': dict(reviewedAt='2027-12-29', news=[dict(date='2027-03-01')])}), dt.date(2026, 12, 30))
        self.assertEqual((found['stale'], found['oldNews']), (['A'], ['A']))


class ExperienceTests(unittest.TestCase):
    def test_e2_a_two_to_three_year_horizon_is_not_an_entry_level_ask(self):
        for text in ['Over the next 2-3 years you will build and lead the marketing team.', 'We grew fivefold in the last 2-3 years.', 'You will own a 1-2 year roadmap.', 'Minimum 2-3 years in a people-management role.']:
            result = fit(description(text), 'Head of Marketing')
            self.assertIsNotNone(result, text)
            self.assertFalse(any('tops out' in gap for gap in result['gaps']), text)
        # An entry-level ask still keeps the role out, with or without the word "experience", also beside a horizon.
        for text in ['0-2 years of experience is enough.', '1-2 years in digital marketing.', 'Experience: 2-3 years', 'Over the next 2-3 years we will grow. You bring 1-3 years of experience.']:
            self.assertIsNone(fit(description(text), 'Head of Marketing'), text)

    def test_e6_the_founders_or_the_companys_years_are_not_the_ask(self):
        for text, expected in {'Our founders bring 25+ years of experience building consumer apps. You have 3+ years in paid social.': (3, 0),
                               'With over 20 years of experience, Acme is a leader in logistics. 5+ years of experience required.': (5, 0),
                               'With more than 15 years of industry experience, Acme Labs helps brands grow. 5+ years of experience required.': (5, 0),
                               'Stock options vest over 4 years. 2+ years of experience in SEO.': (2, 0),
                               # The reader's years stay an ask, whatever follows the comma.
                               'With over 10 years of experience, you have led teams.': (10, 0), 'With 10+ years of experience, You are a leader.': (10, 0),
                               'A leader with over 10 years of experience, Python is a plus.': (10, 0)}.items():
            self.assertEqual(experience_range(text), expected, text)
        self.assertIsNone(fit(description('Stock options vest over 4 years. 2+ years of experience in paid media.'), 'Performance Marketing Specialist'))

    def test_e1_a_half_year_in_the_ask_is_read_as_its_whole_years(self):
        for text, expected in {'2.5+ years of experience in SEO.': (2, 0), '3.5 to 5.5 years of experience.': (3, 5), 'We grew 4.5 times. 6+ years of experience.': (6, 0)}.items():
            self.assertEqual(experience_range(text), expected, text)


class TitleTests(unittest.TestCase):
    def test_e3_another_functions_title_with_a_marketing_part_is_not_a_marketing_contributor(self):
        for title in ['Senior Analyst, Marketing', 'Senior Analyst (Marketing)', 'Senior Data Scientist, Marketing', 'Senior Data Scientist - Marketing Analytics', 'Senior Counsel, Marketing', 'Senior Accountant - Marketing',
                      'Senior Consultant - Marketing', 'Senior Content Writer - Marketing', 'Senior Video Editor - Marketing', 'Senior Architect - Marketing Technology']:
            self.assertFalse(contributor_title(title), title)
            self.assertIsNone(search_lane(dict(title=title, location='Bengaluru', remote=False, description=description('5+ years of experience.')), CURRENT), title)
        for title in ['Performance Marketing Specialist', 'Specialist, Performance Marketing', 'Senior Growth Marketer']:
            self.assertTrue(contributor_title(title), title)

    def test_e13_a_department_that_names_marketing_does_not_veto_a_growth_title(self):
        lane = lambda title, department: search_lane(dict(title=title, department=department, location='Bengaluru', description=description(), remote=False), CURRENT)
        for title, department in [('Head of Growth', 'Sales & Marketing'), ('Growth Manager', 'Marketing & Sales'), ('CMO', 'Business'), ('Paid Social Manager', 'Product')]:
            self.assertEqual(lane(title, department), 'primary', (title, department))
        for title, department in [('Head of Growth', 'Sales'), ('Growth Manager', 'Product'), ('Head of Growth', 'Business Development')]:
            self.assertIsNone(lane(title, department), (title, department))

    def test_e14_a_requisition_code_or_business_unit_after_a_general_marketing_title_is_not_a_specialism(self):
        for title in ['Head of Global Marketing_MPIN', 'Marketing Director, Fermi Test Prep', 'Marketing Manager (m/f/d)', 'Marketing Manager - Remote', 'IN_Bosch Rexroth India_Assistant Manager / Deputy Manager_Marketing']:
            self.assertEqual(role_alignment(title, CURRENT)[0], 12, title)
        self.assertEqual(role_alignment(clean_title('Head of Global Marketing_MPIN'), CURRENT)[0], 12)
        for title in ['Product Marketing Manager - India', 'Marketing Manager, Content', 'Marketing Manager - Events', 'Director of Marketing, Product', 'Marketing Manager - Partner Programs']:
            self.assertEqual(role_alignment(title, CURRENT)[0], 5, title)
        self.assertEqual(role_alignment('Marketing Manager, Growth', CURRENT)[0], 15)

    def test_e30_an_art_director_is_design_and_mgr_is_a_manager(self):
        for title in ['Art Director, Marketing', 'Marketing Art Director', 'Brand Art Director']:
            self.assertFalse(title_eligible(title) or contributor_title(title), title)
        for title in ['Sr. Mgr - Marketing', 'Marketing Mgr', 'Video Marketing Manager']:
            self.assertTrue(title_eligible(title), title)


class ScopeTests(unittest.TestCase):
    def test_e5_teams_that_use_a_product_and_denied_reports_are_not_people_management(self):
        def established(text):
            return not any('People-management' in gap or 'no team to manage' in gap for gap in fit(BASE + text)['gaps'])
        for text in ['We are focused on building a product that teams enjoy using.', 'The agency sets up technology-led agency teams for its clients.', 'You will work with our product-led growth teams.',
                     'We are building the platform that helps teams plan campaigns.', 'This role has no people management responsibilities.', 'You will not have direct reports.', 'You will not manage a team.']:
            self.assertFalse(established(text), text)
        for text in ['You will manage a team of four performance marketers.', 'Build and lead a high-performing growth team.', 'You will have three direct reports.', 'Lead the product marketing team.', 'You will not only manage a team but also run campaigns.',
                     'Team handling experience is a must.', 'Should have handled a team of 5+.', 'Lead a pod of 3 marketers.']:
            self.assertTrue(established(text), text)

    def test_e9_the_verbs_excel_and_prompting_are_not_tools(self):
        tools = lambda text: part(fit(BASE + text, 'Growth Marketing Manager'), 'Tools and analysis')
        for text in ['You excel at cross-functional collaboration and thrive in ambiguity.', 'We want people who excel in a fast-paced environment.', 'Our customers keep prompting us to move faster.']:
            self.assertEqual((tools(text)['points'], tools(text)['evidence']), (6, 'The listing names no specific tools; neutral'), text)
        self.assertIn('Spreadsheet modelling', tools('Proficiency with Excel or Google Sheets is required.')['evidence'])
        self.assertIn('AI tools and agents', tools('Strong prompting skills are expected.')['evidence'])

    def test_e15_a_senior_posting_that_calls_the_hire_a_marketing_executive_is_not_below_manager_level(self):
        for title, text in [('VP Marketing', 'We are seeking a seasoned marketing executive to lead our global team.'), ('Head of Marketing', 'Acme is hiring a senior marketing executive to build the function.')]:
            self.assertFalse(any('calls this' in gap for gap in fit(description(text), title)['gaps']), title)
        low = fit(description('As a Performance Marketing Specialist, you will run campaigns. 5+ years of experience.'), 'Performance Marketing Manager')
        self.assertTrue(any('specialist role' in gap for gap in low['gaps']))

    def test_e20_each_extra_year_asked_costs_the_same_number_of_points(self):
        points = [part(fit(description(f'{years}+ years in growth marketing.'), 'Growth Marketing Manager'), 'Experience and scope')['points'] for years in (8, 9, 10, 11, 12)]
        self.assertEqual(points, [17, 14, 11, 8, 5])

    def test_e23_us_market_experience_written_with_full_stops_is_overlap(self):
        for text in ['Experience marketing to U.S. buyers is required.', 'Experience marketing to US buyers is required.']:
            self.assertIn('US-market experience', fit(description(text), 'Growth Marketing Manager')['supported'])
        self.assertFalse(any('market experience' in item for item in fit(description('Experience in user research.'))['supported']))

    def test_e29_the_tools_evidence_names_the_tools_that_cost_points(self):
        text = BASE + 'Hands-on experience with Google Ads is required. Hands-on experience with HubSpot is required. Hands-on experience with Marketo is required.'
        self.assertEqual(part(fit(text), 'Tools and analysis')['evidence'], 'Google Ads; asks for hubspot, marketo')
        self.assertEqual(part(fit(text), 'Tools and analysis')['points'], 0)

    def test_lifecycle_counts_only_as_lifecycle_marketing(self):
        base = 'Own the roadmap and the calendar for a software company, with budget and ROI. ' * 12
        credited = lambda text: 'Demand and lifecycle' in part(fit(base + text), 'Responsibilities')['evidence']
        for text in ['Embed sustainability through every stage of the project lifecycle.', 'Vendor Lifecycle & Risk Management.', 'Track the invoice lifecycle.', 'You will oversee the complete creator lifecycle.', 'Own the product lifecycle.',
                     'Manage HubSpot properties, lists, lifecycle stages and data quality.', 'Set data standards such as naming, tagging and lifecycle definitions.']:
            self.assertFalse(credited(text), text)
        for text in ['Own lifecycle marketing.', 'Product lifecycle marketing experience.', 'Growth across the customer lifecycle.', 'Segments based on behavior, customer lifecycle stage and value.', 'Own the email and lifecycle strategy.', 'Lead lifecycle campaigns.', 'Lead lifecycle clarity.']:
            self.assertTrue(credited(text), text)

    def test_industry_describes_the_employer_and_is_one_reading_per_employer(self):
        base = 'Own demand generation, SEO and the pipeline with the team. ' * 20
        points = lambda text: part(fit(base + text), 'Industry')['points']
        for text in ['You will drive the adoption of AI-powered automation.', 'A global brand through AI-driven innovation.', 'Knowledge of a CRM and a marketing automation platform.', 'We build growth systems for B2B software companies.',
                     'Judge the combined result, not a single platform metric.', 'Experience in healthtech, FMCG, D2C, fintech or e-commerce.', 'Set up the Conversions API and Marketing Cloud.']:
            self.assertEqual(points(text), 3, text)
        for text in ['Acme is a B2B SaaS company.', 'Our AI-powered platform helps teams.', 'Acme builds software for schools.', 'We are a fintech powerhouse.', 'Acme is a technology company.', 'AI-driven agents that help plant operators.', '5+ years in B2B SaaS marketing.']:
            self.assertEqual(points(text), 10, text)
        jobs = [dict(company=name, fit=fit(base + text)) for name, text in [('A', 'Acme is a B2B SaaS company.'), ('A', ''), ('B', '')]]
        before = [job['fit']['total'] for job in jobs]
        engine.align_industry(jobs)
        self.assertEqual([part(job['fit'], 'Industry')['points'] for job in jobs], [10, 10, 3])
        self.assertEqual([job['fit']['total'] for job in jobs], [before[0], before[1] + 7, before[2]])
        self.assertTrue(all(job['fit']['total'] == sum(category['points'] for category in job['fit']['categories']) for job in jobs))

    def test_a_role_whose_only_matched_word_is_read_in_another_sense_stays_with_no_credit(self):
        text = 'We are looking for an Influencer Marketing Manager to own the complete creator lifecycle across categories. ' * 10
        result = fit(text, 'Media Planning Manager - Content')
        self.assertEqual((part(result, 'Responsibilities')['points'], part(result, 'Responsibilities')['evidence']), (0, 'No responsibility from the profile is named'))
        self.assertIsNone(fit('We are looking for an Influencer Marketing Manager to own creators across categories. ' * 10))

    def test_a_long_list_of_examples_or_similar_tools_is_not_an_ask(self):
        asks = lambda text: [gap for gap in fit(BASE + text)['gaps'] if gap.startswith('Asks for')]
        for text in ['Hands-on with CRM tools (e.g. Outreach, Salesloft, Apollo, Clay, ZoomInfo, Sales Navigator, HubSpot, Salesforce or related tools).',
                     'Experience with our tech stack: Iterable, Hubspot, Zapier, Segment, Salesforce, Pardot, Google Analytics, Looker, and/or similar tools.']:
            self.assertEqual(asks(text), [], text)
        self.assertEqual(asks('Hands-on experience with HubSpot, Outreach and Salesforce is required.'), ['Asks for hubspot, salesforce; not established by the CV'])
        self.assertEqual(asks('Hands-on Salesforce experience is required, and you will present to the board, to clients and to partners or similar groups.'), ['Asks for salesforce; not established by the CV'])


class PlaceTests(unittest.TestCase):
    def test_e7_living_in_india_or_knowing_ms_office_does_not_exclude_a_remote_india_role(self):
        place = 'India (fully remote India)'
        for text in ['This is a fully remote role. You must reside in India.', 'You must reside in India and have a stable connection.', 'You must reside in India\nStrong communication skills.', 'You must reside in India (Remote).', 'Must be proficient in Google Workspace and MS Office.', 'You only need a laptop; there is no office.']:
            self.assertTrue(eligible('Growth Marketing Manager', place, description(text), CURRENT), text)
        for text in ['Must relocate to our office.', 'You must reside in Mumbai and attend the office twice a week.', 'You must reside in India and attend the office twice a week.', 'You must reside in India, Mumbai preferred.',
                     'You must reside in India (Pune).', 'You must reside in India near Pune.', 'Must know MS Office and come to the office on Mondays.', 'You are required to relocate to Delhi.', 'This is a hybrid role.']:
            self.assertFalse(eligible('Growth Marketing Manager', place, description(text), CURRENT), text)

    def lane(self, text='', location='Remote - Worldwide', title='Marketing Manager'):
        return search_lane(dict(title=title, location=location, remote=True, description=description(text)), CURRENT)

    def test_e8_other_peoples_locations_and_a_general_work_right_do_not_restrict_a_worldwide_role(self):
        for text in ['Must be comfortable collaborating with teams located across multiple time zones.', 'You will need to manage agencies based in the US and Europe.',
                     'Must have experience working with stakeholders based in different regions.', 'Applicants must be authorized to work in their country of residence.',
                     'We use E-Verify to confirm that new hires are authorized to work in the United States.', 'If you are based in the United States, you will be asked for proof of the right to work in the U.S.',
                     'Our team works remotely across the US, Canada and Europe.']:
            self.assertFalse(restricted_elsewhere(text), text)
            self.assertEqual(self.lane(text), 'international', text)
        for text in ['Must reside in the United States.', 'Must currently reside in the U.S.', 'You must be located in Europe.', 'Applicants must be authorized to work in the United States.', 'Applicants must be authorized to work in the country.',
                     'Must be authorized to work in their country of residence and based in Canada.', 'You must join our team based in New York.', 'Only US citizens may apply.', 'You must manage agencies based in the US and live in Germany.',
                     'If you are not authorized to work in the United States, we cannot consider you.', 'This role is remote in the US.', 'You will work remotely across the US.']:
            self.assertTrue(restricted_elsewhere(text), text)
            self.assertIsNone(self.lane(text), text)

    def test_e10_a_country_beside_the_scope_word_or_india_named_in_another_sense_still_limits_the_role(self):
        for location in ['Remote - Anywhere (US)', 'APAC (excluding India) (remote)', 'Remote - Australia (APAC)', connectors.remote_label('APAC (excluding India)', True)]:
            self.assertFalse(international_eligible('Marketing Manager', location, description(), True, CURRENT), location)
            self.assertIsNone(self.lane(location=location), location)
        for text in ['This role is based in Singapore, our APAC headquarters.', 'You must be located in the US and comfortable working with our offshore team in India.',
                     'Unfortunately we are unable to hire in India at this time.', "We don't currently hire in India.", 'This position is open to U.S. citizens and lawful permanent residents.', 'You must be based in Southeast Asia.']:
            self.assertIsNone(self.lane(text), text)
        for text in ['You must be based in APAC; India preferred.', 'You must be located in India or the UK.', 'You must be based in Asia.']:
            self.assertEqual(self.lane(text), 'international', text)
        for location in ['Remote (APAC)', 'Remote - EMEA, APAC', 'Remote (Global)', 'Anywhere (US or India)']:
            self.assertIsNotNone(self.lane(location=location), location)

    def test_e22_a_time_zone_band_ending_at_indias_own_offset_includes_india(self):
        for text in ['This role requires you to be based within UTC+2 to UTC+5:30.', 'Work between UTC+5 and UTC+5:30.']:
            self.assertEqual(self.lane(text), 'international', text)
        for text in ['Based within UTC+6 to UTC+10.', 'Based within UTC-3:30 to UTC+5:00.']:
            self.assertIsNone(self.lane(text), text)


class CautionTests(unittest.TestCase):
    HOURS = 'Working hours or a time-zone overlap are specified; check the shift before pursuing'
    TRAVEL = 'Travel is part of the role; check how often and where before pursuing'
    CONTRACT = 'A fixed-term or contract engagement is stated; confirm the length, renewal and benefits'

    def test_e19_working_hours_wording(self):
        for text in ['Shift: US timings.', 'Should be comfortable working in the US time zone.', 'This role works EST hours.', 'Work Timings: 5:30am to 2:30pm', 'Working hours: 2 PM - 11 PM', 'Comfort with an agreed working-hour overlap.',
                     'Expect overlap with US leadership.', 'Some overlap with European and American working hours comes with the job.']:
            self.assertIn(self.HOURS, fit(description(text))['gaps'], text)
        for text in ['Collaborate across time zones.', 'Join us at 5pm to 6pm for a webinar.', 'Help us with timing and hours of content.', 'No overlap with US teams is needed.']:
            self.assertNotIn(self.HOURS, fit(description(text))['gaps'], text)

    def test_stated_travel_is_a_caution(self):
        for text in ['You should expect to travel roughly 20% of the time.', 'About 20% travel.', 'Occasional travel up to 10% for team gatherings.', 'A remote role with periodic travel for conferences.', 'Willingness to travel for events across India.', 'Travel: up to 30%', 'Travel is required.']:
            self.assertIn(self.TRAVEL, fit(description(text))['gaps'], text)
        for text in ['Simplifying the experience of travel for everyone.', 'Travel Policy and insurance.', 'Familiarity with the travel tech industry.', 'No travel is required.', 'You are not required to travel.', 'Bookings in the travel industry grew 20%.', 'Get a 20% travel discount.']:
            self.assertNotIn(self.TRAVEL, fit(description(text))['gaps'], text)

    def test_a_contract_engagement_is_a_caution(self):
        for text in ['PS: This a 12-month fixed term contract position.', 'This is a contract role.', 'Hired on a contract basis for six months.', 'Contract Type: We prefer B2B, but are flexible.']:
            self.assertIn(self.CONTRACT, fit(description(text))['gaps'], text)
        for text in ['Contract roles are not eligible for benefits.', 'Grow annual contract value.', 'Support contract negotiation.']:
            self.assertNotIn(self.CONTRACT, fit(description(text))['gaps'], text)
        self.assertIn(self.CONTRACT, fit(description(), employment='Contract')['gaps'])
        self.assertNotIn(self.CONTRACT, fit(description(), employment='Full-time')['gaps'])
        for kind, row in [('ashby', dict(employmentType='Contract')), ('lever', dict(categories=dict(commitment='Contract'))), ('smart', dict(typeOfEmployment=dict(label='Contract'))), ('greenhouse', dict(metadata=[dict(name='Employment Type', value='Contract')]))]:
            self.assertEqual(connectors.employment_of(kind, row), 'Contract', kind)


class ConnectorTests(unittest.TestCase):
    def test_a_hybrid_flag_with_a_remote_sentence_is_a_remote_role(self):
        row = dict(id='1', title='Marketing Manager', location='Bengaluru', secondaryLocations=[dict(location='India')], workplaceType='Hybrid', isRemote=True, jobUrl='https://jobs.ashbyhq.com/acme/1')
        read = lambda text, **extra: connectors.normalize(dict(kind='ashby', slug='acme', company='Acme'), dict(row, descriptionPlain=text, **extra), network)
        item = read('This is a remote, India-based role with periodic travel.')
        self.assertEqual((item['remote'], item['location']), (True, 'Bengaluru; India (fully remote India)'))
        # Ashby sets isRemote on every hybrid posting; without the employer's own word the role stays a city role.
        for text in ['Work from our Bengaluru office three days a week.', 'We are a remote-first company.', 'This role is remote two days a week in a hybrid setup.']:
            self.assertFalse(read(text)['remote'], text)

    def test_e11_list_headings_survive_so_nice_to_have_tools_are_not_asks_and_required_ones_are(self):
        intro = '<div>Acme is a B2B SaaS software company. You will own paid media, SEO, demand generation, pricing, analytics and budget for the India market. </div>' * 6
        row = dict(id='11111111-2222-3333-4444-555555555555', text='Growth Marketing Manager', categories=dict(location='Bengaluru'), description=intro,
                   lists=[dict(text='Requirements', content='<li>6+ years in B2B growth marketing</li><li>Hands-on experience with Google Ads</li>'), dict(text='Nice to have', content='<li>Experience with HubSpot and Marketo</li>')],
                   hostedUrl='https://jobs.lever.co/acme/11111111-2222-3333-4444-555555555555')
        item = connectors.normalize(dict(kind='lever', slug='acme', company='Acme'), row, network)
        self.assertIn('Nice to have\nExperience with HubSpot', item['description'])
        self.assertFalse(any('hubspot' in gap for gap in assess(dict(item, lane='primary'), CURRENT)['gaps']))
        html = '<p>' + 'Own paid media, SEO, demand generation, pricing, analytics and budget for a B2B SaaS software company. ' * 8 + '</p><h3>Nice to have</h3><ul><li>MBA</li><li>Startup background</li></ul><h3>Requirements</h3><ul><li>6+ years in growth marketing</li><li>Hands-on experience with HubSpot and Salesforce</li></ul>'
        self.assertTrue(any('hubspot' in gap and 'salesforce' in gap for gap in fit(network.plain(html), 'Growth Marketing Manager')['gaps']))
        self.assertEqual(network.plain('<p>One <b>bold</b> word</p><ul><li>First</li><li>Second</li></ul>'), 'One bold word\nFirst\nSecond')

    def test_e12_a_remote_location_is_remote_whatever_the_feeds_flag_says(self):
        text = '<div>' + 'Own paid media, SEO, demand generation, pricing, analytics and budget for a B2B SaaS software company. ' * 8 + '</div>'
        lever = lambda **extra: connectors.normalize(dict(kind='lever', slug='acme', company='Acme'), dict(dict(id='abc', text='Growth Marketing Manager', categories=dict(location='Remote - Worldwide'), workplaceType='unspecified', description=text, hostedUrl='https://jobs.lever.co/acme/abc'), **extra), network)
        self.assertTrue(lever()['remote'])
        self.assertEqual(search_lane(lever(), CURRENT), 'international')
        self.assertFalse(lever(workplaceType='hybrid')['remote'])
        self.assertFalse(lever(categories=dict(location='Mumbai'))['remote'])
        green = dict(id=123, title='Growth Marketing Manager', location=dict(name='Work from home - India'), content=text.replace('<', '&lt;').replace('>', '&gt;'), absolute_url='https://job-boards.greenhouse.io/acme/jobs/123')
        self.assertEqual(search_lane(connectors.normalize(dict(kind='greenhouse', slug='acme', company='Acme'), green, network), CURRENT), 'primary')

    def test_e21_an_indiana_town_is_not_india(self):
        place = lambda name: connectors.normalize(dict(kind='greenhouse', slug='acme', company='Acme'), dict(id=123, title='Growth Marketing Manager', location=dict(name=name), content='Employer description', absolute_url='https://job-boards.greenhouse.io/acme/jobs/123'), network)['location']
        for name in ['Remote - Columbus, IN', 'Warsaw, IN (Remote)', 'Terre Haute, IN']:
            self.assertNotIn('India', place(name), name)
        for name in ['Remote, IN', 'Bengaluru, IN', 'IN - Remote', 'Remote (IN)', 'IN/Remote', 'Chennai, TN, IN', 'IN-Pune']:
            self.assertIn('India', place(name), name)

    def test_e25_one_malformed_row_does_not_lose_the_whole_board(self):
        good = dict(id='1', title='Growth Marketing Manager', location='Bengaluru', descriptionPlain='Employer description', jobUrl='https://jobs.ashbyhq.com/acme/1', applyUrl='https://jobs.ashbyhq.com/acme/1/application', publishedAt='2026-12-01')

        def read(bad):
            class Stub:
                def __init__(self, config): pass
                def request(self, url, headers=None, payload=None): return json.dumps(dict(jobs=[bad, good])), 'HTTP 200'
            with patch.object(network, 'Fetcher', Stub), patch.object(connectors, 'relevant', lambda posting, scan: posting['id'] == '1'):
                return connectors.safe_collect(dict(kind='ashby', slug='acme', company='Acme'), dict(allowedHosts=[]), network)[2:]
        selected, status = read(dict(good, id='2', location=None, publishedAt=None, secondaryLocations=None))
        self.assertEqual(([item['id'] for item in selected], status), (['1'], 'Complete'))
        # A row that cannot be read at all makes the read partial, so nothing is removed on its account.
        selected, status = read(dict(good, id='2', compensation='on request'))
        self.assertEqual(([item['id'] for item in selected], status), (['1'], 'Partial: Malformed posting'))
        self.assertEqual(network.plain('<p>' * 1200 + 'Employer text'), 'Employer text')

    def test_e26_application_evidence_needs_an_identified_posting(self):
        self.assertFalse(connectors.application_evidence(dict(kind='lever', slug='acme', company='Acme'), dict(id='1'), dict(id='1', url='https://jobs.lever.co/acme')))
        self.assertFalse(connectors.application_evidence(dict(kind='ashby', slug='acme', company='Acme'), dict(id='1', applyUrl='https://example.com/apply'), dict(id='1', url='https://jobs.ashbyhq.com/acme')))
        self.assertTrue(connectors.application_evidence(dict(kind='lever', slug='acme', company='Acme'), dict(id='1', applyUrl='https://jobs.lever.co/acme/1/apply'), dict(id='1', url='https://jobs.lever.co/acme/1')))


class CompensationTests(unittest.TestCase):
    def test_e16_a_pay_range_keeps_its_upper_bound_and_an_lpa_line_is_read(self):
        pay = lambda text: ' '.join(extract({}, text)['pay'])
        self.assertEqual(pay('Base salary $100,000 to $130,000 annually'), 'Base salary $100,000 to $130,000 annually')
        self.assertIn('160,000', pay('Base Salary Range $140,000\u2014$160,000 USD'))
        self.assertIn('150,000', pay('The base salary range for this role is $120,000 - $150,000.'))
        self.assertEqual(pay('CTC: 25-30 LPA'), 'CTC: 25-30 LPA')
        self.assertIn('130,000', pay('Annual Salary:\n$100,000 - $130,000 USD'))
        self.assertEqual(extract({}, 'Manage the $5M marketing budget. Company ARR is $35M.')['pay'], [])
        self.assertEqual(extract({}, 'Our CTC philosophy is fair. 25 lakh users trust us.')['pay'], [])

    def test_e17_the_pay_line_pattern_stays_linear_on_long_whitespace(self):
        for text in ['Base salary' + ' ' * 50000 + 'is competitive.', 'CTC' + '\u00a0' * 50000 + 'x', 'salary range for ' * 4000, 'base salary $1' + ' ' * 50000 + '2']:
            started = time.perf_counter()
            extract({}, text)
            self.assertLess(time.perf_counter() - started, 0.5, text[:20])

    def test_e32_an_equity_software_product_is_not_an_equity_benefit(self):
        for text in ['Our platform offers ESOP management and equity grants to startups.', 'We help founders manage ESOPs, cap tables and vesting schedules.']:
            self.assertEqual(extract({}, text)['equity'], [], text)
        labels = lambda text: [item['label'] for item in extract({}, text)['equity']]
        self.assertEqual(labels('We offer competitive salary and ESOPs.'), ['ESOP'])
        self.assertEqual(labels('Benefits\nHealth insurance\nNew hire stock equity (RSUs) and employee stock purchase plan'), ['RSUs'])


if __name__ == '__main__':
    unittest.main()
