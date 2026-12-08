"""Vacancy-specific pay and equity evidence; missing terms stay unknown."""
import re


def extract(row, text):
    pay = []
    compensation = row.get('compensation') or {}
    for key in ['compensationTierSummary', 'scrapeableCompensationSalarySummary']:
        value = compensation.get(key)
        if isinstance(value, str) and re.search(r'(?:₹|INR|USD|EUR|GBP|\$|€|£)\s*\d', value):
            pay.append(value)
            break
    salary = row.get('salaryRange') or {}
    if salary.get('currency') and any(salary.get(key) is not None for key in ['min', 'max']):
        amounts = ' - '.join(f'{salary[key]:,}' for key in ['min', 'max'] if isinstance(salary.get(key), (int, float)))
        if amounts:
            pay.append(' '.join(filter(None, [salary['currency'], amounts, salary.get('interval')])))
    for value in row.get('pay_input_ranges') or []:
        if value.get('currency_type') and all(isinstance(value.get(key), (int, float)) for key in ['min_cents','max_cents']):
            pay.append(f"{value['currency_type']} {value['min_cents']/100:,.0f} - {value['max_cents']/100:,.0f} {value.get('title','')}")
    # Accept only explicit pay lines; budgets, funding and insurance amounts are not salary.
    amount = r'(?:₹|INR|USD|EUR|GBP|\$|€|£)\s*\d[\d,.]*(?:\s*(?:k|lakh|lac|lpa|crore|million))?(?:\s*[-–]\s*(?:(?:₹|INR|USD|EUR|GBP|\$|€|£)\s*)?\d[\d,.]*(?:\s*(?:k|lakh|lac|lpa|crore|million))?)?'
    for line in re.split(r'(?<=[.!?])\s+|[\n;]', text):
        match = re.search(r'(?:base salary|salary range|annual salary|base pay|CTC|compensation range)\s*(?:is|of|:)?\s*(' + amount + r')(?:\s*(?:per|a|/)\s*(?:year|annum|month|hour)|\s*annually)?', line, re.I)
        if match:
            pay.append(match.group(0).strip())
    sentences = re.split(r'(?<=[.!?])\s+|[\n;]', text)
    equity = []
    components = list(compensation.get('summaryComponents') or [])
    for tier in compensation.get('compensationTiers') or []:
        components.extend(tier.get('components') or [])
    equity_types = {'Equity':'Equity mentioned','EquityPercentage':'Equity mentioned','StockOptions':'Stock options','RSU':'RSUs','RSUs':'RSUs'}
    for component in components:
        label = equity_types.get(component.get('compensationType'))
        if label and any(isinstance(component.get(key),(int,float)) and component[key] > 0 for key in ['minValue','maxValue']) and label not in [item['label'] for item in equity]:
            equity.append(dict(label=label,evidence='Equity component published in the vacancy compensation data; eligibility and grant terms need confirmation'))
    for sentence in sentences:
        if re.search(r'\b(?:no|without|not offered|not eligible|ineligible)\b.{0,45}(?:ESOP|equity|stock options?|RSUs?)|(?:ESOPs?|equity|stock options?|RSUs?).{0,30}\b(?:not offered|unavailable|not included|not available|not provided)\b', sentence, re.I):
            continue
        for label, pattern in [('ESOP',r'\bESOPs?\b|employee stock ownership plan'),('Stock options',r'\bstock options?\b'),('RSUs',r'\bRSUs?\b|restricted stock units?'),('Equity mentioned',r'\b(?:equity (?:grant|package|compensation|stake|ownership|incentive plan)|(?:competitive|meaningful|generous) equity|(?:salary|compensation)\s*(?:and|plus|\+)\s*equity)\b')]:
            match = re.search(pattern, sentence, re.I)
            if re.search(r'\b(?:trading|brokerage|investments?|markets?)\b',sentence,re.I) and not re.search(r'\b(?:offer|benefits?|receive|grants?|package)\b',sentence,re.I):
                continue
            benefit = re.search(r'\b(?:benefits?|offers?|eligible|receive[sd]?|compensation|package|grants?|ownership|salary|rewards?|vesting|competitive|generous|meaningful)\b|we provide|you get',sentence,re.I)
            standalone = match and not sentence[:match.start()].strip(' :•-') and not sentence[match.end():].strip(' :•-')
            if match and (benefit or standalone) and label not in [item['label'] for item in equity]:
                # Keep only a short excerpt supporting the benefit, not the whole description.
                equity.append(dict(label=label, evidence=sentence[max(0,match.start()-35):match.end()+65].strip()))
    return dict(pay=list(dict.fromkeys(pay)), equity=equity)
