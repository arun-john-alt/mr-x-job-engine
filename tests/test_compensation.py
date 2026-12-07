import copy
import json
import unittest
from pathlib import Path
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

    def test_ashby_structured_equity_is_not_cash_pay(self):
        terms=extract({'compensation':{'compensationTierSummary':'0.5% - 1.75%','summaryComponents':[dict(compensationType='EquityPercentage',minValue=0.5,maxValue=1.75)]}},'')
        self.assertEqual(terms['pay'],[])
        self.assertEqual(terms['equity'][0]['label'],'Equity mentioned')

    def test_lever_benefits_in_additional_are_included(self):
        row=dict(id='123',text='Marketing Manager',categories={'location':'India'},hostedUrl='https://jobs.lever.co/example/123',description='<p>Marketing responsibilities.</p>',additional='<p>We offer stock options.</p>')
        posting=connectors.normalize(dict(kind='lever',slug='example',company='Example'),row,network)
        self.assertEqual(posting['compensation']['equity'][0]['label'],'Stock options')


class CompanyResearchTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]
        self.payload=json.loads((root/'site/data/companies.json').read_text())
        self.jobs=json.loads((root/'site/data/jobs.json').read_text())

    def test_every_current_employer_has_separate_sourced_context(self):
        validate_companies(self.payload)
        self.assertTrue({job['company'] for job in self.jobs['jobs']} <= self.payload['companies'].keys())
        self.assertIn('Hourly vacancy scans do not refresh',self.payload['methodology'])
        self.assertIn('self-selected',self.payload['methodology'])

    def test_claims_need_sources_and_links_cannot_run_code(self):
        data=copy.deepcopy(self.payload)
        data['companies']['Almabase']['facts'][0]['sources']=[]
        with self.assertRaises(ValueError):validate_companies(data)
        data=copy.deepcopy(self.payload)
        data['companies']['Almabase']['facts'][0]['sources'][0]['url']='javascript:alert(1)'
        with self.assertRaises(ValueError):validate_companies(data)
