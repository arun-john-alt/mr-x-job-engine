import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import build as builder

SITE = Path(__file__).resolve().parents[1] / 'site'


def quiet_build(source, target):
    with contextlib.redirect_stdout(io.StringIO()):
        builder.build(source, target)


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.dist = Path(cls.folder.name) / 'dist'
        quiet_build(SITE, cls.dist)
        cls.research = json.loads((SITE / 'data/jobs.json').read_text())
        cls.page = json.loads((cls.dist / 'data/roles.json').read_text())

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_scan_dataset_is_published_untouched(self):
        # The watchdog compares this file with the repository's.
        self.assertEqual((self.dist / 'data/jobs.json').read_bytes(), (SITE / 'data/jobs.json').read_bytes())

    def test_the_page_and_its_preload_ask_for_the_smaller_file(self):
        app, index = (self.dist / 'app.js').read_text(), (self.dist / 'index.html').read_text()
        self.assertEqual(app.count('data/roles.json'), 1)
        self.assertNotIn('data/jobs.json', app)
        self.assertEqual(index.count('crossorigin href="data/roles.json"'), 1)
        self.assertNotIn('href="data/jobs.json"', index)

    def test_every_kept_field_keeps_its_value(self):
        self.assertEqual([job['id'] for job in self.page['jobs']], [job['id'] for job in self.research['jobs']])
        for slim, job in zip(self.page['jobs'], self.research['jobs']):
            for field in builder.PAGE_FIELDS['job']:
                self.assertEqual(slim.get(field), job.get(field))
            self.assertEqual(slim['fit'], {field: job['fit'][field] for field in builder.PAGE_FIELDS['fit']})
            self.assertNotIn('excerpt', slim)
        self.assertEqual(self.page['checkedAt'], self.research['checkedAt'])
        self.assertEqual(len(self.page['sources']), len(self.research['sources']))
        self.assertEqual([item['checkedAt'] for item in self.page['observations']], [item['checkedAt'] for item in self.research['observations']])

    def test_no_script_reads_a_field_the_smaller_file_leaves_out(self):
        scripts = '\n'.join((SITE / name).read_text() for name in ('app.js', 'model.js', 'reader.js'))
        read = lambda name: set(re.findall(rf'\b{name}\??\.([A-Za-z]+)', scripts))
        self.assertLessEqual(read('job'), {*builder.PAGE_FIELDS['job'], 'fit', 'compensation'})
        self.assertLessEqual(read('fit'), set(builder.PAGE_FIELDS['fit']))
        self.assertLessEqual(read('profile'), set(builder.PAGE_FIELDS['profile']))
        self.assertLessEqual(read('research'), {*builder.PAGE_FIELDS['research'], 'profile', 'jobs', 'sources', 'observations'})

    def test_the_other_data_files_only_lose_whitespace(self):
        for name in ('data/companies.json', 'data/descriptions.json', 'logos/index.json'):
            built, written = (self.dist / name).read_text(), (SITE / name).read_text()
            self.assertEqual(json.loads(built), json.loads(written))
            self.assertLessEqual(len(built), len(written))

    def test_a_missing_or_repeated_reference_stops_the_build(self):
        for name, change in (('app.js', lambda text: text.replace("'data/jobs.json'", "'data/other.json'")),
                             ('app.js', lambda text: text + "\n// 'data/jobs.json'\n"),
                             ('index.html', lambda text: text.replace('crossorigin href="data/jobs.json"', 'href="data/jobs.json"'))):
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / 'site'
                shutil.copytree(SITE, source)
                (source / name).write_text(change((source / name).read_text()))
                with self.assertRaisesRegex(ValueError, 'exactly once'):
                    quiet_build(source, Path(folder) / 'dist')


if __name__ == '__main__':
    unittest.main()


class ProfilePrivacyTest(unittest.TestCase):
    """What the build refuses to publish in the candidate profile."""

    def payload(self, **profile):
        return dict(schemaVersion=1, candidate='mr.x', profile=dict(name='mr.x', **profile), jobs=[])

    def test_todays_profile_passes(self):
        builder.validate(json.loads((SITE / 'data/jobs.json').read_text()))
        builder.validate(self.payload(experienceYears=7.5, profileAsOf='2026-12', locations=['Chennai', 'Bengaluru'], disclosure='Seven and a half years, confirmed in December 2026.'))

    def test_a_profile_field_that_is_not_listed_is_refused(self):
        for field in ('nickname', 'currentEmployer', 'linkedin', 'Email'):
            with self.assertRaisesRegex(ValueError, 'Unlisted profile fields'):
                builder.validate(self.payload(**{field: 'anything'}))

    def test_contact_details_inside_a_listed_field_are_refused(self):
        for text in ('Reach me at someone@example.com', 'Call +91 98765 43210', '044-2345-6789 after six'):
            with self.assertRaisesRegex(ValueError, 'contact details'):
                builder.validate(self.payload(disclosure=text))
            with self.assertRaisesRegex(ValueError, 'contact details'):
                builder.validate(self.payload(tools={'Reporting': [text]}))
