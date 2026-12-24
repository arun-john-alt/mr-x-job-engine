import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.compensation import extract
from scripts.build import validate_companies
from scripts import connectors,network


class CompensationTests(unittest.TestCase):
    def test_explicit_vacancy_equity_instruments(self):
        terms=extract({},'Benefits: meaningful equity. ESOPs are part of your package. We offer stock options and RSUs.')
        self.assertEqual([item['label'] for item in terms['equity']],['Equity mentioned','ESOP','Stock options','RSUs'])
        self.assertTrue(all(item['evidence'] for item in terms['equity']))

    def test_business_equity_and_negated_benefits_are_not_offers(self):
        for text in ['We value pay equity and equal opportunity.','Experience in equity markets and stock options trading.','No ESOPs are offered.','Equity grants are not provided.','Equity is not offered.','Experience marketing ESOP administration software.','Explain stock options to customers.','Stock options are not available.','Manage the $5M marketing budget. Company ARR is $35M. Life insurance is INR 10 lakh.']:
            self.assertEqual(extract({},text),dict(pay=[],equity=[]),text)

    def test_preserves_pay_currency_period_and_zero_bound(self):
        self.assertEqual(extract({'salaryRange':dict(currency='USD',min=0,max=200000,interval='year')},'')['pay'],['USD 0 - 200,000 year'])
        self.assertEqual(extract({},'Base salary: INR 25 - 35 lakh per year.')['pay'],['Base salary: INR 25 - 35 lakh per year'])
        self.assertEqual(extract({'pay_input_ranges':[dict(currency_type='USD',min_cents=10000000,max_cents=15000000,title='US annual base')]},'')['pay'],['USD 100,000 - 150,000 US annual base'])

    def test_explicit_equity_incentive_plan_benefit(self):
        terms=extract({},'Our staff receives benefits and the opportunity to participate in our equity incentive plan.')
        self.assertEqual(terms['equity'][0]['label'],'Equity mentioned')

    def test_ashby_structured_equity_is_not_cash_pay(self):
        terms=extract({'compensation':{'compensationTierSummary':'0.5% - 1.75%','summaryComponents':[dict(compensationType='EquityPercentage',minValue=0.5,maxValue=1.75)]}},'')
        self.assertEqual(terms['pay'],[])
        self.assertEqual(terms['equity'][0]['label'],'Equity mentioned')

    def test_custom_career_page_uses_exact_greenhouse_identity(self):
        board=dict(kind='greenhouse',slug='databricks',company='Databricks')
        row=dict(id=123,title='Marketing Manager',location=dict(name='Bengaluru'),absolute_url='https://databricks.com/company/careers/open-positions/job?gh_jid=123',content='Employer description')
        item=connectors.normalize(board,row,network)
        self.assertEqual(item['url'],'https://job-boards.greenhouse.io/databricks/jobs/123')
        self.assertTrue(connectors.application_evidence(board,row,item))
        self.assertIsNone(connectors.exact_key(row['absolute_url']+'&gh_jid=124'))
        self.assertIsNone(connectors.exact_key('https://databricks.com.evil.example/job?gh_jid=123'))

    def test_an_employers_own_careers_page_is_linked_through_greenhouse_when_it_carries_the_posting_id(self):
        board=dict(kind='greenhouse',slug='datadog',company='Datadog')
        row=dict(id=8139190,title='Senior Partner Marketing Manager',location=dict(name='Bangalore, India'),absolute_url='https://careers.datadoghq.com/detail/8139190/?gh_jid=8139190',content='Employer description')
        item=connectors.normalize(board,row,network)
        self.assertEqual(item['url'],'https://job-boards.greenhouse.io/datadog/jobs/8139190')
        self.assertTrue(connectors.application_evidence(board,row,item))
        for address in ['https://careers.datadoghq.com/detail/8139190/?gh_jid=999', 'https://careers.datadoghq.com/detail/8139190/', 'http://careers.datadoghq.com/detail/?gh_jid=8139190', 'https://careers.datadoghq.com/detail/?gh_jid=8139190&gh_jid=1']:
            self.assertIsNone(connectors.normalize(board,dict(row,absolute_url=address),network))

    def test_the_eu_greenhouse_host_is_a_posting_host(self):
        board=dict(kind='greenhouse',slug='mariadbplc',company='MariaDB')
        row=dict(id=5036269101,title='Field Marketing Manager',location=dict(name='Remote - India'),absolute_url='https://job-boards.eu.greenhouse.io/mariadbplc/jobs/5036269101',content='Employer description')
        item=connectors.normalize(board,row,network)
        self.assertEqual(item['url'],row['absolute_url'])
        self.assertTrue(connectors.application_evidence(board,row,item))

    def test_socket_timeout_is_retried_without_duplicate_success_requests(self):
        board=dict(kind='ashby',slug='example',company='Example')
        successful=(board,[],[],'Complete')
        with patch.object(connectors,'collect_board',side_effect=[(board,[],[],'timeout'),successful]) as collect:
            self.assertEqual(connectors.safe_collect(board,{},network),successful)
            self.assertEqual(collect.call_count,2)
        with patch.object(connectors,'collect_board',return_value=successful) as collect:
            connectors.safe_collect(board,{},network)
            self.assertEqual(collect.call_count,1)

    def test_remote_location_title_and_documented_policy(self):
        board=dict(kind='ashby',slug='example',company='Example')
        row=dict(id='123',title='Marketing Manager',location='Remote - Worldwide',jobUrl='https://jobs.ashbyhq.com/example/123')
        self.assertTrue(connectors.normalize(board,row,network)['remote'])
        row.update(location='Worldwide',title='Marketing Manager (Remote)')
        self.assertTrue(connectors.normalize(board,row,network)['remote'])
        row['title']='Marketing Manager'
        self.assertFalse(connectors.normalize(board,row,network)['remote'])
        board['remoteOnlyEvidence']='https://example.com/careers'
        self.assertTrue(connectors.normalize(board,row,network)['remote'])
        row['workplaceType']='Hybrid'
        self.assertFalse(connectors.normalize(board,row,network)['remote'])

    def test_lever_benefits_in_additional_are_included(self):
        row=dict(id='123',text='Marketing Manager',categories={'location':'India'},hostedUrl='https://jobs.lever.co/example/123',description='<p>Marketing responsibilities.</p>',additional='<p>We offer stock options.</p>')
        posting=connectors.normalize(dict(kind='lever',slug='example',company='Example'),row,network)
        self.assertEqual(posting['compensation']['equity'][0]['label'],'Stock options')


class CompanyResearchTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]
        self.payload=json.loads((root/'site/data/companies.json').read_text())
        self.jobs=json.loads((root/'site/data/jobs.json').read_text())

    def test_research_is_separate_sourced_and_not_assumed_for_new_employers(self):
        validate_companies(self.payload)
        self.assertIn('Hourly vacancy scans do not refresh',self.payload['methodology'])
        self.assertIn('self-selected',self.payload['methodology'])

    def test_claims_need_sources_and_links_cannot_run_code(self):
        data=copy.deepcopy(self.payload)
        data['companies']['Almabase']['facts'][0]['sources']=[]
        with self.assertRaises(ValueError):validate_companies(data)
        data=copy.deepcopy(self.payload)
        data['companies']['Almabase']['facts'][0]['sources'][0]['url']='javascript:alert(1)'
        with self.assertRaises(ValueError):validate_companies(data)


class ResearchGapTests(unittest.TestCase):
    def test_gaps_name_missing_stale_and_aged_out_research(self):
        import datetime as dt
        from scripts.research_gaps import gaps
        today = dt.date(2026, 12, 23)
        job = lambda company, state='confirmed': dict(company=company, availability=state)
        research = dict(jobs=[job('Fresh'), job('Old'), job('Undated'), job('New'), job('Gone', 'unconfirmed')])
        companies = dict(newsWindowDays=90, reviewedAt='2026-11-01', companies={
            'Fresh': dict(reviewedAt='2026-12-22', news=[dict(date='2026-12-01')]),
            'Old': dict(reviewedAt='2026-12-01', news=[dict(date='2026-08-04')]),
            'Undated': dict(news=[dict(date='2026-07')]),
            'Gone': dict(reviewedAt='2026-12-22', news=[]),
        })
        found = gaps(research, companies, today)
        self.assertEqual((found['listed'], found['researched']), (4, 3))
        self.assertEqual(found['missing'], ['New'])
        self.assertEqual(found['stale'], ['Old', 'Undated'])
        self.assertEqual(found['oldNews'], ['Old', 'Undated'])
        self.assertEqual(found['unlisted'], ['Gone'])


class LogoBuildTests(unittest.TestCase):
    def setUp(self):
        import shutil, tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.source = self.tmp / 'site'
        (self.source / 'logos').mkdir(parents=True)
        (self.source / 'logos/acme.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 64)
        (self.source / 'logos/index.json').write_text('{"Acme": "acme.png"}')
        self.addCleanup(shutil.rmtree, self.tmp)

    def actual(self):
        return {path.relative_to(self.source).as_posix() for path in self.source.rglob('*') if path.is_file()}

    def test_listed_png_logos_are_accepted(self):
        from scripts.build import validate_logos
        self.assertEqual(validate_logos(self.source, self.actual()), {'logos/acme.png'})

    def test_every_configured_employer_has_a_logo(self):
        root = Path(__file__).resolve().parents[1]
        index = json.loads((root / 'site/logos/index.json').read_text())
        boards = json.loads((root / 'config/sources.json').read_text())['boards']
        self.assertEqual([board['company'] for board in boards if board['company'] not in index], [])

    def test_unlisted_or_non_png_logos_are_rejected(self):
        from scripts.build import validate_logos
        (self.source / 'logos/extra.png').write_bytes(b'\x89PNG\r\n\x1a\n')
        with self.assertRaises(ValueError):
            validate_logos(self.source, self.actual())
        (self.source / 'logos/extra.png').unlink()
        (self.source / 'logos/acme.png').write_bytes(b'<svg onload="x">')
        with self.assertRaises(ValueError):
            validate_logos(self.source, self.actual())
