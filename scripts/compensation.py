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
    # Every gap is bounded so a long run of whitespace cannot make the search slow.
    currency, unit, between = r'(?:₹|INR|USD|EUR|GBP|\$|€|£)', r'(?:\s{0,3}(?:k|lakhs?|lacs?|lpa|crores?|million)\b)?', r'\s{0,3}(?:[-–—]|to\b)\s{0,3}'
    amount = currency + r'\s{0,3}\d[\d,.]*' + unit + r'(?:' + between + r'(?:' + currency + r'\s{0,3})?\d[\d,.]*' + unit + r')?'
    # "CTC: 25-30 LPA": lakhs a year are rupees without saying so.
    lakhs = r'\d{1,3}(?:\.\d{1,2})?(?:' + between + r'\d{1,3}(?:\.\d{1,2})?)?\s{0,3}(?:LPA|lakhs?|lacs?|L)\b'
    # The label and the amount often stand in two blocks of the page.
    joined = re.sub(r'\b((?:salary|range|pay|CTC)\b[^\n.\d]{0,40})\n(?=' + currency + r'|\d)', r'\1 ', text, flags=re.I)
    for line in re.split(r'(?<=[.!?])\s+|[\n;]', joined):
        match = re.search(r'(?:base salary|salary range|annual salary|base pay|CTC|compensation range)(?:\s{1,3}range)?(?:\s{1,3}for\s[^.$₹€£\d\n]{1,40}?)?\s{0,3}(?:is|of|:)?\s{0,3}(' + amount + '|' + lakhs + r')(?:\s{0,3}(?:per|a|/)\s{0,3}(?:year|annum|month|hour)|\s{0,3}annually)?', line, re.I)
        if match:
            pay.append(match.group(0).strip().rstrip(','))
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
    # An employer that sells equity management talks about its customers' equity, not the reader's.
    product = re.compile(r'\bESOPs?\s+(?:management|administration|software|platform)\b|\bmanag(?:e|es|ing)\s+(?:their\s+)?(?:ESOPs?|equity|stock options?|RSUs?|cap tables?)\b|\b(?:platform|product|software)\s+(?:offers?|helps?|provides?|manages?)\b|\bhelp(?:s|ing)?\s+(?:founders|startups|companies|clients|customers|employers)\b', re.I)
    position = 0
    for sentence in sentences:
        position = text.find(sentence, position)
        # "New hire stock equity (RSUs)" is a benefit when it stands in the list under "Benefits".
        listed = '\n' in text[max(0, position - 1):position] and re.search(r'\b(?:benefits|perks|we offer)\b', text[max(0, position - 300):position], re.I)
        if product.search(sentence):
            continue
        if re.search(r'\b(?:no|without|not offered|not eligible|ineligible)\b.{0,45}(?:ESOP|equity|stock options?|RSUs?)|(?:ESOPs?|equity|stock options?|RSUs?).{0,30}\b(?:not offered|unavailable|not included|not available|not provided)\b', sentence, re.I):
            continue
        for label, pattern in [('ESOP',r'\bESOPs?\b|employee stock ownership plan'),('Stock options',r'\bstock options?\b'),('RSUs',r'\bRSUs?\b|restricted stock units?'),('Equity mentioned',r'\b(?:equity (?:grant|package|compensation|stake|ownership|incentive plan)|(?:competitive|meaningful|generous) equity|(?:salary|compensation)\s*(?:and|plus|\+)\s*equity)\b')]:
            match = re.search(pattern, sentence, re.I)
            if re.search(r'\b(?:trading|brokerage|investments?|markets?)\b',sentence,re.I) and not re.search(r'\b(?:offer|benefits?|receive|grants?|package)\b',sentence,re.I):
                continue
            benefit = re.search(r'\b(?:benefits?|offers?|eligible|receive[sd]?|compensation|package|grants?|ownership|salary|rewards?|vesting|competitive|generous|meaningful)\b|we provide|you get',sentence,re.I)
            standalone = match and not sentence[:match.start()].strip(' :•-') and not sentence[match.end():].strip(' :•-')
            if match and (benefit or listed or standalone) and label not in [item['label'] for item in equity]:
                # Keep only a short excerpt supporting the benefit, not the whole description.
                equity.append(dict(label=label, evidence=sentence[max(0,match.start()-35):match.end()+65].strip()))
    return dict(pay=list(dict.fromkeys(pay)), equity=equity)
