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


class ExperienceTests(unittest.TestCase):
    def test_e2_a_two_to_three_year_horizon_is_not_an_entry_level_ask(self):
        for text in ['Over the next 2-3 years you will build and lead the marketing team.', 'We grew fivefold in the last 2-3 years.', 'You will own a 1-2 year roadmap.', 'Minimum 2-3 years in a people-management role.']:
            result = fit(description(text), 'Head of Marketing')
            self.assertIsNotNone(result, text)
            self.assertFalse(any('tops out' in gap for gap in result['gaps']), text)
        # An entry-level ask still keeps the role out, with or without the word "experience", also beside a horizon.
        for text in ['0-2 years of experience is enough.', '1-2 years in digital marketing.', 'Experience: 2-3 years', 'Over the next 2-3 years we will grow. You bring 1-3 years of experience.']:
            self.assertIsNone(fit(description(text), 'Head of Marketing'), text)


if __name__ == '__main__':
    unittest.main()
