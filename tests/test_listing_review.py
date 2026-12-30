"""Rules added after every listed role was re-read against its employer's posting (December 2026)."""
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


if __name__ == '__main__':
    unittest.main()
