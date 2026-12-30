"""Rules added after every listed role was re-read against its employer's posting (December 2026)."""
import datetime as dt
import json
import unittest
from pathlib import Path

from scripts import connectors, network
from scripts.engine import assess, contributor_title, eligible, experience_range, international_eligible, role_alignment, search_lane, title_eligible

CURRENT = json.loads((Path(__file__).resolve().parents[1] / 'config/profile.json').read_text())
# A description with no people, tool or level words of its own, so each test adds exactly what it examines.
BASE = 'Own demand generation and the pipeline for a software platform. ' * 30


def description(requirement=''):
    return ('Lead a team in a B2B SaaS software company. Own paid media, SEO, demand generation, pricing, analytics, budget and cross-functional sales alignment. Use Google Ads, Meta Ads and Zoho CRM. ' * 5) + requirement


def fit(text, title='Marketing Manager', **extra):
    return assess(dict(dict(description=BASE + text, title=title, location='Bengaluru'), **extra), CURRENT)


def part(result, name):
    return next(category for category in result['categories'] if category['name'] == name)


class MustNotBeListedTests(unittest.TestCase):
    def test_a1_associate_grade_titles_are_not_senior_contributors(self):
        for title in ['Senior Associate - Performance Marketing', 'Senior Product Marketing Associate', 'Senior Associate - Marketing Automation (HubSpot)', 'Senior Growth Associate']:
            self.assertFalse(contributor_title(title), title)
            self.assertFalse(eligible(title, 'Bengaluru, India', description('5+ years of experience.'), CURRENT), title)
        for title in ['Associate Director - Field Marketing', 'Associate Vice President, Marketing', 'Associate Marketing Manager']:
            self.assertTrue(eligible(title, 'Bengaluru', description(), CURRENT), title)
        for title in ['Senior Performance Marketing Specialist', 'Senior Growth Marketer', 'Senior Marketing Executive']:
            self.assertTrue(contributor_title(title), title)

    def test_a2_the_employers_own_name_for_the_role_decides_its_level(self):
        # "The Marketing Operations Analyst acts as ...": an analyst role under a manager title.
        self.assertIsNone(fit('Role Summary The Marketing Operations Analyst acts as a critical bridge between marketing execution, finance and partners. Experience: 3-5 years in marketing operations.', 'Marketing Operations Manager'))
        # A specialist role asking about two years is not a senior contributor.
        self.assertIsNone(fit('The Performance Marketing Specialist owns the execution of these campaigns. Minimum 2 years of hands-on performance marketing experience.', 'Performance Marketing Manager'))
        # A senior specialist asking five years stays, with the caution the long sentence used to hide.
        kept = fit('Acme is seeking a detail-oriented and analytical Senior Marketing Operations Specialist with advanced HubSpot expertise. 5+ years of relevant experience.', 'Senior Marketing Operations Manager')
        self.assertIn('The description calls this a specialist role; it may sit below the confirmed manager-level scope', kept['gaps'])
        # A specialist named for a five-year role is a senior contributor and stays too.
        self.assertIsNotNone(fit('The Performance Marketing Specialist owns the execution of these campaigns. 5+ years of hands-on experience.', 'Performance Marketing Manager'))

    def test_a2_someone_elses_role_or_a_senior_executive_does_not_decide_the_level(self):
        for title, text in [('Marketing Manager', 'The Data Analyst will support you with reporting.'), ('Marketing Manager', 'Our team has a dedicated SEO analyst, a designer and a writer.'),
                            ('Growth Marketing Manager', 'You will work with the Marketing Specialist on campaigns.'), ('Head of Marketing', 'The Marketing Specialist owns the calendar and reports to you.')]:
            self.assertIsNotNone(fit(text, title), (title, text))
        for title, text in [('VP Marketing', 'We are seeking a seasoned marketing executive to lead our global team.'), ('Head of Marketing', 'Acme is hiring a senior marketing executive to build the function.')]:
            result = fit(text, title)
            self.assertIsNotNone(result, title)
            self.assertFalse(any('calls this' in gap for gap in result['gaps']), title)

    def test_a3_a_client_servicing_or_sales_department_is_not_a_marketing_role(self):
        posting = lambda title, department: dict(title=title, department=department, location='Bengaluru', description=description(), remote=False)
        for title, department in [('APAC Brand Manager', 'Client Services/Account Management '), ('Director of AEO & SEO', 'Client Success'), ('Marketing Manager', 'Customer Success'),
                                  ('Growth Marketing Manager', 'Sales'), ('Marketing Manager', 'Business Development')]:
            self.assertIsNone(search_lane(posting(title, department), CURRENT), (title, department))
        # A department that itself names marketing is a marketing department, whatever stands beside it.
        for title, department in [('Marketing Manager', 'Marketing'), ('Growth Marketing Manager', 'Sales & Marketing'), ('Head of Growth', 'Sales & Marketing'), ('Marketing Manager', '')]:
            self.assertEqual(search_lane(posting(title, department), CURRENT), 'primary', (title, department))

    def test_a3_each_connector_carries_the_employers_department(self):
        lever = dict(id='abc', text='Marketing Manager', categories=dict(location='Bengaluru', team='Client Services'), description='Employer description', hostedUrl='https://jobs.lever.co/acme/abc')
        self.assertEqual(connectors.normalize(dict(kind='lever', slug='acme', company='Acme'), lever, network)['department'], 'Client Services')
        ashby = dict(id='1', title='Director of SEO', location='Remote', department='Client Success', team='Organic Strategy', jobUrl='https://jobs.ashbyhq.com/acme/1', publishedAt=dt.datetime.now(dt.timezone.utc).date().isoformat())
        self.assertEqual(connectors.normalize(dict(kind='ashby', slug='acme', company='Acme'), ashby, network)['department'], 'Client Success')
        green = dict(id=1, title='Brand Manager', location=dict(name='Bengaluru'), departments=[dict(name='Client Services/Account Management ')], absolute_url='https://job-boards.greenhouse.io/acme/jobs/1', content='x')
        self.assertIn('Account Management', connectors.normalize(dict(kind='greenhouse', slug='acme', company='Acme'), green, network)['department'])
        smart = dict(id='1', name='Marketing Manager', location=dict(city='Bengaluru', country='in'), function=dict(label='Sales'), department=dict(label='Enterprise'), releasedDate='2026-12-01')
        self.assertIn('Sales', connectors.normalize(dict(kind='smart', slug='acme', company='Acme'), smart, network)['department'])

    def test_a4_a_marketing_project_manager_is_project_management(self):
        for title in ['Marketing Project Manager', 'Project Manager - Marketing', 'Senior Project Manager, Brand Marketing', 'Marketing Project Lead']:
            self.assertFalse(title_eligible(title) or contributor_title(title), title)
            self.assertIsNone(search_lane(dict(title=title, department='Marketing', location='Bengaluru', description=description('We are hiring a Marketing Manager to run projects.'), remote=False), CURRENT), title)
        for title in ['Marketing Program Manager', 'Program Manager, Influencer Marketing', 'Marketing Operations Manager', 'Marketing Manager']:
            self.assertTrue(title_eligible(title), title)

    def test_a5_the_employers_own_location_line_restricts_a_role_the_board_calls_global(self):
        world = dict(title='Content Marketing Lead', location='Remote (Global)', remote=True)
        text = lambda line: description() + '\n\nWHAT ELSE YOU SHOULD KNOW\n\n - ' + line + '\n\n - Contract: Full-time'
        for line in ['Location: US Remote', 'Location: Remote (US)', 'Location: Remote - United States', 'This is a US-based remote role.', 'Location: UK Remote', 'Location: Remote (Europe)']:
            self.assertIsNone(search_lane(dict(world, description=text(line)), CURRENT), line)
        for line in ['Location: Remote', 'Location: Remote (Global)', 'Location: Remote (US, India or Europe)', 'Location: Remote - Worldwide', 'Our customers are in the US and Europe.']:
            self.assertEqual(search_lane(dict(world, description=text(line)), CURRENT), 'international', line)

    def test_a6_a_remote_role_open_in_many_countries_is_international_not_fully_remote_india(self):
        places = ['Ukraine', 'Romania', 'Georgia', 'India', 'Indonesia', 'Germany', 'United States', 'Poland']
        board = dict(kind='ashby', slug='acme', company='Acme')
        row = dict(id='1', title='Senior Performance Marketing Lead', location=places[0], secondaryLocations=[dict(location=place) for place in places[1:]], workplaceType='Remote', isRemote=True,
                   descriptionPlain=description(), jobUrl='https://jobs.ashbyhq.com/acme/1', publishedAt=dt.datetime.now(dt.timezone.utc).date().isoformat(), department='Marketing')
        item = connectors.normalize(board, row, network)
        self.assertNotIn('fully remote India', item['location'])
        self.assertEqual(search_lane(item, CURRENT), 'international')
        self.assertTrue(any('confirm India engagement' in gap for gap in assess(dict(item, lane='international'), CURRENT)['gaps']))
        # A listing stored under the old label moves lanes too.
        self.assertEqual(search_lane(dict(item, location='; '.join(places) + ' (fully remote India)'), CURRENT), 'international')
        # One country beside India, or several Indian cities, is still a remote-India role.
        for location in ['India and the Philippines (Remote)', 'Bengaluru, India; Pune, India', 'India']:
            self.assertEqual(search_lane(connectors.normalize(board, dict(row, location=location, secondaryLocations=[]), network), CURRENT), 'primary', location)


class WrongFactsTests(unittest.TestCase):
    def test_b7_years_in_a_team_biography_or_company_history_are_not_the_ask(self):
        bio = ('Alex Doe [CEO]\n\n• 10+ years in Tech Executive Leadership\n\n• Co-Founder of two startups\n\nSam Roe [Co-founder & CTO]\n\n• 10+ years as CTO / COO, 3 years in AI/LLM\n\n'
               'Mara Poe [CFO/Legal]\n\n• 25+ years in Finance, Strategy, M&A\n\nYOUR QUALIFICATIONS\n\nMUST-HAVES\n\n - 4–10+ years in performance marketing or user acquisition\n')
        self.assertEqual(experience_range(bio), (4, 0))
        for text, expected in {'60 Million Users in 3 years — help us reach 100M. You have 5+ years of experience.': (5, 0),
                               'Our founders bring 25+ years of experience building consumer apps. You have 3+ years in paid social.': (3, 0),
                               'Profit share after 1 year of employment. 6+ years in SEO.': (6, 0),
                               'Stock options vest over 4 years. 2+ years of experience in SEO.': (2, 0),
                               'In just 6 years, Acme has grown to 400 people. 2+ years of experience.': (2, 0),
                               '5+ years of growth marketing experience': (5, 0), '3-5 years of growth marketing experience': (3, 5),
                               '8+ years in B2B marketing or growth, including 3+ years leading a function': (8, 0),
                               'After 20 years of growth, we serve 2,500 customers. 5+ years of experience.': (5, 0)}.items():
            self.assertEqual(experience_range(text), expected, text)
        # The role is judged on its real ask: a performance marketer asked for four years or more is a senior contributor.
        result = fit(bio, 'Performance Marketer (Remote - Worldwide)')
        self.assertTrue(part(result, 'Experience and scope')['evidence'].endswith('employer asks for: 4+ years'))
        self.assertFalse(any('exceeds' in gap for gap in result['gaps']))

    def test_b8_sql_as_a_funnel_stage_and_excel_as_a_verb_are_not_tools(self):
        tools = lambda text: part(fit(text), 'Tools and analysis')
        for text in ['Own the funnel from first touch through MQL/SQL to closed-won.', 'Track CPL, CAC, conversion rates, MQL to SQL, pipeline contribution and ROI.',
                     'Audit forms, routing, and the MQL-to-SQL handoff and meeting-to-SQL rates.', 'We provide every tool needed to excel at your job.',
                     'You excel in a fast-paced environment.', 'Pick up new skills, and maybe even learn to love Excel (or at least tolerate it).']:
            self.assertEqual((tools(text)['points'], tools(text)['evidence']), (6, 'The listing names no specific tools; neutral'), text)
            self.assertEqual([item for item in fit(text)['supported'] if item in CURRENT['tools']], [], text)
        for text, label in [('Basic SQL skills (SELECT, JOIN, WHERE) for audience validation.', 'SQL and BigQuery'), ('Proficient in Excel / Google Sheets / SQL.', 'SQL and BigQuery'),
                            ('Proficiency in spreadsheet management (Excel).', 'Spreadsheet modelling'), ('Strong ms excel skills.', 'Spreadsheet modelling')]:
            self.assertIn(label, tools(text)['evidence'], text)

    def test_b8_an_investor_an_example_or_a_plus_is_not_a_required_tool(self):
        asks = lambda text: [gap for gap in fit(text)['gaps'] if gap.startswith('Asks for')]
        investors = 'Hands-on experience across channels is a must. Acme is backed by Tiger Global, MasterCard, and Salesforce Ventures, having raised over $740 million to date.'
        self.assertEqual(asks(investors), [])
        self.assertEqual(part(fit(investors), 'Tools and analysis')['evidence'], 'The listing names no specific tools; neutral')
        self.assertEqual(asks('Working knowledge of a CRM and a marketing automation platform (e.g. Salesforce, Marketo), HubSpot expertise is a strong plus.'), [])
        self.assertEqual(asks('Hands-on experience with Salesforce and Marketo is required.'), ['Asks for marketo, salesforce; not established by the CV'])

    def test_b8_a_non_negotiable_tool_is_a_gap_even_inside_a_long_list(self):
        text = ('What You Need to Bring Non-Negotiable 5–8 years across inbound at a B2B SaaS company Hands-on data background Behavioral analytics skills: Amplitude, Mixpanel, or PostHog for funnel and activation tracking, '
                'plus Hotjar or FullStory for session analysis Experimentation discipline across content and product surfaces Fluency with Ahrefs, Semrush and Google Search Console')
        self.assertIn('Asks for amplitude, mixpanel; not established by the CV', fit(text, 'Growth Marketing Manager')['gaps'])
        # A tool the CV has, offered as an alternative beside it, still settles the ask.
        self.assertEqual([gap for gap in fit('Hands-on experience with HubSpot or Zoho CRM is required.')['gaps'] if gap.startswith('Asks for')], [])


class ProductSourceTests(unittest.TestCase):
    def test_a_tool_the_employers_product_reads_from_is_not_a_tool_the_role_asks_for(self):
        from scripts.engine import tool_named
        blurb = 'We capture and analyze a wide array of developer activity data from Github, Docs, Docker Installs, Communities and other sources.'
        self.assertIsNone(tool_named(blurb, 'github'))
        self.assertIsNone(tool_named('Our platform turns signals from GitHub and Slack into a ranked list of accounts.', 'github'))
        # What the candidate is asked to use still counts.
        self.assertIsNotNone(tool_named('You are comfortable with GitHub and pull requests.', 'github'))
        self.assertIsNotNone(tool_named('You will pull campaign data from BigQuery into weekly dashboards.', 'bigquery'))
        self.assertIsNotNone(tool_named('We expect you to build reports from data in BigQuery and Looker Studio.', 'bigquery'))


class PipelineTests(unittest.TestCase):
    def test_a_failed_detail_request_is_not_a_complete_read_and_never_removes_a_role(self):
        import datetime as dt, shutil, tempfile
        from scripts import engine
        listing = 'https://boards-api.greenhouse.io/v1/boards/acme/jobs'
        feed = dict(jobs=[dict(id=123, title='Growth Marketing Manager', location=dict(name='Bengaluru, India'), absolute_url='https://job-boards.greenhouse.io/acme/jobs/123', updated_at='2026-12-20T10:00:00Z')])

        class Stub:
            """Answers the board listing; the posting-detail request fails as a rate limit does. No network."""
            def __init__(self, config): pass
            def request(self, url, headers=None, payload=None):
                return (json.dumps(feed), 'HTTP 200') if url == listing else (None, 'HTTP 429')

        root = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, root)
        (root / 'config').mkdir(); (root / 'site/data').mkdir(parents=True)
        (root / 'config/profile.json').write_text(json.dumps(CURRENT))
        (root / 'config/sources.json').write_text(json.dumps(dict(boards=[dict(kind='greenhouse', slug='acme', company='Acme')])))
        stamp = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).isoformat(timespec='seconds')
        job = dict(id='x', url='https://job-boards.greenhouse.io/acme/jobs/123', company='Acme', title='Growth Marketing Manager', location='Bengaluru, India', lane='primary', remote=False, excerpt='',
                   lastConfirmedOpenAt=stamp, fit=dict(total=70, categories=[], supported=[], gaps=[]))
        # An older configuration hash is what a rule change leaves behind: the scan that follows prunes completely read feeds.
        (root / 'site/data/jobs.json').write_text(json.dumps(dict(jobs=[job], observations=[], configurationHash='older-rules', checkedAt=stamp)))
        real = network.Fetcher; network.Fetcher = Stub; self.addCleanup(setattr, network, 'Fetcher', real)
        report = engine.scan(root)
        self.assertEqual(report['sources'][0]['status'], 'Partial: HTTP 429')
        self.assertEqual(report['observations'][-1]['sourceFailures'], 1)
        self.assertEqual([entry['url'] for entry in report['jobs']], [job['url']])


if __name__ == '__main__':
    unittest.main()
